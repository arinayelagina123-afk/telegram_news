from pydantic import AwareDatetime, BaseModel, ConfigDict

from app.domain.enums import PostStatus
from app.schemas.news import NewsItemRead


class PostRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    news_id: str
    content: str
    generated_text: str | None = None
    telegram_message_id: int | None = None
    status: PostStatus
    published_at: AwareDatetime | None = None


class PostWithNews(PostRead):
    news: NewsItemRead
