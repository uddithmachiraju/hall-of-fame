from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # App Settings
    ENV: Literal["development", "production"] = Field(default="development", description="Application environment")
    APP_NAME: str = Field(default="ThrottleX", description="Name of the application")
    DEBUG: bool = Field(default=False, description="Debug mode")
    HOST: str = Field(default="0.0.0.0", description="Host to run the application on")
    PORT: int = Field(default=8000, description="Port to run the application on")
    APP_BASE_URL: str = Field(default="http://localhost:80", description="Base URL for the application")
    APP_VERSION: str = Field(default="0.1.0", description="Application version")

    # Database Settings
    MONGO_URI: str = Field(default=..., description="MongoDB connection URI")
    MONGO_USER: str | None = Field(
        default=None,
        description="MongoDB username. Passed to the driver separately from MONGO_URI so special characters need no escaping",
    )
    MONGO_PASSWORD: SecretStr | None = Field(default=None, description="MongoDB password (see MONGO_USER)")
    MONGO_DB: str | None = Field(
        default=None,
        description="Database name; docker compose uses it to build MONGO_URI (the app reads the name from the URI)",
    )

    # Email Verification Settings
    SMTP_HOST: str = Field(default="smtp.gmail.com", description="SMTP server host")
    SMTP_PORT: int = Field(default=587, description="SMTP server port")
    SMTP_USE_TLS: bool = Field(default=True, description="Whether to use TLS for SMTP connection")
    SMTP_USERNAME: str = Field(default=..., description="SMTP server username")
    SMTP_PASSWORD: str = Field(default=..., description="SMTP server password")
    SMTP_FROM_EMAIL: str = Field(default=..., description="Email address used as the sender for outgoing emails")
    EMAIL_VERIFY_EXPIRE_HOURS: int = Field(
        default=24, description="Expiration time for email verification tokens in hours"
    )

    # Authentication Settings
    JWT_SECRET_KEY: str = Field(default=..., description="Secret key for JWT token generation")
    JWT_ALGORITHM: str = Field(default="HS256", description="Algorithm used for JWT token generation")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=60, description="Access token expiration time in minutes")
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, description="Refresh token expiration time in days")

    # Observability Settings
    LOG_LEVEL: str = Field(default="INFO", description="Logging level")

    # Redis Settings
    REDIS_URL: str = Field(default=..., description="Redis connection URL")
    REDIS_MAX_CONNECTIONS: int = Field(
        default=50, description="Maximum number of connections in the Redis connection pool"
    )
    REDIS_SOCKET_CONNECT_TIMEOUT: int = Field(default=5, description="Socket connect timeout for Redis in seconds")
    REDIS_SOCKET_TIMEOUT: int = Field(default=5, description="Socket timeout for Redis in seconds")
    REDIS_HEALTH_CHECK_INTERVAL: int = Field(default=30, description="Health check interval for Redis in seconds")
    REDIS_RETRY_ON_TIMEOUT: bool = Field(default=True, description="Whether to retry on timeout for Redis operations")
    REDIS_CACHE_TTL: int = Field(default=3600, description="Time-to-live for cached items in Redis in seconds")

    # Server / driver sizing
    WORKERS: int = Field(
        default=1, ge=1, description="Number of uvicorn worker processes (ignored when ENV=development)"
    )
    MONGO_MIN_POOL_SIZE: int = Field(
        default=10, ge=0, description="Connections the Mongo driver keeps open per process"
    )
    MONGO_MAX_POOL_SIZE: int = Field(default=100, ge=1, description="Max Mongo connections per process")

    # Profiling
    REQUEST_TIMING_ENABLED: bool = Field(
        default=False, description="Write per-request stage timings to logs/request_timings.jsonl"
    )

    # Ranking Settings
    RANKING_BACKEND: Literal["redis", "mongo"] = Field(
        default="redis", description="Backend to use for ranking (redis or mongo)"
    )
    RANKING_BOARD_SET: Literal["global_all_time", "all"] = Field(
        default="global_all_time", description="Set of boards to update for ranking (global_all_time or all)"
    )

    MONGO_RANK_CONCURRENCY: int = Field(
        default=8,
        ge=1,
        description="Max rank-count queries a single process runs against MongoDB at once (Mongo ranking backend)",
    )
    MONGO_RANK_ON_WRITE: bool = Field(
        default=True,
        description=(
            "False = score submissions on the Mongo backend return each board's score with rank=null "
            "and skip all rank counts; fetch ranks via the leaderboard/rank endpoints instead"
        ),
    )
    MONGO_RANK_SCAN_CAP: int = Field(
        default=0,
        ge=0,
        description=(
            "0 = exact rank. N > 0 stops each rank count after N index entries, so any player ranked "
            "worse than N is reported as rank N+1 (bounded cost per board, Mongo ranking backend)"
        ),
    )

    # OpenTelemetry Settings
    OTEL_SERVICE_NAME: str = Field(default="leaderboard-api", description="OpenTelemetry service name")
    OTEL_DEPLOYMENT_ENVIRONMENT: str = Field(default="development", description="OpenTelemetry deployment environment")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    """Get application settings with caching."""
    return Settings()


settings: Settings = get_settings()
