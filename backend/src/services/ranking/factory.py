from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from src.config.settings import get_settings
from src.schemas.leaderboards import BoardSpecification
from src.services.ranking.base_rank import RankingBackend
from src.services.ranking.mongo import MongoDB as MongoRankingBackend
from src.services.ranking.redis import RedisDB as RedisRankingBackend

_backends: dict[str, RankingBackend] = {}
settings = get_settings()

def get_ranking_backend(db: AsyncIOMotorDatabase, redis: Redis) -> RankingBackend:
    """Returns the backend selected by RANKING_BACKEND (created once per process)."""

    name = settings.RANKING_BACKEND
    backend = _backends.get(name)
    if backend is None:
        backend = RedisRankingBackend(redis) if name == "redis" else MongoRankingBackend(db)
        _backends[name] = backend
    return backend


def select_boards(boards: list[BoardSpecification]) -> list[BoardSpecification]:
    """Applies RANKING_BOARD_SET so both backends update the same set of boards."""

    if settings.RANKING_BOARD_SET == "global_all_time":
        return [b for b in boards if b.scope == "global" and b.period_type == "all_time"]
    return boards
