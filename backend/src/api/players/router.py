from fastapi import APIRouter, Depends, Request, status
from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis
from src.core.rate_limiter import limiter, user_key
from src.core.auth import require_role
from src.core.redis import get_redis_client
from src.db.mongo_db import get_db
from src.schemas.scores import SubmitScoreRequest, SubmitScoreResponse
from src.services.player.player_service import submit_score

router = APIRouter()


@router.post("/scores", response_model=SubmitScoreResponse, status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("60/minute", key_func=user_key)
async def add_score(
    request: Request,
    score_request: SubmitScoreRequest,
    db: AsyncIOMotorDatabase = Depends(get_db),
    redis: Redis = Depends(get_redis_client),
    player: dict = Depends(require_role("admin", "user")),
):
    """Submits a score for the player."""

    return await submit_score(str(player["_id"]), score_request, db, redis)
