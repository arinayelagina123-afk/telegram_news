import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch

from app.celery_tasks import celery as celery_tasks
from app.models.models import Source, SourceType
from app.news_parser.sites import SiteParseException
from app.schemas.news import FetchResult, NewsItemCreate
from app.services import news_aggregation as tasks
from app.telegram.bot import TelegramNotConfigured

RU = "Правительство утвердило новый план развития транспортной инфраструктуры регионов"
EN = "The government approved a new plan for developing regional transport infrastructure"


def item(item_id: str, text: str, source: str = "Example") -> NewsItemCreate:
    return NewsItemCreate(
        id=item_id,
        title=text,
        url=f"https://example.test/{item_id}",
        summary=text,
        source=source,
        published_at=datetime(2026, 12, 4, tzinfo=UTC),
    )


def source(source_id: int, type_: SourceType = SourceType.site) -> Source:
    return Source(
        id=source_id,
        type=type_,
        name=f"S{source_id}",
        url=f"https://example.test/{source_id}",
        enabled=True,
    )


class FilterNewsTests(unittest.TestCase):
    def test_keeps_only_allowed_languages(self):
        result = tasks.filter_news(
            [item("1", RU), item("2", EN), item("3", "12345 🔥")],
            languages=["ru"],
            sources=[],
        )
        self.assertEqual([i.id for i in result], ["1"])

    def test_filters_sources_case_insensitive(self):
        result = tasks.filter_news(
            [item("1", RU, "Lenta"), item("2", RU, "Other")],
            languages=[],
            sources=["lenta"],
        )
        self.assertEqual([i.id for i in result], ["1"])

    def test_empty_filters_keep_everything(self):
        items = [item("1", RU), item("2", EN)]
        self.assertEqual(tasks.filter_news(items, languages=[], sources=[]), items)


class CollectTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.session = AsyncMock()
        patcher = patch.object(
            tasks,
            "save_news_with_ids",
            AsyncMock(side_effect=lambda s, r, items: [item.id for item in items]),
        )
        self.save_news = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(
            tasks, "filter_news", side_effect=lambda items, **kwargs: items
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_collect_sites_skips_failed_site(self):
        sources = [source(1), source(2)]

        async def parse(src):
            if src.id == 1:
                raise SiteParseException("timeout")
            return [item("a", RU, src.name)]

        with (
            patch.object(tasks, "_enabled_sources", AsyncMock(return_value=sources)),
            patch.object(tasks, "parse_site", side_effect=parse),
        ):
            results = await tasks.collect_sites(self.session, None)
        self.assertEqual(
            results, [FetchResult(source="S2", found=1, saved=1, news_ids=["a"])]
        )

    async def test_collect_channels_saves_each_channel(self):
        sources = [source(1, SourceType.tg), source(2, SourceType.tg)]
        parsed = {1: [item("a", RU)], 2: []}
        with (
            patch.object(tasks, "_enabled_sources", AsyncMock(return_value=sources)),
            patch.object(tasks, "parse_channels", AsyncMock(return_value=parsed)),
        ):
            results = await tasks.collect_channels(self.session, None)
        self.assertEqual([(r.source, r.saved) for r in results], [("S1", 1), ("S2", 0)])

    async def test_collect_channels_without_telegram_config(self):
        with (
            patch.object(
                tasks,
                "_enabled_sources",
                AsyncMock(return_value=[source(1, SourceType.tg)]),
            ),
            patch.object(
                tasks,
                "parse_channels",
                AsyncMock(side_effect=TelegramNotConfigured("нет")),
            ),
        ):
            self.assertEqual(await tasks.collect_channels(self.session, None), [])
        self.save_news.assert_not_awaited()

    async def test_collect_source_dispatches_by_type(self):
        with patch.object(
            tasks, "parse_channel", AsyncMock(return_value=[item("a", RU)])
        ) as parse:
            result = await tasks.collect_source(
                self.session, None, source(7, SourceType.tg)
            )
        parse.assert_awaited_once()
        self.assertEqual(
            result, FetchResult(source="S7", found=1, saved=1, news_ids=["a"])
        )


class PipelineDispatchTests(unittest.TestCase):
    def test_new_ids_from_collection_are_queued_once(self):
        with (
            patch.object(
                celery_tasks.generate_post_task,
                "s",
                side_effect=lambda item_id: f"{item_id}-signature",
            ) as signature,
            patch.object(celery_tasks, "chord") as chord_builder,
        ):
            result = celery_tasks.enqueue_collected_news.run(
                [
                    [{"news_ids": ["one", "two"]}, {"news_ids": ["two"]}],
                    [{"news_ids": ["three"]}],
                ]
            )

        self.assertEqual(result, {"queued": 3, "news_ids": ["one", "three", "two"]})
        self.assertEqual(signature.call_count, 3)
        chord_builder.assert_called_once()
        chord_builder.return_value.apply_async.assert_called_once_with()

    def test_empty_collection_does_not_queue_generation(self):
        with patch.object(celery_tasks, "group") as task_group:
            result = celery_tasks.enqueue_collected_news.run([[], []])

        self.assertEqual(result, {"queued": 0, "news_ids": []})
        task_group.assert_not_called()

    def test_dispatch_pipeline_chords_collectors_before_dispatch(self):
        header = Mock(name="collection-header")
        async_result = Mock(id="chord-result-id")
        chord_factory = Mock(
            return_value=Mock(apply_async=Mock(return_value=async_result))
        )

        with (
            patch.object(celery_tasks, "group", return_value=header),
            patch.object(celery_tasks, "chord", chord_factory),
        ):
            result = celery_tasks.dispatch_pipeline()

        self.assertEqual(result, async_result)
        chord_factory.assert_called_once_with(
            header, celery_tasks.enqueue_collected_news.s()
        )

    def test_scheduled_pipeline_returns_collection_result_id(self):
        async_result = Mock(id="chord-result-id")

        with patch.object(celery_tasks, "dispatch_pipeline", return_value=async_result):
            result_id = celery_tasks.run_pipeline_task.run()

        self.assertEqual(result_id, "chord-result-id")


class RunAsyncTests(unittest.TestCase):
    def test_returns_result_and_disposes_engine(self):
        async def job():
            return 42

        with patch.object(celery_tasks, "engine", Mock(dispose=AsyncMock())) as engine:
            self.assertEqual(celery_tasks.run_async(job()), 42)
        engine.dispose.assert_awaited_once()

    def test_disposes_engine_on_error(self):
        async def job():
            raise RuntimeError("boom")

        with (
            patch.object(celery_tasks, "engine", Mock(dispose=AsyncMock())) as engine,
            self.assertRaises(RuntimeError),
        ):
            celery_tasks.run_async(job())
        engine.dispose.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
