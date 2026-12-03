"""Integration tests for GET /api/v1/passes, including caching and TLE warnings."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from tests.tle_factory import make_tle

pytestmark = pytest.mark.db
V1 = "/api/v1"
BARCELONA = {"lat": 41.39, "lon": 2.17, "alt": 50}


async def _sateliot(api: AsyncClient, make_constellation: Callable[..., Any]) -> None:
    await make_constellation("Sateliot", slug="sateliot")
    r = await api.post(
        f"{V1}/constellations/sateliot/satellites",
        json={"norad_ids": [60534, 60537, 60550, 60552]},
    )
    assert r.json()["tles_added"] == 4


async def test_passes_basic_shape_and_next_pass(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await _sateliot(api, make_constellation)
    r = await api.get(
        f"{V1}/passes", params={**BARCELONA, "constellation": "sateliot", "days": 2, "min_el": 10}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["constellation_name"] == "Sateliot"
    assert body["location"] == {"latitude": 41.39, "longitude": 2.17, "altitude_m": 50.0}
    assert body["min_elevation_deg"] == 10
    assert len(body["passes"]) > 5  # 4 polar LEO sats over 2 days at mid-latitude
    assert {p["norad_id"] for p in body["passes"]} <= {60534, 60537, 60550, 60552}
    first = body["passes"][0]
    assert body["next_pass"] == first
    assert body["seconds_to_next_aos"] is not None and body["seconds_to_next_aos"] >= 0
    for p in body["passes"]:
        assert p["aos"] <= p["tca"] <= p["los"]
        assert p["max_elevation_deg"] >= 10
    assert body["cached"] is False
    assert body["prediction_errors"] == {} and body["satellites_without_tle"] == []


async def test_second_request_is_cached_and_fast(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await _sateliot(api, make_constellation)
    params = {**BARCELONA, "constellation": "sateliot", "days": 7}
    first = (await api.get(f"{V1}/passes", params=params)).json()
    t0 = time.perf_counter()
    second = (await api.get(f"{V1}/passes", params=params)).json()
    elapsed = time.perf_counter() - t0
    assert second["cached"] is True and first["cached"] is False
    assert second["passes"] == first["passes"]
    assert elapsed < 1.0
    # A nearby point (same 4-decimal rounding) shares the cache entry.
    near = (await api.get(f"{V1}/passes", params={**params, "lat": 41.390001})).json()
    assert near["cached"] is True


async def test_new_tle_invalidates_cache(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Lab", slug="lab")
    now = datetime.now(UTC)
    await api.post(
        f"{V1}/constellations/lab/tles", json={"text": make_tle(90010, now - timedelta(hours=2))}
    )
    params = {**BARCELONA, "constellation": "lab", "days": 1}
    v1 = (await api.get(f"{V1}/passes", params=params)).json()
    await api.post(
        f"{V1}/constellations/lab/tles", json={"text": make_tle(90010, now - timedelta(hours=1))}
    )
    v2 = (await api.get(f"{V1}/passes", params=params)).json()
    assert v1["tle_version"] != v2["tle_version"]
    assert v2["cached"] is False


async def test_stale_tle_warning_and_missing_tle_listed(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Old", slug="old")
    old = make_tle(90020, datetime.now(UTC) - timedelta(days=5), name="OLD-SAT")
    await api.post(f"{V1}/constellations/old/tles", json={"text": old})
    body = (await api.get(f"{V1}/passes", params={**BARCELONA, "constellation": "old"})).json()
    assert len(body["tle_warnings"]) == 1
    warning = body["tle_warnings"][0]
    assert warning["satellite_name"] == "OLD-SAT" and 4.9 < warning["age_days"] < 5.1


async def test_constellation_without_satellites_gives_no_passes(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Empty", slug="empty")
    body = (await api.get(f"{V1}/passes", params={**BARCELONA, "constellation": "empty"})).json()
    assert body["passes"] == [] and body["next_pass"] is None
    assert body["seconds_to_next_aos"] is None


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"constellation": "nope"}, 404),
        ({"constellation": "x", "days": 8}, 422),
        ({"constellation": "x", "days": 0}, 422),
        ({"constellation": "x", "lat": 95}, 422),
        ({"constellation": "x", "min_el": 90}, 422),
    ],
)
async def test_passes_validation(api: AsyncClient, params: dict[str, Any], status: int) -> None:
    r = await api.get(f"{V1}/passes", params={**BARCELONA, **params})
    assert r.status_code == status


async def test_perf_20_satellites_7_days_uncached(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Twenty", slug="twenty")
    now = datetime.now(UTC)
    text = "".join(
        make_tle(91000 + i, now, raan=i * 18.0, mean_anomaly=i * 37.0, name=f"PERF-{i}")
        for i in range(20)
    )
    await api.post(f"{V1}/constellations/twenty/tles", json={"text": text})
    params = {**BARCELONA, "constellation": "twenty", "days": 7, "min_el": 15}
    t0 = time.perf_counter()
    body = (await api.get(f"{V1}/passes", params=params)).json()
    uncached = time.perf_counter() - t0
    t0 = time.perf_counter()
    await api.get(f"{V1}/passes", params=params)
    cached = time.perf_counter() - t0
    assert len(body["passes"]) > 100
    assert uncached < 5.0, uncached  # requirement: < 5 s uncached
    assert cached < 1.0, cached  # requirement: < 1 s cached
