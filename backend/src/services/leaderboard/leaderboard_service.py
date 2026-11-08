from datetime import datetime, timedelta, timezone

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from src.config.logging import get_logger
from src.schemas.leaderboards import BoardSpecification, LeaderboardEntry, LeaderboardResponse
from src.utils.cache import _get_cache_or_load

logger = get_logger(__name__)


BUCKET_BITS = 22
SCORE_SHIFT = 1 << BUCKET_BITS
MAX_BUCKET = SCORE_SHIFT - 1
MAX_SCORE = (1 << 31) - 1


def _decode_member(member: bytes | str) -> str:
    """Normalize a Redis member to a string."""

    return member.decode() if isinstance(member, bytes) else member


def build_leaderboard_specs(
    game_slug: str, now: datetime, region_code: str | None = None, game_epoch: datetime | None = None
) -> list[BoardSpecification]:
    """Returns the applicable leaderboard keys and their metadata."""

    # Determine the period time based on the current date and the game's epoch.
    epoch = game_epoch or datetime(2026, 1, 1, tzinfo=timezone.utc)
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = day_start - timedelta(days=day_start.weekday())
    month_start = day_start.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    iso = week_start.isocalendar()

    # Define the leaderboard periods and their corre    sponding start and end times, as well as the resolution for each period.
    periods = [
        ("all_time", "all", epoch, None, 60),
        ("daily", day_start.strftime("%Y-%m-%d"), day_start, day_start + timedelta(days=1), 1),
        ("weekly", f"{iso.year}-W{iso.week:02d}", week_start, week_start + timedelta(days=7), 1),
        ("monthly", month_start.strftime("%Y-%m"), month_start, next_month, 1),
    ]

    scopes = [("global", "global")]
    if region_code:
        scopes.append(("regional", f"regional:{region_code}"))

    boards: list[BoardSpecification] = []

    # Generate leaderboard specifications for each combination of scope and period.
    for scope, scope_token in scopes:
        for period_time, label, start, end, resolution in periods:
            expire_at = int((now + timedelta(days=7)).timestamp())
            boards.append(
                BoardSpecification(
                    key=f"lb:{game_slug}:{scope_token}:{period_time}:{label}",
                    scope=scope,
                    period_type=period_time,
                    bucket=min(max(int((now - start).total_seconds() // resolution), 0), 2**31 - 1),
                    expire_at=expire_at,
                )
            )

    return boards


async def get_leaderboard(
    game_id: str, period: str, scope: str, region_code: str, offset: int, db: AsyncIOMotorDatabase, redis: Redis
) -> LeaderboardResponse:
    """Fetches the leaderboard for a specific game, period, and scope."""

    if scope == "regional" and not region_code:
        logger.error("region_code_required", game_id=game_id, period=period, scope=scope)
        raise ValueError("Region code is required for regional leaderboards.")

    try:
        game = await _get_cache_or_load(
            redis,
            f"game:{game_id}",
            3600,
            lambda: db.games.find_one({"slug": game_id, "is_active": True}),
        )
    except Exception as e:
        logger.error("db_error", game_id=game_id, error=str(e))
        raise ValueError("Temporarily unavailable.") from e

    if not game:
        logger.error("game_not_found", game_id=game_id)
        raise ValueError("Game not found or inactive.")

    boards = build_leaderboard_specs(
        game_slug=game_id, now=datetime.now(timezone.utc), region_code=region_code if scope == "regional" else None
    )
    board = next((b for b in boards if b.scope == scope and b.period_type == period), None)

    if board is None:
        logger.error("leaderboard_not_found", game_id=game_id, period=period, scope=scope)
        raise ValueError("Leaderboard not found for the specified period and scope.")

    try:
        async with redis.pipeline(transaction=False) as pipe:
            pipe.zcard(board.key)
            pipe.zrevrange(board.key, offset, offset + 9, withscores=True)
            total_count, entries = await pipe.execute()

    except Exception as e:
        logger.error("redis_error", game_id=game_id, period=period, scope=scope, error=str(e))
        raise ValueError("Temporarily unavailable.") from e

    player_ids = [_decode_member(member) for member, _ in entries]
    usernames: dict[str, str | None] = {}

    if player_ids:
        try:
            cursor = await db.users.find(
                {"_id": {"$in": [ObjectId(pid) for pid in player_ids]}},
                {"username": 1},
            ).to_list(length=len(player_ids))

            usernames = {str(player["_id"]): player.get("username") for player in cursor}

        except Exception as e:
            logger.error("db_error", game_id=game_id, period=period, scope=scope, error=str(e))
            raise ValueError("Temporarily unavailable.") from e

    leaderboard_entries = [
        LeaderboardEntry(
            player_id=player_id,
            username=usernames.get(player_id),
            score=int(float(encoded_score) // SCORE_SHIFT),
            rank=offset + idx + 1,
        )
        for idx, (player_id, encoded_score) in enumerate(entries)
    ]

    return LeaderboardResponse(
        game_id=game_id,
        board_key=board.key,
        scope=scope,
        period_type=period,
        total_entries=total_count,
        limit=10,
        offset=offset,
        entries=leaderboard_entries,
    )
