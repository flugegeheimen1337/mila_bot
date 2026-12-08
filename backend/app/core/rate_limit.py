"""Redis fixed-window rate limit.

If Redis is unavailable the request is allowed and the failure is logged.
Payment confirmation and authentication still have their own server-side checks.
"""

import logging

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)
_redis: Redis | None = None


def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _redis


async def enforce_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    try:
        redis = get_redis()
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window_seconds)
    except Exception:
        logger.warning("rate_limit_unavailable", extra={"key": key})
        return
    if count > limit:
        raise AppError("rate_limited", "Слишком много запросов. Попробуйте чуть позже.", 429)
