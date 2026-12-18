from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.domain.enums import PostStatus, SourceType
from app.domain.sources import normalize_source_url
from typing import Any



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
    news_ids: list[str] = Field(default_factory=list)