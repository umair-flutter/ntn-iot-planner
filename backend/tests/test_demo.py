"""One-command demo seeding: idempotent, labelled, works offline."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy import func, select

from app.cli import seed_examples
from app.core.cache import MemoryCache
from app.demo import DEMO_ORG, seed_demo
from app.models import AlertRule, Device, Satellite
from app.services.orbit.celestrak import CelesTrakClient

pytestmark = pytest.mark.db
PW = "demo password 123"


async def test_demo_seed_is_idempotent_and_usable(
    api: AsyncClient, db_sessionmaker: Any, fake_celestrak: Any, memory_cache: MemoryCache
) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(fake_celestrak))
    client = CelesTrakClient(memory_cache, "https://celestrak.test/gp.php", http=http)
    async with db_sessionmaker() as s:
        await seed_examples(type("R", (), {"session": s})())  # type: ignore[arg-type]
        first = await seed_demo(s, client, email="Demo@Example.com", password=PW, devices=4)
        second = await seed_demo(s, client, email="demo@example.com", password="other", devices=4)
        assert first.created_user and not second.created_user
        assert first.tle_source == "CelesTrak (live)" and second.tle_source == "existing"
        assert len(first.devices_added) == 4 and second.devices_added == []
        devices = list((await s.execute(select(Device))).scalars())
        assert len(devices) == 4 and all(d.is_simulated for d in devices)
        assert await s.scalar(select(func.count()).select_from(AlertRule)) == 2
    await http.aclose()

    # The demo user signs in with the first password and owns the labelled organisation.
    r = await api.post("/api/v1/auth/login", json={"email": "demo@example.com", "password": PW})
    assert r.status_code == 200
    [m] = r.json()["user"]["memberships"]
    assert m["organisation_name"] == DEMO_ORG and m["role"] == "owner"


async def test_demo_seed_offline_uses_snapshot(
    db_sessionmaker: Any, memory_cache: MemoryCache
) -> None:
    def offline(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network")

    http = httpx.AsyncClient(transport=httpx.MockTransport(offline))
    client = CelesTrakClient(memory_cache, "https://celestrak.test/gp.php", http=http)
    async with db_sessionmaker() as s:
        await seed_examples(type("R", (), {"session": s})())  # type: ignore[arg-type]
        res = await seed_demo(s, client, email="d@example.com", password=PW, devices=2)
        assert res.tle_source.startswith("bundled CelesTrak snapshot")
        assert await s.scalar(select(func.count()).select_from(Satellite)) == 4
    await http.aclose()
