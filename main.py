import logging
from fastapi import FastAPI, Request
from config import settings
from processor import process_intro_meetings, is_intro_meeting
from pipedrive import create_note_on_deal
from translator import summarize_intro_meeting, summarize_general_meeting
from google_chat import send_to_google_chat, get_webhook_url_for_user

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Fathom → Pipedrive Automation")


async def handle_intro_meeting(body: dict) -> dict:
    """Intro meetings → translate summary → add note to Pipedrive deal."""
    recordings = [body]
    # Use the first available Fathom API key to fetch transcripts
    fathom_key = settings.fathom_api_keys[0] if settings.fathom_api_keys else ""
    matched = await process_intro_meetings(recordings, settings.pipedrive_api_token, fathom_key)

    if not matched:
        return {"status": "skipped", "reason": "no deal match for intro meeting"}

    results = []
    for meeting in matched:
        # Prefer transcript over summary for richer output
        content = meeting.get("transcript") or meeting.get("summary") or ""
        if not content:
            logger.warning(f"No transcript or summary for '{meeting['title']}', skipping")
            continue

        source = "transcript" if meeting.get("transcript") else "summary"
        logger.info(f"Using {source} for '{meeting['title']}' ({len(content)} chars)")

        # Use the skill template to restructure
        structured_summary = await summarize_intro_meeting(content)

        note_content = (
            f"<h3>סיכום פגישה: {meeting['title']}</h3>"
            f"<p><b>הוקלט על ידי:</b> {meeting['recordedBy']}</p>"
            f"<p><b>קישור להקלטה:</b> <a href='{meeting['shareUrl']}'>{meeting['shareUrl']}</a></p>"
            f"<hr/>"
            f"<div>{structured_summary.replace(chr(10), '<br/>')}</div>"
        )

        note = await create_note_on_deal(meeting["dealId"], note_content)

        logger.info(f"Intro: '{meeting['title']}' -> deal #{meeting['dealId']}")
        results.append({
            "status": "success",
            "type": "intro_to_pipedrive",
            "dealId": meeting["dealId"],
            "dealTitle": meeting["dealTitle"],
            "noteId": note.get("id"),
        })

    return {"processed": results}


async def handle_non_intro_meeting(body: dict) -> dict:
    """Non-intro meetings → translate summary → send to Google Chat."""
    title = body.get("title") or body.get("meeting_title") or "Untitled Meeting"
    summary_data = body.get("default_summary", {})
    summary = summary_data.get("markdown_formatted", "")
    share_url = body.get("share_url") or body.get("url") or ""
    recorded_by = body.get("recorded_by", {})
    recorder_name = recorded_by.get("name", "Unknown")
    recorder_email = recorded_by.get("email", "")

    if not summary:
        logger.warning(f"No summary for non-intro meeting '{title}', skipping")
        return {"status": "skipped", "reason": "no summary"}

    # Find the Google Chat webhook for this user
    webhook_url = get_webhook_url_for_user(recorder_email)
    if not webhook_url:
        logger.warning(f"No Google Chat webhook for {recorder_email}, skipping")
        return {"status": "skipped", "reason": f"no Google Chat webhook for {recorder_email}"}

    # Summarize with the general meeting skill template
    structured_summary = await summarize_general_meeting(summary)
    await send_to_google_chat(webhook_url, title, structured_summary, share_url, recorder_name)

    logger.info(f"Non-intro: '{title}' -> Google Chat for {recorder_email}")
    return {
        "status": "success",
        "type": "non_intro_to_google_chat",
        "title": title,
        "sentTo": recorder_email,
    }


@app.post("/webhook/fathom")
async def handle_fathom_webhook(request: Request):
    """
    Receives a Fathom 'newMeeting' webhook:
    - Intro meetings → translate → Pipedrive deal note
    - Non-intro meetings → translate → Google Chat to the recorder
    """
    body = await request.json()

    event_type = body.get("event")
    if event_type and event_type != "newMeeting":
        logger.info(f"Ignoring event type: {event_type}")
        return {"status": "ignored", "reason": f"event type '{event_type}' not handled"}

    title = body.get("title") or body.get("meeting_title") or ""
    logger.info(f"New recording: '{title}'")

    if is_intro_meeting(title):
        return await handle_intro_meeting(body)
    else:
        return await handle_non_intro_meeting(body)


@app.get("/health")
async def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.webhook_host,
        port=settings.webhook_port,
        reload=True,
    )
