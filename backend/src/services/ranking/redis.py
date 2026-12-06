# import json
# from datetime import datetime
# from pathlib import Path

# from redis.asyncio import Redis, RedisError

# from src.config.logging import get_logger
# from src.schemas.leaderboards import BoardSpecification, BoardStanding
# from src.services.ranking.base_rank import ApplyResult, PlayerRank, RankingBackend
# from src.services.ranking.encoding import MAX_BUCKET, MAX_SCORE, SCORE_SHIFT

# logger = get_logger(__name__)

# _LUA_SOURCE = (Path(__file__).resolve().parents[2] / "lua_scripts" / "apply_leaderboard_event.lua").read_text()


# class RedisDB(RankingBackend):
#     """Sorted-set ranking. Writes go through the existing atomic Lua script."""

#     name = "redis"

#     def __init__(self, redis: Redis) -> None:
#         self._redis = redis
#         self._apply_script = redis.register_script(_LUA_SOURCE)

#     async def apply_event(self, *, event_id: str, player_id: str, game_id: str, points: int, boards: list[BoardSpecification], now: datetime) -> ApplyResult:
#         """Applies a leaderboard event to the given boards and returns the updated standings."""

#         keys = [f"lb:idem:{event_id}", "lb.events", *(b.key for b in boards)]
#         args: list = [
#             7 * 24 * 3600,
#             points,
#             player_id,
#             SCORE_SHIFT,
#             MAX_SCORE,
#             MAX_BUCKET,
#             event_id,
#             game_id,
#             now.isoformat(),
#             json.dumps([b.key for b in boards]),
#         ]
#         for b in boards:
#             args += [b.bucket, b.expire_at]

#         try:
#             reply = await self._apply_script(keys=keys, args=args)
#             if int(reply[0]) == 0:
#                 return ApplyResult(duplicate=True, standings=await self.get_standings(boards, player_id))
#         except RedisError as exc:
#             logger.error("score_redis_error", game_id=game_id, player_id=player_id, error=str(exc))
#             raise ValueError("Temporarily unavailable.") from exc

#         standings = [
#             BoardStanding(b.key, int(reply[2 + 2 * i]), b.scope, int(reply[1 + 2 * i]), b.period_type)
#             for i, b in enumerate(boards)
#         ]
#         return ApplyResult(duplicate=False, standings=standings)

#     async def get_player_rank(self, board_key: str, player_id: str) -> PlayerRank:
#         """Returns the player's rank and score for a specific leaderboard."""

#         async with self._redis.pipeline(transaction=False) as pipe:
#             pipe.zscore(board_key, player_id)
#             pipe.zrevrank(board_key, player_id)
#             pipe.zcard(board_key)
#             composite, rank, total = await pipe.execute()

#         return PlayerRank(
#             rank=int(rank) + 1 if rank is not None else None,
#             score=int(composite // SCORE_SHIFT) if composite is not None else 0,
#             total=int(total),
#         )

#     async def get_top(self, board_key: str, offset: int, limit: int) -> tuple[int, list[tuple[str, int]]]:
#         """Returns the top players for a specific leaderboard."""

#         async with self._redis.pipeline(transaction=False) as pipe:
#             pipe.zcard(board_key)
#             pipe.zrevrange(board_key, offset, offset + limit - 1, withscores=True)
#             total, entries = await pipe.execute()

#         return int(total), [(member, int(float(composite) // SCORE_SHIFT)) for member, composite in entries]

#     async def get_standings(self, boards: list[BoardSpecification], player_id: str) -> list[BoardStanding]:
#         """Returns the player's standings for a list of leaderboards."""

#         async with self._redis.pipeline(transaction=False) as pipe:
#             for board in boards:
#                 pipe.zscore(board.key, player_id)
#                 pipe.zrevrank(board.key, player_id)
#             results = await pipe.execute()

#         standings = []
#         for i, board in enumerate(boards):
#             composite = results[2 * i]
#             rank = results[2 * i + 1]
#             standings.append(
#                 BoardStanding(
#                     board_key=board.key,
#                     rank=int(rank) + 1 if rank is not None else None,
#                     scope=board.scope,
#                     score=int(composite // SCORE_SHIFT) if composite is not None else 0,
#                     period_type=board.period_type,
#                 )
#             )
#         return standings

#     async def count(self, board_key: str) -> int:
#         return int(await self._redis.zcard(board_key))

from pathlib import Path

from redis.asyncio import Redis
from redis.exceptions import RedisError

from src.config.logging import get_logger
from src.utils.timing import timed
from src.schemas.leaderboards import (
    BoardSpecification,
    BoardStanding,
)
from src.services.ranking.encoding import (
    MAX_BUCKET,
    MAX_SCORE,
    SCORE_SHIFT,
)
from src.services.ranking.base_rank import (
    ApplyResult,
    PlayerRank,
    RankingBackend,
)

logger = get_logger(__name__)

IDEMPOTENCY_TTL = 30 * 24 * 60 * 60


class RedisDB(RankingBackend):
    name = "redis"

    def __init__(self, redis: Redis):

        self.redis = redis

        script_path = Path(__file__).resolve().parents[2] / "lua_scripts" / "apply_leaderboard_event.lua"

        self._script_source = script_path.read_text(encoding="utf-8")

        self._script = redis.register_script(self._script_source)

    async def apply_event(
        self,
        *,
        event_id: str,
        player_id: str,
        game_id: str,
        points: int,
        boards: list[BoardSpecification],
        now,
    ) -> ApplyResult:

        if not boards:
            raise ValueError("At least one leaderboard is required.")

        if points < 0 or points > MAX_SCORE:
            raise ValueError("Invalid score points.")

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
            self._boards_json(boards),
        ]

        for board in boards:
            args.extend(
                [
                    board.bucket,
                    board.expire_at,
                ]
            )

        try:
            reply = await timed("lua_script", self._script(keys=keys, args=args))

            if not reply:
                raise RuntimeError("Empty Redis Lua response.")

            if int(reply[0]) == 0:
                standings = await timed("dup_standings", self.get_standings(boards, player_id))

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

            raise ValueError("Temporarily unavailable.") from exc

    @staticmethod
    def _boards_json(
        boards: list[BoardSpecification],
    ) -> str:

        import json

        return json.dumps([board.key for board in boards])

    async def get_standings(
        self,
        boards: list[BoardSpecification],
        player_id: str,
    ) -> list[BoardStanding]:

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

    async def get_player_rank(
        self,
        board_key: str,
        player_id: str,
    ) -> PlayerRank:

        async with self.redis.pipeline(transaction=False) as pipe:
            pipe.zscore(board_key, player_id)
            pipe.zrevrank(board_key, player_id)
            pipe.zcard(board_key)

            score, rank, total = await pipe.execute()

        return PlayerRank(
            rank=int(rank) + 1 if rank is not None else None,
            score=(int(float(score) // SCORE_SHIFT) if score is not None else 0),
            total=total,
        )

    async def get_top(
        self,
        board_key: str,
        offset: int,
        limit: int,
    ) -> tuple[int, list[tuple[str, int]]]:

        async with self.redis.pipeline(transaction=False) as pipe:
            pipe.zcard(board_key)

            pipe.zrevrange(
                board_key,
                offset,
                offset + limit - 1,
                withscores=True,
            )

            total, rows = await pipe.execute()

        return total, [
            (
                member.decode() if isinstance(member, bytes) else member,
                int(score // SCORE_SHIFT),
            )
            for member, score in rows
        ]

    async def count(
        self,
        board_key: str,
    ) -> int:
        return int(await self.redis.zcard(board_key))
