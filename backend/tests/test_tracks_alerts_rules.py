"""Ground tracks, footprints, alert conditions, webhook safety and CSV cell escaping
(pure functions, no database)."""

from __future__ import annotations

import hashlib
import hmac
import itertools
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.api.v1.export import safe_cell
from app.models.alert import AlertKind
from app.services.alerts.notify import (
    WebhookUrlError,
    _is_internal,
    resolve_public,
    sign,
    validate_webhook_url,
)
from app.services.alerts.rules import DeviceSnapshot, RuleSpec, evaluate
from app.services.orbit.passes import SatelliteElements
from app.services.orbit.tracks import footprint_radius_km, positions, split_antimeridian

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 3, 12, tzinfo=UTC)


def _iss() -> SatelliteElements:
    name, l1, l2 = (FIXTURES / "celestrak_catnr_25544.tle").read_text().splitlines()[:3]
    return SatelliteElements("iss", name.strip(), 25544, l1, l2)


def test_split_antimeridian() -> None:
    pts = [(170.0, 0.0), (179.0, 1.0), (-179.0, 2.0), (-170.0, 3.0)]
    assert split_antimeridian(pts) == [[(170.0, 0.0), (179.0, 1.0)], [(-179.0, 2.0), (-170.0, 3.0)]]
    assert split_antimeridian([(0.0, 0.0)]) == []


def test_iss_position_and_track() -> None:
    [p] = positions([_iss()], NOW, track_minutes=93, step_s=60)
    assert -52 < p.latitude < 52  # inclination 51.6 deg
    assert 380 < p.altitude_km < 440
    pts = [pt for seg in p.track for pt in seg]
    assert len(pts) == 94
    assert pts[0] == (round(p.longitude, 3), round(p.latitude, 3))
    assert max(abs(lat) for _, lat in pts) > 45  # one orbit reaches high latitudes
    assert all(abs(b[0] - a[0]) <= 180 for seg in p.track for a, b in itertools.pairwise(seg))


def test_footprint_radius() -> None:
    # 550 km altitude, 10 deg minimum elevation: about 1,670 km.
    assert footprint_radius_km(550, 10) == pytest.approx(1668, abs=5)
    assert footprint_radius_km(550, 30) < footprint_radius_km(550, 10)


def snap(**kw: object) -> DeviceSnapshot:
    base: dict[str, object] = {
        "name": "probe",
        "reporting_interval_s": 3600,
        "created_at": NOW - timedelta(days=10),
        "last_received_at": NOW - timedelta(hours=1),
    }
    return DeviceSnapshot(**{**base, **kw})  # type: ignore[arg-type]


def test_threshold_and_battery() -> None:
    rule = RuleSpec(AlertKind.THRESHOLD, "temperature", ">", 30)
    f = evaluate(rule, snap(latest_values={"temperature": 31.5}), NOW)
    assert f and f.firing and f.value == 31.5 and "temperature = 31.5" in f.message
    f = evaluate(rule, snap(latest_values={"temperature": 30}), NOW)
    assert f and not f.firing
    assert evaluate(rule, snap(latest_values={"humidity": 1}), NOW) is None  # missing
    assert evaluate(rule, snap(latest_values={"temperature": True}), NOW) is None  # not a number
    battery = RuleSpec(AlertKind.BATTERY_LOW, threshold=3300)  # defaults: battery_mv, "<"
    f = evaluate(battery, snap(latest_values={"battery_mv": 3250}), NOW)
    assert f and f.firing and "battery battery_mv" in f.message


def test_no_data() -> None:
    rule = RuleSpec(AlertKind.NO_DATA)  # default: interval + 12 h = 13 h
    f = evaluate(rule, snap(last_received_at=NOW - timedelta(hours=12)), NOW)
    assert f and not f.firing
    f = evaluate(rule, snap(last_received_at=NOW - timedelta(hours=14)), NOW)
    assert f and f.firing and "last data 14.0 h ago" in f.message
    f = evaluate(RuleSpec(AlertKind.NO_DATA, threshold=600), snap(last_received_at=None), NOW)
    assert f and f.firing and "never received" in f.message


def test_delay_against_model() -> None:
    rule = RuleSpec(AlertKind.DELAY)  # factor 1.5
    hours = [3600.0 * h for h in (5, 6, 7)]
    assert evaluate(rule, snap(recent_delays_s=hours), NOW) is None  # no model
    assert evaluate(rule, snap(recent_delays_s=hours[:2], predicted_p90_s=1), NOW) is None
    f = evaluate(rule, snap(recent_delays_s=hours, predicted_p90_s=3 * 3600), NOW)
    assert f and f.firing and f.value == 6 * 3600  # 6 h > 1.5 x 3 h
    f = evaluate(rule, snap(recent_delays_s=hours, predicted_p90_s=5 * 3600), NOW)
    assert f and not f.firing


def test_webhook_url_rules() -> None:
    validate_webhook_url("https://hooks.example.com/x", production=True)
    validate_webhook_url("http://hooks.example.com/x", production=False)
    for bad, prod in [
        ("http://hooks.example.com/x", True),
        ("ftp://hooks.example.com/x", False),
        ("https://user:pw@hooks.example.com/", False),
        ("https:///nohost", False),
    ]:
        with pytest.raises(WebhookUrlError):
            validate_webhook_url(bad, production=prod)
    assert _is_internal("127.0.0.1") and _is_internal("10.1.2.3") and _is_internal("::1")
    assert _is_internal("169.254.169.254")  # cloud metadata
    assert not _is_internal("1.1.1.1")


async def test_resolve_public_blocks_internal_addresses() -> None:
    with pytest.raises(WebhookUrlError, match="internal"):
        await resolve_public("127.0.0.1")
    with pytest.raises(WebhookUrlError, match="internal"):
        await resolve_public("localhost")


def test_signature() -> None:
    expected = hmac.new(b"k", b"body", hashlib.sha256).hexdigest()
    assert sign("k", b"body") == f"sha256={expected}"


def test_csv_cells_are_escaped() -> None:
    assert safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert safe_cell("@SUM") == "'@SUM" and safe_cell("+1") == "'+1"
    assert safe_cell("probe") == "probe"
    assert safe_cell(-3.5) == -3.5  # numbers untouched
