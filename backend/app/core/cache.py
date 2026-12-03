"""Small key-value cache abstraction: Redis in the app, in-memory in tests."""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Protocol

from redis.asyncio import Redis

from app.core.config import get_settings


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def set(self, key: str, value: str, ttl_s: int) -> None: ...
    async def delete(self, key: str) -> None: ...
    async def incr(self, key: str, ttl_s: int) -> int:
        """Increment a counter; the TTL starts with the first increment."""
        ...


class RedisCache:
    def __init__(self, client: Redis) -> None:
        self._r = client

    async def get(self, key: str) -> str | None:
        value = await self._r.get(key)
        if value is None:
            return None
        return value.decode() if isinstance(value, bytes) else str(value)

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        await self._r.set(key, value, ex=max(1, ttl_s))

    async def delete(self, key: str) -> None:
        await self._r.delete(key)

    async def incr(self, key: str, ttl_s: int) -> int:
        async with self._r.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, max(1, ttl_s), nx=True)
            n, _ = await pipe.execute()
        return int(n)


class MemoryCache:
    """Process-local cache with TTL. For tests and single-process tools only."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[float, str]] = {}

    async def get(self, key: str) -> str | None:
        item = self._data.get(key)
        if item is None:
            return None
        expires, value = item
        if time.monotonic() >= expires:
            self._data.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, ttl_s: int) -> None:
        self._data[key] = (time.monotonic() + max(1, ttl_s), value)

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def incr(self, key: str, ttl_s: int) -> int:
        item = self._data.get(key)
        if item is None or time.monotonic() >= item[0]:
            self._data[key] = (time.monotonic() + max(1, ttl_s), "1")
            return 1
        n = int(item[1]) + 1
        self._data[key] = (item[0], str(n))
        return n


@lru_cache
def _redis_client() -> Redis:
    return Redis.from_url(get_settings().redis_url)


def get_cache() -> Cache:
    """FastAPI dependency."""
    return RedisCache(_redis_client())
