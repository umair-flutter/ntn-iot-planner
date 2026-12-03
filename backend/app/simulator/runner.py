"""Simulator loops: history backfill (direct to the database) and live sending through
the real ingest paths (HTTP and MQTT) with each device's own API key."""

from __future__ import annotations

import asyncio
import logging
import struct
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import groupby

import aiomqtt
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.security import new_api_key
from app.models import Device
from app.services.ingest.mqtt_admin import device_topic, get_provisioner
from app.services.ingest.service import Item, schema_for, store
from app.services.payload.schema import PayloadSchema, encode
from app.simulator.provider import ConnectivityProvider, SimDevice, measurement_times
from app.simulator.values import values_at

log = logging.getLogger(__name__)


def sim_device(d: Device) -> SimDevice | None:
    if d.latitude is None or d.longitude is None or d.constellation_id is None:
        return None
    return SimDevice(
        id=d.id,
        name=d.name,
        latitude=d.latitude,
        longitude=d.longitude,
        altitude_m=d.altitude_m,
        constellation_id=d.constellation_id,
        reporting_interval_s=d.reporting_interval_s,
    )


async def simulated_devices(session: AsyncSession) -> list[Device]:
    q = select(Device).where(Device.is_simulated.is_(True)).order_by(Device.created_at)
    return list((await session.execute(q)).scalars())


async def backfill(
    sessionmaker: async_sessionmaker[AsyncSession],
    provider: ConnectivityProvider,
    days: float,
    now: datetime | None = None,
) -> dict[str, int]:
    """Readings for the last `days`, stored with the arrival time the provider predicts
    (only those that have arrived by now). Existing readings are left alone."""
    now = now or datetime.now(UTC)
    stored: dict[str, int] = {}
    async with sessionmaker() as session:
        devices = await simulated_devices(session)
    for d in devices:
        sd = sim_device(d)
        if sd is None:
            log.warning("skipping %s: needs a location and a constellation", d.name)
            continue
        times = measurement_times(d.id, d.reporting_interval_s, now - timedelta(days=days), now)
        arrivals = await provider.deliveries(sd, times)
        due = sorted((a, m) for m, a in arrivals.items() if a is not None and a <= now)
        async with sessionmaker() as session:
            dev = await session.get(Device, d.id)
            assert dev is not None
            schema = await schema_for(session, dev)
            n = 0
            for arrived, group in groupby(due, key=lambda x: x[0]):
                items = [_item(dev, schema, m, now - timedelta(days=days)) for _, m in group]
                res = await store(session, dev, items, "simulator", received_at=arrived)
                n += res.accepted
        stored[d.name] = n
        log.info("backfilled %s readings for %s", n, d.name)
    return stored


def _item(d: Device, schema: PayloadSchema | None, t: datetime, first: datetime) -> Item:
    values = values_at(d.id, d.longitude or 0.0, t, schema, first)
    if schema is not None:
        return Item(measured_at=t, payload=encode(schema, values))
    return Item(measured_at=t, values=values)


@dataclass
class _State:
    device: SimDevice
    key: str
    schema: PayloadSchema | None
    org_id: uuid.UUID
    use_mqtt: bool
    cursor: datetime
    pending: dict[datetime, datetime] = field(default_factory=dict)


@dataclass
class LiveSimulator:
    settings: Settings
    sessionmaker: async_sessionmaker[AsyncSession]
    provider: ConnectivityProvider
    api_url: str
    tick_s: float = 15.0
    mqtt: bool = True
    first_seen: datetime = field(default_factory=lambda: datetime.now(UTC) - timedelta(days=30))
    states: dict[uuid.UUID, _State] = field(default_factory=dict)

    async def prepare(self) -> None:
        """Give every simulated device a fresh API key the simulator holds in memory (keys
        are only stored hashed, so this is the only way to send as the device)."""
        provisioner = get_provisioner(self.settings)
        before = len(self.states)
        async with self.sessionmaker() as session:
            for i, d in enumerate(await simulated_devices(session)):
                if d.id in self.states:
                    continue
                sd = sim_device(d)
                if sd is None:
                    continue
                key = new_api_key()
                d.api_key_prefix, d.api_key_hash = key.prefix, key.hash
                await session.commit()
                mqtt_ok = self.mqtt and await provisioner.upsert_device(
                    d.organisation_id, d.id, key.key
                )
                schema = await schema_for(session, d)
                self.states[d.id] = _State(
                    device=sd,
                    key=key.key,
                    schema=schema,
                    org_id=d.organisation_id,
                    use_mqtt=bool(mqtt_ok and schema is not None and i % 2 == 1),
                    cursor=d.last_measured_at or datetime.now(UTC) - timedelta(hours=1),
                )
        if len(self.states) != before:
            log.info("simulating %d devices", len(self.states))

    async def tick(self, http: httpx.AsyncClient, now: datetime | None = None) -> int:
        now = now or datetime.now(UTC)
        sent = 0
        for st in self.states.values():
            new = measurement_times(st.device.id, st.device.reporting_interval_s, st.cursor, now)
            if new:
                st.cursor = new[-1]
                arrivals = await self.provider.deliveries(st.device, new)
                st.pending.update({m: a for m, a in arrivals.items() if a is not None})
            due = sorted(m for m, a in st.pending.items() if a <= now)
            if not due:
                continue
            try:
                await self._send(http, st, due)
            except (httpx.HTTPError, aiomqtt.MqttError) as e:
                log.warning("sending for %s failed (%s); will retry", st.device.name, e)
                continue
            for m in due:
                st.pending.pop(m, None)
            sent += len(due)
        return sent

    async def _send(self, http: httpx.AsyncClient, st: _State, due: list[datetime]) -> None:
        items = [
            values_at(st.device.id, st.device.longitude, m, st.schema, self.first_seen) for m in due
        ]
        if st.use_mqtt and st.schema is not None:
            async with aiomqtt.Client(
                self.settings.mqtt_host,
                self.settings.mqtt_port,
                username=str(st.device.id),
                password=st.key,
                identifier=f"sim-{st.device.id}",
            ) as client:
                for m, v in zip(due, items, strict=True):
                    msg = struct.pack("<I", int(m.timestamp())) + encode(st.schema, v)
                    await client.publish(device_topic(st.org_id, st.device.id), msg, qos=1)
            return
        body = {
            "readings": [
                {"measured_at": m.isoformat(), "values": v} for m, v in zip(due, items, strict=True)
            ]
        }
        r = await http.post(
            f"{self.api_url.rstrip('/')}/api/v1/ingest", json=body, headers={"X-API-Key": st.key}
        )
        r.raise_for_status()

    async def run(self) -> None:
        async with httpx.AsyncClient(timeout=20) as http:
            while True:
                await self.prepare()  # picks up devices added while running
                n = await self.tick(http)
                if n:
                    log.info("delivered %d simulated readings", n)
                await asyncio.sleep(self.tick_s)
