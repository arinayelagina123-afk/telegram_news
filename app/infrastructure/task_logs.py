import json
import logging
from datetime import UTC, datetime

from redis import Redis

from app.core.config import settings

FAILURE_LOG_KEY = "logs:celery:failures"
FAILURE_LOG_LIMIT = 100
FAILURE_LOG_TTL = 30 * 24 * 60 * 60
logger = logging.getLogger(__name__)


def record_task_failure(task_id: str, task_name: str, message: str) -> None:
    """Store a bounded, shared history of failed Celery tasks in Redis."""
    record = {
        "id": task_id,
        "time": datetime.now(UTC).isoformat(),
        "level": "ERROR",
        "logger": task_name,
        "message": message[:4000],
    }
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        pipeline = client.pipeline()
        pipeline.lpush(FAILURE_LOG_KEY, json.dumps(record, ensure_ascii=False))
        pipeline.ltrim(FAILURE_LOG_KEY, 0, FAILURE_LOG_LIMIT - 1)
        pipeline.expire(FAILURE_LOG_KEY, FAILURE_LOG_TTL)
        pipeline.execute()
    except Exception:
        logger.exception("Could not persist Celery task failure to Redis")
    finally:
        client.close()
