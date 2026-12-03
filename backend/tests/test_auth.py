"""Registration, login, token refresh rotation and reuse detection, profile, rate limits."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token, hash_password

pytestmark = pytest.mark.db
V1 = "/api/v1"
PW = "a long enough password"


def test_password_hashing_and_limits() -> None:
    from app.core.security import verify_password

    h = hash_password("secret password")
    assert h.startswith("$2") and verify_password("secret password", h)
    assert not verify_password("wrong", h)
    with pytest.raises(ValueError, match="72 bytes"):
        hash_password("x" * 73)
    assert not verify_password("x" * 73, h)


def test_access_token_round_trip() -> None:
    import uuid

    s = get_settings()
    uid = uuid.uuid4()
    token, _ = create_access_token(s, uid)
    assert decode_access_token(s, token).user_id == uid


async def test_register_creates_org_and_owner(api: AsyncClient) -> None:
    r = await api.post(
        f"{V1}/auth/register",
        json={
            "email": "Ada@Example.com",
            "name": "Ada",
            "password": PW,
            "organisation_name": "Lab",
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["memberships"][0]["role"] == "owner"
    assert body["user"]["memberships"][0]["organisation_name"] == "Lab"
    cookie = r.headers["set-cookie"]
    assert "ntn_refresh=" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert "Path=/api/v1/auth" in cookie

    me = await api.get(f"{V1}/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json()["name"] == "Ada"


async def test_register_validation_and_duplicates(api: AsyncClient) -> None:
    short = {"email": "a@example.com", "name": "A", "password": "short"}
    assert (await api.post(f"{V1}/auth/register", json=short)).status_code == 422
    ok = {**short, "password": PW}
    assert (await api.post(f"{V1}/auth/register", json=ok)).status_code == 201
    again = await api.post(f"{V1}/auth/register", json={**ok, "email": "A@example.com"})
    assert again.status_code == 409


async def test_login(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    await make_user("bob@example.com")
    bad = await api.post(f"{V1}/auth/login", json={"email": "bob@example.com", "password": "nope"})
    assert bad.status_code == 401
    nobody = await api.post(f"{V1}/auth/login", json={"email": "x@example.com", "password": PW})
    assert nobody.status_code == 401
    assert bad.json()["detail"] == nobody.json()["detail"]  # no user enumeration
    good = await api.post(f"{V1}/auth/login", json={"email": "BOB@example.com", "password": PW})
    assert good.status_code == 200
    assert good.json()["token_type"] == "bearer"


async def test_unauthenticated_and_bad_tokens(api: AsyncClient) -> None:
    assert (await api.get(f"{V1}/auth/me")).status_code == 401
    r = await api.get(f"{V1}/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


async def test_refresh_rotates_and_detects_reuse(
    api: AsyncClient, make_user: Callable[..., Any]
) -> None:
    u = await make_user()
    first = u["refresh"]
    api.cookies.set("ntn_refresh", first, path="/api/v1/auth")
    r = await api.post(f"{V1}/auth/refresh")
    assert r.status_code == 200, r.text
    second = r.cookies.get("ntn_refresh")
    assert second and second != first

    # The old token was rotated away: using it again revokes the whole family...
    api.cookies.clear()
    api.cookies.set("ntn_refresh", first, path="/api/v1/auth")
    reuse = await api.post(f"{V1}/auth/refresh")
    assert reuse.status_code == 401 and "reused" in reuse.json()["detail"]
    # ...so the legitimate newer token stops working too.
    api.cookies.clear()
    api.cookies.set("ntn_refresh", second, path="/api/v1/auth")
    assert (await api.post(f"{V1}/auth/refresh")).status_code == 401


async def test_logout_revokes(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    u = await make_user()
    api.cookies.set("ntn_refresh", u["refresh"], path="/api/v1/auth")
    r = await api.post(f"{V1}/auth/logout")
    assert r.status_code == 204
    api.cookies.set("ntn_refresh", u["refresh"], path="/api/v1/auth")
    assert (await api.post(f"{V1}/auth/refresh")).status_code == 401
    api.cookies.clear()
    assert (await api.post(f"{V1}/auth/refresh")).status_code == 401


async def test_change_password(api: AsyncClient, make_user: Callable[..., Any]) -> None:
    u = await make_user("carol@example.com")
    h = u["headers"]
    bad = await api.patch(
        f"{V1}/auth/me", headers=h, json={"current_password": "wrong", "new_password": "x" * 12}
    )
    assert bad.status_code == 400
    ok = await api.patch(
        f"{V1}/auth/me",
        headers=h,
        json={"name": "Carol", "current_password": PW, "new_password": "another long one"},
    )
    assert ok.status_code == 200 and ok.json()["name"] == "Carol"
    # Old refresh tokens were revoked; the new password works.
    api.cookies.set("ntn_refresh", u["refresh"], path="/api/v1/auth")
    assert (await api.post(f"{V1}/auth/refresh")).status_code == 401
    login = await api.post(
        f"{V1}/auth/login", json={"email": "carol@example.com", "password": "another long one"}
    )
    assert login.status_code == 200


async def test_login_is_rate_limited(api: AsyncClient) -> None:
    limit = get_settings().auth_rate_per_minute
    codes = [
        (
            await api.post(f"{V1}/auth/login", json={"email": "z@example.com", "password": "x"})
        ).status_code
        for _ in range(limit + 1)
    ]
    assert codes[:limit] == [401] * limit
    assert codes[-1] == 429


async def test_registration_can_be_closed(
    api: AsyncClient, app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import Settings, get_settings

    closed = Settings(allow_registration=False)
    app.dependency_overrides[get_settings] = lambda: closed
    try:
        r = await api.post(
            f"{V1}/auth/register", json={"email": "n@example.com", "name": "N", "password": PW}
        )
    finally:
        app.dependency_overrides.pop(get_settings)
    assert r.status_code == 403


async def test_reference_data_writes_need_a_user(
    api: AsyncClient, app: Any, make_user: Callable[..., Any]
) -> None:
    from app.api.auth_deps import reference_writer

    app.dependency_overrides.pop(reference_writer)
    gs = {"name": "GS", "latitude": 1, "longitude": 2}
    # Reads stay public; writes and the CelesTrak proxy need a user.
    assert (await api.get(f"{V1}/ground-stations")).status_code == 200
    assert (await api.post(f"{V1}/ground-stations", json=gs)).status_code == 401
    assert (await api.get(f"{V1}/celestrak/search?name=ISS")).status_code == 401
    r = await api.post(f"{V1}/payload-schemas", json={"definition": {"name": "x", "fields": []}})
    assert r.status_code == 401
    u = await make_user("admin@example.com")
    r = await api.post(f"{V1}/ground-stations", headers=u["headers"], json=gs)
    assert r.status_code == 201, r.text

    other = await make_user("other@example.com")
    restricted = get_settings().model_copy(update={"admin_emails": "Admin@example.com"})
    app.dependency_overrides[get_settings] = lambda: restricted
    try:
        r = await api.post(f"{V1}/ground-stations", headers=other["headers"], json=gs)
        assert r.status_code == 403
        r = await api.post(f"{V1}/ground-stations", headers=u["headers"], json=gs)
        assert r.status_code == 201
    finally:
        app.dependency_overrides.pop(get_settings)
