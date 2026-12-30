import asyncio
import json
import os
import signal
import socket
from datetime import datetime

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import UpdateOne
from pymongo.errors import ConnectionFailure, PyMongoError
from redis.asyncio import Redis
from redis.exceptions import RedisError, ResponseError

from src.config.logging import get_logger, setup_logging
from src.config.telemetry import configure_telemetry
from src.core.deps_container import get_tracer
from src.core.redis import close_redis_client, get_redis_client
from src.db.mongo_db import close_db, get_db

logger = get_logger(__name__)
tracer = get_tracer()

GROUP = "event-writers"
CONSUMER = f"{socket.gethostname()}-{os.getpid()}"
DEAD_STREAM = "lb:dead-events"
MAX_DELIVERIES = 5
CLAIM_IDLE_MS = 60_000
SCAN_INTERVAL_SECONDS = 60

stop = asyncio.Event()


def to_document(fields: dict) -> dict:
    """Turn the stream entry into a Mongo document."""

    return {"event_id": fields["event_id"], "player_id": fields["player_id"], "game_id": fields["game_id"], "points": int(fields["points"]), "occurred_at": datetime.fromisoformat(fields["occurred_at"]), "boards": json.loads(fields["boards"])}


def board_info(board_key: str) -> tuple[str, str]:
    """lb:{game}:global:{period}:{label} or lb:{game}:regional:{region}:{period}:{label}"""

    parts = board_key.split(":")
    return ("regional" if len(parts) == 6 else "global"), parts[-2]


async def apply_documents(db: AsyncIOMotorDatabase, documents: list[dict]) -> None:
    """Store events and apply their scores in one transaction."""

    async def apply(session) -> None:
        """Insert new events, apply their scores and mark them scored atomically."""

        keys = [{"game_id": d["game_id"], "player_id": d["player_id"], "event_id": d["event_id"]} for d in documents]
        inserts = [UpdateOne(key, {"$setOnInsert": {**{k: v for k, v in d.items() if k not in key}, "scored": False}}, upsert=True) for key, d in zip(keys, documents)]
        await db.events.bulk_write(inserts, session=session)

        pending = await db.events.find({"$or": keys, "scored": False}, session=session).to_list(None)
        if not pending:
            return

        score_ops = []
        for event in pending:
            for board_key in event["boards"]:
                scope, period_type = board_info(board_key)
                update = {"$inc": {"score": event["points"]}, "$max": {"updated_at": event["occurred_at"]}, "$setOnInsert": {"game_id": event["game_id"], "scope": scope, "period_type": period_type}}
                score_ops.append(UpdateOne({"board_key": board_key, "player_id": event["player_id"]}, update, upsert=True))

        if score_ops:
            await db.scores.bulk_write(score_ops, session=session)

        await db.events.update_many({"_id": {"$in": [e["_id"] for e in pending]}}, {"$set": {"scored": True}}, session=session)

    with tracer.start_as_current_span("worker.apply_events"):
        async with await db.client.start_session() as session:
            await session.with_transaction(apply)


async def finish(redis: Redis, stream: str, entry_ids: list[str]) -> None:
    """Acknowledge and delete processed entries."""

    async with redis.pipeline(transaction=True) as pipe:
        pipe.xack(stream, GROUP, *entry_ids)
        pipe.xdel(stream, *entry_ids)
        await pipe.execute()


async def dead_letter(redis: Redis, stream: str, entry_id: str, fields: dict, reason: str) -> None:
    """Move an entry that cannot be processed to the dead-letter stream."""

    await redis.xadd(DEAD_STREAM, {**fields, "source_stream": stream, "source_id": entry_id, "reason": reason}, maxlen=10_000, approximate=True)
    await finish(redis, stream, [entry_id])
    logger.error("event_dead_lettered", stream=stream, entry_id=entry_id, reason=reason)


async def delivery_count(redis: Redis, stream: str, entry_id: str) -> int:
    """Return how many times an entry has been delivered."""

    pending = await redis.xpending_range(stream, GROUP, min=entry_id, max=entry_id, count=1)
    return pending[0]["times_delivered"] if pending else 0


async def save(redis: Redis, db: AsyncIOMotorDatabase, stream: str, entries: list) -> None:
    """Save a batch, falling back to one entry at a time to isolate bad events."""

    batch = []
    for entry_id, fields in entries:
        if not fields:
            await finish(redis, stream, [entry_id])
            continue
        try:
            batch.append((entry_id, fields, to_document(fields)))
        except (KeyError, ValueError, TypeError) as exc:
            await dead_letter(redis, stream, entry_id, fields, f"malformed: {exc!r}")

    if not batch:
        return

    try:
        await apply_documents(db, [document for _, _, document in batch])
    except ConnectionFailure:
        raise
    except Exception as exc:
        logger.error("batch_save_failed", stream=stream, error=str(exc))
    else:
        await finish(redis, stream, [entry_id for entry_id, _, _ in batch])
        logger.info("events_saved", stream=stream, count=len(batch))
        return

    for entry_id, fields, document in batch:
        try:
            await apply_documents(db, [document])
        except ConnectionFailure:
            raise
        except Exception as exc:
            logger.error("event_save_failed", stream=stream, entry_id=entry_id, error=str(exc))
            if await delivery_count(redis, stream, entry_id) >= MAX_DELIVERIES:
                await dead_letter(redis, stream, entry_id, fields, f"failed: {exc!r}")
        else:
            await finish(redis, stream, [entry_id])


async def find_streams(redis: Redis, known: set) -> None:
    """Find event streams and make sure each has a consumer group."""

    async for stream in redis.scan_iter(match="lb:events:*", count=100):
        if stream in known:
            continue
        try:
            await redis.xgroup_create(stream, GROUP, id="0")
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise
        known.add(stream)
        logger.info("stream_found", stream=stream)


async def claim_stale(redis: Redis, known: set) -> None:
    """Take over entries left pending by consumers that stopped."""

    for stream in known:
        cursor = "0-0"
        while True:
            cursor, *_ = await redis.xautoclaim(stream, GROUP, CONSUMER, min_idle_time=CLAIM_IDLE_MS, start_id=cursor, count=100)
            if cursor == "0-0":
                break


async def read(redis: Redis, known: set, start_id: str, block: int | None) -> list:
    """Read this consumer's pending entries ("0") or new ones (">")."""

    return await redis.xreadgroup(GROUP, CONSUMER, {stream: start_id for stream in known}, count=100, block=block) or []


async def main() -> None:
    """Main loop for Redis worker"""

    setup_logging()
    redis = await get_redis_client()
    db = await get_db()
    provider, _ = configure_telemetry()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    known: set = set()
    next_scan = 0.0
    logger.info("redis_worker_started", consumer=CONSUMER)

    while not stop.is_set():
        try:
            if loop.time() >= next_scan:
                await find_streams(redis, known)
                await claim_stale(redis, known)
                next_scan = loop.time() + SCAN_INTERVAL_SECONDS

            if not known:
                await asyncio.sleep(1)
                next_scan = 0.0
                continue

            for start_id, block in [("0", None), (">", 1000)]:
                for stream, entries in await read(redis, known, start_id, block):
                    if entries:
                        await save(redis, db, stream, entries)

        except ResponseError as exc:
            if "NOGROUP" in str(exc):
                logger.warning("consumer_group_missing", error=str(exc))
                known.clear()
                next_scan = 0.0
            else:
                logger.error("redis_worker_error", error=str(exc))
                await asyncio.sleep(2)

        except (RedisError, ConnectionError, PyMongoError) as exc:
            logger.error("redis_worker_error", error=str(exc))
            await asyncio.sleep(2)

    await close_redis_client()
    await close_db()
    provider.shutdown()
    logger.info("redis_worker_stopped", consumer=CONSUMER)


if __name__ == "__main__":
    asyncio.run(main())
