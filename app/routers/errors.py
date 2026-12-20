from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session

router = APIRouter(
    prefix="/api"
)  # группа эндпоинтов; prefix добавится ко всем путям ниже

SessionDep = Annotated[
    AsyncSession, Depends(get_session)
]  # «параметр-сессия»: FastAPI вызовет get_session сам


async def _commit_or_409(session: AsyncSession, detail: str) -> None:
    """Коммит с понятной ошибкой вместо 500, если нарушен unique-индекс."""
    try:
        await session.commit()  # записать изменения в БД
    except IntegrityError:  # дубль url источника или слова
        await session.rollback()  # откатить транзакцию, сессия снова пригодна
        raise HTTPException(
            status.HTTP_409_CONFLICT, detail
        )  # 409 Conflict + текст ошибки клиенту
