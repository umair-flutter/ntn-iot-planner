from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("ENVIRONMENT", "test")

from app.core.config import get_settings
from app.core.eventloop import new_selector_loop
from app.main import create_app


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
    from sqlalchemy import create_engine, text

    engine = create_engine(url, connect_args={"connect_timeout": 5})
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"test database unreachable: {type(exc).__name__}")
    finally:
        engine.dispose()
    return url
