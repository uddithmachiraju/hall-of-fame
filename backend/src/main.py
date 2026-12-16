import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from src.api.auth.router import router as auth_router
from src.api.games.router import router as game_router
from src.api.leaderboard.router import router as leaderboard_router
from src.api.players.router import router as player_router
from src.config.logging import get_logger, setup_logging
from src.config.settings import get_settings
from src.core.deps_container import container
from src.core.redis import check_redis_health
from src.db.indexes import create_indexes
from src.db.mongo_db import check_db_health
from src.utils.timing import begin_request, write_record
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from src.config.telemetry import configure_telemetry


settings = get_settings()
provider, tracer = configure_telemetry()


def _redact_uri(uri: str) -> str:
    """Drop credentials and query string so connection URIs are safe to log."""

    parts = urlsplit(uri)
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname or ''}{port}{parts.path}"


setup_logging()
logger = get_logger(__name__)

app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("app_starting", env=settings.ENV, version=settings.APP_VERSION)

    await container.initialize()

    if not await check_redis_health():
        logger.error(
            "redis_connection_failed", redis_url=settings.REDIS_URL, env=settings.ENV, version=settings.APP_VERSION
        )
        raise RuntimeError("Redis connection failed. Application startup aborted.")

    if not await check_db_health():
        logger.error(
            "database_connection_failed", database=_redact_uri(settings.MONGO_URI), env=settings.ENV, version=settings.APP_VERSION
        )
        raise RuntimeError("Database connection failed. Application startup aborted.")

    await create_indexes()

    yield
    provider.shutdown()

    logger.info("app_stopping", env=settings.ENV, version=settings.APP_VERSION)


app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION, lifespan=lifespan, debug=settings.DEBUG)
FastAPIInstrumentor.instrument_app(app)

app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"]
)
app.include_router(auth_router, prefix="/auth", tags=["Authentication"])
app.include_router(game_router, prefix="/games", tags=["Games"])
app.include_router(player_router, prefix="/players", tags=["Players"])
app.include_router(leaderboard_router, prefix="/leaderboards", tags=["Leaderboards"])


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Middleware to add process time header to the response."""

    start_time = time.perf_counter()
    timings = begin_request() if settings.REQUEST_TIMING_ENABLED else None

    response = await call_next(request)

    elapsed_ms = (time.perf_counter() - start_time) * 1000
    response.headers["X-Process-Time"] = f"{elapsed_ms:.2f}"  # milliseconds

    if timings is not None:
        timings.add("total_request", elapsed_ms)
        write_record("logs/request_timings.jsonl", request.method, request.url.path, response.status_code, timings)

    return response


if __name__ == "__main__":
    uvicorn.run(
        "src.main:app",
        host=settings.HOST,
        port=settings.PORT,
        log_level=settings.LOG_LEVEL.lower(),
        reload=settings.ENV == "development",
        workers=1 if settings.ENV == "development" else settings.WORKERS,
        limit_concurrency=500,
    )
