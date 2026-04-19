from __future__ import annotations

import httpx
import logging
from config import settings

logger = logging.getLogger(__name__)


def get_webhook_url_for_user(email: str) -> str | None:
    """Get the Google Chat webhook URL for a Fathom user by email."""
    mapping = settings.google_chat_webhooks
    url = mapping.get(email)
    if not url:
        logger.warning(f"No Google Chat webhook configured for {email}")
    return url


async def send_to_google_chat(webhook_url: str, meeting_title: str, translated_summary: str, share_url: str, recorded_by: str):
    """Send a translated meeting summary to a Google Chat space via webhook."""
    # Google Chat webhook accepts a simple message with text
    text = (
        f"*סיכום פגישה: {meeting_title}*\n"
        f"הוקלט על ידי: {recorded_by}\n"
        f"קישור להקלטה: {share_url}\n"
        f"───────────────\n"
        f"{translated_summary}"
    )

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            webhook_url,
            json={"text": text},
        )
        resp.raise_for_status()
        logger.info(f"Sent summary to Google Chat for '{meeting_title}'")
        return resp.json()
