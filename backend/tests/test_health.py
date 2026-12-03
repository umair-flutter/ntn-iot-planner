from __future__ import annotations

from httpx import AsyncClient

from app.api.v1.health import get_checks


async def test_live_ok(client: AsyncClient) -> None:
    r = await client.get("/api/v1/health/live")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def _ok() -> None:
    return None


async def _boom() -> None:
    raise ConnectionError("secret-host:5432 refused")


async def test_ready_all_ok(app, client: AsyncClient) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_checks] = lambda: {"database": _ok, "redis": _ok}
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


async def test_ready_degraded_returns_503_without_leaking_details(app, client: AsyncClient) -> None:  # type: ignore[no-untyped-def]
    app.dependency_overrides[get_checks] = lambda: {"database": _boom, "redis": _ok}
    r = await client.get("/api/v1/health/ready")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"] == "error: ConnectionError"
    assert "secret-host" not in r.text


async def test_openapi_and_docs_served(client: AsyncClient) -> None:
    assert (await client.get("/docs")).status_code == 200
    spec = (await client.get("/api/v1/openapi.json")).json()
    assert "/api/v1/health/live" in spec["paths"]
