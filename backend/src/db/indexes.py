from src.db.mongo_db import get_db


async def create_indexes():
    """Create indexes for the users collection."""

    db = await get_db()
    await db.users.create_index("email", unique=True, name="idx_email")
    await db.scores.create_index([("board_key", 1), ("player_id", 1)], unique=True, name="idx_scores_board_player")
    await db.scores.create_index([("board_key", 1), ("score", -1), ("player_id", -1)], name="idx_scores_leaderboard")
    await db.games.create_index([("slug", 1)], unique=True, name="idx_game_slug")
    await db.events.create_index(
        [
            ("player_id", 1),
            ("game_id", 1),
            ("occurred_at", -1),
        ],
        name="idx_events_player_history",
    )
    await db.events.create_index(
        [
            ("game_id", 1),
            ("occurred_at", -1),
        ],
        name="idx_events_game_history",
    )
    # Logout / refresh look tokens up by jti; without this index every call is a collection scan.
    await db.refresh_tokens.create_index("jti", unique=True, name="idx_refresh_jti")
    await db.refresh_tokens.create_index("expires_at", expireAfterSeconds=0, name="idx_refresh_expires_ttl")
