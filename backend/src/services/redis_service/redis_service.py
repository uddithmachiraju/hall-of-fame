from src.core.deps_container import get_tracer
from src.services.redis_service.score_constants import SCORE_SHIFT, MAX_SCORE, MAX_BUCKET
from src.config.logging import get_logger
from src.schemas.leaderboards import BoardSpecification
from src.core.redis import get_redis_client
from redis.asyncio import Redis

tracer = get_tracer()
logger = get_logger(__name__)


IDEMPOTENCY_TTL = 30 * 24 * 60 * 60


class RedisServer:
    """A service class for redis."""

    def __init__(self):
        self.redis: Redis | None = None

    @property
    async def redis_client(self) -> Redis:
        """Get the Redis client."""

        if not self.redis:
            self.redis = await get_redis_client()
        return self.redis

    async def get_top(self, board_key: str, offset: int, limit: int) -> tuple[int, list[tuple[str, float]]]:
        """Get the top entries from the leaderboard."""

        redis = await self.redis_client

        with tracer.start_as_current_span("redis.get_top"):
            async with self.redis.pipeline(transaction=False) as pipe:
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


    # async def apply_event(*, event_id: str, player_id: str, game_id: str, points: int, boards: list[BoardSpecification], now) -> ApplyResult:
    #     """Apply an event to the leaderboard."""

    #     if not boards:
    #         raise ValueError("At least one leaderboard is required.")

    #     if points < 0 or points > MAX_SCORE:
    #         raise ValueError("Invalid score points.")

    #     marker_key = f"lb:idem:{event_id}"
    #     stream_key = f"lb:events:{game_id}"

    #     keys = [
    #         marker_key,
    #         stream_key,
    #         *[board.key for board in boards],
    #     ]

    #     args = [
    #         IDEMPOTENCY_TTL,
    #         points,
    #         player_id,
    #         SCORE_SHIFT,
    #         MAX_SCORE,
    #         MAX_BUCKET,
    #         event_id,
    #         game_id,
    #         now.isoformat(),
    #         _boards_json(boards),
    #     ]

    #     for board in boards:
    #         args.extend(
    #             [
    #                 board.bucket,
    #                 board.expire_at,
    #             ]
    #         )

    #     try:
    #         reply = await self._script(keys=keys, args=args))

    #         if not reply:
    #             raise RuntimeError("Empty Redis Lua response.")

    #         if int(reply[0]) == 0:
    #             standings = await timed("dup_standings", self.get_standings(boards, player_id))

    #             return ApplyResult(
    #                 duplicate=True,
    #                 standings=standings,
    #             )

    #         standings = []

    #         for i, board in enumerate(boards):
    #             raw_score = int(reply[1 + 2 * i])

    #             rank = int(reply[2 + 2 * i])

    #             standings.append(
    #                 BoardStanding(
    #                     board_key=board.key,
    #                     rank=rank,
    #                     scope=board.scope,
    #                     score=raw_score,
    #                     period_type=board.period_type,
    #                 )
    #             )

    #         return ApplyResult(
    #             duplicate=False,
    #             standings=standings,
    #         )

    #     except RedisError as exc:
    #         logger.error(
    #             "score_redis_error",
    #             game_id=game_id,
    #             player_id=player_id,
    #             event_id=event_id,
    #             error=str(exc),
    #         )

    #         raise ValueError("Temporarily unavailable.") from exc
