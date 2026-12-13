from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.models.models import PostStatus, SourceType
from app.utils import normalize_source_url
from typing import Any



class KeywordCreate(BaseModel):
    word: str = Field(min_length=1, max_length=255)


class KeywordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    word: str