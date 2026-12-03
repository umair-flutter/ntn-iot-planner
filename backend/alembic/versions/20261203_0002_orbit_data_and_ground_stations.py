"""Orbit data (constellations, satellites, TLE history) and ground stations.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Created once explicitly; columns reference it with create_type=False.
tle_source = postgresql.ENUM("celestrak", "upload", name="tle_source", create_type=False)


def _timestamps() -> list[sa.Column]:  # type: ignore[type-arg]
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    tle_source.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "constellations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organisation_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_custom", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisations.id"],
            name=op.f("fk_constellations_organisation_id_organisations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_constellations")),
        sa.UniqueConstraint("slug", name=op.f("uq_constellations_slug")),
    )
    op.create_index(
        op.f("ix_constellations_organisation_id"), "constellations", ["organisation_id"]
    )

    op.create_table(
        "ground_stations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organisation_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("altitude_m", sa.Float(), nullable=False),
        sa.Column("min_elevation_deg", sa.Float(), nullable=False),
        sa.Column("is_example", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            "latitude BETWEEN -90 AND 90", name=op.f("ck_ground_stations_latitude_range")
        ),
        sa.CheckConstraint(
            "longitude BETWEEN -180 AND 180", name=op.f("ck_ground_stations_longitude_range")
        ),
        sa.CheckConstraint(
            "min_elevation_deg BETWEEN 0 AND 90",
            name=op.f("ck_ground_stations_min_elevation_range"),
        ),
        sa.ForeignKeyConstraint(
            ["organisation_id"],
            ["organisations.id"],
            name=op.f("fk_ground_stations_organisation_id_organisations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ground_stations")),
    )
    op.create_index(
        op.f("ix_ground_stations_organisation_id"), "ground_stations", ["organisation_id"]
    )

    op.create_table(
        "satellites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("constellation_id", sa.Uuid(), nullable=False),
        sa.Column("norad_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("source", tle_source, nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(
            ["constellation_id"],
            ["constellations.id"],
            name=op.f("fk_satellites_constellation_id_constellations"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_satellites")),
        sa.UniqueConstraint(
            "constellation_id", "norad_id", name=op.f("uq_satellites_constellation_id_norad_id")
        ),
    )
    op.create_index(op.f("ix_satellites_constellation_id"), "satellites", ["constellation_id"])

    op.create_table(
        "tles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("satellite_id", sa.Uuid(), nullable=False),
        sa.Column("epoch", sa.DateTime(timezone=True), nullable=False),
        sa.Column("line1", sa.String(length=69), nullable=False),
        sa.Column("line2", sa.String(length=69), nullable=False),
        sa.Column("source", tle_source, nullable=False),
        sa.Column(
            "fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "length(line1) = 69 AND length(line2) = 69", name=op.f("ck_tles_line_length")
        ),
        sa.ForeignKeyConstraint(
            ["satellite_id"],
            ["satellites.id"],
            name=op.f("fk_tles_satellite_id_satellites"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tles")),
        # Also serves "latest TLE per satellite" lookups (satellite_id, epoch DESC).
        sa.UniqueConstraint("satellite_id", "epoch", name=op.f("uq_tles_satellite_id_epoch")),
    )


def downgrade() -> None:
    op.drop_table("tles")
    op.drop_index(op.f("ix_satellites_constellation_id"), table_name="satellites")
    op.drop_table("satellites")
    op.drop_index(op.f("ix_ground_stations_organisation_id"), table_name="ground_stations")
    op.drop_table("ground_stations")
    op.drop_index(op.f("ix_constellations_organisation_id"), table_name="constellations")
    op.drop_table("constellations")
    tle_source.drop(op.get_bind(), checkfirst=True)
