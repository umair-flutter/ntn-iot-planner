"""Planning orchestration: orbit geometry -> delay model -> power budget.

Geometry (device passes + every ground station's contacts) is the expensive part, so it
is computed once per (TLE version, location, stations, mask, window) and cached in Redis.
The delay and power models then run on it in milliseconds, which makes sweeping the
reporting interval cheap.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings
from app.models import Constellation, GroundStation
from app.services.delay.model import (
    DelayOptions,
    DelayResult,
    Interval,
    bent_pipe,
    reading_times,
    store_and_forward,
)
from app.services.orbit.passes import SatelliteElements, predict_passes
from app.services.orbit.repository import latest_elements

# Readings near the end of the window still need time to reach a ground station.
DELIVERY_TAIL_DAYS = 2.0


@dataclass(frozen=True)
class ContactInterval:
    satellite_id: str
    satellite_name: str
    start: datetime
    end: datetime
    max_elevation_deg: float
    ground_station_id: str | None = None
    ground_station_name: str | None = None


@dataclass
class Geometry:
    start: datetime
    end: datetime  # end of the reading window
    horizon: datetime  # end of passes/contacts (window + delivery tail)
    device_passes: list[ContactInterval]
    gs_contacts: list[ContactInterval]
    stations: list[GroundStation]
    stale_satellites: list[str]
    satellites_without_tle: list[str]
    cached: bool

    def device_intervals(self) -> list[Interval]:
        return [Interval(p.satellite_id, p.start, p.end) for p in self.device_passes]

    def contacts_by_satellite(self) -> dict[str, list[Interval]]:
        out: dict[str, list[Interval]] = {}
        for c in self.gs_contacts:
            out.setdefault(c.satellite_id, []).append(Interval(c.satellite_id, c.start, c.end))
        return out


def bucket_start(now: datetime, bucket_s: int) -> datetime:
    epoch = int(now.timestamp())
    return datetime.fromtimestamp(epoch - epoch % bucket_s, tz=UTC)


async def load_stations(session: AsyncSession, ids: list[str] | None) -> list[GroundStation]:
    stmt = select(GroundStation).order_by(GroundStation.name)
    rows = list((await session.execute(stmt)).scalars())
    if ids is not None:
        wanted = set(ids)
        rows = [g for g in rows if str(g.id) in wanted]
    return rows


def _predict(
    sats: list[SatelliteElements],
    lat: float,
    lon: float,
    alt: float,
    start: datetime,
    end: datetime,
    min_el: float,
    gs: GroundStation | None = None,
) -> list[ContactInterval]:
    res = predict_passes(
        sats,
        latitude=lat,
        longitude=lon,
        altitude_m=alt,
        start=start,
        end=end,
        min_elevation_deg=min_el,
    )
    return [
        ContactInterval(
            satellite_id=p.satellite_id,
            satellite_name=p.satellite_name,
            start=p.aos,
            end=p.los,
            max_elevation_deg=p.max_elevation_deg,
            ground_station_id=None if gs is None else str(gs.id),
            ground_station_name=None if gs is None else gs.name,
        )
        for p in res.passes
    ]


def _encode(items: list[ContactInterval]) -> list[dict[str, object]]:
    return [{**c.__dict__, "start": c.start.isoformat(), "end": c.end.isoformat()} for c in items]


def _decode(items: list[dict[str, object]]) -> list[ContactInterval]:
    out = []
    for d in items:
        start = datetime.fromisoformat(str(d["start"]))
        end = datetime.fromisoformat(str(d["end"]))
        out.append(ContactInterval(**{**d, "start": start, "end": end}))  # type: ignore[arg-type]
    return out


async def compute_geometry(
    session: AsyncSession,
    cache: Cache,
    settings: Settings,
    constellation: Constellation,
    *,
    latitude: float,
    longitude: float,
    altitude_m: float,
    min_elevation_deg: float,
    days: float,
    start: datetime | None = None,
    ground_station_ids: list[str] | None = None,
) -> Geometry:
    start = start or bucket_start(datetime.now(UTC), settings.pass_cache_bucket_s)
    end = start + timedelta(days=days)
    horizon = end + timedelta(days=DELIVERY_TAIL_DAYS)
    lat, lon, alt = round(latitude, 4), round(longitude, 4), round(altitude_m / 10) * 10
    elements = await latest_elements(session, constellation)
    stations = await load_stations(session, ground_station_ids)

    now = datetime.now(UTC)
    stale = sorted(
        s.name
        for s in elements.satellites
        if (now - elements.epochs[s.satellite_id]).total_seconds() / 86400 > settings.tle_stale_days
    )
    gs_sig = ",".join(
        f"{g.id}:{g.latitude}:{g.longitude}:{g.altitude_m}:{g.min_elevation_deg}" for g in stations
    )
    key = (
        "geometry:"
        + hashlib.sha256(
            f"{constellation.id}|{elements.version}|{lat}|{lon}|{alt}|{min_elevation_deg}|"
            f"{start.isoformat()}|{horizon.isoformat()}|{gs_sig}".encode()
        ).hexdigest()[:32]
    )

    cached = await cache.get(key)
    if cached is not None:
        data = json.loads(cached)
        device, contacts, from_cache = _decode(data["device"]), _decode(data["gs"]), True
    else:
        sats = elements.satellites

        def work() -> tuple[list[ContactInterval], list[ContactInterval]]:
            dev = _predict(sats, lat, lon, alt, start, horizon, min_elevation_deg)
            gs_all: list[ContactInterval] = []
            for g in stations:
                gs_all += _predict(
                    sats,
                    g.latitude,
                    g.longitude,
                    g.altitude_m,
                    start,
                    horizon,
                    g.min_elevation_deg,
                    g,
                )
            return dev, gs_all

        device, contacts = await asyncio.to_thread(work)
        await cache.set(
            key,
            json.dumps({"device": _encode(device), "gs": _encode(contacts)}),
            settings.pass_cache_ttl_s,
        )
        from_cache = False

    return Geometry(
        start=start,
        end=end,
        horizon=horizon,
        device_passes=device,
        gs_contacts=contacts,
        stations=stations,
        stale_satellites=stale,
        satellites_without_tle=elements.without_tle,
        cached=from_cache,
    )


@dataclass
class DelayComparison:
    store_and_forward: DelayResult
    bent_pipe: DelayResult


def run_delay_models(
    geometry: Geometry, readings_per_day: float, options: DelayOptions
) -> DelayComparison:
    readings = reading_times(geometry.start, geometry.end, readings_per_day)
    device = geometry.device_intervals()
    contacts = geometry.contacts_by_satellite()
    kwargs = {"window_start": geometry.start, "window_end": geometry.end}
    return DelayComparison(
        store_and_forward=store_and_forward(readings, device, contacts, options, **kwargs),
        bent_pipe=bent_pipe(readings, device, contacts, options, **kwargs),
    )
