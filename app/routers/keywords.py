import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.db.database import get_session
from app.models.models import Keyword
from app.repositories.keywords import _get_keyword
from app.routers.errors import _commit_or_409
from app.schemas.keywords import KeywordCreate, KeywordRead

logger = logging.getLogger(__name__)
router = APIRouter()
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/keywords/", response_model=list[KeywordRead], tags=["keywords"])
async def list_keywords(session: SessionDep):
    return (await session.scalars(select(Keyword).order_by(Keyword.word))).all()


async def _require_keyword(session: AsyncSession, keyword_id: int) -> Keyword:
    keyword = await _get_keyword(session, keyword_id)
    if keyword is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Ключевое слово не найдено")
    return keyword


@router.post(
    "/keywords/",
    response_model=KeywordRead,
    status_code=status.HTTP_201_CREATED,
    tags=["keywords"],
)
async def create_keyword(data: KeywordCreate, session: SessionDep):
    keyword = Keyword(word=data.word)
    session.add(keyword)
    await _commit_or_409(session, f"Слово «{data.word}» уже есть")
    return keyword


@router.patch("/keywords/{keyword_id}", response_model=KeywordRead, tags=["keywords"])
async def update_keyword(keyword_id: int, data: KeywordCreate, session: SessionDep):
    keyword = await _require_keyword(session, keyword_id)
    keyword.word = data.word
    await _commit_or_409(session, f"Слово «{data.word}» уже есть")
    return keyword


@router.delete(
    "/keywords/{keyword_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["keywords"],
)
async def delete_keyword(keyword_id: int, session: SessionDep):
    keyword = await _require_keyword(session, keyword_id)
    await session.delete(keyword)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
