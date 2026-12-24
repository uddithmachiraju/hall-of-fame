import csv
import os
import random
import secrets
from datetime import datetime, timezone
from pathlib import Path

from motor.motor_asyncio import AsyncIOMotorClient
from passlib.context import CryptContext
from pymongo.errors import BulkWriteError

TOTAL_USERS = 1000
BATCH_SIZE = 1000
REGIONS = ["us", "eu", "uk", "apac", "sa", "me", "af", "au", "ca", "in"]
CSV_OUTPUT_PATH = Path(__file__).resolve().parent / "users.csv"
CSV_FIELDS = ["user_id", "username", "email", "password", "region_code"]

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    """hash a plain text using bcrypt."""
    return pwd_context.hash(password)


def build_user(index: int, password_hash: str) -> dict:
    """Builds one user document matching the register_user schema."""
    now = datetime.now(timezone.utc)
    return {
        "username": f"user_{index:07d}",
        "full_name": f"Dummy User {index:07d}",
        "email": f"user_{index:07d}@example.com",
        "password": password_hash,
        "region_code": random.choice(REGIONS),
        "role": "user",
        "is_active": True,
        "is_email_verified": True,
        "created_at": now,
        "updated_at": now,
    }


async def insert_users(db, password_hash: str, total_users: int = TOTAL_USERS, batch_size: int = BATCH_SIZE) -> int:
    """Inserts users into db.users in batches and returns the inserted count."""
    inserted_total = 0

    for start in range(0, total_users, batch_size):
        end = min(start + batch_size, total_users)
        batch = [build_user(i, password_hash) for i in range(start, end)]

        try:
            result = await db.users.insert_many(batch, ordered=False)
            inserted_total += len(result.inserted_ids)
        except BulkWriteError as exc:
            inserted_total += exc.details.get("nInserted", 0)
            print(f"Batch {start} to {end - 1}: some inserts failed (likely duplicates)")

        print(f"Progress: {end}/{total_users}")

    return inserted_total


async def export_users_to_csv(db, plain_password: str, output_path: Path = CSV_OUTPUT_PATH) -> int:
    """Exports the seeded users with their plaintext password to a CSV and returns the row count."""
    exported = 0

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(CSV_FIELDS)

        cursor = db.users.find(
            {"email": {"$regex": r"^user_\d{7}@example\.com$"}}, {"username": 1, "email": 1, "region_code": 1}
        ).batch_size(10_000)

        async for user in cursor:
            writer.writerow(
                [str(user["_id"]), user["username"], user["email"], plain_password, user.get("region_code", "")]
            )
            exported += 1

    return exported


async def main():
    """Seeds the users, then exports them to a CSV for load testing."""
    mongo_uri = os.environ.get("MONGO_URI")
    if not mongo_uri:
        raise RuntimeError("MONGO_URI environment variable must be set")

    client = AsyncIOMotorClient(mongo_uri, tz_aware=True)
    try:
        db = client.get_default_database()
        plain_password = secrets.token_urlsafe(12)
        password_hash = hash_password(plain_password)

        print(f"Users inserted: {await insert_users(db, password_hash)}")
        print(f"Rows exported to {CSV_OUTPUT_PATH}: {await export_users_to_csv(db, plain_password)}")
    finally:
        client.close()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
