"""Devices (per organisation) and their readings (TimescaleDB hypertable)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Device(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("organisation_id", "name"),
        CheckConstraint("reporting_interval_s > 0", name="interval_positive"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text)

    # API key: shown once. Stored as SHA-256 (keys are 256-bit random, so a fast hash is
    # appropriate); the prefix finds the row without scanning.
    api_key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, unique=True)
    api_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    payload_schema_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("payload_schemas.id", ondelete="SET NULL")
    )
    constellation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("constellations.id", ondelete="SET NULL")
    )
    modem_profile_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("modem_profiles.id", ondelete="SET NULL")
    )
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    altitude_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    reporting_interval_s: Mapped[int] = mapped_column(Integer, default=3600, nullable=False)
    battery_capacity_mah: Mapped[float | None] = mapped_column(Float)

    # Simulated devices are labelled everywhere in the UI and exports.
    is_simulated: Mapped[bool] = mapped_column(default=False, nullable=False)
    last_measured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Reading(Base):
    """One measurement. measured_at is when the device sampled it; received_at is when
    it reached this server. The difference is the end-to-end delivery delay."""

    __tablename__ = "readings"
    __table_args__ = (
        Index("ix_readings_org_measured", "organisation_id", text("measured_at DESC")),
        Index("ix_readings_device_received", "device_id", "received_at"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    organisation_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)
    delay_s: Mapped[float] = mapped_column(Float, nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    payload: Mapped[bytes | None] = mapped_column(LargeBinary)
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # http, mqtt, simulator
