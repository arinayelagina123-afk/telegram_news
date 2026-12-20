import unittest
from unittest.mock import AsyncMock, Mock, patch

from app.core.config import settings
from app.telegram import publisher


class PublisherRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_format_post_escapes_url_attribute(self):
        text = publisher.format_post("Тест", 'https://example.com/"x&y')

        self.assertIn('href="https://example.com/&quot;x&amp;y"', text)

    async def test_publish_post_uses_telethon_make_client(self):
        client = AsyncMock()
        client.is_user_authorized.return_value = True
        client.send_message.return_value = Mock(id=77)

        with (
            patch.object(settings, "tg_bot_token", ""),
            patch("app.telegram.bot.make_client", return_value=client),
        ):
            message_id = await publisher._publish_with_telethon("Тест")

        self.assertEqual(message_id, 77)
        client.connect.assert_awaited_once()
        client.disconnect.assert_awaited_once()

    async def test_publish_posts_uses_bot_api_when_token_is_configured(self):
        post = Mock()
        post.id = 12
        post.status = publisher.PostStatus.generated
        post.generated_text = "Готово"
        post.news = Mock(url="https://example.com")

        session = AsyncMock()
        session.scalar = AsyncMock(return_value=post)
        session.commit = AsyncMock()

        session_context = AsyncMock()
        session_context.__aenter__.return_value = session
        session_context.__aexit__.return_value = None

        redis = AsyncMock()
        redis.get = AsyncMock(return_value=None)
        redis.set = AsyncMock()
        redis_context = AsyncMock()
        redis_context.__aenter__.return_value = redis
        redis_context.__aexit__.return_value = None

        with (
            patch.object(settings, "tg_bot_token", "123:test"),
            patch.object(settings, "tg_channel", "@channel"),
            patch.object(settings, "publish_batch_size", 3),
            patch.object(publisher, "SessionLocal", return_value=session_context),
            patch.object(publisher, "make_redis", return_value=redis_context),
            patch.object(
                publisher, "publish_post", AsyncMock(return_value=88)
            ) as publish,
        ):
            published = await publisher.publish_posts(post_ids=[12])

        self.assertEqual(published, [12])
        publish.assert_awaited_once()
        self.assertEqual(post.telegram_message_id, 88)
        session.commit.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
