"""Sub-satellite points and ground tracks for the live map.

A ground track is the path of the point directly below a satellite. It is returned as
line segments split at the antimeridian, so a map can draw them without a line wrapping
around the globe.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from skyfield.api import EarthSatellite, wgs84

from app.services.orbit.passes import SatelliteElements, _utc, timescale

EARTH_RADIUS_KM = 6371.0


@dataclass(frozen=True, slots=True)
class SatellitePosition:
    satellite_id: str
    name: str
    norad_id: int
    latitude: float
    longitude: float
    altitude_km: float
    track: list[list[tuple[float, float]]]  # segments of (lon, lat)


def split_antimeridian(points: list[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Split a (lon, lat) polyline wherever consecutive longitudes jump by > 180 deg."""
    segments: list[list[tuple[float, float]]] = []
    current: list[tuple[float, float]] = []
    for p in points:
        if current and abs(p[0] - current[-1][0]) > 180:
            segments.append(current)
            current = []
        current.append(p)
    if current:
        segments.append(current)
    return [s for s in segments if len(s) > 1]


def positions(
    satellites: list[SatelliteElements],
    at: datetime,
    track_minutes: float = 90,
    step_s: float = 60,
) -> list[SatellitePosition]:
    """Current sub-satellite point of each satellite plus its track for the next
    `track_minutes` (one LEO orbit is about 90-100 minutes)."""
    at = _utc(at)
    ts = timescale()
    n = max(1, int(track_minutes * 60 // step_s))
    times = ts.from_datetimes([at + timedelta(seconds=i * step_s) for i in range(n + 1)])
    out: list[SatellitePosition] = []
    for s in satellites:
        sat = EarthSatellite(s.line1, s.line2, s.name, ts)
        geo = wgs84.geographic_position_of(sat.at(times))
        lats = geo.latitude.degrees
        lons = geo.longitude.degrees
        alts = geo.elevation.km
        if not all(math.isfinite(float(x)) for x in (lats[0], lons[0], alts[0])):
            continue  # SGP4 failed (decayed or bad elements)
        pts = [
            (round(float(lo), 3), round(float(la), 3))
            for lo, la in zip(lons, lats, strict=True)
            if math.isfinite(float(lo)) and math.isfinite(float(la))
        ]
        out.append(
            SatellitePosition(
                satellite_id=s.satellite_id,
                name=s.name,
                norad_id=s.norad_id,
                latitude=round(float(lats[0]), 4),
                longitude=round(float(lons[0]), 4),
                altitude_km=round(float(alts[0]), 1),
                track=split_antimeridian(pts),
            )
        )
    return out


def footprint_radius_km(altitude_km: float, min_elevation_deg: float) -> float:
    """Ground radius of the area that sees a satellite at `altitude_km` at or above
    `min_elevation_deg` (great-circle distance from the sub-satellite point)."""
    e = math.radians(min_elevation_deg)
    r = EARTH_RADIUS_KM
    central = math.acos(r * math.cos(e) / (r + altitude_km)) - e
    return r * central
