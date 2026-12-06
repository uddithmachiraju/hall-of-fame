"""Lightweight per-request stage timing (stdlib only).

Usage:
    result = await timed("rank_count", self.scores.count_documents(...))

The middleware in main.py opens a RequestTimings for each request when
REQUEST_TIMING_ENABLED=true and writes one JSON line per request to
logs/request_timings.jsonl. When no recorder is active, timed() just awaits.
"""

import json
import time
from contextvars import ContextVar
from typing import Any, Awaitable, TypeVar

T = TypeVar("T")


class RequestTimings:
    __slots__ = ("stages",)

    def __init__(self) -> None:
        # stage name -> [total_ms, call_count]
        self.stages: dict[str, list[float]] = {}

    def add(self, name: str, ms: float) -> None:
        entry = self.stages.get(name)
        if entry is None:
            self.stages[name] = [ms, 1]
        else:
            entry[0] += ms
            entry[1] += 1

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, (total_ms, n) in self.stages.items():
            out[f"{name}_ms"] = round(total_ms, 3)
            if n > 1:
                out[f"{name}_n"] = int(n)
        return out


_current: ContextVar[RequestTimings | None] = ContextVar("request_timings", default=None)


def begin_request() -> RequestTimings:
    timings = RequestTimings()
    _current.set(timings)
    return timings


def record(name: str, ms: float) -> None:
    """Record an already-measured duration (e.g. time spent waiting for a semaphore)."""

    timings = _current.get()
    if timings is not None:
        timings.add(name, ms)


async def timed(name: str, awaitable: Awaitable[T]) -> T:
    """Await `awaitable`, recording its wall time under `name` (also on exceptions)."""

    timings = _current.get()
    if timings is None:
        return await awaitable

    start = time.perf_counter()
    try:
        return await awaitable
    finally:
        timings.add(name, (time.perf_counter() - start) * 1000)


_sink = None


def write_record(path: str, method: str, route: str, status: int, timings: RequestTimings) -> None:
    global _sink
    if _sink is None:
        _sink = open(path, "a", encoding="utf-8", buffering=1)
    record = {"ts": round(time.time(), 3), "method": method, "path": route, "status": status, **timings.as_dict()}
    _sink.write(json.dumps(record) + "\n")
