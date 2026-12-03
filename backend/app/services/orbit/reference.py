"""Independent reference pass finder, used only to validate `passes.py`.

It shares nothing with the skyfield path except the SGP4 orbit model itself:

* propagation: the `sgp4` library directly (TEME frame), vectorised over a 1 s grid,
* frames: TEME -> Earth-fixed by a GMST (IAU 1982) rotation, written here; UT1 ~ UTC
  and polar motion is ignored (both are sub-second effects on pass times),
* observer: WGS84 geodetic -> ECEF -> local East-North-Up, written here,
* events: brute-force elevation samples, threshold crossings linearly interpolated,
  maximum refined with a parabola through the three samples around the peak.

Agreement with skyfield therefore checks the frame maths and the event search. It does
not check SGP4 against reality; see scripts/validate_accuracy.py for external sources.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np
from numpy.typing import NDArray
from sgp4.api import Satrec, jday

WGS84_A_KM = 6378.137
WGS84_F = 1.0 / 298.257223563
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)


@dataclass(frozen=True)
class ReferencePass:
    aos: datetime
    tca: datetime
    los: datetime
    max_elevation_deg: float


def _gmst_rad(jd_ut1: NDArray[np.float64]) -> NDArray[np.float64]:
    """Greenwich mean sidereal time, IAU 1982 (Vallado eq. 3-47)."""
    t = (jd_ut1 - 2451545.0) / 36525.0
    seconds = (
        67310.54841 + (876600.0 * 3600.0 + 8640184.812866) * t + 0.093104 * t**2 - 6.2e-6 * t**3
    )
    return np.asarray(np.radians((seconds % 86400.0) / 240.0) % (2.0 * np.pi))


def _observer_ecef(lat_deg: float, lon_deg: float, alt_m: float) -> NDArray[np.float64]:
    lat, lon = np.radians(lat_deg), np.radians(lon_deg)
    n = WGS84_A_KM / np.sqrt(1.0 - WGS84_E2 * np.sin(lat) ** 2)
    h = alt_m / 1000.0
    return np.array(
        [
            (n + h) * np.cos(lat) * np.cos(lon),
            (n + h) * np.cos(lat) * np.sin(lon),
            (n * (1.0 - WGS84_E2) + h) * np.sin(lat),
        ]
    )


def elevation_series(
    line1: str,
    line2: str,
    lat_deg: float,
    lon_deg: float,
    alt_m: float,
    start: datetime,
    seconds: int,
    step_s: float = 1.0,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Return (offset seconds from start, elevation degrees) on a regular grid."""
    sat = Satrec.twoline2rv(line1, line2)
    start = start.astimezone(UTC)
    jd0, fr0 = jday(
        start.year,
        start.month,
        start.day,
        start.hour,
        start.minute,
        start.second + start.microsecond / 1e6,
    )
    offsets = np.arange(0.0, seconds + step_s, step_s)
    jd = np.full(offsets.shape, jd0)
    fr = fr0 + offsets / 86400.0
    err, r_teme, _ = sat.sgp4_array(jd, fr)
    if np.any(err):
        raise ValueError(f"SGP4 error codes {sorted(set(err[err != 0].tolist()))}")

    theta = _gmst_rad(jd + fr)
    c, s = np.cos(theta), np.sin(theta)
    x = c * r_teme[:, 0] + s * r_teme[:, 1]
    y = -s * r_teme[:, 0] + c * r_teme[:, 1]
    z = r_teme[:, 2]
    rel = np.stack([x, y, z], axis=1) - _observer_ecef(lat_deg, lon_deg, alt_m)

    lat, lon = np.radians(lat_deg), np.radians(lon_deg)
    up = np.array([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    rng = np.linalg.norm(rel, axis=1)
    elevation = np.degrees(np.arcsin(rel @ up / rng))
    return offsets, elevation


def reference_passes(
    line1: str,
    line2: str,
    lat_deg: float,
    lon_deg: float,
    alt_m: float,
    start: datetime,
    end: datetime,
    min_elevation_deg: float,
) -> list[ReferencePass]:
    """Complete passes (rise and set both inside the window) by brute force."""
    seconds = int((end - start).total_seconds())
    t, el = elevation_series(line1, line2, lat_deg, lon_deg, alt_m, start, seconds)
    above = el >= min_elevation_deg
    edges = np.flatnonzero(np.diff(above.astype(np.int8)))

    def crossing(i: int) -> float:  # linear interpolation between samples i and i+1
        e0, e1 = el[i] - min_elevation_deg, el[i + 1] - min_elevation_deg
        return float(t[i] + (t[i + 1] - t[i]) * (-e0) / (e1 - e0))

    result: list[ReferencePass] = []
    rises = [int(i) for i in edges if not above[i]]
    for i in rises:
        sets = [int(j) for j in edges if j > i and above[j]]
        if not sets:
            break
        j = sets[0]
        k = i + 1 + int(np.argmax(el[i + 1 : j + 1]))
        tk = float(t[k])
        if 0 < k < len(el) - 1:  # parabolic refinement of the peak
            y0, y1, y2 = el[k - 1], el[k], el[k + 1]
            denom = y0 - 2 * y1 + y2
            if denom != 0:
                tk += 0.5 * (y0 - y2) / denom
        result.append(
            ReferencePass(
                aos=start + timedelta(seconds=crossing(i)),
                tca=start + timedelta(seconds=tk),
                los=start + timedelta(seconds=crossing(j)),
                max_elevation_deg=float(el[k]),
            )
        )
    return result
