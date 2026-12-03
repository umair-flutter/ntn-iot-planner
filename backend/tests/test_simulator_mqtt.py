"""Simulator (provider, values, live loop through real ingest) and MQTT message handling."""

from __future__ import annotations

import itertools
import json
import struct
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Device, Reading
from app.services.ingest.mqtt_ingest import handle_message, parse_message
from app.services.ingest.service import IngestError
from app.services.payload.schema import PayloadSchema, decode, encode
from app.simulator.provider import SimDevice, measurement_times
from app.simulator.runner import LiveSimulator, backfill
from app.simulator.values import values_at

V1 = "/api/v1"
ENV = PayloadSchema.model_validate(
    {
        "name": "env_sensor",
        "version_byte": True,
        "fields": [
            {"name": "temperature", "type": "i16", "scale": 0.01},
            {"name": "humidity", "type": "u8", "scale": 0.5},
            {"name": "battery_mv", "type": "u16"},
            {"name": "uptime_h", "type": "u16"},
        ],
    }
)


def test_measurement_times_are_regular_with_device_phase() -> None:
    a, b = uuid.uuid4(), uuid.uuid4()
    start = datetime(2026, 12, 1, tzinfo=UTC)
    ta = measurement_times(a, 3600, start, start + timedelta(days=1))
    assert len(ta) == 24
    assert all((y - x) == timedelta(hours=1) for x, y in itertools.pairwise(ta))
    # Continuing from the last time gives no repeats.
    more = measurement_times(a, 3600, ta[-1], ta[-1] + timedelta(hours=2))
    assert more[0] == ta[-1] + timedelta(hours=1)
    assert measurement_times(b, 3600, start, start + timedelta(days=1))[0] != ta[0]


def test_values_fit_the_schema_and_vary_daily() -> None:
    did = uuid.uuid4()
    first = datetime(2026, 11, 1, tzinfo=UTC)
    days = [values_at(did, 2.0, first + timedelta(hours=h), ENV, first) for h in range(24)]
    for v in days:
        assert decode(ENV, encode(ENV, v)) == pytest.approx(v)
    temps = [v["temperature"] for v in days]
    assert max(temps) - min(temps) > 5  # a daily cycle
    assert values_at(did, 2.0, first, None, first).keys() == {
        "temperature",
        "humidity",
        "battery_mv",
    }


class FixedDelay:
    """Provider stand-in: every reading arrives a fixed time after measurement."""

    name = "fixed"

    def __init__(self, delay: timedelta) -> None:
        self.delay = delay

    async def deliveries(
        self, device: SimDevice, measured: list[datetime]
    ) -> dict[datetime, datetime | None]:
        return {m: m + self.delay for m in measured}


async def _sim_device(api: AsyncClient, make_user: Callable[..., Any], c: dict[str, Any]) -> Any:
    u = await make_user()
    r = await api.post(
        f"{V1}/orgs/{u['org_id']}/devices",
        headers=u["headers"],
        json={
            "name": "sim",
            "latitude": 41.4,
            "longitude": 2.2,
            "constellation_id": c["id"],
            "reporting_interval_s": 600,
            "is_simulated": True,
        },
    )
    assert r.status_code == 201, r.text
    return u, r.json()["device"]


@pytest.mark.db
async def test_backfill_and_live_loop_through_ingest(
    api: AsyncClient,
    make_user: Callable[..., Any],
    make_constellation: Callable[..., Any],
    db_sessionmaker: Any,
) -> None:
    c = await make_constellation("Sim constellation")
    _, dev = await _sim_device(api, make_user, c)
    provider = FixedDelay(timedelta(minutes=30))
    # Simulated "now" 2 h in the past, so live sends are not in the server's future.
    now = datetime.now(UTC) - timedelta(hours=2)

    stored = await backfill(db_sessionmaker, provider, days=0.5, now=now)
    assert 68 <= stored["sim"] <= 70  # 12 h at 10 min = 72, minus ~3 still in flight

    sim = LiveSimulator(get_settings(), db_sessionmaker, provider, "http://test", mqtt=False)
    await sim.prepare()
    # Nothing due yet; one hour later the in-flight and new readings have arrived.
    assert await sim.tick(api, now) == 0
    sent = await sim.tick(api, now + timedelta(hours=1))
    assert 5 <= sent <= 10

    async with db_sessionmaker() as s:
        rows = list(
            (
                await s.execute(select(Reading).where(Reading.device_id == uuid.UUID(dev["id"])))
            ).scalars()
        )
    sources = {r.source for r in rows}
    assert sources == {"simulator", "http"}  # live readings came through real HTTP ingest
    backfilled = [r for r in rows if r.source == "simulator"]
    assert all(r.delay_s == pytest.approx(1800, abs=1) for r in backfilled)


def test_parse_message_formats() -> None:
    ts = int(datetime(2026, 12, 1, 12, tzinfo=UTC).timestamp())
    (item,) = parse_message(struct.pack("<I", ts) + b"\x01\x02")
    assert item.measured_at == datetime(2026, 12, 1, 12, tzinfo=UTC) and item.payload == b"\x01\x02"
    items = parse_message(
        json.dumps(
            {
                "readings": [
                    {"measured_at": "2026-12-01T00:00:00Z", "values": {"a": 1}},
                    {"measured_at": "2026-12-01T01:00:00Z", "payload_hex": "0102"},
                ]
            }
        ).encode()
    )
    assert [i.values for i in items] == [{"a": 1}, None]
    for bad in (b"\x01\x02", b'{"measured_at": "x"}', b"{not json"):
        with pytest.raises(IngestError):
            parse_message(bad)


@pytest.mark.db
async def test_handle_message_checks_topic_against_device(
    api: AsyncClient, make_user: Callable[..., Any], db_sessionmaker: Any
) -> None:
    schema = (
        await api.post(f"{V1}/payload-schemas", json={"definition": ENV.model_dump(mode="json")})
    ).json()
    u = await make_user()
    r = await api.post(
        f"{V1}/orgs/{u['org_id']}/devices",
        headers=u["headers"],
        json={"name": "m", "payload_schema_id": schema["id"]},
    )
    dev = r.json()["device"]
    t = datetime.now(UTC).replace(microsecond=0) - timedelta(minutes=20)
    msg = struct.pack("<I", int(t.timestamp())) + encode(
        ENV, {"temperature": 10.5, "humidity": 50, "battery_mv": 3600, "uptime_h": 7}
    )
    async with db_sessionmaker() as s:
        res = await handle_message(s, dev["mqtt_topic"], msg)
        assert res.accepted == 1
        stored = await s.scalar(select(Reading).where(Reading.device_id == uuid.UUID(dev["id"])))
        assert stored is not None and stored.source == "mqtt"
        assert stored.values["temperature"] == 10.5
        assert stored.delay_s == pytest.approx(1200, abs=5)
        # A topic naming another organisation is refused even for a real device id.
        wrong = dev["mqtt_topic"].replace(u["org_id"], str(uuid.uuid4()))
        with pytest.raises(IngestError, match="unknown device"):
            await handle_message(s, wrong, msg)
        with pytest.raises(IngestError, match="unexpected topic"):
            await handle_message(s, "orgs/x/devices/y/up", msg)
        d = await s.get(Device, uuid.UUID(dev["id"]))
        assert d is not None and d.last_received_at is not None
