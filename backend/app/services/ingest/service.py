"""Device authentication and reading storage, shared by HTTP and MQTT ingest."""

from __future__ import annotations

import base64
import binascii
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import api_key_matches, api_key_prefix
from app.models import Device, PayloadSchemaRecord, Reading
from app.services.payload.schema import PayloadError, PayloadSchema, decode

MAX_CLOCK_SKEW = timedelta(minutes=5)
MAX_AGE = timedelta(days=365)
MAX_VALUES = 64
MAX_BATCH = 500


class IngestError(ValueError):
    pass


@dataclass(frozen=True)
class Item:
    measured_at: datetime
    values: dict[str, Any] | None = None
    payload: bytes | None = None


@dataclass(frozen=True)
class IngestResult:
    accepted: int
    duplicates: int
    received_at: datetime


async def authenticate(session: AsyncSession, key: str | None) -> Device | None:
    if not key:
        return None
    prefix = api_key_prefix(key)
    if prefix is None:
        return None
    device = await session.scalar(select(Device).where(Device.api_key_prefix == prefix))
    if device is None or not api_key_matches(key, device.api_key_hash):
        return None
    return device


def payload_from_text(payload_base64: str | None, payload_hex: str | None) -> bytes | None:
    try:
        if payload_base64 is not None:
            return base64.b64decode(payload_base64, validate=True)
        if payload_hex is not None:
            return bytes.fromhex(payload_hex)
    except (ValueError, binascii.Error) as e:
        raise IngestError("payload is not valid base64/hex") from e
    return None


def _check_values(values: dict[str, Any]) -> dict[str, Any]:
    if len(values) > MAX_VALUES:
        raise IngestError(f"at most {MAX_VALUES} values per reading")
    out: dict[str, Any] = {}
    for k, v in values.items():
        if not isinstance(k, str) or not 0 < len(k) <= 64:
            raise IngestError("value names must be 1-64 characters")
        if isinstance(v, bool) or v is None or (isinstance(v, (int, float)) and math.isfinite(v)):
            out[k] = v
        else:
            raise IngestError(f"{k}: values must be finite numbers, booleans or null")
    return out


async def schema_for(session: AsyncSession, device: Device) -> PayloadSchema | None:
    if device.payload_schema_id is None:
        return None
    rec = await session.get(PayloadSchemaRecord, device.payload_schema_id)
    return PayloadSchema.model_validate(rec.definition) if rec else None


async def store(
    session: AsyncSession,
    device: Device,
    items: list[Item],
    source: str,
    received_at: datetime | None = None,
) -> IngestResult:
    """Validate, decode and store readings. Duplicates (same device and measured_at, e.g. a
    retried uplink) are ignored and counted."""
    if not items:
        raise IngestError("no readings")
    if len(items) > MAX_BATCH:
        raise IngestError(f"at most {MAX_BATCH} readings per request")
    now = received_at or datetime.now(UTC)
    schema: PayloadSchema | None = None
    rows: list[dict[str, Any]] = []
    for it in items:
        m = it.measured_at
        if m.tzinfo is None:
            raise IngestError("measured_at needs a time zone (use UTC, e.g. 2026-01-01T00:00:00Z)")
        m = m.astimezone(UTC)
        if m > now + MAX_CLOCK_SKEW:
            raise IngestError("measured_at is in the future; check the device clock")
        if m < now - MAX_AGE:
            raise IngestError("measured_at is more than a year old")
        if it.payload is not None:
            if schema is None:
                schema = await schema_for(session, device)
            if schema is None:
                raise IngestError("binary payload sent, but the device has no payload schema")
            try:
                values = decode(schema, it.payload)
            except PayloadError as e:
                raise IngestError(str(e)) from e
        elif it.values is not None:
            values = _check_values(it.values)
        else:
            raise IngestError("each reading needs values or a payload")
        rows.append(
            {
                "device_id": device.id,
                "organisation_id": device.organisation_id,
                "measured_at": m,
                "received_at": now,
                "delay_s": max(0.0, (now - m).total_seconds()),
                "values": values,
                "payload": it.payload,
                "source": source,
            }
        )
    # Deduplicate within the batch too (ON CONFLICT cannot touch a row twice); the first
    # copy wins, as it would across requests.
    unique: dict[datetime, dict[str, Any]] = {}
    for r in rows:
        unique.setdefault(r["measured_at"], r)
    stmt = (
        insert(Reading)
        .values(list(unique.values()))
        .on_conflict_do_nothing(index_elements=["device_id", "measured_at"])
        .returning(Reading.measured_at)
    )
    inserted = list((await session.execute(stmt)).scalars())
    if inserted:
        await session.execute(
            update(Device)
            .where(Device.id == device.id)
            .values(
                last_received_at=now,
                last_measured_at=func.greatest(
                    func.coalesce(Device.last_measured_at, max(inserted)), max(inserted)
                ),
            )
        )
    await session.commit()
    return IngestResult(
        accepted=len(inserted), duplicates=len(items) - len(inserted), received_at=now
    )
