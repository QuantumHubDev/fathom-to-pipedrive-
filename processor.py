from __future__ import annotations

import re
import httpx
import logging

logger = logging.getLogger(__name__)

# Team member names to exclude when extracting search term
TEAM_NAMES = {"quantum", "quantum hub", "din", "adi", "oz", "neta", "liron", "dana", "liav", "ella"}

def _is_team_name(name: str) -> bool:
    """Check if a name matches a team name, with fuzzy matching for typos."""
    lower = name.lower().strip()
    if lower in TEAM_NAMES:
        return True
    # Fuzzy match: if >70% of characters overlap with 'quantum', treat as team name
    for team in TEAM_NAMES:
        if len(lower) >= 4 and len(team) >= 4:
            common = sum(1 for c in lower if c in team)
            if common / max(len(lower), len(team)) > 0.7:
                return True
    return False

PIPEDRIVE_API_BASE = "https://api.pipedrive.com/v1"
FATHOM_API_BASE = "https://api.fathom.ai/external/v1"


def is_intro_meeting(title: str) -> bool:
    """Check if the meeting title contains 'intro' as a word boundary match."""
    return bool(re.search(r"\bintro\b", title, re.IGNORECASE))


def extract_search_term(title: str) -> str | None:
    """
    Extract the company/contact name from an intro meeting title.

    - Remove 'Intro' prefix and optional 'Meeting:' or 'Call' suffix
    - Split by <> separator
    - Return the part NOT matching a known team name
    """
    cleaned = re.sub(r"(?i)^intro\s*(meeting\s*:?\s*|call\s*:?\s*)?", "", title).strip()

    if "<>" in cleaned:
        parts = [p.strip() for p in cleaned.split("<>")]
        for part in parts:
            if not _is_team_name(part):
                return part
        return parts[0] if parts else None

    return cleaned if cleaned else None


async def fetch_transcript(recording_id: str, fathom_api_key: str) -> str | None:
    """Fetch the full transcript for a recording from Fathom API."""
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(
                f"{FATHOM_API_BASE}/recordings/{recording_id}/transcript",
                headers={"X-Api-Key": fathom_api_key},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()

            # Build readable transcript from speaker turns
            if isinstance(data, list):
                lines = []
                for turn in data:
                    speaker = turn.get("display_name") or turn.get("speaker", {}).get("display_name", "Unknown")
                    text = turn.get("text", "")
                    lines.append(f"{speaker}: {text}")
                transcript = "\n".join(lines)
            elif isinstance(data, dict) and data.get("transcript"):
                transcript_data = data["transcript"]
                if isinstance(transcript_data, list):
                    lines = []
                    for turn in transcript_data:
                        speaker = turn.get("display_name") or turn.get("speaker", {}).get("display_name", "Unknown")
                        text = turn.get("text", "")
                        lines.append(f"{speaker}: {text}")
                    transcript = "\n".join(lines)
                else:
                    transcript = str(transcript_data)
            else:
                transcript = str(data)

            logger.info(f"Fetched transcript for recording {recording_id} ({len(transcript)} chars)")
            return transcript
        except Exception as e:
            logger.warning(f"Could not fetch transcript for recording {recording_id}: {e}")
            return None


async def find_deal_by_zoom_link(zoom_link: str, pipedrive_token: str) -> dict | None:
    """
    Search Pipedrive activities for one whose conference_meeting_url matches
    the Zoom link from Fathom, then return the linked deal.
    """
    async with httpx.AsyncClient() as client:
        start = 0
        limit = 100
        while True:
            resp = await client.get(
                f"{PIPEDRIVE_API_BASE}/activities",
                params={
                    "start": start,
                    "limit": limit,
                    "api_token": pipedrive_token,
                },
            )
            resp.raise_for_status()
            result = resp.json()
            activities = result.get("data") or []

            for activity in activities:
                activity_zoom = activity.get("conference_meeting_url") or ""
                if activity_zoom.strip() == zoom_link.strip():
                    deal_id = activity.get("deal_id")
                    if deal_id:
                        # Fetch the deal details
                        deal_resp = await client.get(
                            f"{PIPEDRIVE_API_BASE}/deals/{deal_id}",
                            params={"api_token": pipedrive_token},
                        )
                        deal_resp.raise_for_status()
                        deal_data = deal_resp.json().get("data", {})
                        logger.info(
                            f"Zoom link matched activity #{activity['id']} -> deal #{deal_id} '{deal_data.get('title', '')}'"
                        )
                        return {"dealId": deal_id, "dealTitle": deal_data.get("title", "")}
                    else:
                        logger.warning(
                            f"Zoom link matched activity #{activity['id']} but no deal_id linked"
                        )

            pagination = result.get("additional_data", {}).get("pagination", {})
            if not pagination.get("more_items_in_collection"):
                break
            start += limit

    return None


async def search_deal_by_term(search_term: str, pipedrive_token: str) -> dict | None:
    """Fallback: search Pipedrive deals by company name and return the first match."""
    async with httpx.AsyncClient() as client:
        resp = await client.get(
            f"{PIPEDRIVE_API_BASE}/deals/search",
            params={
                "term": search_term,
                "api_token": pipedrive_token,
            },
        )
        resp.raise_for_status()
        data = resp.json()

        items = data.get("data", {}).get("items", [])
        if items:
            first = items[0]["item"]
            logger.info(f"Search fallback matched deal #{first['id']} '{first.get('title', '')}'")
            return {"dealId": first["id"], "dealTitle": first.get("title", "")}

    return None


async def process_intro_meetings(
    recordings: list[dict], pipedrive_token: str, fathom_api_key: str = ""
) -> list[dict]:
    """
    Process Fathom recordings and match intro meetings to Pipedrive deals.

    Step 1: Filter to intro meetings only
    Step 2: Extract search term from title
    Step 3: Match to Pipedrive deal by Zoom link (via activities), fallback to search
    Step 4: Return enriched output

    Args:
        recordings: Array of Fathom recording objects
        pipedrive_token: Pipedrive API token

    Returns:
        Array of enriched objects with: recordingId, title, searchTerm,
        dealId, dealTitle, summary, shareUrl, recordedBy, zoomLink
    """
    results = []

    for recording in recordings:
        title = recording.get("title") or recording.get("meeting_title") or ""

        # Step 1: Filter intro meetings
        if not is_intro_meeting(title):
            continue

        # Step 2: Extract search term
        search_term = extract_search_term(title)
        if not search_term:
            logger.warning(f"Could not extract search term from title: '{title}'")
            continue

        # Extract recording fields
        recording_id = recording.get("id") or recording.get("recording_id") or ""
        summary_data = recording.get("default_summary", {})
        summary = summary_data.get("markdown_formatted", "")
        share_url = recording.get("share_url") or recording.get("url") or ""
        recorded_by = recording.get("recorded_by", {})
        recorder_name = recorded_by.get("name", "Unknown")
        zoom_link = (
            recording.get("meeting_url")
            or recording.get("zoom_link")
            or recording.get("conferencing_link")
            or ""
        )

        # Try to get the full transcript (much better input for the skill template)
        transcript = None
        if recording.get("transcript"):
            # Transcript included in webhook payload
            raw = recording["transcript"]
            if isinstance(raw, list):
                lines = []
                for turn in raw:
                    speaker = turn.get("display_name") or turn.get("speaker", {}).get("display_name", "Unknown")
                    text = turn.get("text", "")
                    lines.append(f"{speaker}: {text}")
                transcript = "\n".join(lines)
            else:
                transcript = str(raw)
        elif recording_id and fathom_api_key:
            # Fetch transcript from Fathom API
            transcript = await fetch_transcript(str(recording_id), fathom_api_key)

        # Step 3: Match to Pipedrive deal
        deal = None
        try:
            # Primary: match by Zoom link in Pipedrive activities
            if zoom_link:
                deal = await find_deal_by_zoom_link(zoom_link, pipedrive_token)

            # Fallback: search by company name
            if not deal:
                logger.info(f"No Zoom match for '{title}', trying search for '{search_term}'")
                deal = await search_deal_by_term(search_term, pipedrive_token)
        except Exception as e:
            logger.error(f"Error matching deal for '{title}': {e}")

        if not deal:
            logger.warning(f"Skipping '{title}' — no matching deal found")
            continue

        # Step 4: Build enriched output (prefer transcript over summary)
        results.append({
            "recordingId": recording_id,
            "title": title,
            "searchTerm": search_term,
            "dealId": deal["dealId"],
            "dealTitle": deal["dealTitle"],
            "summary": summary,
            "transcript": transcript,
            "shareUrl": share_url,
            "recordedBy": recorder_name,
            "zoomLink": zoom_link,
        })

    logger.info(f"Processed {len(results)} intro meetings out of {len(recordings)} total recordings")
    return results
