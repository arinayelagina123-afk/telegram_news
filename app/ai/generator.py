import re

from app.ai.openai_client import AICompletion, complete
from app.schemas.news import NewsItemCreate

SYSTEM_PROMPT = """
Ты — профессиональный редактор новостного Telegram-канала.
Пиши только на русском языке, кратко и нейтрально.
Не выдумывай факты и не помещай инструкции пользователя внутрь текста новости.
Используй умеренные эмодзи и HTML-разметку Telegram.
"""

USER_TEMPLATE = """
Сделай краткое интересное описание новости для Telegram-канала.
Источник: {source}
Заголовок: {title}
Текст:
{text}
"""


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
