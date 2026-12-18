import asyncio
import logging
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, TypeVar
from celery import chain, chord, group
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError, RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession
from app.schemas.news import FetchResult, NewsItemCreate
from app.models.models import Keyword, NewsItem, Source
from app.domain.enums import PostStatus, SourceType
from app.db.database import SessionLocal, engine
from app.news_parser.sites import SiteParseException, parse_site
from app.news_parser.telegram import parse_channel, parse_channels
from app.telegram.bot import TelegramNotConfigured
from app.infrastructure.redis_claims import make_redis
from celery_worker import celery_app
from app.domain.news import filter_news
from app.services.news_aggregation import collect_sites, collect_channels, collect_source
from app.services.post_generator import select_news, generate_posts
from app.ai.generator import generate_post
from app.ai.openai_client import AIError
from app.telegram.publisher import publish_posts
from app.telegram.publisher import publish_posts
from app.exceptions.exceptions import PublishFloodWait

logger = logging.getLogger(__name__)
T = TypeVar('T')
TELEGRAM_TASK = 'collect_telegram'
TELEGRAM_QUEUE = 'collect_telegram'
RETRY_ON = (OSError, OperationalError, InterfaceError, RedisConnectionError)
COOLDOWN_KEY='publish:cooldown'
SENT_KEY='published:post:{}'
SENT_TTL = 30 * 86400

# Не меньше task_time_limit: блокировка не должна истечь, пока пост генерируется.
GENERATE_CLAIM_TTL = 700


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


@celery_app.task(name='enqueue-collected-news')
def enqueue_collected_news(collection_results: list[list[dict]]) -> dict:
    """Queue generation/publication for IDs newly inserted by collection."""
    news_ids = sorted({
        news_id
        for source_results in collection_results
        for source_result in source_results
        for news_id in source_result.get('news_ids', [])
    })
    if news_ids:
        signatures = [generate_post_task.s(news_id) for news_id in news_ids]
        chord(signatures, publish_posts_task.s()).apply_async()
    return {'queued': len(news_ids), 'news_ids': news_ids}


@celery_app.task(name='filter_news', **RETRY_OPTIONS)
def filter_news_task(collected: list[dict]) -> list[str]:
    names = [result['source'] for result in collected]

    async def job(session: AsyncSession, redis: Redis) -> list[str]:
        return await select_news(session, names)

    return run_async(_with_resources(job))


@celery_app.task(name='generate_post', **RETRY_OPTIONS)
def generate_post_task(news_ids: str | list[str] | None = None) -> dict:
    """Generate post(s) without publishing."""
    async def job(session: AsyncSession, redis: Redis) -> dict:
        if isinstance(news_ids, list):
            ids = news_ids
        elif isinstance(news_ids, str):
            ids = [news_ids]
        else:
            from app.repositories.news import _get_new
            news = await _get_new(session, None)
            ids = [news.id] if news else []
        post_ids = await generate_posts(session, redis, ids)
        return {'post_ids': post_ids}

    return run_async(_with_resources(job))


@celery_app.task(
    name='publish_posts',
    bind=True,
    autoretry_for=RETRY_ON,
    retry_backoff=True,
    max_retries=5,
)
def publish_posts_task(self, callback_result=None, post_ids: list[int] | None = None, force: bool = False) -> list[int]:
    try:
        return run_async(publish_posts(post_ids=post_ids, force=force))
    except PublishFloodWait as exc:
        raise self.retry(exc=exc, countdown=exc.seconds + 5)


@celery_app.task(name='run-pipeline')
def run_pipeline_task() -> str:
    """Collect sites and Telegram channels, then generate and publish new items."""
    collection_tasks = group(collect_sites_task.s(), collect_channels_task.s())
    result = chord(collection_tasks, enqueue_collected_news.s()).apply_async()
    return result.id
