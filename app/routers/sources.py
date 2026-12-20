import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.database import get_session
from app.domain.enums import SourceType
from app.domain.sources import normalize_source_url
from app.models.models import Source
from app.repositories.sources import _get_source
from app.routers.errors import _commit_or_409
from app.schemas.sources import SourceCreate, SourceRead, SourceUpdate

logger = logging.getLogger(__name__)
router = APIRouter()
SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def _require_source(session: AsyncSession, source_id: int) -> Source:
    source = await _get_source(session, source_id)
    if source is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Источник не найден")
    return source


@router.get(
    "/sources/",
    response_model=list[SourceRead],
    tags=["sources"],
)
async def list_sources(
    session: SessionDep,
    type: SourceType | None = None,
    enabled: bool | None = None,
):
    """Список источников с фильтрами по типу и активности."""
    stmt = select(Source).order_by(Source.id)
    if type is not None:
        stmt = stmt.where(Source.type == type)
    if enabled is not None:
        stmt = stmt.where(Source.enabled == enabled)
    return (await session.scalars(stmt)).all()


@router.post(
    "/sources/",
    response_model=SourceRead,
    status_code=status.HTTP_201_CREATED,
    tags=["sources"],
)
async def create_source(data: SourceCreate, session: SessionDep):
    source = Source(**data.model_dump())
    session.add(source)
    await _commit_or_409(session, "Источник с таким url уже существует")
    return source


@router.get("/sources/{source_id}", response_model=SourceRead, tags=["sources"])
async def get_source(source_id: int, session: SessionDep):
    return await _require_source(session, source_id)


@router.patch("/sources/{source_id}", response_model=SourceRead, tags=["sources"])
async def update_source(source_id: int, data: SourceUpdate, session: SessionDep):
    source = await _require_source(session, source_id)
    changes = data.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )
    for field, value in changes.items():
        setattr(source, field, value)

    if {"type", "url"} & changes.keys():
        try:
            source.url = normalize_source_url(source.type, source.url)
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))

    await _commit_or_409(session, "Источник с таким url уже существует")
    return source


@router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["sources"],
)
async def delete_source(source_id: int, session: SessionDep):
    source = await _require_source(session, source_id)
    await session.delete(source)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
