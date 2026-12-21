from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import HTTPException
from motor.motor_asyncio import AsyncIOMotorDatabase
from redis.asyncio import Redis

from src.config.logging import get_logger
from src.core.deps_container import get_redis_service, get_tracer
from src.schemas.leaderboards import (
    BoardSpecification,
    LeaderboardEntry,
    LeaderboardResponse,
)
from src.services.redis.score_constants import MAX_BUCKET
from src.utils.cache import _get_cache_or_load

logger = get_logger(__name__)
tracer = get_tracer()


LEADERBOARD_RETENTION_DAYS = 7


def build_leaderboard_specs(
    game_slug: str, now: datetime, region_code: str | None = None, game_epoch: datetime | None = None
) -> list[BoardSpecification]:
    """Generate leaderboard specifications."""

    if now.tzinfo is None:
        raise HTTPException(status_code=400, detail="now must be timezone-aware")

    epoch = game_epoch or datetime(2026, 1, 1, tzinfo=timezone.utc)
    day_start = now.replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0,
    )
    week_start = day_start - timedelta(days=day_start.weekday())
    month_start = day_start.replace(day=1)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    iso = week_start.isocalendar()

    # Define the leaderboard periods and their corresponding start and end times, as well as the resolution in seconds.
    periods = [
        (
            "all_time",
            "all",
            epoch,
            None,
            60,
        ),
        (
            "daily",
            day_start.strftime("%Y-%m-%d"),
            day_start,
            day_start + timedelta(days=1),
            1,
        ),
        (
            "weekly",
            f"{iso.year}-W{iso.week:02d}",
            week_start,
            week_start + timedelta(days=7),
            1,
        ),
        (
            "monthly",
            month_start.strftime("%Y-%m"),
            month_start,
            next_month,
            1,
        ),
    ]

    scopes = [("global", "global")]

    if region_code:
        scopes.append(("regional", f"regional:{region_code}"))

    boards = []

    # Iterate through each scope and period to generate the corresponding leaderboard specifications.
    for scope, scope_token in scopes:
        for period_type, label, start, end, resolution in periods:
            bucket = min(
                max(
                    int((now - start).total_seconds() // resolution),
                    0,
                ),
                MAX_BUCKET,
            )

            # All-time boards must never expire.
            if end is None:
                expire_at = 0

            else:
                expire_at = int((end + timedelta(days=LEADERBOARD_RETENTION_DAYS)).timestamp())

            boards.append(
                BoardSpecification(
                    key=(f"lb:{game_slug}:{scope_token}:{period_type}:{label}"),
                    scope=scope,
                    period_type=period_type,
                    bucket=bucket,
                    expire_at=expire_at,
                )
            )

    return boards


async def get_leaderboard(
    game_id: str, period: str, scope: str, region_code: str, offset: int, db: AsyncIOMotorDatabase, redis: Redis
) -> LeaderboardResponse:
    """Fetch leaderboard entries from the configured ranking backend."""

    redis_service = get_redis_service()

    if offset < 0:
        raise HTTPException(status_code=400, detail="Offset cannot be negative")

    if scope == "regional" and not region_code:
        raise HTTPException(status_code=400, detail="Region code is required for regional leaderboards.")

    if scope not in ("global", "regional"):
        raise HTTPException(status_code=400, detail="Invalid leaderboard scope.")

    valid_periods = {
        "daily",
        "weekly",
        "monthly",
        "all_time",
    }

    if period not in valid_periods:
        raise HTTPException(status_code=400, detail="Invalid leaderboard period.")

    try:
        # Fetch the game document from cache or database
        game = await _get_cache_or_load(
            redis,
            f"game:{game_id}",
            3600,
            lambda: db.games.find_one(
                {
                    "slug": game_id,
                    "is_active": True,
                }
            ),
        )

        if not game:
            raise HTTPException(status_code=404, detail="Game not found or inactive.")

        # Build the leaderboard specifications based on the game and request parameters
        with tracer.start_as_current_span("leaderboard.build_leaderboard_specs"):
            boards = build_leaderboard_specs(
                game_slug=game_id,
                now=datetime.now(timezone.utc),
                region_code=(region_code if scope == "regional" else None),
            )

        # Find the specific leaderboard board that matches the requested scope and period
        board = next(
            (b for b in boards if b.scope == scope and b.period_type == period),
            None,
        )

        if board is None:
            raise HTTPException(status_code=404, detail="Leaderboard not found.")

        # Fetch the leaderboard entries from the ranking backend (mongo, redis)
        # ranking_backend = get_ranking_backend(db, redis)

        # redis_service = get_redis_service()

        # Fetch the top entries from the leaderboard using the Redis service
        total_count, entries = await redis_service.get_top(board.key, offset, 10)
        player_ids = [player_id for player_id, _ in entries]

        usernames = {}

        if player_ids:
            object_ids = []

            for player_id in player_ids:
                if ObjectId.is_valid(player_id):
                    object_ids.append(ObjectId(player_id))

            if object_ids:
                # Fetch usernames for the player IDs from the database
                with tracer.start_as_current_span("mongodb.retrieve_usernames"):
                    cursor = await db.users.find(
                        {"_id": {"$in": object_ids}},
                        {"username": 1},
                    ).to_list(length=len(object_ids))

                usernames = {str(player["_id"]): player.get("username") for player in cursor}

        leaderboard_entries = []

        for idx, (player_id, score) in enumerate(entries):
            leaderboard_entries.append(
                LeaderboardEntry(
                    player_id=player_id,
                    username=usernames.get(player_id),
                    score=score,
                    rank=offset + idx + 1,
                )
            )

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

    except HTTPException:
        raise

    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid input parameters.")

    except Exception as exc:
        logger.error(
            "leaderboard_fetch_error",
            game_id=game_id,
            period=period,
            scope=scope,
            error=str(exc),
        )

        raise HTTPException(status_code=503, detail="Temporarily unavailable.") from exc
