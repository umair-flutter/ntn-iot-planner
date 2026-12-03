"""Build syntactically valid synthetic TLEs for tests (correct columns and checksums)."""

from __future__ import annotations

from datetime import UTC, datetime

from app.services.orbit.tle import checksum


def _with_checksum(line68: str) -> str:
    assert len(line68) == 68, len(line68)
    return line68 + str(checksum(line68))


def make_tle(
    norad_id: int,
    epoch: datetime,
    *,
    inclination: float = 97.6,
    raan: float = 50.0,
    eccentricity: float = 0.0003,
    arg_perigee: float = 90.0,
    mean_anomaly: float = 270.0,
    mean_motion: float = 14.97,
    name: str = "TEST SAT",
) -> str:
    epoch = epoch.astimezone(UTC)
    start_of_year = datetime(epoch.year, 1, 1, tzinfo=UTC)
    doy = 1.0 + (epoch - start_of_year).total_seconds() / 86400.0
    epoch_field = f"{epoch.year % 100:02d}{doy:012.8f}"
    line1 = _with_checksum(
        f"1 {norad_id:05d}U 24001A   {epoch_field}  .00000000  00000+0  00000+0 0  999"
    )
    ecc = f"{eccentricity:.7f}"[2:]
    line2 = _with_checksum(
        f"2 {norad_id:05d} {inclination:8.4f} {raan:8.4f} {ecc} {arg_perigee:8.4f} "
        f"{mean_anomaly:8.4f} {mean_motion:11.8f}    1"
    )
    return f"{name}\n{line1}\n{line2}\n"
