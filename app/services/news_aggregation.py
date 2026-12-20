import asyncio
import inspect
import logging
from typing import Any

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.domain.news import filter_news
from app.models.models import Keyword, Source, SourceType
from app.news_parser.sites import SiteParseException, parse_site
from app.news_parser.telegram import parse_channel, parse_channels
from app.repositories.news import save_news_with_ids
from app.schemas.news import FetchResult, NewsItemCreate
from app.telegram.bot import TelegramNotConfigured

logger = logging.getLogger(__name__)

SITE_CONCURRENCY = 5

# ---------------------------------------------------------------- сбор


async def _enabled_sources(session: AsyncSession, type_: SourceType) -> list[Source]:
    stmt = (
        select(Source)
        .where(Source.enabled.is_(True), Source.type == type_)
        .order_by(Source.id)
    )
    return list((await session.scalars(stmt)).all())


async def _store(
    session: AsyncSession,
    redis: Redis | None,
    source: Source,
    items: list[NewsItemCreate],
) -> FetchResult:
    """Фильтрует и сохраняет то, что вернул парсер одного источника."""
    try:
        call_result: Any = session.scalars(select(Keyword).order_by(Keyword.word))
        if inspect.isawaitable(call_result):
            call_result = await call_result
        all_result = call_result.all()
        if inspect.isawaitable(all_result):
            all_result = await all_result
        keywords = list(all_result)
    except (AttributeError, TypeError):
        keywords = []
    relevant = filter_news(
        items,
        languages=settings.filter_languages_list,
        sources=settings.filter_sources_list,
        keywords=keywords or None,
    )
    news_ids = await save_news_with_ids(session, redis, relevant)
    saved = len(news_ids)
    logger.info(
        "%s: найдено %d, после фильтра %d, сохранено %d",
        source.name,
        len(items),
        len(relevant),
        saved,
    )
    return FetchResult(
        source=source.name, found=len(items), saved=saved, news_ids=news_ids
    )


async def collect_source(
    session: AsyncSession, redis: Redis | None, source: Source
) -> FetchResult:
    """Разбирает один источник, фильтрует и сохраняет найденные новости."""
    if source.type is SourceType.site:
        items = await parse_site(source)
    elif source.type is SourceType.tg:
        items = await parse_channel(source)
    else:
        raise ValueError(f"Неизвестный тип источника: {source.type!r}")
    return await _store(session, redis, source, items)


async def collect_sites(
    session: AsyncSession, redis: Redis | None
) -> list[FetchResult]:
    """Собирает все включённые сайты.

    Сайты качаются параллельно (не больше SITE_CONCURRENCY сразу), а сохраняются
    по очереди: AsyncSession нельзя использовать из нескольких корутин одновременно.
    Ошибка одного сайта не останавливает остальные.
    """
    sources = await _enabled_sources(session, SourceType.site)
    semaphore = asyncio.Semaphore(SITE_CONCURRENCY)

    async def parse(source: Source) -> list[NewsItemCreate]:
        async with semaphore:
            return await parse_site(source)

    parsed = await asyncio.gather(*(parse(s) for s in sources), return_exceptions=True)

    results: list[FetchResult] = []
    for source, items in zip(sources, parsed):
        if isinstance(items, SiteParseException):
            logger.warning("Сайт %s пропущен: %s", source.name, items)
            continue
        if isinstance(items, BaseException):
            logger.error("Сайт %s: ошибка парсера", source.name, exc_info=items)
            continue
        results.append(await _store(session, redis, source, items))
    return results


async def collect_channels(
    session: AsyncSession, redis: Redis | None
) -> list[FetchResult]:
    """Собирает все включённые Telegram-каналы одним подключением клиента.

    Если Telegram не настроен, пишет предупреждение и ничего не делает:
    иначе задача по расписанию падала бы каждые N минут.
    """
    sources = await _enabled_sources(session, SourceType.tg)
    if not sources:
        return []
    try:
        parsed = await parse_channels(sources)
    except TelegramNotConfigured as exc:
        logger.warning("Telegram-каналы пропущены: %s", exc)
        return []
    return [
        await _store(session, redis, source, parsed.get(source.id, []))
        for source in sources
    ]
