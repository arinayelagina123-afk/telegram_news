import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.logging import setup_logging
from app.routers.extra import router as extra_router
from app.routers.keywords import router as keywords_router
from app.routers.sources import router as sources_router

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging("INFO")
    logger.info("API запущен")
    yield
    logger.info("API остановлен")


app = FastAPI(
    title="AI Telegram Post Generator",
    version="1.0.0",
    description=(
        "Сервис собирает новости с сайтов и из Телеграм каналов"
        "Генерирует посты через OpenAI и публикует их в канал"
    ),
    lifespan=lifespan,
)


@app.get("/")
def read_root():
    return {"status": "ok"}


app.include_router(
    keywords_router,
    prefix="/api/v1",
    tags=["keywords"],
)
app.include_router(
    sources_router,
    prefix="/api/v1",
    tags=["sources"],
)
app.include_router(
    extra_router,
    prefix="/api/v1",
)
