"""Migrations apply cleanly, match the models, and reverse cleanly."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.models import Base

pytestmark = pytest.mark.db

BACKEND = Path(__file__).resolve().parents[1]


def _cfg(url: str) -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"db_url={url}"]})()  # type: ignore[assignment]
    return cfg


def test_upgrade_downgrade_roundtrip(test_database_url: str) -> None:
    cfg = _cfg(test_database_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(test_database_url)
    try:
        with engine.connect() as conn:
            assert "organisations" in inspect(conn).get_table_names()
            ext = conn.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'timescaledb'")
            ).scalar()
            assert ext == 1
            # Models and migrations must not drift apart.
            diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
            assert diff == [], f"models differ from migrations: {diff}"
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(test_database_url)
    try:
        with engine.connect() as conn:
            assert "organisations" not in inspect(conn).get_table_names()
    finally:
        engine.dispose()
    command.upgrade(cfg, "head")
