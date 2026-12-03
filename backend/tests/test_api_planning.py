"""Integration: /delay-model, /power-plan and /modem-profiles on real orbit geometry."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.db
V1 = "/api/v1"
START = "2026-12-03T12:00:00+00:00"  # matches the recorded TLE epochs
LOC = {
    "lat": 41.39,
    "lon": 2.17,
    "alt": 50,
    "constellation": "sateliot",
    "days": 2,
    "min_el": 10,
    "start": START,
}


@pytest.fixture
async def setup(
    api: AsyncClient, make_constellation: Callable[..., Any], db_sessionmaker: Any
) -> None:
    from app.cli import seed_examples

    await make_constellation("Sateliot", slug="sateliot")
    await api.post(
        f"{V1}/constellations/sateliot/satellites", json={"norad_ids": [60534, 60537, 60550, 60552]}
    )
    async with db_sessionmaker() as session:
        await seed_examples(type("R", (), {"session": session})())  # type: ignore[arg-type]


@pytest.mark.usefixtures("setup")
async def test_delay_model_store_and_forward_vs_bent_pipe(api: AsyncClient) -> None:
    r = await api.post(f"{V1}/delay-model", json={**LOC, "readings_per_day": 24})
    assert r.status_code == 200, r.text
    body = r.json()
    sf, bp = body["store_and_forward"], body["bent_pipe"]
    assert sf["readings"] == 48 and bp["readings"] == 48
    assert sf["delivered"] == 48  # polar LEO + example polar stations: everything arrives
    assert 0 < sf["median_delay_s"] <= sf["p90_delay_s"] <= sf["worst_delay_s"]
    assert sf["pct_within_1h"] <= sf["pct_within_6h"] <= sf["pct_within_24h"] == 100
    # Bundling: far fewer radio sessions than readings.
    assert 0 < sf["sessions_per_day"] < 24
    # Bent-pipe delivers less (or later) than store-and-forward.
    assert bp["delivered"] <= sf["delivered"]
    assert len(body["sf_delays_s"]) == 48
    assert body["device_passes"] and body["gs_contacts"]
    assert any("EXAMPLE ground stations" in w for w in body["warnings"])
    assert all(g["is_example"] for g in body["ground_stations"])
    again = (await api.post(f"{V1}/delay-model", json={**LOC, "readings_per_day": 96})).json()
    assert again["cached_geometry"] is True


@pytest.mark.usefixtures("setup")
async def test_delay_model_without_ground_stations_delivers_nothing(api: AsyncClient) -> None:
    body = (await api.post(f"{V1}/delay-model", json={**LOC, "ground_station_ids": []})).json()
    assert body["store_and_forward"]["delivered"] == 0
    assert any("No ground stations" in w for w in body["warnings"])


@pytest.mark.usefixtures("setup")
async def test_delay_model_options_change_result(api: AsyncClient) -> None:
    bundled = (await api.post(f"{V1}/delay-model", json={**LOC, "readings_per_day": 96})).json()
    single = (
        await api.post(
            f"{V1}/delay-model", json={**LOC, "readings_per_day": 96, "options": {"bundle": False}}
        )
    ).json()
    assert single["store_and_forward"]["sessions"] > bundled["store_and_forward"]["sessions"]


async def test_delay_model_unknown_constellation(api: AsyncClient) -> None:
    r = await api.post(f"{V1}/delay-model", json={**LOC, "constellation": "nope"})
    assert r.status_code == 404


@pytest.mark.usefixtures("setup")
async def test_power_plan_uses_delay_model_sessions_and_sweeps(api: AsyncClient) -> None:
    profiles = (await api.get(f"{V1}/modem-profiles")).json()
    assert len(profiles) == 3 and all(p["is_example"] for p in profiles)
    assert all("replace with your modem's datasheet" in p["name"] for p in profiles)
    body = {
        "battery": {"capacity_mah": 3400, "derating_pct": 20, "sensor_charge_uah": 20},
        "modem_profile_id": profiles[0]["id"],
        "readings_per_day": 24,
        "location": LOC,
    }
    r = await api.post(f"{V1}/power-plan", json=body)
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["sessions_source"] == "delay_model" and plan["modem_is_example"] is True
    assert plan["budget"]["sessions_per_day"] < 24  # bundled: fewer sessions than readings
    lives = [p["battery_life_days"] for p in plan["sweep"]]
    intervals = [p["interval_min"] for p in plan["sweep"]]
    assert intervals == sorted(intervals)
    assert lives[-1] >= lives[0]  # reporting less often never shortens life
    assert all(p["median_delay_s"] is not None for p in plan["sweep"])
    assert any("Example modem values" in w for w in plan["warnings"])


async def test_power_plan_manual_sessions_and_inline_modem(api: AsyncClient) -> None:
    body = {
        "battery": {"capacity_mah": 2000, "derating_pct": 20, "sensor_charge_uah": 50},
        "modem": {
            "tx_current_ma": 100,
            "rx_current_ma": 50,
            "sleep_current_ua": 10,
            "attach_time_s": 10,
            "session_time_s": 20,
            "tx_duty": 0.25,
        },
        "readings_per_day": 24,
        "sessions_per_day": 4,
        "sweep_interval_min": [60],
    }
    plan = (await api.post(f"{V1}/power-plan", json=body)).json()
    assert plan["sessions_source"] == "manual"
    assert plan["budget"]["battery_life_days"] == pytest.approx(472.8, abs=0.1)  # hand-checked


@pytest.mark.parametrize(
    "bad",
    [
        {"modem_profile_id": None, "modem": None},
        {"sessions_per_day": None},
        {"sweep_interval_min": [0]},
    ],
)
async def test_power_plan_validation(api: AsyncClient, bad: dict[str, Any]) -> None:
    body = {
        "battery": {"capacity_mah": 1000},
        "modem": {
            "tx_current_ma": 1,
            "rx_current_ma": 1,
            "sleep_current_ua": 1,
            "attach_time_s": 1,
            "session_time_s": 1,
        },
        "sessions_per_day": 1,
    } | bad
    assert (await api.post(f"{V1}/power-plan", json=body)).status_code == 422


async def test_modem_profile_crud(api: AsyncClient) -> None:
    body = {
        "name": "My modem",
        "tx_current_ma": 200,
        "rx_current_ma": 40,
        "sleep_current_ua": 2,
        "attach_time_s": 15,
        "session_time_s": 10,
    }
    p = (await api.post(f"{V1}/modem-profiles", json=body)).json()
    assert p["is_example"] is False and p["tx_duty"] == 0.3
    upd = await api.put(f"{V1}/modem-profiles/{p['id']}", json=body | {"tx_current_ma": 150})
    assert upd.json()["tx_current_ma"] == 150
    assert (await api.delete(f"{V1}/modem-profiles/{p['id']}")).status_code == 204
    assert (await api.get(f"{V1}/modem-profiles/{p['id']}")).status_code == 404
    bad = await api.post(f"{V1}/modem-profiles", json=body | {"tx_duty": 2})
    assert bad.status_code == 422
