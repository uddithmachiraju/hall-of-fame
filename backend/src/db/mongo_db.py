import time
from functools import lru_cache

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from src.config.logging import get_logger
from src.config.settings import get_settings

settings = get_settings()
logger = get_logger(__name__)


@lru_cache
def get_mongo_client() -> AsyncIOMotorClient:
    return AsyncIOMotorClient(
        settings.MONGO_URI,
        appname=settings.APP_NAME,
        tz_aware=True,
        maxPoolSize=50,
        minPoolSize=10,
        connectTimeoutMS=5000,
        serverSelectionTimeoutMS=5000,
        waitQueueTimeoutMS=2000,
        socketTimeoutMS=10000,
    )


async def get_db() -> AsyncIOMotorDatabase:
    return get_mongo_client().get_default_database()


async def close_db() -> None:
    client = get_mongo_client()
    database_name = client.get_default_database().name

    client.close()
    get_mongo_client.cache_clear()

    logger.info(
        "mongo_client_closed",
        database=database_name,
    )


async def check_db_health() -> bool:
    client = get_mongo_client()
    database_name = client.get_default_database().name

    for attempt in range(1, 3):
        start = time.monotonic()

        try:
            await client.admin.command("ping")

            latency_ms = round((time.monotonic() - start) * 1000, 2)

            logger.info(
                "db_health_check_passed",
                latency=latency_ms,
                attempt=attempt,
                database=database_name,
            )
            return True

        except Exception as exc:
            latency_ms = round((time.monotonic() - start) * 1000, 2)

            logger.warning(
                "db_health_check_attempt_failed",
                error=str(exc),
                error_type=type(exc).__name__,
                latency=latency_ms,
                attempt=attempt,
                database=database_name,
                exc_info=True,
            )

    logger.error(
        "db_health_check_failed",
        database=database_name,
    )
    return False
