from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.models.models import PostStatus, SourceType
from app.utils import normalize_source_url
from typing import Any
from app.schemas.news import NewsItemRead

class PostCreate(BaseModel):
    news_id: str = Field(min_length=1)


class PostUpdate(BaseModel):
    status: PostStatus
    published_at: AwareDatetime | None = None


class PostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    news_id: str
    status: PostStatus
    published_at: AwareDatetime | None


class PostWithNews(PostRead):
    """Пост вместе с новостью.

    С AsyncSession связь нужно подгрузить заранее:
    select(Post).options(selectinload(Post.news)) — иначе будет MissingGreenlet.
    """
    news: NewsItemRead
    
    
    