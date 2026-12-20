from pydantic import BaseModel, Field, model_validator


class GenerateRequest(BaseModel):
    news_id: str | None = Field(
        default=None, description="ID новости для генерации и сохранения поста"
    )
    text: str | None = Field(
        default=None, min_length=1, description="Текст для разовой проверки генерации"
    )
    instruction: str | None = Field(
        default=None,
        max_length=2000,
        description="Своя формулировака задачи вместо промпта из ТЗ",
    )

    @model_validator(mode="after")
    def _one_source(self) -> "GenerateRequest":
        if (self.news_id is None) == (self.text is None):
            raise ValueError("Передайте ровно одно из полей: news_id или text")
        return self


class GenerateResponse(BaseModel):
    text: str
    model: str
    prompt_token: int
    completion_tokens: int
