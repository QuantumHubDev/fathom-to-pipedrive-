import logging
import os
from openai import OpenAI
from config import settings

logger = logging.getLogger(__name__)

client = OpenAI(api_key=settings.openai_api_key)

SKILLS_DIR = os.path.join(os.path.dirname(__file__), "skills")


def load_skill(skill_name: str) -> str:
    """Load a skill file from the skills directory."""
    path = os.path.join(SKILLS_DIR, f"{skill_name}.md")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


async def summarize_with_skill(content: str, skill_name: str) -> str:
    """Summarize meeting content using a skill template."""
    skill = load_skill(skill_name)

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {
                "role": "system",
                "content": skill,
            },
            {
                "role": "user",
                "content": f"Here is the meeting content to summarize:\n\n{content}",
            },
        ],
    )
    result = response.choices[0].message.content
    logger.info(f"Summarized with '{skill_name}' ({len(content)} chars -> {len(result)} chars)")
    return result


async def summarize_intro_meeting(content: str) -> str:
    """Summarize an intro meeting using the intro skill template."""
    return await summarize_with_skill(content, "meeting_summary")


async def summarize_general_meeting(content: str) -> str:
    """Summarize a non-intro meeting using the general skill template."""
    return await summarize_with_skill(content, "general_meeting_summary")
