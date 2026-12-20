import unittest
from unittest.mock import Mock, patch

from app.core.config import settings
from app.telegram.publisher import (
    TelegramPublishError,
    _publish_with_bot_api,
    publish_post,
)


class BotApiPublisherTests(unittest.IsolatedAsyncioTestCase):
    async def test_publish_with_bot_api_success(self):
        response = Mock()
        response.ok = True
        response.status_code = 200
        response.text = "ok"
        response.json.return_value = {
            "ok": True,
            "result": {"message_id": 42},
        }

        with (
            patch.object(settings, "tg_bot_token", "123:test-token"),
            patch.object(settings, "tg_channel", "@my_channel"),
            patch(
                "app.telegram.publisher.requests.post", return_value=response
            ) as post,
        ):
            message_id = await publish_post("<b>Тест</b>")

        self.assertEqual(message_id, 42)
        post.assert_called_once()
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["chat_id"], "@my_channel")
        self.assertEqual(payload["text"], "<b>Тест</b>")
        self.assertEqual(payload["parse_mode"], "HTML")

    async def test_publish_with_bot_api_rejects_error_response(self):
        response = Mock()
        response.ok = True
        response.status_code = 400
        response.text = "Bad Request"
        response.json.return_value = {
            "ok": False,
            "description": "Bot was kicked from the channel",
        }

        with (
            patch.object(settings, "tg_bot_token", "123:test-token"),
            patch.object(settings, "tg_channel", "@my_channel"),
            patch("app.telegram.publisher.requests.post", return_value=response),
            self.assertRaises(TelegramPublishError) as ctx,
        ):
            await publish_post("Тест")

        self.assertIn("kicked", str(ctx.exception))

    async def test_bot_api_requires_channel(self):
        with (
            patch.object(settings, "tg_bot_token", "123:test-token"),
            patch.object(settings, "tg_channel", ""),
            self.assertRaises(TelegramPublishError) as ctx,
        ):
            await _publish_with_bot_api("Тест")

        self.assertIn("TG_CHANNEL", str(ctx.exception))

    async def test_publish_without_bot_token_uses_telethon_fallback(self):
        with (
            patch.object(settings, "tg_bot_token", ""),
            patch(
                "app.telegram.publisher._publish_with_telethon", return_value=55
            ) as telethon,
        ):
            message_id = await publish_post("Тест")

        self.assertEqual(message_id, 55)
        telethon.assert_called_once_with("Тест")


if __name__ == "__main__":
    unittest.main()
