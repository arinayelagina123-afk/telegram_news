from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Keyword


async def _get_keyword(session: AsyncSession, keyword_id: int) -> Keyword | None:
    return await session.get(Keyword, keyword_id)
