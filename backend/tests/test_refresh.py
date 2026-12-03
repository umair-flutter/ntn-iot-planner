"""TLE refresh across constellations: de-duplication, history, rate-limit stop."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.cache import MemoryCache
from app.models import Tle
from app.services.orbit.celestrak import CelesTrakClient
from app.services.orbit.refresh import refresh_all
from tests.conftest import FakeCelesTrak

pytestmark = pytest.mark.db
V1 = "/api/v1"


async def _setup(api: AsyncClient, make_constellation: Callable[..., Any]) -> None:
    for slug in ("one", "two"):
        await make_constellation(f"Const {slug}", slug=slug)
        await api.post(f"{V1}/constellations/{slug}/satellites", json={"norad_ids": [25544, 60534]})


async def test_refresh_all_fetches_each_norad_once(
    api: AsyncClient, make_constellation: Callable[..., Any], db_sessionmaker: Any
) -> None:
    await _setup(api, make_constellation)
    fake = FakeCelesTrak()
    client = CelesTrakClient(
        MemoryCache(),
        "https://celestrak.test/gp.php",
        http=httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )
    async with db_sessionmaker() as session:
        summary = await refresh_all(session, client)
        tle_count = (await session.execute(select(func.count()).select_from(Tle))).scalar()
    assert len(fake.requests) == 2  # 4 satellites, 2 unique NORAD IDs
    assert summary.unchanged == 4 and summary.new_tles == 0
    assert tle_count == 4  # same epochs: no duplicate history rows


async def test_refresh_stops_when_rate_limited(
    api: AsyncClient, make_constellation: Callable[..., Any], db_sessionmaker: Any
) -> None:
    await _setup(api, make_constellation)
    fake = FakeCelesTrak()
    fake.status_override = 403
    client = CelesTrakClient(
        MemoryCache(),
        "https://celestrak.test/gp.php",
        http=httpx.AsyncClient(transport=httpx.MockTransport(fake)),
    )
    async with db_sessionmaker() as session:
        summary = await refresh_all(session, client)
    assert summary.rate_limited is True
    assert len(fake.requests) == 1
