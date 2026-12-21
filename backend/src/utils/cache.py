from typing import Awaitable, Callable

from bson import json_util
from redis.asyncio import Redis
from src.core.deps_container import get_tracer
from src.config.logging import get_logger
from src.config.settings import settings
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

logger = get_logger(__name__)
tracer = get_tracer()


async def _get_cache_or_load(
    redis: Redis, key: str, ttl: int, loader: Callable[[], Awaitable[dict | None]]
) -> dict | None:
    """Read-through JSON cache. Cache failures degrade to a DB read, never to an error."""

    cache_healthy = True

    try:
        # Attempt to retrieve the value from Redis cache
        with tracer.start_as_current_span("redis.get_cache"):
            raw = await redis.get(key)
        if raw is not None:
            logger.info("cache_hit", key=key)
            return json_util.loads(raw)
    except Exception as e:
        cache_healthy = False
        logger.error("redis_error", error=str(e))

    # If the value is not found in cache or if there was an error, load it from the database
    logger.info("cache_miss", key=key)
    with tracer.start_as_current_span("db.load_from_loader"):
        value = await loader()

    if cache_healthy:
        try:
            # Store the value in Redis cache with an expiration time (TTL)
            with tracer.start_as_current_span("redis.set_cache"):
                await redis.set(key, json_util.dumps(value), ex=ttl if value is not None else 30)
        except Exception as e:
            logger.error("redis_error", error=str(e))

    return value


async def get_cached_player(redis: Redis, db: AsyncIOMotorDatabase, user_id: str) -> dict | None:
    """Single source for the cached player document. Never includes the password hash."""

    return await _get_cache_or_load(
        redis=redis,
        key=f"player:{user_id}",
        ttl=settings.REDIS_CACHE_TTL,
        loader=lambda: db.users.find_one({"_id": ObjectId(user_id)}, {"password": 0}),
    )
