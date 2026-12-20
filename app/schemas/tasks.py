from typing import Any

from pydantic import BaseModel, Field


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


class PublishRequest(BaseModel):
    post_ids: list[int] | None = Field(default=None, min_length=1)
