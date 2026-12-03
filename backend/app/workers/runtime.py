"""Run async service code from sync contexts (Celery tasks, CLI) with fresh resources.

Each run gets its own event loop, DB engine and Redis client, so nothing is shared
across loops (pooled connections are bound to the loop that created them).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.cache import RedisCache
from app.core.config import Settings, get_settings
from app.core.eventloop import new_selector_loop
from app.services.orbit.celestrak import CelesTrakClient


@dataclass
class Resources:
    settings: Settings
    session: AsyncSession
    cache: RedisCache
    celestrak: CelesTrakClient


@asynccontextmanager
async def resources() -> AsyncIterator[Resources]:
    settings = get_settings()
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    redis = Redis.from_url(settings.redis_url)
    cache = RedisCache(redis)
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            yield Resources(
                settings=settings,
                session=session,
                cache=cache,
                celestrak=CelesTrakClient(
                    cache,
                    settings.celestrak_base_url,
                    min_interval_s=settings.celestrak_min_interval_minutes * 60,
                    backoff_s=settings.celestrak_backoff_minutes * 60,
                ),
            )
    finally:
        await redis.aclose()
        await engine.dispose()


def run[T](fn: Callable[[Resources], Awaitable[T]]) -> T:
    async def _main() -> T:
        async with resources() as res:
            return await fn(res)

    with asyncio.Runner(loop_factory=new_selector_loop) as runner:
        return runner.run(_main())
