from dataclasses import asdict
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import PyMongoError
from redis.asyncio import Redis

from src.config.logging import get_logger
from src.config.settings import settings
from src.core.deps_container import get_redis_service
from src.schemas.scores import SubmitScoreRequest, SubmitScoreResponse
from src.services.leaderboard.leaderboard_service import build_leaderboard_specs
from src.utils.cache import _get_cache_or_load, get_cached_player

logger = get_logger(__name__)


async def submit_score(
    player_id: str, score_request: SubmitScoreRequest, db: AsyncIOMotorDatabase, redis: Redis
) -> SubmitScoreResponse:
    """Submit a score and update leaderboard standings."""

    try:
        # Validate game using cache
        game = await _get_cache_or_load(
            redis,
            f"game:{score_request.game_id}",
            settings.REDIS_CACHE_TTL,
            lambda: db.games.find_one(
                {
                    "slug": score_request.game_id,
                    "is_active": True,
                }
            ),
        )

        if not game:
            raise HTTPException(status_code=404, detail="Game not found or inactive.")

        # Validate player using cache
        # player = await _get_cache_or_load(
        #     redis,
        #     f"player:{player_id}",
        #     settings.REDIS_CACHE_TTL,
        #     lambda: db.users.find_one(
        #         {
        #             "_id": ObjectId(player_id),
        #             "is_active": True,
        #         }
        #     ),
        # )

        player = await get_cached_player(redis, db, player_id)

    except PyMongoError as exc:
        logger.error(
            "score_db_error",
            game_id=score_request.game_id,
            player_id=player_id,
            error=str(exc),
        )
        raise HTTPException(status_code=503, detail="Temporarily unavailable.") from exc

    if not player or not player.get("is_active"):
        raise HTTPException(status_code=404, detail="Player not found or inactive.")

    if not game or not game.get("is_active"):
        raise HTTPException(status_code=404, detail="Game not found or inactive.")

    # Generate leaderboard specifications only once
    now = datetime.now(timezone.utc)
    region = player.get("region_code") or "global"

    all_boards = build_leaderboard_specs(
        game_slug=score_request.game_id,
        now=now,
        region_code=region,
    )

    # Get ranking backend
    # backend = get_ranking_backend(db, redis)

    redis_service = get_redis_service()

    # Process score event
    result = await redis_service.apply_event(
        event_id=str(score_request.event_id),
        player_id=player_id,
        game_id=score_request.game_id,
        points=score_request.points,
        boards=all_boards,
        now=now,
    )

    # Handle duplicate events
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

    # Log successful submission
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
