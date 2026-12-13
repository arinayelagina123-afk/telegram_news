import asyncio
import logging
from typing import Any, TypeVar
from celery import group
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from app.schemas.news import FetchResult, NewsItemCreate
from app.models.models import Keyword, NewsItem, Source, SourceType
from app.db.database import SessionLocal, engine
from app.news_parser.sites import SiteParseException, parse_site
from app.news_parser.telegram import parse_channel, parse_channels
from app.telegram.bot import TelegramNotConfigured
from app.utils import claim_news, forget_news, make_redis
from celery_worker import celery_app
from app.utils import filter_news

logger = logging.getLogger(__name__)

T = TypeVar('T')

TELEGRAM_TASK = 'collect_telegram'
TELEGRAM_QUEUE = 'collect_telegram'
SITE_CONCURRENCY = 5

# Временные сбои сети, БД и брокера — Celery повторит задачу с паузой.
RETRY_ON = (OSError, OperationalError, InterfaceError, RedisConnectionError)


async def _claim_all(redis: Redis | None,
                     items: list[NewsItemCreate]) -> tuple[list[NewsItemCreate], dict[str, str]]:
    """Занимает записи в Redis; возвращает те, что надо вставлять, и токены блокировок."""
    claims: dict[str, str] = {}
    if redis is None:
        return items, claims
    try:
        for item in items:
            token = await claim_news(redis, item.id)
            if token is not None:
                claims[item.id] = token
    except RedisError as exc:
        # Без Redis дубли всё равно отсечёт первичный ключ PostgreSQL.
        logger.warning('Redis недоступен, проверяем дубли в PostgreSQL: %s', exc)
        return items, claims
    return [item for item in items if item.id in claims], claims


async def _release_all(redis: Redis | None, claims: dict[str, str]) -> None:
    if redis is None:
        return
    for item_id, token in claims.items():
        try:
            await forget_news(redis, item_id, token)
        except RedisError as exc:
            logger.warning('Не удалось снять блокировку новости %s: %s', item_id, exc)


async def save_news(session: AsyncSession, redis: Redis | None,
                    items: list[NewsItemCreate]) -> int:
    """Сохраняет новые записи; первичный ключ PostgreSQL решает вопрос дублей.

    Возвращает число реально вставленных записей.
    """
    unique = list({item.id: item for item in items}.values())
    fresh, claims = await _claim_all(redis, unique)
    try:
        if not fresh:
            return 0
        stmt = (
            pg_insert(NewsItem)
            .values([item.model_dump() for item in fresh])
            .on_conflict_do_nothing(index_elements=[NewsItem.id])
            .returning(NewsItem.id)
        )
        try:
            inserted = (await session.scalars(stmt)).all()
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
        return len(inserted)
    finally:
        # После коммита дубли отсекает PostgreSQL, держать блокировки до TTL незачем.
        await _release_all(redis, claims)
        
        
async def _get_new(session: AsyncSession) -> NewsItem | None:
    stmt = select(NewsItem).order_by(NewsItem.created_at.desc()).limit(1)
    return await session.scalar(stmt)