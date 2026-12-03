"""Ground stations: where satellites downlink stored data."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class GroundStation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ground_stations"
    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="latitude_range"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="longitude_range"),
        CheckConstraint("min_elevation_deg BETWEEN 0 AND 90", name="min_elevation_range"),
    )

    # NULL = shared with every organisation. Tenancy is enforced from Phase 6.
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    altitude_m: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    min_elevation_deg: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    # True for seeded sample data. Example stations are never presented as an operator's.
    is_example: Mapped[bool] = mapped_column(default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
