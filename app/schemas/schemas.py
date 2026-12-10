from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.models.models import PostStatus, SourceType
from app.utils import normalize_source_url
from typing import Any
class SourceBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    type: SourceType
    name: str = Field(min_length=1, max_length=255)
    url: str = Field(min_length=1, max_length=1024)
    enabled: bool = True


class SourceCreate(SourceBase):
    @model_validator(mode='after')
    def check_url_matches_type(self) -> 'SourceCreate':
        self.url = normalize_source_url(self.type, self.url)
        return self


class SourceUpdate(BaseModel):
    """PATCH: передаются только изменяемые поля.

    В эндпоинте используйте data.model_dump(exclude_none=True) — оба поля
    в БД NOT NULL, поэтому null трактуем как «не менять».
    Тип и url не меняются: для этого источник пересоздают.
    """
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    enabled: bool | None = None


class SourceRead(SourceBase):
    model_config = ConfigDict(from_attributes=True)

    id: int


# ---------- NewsItem ----------

class NewsItemBase(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=1024)
    url: str | None = Field(default=None, max_length=1024)
    summary: str
    source: str = Field(min_length=1, max_length=255)
    # Колонка timestamptz: требуем дату с часовым поясом, иначе время «поплывёт».
    published_at: AwareDatetime
    raw_text: str | None = None


class NewsItemCreate(NewsItemBase):
    # id формирует парсер (например, хэш url или "<канал>:<id сообщения>").
    id: str = Field(min_length=1)


class NewsItemRead(NewsItemBase):
    model_config = ConfigDict(from_attributes=True)

    id: str

class FetchResult(BaseModel):
    source: str
    found: int = Field(description='Сколько записей вернул парсер')
    saved: int = Field(description='Сколько новых сохранили после дедупликации')
# ---------- Post ----------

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
    
    
    
#keywords
class KeywordCreate(BaseModel):
    word: str = Field(min_length=1, max_length=255)


class KeywordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    word: str
#tasks
class TaskStarted(BaseModel):
    task_id: str


class TaskStatus(BaseModel):
    task_id: str
    state: str
    result: Any = None
    error: str | None = None


class FilterSettings(BaseModel):
    keywords: list[str]
    languages: list[str]
    sources: list[str]