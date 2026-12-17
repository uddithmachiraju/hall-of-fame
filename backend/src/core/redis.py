from datetime import datetime
from fastapi import HTTPException
from src.services.ranking.encoding import MAX_BUCKET
from redis.asyncio import BlockingConnectionPool, Redis
from src.core.deps_container import get_tracer
from src.config.logging import get_logger
from src.config.settings import settings

logger = get_logger(__name__)
tracer = get_tracer()


pool = BlockingConnectionPool.from_url(
    settings.REDIS_URL,
    timeout=1,
    encoding="utf-8",
    max_connections=settings.REDIS_MAX_CONNECTIONS,
    decode_responses=True,
    socket_connect_timeout=settings.REDIS_SOCKET_CONNECT_TIMEOUT,
    socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
    health_check_interval=settings.REDIS_HEALTH_CHECK_INTERVAL,
    retry_on_timeout=settings.REDIS_RETRY_ON_TIMEOUT,
)

redis_client = Redis(connection_pool=pool)


async def get_redis_client() -> Redis:
    """Get Redis client instance."""

    return redis_client


async def close_redis_client() -> None:
    """Close Redis client connection."""

    await redis_client.close()
    await pool.disconnect()
    logger.info("redis_connection_closed.", redis_url=settings.REDIS_URL)


async def check_redis_health() -> bool:
    """Check the health of the Redis connection."""

    try:
        pong = await redis_client.ping()
        if pong:
            logger.info("Redis_connection_healthy.", redis_url=settings.REDIS_URL)
            return True
        else:
            logger.error("Redis_connection_unhealthy.", redis_url=settings.REDIS_URL)
            return False
    except Exception:
        logger.error("Redis_connection_unhealthy.", redis_url=settings.REDIS_URL)
        return False


async def get_top(board_key, offset: int, limit: int) -> tuple[int, list[tuple[str, float]]]:
    """Get the top entries from the leaderboard."""

    from src.services.leaderboard.leaderboard_service import SCORE_SHIFT

    with tracer.start_as_current_span("redis.get_top"):
        async with redis_client.pipeline(transaction=False) as pipe:
            pipe.zcard(board_key)
            pipe.zrevrange(board_key, offset, offset + limit - 1, withscores=True)

            total, rows = await pipe.execute()

    return total, [
        (
            member.decode() if isinstance(member, bytes) else member,
            int(score // SCORE_SHIFT)
        )
        for member, score in rows
    ]


async def apply_event(*, event_id: str, board_key: str, player_id: str, score: int, boards: list, now: datetime) -> None:
    """Apply an event to the leaderboard."""

    from src.services.leaderboard.leaderboard_service import SCORE_SHIFT

    if not boards:
        logger.warning("No_boards_to_apply_event.",event_id=event_id, board_key=board_key, player_id=player_id, score=score)
        raise HTTPException(status_code=400, detail="No boards to apply event.")

    if score < 0:
        logger.warning("Negative_score_event.", event_id=event_id, board_key=board_key, player_id=player_id, score=score)
        raise HTTPException(status_code=400, detail="Score must be non-negative.")

    marker_key = f"lb:idem:{event_id}"
    stream_key = f"lb:events:{board_key}"

    keys = [
        marker_key,
        stream_key,
        *[board.key for board in boards],
    ]

    args = [
        IDEMPOTENCY_TTL,
        points,
        player_id,
        SCORE_SHIFT,
        MAX_SCORE,
        MAX_BUCKET,
        event_id,
        game_id,
        now.isoformat(),
        self._boards_json(boards),
    ]

    for board in boards:
        args.extend(
            [
                board.bucket,
                board.expire_at,
            ]
        )
