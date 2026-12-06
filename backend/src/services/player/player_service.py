from dataclasses import asdict
from datetime import datetime, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError
from redis.asyncio import Redis

from src.config.logging import get_logger
from src.config.settings import settings
from src.schemas.leaderboards import BoardSpecification, BoardStanding
from src.schemas.scores import SubmitScoreRequest, SubmitScoreResponse
from src.services.leaderboard.leaderboard_service import (
    SCORE_SHIFT,
    build_leaderboard_specs,
)
from src.services.ranking.factory import get_ranking_backend, select_boards
from src.utils.cache import _get_cache_or_load
from src.utils.timing import timed

logger = get_logger(__name__)


async def _get_player_standings(redis: Redis, boards: list[BoardSpecification], player_id: str) -> list[BoardStanding]:

    async with redis.pipeline(transaction=False) as pipe:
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
                rank=int(rank) + 1 if rank is not None else None,
                scope=board.scope,
                score=int(composite // SCORE_SHIFT) if composite is not None else 0,
                period_type=board.period_type,
            )
        )

    return standings


# async def submit_score(
#     player_id: str, score_request: SubmitScoreRequest, db: AsyncIOMotorDatabase, redis: Redis
# ) -> SubmitScoreResponse:
#     """Submits a new score for a player."""

#     # Ensure game and player are active and valid.
#     try:
#         # Check if the game exists and is active
#         game = await _get_cache_or_load(
#             redis,
#             f"game:{score_request.game_id}",
#             settings.REDIS_CACHE_TTL,
#             lambda: db.games.find_one(
#                 {"slug": score_request.game_id, "is_active": True},
#             ),
#         )
#         if not game:
#             logger.error("game_not_found", game_id=score_request.game_id)
#             raise ValueError("Game not found")

#         if not game["is_active"]:
#             logger.error("game_inactive", game_id=score_request.game_id)
#             raise ValueError("Game is inactive")

#         # Check if the player exists and is active
#         player = await _get_cache_or_load(
#             redis,
#             f"player:{player_id}",
#             settings.REDIS_CACHE_TTL,
#             lambda: db.users.find_one(
#                 {"_id": ObjectId(player_id), "is_active": True},
#             ),
#         )

#     except PyMongoError as exc:
#         logger.error("score_db_error", game_id=score_request.game_id, player_id=player_id, error=str(exc))
#         raise ValueError("Temporarily unavailable.") from exc

#     if not player:
#         logger.error("player_not_found", player_id=player_id)
#         raise ValueError("Player not found or inactive.")

#     if not player["is_active"]:
#         logger.error("player_inactive", player_id=player_id)
#         raise ValueError("Player is inactive.")

#     # Build leaderboard specifications based on the current time and player's region.
#     now = datetime.now(timezone.utc)
#     region = player.get("region_code") or "global"
#     boards = build_leaderboard_specs(game_slug=score_request.game_id, now=now, region_code=region)

# # Generate the leaderboard keys to be updated, including the event-specific leaderboard and the general event leaderboard.
# keys = [f"lb:idem:{str(score_request.event_id)}", "lb.events", *(b.key for b in boards)]
# args: list = [
#     7 * 24 * 3600,
#     score_request.points,
#     player_id,
#     SCORE_SHIFT,
#     MAX_SCORE,
#     MAX_BUCKET,
#     str(score_request.event_id),
#     score_request.game_id,
#     now.isoformat(),
#     json.dumps([b.key for b in boards]),
# ]

# for b in boards:
#     args += [b.bucket, b.expire_at]

# try:
#     script = redis.register_script(open("src/lua_scripts/apply_leaderboard_event.lua").read())

#     reply = await script(keys=keys, args=args)

#     if int(reply[0]) == 0:
#         standings = await _get_player_standings(redis, boards, player_id)

#         logger.info(
#             "score_duplicate",
#             player_id=player_id,
#             game_id=score_request.game_id,
#             event_id=str(score_request.event_id),
#         )

#         return SubmitScoreResponse(event_id=score_request.event_id, duplicate=True, standings=standings)

# except RedisError as exc:
#     logger.error("score_redis_error", game_id=score_request.game_id, player_id=player_id, error=str(exc))
#     raise ValueError("Temporarily unavailable.") from exc

# standings = [
#     BoardStanding(
#         b.key,
#         int(reply[2 + 2 * i]),
#         b.scope,
#         int(reply[1 + 2 * i]),
#         b.period_type,
#     )
#     for i, b in enumerate(boards)
# ]

# boards = select_boards(build_leaderboard_specs(game_slug=score_request.game_id, now=now, region_code=region))


# result = await get_ranking_backend(db, redis).apply_event(
#     event_id=str(score_request.event_id),
#     player_id=player_id,
#     game_id=score_request.game_id,
#     points=score_request.points,
#     boards=boards,
#     now=now,
# )

# if result.duplicate:
#     logger.info(
#         "score_duplicate",
#         player_id=player_id,
#         game_id=score_request.game_id,
#         event_id=str(score_request.event_id),
#     )
#     return SubmitScoreResponse(event_id=score_request.event_id, duplicate=True, standings=result.standings)
# else:
#     logger.info(
#         "score_submitted",
#         player_id=player_id,
#         game_id=score_request.game_id,
#         event_id=score_request.event_id,
#         standings=[asdict(s) for s in result.standings],
#     )
# return SubmitScoreResponse(event_id=score_request.event_id, duplicate=False, standings=result.standings)


async def submit_score(
    player_id: str,
    score_request: SubmitScoreRequest,
    db: AsyncIOMotorDatabase,
    redis: Redis,
) -> SubmitScoreResponse:
    """Submit a score and update leaderboard standings."""

    try:
        # 1. Validate game using cache
        game = await timed("cache_game", _get_cache_or_load(
            redis,
            f"game:{score_request.game_id}",
            settings.REDIS_CACHE_TTL,
            lambda: db.games.find_one(
                {
                    "slug": score_request.game_id,
                    "is_active": True,
                }
            ),
        ))

        if not game:
            raise ValueError("Game not found or inactive.")

        # 2. Validate player using cache
        player = await timed("cache_player", _get_cache_or_load(
            redis,
            f"player:{player_id}",
            settings.REDIS_CACHE_TTL,
            lambda: db.users.find_one(
                {
                    "_id": ObjectId(player_id),
                    "is_active": True,
                }
            ),
        ))

    except PyMongoError as exc:
        logger.error(
            "score_db_error",
            game_id=score_request.game_id,
            player_id=player_id,
            error=str(exc),
        )
        raise ValueError("Temporarily unavailable.") from exc

    if not player or not player.get("is_active"):
        raise ValueError("Player not found or inactive.")

    if not game or not game.get("is_active"):
        raise ValueError("Game not found or inactive.")

    # 3. Generate leaderboard specifications only once
    now = datetime.now(timezone.utc)

    region = player.get("region_code") or "global"

    all_boards = build_leaderboard_specs(
        game_slug=score_request.game_id,
        now=now,
        region_code=region,
    )

    boards = select_boards(all_boards)

    # 4. Get ranking backend
    backend = get_ranking_backend(db, redis)

    # 5. Process score event
    result = await timed("ranking_backend_total", backend.apply_event(
        event_id=str(score_request.event_id),
        player_id=player_id,
        game_id=score_request.game_id,
        points=score_request.points,
        boards=boards,
        now=now,
    ))

    # 6. Handle duplicate events
    if result.duplicate:
        logger.info(
            "score_duplicate",
            player_id=player_id,
            game_id=score_request.game_id,
            event_id=str(score_request.event_id),
        )

        return SubmitScoreResponse(
            event_id=score_request.event_id,
            duplicate=True,
            standings=result.standings,
        )

    # 7. Log successful submission
    logger.info(
        "score_submitted",
        player_id=player_id,
        game_id=score_request.game_id,
        event_id=str(score_request.event_id),
        standings=[asdict(s) for s in result.standings],
    )

    return SubmitScoreResponse(
        event_id=score_request.event_id,
        duplicate=False,
        standings=result.standings,
    )
