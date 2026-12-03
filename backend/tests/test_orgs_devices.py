"""Organisations, roles, invitations, org scoping, devices and HTTP ingest."""

from __future__ import annotations

import base64
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.db
V1 = "/api/v1"
SCHEMA = {
    "name": "probe",
    "fields": [
        {"name": "temperature", "type": "i16", "scale": 0.01},
        {"name": "ok", "type": "bool"},
    ],
}


def iso(dt: datetime) -> str:
    return dt.isoformat()


async def _invite(api: AsyncClient, owner: dict[str, Any], email: str, role: str) -> str:
    r = await api.post(
        f"{V1}/orgs/{owner['org_id']}/invitations",
        headers=owner["headers"],
        json={"email": email, "role": role},
    )
    assert r.status_code == 201, r.text
    assert r.json()["email_sent"] is False  # no SMTP in tests
    return str(r.json()["accept_url"].split("token=")[1])


async def _team(api: AsyncClient, make_user: Callable[..., Any]) -> dict[str, dict[str, Any]]:
    owner = await make_user("owner@example.com", org="Acme")
    team = {"owner": owner}
    for role in ("engineer", "viewer"):
        token = await _invite(api, owner, f"{role}@example.com", role)
        team[role] = await make_user(f"{role}@example.com", invitation_token=token)
        assert team[role]["org_id"] == owner["org_id"]
    team["outsider"] = await make_user("outsider@example.com", org="Other")
    return team


async def _device(api: AsyncClient, who: dict[str, Any], **extra: Any) -> dict[str, Any]:
    r = await api.post(
        f"{V1}/orgs/{who['org_id']}/devices",
        headers=who["headers"],
        json={"name": "probe-1", "latitude": 41.4, "longitude": 2.2, **extra},
    )
    assert r.status_code == 201, r.text
    return r.json()  # type: ignore[no-any-return]


async def test_roles_and_org_scoping(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    t = await _team(api, make_user)
    org = t["owner"]["org_id"]
    url = f"{V1}/orgs/{org}/devices"

    # Viewer reads but cannot write; engineer can write.
    assert (await api.get(url, headers=t["viewer"]["headers"])).status_code == 200
    r = await api.post(url, headers=t["viewer"]["headers"], json={"name": "x"})
    assert r.status_code == 403
    created = await _device(api, t["engineer"])
    did = created["device"]["id"]

    # An outsider sees neither the organisation nor its device (404, not 403).
    o = t["outsider"]["headers"]
    assert (await api.get(f"{V1}/orgs/{org}", headers=o)).status_code == 404
    assert (await api.get(url, headers=o)).status_code == 404
    assert (await api.get(f"{url}/{did}", headers=o)).status_code == 404
    assert (await api.get(f"{url}/{did}/readings", headers=o)).status_code == 404
    # Nor through their own organisation's URL.
    other_url = f"{V1}/orgs/{t['outsider']['org_id']}/devices/{did}"
    assert (await api.get(other_url, headers=o)).status_code == 404
    assert (await api.delete(other_url, headers=o)).status_code == 404

    # Only owners manage members.
    members = await api.get(f"{V1}/orgs/{org}/members", headers=t["viewer"]["headers"])
    assert sorted(m["role"] for m in members.json()) == ["engineer", "owner", "viewer"]
    r = await api.post(
        f"{V1}/orgs/{org}/invitations",
        headers=t["engineer"]["headers"],
        json={"email": "x@example.com"},
    )
    assert r.status_code == 403


async def test_last_owner_is_protected(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    t = await _team(api, make_user)
    org, h = t["owner"]["org_id"], t["owner"]["headers"]
    me = t["owner"]["user"]["id"]
    r = await api.patch(f"{V1}/orgs/{org}/members/{me}", headers=h, json={"role": "viewer"})
    assert r.status_code == 409
    assert (await api.delete(f"{V1}/orgs/{org}/members/{me}", headers=h)).status_code == 409
    # Promote the engineer, then the original owner may step down.
    eng = t["engineer"]["user"]["id"]
    r = await api.patch(f"{V1}/orgs/{org}/members/{eng}", headers=h, json={"role": "owner"})
    assert r.json()["role"] == "owner"
    r = await api.patch(f"{V1}/orgs/{org}/members/{me}", headers=h, json={"role": "viewer"})
    assert r.status_code == 200
    # A viewer may leave; may not remove others.
    viewer = t["viewer"]
    vid = viewer["user"]["id"]
    assert (
        await api.delete(f"{V1}/orgs/{org}/members/{eng}", headers=viewer["headers"])
    ).status_code == 403
    assert (
        await api.delete(f"{V1}/orgs/{org}/members/{vid}", headers=viewer["headers"])
    ).status_code == 204


async def test_invitation_accept_by_existing_user(
    api: AsyncClient, make_user: Callable[..., Any]
) -> None:
    owner = await make_user("o@example.com", org="Team")
    dave = await make_user("dave@example.com", org="Dave's own")
    token = await _invite(api, owner, "dave@example.com", "engineer")

    prev = await api.post(f"{V1}/invitations/preview", json={"token": token})
    assert prev.json() == {
        "organisation_name": "Team",
        "email": "dave@example.com",
        "role": "engineer",
        "expired": False,
        "accepted": False,
    }
    # Someone else cannot use Dave's invitation.
    eve = await make_user("eve@example.com")
    r = await api.post(f"{V1}/invitations/accept", headers=eve["headers"], json={"token": token})
    assert r.status_code == 403
    r = await api.post(f"{V1}/invitations/accept", headers=dave["headers"], json={"token": token})
    assert r.status_code == 200 and r.json()["role"] == "engineer"
    again = await api.post(
        f"{V1}/invitations/accept", headers=dave["headers"], json={"token": token}
    )
    assert again.status_code == 400
    orgs = await api.get(f"{V1}/orgs", headers=dave["headers"])
    assert sorted(o["name"] for o in orgs.json()) == ["Dave's own", "Team"]
    # A wrong token for registration is refused.
    r = await api.post(
        f"{V1}/auth/register",
        json={
            "email": "f@example.com",
            "name": "F",
            "password": "long password!",
            "invitation_token": "x" * 20,
        },
    )
    assert r.status_code == 400


async def test_device_lifecycle_and_keys(
    api: AsyncClient, make_user: Callable[..., Any], fake_provisioner: Any
) -> None:
    u = await make_user()
    created = await _device(api, u)
    key, dev = created["api_key"], created["device"]
    assert key.startswith("ntn_") and dev["api_key_prefix"] in key
    assert created["mqtt_provisioned"] is True
    assert fake_provisioner.accounts[dev["id"]] == key
    assert dev["mqtt_topic"] == f"orgs/{u['org_id']}/devices/{dev['id']}/up"
    url = f"{V1}/orgs/{u['org_id']}/devices"
    listed = (await api.get(url, headers=u["headers"])).json()
    assert "api_key" not in listed[0] and "api_key_hash" not in listed[0]

    dup = await api.post(url, headers=u["headers"], json={"name": "probe-1"})
    assert dup.status_code == 409
    half = await api.post(url, headers=u["headers"], json={"name": "p2", "latitude": 1})
    assert half.status_code == 422

    r = await api.patch(
        f"{url}/{dev['id']}", headers=u["headers"], json={"reporting_interval_s": 900}
    )
    assert r.json()["reporting_interval_s"] == 900

    ingest = {"measured_at": iso(datetime.now(UTC)), "values": {"t": 1}}
    assert (
        await api.post(f"{V1}/ingest", headers={"X-API-Key": key}, json=ingest)
    ).status_code == 202

    rotated = await api.post(f"{url}/{dev['id']}/rotate-key", headers=u["headers"])
    new_key = rotated.json()["api_key"]
    assert new_key != key and fake_provisioner.accounts[dev["id"]] == new_key
    r = await api.post(f"{V1}/ingest", headers={"X-API-Key": key}, json=ingest)
    assert r.status_code == 401

    assert (await api.delete(f"{url}/{dev['id']}", headers=u["headers"])).status_code == 204
    assert dev["id"] not in fake_provisioner.accounts
    r = await api.post(f"{V1}/ingest", headers={"X-API-Key": new_key}, json=ingest)
    assert r.status_code == 401


async def test_device_references_must_be_visible(
    api: AsyncClient, make_user: Callable[..., Any]
) -> None:
    u = await make_user()
    r = await api.post(
        f"{V1}/orgs/{u['org_id']}/devices",
        headers=u["headers"],
        json={"name": "x", "payload_schema_id": "00000000-0000-0000-0000-000000000001"},
    )
    assert r.status_code == 422 and "payload_schema_id" in r.json()["detail"]


async def test_http_ingest(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    u = await make_user()
    schema = (await api.post(f"{V1}/payload-schemas", json={"definition": SCHEMA})).json()
    created = await _device(api, u, payload_schema_id=schema["id"])
    key, did = created["api_key"], created["device"]["id"]
    h = {"X-API-Key": key}
    now = datetime.now(UTC)
    t1, t2 = now - timedelta(hours=5), now - timedelta(hours=4)
    packed = bytes.fromhex("660801")  # 21.5 °C, ok

    one = await api.post(
        "/api/ingest",
        headers=h,
        json={"measured_at": iso(t1), "payload_base64": base64.b64encode(packed).decode()},
    )
    assert one.status_code == 202, one.text
    assert one.json()["accepted"] == 1

    batch = {
        "readings": [
            {"measured_at": iso(t1), "payload_hex": packed.hex()},  # duplicate of the first
            {"measured_at": iso(t2), "values": {"temperature": 19.25, "ok": False}},
            {"measured_at": iso(t2), "values": {"temperature": 0}},  # duplicate in batch
        ]
    }
    r = await api.post(f"{V1}/ingest", headers=h, json=batch)
    assert r.json() == {"accepted": 1, "duplicates": 2, "received_at": r.json()["received_at"]}

    rows = (
        await api.get(f"{V1}/orgs/{u['org_id']}/devices/{did}/readings", headers=u["headers"])
    ).json()
    assert [x["values"] for x in rows] == [
        {"temperature": 19.25, "ok": False},
        {"temperature": 21.5, "ok": True},
    ]
    assert rows[1]["delay_s"] == pytest.approx(5 * 3600, abs=60)
    assert {x["source"] for x in rows} == {"http"}

    dev = (await api.get(f"{V1}/orgs/{u['org_id']}/devices/{did}", headers=u["headers"])).json()
    assert dev["last_measured_at"] is not None and dev["last_received_at"] is not None

    bad = [
        {"measured_at": iso(now + timedelta(hours=1)), "values": {"a": 1}},  # future
        {"measured_at": iso(t1), "payload_hex": "00"},  # wrong length
        {"measured_at": "2026-01-01T00:00:00", "values": {"a": 1}},  # no time zone
        {"measured_at": iso(t1)},  # nothing
        {"measured_at": iso(t1), "values": {"a": "text"}},
        {"measured_at": iso(t1), "payload_base64": "!!"},
    ]
    for body in bad:
        r = await api.post(f"{V1}/ingest", headers=h, json=body)
        assert r.status_code == 422, (body, r.text)

    assert (await api.post(f"{V1}/ingest", json=bad[0])).status_code == 401


async def test_ingest_rate_limit(
    api: AsyncClient, make_user: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "ingest_rate_per_minute", 3)
    u = await make_user()
    key = (await _device(api, u))["api_key"]
    now = datetime.now(UTC)
    codes = []
    for i in range(4):
        body = {"measured_at": iso(now - timedelta(minutes=i)), "values": {"a": i}}
        codes.append(
            (await api.post(f"{V1}/ingest", headers={"X-API-Key": key}, json=body)).status_code
        )
    assert codes == [202, 202, 202, 429]
