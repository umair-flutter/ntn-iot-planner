"""Cached pass prediction for one location and constellation.

Cache key = (constellation, TLE version, rounded location, min elevation, days, time
bucket). The TLE version changes whenever any satellite gets a new TLE, so a refresh
invalidates old entries automatically. Predictions start at the bucket start, so every
request inside one bucket (default 10 min) shares the same entry; passes that already
ended are filtered out per request.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings
from app.models import Constellation
from app.schemas.orbit import Location, PassesOut, PassOut, TleWarning
from app.services.orbit.passes import Pass, predict_passes
from app.services.orbit.repository import latest_elements

COORD_DECIMALS = 4  # ~11 m: far below any effect on pass times
ALT_STEP_M = 10.0


def _bucket_start(now: datetime, bucket_s: int) -> datetime:
    epoch_s = int(now.timestamp())
    return datetime.fromtimestamp(epoch_s - epoch_s % bucket_s, tz=UTC)


def _pass_out(p: Pass) -> PassOut:
    return PassOut(**asdict(p), duration_s=round(p.duration_s, 1))


async def passes_for_location(
    session: AsyncSession,
    cache: Cache,
    settings: Settings,
    constellation: Constellation,
    *,
    latitude: float,
    longitude: float,
    altitude_m: float,
    days: float,
    min_elevation_deg: float,
    now: datetime | None = None,
) -> PassesOut:
    now = now or datetime.now(UTC)
    lat, lon = round(latitude, COORD_DECIMALS), round(longitude, COORD_DECIMALS)
    alt = round(altitude_m / ALT_STEP_M) * ALT_STEP_M
    elements = await latest_elements(session, constellation)

    start = _bucket_start(now, settings.pass_cache_bucket_s)
    end = start + timedelta(days=days)
    key = (
        f"passes:{constellation.id}:{elements.version}:{lat}:{lon}:{alt}:"
        f"{min_elevation_deg}:{days}:{int(start.timestamp())}"
    )

    cached = await cache.get(key)
    if cached is not None:
        payload = json.loads(cached)
        passes = [PassOut.model_validate(p) for p in payload["passes"]]
        errors: dict[str, str] = payload["errors"]
        computed_at = datetime.fromisoformat(payload["computed_at"])
        from_cache = True
    else:
        prediction = await asyncio.to_thread(
            predict_passes,
            elements.satellites,
            latitude=lat,
            longitude=lon,
            altitude_m=alt,
            start=start,
            end=end,
            min_elevation_deg=min_elevation_deg,
        )
        passes = [_pass_out(p) for p in prediction.passes]
        errors = prediction.errors
        computed_at = datetime.now(UTC)
        await cache.set(
            key,
            json.dumps(
                {
                    "passes": [p.model_dump(mode="json") for p in passes],
                    "errors": errors,
                    "computed_at": computed_at.isoformat(),
                }
            ),
            settings.pass_cache_ttl_s,
        )
        from_cache = False

    current = [p for p in passes if p.los > now]
    next_pass = current[0] if current else None
    seconds_to_next = None if next_pass is None else max(0.0, (next_pass.aos - now).total_seconds())

    names = {s.satellite_id: s.name for s in elements.satellites}
    warnings = [
        TleWarning(
            satellite_id=sid,
            satellite_name=names[sid],
            epoch=epoch,
            age_days=round((now - epoch).total_seconds() / 86400.0, 2),
        )
        for sid, epoch in elements.epochs.items()
        if (now - epoch).total_seconds() / 86400.0 > settings.tle_stale_days
    ]

    return PassesOut(
        constellation_id=constellation.id,
        constellation_name=constellation.name,
        location=Location(latitude=lat, longitude=lon, altitude_m=alt),
        start=now,
        end=end,
        min_elevation_deg=min_elevation_deg,
        passes=current,
        next_pass=next_pass,
        seconds_to_next_aos=None if seconds_to_next is None else round(seconds_to_next, 1),
        tle_warnings=warnings,
        satellites_without_tle=elements.without_tle,
        prediction_errors=errors,
        tle_version=elements.version,
        cached=from_cache,
        computed_at=computed_at,
    )
