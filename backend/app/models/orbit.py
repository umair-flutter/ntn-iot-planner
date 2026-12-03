"""Orbit data: constellations, satellites and the full history of their TLEs."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class TleSource(enum.StrEnum):
    CELESTRAK = "celestrak"
    UPLOAD = "upload"


# One PostgreSQL enum type shared by satellites.source and tles.source.
TLE_SOURCE_ENUM = Enum(TleSource, name="tle_source", values_callable=lambda e: [m.value for m in e])


class Constellation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A named group of satellites. Custom constellations are user-uploaded TLEs."""

    __tablename__ = "constellations"

    # NULL = shared with every organisation. Tenancy is enforced from Phase 6.
    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    is_custom: Mapped[bool] = mapped_column(default=False, nullable=False)

    satellites: Mapped[list[Satellite]] = relationship(
        back_populates="constellation", cascade="all, delete-orphan", order_by="Satellite.name"
    )


class Satellite(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "satellites"
    __table_args__ = (UniqueConstraint("constellation_id", "norad_id"),)

    constellation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("constellations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    norad_id: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    source: Mapped[TleSource] = mapped_column(TLE_SOURCE_ENUM, nullable=False)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)

    constellation: Mapped[Constellation] = relationship(back_populates="satellites")
    tles: Mapped[list[Tle]] = relationship(
        back_populates="satellite", cascade="all, delete-orphan", order_by="Tle.epoch.desc()"
    )


class Tle(UUIDPrimaryKeyMixin, Base):
    """One element set. Rows are never updated: a new epoch is a new row (history)."""

    __tablename__ = "tles"
    __table_args__ = (
        UniqueConstraint("satellite_id", "epoch"),
        CheckConstraint("length(line1) = 69 AND length(line2) = 69", name="line_length"),
    )

    satellite_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("satellites.id", ondelete="CASCADE"), nullable=False
    )
    epoch: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    line1: Mapped[str] = mapped_column(String(69), nullable=False)
    line2: Mapped[str] = mapped_column(String(69), nullable=False)
    source: Mapped[TleSource] = mapped_column(TLE_SOURCE_ENUM, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    satellite: Mapped[Satellite] = relationship(back_populates="tles")
