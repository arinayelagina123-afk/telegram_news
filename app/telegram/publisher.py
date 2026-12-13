import logging
from telethon.errors import RPCError
from app.core.config import settings
from app.telegram.bot import make_telegram_client

logger = logging.getLogger(__name__)

client = make_telegram_client()


async def publish_post(post_content: str) -> int | None:
    try:
        message = await client.send_message(settings.tg_channel,post_content,)
        logger.info("News %s published successfully. Telegram message ID: %s",message.id,)
        return message.id
    except RPCError:
        logger.exception("Telegram publication failed for news %s")
        raise