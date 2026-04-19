import httpx
import logging
from config import settings

logger = logging.getLogger(__name__)

PIPEDRIVE_BASE = settings.pipedrive_base_url
API_TOKEN = settings.pipedrive_api_token


async def create_note_on_deal(deal_id: int, content: str) -> dict:
    """Create a pinned note on a Pipedrive deal."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{PIPEDRIVE_BASE}/notes",
            params={"api_token": API_TOKEN},
            json={
                "content": content,
                "deal_id": deal_id,
                "pinned_to_deal_flag": 1,
            },
        )
        resp.raise_for_status()
        data = resp.json()

        if data.get("success"):
            logger.info(f"Created note on deal #{deal_id}")
            return data["data"]
        else:
            logger.error(f"Failed to create note on deal #{deal_id}: {data}")
            raise Exception(f"Pipedrive note creation failed: {data}")
