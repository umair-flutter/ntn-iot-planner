from __future__ import annotations

import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("ENVIRONMENT", "test")

from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from alembic import command
from app.api.auth_deps import reference_writer
from app.api.deps import get_celestrak_client
from app.api.v1.devices import provisioner_dep
from app.core.cache import MemoryCache, get_cache
from app.core.config import get_settings
from app.core.eventloop import new_selector_loop
from app.db.session import get_session
from app.main import create_app
from app.models import Base
from app.services.orbit.celestrak import CelesTrakClient

BACKEND = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def pytest_asyncio_loop_factories(config, item):  # type: ignore[no-untyped-def]
    """Run async tests on the same selector loop the app uses (psycopg async needs it)."""
    return {"selector": new_selector_loop}


@pytest.fixture
def app():  # type: ignore[no-untyped-def]
    return create_app(get_settings())


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:  # type: ignore[no-untyped-def]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """URL of a disposable test database. Tests marked `db` skip when it is unreachable."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL not set")
    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"test database unreachable: {type(exc).__name__}")
    finally:
        engine.dispose()
    return url


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={url}"]})()  # type: ignore[assignment]
    return cfg


@pytest.fixture(scope="session")
def migrated_db(test_database_url: str) -> str:
    command.upgrade(alembic_config(test_database_url), "head")
    return test_database_url


@pytest.fixture
async def db_sessionmaker(migrated_db: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(migrated_db)
    yield async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        # Every table except Alembic's: tests start from an empty database.
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        await conn.execute(text(f"TRUNCATE {tables} CASCADE"))
    await engine.dispose()


class FakeCelesTrak:
    """httpx transport serving recorded CelesTrak responses; counts requests."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.by_catnr: dict[str, str] = {
            "25544": (FIXTURES / "celestrak_catnr_25544.tle").read_bytes().decode()
        }
        self.by_name: dict[str, str] = {
            "SATELIOT": (FIXTURES / "celestrak_name_sateliot.tle").read_bytes().decode()
        }
        # Individual Sateliot records, as CATNR responses
        lines = self.by_name["SATELIOT"].split("\r\n")
        for i in range(0, len(lines) - 2, 3):
            self.by_catnr[lines[i + 1][2:7]] = "\r\n".join(lines[i : i + 3]) + "\r\n"
        self.status_override: int | None = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status_override:
            return httpx.Response(self.status_override, text="refused")
        params = request.url.params
        body = (
            self.by_catnr.get(params.get("CATNR", ""))
            if "CATNR" in params
            else self.by_name.get(params.get("NAME", ""))
        )
        if body is None:
            return httpx.Response(404, text="No GP data found")
        return httpx.Response(200, text=body)


@pytest.fixture
def fake_celestrak() -> FakeCelesTrak:
    return FakeCelesTrak()


@pytest.fixture
def memory_cache() -> MemoryCache:
    return MemoryCache()


class FakeProvisioner:
    """Records MQTT account changes instead of talking to a broker."""

    def __init__(self) -> None:
        self.accounts: dict[str, str] = {}

    async def upsert_device(self, org_id: Any, device_id: Any, key: str) -> bool:
        self.accounts[str(device_id)] = key
        return True

    async def delete_device(self, device_id: Any) -> bool:
        self.accounts.pop(str(device_id), None)
        return True


@pytest.fixture(autouse=True)
def frozen_rate_window(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rate-limit windows never roll over mid-test."""
    monkeypatch.setattr("app.core.ratelimit._now", lambda: 1_800_000_000.0)


@pytest.fixture
def fake_provisioner() -> FakeProvisioner:
    return FakeProvisioner()


@pytest.fixture
async def api(  # type: ignore[no-untyped-def]
    app,
    db_sessionmaker,
    memory_cache: MemoryCache,
    fake_celestrak: FakeCelesTrak,
    fake_provisioner: FakeProvisioner,
) -> AsyncIterator[AsyncClient]:
    """API client backed by the test database, an in-memory cache and fake CelesTrak."""

    async def _session() -> AsyncIterator[AsyncSession]:
        async with db_sessionmaker() as s:
            yield s

    http = httpx.AsyncClient(transport=httpx.MockTransport(fake_celestrak))
    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_cache] = lambda: memory_cache
    app.dependency_overrides[provisioner_dep] = lambda: fake_provisioner
    # Reference-data writes need a user; tests of that live in test_auth.py.
    app.dependency_overrides[reference_writer] = lambda: None
    app.dependency_overrides[get_celestrak_client] = lambda: CelesTrakClient(
        memory_cache, "https://celestrak.test/gp.php", http=http
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await http.aclose()


@pytest.fixture
def make_user(api: AsyncClient) -> Callable[..., Any]:
    """Register a user (with a new organisation unless invited). Returns a dict with
    headers, org_id, user and the raw response."""
    counter = iter(range(10_000))

    async def _make(
        email: str | None = None, invitation_token: str | None = None, org: str = "Org"
    ) -> dict[str, Any]:
        email = email or f"user{next(counter)}@example.com"
        body: dict[str, Any] = {
            "email": email,
            "name": email.split("@")[0],
            "password": "a long enough password",
            "organisation_name": org,
        }
        if invitation_token:
            body["invitation_token"] = invitation_token
        r = await api.post("/api/v1/auth/register", json=body)
        assert r.status_code == 201, r.text
        data = r.json()
        api.cookies.clear()  # each user is independent; tests set cookies explicitly
        return {
            "headers": {"Authorization": f"Bearer {data['access_token']}"},
            "org_id": data["user"]["memberships"][-1]["organisation_id"],
            "user": data["user"],
            "refresh": r.cookies.get("ntn_refresh"),
        }

    return _make


@pytest.fixture
def make_constellation(api: AsyncClient) -> Callable[..., Any]:
    async def _make(name: str = "Test constellation", **extra: Any) -> dict[str, Any]:
        r = await api.post("/api/v1/constellations", json={"name": name, **extra})
        assert r.status_code == 201, r.text
        return r.json()  # type: ignore[no-any-return]

    return _make
