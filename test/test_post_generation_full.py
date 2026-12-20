import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch

from app.ai.generator import generate_post as generate_ai_post
from app.ai.openai_client import AICompletion
from app.models.models import NewsItem, Post, PostStatus
from app.repositories.news import _get_new, save_post
from app.services import post_generator


class GeneratePostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.news = NewsItem(
            id="site:test",
            title="Тестовая новость",
            summary="Короткое описание новости",
            source="Example",
            published_at=datetime(2026, 12, 13, tzinfo=UTC),
        )

    async def test_generate_ai_post_returns_clean_completion(self):
        completion = AICompletion(
            text="## Заголовок\n\n**Готовый текст**",
            model="test-model",
            prompt_token=10,
            completion_tokens=20,
        )

        with patch("app.ai.generator.complete", AsyncMock(return_value=completion)):
            result = await generate_ai_post(self.news)

        self.assertIn("Заголовок", result.text)
        self.assertNotIn("**", result.text)
        self.assertNotIn("##", result.text)

    async def test_post_service_returns_news_and_completion(self):
        completion = AICompletion(
            text="Готовый пост",
            model="test-model",
            prompt_token=5,
            completion_tokens=7,
        )

        with (
            patch.object(post_generator, "_get_new", AsyncMock(return_value=self.news)),
            patch.object(
                post_generator, "generate_ai_post", AsyncMock(return_value=completion)
            ),
        ):
            result = await post_generator.generate_post(AsyncMock(), "site:test")

        self.assertEqual(result[0], self.news)
        self.assertEqual(result[1].text, "Готовый пост")

    async def test_post_service_returns_none_without_news(self):
        with patch.object(post_generator, "_get_new", AsyncMock(return_value=None)):
            result = await post_generator.generate_post(AsyncMock())

        self.assertIsNone(result)

    async def test_save_post_commits_generated_content(self):
        session = AsyncMock()
        session.add = Mock()
        session.scalar = AsyncMock(return_value=None)

        result = await save_post(
            session, "site:test", "Готовый пост", telegram_message_id=42
        )

        session.add.assert_called_once()
        session.commit.assert_awaited_once()
        session.refresh.assert_awaited_once()
        self.assertEqual(result.content, "Готовый пост")
        self.assertEqual(result.status, PostStatus.generated)
        self.assertEqual(result.telegram_message_id, 42)

    async def test_save_post_returns_existing_post_without_duplicate_insert(self):
        existing = Post(
            id=7,
            news_id="site:test",
            content="Уже сгенерирован",
            status=PostStatus.generated,
        )
        session = AsyncMock()
        session.add = Mock()
        session.scalar = AsyncMock(return_value=existing)

        result = await save_post(session, "site:test", "Новый текст")

        self.assertEqual(result, existing)
        session.add.assert_not_called()
        session.commit.assert_not_awaited()

    async def test_explicit_news_id_is_blocked_when_post_exists(self):
        session = AsyncMock()
        session.scalar = AsyncMock(
            return_value=Post(
                id=7,
                news_id="site:test",
                content="Уже сгенерирован",
                status=PostStatus.generated,
            )
        )

        result = await _get_new(session, "site:test")

        self.assertIsNone(result)

    async def test_explicit_news_id_returns_news_without_post(self):
        session = AsyncMock()
        session.scalar = AsyncMock(return_value=None)
        session.get = AsyncMock(return_value=self.news)

        result = await _get_new(session, "site:test")

        self.assertEqual(result, self.news)


if __name__ == "__main__":
    unittest.main()
