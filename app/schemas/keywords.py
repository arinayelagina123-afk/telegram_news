from pydantic import BaseModel, ConfigDict, Field


class KeywordCreate(BaseModel):
    word: str = Field(min_length=1, max_length=255)


class KeywordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    word: str
