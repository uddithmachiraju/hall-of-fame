from fastapi import APIRouter, Depends, Request
from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis
from src.core.rate_limiter import limiter, user_key
from src.config.logging import get_logger
from src.core.auth import require_role
from src.core.redis import get_redis_client
from src.db.mongo_db import get_db
from src.schemas.leaderboards import LeaderboardResponse
from src.services.leaderboard import leaderboard_service

logger = get_logger(__name__)

router = APIRouter()


@router.get("/{game_id}/leaderboard")
@limiter.limit("120/minute", key_func=user_key)
async def get_leaderboard(
    request: Request,
    game_id: str,
    db: AsyncIOMotorDatabase = Depends(get_db),
    redis: Redis = Depends(get_redis_client),
    auth: dict = Depends(require_role("user", "admin")),
    period: str = "daily",
    scope: str = "global",
    region_code: str = "",
    offset: int = 0,
) -> LeaderboardResponse:
    """Get the leaderboard for a specific game."""

    return await leaderboard_service.get_leaderboard(
        game_id=game_id, period=period, scope=scope, region_code=region_code, offset=offset, db=db, redis=redis
    )
