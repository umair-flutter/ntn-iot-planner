"""Modem power profiles. Seeded ones are generic examples, never a vendor's datasheet."""

from __future__ import annotations

import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ModemProfile(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "modem_profiles"
    __table_args__ = (
        CheckConstraint("tx_duty BETWEEN 0 AND 1", name="tx_duty_range"),
        CheckConstraint(
            "tx_current_ma >= 0 AND rx_current_ma >= 0 AND sleep_current_ua >= 0 "
            "AND attach_time_s >= 0 AND session_time_s >= 0",
            name="non_negative",
        ),
    )

    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    tx_current_ma: Mapped[float] = mapped_column(Float, nullable=False)
    rx_current_ma: Mapped[float] = mapped_column(Float, nullable=False)
    sleep_current_ua: Mapped[float] = mapped_column(Float, nullable=False)
    attach_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    session_time_s: Mapped[float] = mapped_column(Float, nullable=False)
    tx_duty: Mapped[float] = mapped_column(Float, nullable=False, default=0.3)
    is_example: Mapped[bool] = mapped_column(default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
