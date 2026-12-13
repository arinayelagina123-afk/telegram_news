from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from starlette import status
from app.db.database import get_session
from app.models.models import Keyword,TaskStatus,TaskStarted,FilterSettings
import logging
from app.routers.errors import _commit_or_409
from app.schemas.schemas import KeywordCreate, KeywordRead
from app.repositories.keywords import _get_keyword
from app.core.config import settings
from app.telegram.publisher import publish_post
from app.services.post_generator import generate_post
from telethon.errors import RPCError
logger = logging.getLogger(__name__)
router = APIRouter()
SessionDep = Annotated[AsyncSession, Depends(get_session)] 


@router.post("/pipeline-run", response_model=TaskStarted,
             status_code=status.HTTP_202_ACCEPTED, tags=["pipeline"])
async def pipeline_run():
    """Ставит Celery-задачу в очередь и возвращает её task_id."""
    from app.tasks_selery.celery import run_pipeline_task

    async_result = run_pipeline_task.apply_async()
    return TaskStarted(task_id=async_result.id)


@router.get("/tasks/{task_id}", response_model=TaskStatus, tags=["pipeline"])
async def get_task_status(task_id: str):
    """Возвращает текущее состояние Celery-задачи по task_id."""
    from celery_worker import celery_app

    async_result = celery_app.AsyncResult(task_id)
    state = async_result.state
    result = async_result.result if state == "SUCCESS" else None
    error = str(async_result.result) if state == "FAILURE" else None

    return TaskStatus(
        task_id=task_id,
        state=state,
        result=result,
        error=error,
    )


@router.get("/filters", response_model=FilterSettings, tags=["filters"])
async def get_filters(session: SessionDep):
    """Возвращает ключевые слова из БД и остальные настройки из env-конфига."""
    keywords = (
        await session.scalars(select(Keyword.word).order_by(Keyword.word))
    ).all()

    return FilterSettings(
        keywords=list(keywords),
        languages=settings.filter_languages_list,
        sources=settings.filter_sources_list,
    )
    
#TODO /generate - генерирует пост
@router.get("/generate")
async def generate_post(session: SessionDep):
    try:
        id_post=await publish_post(generate_post(session=session))
        return id_post
    except RPCError:
        raise HTTPException(500,detail='Не удалось опубликовать пост')
        