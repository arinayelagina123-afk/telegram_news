import asyncio
import logging
from app.models import NewsItem, SessionLocal, Source, SourceType, engine, Post, PostStatus
import requests
from datetime import datetime, timedelta, timezone
from app.core.config import settings
from app.db.database import SessionLocal
from app.infrastructure.redis_claims import make_redis
from telethon import TelegramClient
from app.telegram.bot import TelegramNotConfigured, connected_client
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.exceptions.exceptions import PublishConfigError,PublishError,PublishFloodWait,PublishUnavailable,TelegramPublishError
import html
logger = logging.getLogger(__name__)



COOLDOWN_KEY='publish:cooldown'
SENT_KEY='published:post:{}'
SENT_TTL = 30 * 86400

# Не меньше task_time_limit: блокировка не должна истечь, пока пост генерируется.
GENERATE_CLAIM_TTL = 700




async def resolve_channel(client: TelegramClient):
    if not settings.tg_session:
        raise PublishConfigError('TG_CHANNEL: пуст')
    try:
        return await client.get_entity(settings.tg_channel)
    except ValueError as e:
        raise PublishConfigError(f'Канал {settings.tg_channel} не найден {str(e)}')



async def _publish_with_bot_api(post_content: str) -> int:
    """Публикация через BotFather-токен и Telegram Bot API."""
    if not settings.tg_bot_token:
        raise TelegramPublishError("TG_BOT_TOKEN не настроен")
    if not settings.tg_channel:
        raise TelegramPublishError("TG_CHANNEL не настроен")

    url = f"https://api.telegram.org/bot{settings.tg_bot_token}/sendMessage"
    payload = {
        "chat_id": settings.tg_channel,
        "text": post_content,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }

    response = await asyncio.to_thread(
        requests.post,
        url,
        json=payload,
        timeout=settings.http_timeout,
    )

    try:
        data = response.json()
    except requests.exceptions.JSONDecodeError:
        raise TelegramPublishError(
            f"Telegram Bot API вернул некорректный ответ: HTTP {response.status_code}"
        )

    if not response.ok or not data.get("ok"):
        description = data.get("description") or response.text
        raise TelegramPublishError(f"Telegram Bot API: {description}")

    message = data.get("result") or {}
    message_id = message.get("message_id")
    if not isinstance(message_id, int):
        raise TelegramPublishError("Telegram Bot API не вернул message_id")

    logger.info("Пост опубликован через BotFather, message_id=%s", message_id)
    return message_id


async def _publish_with_telethon(post_content: str) -> int:
    """Совместимый fallback для старой публикации через аккаунт Telethon."""
    from app.telegram.bot import make_client
    client = make_client()
    try:
        await client.connect()
        if not await client.is_user_authorized():
            raise TelegramPublishError("TG_SESSION недействителен")
        message = await client.send_message(settings.tg_channel, post_content)
        logger.info("Пост опубликован через Telethon, message_id=%s", message.id)
        return message.id
    finally:
        await client.disconnect()


async def publish_post(post_content: str) -> int:
    """При TG_BOT_TOKEN использует BotFather, иначе Telethon fallback."""
    if settings.tg_bot_token:
        return await _publish_with_bot_api(post_content)
    return await _publish_with_telethon(post_content)


async def _generated_post_ids() -> list[int]:
    async with SessionLocal() as session:
        stmt = (
            select(Post.id)
            .where(Post.status == PostStatus.generated)
            .order_by(Post.id)
            .limit(settings.publish_barch_size)
        )
        result = (await session.scalars(stmt)).all()
        return list(result)


def format_post(text: str, url: str | None = None) -> str:
    """Append the source URL to generated Telegram text when available."""
    result = (text or '').strip()
    if url:
        safe_url = html.escape(url, quote=True)
        result = f'{result}\n\n<a href="{safe_url}">Источник</a>'
    return result


async def send_post(client: TelegramClient, channel, text: str) -> int:
    """Send a post through the resolved Telethon channel entity."""
    message = await client.send_message(channel, text, parse_mode='html')
    return message.id


async def publish_posts(post_ids: list[int] | None = None, force: bool = False) -> list[int]:
    if post_ids is None:
        post_ids = await _generated_post_ids()
    if not post_ids:
        return []

    published = []
    client = None
    channel = None
    if not settings.tg_bot_token:
        client = await connected_client()
        channel = await resolve_channel(client)
    try:
        async with make_redis() as redis:
            for post_id in post_ids[:settings.publish_barch_size]:
                    async with SessionLocal() as session:
                        stmt = (
                            select(Post)
                            .where(Post.id == post_id, Post.status == PostStatus.generated)
                            .options(selectinload(Post.news))
                            .with_for_update(skip_locked=True)
                        )
                        post = await session.scalar(stmt)
                        if post is None:
                            continue

                        gap = settings.publish_min_interval * 60
                        if force and gap:
                            await redis.set(COOLDOWN_KEY, "1", ex=gap)

                        sent_key = SENT_KEY.format(post_id)
                        message_id = await redis.get(sent_key)

                        if message_id is None:
                            try:
                                text = format_post(post.generated_text or "", post.news.url)
                                if settings.tg_bot_token:
                                    message_id = await publish_post(text)
                                else:
                                    message_id = await send_post(client, channel, text)
                            except PublishError as e:
                                post.status = PostStatus.failed
                                await session.commit()
                                logger.error('Пост не опубликован')
                                continue
                            await redis.set(sent_key, message_id, ex=SENT_TTL)
                        else:
                            logger.warning('Пост уже отправлен')

                        post.status = PostStatus.published
                        post.published_at = datetime.now(timezone.utc)
                        post.telegram_message_id = int(message_id)
                        await session.commit()
                        published.append(post.id)
                        logger.info('Опубликован пост')
    finally:
        if client is not None:
            await client.disconnect()

    return published