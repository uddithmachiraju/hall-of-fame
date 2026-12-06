import asyncio
import time
from datetime import datetime

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import UpdateOne
from pymongo.errors import BulkWriteError, DuplicateKeyError, PyMongoError

from src.config.logging import get_logger
from src.config.settings import get_settings
from src.schemas.leaderboards import BoardSpecification, BoardStanding
from src.services.ranking.base_rank import (
    ApplyResult,
    PlayerRank,
    RankingBackend,
)
from src.services.ranking.encoding import (
    MAX_BUCKET,
    MAX_SCORE,
    SCORE_SHIFT,
)
from src.utils.timing import record, timed

logger = get_logger(__name__)

# Index every rank scan should use (created in src/db/indexes.py). Hinting the key pattern keeps the
# planner on the covered (board_key, score, player_id) scan whatever the index is named.
_LEADERBOARD_INDEX = [("board_key", 1), ("score", -1), ("player_id", -1)]

_DUPLICATE_KEY_CODE = 11000


def _score_expression(points: int, bucket: int) -> dict:
    """Server-side score encoding."""

    raw = {
        "$min": [
            {
                "$add": [
                    {
                        "$floor": {
                            "$divide": [
                                {"$ifNull": ["$score", 0]},
                                SCORE_SHIFT,
                            ]
                        }
                    },
                    points,
                ]
            },
            MAX_SCORE,
        ]
    }

    return {
        "$toLong": {
            "$add": [
                {"$multiply": [raw, SCORE_SHIFT]},
                MAX_BUCKET - bucket,
            ]
        }
    }


class MongoDB(RankingBackend):
    """MongoDB-based ranking backend."""

    name = "mongo"

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        settings = get_settings()

        self.db = db

        # Canonical collections
        self.scores = db.scores
        self.events = db.events

        self._rank_scan_cap = settings.MONGO_RANK_SCAN_CAP
        self._rank_on_write = settings.MONGO_RANK_ON_WRITE

        # Rank counts are the expensive queries. Bounding how many run at once keeps the Motor thread
        # pool and the connection pool available for cheap requests (leaderboard reads, logout, ...).
        self._rank_slots = asyncio.Semaphore(settings.MONGO_RANK_CONCURRENCY)

    async def ensure_indexes(self) -> None:
        """Create indexes once during application startup."""

        await self.scores.create_index(
            [
                ("board_key", 1),
                ("player_id", 1),
            ],
            unique=True,
            name="board_player_unique",
        )

        await self.scores.create_index(
            [
                ("board_key", 1),
                ("score", -1),
                ("player_id", -1),
            ],
            name="leaderboard_ranking_idx",
        )

        # events._id already has a unique index.

    async def _rank_of(
        self,
        board_key: str,
        player_id: str,
        composite: int,
    ) -> int:
        """Calculate rank using the canonical scores collection."""

        options: dict = {"hint": _LEADERBOARD_INDEX}

        if self._rank_scan_cap > 0:
            options["limit"] = self._rank_scan_cap

        ahead = await timed(
            "rank_count",
            self.scores.count_documents(
                {
                    "board_key": board_key,
                    "$or": [
                        {"score": {"$gt": composite}},
                        {
                            "score": composite,
                            "player_id": {"$gt": player_id},
                        },
                    ],
                },
                **options,
            ),
        )

        return ahead + 1

    async def _rank_batch(self, targets: list[tuple[str, int]], player_id: str) -> list[int]:
        """Rank the player on several boards concurrently, at most MONGO_RANK_CONCURRENCY at a time."""

        async def one(board_key: str, composite: int) -> int:
            wait_start = time.perf_counter()

            async with self._rank_slots:
                record("rank_slot_wait", (time.perf_counter() - wait_start) * 1000)
                return await self._rank_of(board_key, player_id, composite)

        return list(await timed("rank_phase", asyncio.gather(*(one(key, composite) for key, composite in targets))))

    async def _read_composites(self, board_keys: list[str], player_id: str) -> dict[str, int]:
        """One query for the player's stored score on every board."""

        docs = await timed(
            "board_read",
            self.scores.find(
                {"board_key": {"$in": board_keys}, "player_id": player_id},
                {"_id": 0, "board_key": 1, "score": 1},
            ).to_list(length=len(board_keys)),
        )

        return {doc["board_key"]: int(doc["score"]) for doc in docs}

    async def _standings_for(
        self,
        boards: list[BoardSpecification],
        player_id: str,
        with_rank: bool = True,
    ) -> list[BoardStanding]:
        """Standing on each board: one read for the scores, then (optionally) bounded-concurrency rank counts."""

        composites = await self._read_composites([board.key for board in boards], player_id)
        present = [board for board in boards if board.key in composites]

        if with_rank:
            ranks = await self._rank_batch([(board.key, composites[board.key]) for board in present], player_id)
            rank_by_key = {board.key: rank for board, rank in zip(present, ranks)}
        else:
            rank_by_key = {}  # rank=None: no counting at all

        return [
            BoardStanding(
                board_key=board.key,
                rank=rank_by_key.get(board.key),
                scope=board.scope,
                score=composites[board.key] // SCORE_SHIFT if board.key in composites else 0,
                period_type=board.period_type,
            )
            for board in boards
        ]

    async def _upsert_scores(self, boards: list[BoardSpecification], player_id: str, points: int) -> None:
        """Apply the points to every board in a single bulk round trip."""

        ops = [
            UpdateOne(
                {"board_key": board.key, "player_id": player_id},
                [{"$set": {"score": _score_expression(points, board.bucket)}}],
                upsert=True,
            )
            for board in boards
        ]

        try:
            await timed("board_update", self.scores.bulk_write(ops, ordered=False))

        except BulkWriteError as exc:
            # Two requests for the same new player can both try to insert the (board, player) row.
            # The loser hits the unique index; the row exists now, so re-run only those operations.
            errors = exc.details.get("writeErrors", [])

            if not errors or any(err.get("code") != _DUPLICATE_KEY_CODE for err in errors):
                raise

            retry = [ops[err["index"]] for err in errors]
            await timed("board_update_retry", self.scores.bulk_write(retry, ordered=False))

    async def apply_event(
        self,
        *,
        event_id: str,
        player_id: str,
        game_id: str,
        points: int,
        boards: list[BoardSpecification],
        now: datetime,
    ) -> ApplyResult:
        """Apply an event and update all associated leaderboard standings."""

        try:
            await timed(
                "dup_detect_insert",
                self.events.insert_one(
                    {
                        "_id": event_id,
                        "player_id": player_id,
                        "game_id": game_id,
                        "points": points,
                        "occurred_at": now,
                    }
                ),
            )

            await self._upsert_scores(boards, player_id, points)

            return ApplyResult(
                duplicate=False,
                standings=await self._standings_for(boards, player_id, with_rank=self._rank_on_write),
            )

        except DuplicateKeyError:
            # Event already processed.
            return ApplyResult(
                duplicate=True,
                standings=await timed("dup_standings", self.get_standings(boards, player_id, with_rank=self._rank_on_write)),
            )

        except PyMongoError as exc:
            logger.error(
                "score_mongo_error",
                game_id=game_id,
                player_id=player_id,
                error=str(exc),
            )

            raise ValueError("Temporarily unavailable.") from exc

    async def get_player_rank(
        self,
        board_key: str,
        player_id: str,
    ) -> PlayerRank:
        """Retrieve player rank, score and board size."""

        try:
            doc = await self.scores.find_one(
                {
                    "board_key": board_key,
                    "player_id": player_id,
                },
                {
                    "score": 1,
                },
            )

            if doc is None:
                total = await self.count(board_key)

                return PlayerRank(
                    rank=None,
                    score=0,
                    total=total,
                )

            composite = int(doc["score"])

            rank, total = await asyncio.gather(
                self._rank_of(
                    board_key,
                    player_id,
                    composite,
                ),
                self.count(board_key),
            )

            return PlayerRank(
                rank=rank,
                score=composite // SCORE_SHIFT,
                total=total,
            )

        except PyMongoError as exc:
            logger.error(
                "player_rank_mongo_error",
                board_key=board_key,
                player_id=player_id,
                error=str(exc),
            )
            raise

    async def get_top(
        self,
        board_key: str,
        offset: int,
        limit: int,
    ) -> tuple[int, list[tuple[str, int]]]:
        """Retrieve leaderboard entries."""

        try:
            cursor = (
                self.scores.find(
                    {
                        "board_key": board_key,
                    },
                    {
                        "_id": 0,
                        "player_id": 1,
                        "score": 1,
                    },
                )
                .sort(
                    [
                        ("score", -1),
                        ("player_id", -1),
                    ]
                )
                .skip(offset)
                .limit(limit)
            )

            total, rows = await asyncio.gather(
                self.count(board_key),
                cursor.to_list(length=limit),
            )

            return total, [
                (
                    doc["player_id"],
                    int(doc["score"]) // SCORE_SHIFT,
                )
                for doc in rows
            ]

        except PyMongoError as exc:
            logger.error(
                "leaderboard_mongo_error",
                board_key=board_key,
                error=str(exc),
            )
            raise

    async def get_standings(
        self,
        boards: list[BoardSpecification],
        player_id: str,
        with_rank: bool = True,
    ) -> list[BoardStanding]:
        """Retrieve standings across multiple boards."""

        try:
            return await self._standings_for(boards, player_id, with_rank=with_rank)

        except PyMongoError as exc:
            logger.error(
                "standings_mongo_error",
                player_id=player_id,
                error=str(exc),
            )
            raise

    async def count(self, board_key: str) -> int:
        """Return the actual number of players on a board."""

        return await self.scores.count_documents(
            {
                "board_key": board_key,
            }
        )
