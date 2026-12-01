import asyncio
from binascii import a2b_hex
from datetime import datetime
from pymongo.errors import DuplicateKeyError, PyMongoError
from src.schemas.leaderboards import BoardSpecification, BoardStanding
from src.services.leaderboard.leaderboard_service import MAX_BUCKET, MAX_SCORE, SCORE_SHIFT
from src.services.ranking.base_rank import PlayerRank
from src.services.ranking.base_rank import RankingBackend, PlayerRank, ApplyResult
from src.config.logging import get_logger
from motor.motor_asyncio import AsyncIOMotorDatabase
from src.services.ranking.base_rank import PlayerRank


logger = get_logger(__name__)


def _score_expression(points: int, bucket: int) -> dict:
    """Server-side version of the Lua encoding: min(floor(score/shift)+points, cap)*shift + (max_bucket-bucket)."""

    raw = {"$min": [{"$add": [{"$floor": {"$divide": [{"$ifNull": ["$score", 0]}, SCORE_SHIFT]}}, points]}, MAX_SCORE]}
    return {"$toLong": {"$add": [{"$multiply": [raw, SCORE_SHIFT]}, MAX_BUCKET - bucket]}}


class MongoDB(RankingBackend):
    """Raking system where there is no redis involved, and all data is stored in MongoDB and fetched from there."""

    name = "mongo"

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.db = db

    async def _rank_of(self, board_key: str, player_id: str, composite: int) -> int:
        """Calculate a player's rank by counting players ahead of them."""

        ahead = await self.db.board_services.count_documents(
            {
                "board_key": board_key,
                "$or": [
                    {"score": {"$gt": composite}},
                    {"score": composite, "player_id": {"$gt": player_id}}
                ]
            }
        )

        return ahead + 1

    async def apply_event(self, *, event_id: str, player_id: str, game_id: str, points: int, boards: list[BoardSpecification], now: datetime) -> ApplyResult:
        try:
            await self.db.events.insert_one(
                {"_id": event_id, "player_id": player_id, "game_id": game_id, "points": points, "occurred_at": now}
            )
        except DuplicateKeyError:
            return ApplyResult(duplicate=True, standings=await self.get_standings(boards, player_id))
        except PyMongoError as exc:
            logger.error("score_mongo_error", game_id=game_id, player_id=player_id, error=str(exc))
            raise ValueError("Temporarily unavailable.") from exc

        standings: list[BoardStanding] = []
        try:
            for b in boards:
                result = await self.db.scores.update_one(
                    {"board_key": b.key, "player_id": player_id},
                    [{"$set": {"score": _score_expression(points, b.bucket)}}],
                    upsert=True,
                )
                if result.upserted_id is not None:
                    await self.db.meta.update_one({"_id": b.key}, {"$inc": {"count": 1}}, upsert=True)

                doc = await self.db.scores.find_one({"board_key": b.key, "player_id": player_id}, {"score": 1})
                if doc is None:
                    raise ValueError("Temporarily unavailable.")
                composite = int(doc["score"])
                standings.append(
                    BoardStanding(
                        b.key, await self._rank_of(b.key, player_id, composite), b.scope, composite // SCORE_SHIFT, b.period_type
                    )
                )
        except PyMongoError as exc:
            logger.error("score_mongo_error", game_id=game_id, player_id=player_id, error=str(exc))
            raise ValueError("Temporarily unavailable.") from exc

        return ApplyResult(duplicate=False, standings=standings)


    async def get_player_rank(self, board_key: str, player_id: str) -> PlayerRank:
        """Retrieve a player's rank, score, and total board entries."""

        doc = await self.db.board_services.find_one(
            {
                "board_key": board_key,
                "player_id": player_id
            },
            {
                "score": 1
            }
        )

        if doc is None:
            return PlayerRank(rank=None, score=0, total=await self.count(board_key))

        composite = int(doc["score"])
        rank, total = await asyncio.gather(
            self._rank_of(board_key, player_id, composite),
            self.count(board_key)
        )
        return PlayerRank(rank=rank, score=composite, total=total)


    async def get_top(self, board_key: str, offset: int, limit: int) -> tuple[int, list[tuple[str, int]]]:
        """Retrieve the top players on a board."""

        cursor = self.db.board_services.find(
            {"board_key": board_key},
            {"_id": 0, "player_id": 1, "score": 1}
        ).sort([("score", -1), ("player_id", -1)]).skip(offset).limit(limit)

        total, rows = await asyncio.gather(
            self.count(board_key),
            cursor.to_list(length=limit)
        )
        return total, [(doc["player_id"], int(doc["score"]) // SCORE_SHIFT) for doc in rows]


    async def get_standings(self, boards: list[BoardSpecification], player_id: str) -> list[BoardStanding]:
        """Retrieve a player's standings across multiple boards."""

        standings = []
        for board in boards:
            doc = await self.db.board_services.find_one(
                {"board_key": board.key, "player_id": player_id},
                {"score": 1}
            )
            if doc is None:
                standings.append(BoardStanding(board_key=board.key, rank=None, scope=board.scope, score=0, period_type=board.period_type))
                continue
            composite = int(doc["score"])
            standings.append(BoardStanding(
                board_key=board.key,
                rank=await self._rank_of(board.key, player_id, composite),
                scope=board.scope,
                score=composite // SCORE_SHIFT,
                period_type=board.period_type
            ))
        return standings


    async def count(self, board_key: str) -> int:
        """Count the number of players on a board."""

        doc = await self.db.board_meta.find_one({"_id": board_key})
        return doc.get("player_count", 0) if doc else 0
