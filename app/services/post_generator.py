import logging
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.generator import generate_post as generate_ai_post
from app.core.config import settings
from app.domain.enums import PostStatus
from app.domain.news import filter_news
from app.exceptions.exceptions import AIError
from app.infrastructure.redis_claims import claim_news, forget_news
from app.models.models import NewsItem, Post
from app.repositories.news import _get_new
from app.schemas.news import NewsItemCreate

logger = logging.getLogger(__name__)


async def generate_post(session: AsyncSession, news_id: str | None = None):
    """Generate text for one unposted news item; publication is a separate task."""
    news = await _get_new(session, news_id)
    if news is None:
        return None
    result = await generate_ai_post(
        NewsItemCreate.model_validate(news, from_attributes=True)
    )
    return news, result


GENERATE_CLAIM_TTL = 700


async def select_news(session: AsyncSession, source_names: list[str]) -> list[str]:
    """Return fresh news IDs from the sources that have no post."""
    if not source_names:
        return []
    since = datetime.now(UTC) - timedelta(hours=settings.parse_since_hours)
    stmt = (
        select(NewsItem)
        .where(
            NewsItem.source.in_(source_names),
            NewsItem.published_at >= since,
            ~NewsItem.posts.any(),
        )
        .order_by(NewsItem.published_at.desc())
    )
    news = (await session.scalars(stmt)).all()
    relevant = filter_news(
        [NewsItemCreate.model_validate(item, from_attributes=True) for item in news],
        languages=settings.filter_languages_list,
        sources=settings.filter_sources_list,
    )
    return [item.id for item in relevant[: settings.generate_batch_size]]


async def _generate_one(
    session: AsyncSession, news_id: str, instruction: str | None = None
) -> int | None:
    news = await session.get(NewsItem, news_id)
    if news is None:
        return None
    if await session.scalar(select(Post.id).where(Post.news_id == news_id).limit(1)):
        return None

    completion = await generate_ai_post(
        NewsItemCreate.model_validate(news, from_attributes=True),
        instruction=instruction,
    )
    post = Post(
        news_id=news_id,
        generated_text=completion.text or None,
        content=completion.text or "",
        status=PostStatus.generated if completion.text else PostStatus.failed,
    )
    session.add(post)
    await session.commit()
    if not completion.text:
        logger.error("Новость %s: модель вернула пустой текст", news_id)
        return None
    return post.id


async def generate_posts(
    session: AsyncSession,
    redis: Redis,
    news_ids: list[str],
    instruction: str | None = None,
) -> list[int]:
    """Generate posts for IDs, using Redis to prevent concurrent generation."""
    post_ids: list[int] = []
    for news_id in news_ids:
        claim_id = f"generate:{news_id}"
        token = await claim_news(redis, claim_id, GENERATE_CLAIM_TTL)
        if token is None:
            continue
        try:
            post_id = await _generate_one(session, news_id, instruction)
        except AIError as exc:
            logger.error("Генерация остановлена на новости %s: %s", news_id, exc)
            break
        finally:
            await forget_news(redis, claim_id, token)
        if post_id is not None:
            post_ids.append(post_id)
    logger.info("Сгенерировано постов: %d из %d", len(post_ids), len(news_ids))
    return post_ids
