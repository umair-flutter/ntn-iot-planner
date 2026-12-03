"""Migrations apply cleanly, match the models, and reverse cleanly."""

from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from alembic import command
from app.db.migration_filters import include_object
from app.models import Base
from tests.conftest import alembic_config

pytestmark = pytest.mark.db


def test_upgrade_downgrade_roundtrip(test_database_url: str) -> None:
    cfg = alembic_config(test_database_url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_engine(test_database_url)
    try:
        with engine.connect() as conn:
            tables = set(inspect(conn).get_table_names())
            assert {
                "organisations",
                "constellations",
                "satellites",
                "tles",
                "ground_stations",
            } <= tables
            ext = conn.execute(
                text("SELECT 1 FROM pg_extension WHERE extname = 'timescaledb'")
            ).scalar()
            assert ext == 1
            # Models and migrations must not drift apart.
            ctx = MigrationContext.configure(conn, opts={"include_object": include_object})
            diff = compare_metadata(ctx, Base.metadata)
            assert diff == [], f"models differ from migrations: {diff}"
    finally:
        engine.dispose()

    command.downgrade(cfg, "base")
    engine = create_engine(test_database_url)
    try:
        with engine.connect() as conn:
            assert not {"organisations", "tles"} & set(inspect(conn).get_table_names())
            enum = conn.execute(text("SELECT 1 FROM pg_type WHERE typname = 'tle_source'"))
            assert enum.scalar() is None
    finally:
        engine.dispose()
    command.upgrade(cfg, "head")
