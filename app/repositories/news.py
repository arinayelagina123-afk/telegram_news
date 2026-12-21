import logging

from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain.enums import PostStatus
from app.domain.news import content_hash, title_hash
from app.infrastructure.redis_claims import claim_news, forget_news
from app.models.models import NewsItem, Post
from app.schemas.news import NewsItemCreate

logger = logging.getLogger(__name__)


async def _claim_all(
    redis: Redis | None, items: list[NewsItemCreate]
) -> tuple[list[NewsItemCreate], dict[str, str]]:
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
        logger.warning("Redis недоступен, проверяем дубли в PostgreSQL: %s", exc)
        return items, claims
    return [item for item in items if item.id in claims], claims


async def _release_all(redis: Redis | None, claims: dict[str, str]) -> None:
    if redis is None:
        return
    for item_id, token in claims.items():
        try:
            await forget_news(redis, item_id, token)
        except RedisError as exc:
            logger.warning("Не удалось снять блокировку новости %s: %s", item_id, exc)


async def save_news_with_ids(
    session: AsyncSession, redis: Redis | None, items: list[NewsItemCreate]
) -> list[str]:
    """Persist unique items and return IDs that were actually inserted."""
    unique = list({item.id: item for item in items}.values())
    fresh, claims = await _claim_all(redis, unique)
    try:
        if not fresh:
            return []
        stmt = (
            pg_insert(NewsItem)
            .values(
                [
                    {
                        **item.model_dump(),
                        "title_hash": title_hash(item.title),
                        "content_hash": content_hash(item.raw_text, item.summary),
                    }
                    for item in fresh
                ]
            )
            .on_conflict_do_nothing()
            .returning(NewsItem.id)
        )
        try:
            inserted = (await session.scalars(stmt)).all()
            await session.commit()
        except BaseException:
            await session.rollback()
            raise
        inserted_ids = set(inserted)
        for item in fresh:
            if item.id in inserted_ids or not item.summary:
                continue
            item_content_hash = content_hash(item.raw_text, item.summary)
            duplicate_content = await session.scalar(
                select(NewsItem.id).where(
                    NewsItem.content_hash == item_content_hash,
                    NewsItem.id != item.id,
                )
            )
            if duplicate_content is not None:
                continue
            update_stmt = (
                update(NewsItem)
                .where(NewsItem.id == item.id, NewsItem.summary == "")
                .values(summary=item.summary, content_hash=item_content_hash)
            )
            result = await session.execute(update_stmt)
            if result.rowcount:
                await session.commit()
        return list(inserted)
    finally:
        # После коммита дубли отсекает PostgreSQL, держать блокировки до TTL незачем.
        await _release_all(redis, claims)


async def save_news(
    session: AsyncSession, redis: Redis | None, items: list[NewsItemCreate]
) -> int:
    """Save news and return the number of inserted records."""
    return len(await save_news_with_ids(session, redis, items))


async def _get_new(
    session: AsyncSession, news_id: str | None = None
) -> NewsItem | None:
    if news_id:
        existing_post = await session.scalar(
            select(Post).where(Post.news_id == news_id).limit(1)
        )
        if existing_post is not None:
            return None
        return await session.get(NewsItem, news_id)

    stmt = (
        select(NewsItem)
        .where(~NewsItem.posts.any())
        .order_by(NewsItem.published_at.desc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def get_post_by_news_id(session: AsyncSession, news_id: str) -> Post | None:
    return await session.scalar(select(Post).where(Post.news_id == news_id).limit(1))


async def list_posts(
    session: AsyncSession, *, limit: int = 50, offset: int = 0
) -> list[Post]:
    stmt = (
        select(Post)
        .options(selectinload(Post.news))
        .order_by(Post.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list((await session.scalars(stmt)).all())


async def list_news(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    source: str | None = None,
) -> list[NewsItem]:
    stmt = (
        select(NewsItem)
        .order_by(NewsItem.published_at.desc())
        .offset(offset)
        .limit(limit)
    )
    if source:
        stmt = stmt.where(NewsItem.source == source)
    return list((await session.scalars(stmt)).all())


async def save_post(
    session: AsyncSession,
    news_id: str,
    content: str,
    status: PostStatus = PostStatus.generated,
    published_at=None,
    telegram_message_id: int | None = None,
) -> Post:
    post = Post(
        news_id=news_id,
        content=content,
        status=status,
        published_at=published_at,
        telegram_message_id=telegram_message_id,
        generated_text=content,
    )
    existing = await get_post_by_news_id(session, news_id)
    if existing is not None:
        return existing

    session.add(post)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        existing = await get_post_by_news_id(session, news_id)
        if existing is None:
            raise
        return existing
    await session.refresh(post)
    return post
