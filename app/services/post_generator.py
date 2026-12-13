#TODO собрать посты , сгенерировать пост
import asyncio
import logging
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.schemas.news import FetchResult, NewsItemCreate
from app.models.models import Source, SourceType
from app.news_parser.sites import SiteParseException, parse_site
from app.news_parser.telegram import parse_channel, parse_channels
from app.telegram.bot import TelegramNotConfigured
from app.utils import filter_news
from app.repositories.news import save_news, _get_new
from app.ai.generator import generate_post
logger = logging.getLogger(__name__)

async def generate_post(session: AsyncSession):
    news_item = await _get_new(session)
    if news_item is None:
        logger.info("No news item found to generate post.")
        return None
    post_content = await generate_post(news_item)
    return post_content
    
    