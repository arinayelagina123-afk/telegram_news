from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Source


async def _get_source(session: AsyncSession, source_id: int) -> Source | None:
    return await session.get(Source, source_id)
