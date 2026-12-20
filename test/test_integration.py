import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient

from app.db.database import get_session
from app.main import app
from app.models.models import Keyword, NewsItem, Post, PostStatus, Source, SourceType


class ApiIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.session = AsyncMock()

        def assign_id(obj):
            if getattr(obj, "id", None) is None:
                obj.id = 1

        self.session.add = Mock(side_effect=assign_id)
        self.session.delete = AsyncMock()
        self.session.commit = AsyncMock()

        async def override_session():
            yield self.session

        app.dependency_overrides[get_session] = override_session
        self.client = TestClient(app)

    def tearDown(self):
        app.dependency_overrides.clear()
        self.client.close()

    def test_openapi_documents_routes(self):
        response = self.client.get("/openapi.json")

        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        self.assertIn("/api/v1/sources/", paths)
        self.assertIn("/api/v1/keywords/", paths)
        self.assertIn("/api/v1/pipeline-run", paths)
        self.assertIn("/api/v1/generate", paths)
        self.assertIn("/api/v1/logs/", paths)
        self.assertIn("/api/v1/news/", paths)
        self.assertIn("/api/v1/publish", paths)

    def test_root_reports_health_status(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_list_keywords_through_http(self):
        self.session.scalars.return_value = Mock(
            all=Mock(
                return_value=[
                    Keyword(id=1, word="экономика"),
                ]
            )
        )

        response = self.client.get("/api/v1/keywords/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"id": 1, "word": "экономика"}])

    def test_create_source_through_http(self):
        with patch("app.routers.sources._commit_or_409", AsyncMock()) as commit:
            response = self.client.post(
                "/api/v1/sources/",
                json={
                    "type": "site",
                    "name": "Example",
                    "url": "https://example.com/rss.xml",
                    "enabled": True,
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["name"], "Example")
        commit.assert_awaited_once()

    def test_create_keyword_through_http(self):
        with patch("app.routers.keywords._commit_or_409", AsyncMock()) as commit:
            response = self.client.post("/api/v1/keywords/", json={"word": "экономика"})

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["word"], "экономика")
        commit.assert_awaited_once()

    def test_create_source_rejects_invalid_telegram_url(self):
        response = self.client.post(
            "/api/v1/sources/",
            json={
                "type": "tg",
                "name": "Telegram",
                "url": "javascript:bad",
                "enabled": True,
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_pipeline_run_through_http(self):
        async_result = Mock(id="pipeline-http-id")

        with patch(
            "app.celery_tasks.celery.run_pipeline_task.apply_async",
            return_value=async_result,
        ):
            response = self.client.post("/api/v1/pipeline-run")

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), {"task_id": "pipeline-http-id"})

    def test_generate_through_http(self):
        async_result = Mock(id="generate-http-id")

        with patch(
            "app.celery_tasks.celery.manual_generate_post_task.apply_async",
            return_value=async_result,
        ):
            response = self.client.post(
                "/api/v1/generate",
                json={
                    "news_id": "site:test",
                    "instruction": "Сделай кратко",
                },
            )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), {"task_id": "generate-http-id"})

    def test_publish_through_http(self):
        async_result = Mock(id="publish-http-id")

        with patch(
            "app.celery_tasks.celery.publish_posts_task.apply_async",
            return_value=async_result,
        ) as apply_async:
            response = self.client.post("/api/v1/publish", json={"post_ids": [3, 5]})

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json(), {"task_id": "publish-http-id"})
        apply_async.assert_called_once_with(kwargs={"post_ids": [3, 5]})

    def test_news_history_through_http(self):
        published_at = datetime(2026, 12, 13, tzinfo=UTC)
        news = NewsItem(
            id="site:news",
            title="A news item",
            url="https://example.test/news",
            summary="Summary",
            source="Example",
            published_at=published_at,
            raw_text=None,
        )

        with patch(
            "app.routers.extra.list_news", AsyncMock(return_value=[news])
        ) as list_news:
            response = self.client.get("/api/v1/news/?limit=10&offset=2&source=Example")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["id"], "site:news")
        self.assertEqual(response.json()[0]["title"], "A news item")
        list_news.assert_awaited_once_with(
            self.session,
            limit=10,
            offset=2,
            source="Example",
        )

    def test_task_status_through_http(self):
        async_result = Mock(state="SUCCESS", result={"saved": 2})

        with patch("celery_worker.celery_app.AsyncResult", return_value=async_result):
            response = self.client.get("/api/v1/tasks/task-http-id")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["state"], "SUCCESS")
        self.assertEqual(response.json()["result"], {"saved": 2})

    def test_posts_history_through_http(self):
        published_at = datetime(2026, 12, 13, tzinfo=UTC)
        post = Post(
            id=3,
            news_id="site:history",
            content="Generated post",
            status=PostStatus.published,
            published_at=published_at,
            telegram_message_id=123,
            news=NewsItem(
                id="site:history",
                title="History item",
                url="https://example.test/history",
                summary="Summary",
                source="Example",
                published_at=published_at,
                raw_text=None,
            ),
        )

        with patch(
            "app.routers.extra.list_posts", AsyncMock(return_value=[post])
        ) as list_posts:
            response = self.client.get("/api/v1/posts/?limit=1&offset=0")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["content"], "Generated post")
        self.assertEqual(response.json()[0]["news"]["title"], "History item")
        list_posts.assert_awaited_once_with(self.session, limit=1, offset=0)

    def test_filters_through_http(self):
        self.session.scalars.side_effect = [
            Mock(all=Mock(return_value=["экономика", "политика"])),
            Mock(
                all=Mock(
                    return_value=[
                        Source(
                            id=1,
                            type=SourceType.site,
                            name="Example",
                            url="https://example.com/rss",
                            enabled=True,
                        ),
                    ]
                )
            ),
        ]

        response = self.client.get("/api/v1/filters")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["keywords"], ["экономика", "политика"])
        self.assertEqual(response.json()["sources"], ["Example"])


if __name__ == "__main__":
    unittest.main()
