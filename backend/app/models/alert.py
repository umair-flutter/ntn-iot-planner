"""Alert rules (per organisation) and the events they raise."""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AlertKind(StrEnum):
    THRESHOLD = "threshold"  # a value crosses a limit
    NO_DATA = "no_data"  # nothing received for longer than expected
    DELAY = "delay"  # delivery delay worse than the model predicts
    BATTERY_LOW = "battery_low"  # a battery value below a limit


class AlertRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "alert_rules"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('threshold', 'no_data', 'delay', 'battery_low')", name="kind_valid"
        ),
        CheckConstraint("operator IS NULL OR operator IN ('>', '>=', '<', '<=')", name="op"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    # NULL = every device in the organisation.
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE")
    )
    field: Mapped[str | None] = mapped_column(String(64))
    operator: Mapped[str | None] = mapped_column(String(2))
    # threshold/battery_low: the limit; no_data: seconds; delay: factor of the modelled p90.
    threshold: Mapped[float | None] = mapped_column(Float)
    email_to: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    webhook_url: Mapped[str | None] = mapped_column(String(500))
    # HMAC-SHA256 key for the X-NTN-Signature header on webhook calls.
    webhook_secret: Mapped[str] = mapped_column(String(64), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AlertEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "alert_events"
    __table_args__ = (
        # At most one open event per rule and device.
        Index(
            "uq_alert_events_open",
            "rule_id",
            "device_id",
            unique=True,
            postgresql_where=text("resolved_at IS NULL"),
        ),
        Index("ix_alert_events_org_started", "organisation_id", text("started_at DESC")),
    )

    rule_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False
    )
    organisation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    message: Mapped[str] = mapped_column(Text, nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    notified: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
