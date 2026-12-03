"""Integration tests: constellations, CelesTrak import, TLE upload/history, ground stations."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.cache import MemoryCache
from tests.conftest import FakeCelesTrak
from tests.tle_factory import make_tle

pytestmark = pytest.mark.db
V1 = "/api/v1"


async def test_create_list_get_delete_constellation(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    created = await make_constellation("Sateliot (test)", description="d")
    assert created["slug"] == "sateliot-test"
    assert created["satellite_count"] == 0 and created["is_custom"] is False

    listed = (await api.get(f"{V1}/constellations")).json()
    assert [c["slug"] for c in listed] == ["sateliot-test"]
    by_id = await api.get(f"{V1}/constellations/{created['id']}")
    assert by_id.status_code == 200 and by_id.json()["name"] == "Sateliot (test)"

    assert (await api.delete(f"{V1}/constellations/sateliot-test")).status_code == 204
    assert (await api.get(f"{V1}/constellations/sateliot-test")).status_code == 404


async def test_duplicate_slug_conflicts(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Alpha", slug="same")
    r = await api.post(f"{V1}/constellations", json={"name": "Beta", "slug": "same"})
    assert r.status_code == 409


async def test_celestrak_search(api: AsyncClient, fake_celestrak: FakeCelesTrak) -> None:
    r = await api.get(f"{V1}/celestrak/search", params={"name": "sateliot"})
    assert r.status_code == 200
    body = r.json()
    assert body["query"] == "SATELIOT" and body["from_cache"] is False
    assert {s["norad_id"] for s in body["results"]} == {60534, 60537, 60550, 60552}
    again = (await api.get(f"{V1}/celestrak/search", params={"name": "SATELIOT"})).json()
    assert again["from_cache"] is True
    assert len(fake_celestrak.requests) == 1


@pytest.mark.parametrize("name", ["ab", "x" * 41, "ISS; DROP"])
async def test_celestrak_search_validates_input(api: AsyncClient, name: str) -> None:
    assert (await api.get(f"{V1}/celestrak/search", params={"name": name})).status_code == 422


async def test_celestrak_rate_limit_maps_to_429(
    api: AsyncClient, fake_celestrak: FakeCelesTrak
) -> None:
    fake_celestrak.status_override = 403
    r = await api.get(f"{V1}/celestrak/search", params={"name": "SATELIOT"})
    assert r.status_code == 429


async def test_add_satellites_from_celestrak_and_refresh(
    api: AsyncClient,
    make_constellation: Callable[..., Any],
    fake_celestrak: FakeCelesTrak,
    memory_cache: MemoryCache,
) -> None:
    await make_constellation("Sateliot", slug="sateliot")
    r = await api.post(
        f"{V1}/constellations/sateliot/satellites", json={"norad_ids": [60534, 60550, 99999]}
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "satellites_added": 2,
        "tles_added": 2,
        "tles_unchanged": 0,
        "not_found": [99999],
        "failed": {},
        "rate_limited": False,
    }
    detail = (await api.get(f"{V1}/constellations/sateliot")).json()
    assert [s["norad_id"] for s in detail["satellites"]] == [60550, 60534]  # ordered by name
    for s in detail["satellites"]:
        assert s["source"] == "celestrak"
        assert s["tle_stale"] == (s["tle_age_days"] > detail["stale_after_days"])

    # Refresh: CelesTrak now has a newer element set for 60534 -> history grows.
    newer = make_tle(60534, datetime.now(UTC) - timedelta(hours=1), name="SATELIOT_2")
    fake_celestrak.by_catnr["60534"] = newer
    # The client cache hides new data for 2 h; expire it to simulate time passing.
    await memory_cache.delete("celestrak:CATNR:60534")
    r = await api.post(f"{V1}/constellations/sateliot/refresh")
    assert r.json()["tles_added"] == 1 and r.json()["tles_unchanged"] == 1

    sat_id = next(s["id"] for s in detail["satellites"] if s["norad_id"] == 60534)
    history = (await api.get(f"{V1}/satellites/{sat_id}/tles")).json()
    assert len(history) == 2
    assert history[0]["epoch"] > history[1]["epoch"]  # newest first
    assert {h["source"] for h in history} == {"celestrak"}


async def test_upload_custom_tles_marks_constellation_custom(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("My test sats", slug="mine")
    now = datetime.now(UTC)
    text = make_tle(90001, now, name="LAB-1") + make_tle(90002, now, name="LAB-2")
    r = await api.post(f"{V1}/constellations/mine/tles", json={"text": text})
    assert r.status_code == 200
    assert r.json()["satellites_added"] == 2 and r.json()["tles_added"] == 2
    again = await api.post(f"{V1}/constellations/mine/tles", json={"text": text})
    assert again.json()["tles_unchanged"] == 2 and again.json()["satellites_added"] == 0
    detail = (await api.get(f"{V1}/constellations/mine")).json()
    assert detail["is_custom"] is True
    assert {s["source"] for s in detail["satellites"]} == {"upload"}


async def test_upload_invalid_tle_rejected(
    api: AsyncClient, make_constellation: Callable[..., Any]
) -> None:
    await make_constellation("Bad", slug="bad")
    text = make_tle(90001, datetime.now(UTC)).replace("\n2 ", "\n2 9").rstrip() + "0" * 70
    r = await api.post(f"{V1}/constellations/bad/tles", json={"text": text})
    assert r.status_code == 422
    assert "invalid TLE" in r.json()["detail"]


async def test_stale_tle_flagged(api: AsyncClient, make_constellation: Callable[..., Any]) -> None:
    await make_constellation("Old", slug="old")
    old = make_tle(90003, datetime.now(UTC) - timedelta(days=10), name="OLD-1")
    await api.post(f"{V1}/constellations/old/tles", json={"text": old})
    detail = (await api.get(f"{V1}/constellations/old")).json()
    assert detail["stale_tle_count"] == 1
    assert detail["satellites"][0]["tle_stale"] is True
    assert 9.9 < detail["satellites"][0]["tle_age_days"] < 10.1


async def test_unknown_satellite_history_404(api: AsyncClient) -> None:
    r = await api.get(f"{V1}/satellites/00000000-0000-0000-0000-000000000000/tles")
    assert r.status_code == 404


# ---------- ground stations ----------


async def test_ground_station_crud(api: AsyncClient) -> None:
    body = {"name": "Lab roof", "latitude": 41.39, "longitude": 2.17, "altitude_m": 40}
    r = await api.post(f"{V1}/ground-stations", json=body)
    assert r.status_code == 201
    gs = r.json()
    assert gs["is_example"] is False and gs["min_elevation_deg"] == 10.0

    r = await api.patch(f"{V1}/ground-stations/{gs['id']}", json={"min_elevation_deg": 5})
    assert r.json()["min_elevation_deg"] == 5
    assert (await api.get(f"{V1}/ground-stations")).json()[0]["name"] == "Lab roof"
    assert (await api.delete(f"{V1}/ground-stations/{gs['id']}")).status_code == 204
    assert (await api.get(f"{V1}/ground-stations/{gs['id']}")).status_code == 404


@pytest.mark.parametrize(
    "bad",
    [
        {"latitude": 91},
        {"longitude": -181},
        {"min_elevation_deg": 90},
        {"name": "x"},
    ],
)
async def test_ground_station_validation(api: AsyncClient, bad: dict[str, Any]) -> None:
    body = {"name": "GS", "latitude": 0, "longitude": 0} | bad
    assert (await api.post(f"{V1}/ground-stations", json=body)).status_code == 422


async def test_ground_station_cannot_null_required_field(api: AsyncClient) -> None:
    gs = (
        await api.post(f"{V1}/ground-stations", json={"name": "GS", "latitude": 0, "longitude": 0})
    ).json()
    r = await api.patch(f"{V1}/ground-stations/{gs['id']}", json={"latitude": None})
    assert r.status_code == 422


async def test_seed_marks_examples(db_sessionmaker: Any) -> None:
    from sqlalchemy import select

    from app.cli import seed_ground_stations
    from app.models import GroundStation

    async with db_sessionmaker() as session:
        res = type("R", (), {"session": session})()
        first = await seed_ground_stations(res)  # type: ignore[arg-type]
        second = await seed_ground_stations(res)  # type: ignore[arg-type]
        assert first["added"] >= 5 and second["added"] == 0  # idempotent
        rows = (await session.execute(select(GroundStation))).scalars().all()
        assert all(g.is_example and g.name.startswith("Example GS") for g in rows)
        assert all("Not an operator ground station" in (g.notes or "") for g in rows)
