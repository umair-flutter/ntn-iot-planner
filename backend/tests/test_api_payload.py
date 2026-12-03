"""Integration: /payload/design, /payload/decode and /payload-schemas."""

from __future__ import annotations

import base64

import pytest
from httpx import AsyncClient

V1 = "/api/v1"
DEF = {
    "name": "tracker",
    "version": 2,
    "version_byte": True,
    "fields": [
        {"name": "temperature", "type": "i16", "scale": 0.01, "unit": "°C", "example": 21.5},
        {"name": "battery_mv", "type": "u16", "example": 3600},
        {"name": "moving", "type": "bool"},
    ],
}


async def test_design_returns_sizes_layout_and_code(api: AsyncClient) -> None:
    r = await api.post(f"{V1}/payload/design", json={"definition": DEF})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["packed_bytes"] == 6
    assert body["sample"] == {"temperature": 21.5, "battery_mv": 3600, "moving": True}
    assert body["packed_hex"] == "026608100e01"
    assert body["cbor_bytes"] < body["json_bytes"]
    assert [row["offset"] for row in body["layout"]] == [1, 3, 5]
    assert {f["language"] for f in body["files"]} == {"c", "python", "typescript"}
    assert body["max_payload_bytes"] is None
    assert body["warnings"] == []


async def test_design_limit_comes_from_request(api: AsyncClient) -> None:
    r = await api.post(f"{V1}/payload/design", json={"definition": DEF, "max_payload_bytes": 10})
    assert any("JSON is" in w for w in r.json()["warnings"])


async def test_design_rejects_bad_schema_and_values(api: AsyncClient) -> None:
    bad = {**DEF, "fields": [{"name": "Bad Name", "type": "u8"}]}
    assert (await api.post(f"{V1}/payload/design", json={"definition": bad})).status_code == 422
    r = await api.post(
        f"{V1}/payload/design", json={"definition": DEF, "values": {"battery_mv": 70000}}
    )
    assert r.status_code == 422
    assert "outside" in r.json()["detail"]


async def test_decode_hex_and_base64(api: AsyncClient) -> None:
    r = await api.post(
        f"{V1}/payload/decode", json={"definition": DEF, "payload_hex": "026608100e01"}
    )
    assert r.json() == {
        "values": {"temperature": 21.5, "battery_mv": 3600, "moving": True},
        "size": 6,
    }
    b64 = base64.b64encode(bytes.fromhex("026608100e00")).decode()
    r = await api.post(f"{V1}/payload/decode", json={"definition": DEF, "payload_base64": b64})
    assert r.json()["values"]["moving"] is False
    for body in (
        {"definition": DEF, "payload_hex": "zz"},
        {"definition": DEF, "payload_hex": "0266"},
        {"definition": DEF},
    ):
        assert (await api.post(f"{V1}/payload/decode", json=body)).status_code == 422


@pytest.mark.db
async def test_schema_crud(api: AsyncClient) -> None:
    r = await api.post(f"{V1}/payload-schemas", json={"definition": DEF})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["packed_bytes"] == 6
    assert r.json()["name"] == "tracker"

    v3 = {**DEF, "version": 3, "fields": DEF["fields"][:2]}
    r = await api.put(f"{V1}/payload-schemas/{sid}", json={"definition": v3})
    assert r.json()["version"] == 3 and r.json()["packed_bytes"] == 5

    assert len((await api.get(f"{V1}/payload-schemas")).json()) == 1
    assert (await api.delete(f"{V1}/payload-schemas/{sid}")).status_code == 204
    assert (await api.get(f"{V1}/payload-schemas/{sid}")).status_code == 404
