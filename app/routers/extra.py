from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette import status

from app.core.config import settings
from app.db.database import get_session
from app.infrastructure.redis_claims import make_redis
from app.infrastructure.task_logs import FAILURE_LOG_KEY
from app.models.models import Keyword, Source
from app.repositories.news import list_news, list_posts
from app.schemas.ai import GenerateRequest
from app.schemas.logs import LogEntry
from app.schemas.news import NewsItemRead
from app.schemas.post import PostWithNews
from app.schemas.tasks import FilterSettings, PublishRequest, TaskStarted, TaskStatus

router = APIRouter()
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post(
    "/pipeline-run",
    response_model=TaskStarted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["pipeline"],
)
async def pipeline_run():
    from app.celery_tasks.celery import run_pipeline_task

    async_result = run_pipeline_task.apply_async()
    return TaskStarted(task_id=async_result.id)


@router.post(
    "/publish",
    response_model=TaskStarted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["posts"],
)
async def publish_posts_endpoint(request: PublishRequest):
    from app.celery_tasks.celery import publish_posts_task

    async_result = publish_posts_task.apply_async(kwargs={"post_ids": request.post_ids})
    return TaskStarted(task_id=async_result.id)


@router.get("/tasks/{task_id}", response_model=TaskStatus, tags=["pipeline"])
async def get_task_status(task_id: str):
    from celery_worker import celery_app

    async_result = celery_app.AsyncResult(task_id)
    state = async_result.state
    result = async_result.result if state == "SUCCESS" else None
    error = str(async_result.result) if state == "FAILURE" else None

    return TaskStatus(task_id=task_id, state=state, result=result, error=error)


@router.get("/filters", response_model=FilterSettings, tags=["filters"])
async def get_filters(session: SessionDep):
    keywords = (
        await session.scalars(select(Keyword.word).order_by(Keyword.word))
    ).all()
    stmt = select(Source).order_by(Source.id)
    sources = (await session.scalars(stmt)).all()
    return FilterSettings(
        keywords=list(keywords),
        languages=settings.filter_languages_list,
        sources=[source.name for source in sources],
    )


@router.post(
    "/generate",
    response_model=TaskStarted,
    status_code=status.HTTP_202_ACCEPTED,
    tags=["posts"],
)
async def generate_post_endpoint(request: GenerateRequest):
    from app.celery_tasks.celery import manual_generate_post_task

    async_result = manual_generate_post_task.apply_async(args=[request.model_dump()])
    return TaskStarted(task_id=async_result.id)


@router.get("/logs/", response_model=list[LogEntry], tags=["logs"])
async def read_error_logs(limit: int = Query(default=50, ge=1, le=100)):
    async with make_redis() as redis:
        records = await redis.lrange(FAILURE_LOG_KEY, 0, limit - 1)
    return [LogEntry.model_validate_json(record) for record in records]


@router.get("/posts/", response_model=list[PostWithNews], tags=["posts"])
async def read_posts(
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return await list_posts(session, limit=limit, offset=offset)


@router.get("/news/", response_model=list[NewsItemRead], tags=["news"])
async def read_news(
    session: SessionDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    source: str | None = Query(default=None, min_length=1),
):
    return await list_news(session, limit=limit, offset=offset, source=source)
