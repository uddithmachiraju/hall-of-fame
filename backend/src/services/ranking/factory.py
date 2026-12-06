from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from src.config.settings import get_settings
from src.services.ranking.base_rank import RankingBackend
from src.services.ranking.mongo import MongoDB as MongoRankingBackend
from src.services.ranking.redis import RedisDB as RedisRankingBackend

settings = get_settings()

_backends: dict[str, RankingBackend] = {}


def get_ranking_backend(db: AsyncIOMotorDatabase, redis: Redis) -> RankingBackend:
    """Return the configured ranking backend."""

    name = settings.RANKING_BACKEND.lower()
    backend = _backends.get(name)

    if backend is not None:
        return backend

    if name == "redis":
        backend = RedisRankingBackend(redis)

    elif name == "mongo":
        backend = MongoRankingBackend(db)

    else:
        raise ValueError(f"Unsupported RANKING_BACKEND: {name}")

    _backends[name] = backend

    return backend


def select_boards(boards):
    """Select which leaderboard boards should receive updates."""

    board_set = settings.RANKING_BOARD_SET

    if board_set == "global_all_time":
        return [board for board in boards if board.scope == "global" and board.period_type == "all_time"]

    if board_set == "all":
        return boards

    raise ValueError(f"Unsupported RANKING_BOARD_SET: {board_set}")
