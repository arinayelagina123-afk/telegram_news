import unittest
from unittest.mock import AsyncMock, Mock, patch

from fastapi import HTTPException

from app.models.models import Keyword, Source, SourceType
from app.repositories.keywords import _get_keyword
from app.repositories.sources import _get_source
from app.routers import extra, keywords, sources
from app.schemas.ai import GenerateRequest
from app.schemas.keywords import KeywordCreate
from app.schemas.sources import SourceCreate, SourceUpdate


class KeywordCrudTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_keywords(self):
        session = AsyncMock()
        session.scalars.return_value = Mock(
            all=Mock(
                return_value=[
                    Keyword(id=2, word="экономика"),
                    Keyword(id=1, word="политика"),
                ]
            )
        )

        result = await keywords.list_keywords(session)

        self.assertEqual([item.word for item in result], ["экономика", "политика"])

    async def test_create_keyword(self):
        session = AsyncMock()
        session.add = Mock()

        with patch.object(keywords, "_commit_or_409", AsyncMock()) as commit:
            result = await keywords.create_keyword(
                KeywordCreate(word="экономика"), session
            )

        self.assertEqual(result.word, "экономика")
        session.add.assert_called_once_with(result)
        commit.assert_awaited_once_with(session, "Слово «экономика» уже есть")

    async def test_update_keyword(self):
        keyword = Keyword(id=1, word="старое")
        session = AsyncMock()

        with (
            patch.object(keywords, "_get_keyword", AsyncMock(return_value=keyword)),
            patch.object(keywords, "_commit_or_409", AsyncMock()) as commit,
        ):
            result = await keywords.update_keyword(
                1, KeywordCreate(word="новое"), session
            )

        self.assertEqual(result.word, "новое")
        commit.assert_awaited_once_with(session, "Слово «новое» уже есть")

    async def test_delete_keyword(self):
        keyword = Keyword(id=1, word="экономика")
        session = AsyncMock()

        with patch.object(keywords, "_get_keyword", AsyncMock(return_value=keyword)):
            response = await keywords.delete_keyword(1, session)

        session.delete.assert_awaited_once_with(keyword)
        session.commit.assert_awaited_once()
        self.assertEqual(response.status_code, 204)

    async def test_get_keyword_not_found(self):
        session = AsyncMock()
        session.get.return_value = None

        self.assertIsNone(await _get_keyword(session, 99))

    async def test_update_keyword_not_found_returns_404(self):
        session = AsyncMock()
        session.get.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            await keywords.update_keyword(99, KeywordCreate(word="слово"), session)

        self.assertEqual(ctx.exception.status_code, 404)


class SourceCrudTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = Source(
            id=1,
            type=SourceType.site,
            name="Example",
            url="https://example.com/news",
            enabled=True,
        )

    async def test_list_sources_without_filters(self):
        session = AsyncMock()
        session.scalars.return_value = Mock(all=Mock(return_value=[self.source]))

        result = await sources.list_sources(session)

        self.assertEqual(result, [self.source])

    async def test_create_source(self):
        session = AsyncMock()
        session.add = Mock()
        data = SourceCreate(
            type=SourceType.site,
            name="Example",
            url="https://example.com/news",
            enabled=True,
        )

        with patch.object(sources, "_commit_or_409", AsyncMock()) as commit:
            result = await sources.create_source(data, session)

        self.assertEqual(result.url, "https://example.com/news")
        session.add.assert_called_once_with(result)
        commit.assert_awaited_once_with(session, "Источник с таким url уже существует")

    async def test_get_source(self):
        session = AsyncMock()

        with patch.object(sources, "_get_source", AsyncMock(return_value=self.source)):
            result = await sources.get_source(1, session)

        self.assertEqual(result, self.source)

    async def test_update_source(self):
        session = AsyncMock()

        with (
            patch.object(sources, "_get_source", AsyncMock(return_value=self.source)),
            patch.object(sources, "_commit_or_409", AsyncMock()) as commit,
        ):
            result = await sources.update_source(
                1,
                SourceUpdate(name="Изменённый источник", enabled=False),
                session,
            )

        self.assertEqual(result.name, "Изменённый источник")
        self.assertFalse(result.enabled)
        commit.assert_awaited_once_with(session, "Источник с таким url уже существует")

    async def test_update_source_url(self):
        session = AsyncMock()

        with (
            patch.object(sources, "_get_source", AsyncMock(return_value=self.source)),
            patch.object(sources, "_commit_or_409", AsyncMock()) as commit,
        ):
            result = await sources.update_source(
                1,
                SourceUpdate(url="https://example.org/news"),
                session,
            )

        self.assertEqual(result.url, "https://example.org/news")
        commit.assert_awaited_once()

    async def test_update_source_type_and_url(self):
        session = AsyncMock()

        with (
            patch.object(sources, "_get_source", AsyncMock(return_value=self.source)),
            patch.object(sources, "_commit_or_409", AsyncMock()) as commit,
        ):
            result = await sources.update_source(
                1,
                SourceUpdate(type=SourceType.tg, url="@news_channel"),
                session,
            )

        self.assertEqual(result.type, SourceType.tg)
        self.assertEqual(result.url, "https://t.me/news_channel")
        commit.assert_awaited_once()

    async def test_update_source_rejects_url_incompatible_with_type(self):
        session = AsyncMock()

        with (
            patch.object(sources, "_get_source", AsyncMock(return_value=self.source)),
            self.assertRaises(HTTPException) as raised,
        ):
            await sources.update_source(
                1,
                SourceUpdate(type=SourceType.tg),
                session,
            )

        self.assertEqual(raised.exception.status_code, 422)
        session.commit.assert_not_awaited()

    async def test_delete_source(self):
        session = AsyncMock()

        with patch.object(sources, "_get_source", AsyncMock(return_value=self.source)):
            response = await sources.delete_source(1, session)

        session.delete.assert_awaited_once_with(self.source)
        session.commit.assert_awaited_once()
        self.assertEqual(response.status_code, 204)

    async def test_get_source_not_found(self):
        session = AsyncMock()
        session.get.return_value = None

        self.assertIsNone(await _get_source(session, 99))

    async def test_get_source_endpoint_not_found_returns_404(self):
        session = AsyncMock()
        session.get.return_value = None

        with self.assertRaises(HTTPException) as ctx:
            await sources.get_source(99, session)

        self.assertEqual(ctx.exception.status_code, 404)


class ExtraRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_pipeline_run_starts_celery_task(self):
        async_result = Mock(id="pipeline-task-id")

        with patch(
            "app.celery_tasks.celery.run_pipeline_task.apply_async",
            return_value=async_result,
        ) as apply_async:
            result = await extra.pipeline_run()

        apply_async.assert_called_once_with()
        self.assertEqual(result.task_id, "pipeline-task-id")

    async def test_task_status_success(self):
        async_result = Mock(state="SUCCESS", result={"saved": 3})

        with patch("celery_worker.celery_app.AsyncResult", return_value=async_result):
            result = await extra.get_task_status("task-id")

        self.assertEqual(result.task_id, "task-id")
        self.assertEqual(result.state, "SUCCESS")
        self.assertEqual(result.result, {"saved": 3})
        self.assertIsNone(result.error)

    async def test_task_status_failure(self):
        async_result = Mock(state="FAILURE", result=RuntimeError("сбой"))

        with patch("celery_worker.celery_app.AsyncResult", return_value=async_result):
            result = await extra.get_task_status("task-id")

        self.assertEqual(result.state, "FAILURE")
        self.assertEqual(result.error, "сбой")

    async def test_get_filters(self):
        session = AsyncMock()
        session.scalars.side_effect = [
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
                        )
                    ]
                )
            ),
        ]

        with patch.object(extra.settings, "filter_languages", "ru"):
            result = await extra.get_filters(session)

        self.assertEqual(result.keywords, ["экономика", "политика"])
        self.assertEqual(result.languages, ["ru"])
        self.assertEqual(result.sources, ["Example"])

    async def test_generate_endpoint_starts_task(self):
        async_result = Mock(id="generate-task-id")

        request = GenerateRequest(news_id="site:test", instruction="Кратко")
        with patch(
            "app.celery_tasks.celery.manual_generate_post_task.apply_async",
            return_value=async_result,
        ) as apply_async:
            result = await extra.generate_post_endpoint(request)

        apply_async.assert_called_once_with(args=[request.model_dump()])
        self.assertEqual(result.task_id, "generate-task-id")

    async def test_generate_request_requires_exactly_one_input(self):
        with self.assertRaises(ValueError):
            GenerateRequest()
        with self.assertRaises(ValueError):
            GenerateRequest(news_id="site:test", text="Текст")

    async def test_read_error_logs(self):
        redis = AsyncMock()
        redis.lrange.return_value = [
            ('{"id":"task-1","time":"2026-12-18T10:00:00+00:00",'
            '"level":"ERROR","logger":"generate_post","message":"failed"}')
        ]
        redis_context = AsyncMock()
        redis_context.__aenter__.return_value = redis
        redis_context.__aexit__.return_value = None

        with patch.object(extra, "make_redis", return_value=redis_context):
            records = await extra.read_error_logs(limit=5)

        self.assertEqual(records[0].id, "task-1")
        self.assertEqual(records[0].message, "failed")
        redis.lrange.assert_awaited_once_with(extra.FAILURE_LOG_KEY, 0, 4)

    async def test_create_source_normalizes_url(self):
        session = AsyncMock()
        session.add = Mock()
        data = SourceCreate(
            type=SourceType.tg,
            name="News",
            url="@News_Channel",
        )

        with patch.object(sources, "_commit_or_409", AsyncMock()):
            result = await sources.create_source(data, session)

        self.assertEqual(result.url, "https://t.me/news_channel")


if __name__ == "__main__":
    unittest.main()
