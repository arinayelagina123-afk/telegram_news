import re
from pathlib import Path

from app.ai.openai_client import AICompletion, complete
from app.schemas.news import NewsItemCreate

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"
SYSTEM_PROMPT = (PROMPTS_DIR / "SYSTEM_PROMPT.txt").read_text(encoding="utf-8").strip()
USER_TEMPLATE = (PROMPTS_DIR / "USER_TEMPLATE.txt").read_text(encoding="utf-8").strip()


def build_prompt(news: NewsItemCreate, instruction: str | None = None) -> str:
    body = USER_TEMPLATE.format(
        source=news.source,
        title=news.title,
        text=news.summary,
    ).strip()
    if instruction:
        safe = instruction.strip().replace("{", "{{").replace("}", "}}")
        return f"{safe}\n\n{body}"
    return body


async def clean_text(text: str) -> str:
    text = re.sub(r"(?m)^#{1,6}\s*", "", text)
    text = text.replace("```", "").replace("**", "")
    return text.strip()


async def generate_post(
    news: NewsItemCreate, instruction: str | None = None
) -> AICompletion:
    result = await complete(SYSTEM_PROMPT, build_prompt(news, instruction))
    result.text = await clean_text(result.text)
    return result
