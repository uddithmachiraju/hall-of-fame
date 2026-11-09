from typing import Awaitable, Callable

from bson import json_util
from redis.asyncio import Redis

from src.config.logging import get_logger

logger = get_logger(__name__)


async def _get_cache_or_load(
    redis: Redis, key: str, ttl: int, loader: Callable[[], Awaitable[dict | None]]
) -> dict | None:
    """Read-through JSON cache. Cache failures degrade to a DB read, never to an error."""

    cache_healthy = True

    try:
        raw = await redis.get(key)
        if raw is not None:
            logger.info("cache_hit", key=key)
            return json_util.loads(raw)
    except Exception as e:
        cache_healthy = False
        logger.error("redis_error", error=str(e))

    value = await loader()

    if cache_healthy:
        try:
            await redis.set(key, json_util.dumps(value), ex=ttl if value is not None else 30)
        except Exception as e:
            logger.error("redis_error", error=str(e))

    return value
