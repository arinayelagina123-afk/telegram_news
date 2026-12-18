import secrets

from redis.asyncio import Redis

from app.core.config import settings

_RELEASE_CLAIM = '''
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
'''


def make_redis() -> Redis:
    """Create a Redis client; the caller owns closing it."""
    return Redis.from_url(settings.redis_url, decode_responses=True)


def _claim_key(item_id: str) -> str:
    return f'news:claim:{item_id}'


async def claim_news(redis: Redis, item_id: str,
                     ttl_seconds: int | None = None) -> str | None:
    """Return the lock owner token, or None if another worker owns the lock."""
    if ttl_seconds is None:
        ttl_seconds = settings.dedup_ttl_days * 24 * 60 * 60
    if ttl_seconds <= 0:
        raise ValueError('TTL блокировки должен быть положительным')
    token = secrets.token_urlsafe(24)
    claimed = await redis.set(_claim_key(item_id), token, nx=True, ex=ttl_seconds)
    return token if claimed else None


async def forget_news(redis: Redis, item_id: str, token: str) -> bool:
    """Release only the lock owned by this token."""
    return bool(await redis.eval(_RELEASE_CLAIM, 1, _claim_key(item_id), token))