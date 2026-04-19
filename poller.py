"""
Polls all Fathom accounts every 30 minutes for new recordings.
- Intro meetings → structured summary → Pipedrive deal note
- Non-intro meetings → translated summary → Google Chat
"""

import asyncio
import json
import logging
import os
import httpx
from datetime import datetime, timezone, timedelta
from config import settings
from processor import process_intro_meetings, is_intro_meeting, fetch_transcript
from pipedrive import create_note_on_deal
from translator import summarize_intro_meeting, summarize_general_meeting
from google_chat import send_to_google_chat, get_webhook_url_for_user

LOG_FILE = os.path.join(os.path.dirname(__file__), "poller.log")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE),
        logging.StreamHandler(),
    ],
)
logger = logging.getLogger(__name__)

FATHOM_API_BASE = "https://api.fathom.ai/external/v1"
SEEN_FILE = os.path.join(os.path.dirname(__file__), ".seen_recordings.json")
POLL_INTERVAL_MINUTES = 30


def load_seen() -> set:
    """Load set of already-processed recording IDs."""
    if os.path.exists(SEEN_FILE):
        with open(SEEN_FILE, "r") as f:
            return set(json.load(f))
    return set()


def save_seen(seen: set):
    """Save processed recording IDs."""
    with open(SEEN_FILE, "w") as f:
        json.dump(list(seen), f)


async def fetch_recent_meetings(api_key: str, since: str) -> list[dict]:
    """Fetch meetings from Fathom created after a given timestamp."""
    meetings = []
    cursor = None
    async with httpx.AsyncClient() as client:
        while True:
            params = {"include_summary": "true", "created_after": since}
            if cursor:
                params["cursor"] = cursor
            resp = await client.get(
                f"{FATHOM_API_BASE}/meetings",
                headers={"X-Api-Key": api_key},
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            items = data.get("items", [])
            meetings.extend(items)

            cursor = data.get("next_cursor")
            if not cursor or not items:
                break

    return meetings


async def handle_intro(recording: dict, fathom_api_key: str):
    """Process an intro meeting: fetch transcript, summarize, add to Pipedrive."""
    title = recording.get("title") or recording.get("meeting_title") or ""
    recording_id = recording.get("recording_id") or ""
    share_url = recording.get("share_url") or recording.get("url") or ""
    recorded_by = recording.get("recorded_by", {})
    recorder_name = recorded_by.get("name", "Unknown")

    matched = await process_intro_meetings(
        [recording], settings.pipedrive_api_token, fathom_api_key
    )

    if not matched:
        logger.warning(f"No Pipedrive deal match for intro meeting: '{title}'")
        return

    for meeting in matched:
        # Prefer transcript
        content = meeting.get("transcript") or meeting.get("summary") or ""
        if not content:
            logger.warning(f"No content for '{title}', skipping")
            continue

        source = "transcript" if meeting.get("transcript") else "summary"
        logger.info(f"Using {source} for '{title}' ({len(content)} chars)")

        structured_summary = await summarize_intro_meeting(content)

        note_content = (
            f"<h3>סיכום פגישה: {meeting['title']}</h3>"
            f"<p><b>הוקלט על ידי:</b> {meeting['recordedBy']}</p>"
            f"<p><b>קישור להקלטה:</b> <a href='{meeting['shareUrl']}'>{meeting['shareUrl']}</a></p>"
            f"<hr/>"
            f"<div>{structured_summary.replace(chr(10), '<br/>')}</div>"
        )

        note = await create_note_on_deal(meeting["dealId"], note_content)
        logger.info(f"Intro done: '{title}' -> deal #{meeting['dealId']}, note #{note.get('id')}")


async def handle_non_intro(recording: dict):
    """Process a non-intro meeting: translate summary, send to Google Chat."""
    title = recording.get("title") or recording.get("meeting_title") or ""
    summary_data = recording.get("default_summary", {})
    summary = summary_data.get("markdown_formatted", "")
    share_url = recording.get("share_url") or recording.get("url") or ""
    recorded_by = recording.get("recorded_by", {})
    recorder_name = recorded_by.get("name", "Unknown")
    recorder_email = recorded_by.get("email", "")

    if not summary:
        logger.warning(f"No summary for '{title}', skipping")
        return

    webhook_url = get_webhook_url_for_user(recorder_email)
    if not webhook_url:
        logger.warning(f"No Google Chat webhook for {recorder_email}, skipping '{title}'")
        return

    structured = await summarize_general_meeting(summary)
    await send_to_google_chat(webhook_url, title, structured, share_url, recorder_name)
    logger.info(f"Non-intro done: '{title}' -> Google Chat for {recorder_email}")


async def poll_all_accounts():
    """Poll all Fathom accounts for new recordings and process them."""
    seen = load_seen()
    keys = [k for k in settings.fathom_api_keys if not k.startswith("PASTE")]

    if not keys:
        logger.error("No Fathom API keys configured")
        return

    # Look back 48 hours — rely on .seen_recordings.json to skip duplicates
    since = (datetime.now(timezone.utc) - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")

    new_count = 0
    for i, api_key in enumerate(keys, 1):
        masked = f"{api_key[:6]}...{api_key[-4:]}"
        logger.info(f"Polling account {i}/{len(keys)} (key: {masked})")

        try:
            meetings = await fetch_recent_meetings(api_key, since)
            logger.info(f"  Found {len(meetings)} recent meetings")

            for meeting in meetings:
                rec_id = str(meeting.get("recording_id", ""))
                if not rec_id or rec_id in seen:
                    continue

                title = meeting.get("title") or meeting.get("meeting_title") or ""
                logger.info(f"  New recording: '{title}' (ID: {rec_id})")

                try:
                    if is_intro_meeting(title):
                        await handle_intro(meeting, api_key)
                    else:
                        await handle_non_intro(meeting)

                    seen.add(rec_id)
                    save_seen(seen)
                    new_count += 1
                except Exception as e:
                    logger.error(f"  Error processing '{title}': {e}")

        except Exception as e:
            logger.error(f"  Error polling account {i}: {e}")

    logger.info(f"Poll complete. Processed {new_count} new recordings.")


async def main():
    logger.info(f"Starting Fathom poller (every {POLL_INTERVAL_MINUTES} minutes)")
    logger.info(f"Monitoring {len(settings.fathom_api_keys)} Fathom account(s)")

    while True:
        try:
            await poll_all_accounts()
        except Exception as e:
            logger.error(f"Poll cycle failed: {e}")

        logger.info(f"Next poll in {POLL_INTERVAL_MINUTES} minutes...")
        await asyncio.sleep(POLL_INTERVAL_MINUTES * 60)


if __name__ == "__main__":
    asyncio.run(main())
