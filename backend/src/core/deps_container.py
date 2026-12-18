from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from opentelemetry import trace

if TYPE_CHECKING:
    from src.services.redis.redis_service import RedisServer


@dataclass
class AppComponents:
    """Central container for application components."""

    redis_service: RedisServer | None = field(default=None)

    async def initialize(self):
        """Initialize all application components."""

        from src.core.redis import get_redis_client
        from src.services.redis.redis_service import RedisServer

        self.redis_service = RedisServer(await get_redis_client())

    @property
    def redis(self) -> "RedisServer":
        """Get the Redis service instance."""

        if self.redis_service is None:
            raise RuntimeError("Redis service is not initialized.")

        return self.redis_service

    @property
    def tracer(self):
        """Get the OpenTelemetry tracer."""

        return trace.get_tracer("leaderboard-api")


container = AppComponents()


def get_redis_service() -> "RedisServer":
    return container.redis


def get_tracer():
    return container.tracer
