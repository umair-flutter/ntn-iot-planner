"""Satellite pass prediction (SGP4 via skyfield).

A pass is the interval during which a satellite is at or above `min_elevation_deg` as
seen from an observer. For each pass we report AOS (acquisition of signal), LOS (loss
of signal), TCA (time of closest approach = maximum elevation), the maximum elevation,
and the azimuth at AOS and LOS.

Passes already in progress at the window start are clipped to the start and flagged
`truncated_start`; passes still in progress at the window end are clipped and flagged
`truncated_end`. All times are timezone-aware UTC.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

from skyfield.api import EarthSatellite, Timescale, load, wgs84

logger = logging.getLogger(__name__)

RISE, CULMINATE, SET = 0, 1, 2


@dataclass(frozen=True, slots=True)
class SatelliteElements:
    satellite_id: str
    name: str
    norad_id: int
    line1: str
    line2: str


@dataclass(frozen=True, slots=True)
class Pass:
    satellite_id: str
    satellite_name: str
    norad_id: int
    aos: datetime
    los: datetime
    tca: datetime
    max_elevation_deg: float
    aos_azimuth_deg: float
    los_azimuth_deg: float
    truncated_start: bool = False
    truncated_end: bool = False

    @property
    def duration_s(self) -> float:
        return (self.los - self.aos).total_seconds()


@dataclass
class PassPrediction:
    passes: list[Pass]
    errors: dict[str, str] = field(default_factory=dict)  # satellite_id -> reason


@lru_cache(maxsize=1)
def timescale() -> Timescale:
    # Built-in leap-second and delta-T tables: no network access at runtime.
    return load.timescale(builtin=True)


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        raise ValueError("datetimes must be timezone-aware")
    return dt.astimezone(UTC)


def predict_passes(
    satellites: list[SatelliteElements],
    *,
    latitude: float,
    longitude: float,
    altitude_m: float,
    start: datetime,
    end: datetime,
    min_elevation_deg: float,
) -> PassPrediction:
    """Predict passes of every satellite over one location. Sorted by AOS."""
    start, end = _utc(start), _utc(end)
    if end <= start:
        raise ValueError("end must be after start")
    if not -90.0 <= latitude <= 90.0 or not -180.0 <= longitude <= 180.0:
        raise ValueError("latitude/longitude out of range")
    if not 0.0 <= min_elevation_deg < 90.0:
        raise ValueError("min_elevation_deg must be in [0, 90)")

    ts = timescale()
    observer = wgs84.latlon(latitude, longitude, elevation_m=altitude_m)
    t0, t1 = ts.from_datetime(start), ts.from_datetime(end)

    result = PassPrediction(passes=[])
    for sat in satellites:
        try:
            result.passes.extend(
                _passes_for_satellite(sat, observer, t0, t1, min_elevation_deg, ts)
            )
        except Exception as exc:  # bad/decayed TLE must not break the whole prediction
            logger.warning("pass prediction failed for %s: %r", sat.norad_id, exc)
            result.errors[sat.satellite_id] = f"{type(exc).__name__}: {exc}"
    result.passes.sort(key=lambda p: (p.aos, p.norad_id))
    return result


def _passes_for_satellite(
    sat: SatelliteElements,
    observer: Any,
    t0: Any,
    t1: Any,
    min_el: float,
    ts: Timescale,
) -> list[Pass]:
    es = EarthSatellite(sat.line1, sat.line2, sat.name, ts)
    if es.model.error:
        raise ValueError(f"SGP4 initialisation error code {es.model.error}")
    topocentric = es - observer

    def altaz(t: Any) -> tuple[float, float]:
        position = topocentric.at(t)
        if getattr(position, "message", None):
            raise ValueError(f"SGP4 propagation failed: {position.message}")
        alt, az, _ = position.altaz()
        return float(alt.degrees), float(az.degrees)

    times, events = es.find_events(observer, t0, t1, altitude_degrees=min_el)

    passes: list[Pass] = []
    # Open pass state: (aos_time, truncated_start, [(time, elevation) peak candidates])
    open_aos: Any = None
    truncated_start = False
    peaks: list[tuple[Any, float]] = []

    def open_pass(t: Any, truncated: bool) -> None:
        nonlocal open_aos, truncated_start, peaks
        open_aos, truncated_start = t, truncated
        peaks = [(t, altaz(t)[0])] if truncated else []

    def close_pass(t: Any, truncated_end: bool) -> None:
        nonlocal open_aos, peaks
        if truncated_end:
            peaks.append((t, altaz(t)[0]))
        if not peaks:  # rise+set with no reported culmination: take the midpoint
            mid = ts.tt_jd((open_aos.tt + t.tt) / 2.0)
            peaks.append((mid, altaz(mid)[0]))
        tca, max_el = max(peaks, key=lambda p: p[1])
        passes.append(
            Pass(
                satellite_id=sat.satellite_id,
                satellite_name=sat.name,
                norad_id=sat.norad_id,
                aos=open_aos.utc_datetime(),
                los=t.utc_datetime(),
                tca=tca.utc_datetime(),
                max_elevation_deg=round(max_el, 3),
                aos_azimuth_deg=round(altaz(open_aos)[1], 2),
                los_azimuth_deg=round(altaz(t)[1], 2),
                truncated_start=truncated_start,
                truncated_end=truncated_end,
            )
        )
        open_aos, peaks = None, []

    # Already above the mask at the window start?
    if altaz(t0)[0] >= min_el:
        open_pass(t0, truncated=True)

    for t, event in zip(times, events, strict=True):
        if event == RISE:
            if open_aos is None:
                open_pass(t, truncated=False)
        elif event == CULMINATE:
            if open_aos is None:
                open_pass(t0, truncated=True)
            peaks.append((t, altaz(t)[0]))
        elif event == SET:
            if open_aos is None:
                open_pass(t0, truncated=True)
            close_pass(t, truncated_end=False)

    if open_aos is not None:
        close_pass(t1, truncated_end=True)
    return passes
