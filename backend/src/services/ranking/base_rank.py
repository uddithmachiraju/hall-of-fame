from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from src.schemas.leaderboards import BoardSpecification, BoardStanding


@dataclass(frozen=True, slots=True)
class PlayerRank:
    """A player's position on one board. rank is None when the player is not on the board."""

    rank: int | None
    score: int
    total: int


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Outcome of applying one score event to every target board."""

    duplicate: bool
    standings: list[BoardStanding]


class RankingBackend(ABC):
    """Contract that both the Redis and the Mongo (baseline) ranking implementations satisfy."""

    name: str

    @abstractmethod
    async def apply_event(self, *, event_id: str, player_id: str, game_id: str, points: int, boards: list[BoardSpecification], now: datetime) -> ApplyResult:
        """Idempotently add points for a player on every board."""

    @abstractmethod
    async def get_player_rank(self, board_key: str, player_id: str) -> PlayerRank:
        """Rank, score and board size for one player."""

    @abstractmethod
    async def get_top(self, board_key: str, offset: int, limit: int) -> tuple[int, list[tuple[str, int]]]:
        """Returns (board size, [(player_id, score)]) ordered best first."""

    @abstractmethod
    async def get_standings(self, boards: list[BoardSpecification], player_id: str) -> list[BoardStanding]:
        """The player's standing on each given board."""

    @abstractmethod
    async def count(self, board_key: str) -> int:
        """Number of players on the board."""
