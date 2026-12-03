"""Pass prediction: agreement with the independent reference, invariants, edge cases."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from skyfield.api import EarthSatellite, wgs84

from app.services.orbit.passes import SatelliteElements, predict_passes, timescale
from app.services.orbit.reference import reference_passes
from app.services.orbit.tle import ParsedTle, parse_tle_text
from tests.tle_factory import make_tle

FIXTURES = Path(__file__).parent / "fixtures"
START = datetime(2026, 12, 3, 12, tzinfo=UTC)


def _records() -> list[ParsedTle]:
    text = "".join(
        (FIXTURES / f).read_bytes().decode()
        for f in ("celestrak_catnr_25544.tle", "celestrak_name_sateliot.tle")
    )
    return parse_tle_text(text)


def _elements(rec: ParsedTle) -> SatelliteElements:
    return SatelliteElements(str(rec.norad_id), rec.name, rec.norad_id, rec.line1, rec.line2)


@pytest.mark.parametrize(
    ("lat", "lon", "alt"),
    [(41.39, 2.17, 50.0), (69.65, 18.96, 0.0), (-33.9, 151.2, 20.0)],
    ids=["mid-latitude", "high-latitude", "southern"],
)
def test_matches_independent_reference_within_one_second(
    lat: float, lon: float, alt: float
) -> None:
    end = START + timedelta(days=2)
    compared = 0
    for rec in _records():
        ours = [
            p
            for p in predict_passes(
                [_elements(rec)],
                latitude=lat,
                longitude=lon,
                altitude_m=alt,
                start=START,
                end=end,
                min_elevation_deg=10.0,
            ).passes
            if not (p.truncated_start or p.truncated_end)
        ]
        ref = reference_passes(rec.line1, rec.line2, lat, lon, alt, START, end, 10.0)
        assert len(ours) == len(ref), rec.name
        for a, b in zip(ours, ref, strict=True):
            assert abs((a.aos - b.aos).total_seconds()) < 1.0
            assert abs((a.los - b.los).total_seconds()) < 1.0
            assert abs((a.tca - b.tca).total_seconds()) < 2.0
            assert abs(a.max_elevation_deg - b.max_elevation_deg) < 0.05
            compared += 1
    assert compared > 20


def test_pass_invariants() -> None:
    res = predict_passes(
        [_elements(r) for r in _records()],
        latitude=41.39,
        longitude=2.17,
        altitude_m=0,
        start=START,
        end=START + timedelta(days=3),
        min_elevation_deg=15.0,
    )
    assert res.errors == {}
    assert res.passes == sorted(res.passes, key=lambda p: (p.aos, p.norad_id))
    for p in res.passes:
        assert p.aos <= p.tca <= p.los
        assert p.max_elevation_deg >= 15.0 - 1e-6
        assert 0 <= p.aos_azimuth_deg < 360 and 0 <= p.los_azimuth_deg < 360
        assert 0 < p.duration_s < 20 * 60  # LEO passes last minutes, not hours
        assert p.aos.tzinfo is not None


def test_higher_mask_gives_fewer_shorter_passes() -> None:
    sats = [_elements(r) for r in _records()]
    kwargs = {
        "latitude": 41.39,
        "longitude": 2.17,
        "altitude_m": 0.0,
        "start": START,
        "end": START + timedelta(days=2),
    }
    low = predict_passes(sats, min_elevation_deg=5.0, **kwargs).passes  # type: ignore[arg-type]
    high = predict_passes(sats, min_elevation_deg=30.0, **kwargs).passes  # type: ignore[arg-type]
    assert len(high) < len(low)
    assert sum(p.duration_s for p in high) < sum(p.duration_s for p in low)


def test_hand_checked_iss_never_visible_from_south_pole() -> None:
    # ISS inclination is 51.6 deg; from 89.9 S it never rises above 15 deg.
    iss = next(r for r in _records() if r.norad_id == 25544)
    res = predict_passes(
        [_elements(iss)],
        latitude=-89.9,
        longitude=0,
        altitude_m=2800,
        start=START,
        end=START + timedelta(days=3),
        min_elevation_deg=15,
    )
    assert res.passes == []


def test_hand_checked_sun_synchronous_sat_seen_on_most_orbits_near_pole() -> None:
    # A 97.6 deg sun-synchronous orbit passes near the pole every ~96 min, so a station
    # at 78 N sees it on most of its ~15 orbits a day.
    sat = next(r for r in _records() if r.name == "SATELIOT_1")
    res = predict_passes(
        [_elements(sat)],
        latitude=78.2,
        longitude=15.4,
        altitude_m=0,
        start=START,
        end=START + timedelta(days=1),
        min_elevation_deg=5,
    )
    assert 10 <= len(res.passes) <= 16


def test_window_starting_mid_pass_is_truncated() -> None:
    iss = _elements(next(r for r in _records() if r.norad_id == 25544))
    kw = {"latitude": 41.39, "longitude": 2.17, "altitude_m": 0.0, "min_elevation_deg": 10.0}
    full = predict_passes([iss], start=START, end=START + timedelta(days=1), **kw).passes  # type: ignore[arg-type]
    p = next(x for x in full if not x.truncated_start)
    mid = p.aos + (p.los - p.aos) / 2
    clipped = predict_passes([iss], start=mid, end=p.los + timedelta(hours=1), **kw).passes  # type: ignore[arg-type]
    first = clipped[0]
    assert first.truncated_start and first.aos == mid.replace(microsecond=first.aos.microsecond)
    assert abs((first.los - p.los).total_seconds()) < 1
    end_mid = predict_passes([iss], start=p.aos - timedelta(minutes=5), end=mid, **kw).passes  # type: ignore[arg-type]
    assert end_mid[-1].truncated_end
    assert abs((end_mid[-1].aos - p.aos).total_seconds()) < 1


def test_geostationary_satellite_is_one_pass_covering_the_window() -> None:
    epoch = START - timedelta(hours=6)
    rec = parse_tle_text(
        make_tle(
            99002,
            epoch,
            inclination=0.01,
            eccentricity=0.0001,
            mean_motion=1.00273791,
            name="TEST GEO",
        )
    )[0]
    ts = timescale()
    sub = wgs84.subpoint_of(
        EarthSatellite(rec.line1, rec.line2, rec.name, ts).at(ts.from_datetime(START))
    )
    res = predict_passes(
        [_elements(rec)],
        latitude=sub.latitude.degrees + 1,
        longitude=sub.longitude.degrees,
        altitude_m=0,
        start=START,
        end=START + timedelta(hours=12),
        min_elevation_deg=10,
    )
    assert len(res.passes) == 1
    (p,) = res.passes
    assert p.truncated_start and p.truncated_end
    assert p.max_elevation_deg > 80


def test_bad_satellite_reported_not_raised() -> None:
    good = _elements(_records()[0])
    # Mean motion 30 rev/day is below the Earth's surface: SGP4 fails.
    bad_rec = parse_tle_text(make_tle(99003, START, mean_motion=30.0, name="BROKEN"))[0]
    res = predict_passes(
        [good, _elements(bad_rec)],
        latitude=41.39,
        longitude=2.17,
        altitude_m=0,
        start=START,
        end=START + timedelta(days=1),
        min_elevation_deg=10,
    )
    assert "99003" in res.errors
    assert any(p.norad_id == good.norad_id for p in res.passes)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"start": START.replace(tzinfo=None)}, "timezone-aware"),
        ({"end": START}, "end must be after start"),
        ({"latitude": 91.0}, "out of range"),
        ({"min_elevation_deg": 90.0}, "min_elevation_deg"),
    ],
)
def test_invalid_inputs(kwargs: dict[str, object], message: str) -> None:
    args: dict[str, object] = {
        "latitude": 0.0,
        "longitude": 0.0,
        "altitude_m": 0.0,
        "start": START,
        "end": START + timedelta(hours=1),
        "min_elevation_deg": 10.0,
    }
    args.update(kwargs)
    with pytest.raises(ValueError, match=message):
        predict_passes([], **args)  # type: ignore[arg-type]
