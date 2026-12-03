"""Live positions, alert rules and events end to end, and CSV export."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from httpx import AsyncClient

from app.api.v1.alerts import notifier_dep
from app.core.config import get_settings
from app.services.alerts.notify import Notifier, sign

pytestmark = pytest.mark.db
V1 = "/api/v1"


async def test_positions(api: AsyncClient, make_constellation: Callable[..., Any]) -> None:
    await make_constellation("Sateliot", slug="sateliot")
    await api.post(f"{V1}/constellations/sateliot/satellites", json={"norad_ids": [60534, 60537]})
    r = await api.get(f"{V1}/constellations/sateliot/positions?track_minutes=30&step_s=60")
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["satellites"]) == 2
    s = body["satellites"][0]
    assert 400 < s["altitude_km"] < 700
    assert sum(len(seg) for seg in s["track"]) == 31
    assert (await api.get(f"{V1}/constellations/nope/positions")).status_code == 404


class Hooks:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        return httpx.Response(204)


@pytest.fixture
def hooks(app: Any) -> Hooks:
    h = Hooks()
    # Allow the test host without DNS; the URL checks themselves are unit-tested.
    settings = get_settings().model_copy(update={"webhook_allow_private": True})
    client = httpx.AsyncClient(transport=httpx.MockTransport(h))
    app.dependency_overrides[notifier_dep] = lambda: Notifier(settings, http=client)
    return h


async def _device(api: AsyncClient, u: dict[str, Any], name: str = "probe-1") -> dict[str, Any]:
    r = await api.post(
        f"{V1}/orgs/{u['org_id']}/devices", headers=u["headers"], json={"name": name}
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def _ingest(api: AsyncClient, key: str, at: datetime, **values: float) -> None:
    r = await api.post(
        f"{V1}/ingest",
        headers={"X-API-Key": key},
        json={"measured_at": at.isoformat(), "values": values},
    )
    assert r.status_code == 202, r.text


async def test_alert_rule_validation(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    u = await make_user()
    url = f"{V1}/orgs/{u['org_id']}/alert-rules"
    bad = [
        {"name": "x", "kind": "threshold", "field": "t"},  # no operator/threshold
        {"name": "x", "kind": "battery_low"},
        {"name": "x", "kind": "no_data", "threshold": 5},
        {"name": "x", "kind": "delay", "threshold": 0.5},
        {"name": "x", "kind": "no_data", "webhook_url": "ftp://example.com"},
        {"name": "x", "kind": "no_data", "email_to": ["not-an-email"]},
        {"name": "x", "kind": "no_data", "device_id": "00000000-0000-0000-0000-000000000001"},
        {"name": "x", "kind": "nonsense"},
    ]
    for body in bad:
        r = await api.post(url, headers=u["headers"], json=body)
        assert r.status_code == 422, (body, r.text)


async def test_threshold_alert_opens_notifies_and_resolves(
    api: AsyncClient, make_user: Callable[..., Any], hooks: Hooks
) -> None:
    u = await make_user()
    org, h = u["org_id"], u["headers"]
    dev = await _device(api, u)
    key = dev["api_key"]
    rule = (
        await api.post(
            f"{V1}/orgs/{org}/alert-rules",
            headers=h,
            json={
                "name": "Too hot",
                "kind": "threshold",
                "field": "temperature",
                "operator": ">",
                "threshold": 30,
                "email_to": ["ops@example.com"],
                "webhook_url": "https://hooks.example.test/ntn",
            },
        )
    ).json()
    assert len(rule["webhook_secret"]) == 64

    now = datetime.now(UTC)
    await _ingest(api, key, now - timedelta(hours=2), temperature=35.0)
    evaluate = f"{V1}/orgs/{org}/alerts/evaluate"
    s = (await api.post(evaluate, headers=h)).json()
    assert s["opened"] == 1 and s["resolved"] == 0
    # SMTP is not configured in tests: recorded as an error, the webhook still went out.
    assert any("email" in e for e in s["errors"])
    [call] = hooks.calls
    assert call.headers["X-NTN-Event"] == "alert.triggered"
    assert call.headers["X-NTN-Signature"] == sign(rule["webhook_secret"], call.content)
    payload = json.loads(call.content)
    assert payload["rule"]["name"] == "Too hot" and payload["value"] == 35.0
    assert payload["device"]["simulated"] is False

    # Still firing: nothing new.
    assert (await api.post(evaluate, headers=h)).json()["opened"] == 0
    assert len(hooks.calls) == 1

    await _ingest(api, key, now - timedelta(hours=1), temperature=20.0)
    assert (await api.post(evaluate, headers=h)).json()["resolved"] == 1
    assert hooks.calls[-1].headers["X-NTN-Event"] == "alert.resolved"

    events = (await api.get(f"{V1}/orgs/{org}/alert-events", headers=h)).json()
    assert len(events) == 1
    ev = events[0]
    assert ev["resolved_at"] and ev["rule_name"] == "Too hot" and ev["device_name"] == "probe-1"
    assert ev["notified"] == ["webhook"] and "email" in ev["last_error"]
    open_only = await api.get(f"{V1}/orgs/{org}/alert-events?open_only=true", headers=h)
    assert open_only.json() == []

    test = await api.post(f"{V1}/orgs/{org}/alert-rules/{rule['id']}/test", headers=h)
    assert test.status_code == 200
    assert hooks.calls[-1].headers["X-NTN-Event"] == "alert.test"


async def test_alert_roles_and_scoping(
    api: AsyncClient, make_user: Callable[..., Any], hooks: Hooks
) -> None:
    owner = await make_user("owner@example.com", org="A")
    inv = await api.post(
        f"{V1}/orgs/{owner['org_id']}/invitations",
        headers=owner["headers"],
        json={"email": "viewer@example.com", "role": "viewer"},
    )
    token = inv.json()["accept_url"].split("token=")[1]
    viewer = await make_user("viewer@example.com", invitation_token=token)
    other = await make_user("other@example.com", org="B")
    url = f"{V1}/orgs/{owner['org_id']}/alert-rules"
    body = {"name": "quiet", "kind": "no_data"}
    assert (await api.post(url, headers=viewer["headers"], json=body)).status_code == 403
    created = await api.post(url, headers=owner["headers"], json=body)
    assert created.status_code == 201
    listed = (await api.get(url, headers=viewer["headers"])).json()
    assert listed[0]["webhook_secret"] is None  # viewers do not see the signing key
    assert (await api.get(url, headers=other["headers"])).status_code == 404
    rid = created.json()["id"]
    r = await api.delete(f"{V1}/orgs/{other['org_id']}/alert-rules/{rid}", headers=other["headers"])
    assert r.status_code == 404


async def test_csv_export(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    u = await make_user()
    org, h = u["org_id"], u["headers"]
    a = await _device(api, u, "=HYPERLINK(evil)")
    b = await _device(api, u, "probe-b")
    now = datetime.now(UTC).replace(microsecond=0)
    await _ingest(api, a["api_key"], now - timedelta(hours=3), temperature=21.5)
    await _ingest(api, b["api_key"], now - timedelta(hours=2), humidity=40.0)
    await _ingest(api, a["api_key"], now - timedelta(days=9), temperature=1.0)  # outside 7 d

    r = await api.get(f"{V1}/orgs/{org}/readings.csv", headers=h)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert [x["device_name"] for x in rows] == ["'=HYPERLINK(evil)", "probe-b"]
    assert rows[0]["temperature"] == "21.5" and rows[0]["humidity"] == ""
    assert rows[1]["humidity"] == "40.0" and rows[1]["simulated"] == "false"
    assert rows[0]["measured_at"].endswith("Z")
    assert float(rows[0]["delay_s"]) == pytest.approx(3 * 3600, abs=120)

    one = await api.get(f"{V1}/orgs/{org}/readings.csv?device_id={b['device']['id']}", headers=h)
    assert len(list(csv.DictReader(io.StringIO(one.text)))) == 1
    other = await make_user("x@example.com")
    assert (
        await api.get(f"{V1}/orgs/{org}/readings.csv", headers=other["headers"])
    ).status_code == 404
    r = await api.get(
        f"{V1}/orgs/{other['org_id']}/readings.csv?device_id={b['device']['id']}",
        headers=other["headers"],
    )
    assert r.status_code == 404
