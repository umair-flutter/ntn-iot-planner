"""Dependency checks used by the readiness endpoint."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import get_engine

logger = logging.getLogger(__name__)

Check = Callable[[], Awaitable[None]]
CHECK_TIMEOUT_S = 3.0


async def check_database() -> None:
    async with get_engine().connect() as conn:
        await conn.execute(text("SELECT 1"))


async def check_redis() -> None:
    client = Redis.from_url(get_settings().redis_url)
    try:
        await client.ping()
    finally:
        await client.aclose()


DEFAULT_CHECKS: dict[str, Check] = {"database": check_database, "redis": check_redis}


async def run_checks(checks: dict[str, Check]) -> dict[str, str]:
    """Run all checks concurrently. Returns name -> "ok" or "error: <type>".

    Error details are logged, not returned, so internals are not leaked to clients.
    """

    async def _one(name: str, check: Check) -> tuple[str, str]:
        try:
            await asyncio.wait_for(check(), timeout=CHECK_TIMEOUT_S)
        except Exception as exc:
            logger.warning("health check %s failed: %r", name, exc)
            return name, f"error: {type(exc).__name__}"
        return name, "ok"

    results = await asyncio.gather(*(_one(n, c) for n, c in checks.items()))
    return dict(results)
