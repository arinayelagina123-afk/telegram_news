import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, Mock, patch

from redis.exceptions import RedisError

from app.core.config import settings
from app.domain.news import (
    content_hash,
    news_id,
    normalize_content,
    normalize_url,
    title_hash,
)
from app.infrastructure.redis_claims import claim_news, forget_news
from app.repositories.news import save_news, save_news_with_ids
from app.schemas.news import NewsItemCreate


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.last_ttl = None

    async def set(self, key, value, *, nx, ex):
        self.last_ttl = ex
        if nx and key in self.values:
            return None
        self.values[key] = value
        return True

    async def eval(self, script, count, key, token):
        assert count == 1
        if self.values.get(key) != token:
            return 0
        del self.values[key]
        return 1


def item(item_id: str) -> NewsItemCreate:
    return NewsItemCreate(
        id=item_id,
        title="Title",
        url=f"https://example.test/{item_id}",
        summary="Summary",
        source="Example",
        published_at=datetime(2026, 12, 4, tzinfo=UTC),
    )


def db_session(inserted_ids: list[str]) -> AsyncMock:
    session = AsyncMock()
    session.scalars.return_value = Mock(all=Mock(return_value=inserted_ids))
    return session


class NewsIdentityTests(unittest.TestCase):
    def test_normalize_url_keeps_meaningful_query(self):
        self.assertEqual(
            normalize_url("HTTPS://Example.TEST:443/a?article=7#comments"),
            "https://example.test/a?article=7",
        )
        self.assertEqual(normalize_url("https://example.test"), "https://example.test/")
        with self.assertRaises(ValueError):
            normalize_url("javascript:alert(1)")

    def test_news_id_is_stable_and_telegram_keeps_existing_format(self):
        first = news_id(
            "site",
            "https://example.test/news",
            url="HTTPS://EXAMPLE.TEST:443/a#comments",
        )
        second = news_id(
            "site", "https://example.test/news", url="https://example.test/a"
        )
        self.assertEqual(first, second)
        self.assertEqual(
            first,
            news_id("site", "https://other.test/rss", url="https://example.test/a"),
        )
        self.assertEqual(
            news_id("tg", "https://t.me/channel", external_id=42), "tg:channel:42"
        )

    def test_title_and_content_hashes_ignore_case_and_punctuation(self):
        self.assertEqual(normalize_content("  AI, News!  "), "ai news")
        self.assertEqual(title_hash("AI: News!"), title_hash(" ai news "))
        self.assertEqual(
            content_hash(None, "Breaking\nNews!"), content_hash(None, "breaking news")
        )


class RedisClaimTests(unittest.IsolatedAsyncioTestCase):
    async def test_claim_is_exclusive_and_release_checks_token(self):
        redis = FakeRedis()
        with patch.object(settings, "dedup_ttl_days", 3):
            token = await claim_news(redis, "site:one")
        self.assertIsNotNone(token)
        self.assertEqual(redis.last_ttl, 3 * 24 * 60 * 60)
        self.assertIsNone(await claim_news(redis, "site:one"))
        self.assertFalse(await forget_news(redis, "site:one", "someone-else"))
        redis.values["news:claim:site:one"] = "new-owner"
        self.assertFalse(await forget_news(redis, "site:one", token))
        self.assertEqual(redis.values["news:claim:site:one"], "new-owner")
        redis.values["news:claim:site:one"] = token
        self.assertTrue(await forget_news(redis, "site:one", token))
        self.assertIsNotNone(await claim_news(redis, "site:one"))

    async def test_save_uses_database_conflict_result_and_releases_claim(self):
        redis = FakeRedis()
        session = db_session(["site:one"])
        saved = await save_news(session, redis, [item("site:one"), item("site:two")])
        self.assertEqual(saved, 1)
        session.commit.assert_awaited_once()
        self.assertEqual(redis.values, {})
        statement = session.scalars.await_args.args[0]
        self.assertIn("ON CONFLICT DO NOTHING", str(statement))

    async def test_save_returns_inserted_ids_and_persists_content_hashes(self):
        session = db_session(["site:one"])

        inserted_ids = await save_news_with_ids(session, None, [item("site:one")])

        self.assertEqual(inserted_ids, ["site:one"])
        statement = session.scalars.await_args.args[0]
        self.assertIn("title_hash", str(statement))
        self.assertIn("content_hash", str(statement))

    async def test_save_backfills_existing_news_with_new_summary(self):
        session = db_session([])
        session.scalar.return_value = None
        session.execute.return_value = Mock(rowcount=1)
        enriched = item("site:one")
        enriched.summary = "Fetched article text"

        inserted_ids = await save_news_with_ids(session, None, [enriched])

        self.assertEqual(inserted_ids, [])
        session.execute.assert_awaited_once()
        update_statement = session.execute.await_args.args[0]
        self.assertIn("UPDATE news_items", str(update_statement))
        self.assertIn("Fetched article text", update_statement.compile().params.values())
        self.assertEqual(session.commit.await_count, 2)

    async def test_save_skips_items_claimed_by_another_worker(self):
        redis = FakeRedis()
        redis.values["news:claim:site:one"] = "other-worker"
        session = db_session(["site:two"])
        self.assertEqual(
            await save_news(session, redis, [item("site:one"), item("site:two")]), 1
        )
        rows = session.scalars.await_args.args[0].compile().params
        self.assertNotIn("site:one", rows.values())
        self.assertEqual(redis.values, {"news:claim:site:one": "other-worker"})

    async def test_save_dedupes_batch_without_redis(self):
        session = db_session(["site:one"])
        self.assertEqual(
            await save_news(session, None, [item("site:one"), item("site:one")]), 1
        )
        params = session.scalars.await_args.args[0].compile().params
        self.assertEqual(list(params.values()).count("site:one"), 1)

    async def test_save_rolls_back_and_releases_claim_on_error(self):
        redis = FakeRedis()
        session = AsyncMock()
        session.scalars.side_effect = RuntimeError("database unavailable")
        with self.assertRaises(RuntimeError):
            await save_news(session, redis, [item("site:one")])
        session.rollback.assert_awaited_once()
        self.assertEqual(redis.values, {})

    async def test_save_uses_database_when_redis_is_unavailable(self):
        redis = FakeRedis()
        redis.set = AsyncMock(side_effect=RedisError("offline"))
        session = db_session(["site:one"])
        self.assertEqual(await save_news(session, redis, [item("site:one")]), 1)
        session.commit.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
