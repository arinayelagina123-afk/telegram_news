from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from app.domain.enums import PostStatus, SourceType
from app.domain.sources import normalize_source_url
from typing import Any

class GenerateRequest(BaseModel):
    news_id: str = Field(default=None, description='id новости')
    text: str
    instruction: str | None = Field(
        default=None,
        max_length=2000,
        description='Своя формулировака задачи вместо промпта из ТЗ'
    )
    @model_validator(mode='after')
    def _one_source(self) -> "GenerateRequest":
        if (self.news_id is None) or (self.text is None):
            raise ValueError('Передайте ровно одно из полей')
        return self


class GenerateResponse(BaseModel):
    text: str
    model: str
    prompt_token: int
    completion_tokens: int