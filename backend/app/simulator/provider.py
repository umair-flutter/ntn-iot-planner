"""Connectivity providers: when does a reading measured at time t reach the server?

``ConnectivityProvider`` is the seam for real networks: an implementation backed by an
operator's API (contact plans, delivery receipts) can replace ``SimulatedProvider``
without touching the simulator loop. No such operator integration is included.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import Cache
from app.core.config import Settings
from app.models import Constellation
from app.services.delay.model import DelayOptions, store_and_forward
from app.services.planning import compute_geometry

MAX_DAYS_PER_CALL = 7.0


@dataclass(frozen=True)
class SimDevice:
    id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    altitude_m: float
    constellation_id: uuid.UUID
    reporting_interval_s: int


class ConnectivityProvider(Protocol):
    name: str

    async def deliveries(
        self, device: SimDevice, measured: list[datetime]
    ) -> dict[datetime, datetime | None]:
        """Arrival time at the server for each measurement time (None: not delivered
        within the horizon the provider can see)."""
        ...


@dataclass
class SimulatedProvider:
    """Store-and-forward over predicted passes of the device's constellation and the
    configured ground stations (seeded ones are examples, not an operator network)."""

    sessionmaker: async_sessionmaker[AsyncSession]
    cache: Cache
    settings: Settings
    options: DelayOptions = field(default_factory=DelayOptions)
    min_elevation_deg: float = 15.0
    # Extra ground-segment latency (operator platform, backhaul), spread per reading.
    max_jitter_s: float = 120.0
    name: str = "simulated (orbit model)"

    def _jitter(self, device_id: uuid.UUID, t: datetime) -> timedelta:
        h = hashlib.sha256(f"{device_id}{t.isoformat()}".encode()).digest()
        return timedelta(seconds=self.max_jitter_s * int.from_bytes(h[:2], "big") / 65535)

    async def deliveries(
        self, device: SimDevice, measured: list[datetime]
    ) -> dict[datetime, datetime | None]:
        out: dict[datetime, datetime | None] = {}
        todo = sorted(measured)
        while todo:
            start = todo[0].replace(minute=0, second=0, microsecond=0)
            end = start + timedelta(days=MAX_DAYS_PER_CALL)
            chunk = [t for t in todo if t < end]
            todo = todo[len(chunk) :]
            days = max((chunk[-1] - start).total_seconds() / 86400 + 0.05, 0.05)
            async with self.sessionmaker() as session:
                constellation = await session.get(Constellation, device.constellation_id)
                if constellation is None:
                    out.update(dict.fromkeys(chunk))
                    continue
                geo = await compute_geometry(
                    session,
                    self.cache,
                    self.settings,
                    constellation,
                    latitude=device.latitude,
                    longitude=device.longitude,
                    altitude_m=device.altitude_m,
                    min_elevation_deg=self.min_elevation_deg,
                    days=days,
                    start=start,
                )
            res = store_and_forward(
                chunk,
                geo.device_intervals(),
                geo.contacts_by_satellite(),
                self.options,
                window_start=geo.start,
                window_end=geo.end,
            )
            for d in res.deliveries:
                out[d.measured_at] = (
                    d.delivered_at + self._jitter(device.id, d.measured_at)
                    if d.delivered_at
                    else None
                )
            for t in chunk:
                out.setdefault(t, None)
        return out


def measurement_times(
    device_id: uuid.UUID, interval_s: int, after: datetime, until: datetime
) -> list[datetime]:
    """Regular sampling times in (after, until], with a stable per-device phase so a
    fleet does not sample on the same second."""
    phase = int.from_bytes(hashlib.sha256(device_id.bytes).digest()[:4], "big") % interval_s
    epoch = datetime(2020, 1, 1, tzinfo=UTC)
    k = int(((after - epoch).total_seconds() - phase) // interval_s) + 1
    out: list[datetime] = []
    while True:
        t = epoch + timedelta(seconds=phase + k * interval_s)
        if t > until:
            return out
        if t > after:
            out.append(t)
        k += 1
