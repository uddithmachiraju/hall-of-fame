import argparse
import asyncio
from datetime import datetime, timezone
from getpass import getpass

from motor.motor_asyncio import AsyncIOMotorClient
from passlib.context import CryptContext

from src.config.settings import settings

DEFAULT_MONGO_URI = "mongodb://localhost:27017/hof?authSource=admin"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create an application administrator in MongoDB.")
    parser.add_argument("--email", required=True, help="Administrator email address")
    parser.add_argument("--username", required=True, help="Administrator username")
    parser.add_argument("--full-name", required=True, help="Administrator full name")
    parser.add_argument(
        "--mongo-uri",
        default=DEFAULT_MONGO_URI,
        help=f"MongoDB connection URI (default: {DEFAULT_MONGO_URI})",
    )
    return parser.parse_args()


async def create_admin(
    mongo_uri: str,
    email: str,
    username: str,
    full_name: str,
    password: str,
) -> str:
    credentials = {}
    if settings.MONGO_USER and settings.MONGO_PASSWORD:
        credentials = {
            "username": settings.MONGO_USER,
            "password": settings.MONGO_PASSWORD.get_secret_value(),
        }

    client = AsyncIOMotorClient(mongo_uri, **credentials)
    db = client.get_default_database()

    try:
        existing = await db.users.find_one({"$or": [{"email": email}, {"username": username}]})
        if existing:
            raise RuntimeError("A user with that email or username already exists.")

        now = datetime.now(timezone.utc)
        result = await db.users.insert_one(
            {
                "username": username,
                "full_name": full_name,
                "email": email,
                "password": pwd_context.hash(password),
                "region_code": None,
                "role": "admin",
                "is_active": True,
                "is_email_verified": True,
                "created_at": now,
                "updated_at": now,
            }
        )
        return str(result.inserted_id)
    finally:
        client.close()


async def main() -> None:
    args = parse_args()
    password = getpass("Administrator password: ")
    confirm_password = getpass("Confirm administrator password: ")

    if password != confirm_password:
        raise RuntimeError("Passwords do not match.")
    if not password:
        raise RuntimeError("Password cannot be empty.")

    user_id = await create_admin(
        mongo_uri=args.mongo_uri,
        email=args.email,
        username=args.username,
        full_name=args.full_name,
        password=password,
    )
    print(f"Admin account created with ID: {user_id}")


if __name__ == "__main__":
    asyncio.run(main())
