import asyncio
import json
import signal
from datetime import datetime

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import UpdateOne
from pymongo.errors import PyMongoError
from redis import ResponseError
from redis.asyncio import Redis
from redis.exceptions import RedisError
from redis.typing import XReadGroupResponse

from src.config.logging import get_logger, setup_logging
from src.config.telemetry import configure_telemetry
from src.core.deps_container import get_tracer
from src.core.redis import close_redis_client, get_redis_client
from src.db.mongo_db import close_db, get_db

logger = get_logger(__name__)
tracer = get_tracer()

stop = asyncio.Event()


def to_document(fields: dict) -> dict:
    """Turn the stream entry into a Mongo document."""

    return {
        "event_id": fields["event_id"],
        "player_id": fields["player_id"],
        "game_id": fields["game_id"],
        "points": int(fields["points"]),
        "occurred_at": datetime.fromisoformat(fields["occurred_at"]),
        "boards": json.loads(fields["boards"]),
    }


def board_info(board_key: str) -> tuple[str, str]:
    """lb:{game}:global:{period}:{label} or lb:{game}:regional:{region}:{period}:{label}"""

    parts = board_key.split(":")
    return ("regional" if len(parts) == 6 else "global"), parts[-2]


async def save(redis: Redis, db: AsyncIOMotorDatabase, stream: str, entries: list) -> None:
    """Write the stream entries to MongoDB and acknowledge them in Redis."""

    operations, done, event_ids = [], [], []

    # Process each entry in the stream
    for entry_id, fields in entries:
        done.append(entry_id)
        try:
            document = to_document(fields)
        except (KeyError, ValueError) as exc:
            logger.error("event_save_error", stream=stream, entry_id=entry_id, error=str(exc))
            continue

        insert_doc = {k: v for k, v in document.items() if k != "event_id"}
        insert_doc["scored"] = False
        operations.append(UpdateOne({"event_id": document["event_id"]}, {"$setOnInsert": insert_doc}, upsert=True))
        event_ids.append(document["event_id"])

    if operations:
        with tracer.start_as_current_span("worker.bulk_write"):
            await db.events.bulk_write(operations, ordered=False)

        # Apply scores for events not yet counted
        with tracer.start_as_current_span("worker.find_pending_events"):
            pending = await db.events.find({"event_id": {"$in": event_ids}, "scored": False}).to_list(None)

        score_ops = []
        for event in pending:
            for board_key in event["boards"]:
                scope, period_type = board_info(board_key)
                score_ops.append(
                    UpdateOne(
                        {"board_key": board_key, "player_id": event["player_id"]},
                        {
                            "$inc": {"score": event["points"]},
                            "$max": {"updated_at": event["occurred_at"]},
                            "$setOnInsert": {
                                "game_id": event["game_id"],
                                "scope": scope,
                                "period_type": period_type,
                            },
                        },
                        upsert=True,
                    )
                )

        if score_ops:
            with tracer.start_as_current_span("worker.scores_write"):
                await db.scores.bulk_write(score_ops, ordered=False)

        if pending:
            with tracer.start_as_current_span("worker.update_pending_events"):
                await db.events.update_many(
                    {"event_id": {"$in": [e["event_id"] for e in pending]}}, {"$set": {"scored": True}}
                )

    # Acknowledge the processed entries and delete them from the stream
    await redis.xack(stream, "event-writers", *done)
    await redis.xdel(stream, *done)
    logger.info("events_saved", stream=stream, count=len(operations), acknowledged=len(done))


async def find_streams(redis: Redis, known: set) -> None:
    """Find all streams in Redis and return the new ones."""

    # Scan for streams in Redis and create a consumer group for each new stream
    async for stream in redis.scan_iter(match="lb:events:*", count=100):
        if stream in known:
            continue
        try:
            await redis.xgroup_create(stream, "event-writers", id="0")
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        known.add(stream)
        logger.info(event="stream_found", stream=stream)


async def read(redis: Redis, known: set, start_id: str, block: int | None) -> XReadGroupResponse:
    """Retries for unfinished entries"""

    # Read entries from the Redis streams using the consumer group "event-writers" and the consumer "worker-1".
    reply = await redis.xreadgroup("event-writers", "worker-1", {s: start_id for s in known}, count=100, block=block)

    return reply or []


async def main() -> None:
    """Main loop for Redis worker"""

    setup_logging()
    redis = await get_redis_client()
    db = await get_db()
    provider, _ = configure_telemetry()

    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_event_loop().add_signal_handler(sig, stop.set)

    known: set = set()
    last_scan = 0.0
    logger.info("redis_worker_started", consumer="worker-1")

    while not stop.is_set():
        try:
            if asyncio.get_event_loop().time() - last_scan > 60:
                await find_streams(redis, known)
                last_scan = asyncio.get_event_loop().time()

            if not known:
                await asyncio.sleep(1)
                continue

            for start_id, block in [("0", 0), (">", 1000)]:
                for stream, entries in await read(redis, known, start_id, block):  # type: ignore
                    if entries:
                        await save(redis, db, stream, entries)  # type: ignore

        except (RedisError, ConnectionError, PyMongoError) as exc:
            logger.error("redis_worker_error", error=str(exc))
            await asyncio.sleep(2)

    await close_redis_client()
    await close_db()
    provider.shutdown()
    logger.info("redis_worker_stopped", consumer="worker-1")


if __name__ == "__main__":
    asyncio.run(main())
