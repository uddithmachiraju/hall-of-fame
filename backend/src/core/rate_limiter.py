import os
from fastapi import Request
from slowapi import Limiter
from src.config.settings import settings
from src.core.auth import decode_user_token

def client_ip(request: Request) -> str:
    # The ALB appends the real client IP as the last entry
    xff = request.headers.get("x-forwarded-for")
    return xff.split(",")[-1].strip() if xff else request.client.host

def user_key(request: Request) -> str:
    token = request.headers.get("authorization", "").partition(" ")[2]
    try:
        return f"user:{decode_user_token(token)['sub']}"
    except Exception:
        return client_ip(request)

limiter = Limiter(
    key_func=client_ip,
    storage_uri=settings.REDIS_URL,
    enabled=os.getenv("RATE_LIMIT_ENABLED", "true") == "true",
)
