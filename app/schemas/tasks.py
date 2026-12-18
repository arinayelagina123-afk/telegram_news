from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.domain.enums import PostStatus, SourceType
from app.domain.sources import normalize_source_url
from typing import Any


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
