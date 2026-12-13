import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, TypeVar

from celery import group
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from app.telegram.publisher import publish_post
from app.services.post_generator import generate_post
from app.schemas.news import FetchResult, NewsItemCreate
from app.models.models import Keyword, NewsItem, Source, SourceType
from app.db.database import SessionLocal, engine
from app.news_parser.sites import SiteParseException, parse_site
from app.news_parser.telegram import parse_channel, parse_channels
from app.telegram.bot import TelegramNotConfigured
from app.utils import claim_news, forget_news, make_redis
from celery_worker import celery_app
from app.utils import filter_news
from app.services.news_aggregation import collect_sites, collect_channels, collect_source

logger = logging.getLogger(__name__)
T = TypeVar('T')
TELEGRAM_TASK = 'collect_telegram'
TELEGRAM_QUEUE = 'collect_telegram'
RETRY_ON = (OSError, OperationalError, InterfaceError, RedisConnectionError)


def run_async(coro: Coroutine[Any, Any, T]) -> T:
    """Выполняет корутину из синхронной Celery-задачи.

    Каждый вызов — новый event loop (asyncio.run). Соединения asyncpg привязаны
    к loop, в котором созданы, поэтому пул движка закрывается в том же loop:
    иначе следующая задача получит «attached to a different loop».
    """
    async def runner() -> T:
        try:
            return await coro
        finally:
            await engine.dispose()

    return asyncio.run(runner())


async def _with_resources(func: Callable[[AsyncSession, Redis], Awaitable[T]]) -> T:
    async with SessionLocal() as session, make_redis() as redis:
        return await func(session, redis)


def _dump(results: list[FetchResult]) -> list[dict]:
    return [result.model_dump() for result in results]


RETRY_OPTIONS = dict(
    autoretry_for=RETRY_ON,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
)


@celery_app.task(name='collect_sites', **RETRY_OPTIONS)
def collect_sites_task() -> list[dict]:
    return _dump(run_async(_with_resources(collect_sites)))


@celery_app.task(name=TELEGRAM_TASK, **RETRY_OPTIONS)
def collect_channels_task() -> list[dict]:
    """Идёт в отдельную очередь: одну TG-сессию нельзя открывать из нескольких процессов."""
    return _dump(run_async(_with_resources(collect_channels)))


@celery_app.task(name='collect_source', **RETRY_OPTIONS)
def collect_source_task(source_id: int) -> dict | None:
    """Собирает один источник. Ставить в очередь через enqueue_source()."""
    async def job(session: AsyncSession, redis: Redis) -> FetchResult | None:
        source = await session.get(Source, source_id)
        if source is None or not source.enabled:
            logger.warning('Источник %s не найден или выключен', source_id)
            return None
        return await collect_source(session, redis, source)

    result = run_async(_with_resources(job))
    return result.model_dump() if result else None


def enqueue_source(source: Source):
    """Ставит сбор одного источника в очередь; Telegram — в очередь TG-воркера."""
    queue = TELEGRAM_QUEUE if source.type is SourceType.tg else None
    return collect_source_task.apply_async(args=[source.id], queue=queue)


@celery_app.task(name='run-pipeline')
def run_pipeline_task() -> None:
    """Запускается по расписанию beat: сайты и Telegram собираются параллельно в своих очередях."""
    group(collect_sites_task.s(), collect_channels_task.s()).apply_async()
    
#TODO создать @celery_app_task() generate_post_task() - собирает новости, генерирует пост и сохраняет в БД
@celery_app.task(name='generate_post')
async def generate_post_celery(session:AsyncSession):
    id_post=await publish_post(generate_post(session=session))
    return id_post

            