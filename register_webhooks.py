"""
Register Fathom webhooks for all 9 API keys.
Run this once after setting up the server.

Usage:
    python register_webhooks.py
"""

import httpx
import sys
from config import settings

FATHOM_API_BASE = "https://api.fathom.ai/external/v1"


def register_webhook(api_key: str, destination_url: str) -> dict:
    """Register a webhook for a single Fathom API key."""
    resp = httpx.post(
        f"{FATHOM_API_BASE}/webhooks",
        headers={
            "X-Api-Key": api_key,
            "Content-Type": "application/json",
        },
        json={
            "destination_url": destination_url,
            "triggered_for": ["my_recordings"],
            "include_transcript": True,
            "include_summary": True,
            "include_action_items": False,
            "include_crm_matches": False,
        },
    )
    resp.raise_for_status()
    return resp.json()


def delete_existing_webhooks(api_key: str):
    """Delete all existing webhooks for a Fathom API key."""
    resp = httpx.get(
        f"{FATHOM_API_BASE}/webhooks",
        headers={"X-Api-Key": api_key},
    )
    if resp.status_code == 200:
        webhooks = resp.json()
        if isinstance(webhooks, list):
            for wh in webhooks:
                wh_id = wh.get("id")
                if wh_id:
                    httpx.delete(
                        f"{FATHOM_API_BASE}/webhooks/{wh_id}",
                        headers={"X-Api-Key": api_key},
                    )
                    print(f"  Deleted existing webhook {wh_id}")


def main():
    keys = settings.fathom_api_keys
    if not keys:
        print("No Fathom API keys configured. Add them to .env first.")
        sys.exit(1)

    webhook_url = f"{settings.webhook_base_url}/webhook/fathom"
    if not settings.webhook_base_url:
        print("WEBHOOK_BASE_URL not set in .env. Set it to your public server URL.")
        sys.exit(1)

    print(f"Registering webhooks for {len(keys)} Fathom accounts")
    print(f"Webhook URL: {webhook_url}\n")

    for i, key in enumerate(keys, 1):
        masked = f"{key[:6]}...{key[-4:]}"
        print(f"[{i}/{len(keys)}] Key: {masked}")

        try:
            # Clean up old webhooks first
            delete_existing_webhooks(key)
            # Register new one
            result = register_webhook(key, webhook_url)
            print(f"  Registered successfully: {result}\n")
        except httpx.HTTPStatusError as e:
            print(f"  ERROR: {e.response.status_code} - {e.response.text}\n")
        except Exception as e:
            print(f"  ERROR: {e}\n")

    print("Done.")


if __name__ == "__main__":
    main()
