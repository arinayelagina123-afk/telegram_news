from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.domain.enums import PostStatus, SourceType
from app.domain.sources import normalize_source_url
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
