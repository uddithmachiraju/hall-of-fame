import json
from fastapi import HTTPException
from src.core.deps_container import get_tracer
from src.services.redis_service.score_constants import SCORE_SHIFT, MAX_SCORE, MAX_BUCKET
from src.config.logging import get_logger
from src.schemas.leaderboards import BoardSpecification, BoardStanding, ApplyResult
from redis.asyncio import Redis
from redis.exceptions import RedisError
from pathlib import Path


tracer = get_tracer()
logger = get_logger(__name__)


IDEMPOTENCY_TTL = 30 * 24 * 60 * 60


@staticmethod
def _boards_json(boards: list[BoardSpecification]) -> str:

    return json.dumps([board.key for board in boards])


class RedisServer:
    """A service class for redis."""

    def __init__(self, redis: Redis) -> None:
        self.redis: Redis = redis
        script_path = Path(__file__).resolve().parents[2] / "lua_scripts" / "apply_leaderboard_event.lua"
        self._script_source = script_path.read_text(encoding="utf-8")
        self._script = redis.register_script(self._script_source)


    async def get_top(self, board_key: str, offset: int, limit: int) -> tuple[int, list[tuple[str, float]]]:
        """Get the top entries from the leaderboard."""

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


    async def get_standings(self, boards: list[BoardSpecification], player_id: str) -> list[BoardStanding]:
        """Get the standings for a player across multiple boards."""

        # Fetch the player's score and rank for each board
        with tracer.start_as_current_span("redis.get_standings"):
            async with self.redis.pipeline(transaction=False) as pipe:
                for board in boards:
                    pipe.zscore(board.key, player_id)
                    pipe.zrevrank(board.key, player_id)

                results = await pipe.execute()

        standings = []

        for i, board in enumerate(boards):
            composite = results[2 * i]
            rank = results[2 * i + 1]

            standings.append(
                BoardStanding(
                    board_key=board.key,
                    rank=(int(rank) + 1 if rank is not None else None),
                    scope=board.scope,
                    score=(int(float(composite) // SCORE_SHIFT) if composite is not None else 0),
                    period_type=board.period_type,
                )
            )

        return standings


    async def apply_event(self, *, event_id: str, player_id: str, game_id: str, points: int, boards: list[BoardSpecification], now) -> ApplyResult:
        """Apply an event to the leaderboard."""

        if not boards:
            raise HTTPException(status_code=400, detail="At least one leaderboard is required.")

        if points < 0 or points > MAX_SCORE:
            raise HTTPException(status_code=400, detail="Invalid score points.")

        # Prepare keys and arguments for the Lua script
        marker_key = f"lb:idem:{event_id}"
        stream_key = f"lb:events:{game_id}"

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
            _boards_json(boards),
        ]

        for board in boards:
            args.extend(
                [board.bucket, board.expire_at]
            )

        # Execute the Lua script to apply the event and update the leaderboard
        try:
            reply = await self._script(keys=keys, args=args)

            if not reply:
                raise HTTPException(status_code=500, detail="Empty Redis Lua response.")

            if int(reply[0]) == 0:
                standings = await self.get_standings(boards, player_id)

                return ApplyResult(
                    duplicate=True,
                    standings=standings,
                )

            standings = []

            for i, board in enumerate(boards):
                raw_score = int(reply[1 + 2 * i])

                rank = int(reply[2 + 2 * i])

                standings.append(
                    BoardStanding(
                        board_key=board.key,
                        rank=rank,
                        scope=board.scope,
                        score=raw_score,
                        period_type=board.period_type,
                    )
                )

            return ApplyResult(
                duplicate=False,
                standings=standings,
            )

        except RedisError as exc:
            logger.error(
                "score_redis_error",
                game_id=game_id,
                player_id=player_id,
                event_id=event_id,
                error=str(exc),
            )

            raise HTTPException(status_code=503, detail="Temporarily unavailable.") from exc
