"""Stored payload schemas. A device references one so ingest can decode packed bytes."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PayloadSchemaRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "payload_schemas"

    organisation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organisations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    description: Mapped[str | None] = mapped_column(Text)
    # The validated PayloadSchema as JSON (fields, scaling, version byte).
    definition: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    is_example: Mapped[bool] = mapped_column(default=False, nullable=False)
