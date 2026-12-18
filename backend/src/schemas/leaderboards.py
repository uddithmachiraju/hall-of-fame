from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class BoardSpecification:
    """A specification for creating a leaderboard."""

    key: str = field(default_factory=str, metadata={"description": "The key of the leaderboard in Redis."})
    scope: str = field(
        default_factory=str, metadata={"description": "The scope of the leaderboard (e.g., global, friends, etc.)."}
    )
    period_type: str = field(
        default_factory=str,
        metadata={"description": "The time period for the leaderboard (e.g., daily, weekly, monthly)."},
    )
    bucket: int = field(default_factory=int, metadata={"description": "Tie-break bucket for this event on this board."})
    expire_at: int = field(
        default_factory=int, metadata={"description": "The expiration time for the leaderboard entry in seconds."}
    )


@dataclass(frozen=True, slots=True)
class BoardStanding:
    board_key: str = field(default_factory=str, metadata={"description": "The key of the leaderboard in Redis."})
    rank: int | None = field(
        default_factory=lambda: None, metadata={"description": "The rank of theplayer on the leaderboard."}
    )
    scope: str = field(
        default_factory=str, metadata={"description": "The scope of the leaderboard (e.g., global, friends, etc.)."}
    )
    score: float | None = field(
        default_factory=lambda: None, metadata={"description": "The score of the player on the leaderboard."}
    )
    period_type: str = field(
        default_factory=str,
        metadata={"description": "The time period for the leaderboard (e.g., daily, weekly, monthly)."},
    )


@dataclass
class LeaderboardEntry:
    """Represents a single entry in a leaderboard."""

    rank: int = field(default_factory=int, metadata={"description": "The rank of the player on the leaderboard."})
    player_id: str = field(default_factory=str, metadata={"description": "The ID of the player."})
    username: str | None = field(default_factory=str, metadata={"description": "The username of the player."})
    score: float = field(default_factory=float, metadata={"description": "The score of the player."})


@dataclass
class LeaderboardResponse:
    """Represents the response for a leaderboard request."""

    game_id: str = field(default_factory=str, metadata={"description": "The ID of the game."})
    board_key: str = field(default_factory=str, metadata={"description": "The key of the leaderboard in Redis."})
    scope: str = field(
        default_factory=str, metadata={"description": "The scope of the leaderboard (e.g., global, friends, etc.)."}
    )
    period_type: str = field(
        default_factory=str,
        metadata={"description": "The time period for the leaderboard (e.g., daily, weekly, monthly)."},
    )
    total_entries: int = field(
        default_factory=int, metadata={"description": "The total number of entries in the leaderboard."}
    )
    limit: int = field(
        default_factory=int, metadata={"description": "The maximum number of entries returned in the response."}
    )
    offset: int = field(
        default_factory=int, metadata={"description": "The offset for pagination in the leaderboard entries."}
    )
    entries: list[LeaderboardEntry] = field(
        default_factory=list, metadata={"description": "A list of leaderboard entries."}
    )


@dataclass(frozen=True, slots=True)
class ApplyResult:
    """Outcome of applying one score event to every target board."""

    duplicate: bool
    standings: list[BoardStanding]
