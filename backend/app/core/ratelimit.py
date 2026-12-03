"""Fixed-window rate limiting on the shared cache (Redis in production)."""

from __future__ import annotations

import time

from fastapi import HTTPException, Request, status

from app.core.cache import Cache


def _now() -> float:
    return time.time()


def client_ip(request: Request) -> str:
    # Behind a reverse proxy, configure it to set the client address (e.g. uvicorn
    # --proxy-headers --forwarded-allow-ips); we never trust X-Forwarded-For ourselves.
    return request.client.host if request.client else "unknown"


async def enforce(cache: Cache, bucket: str, limit: int, window_s: int = 60) -> None:
    """Raise 429 once `bucket` has been hit more than `limit` times in the window."""
    now = _now()
    window = int(now // window_s)
    n = await cache.incr(f"rl:{bucket}:{window}", window_s + 1)
    if n > limit:
        retry = window_s - int(now % window_s)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many requests, try again later.",
            headers={"Retry-After": str(max(1, retry))},
        )
