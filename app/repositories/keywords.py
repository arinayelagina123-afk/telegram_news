from typing import Annotated  # Annotated[тип, метаданные] — так FastAPI описывает зависимости
from fastapi import APIRouter, Depends, HTTPException, Response, status  # status — константы HTTP-кодов
from sqlalchemy.ext.asyncio import AsyncSession  # тип сессии для аннотаций
from app.models import Keyword, Source,get_session
from app.routers.errors import _commit_or_409


SessionDep = Annotated[AsyncSession, Depends(get_session)]

async def _get_keyword(session: AsyncSession, keyword_id: int) -> Keyword:
    keyword = await session.get(Keyword, keyword_id) 
    if keyword is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ключевое слово не найдено")
    return keyword