"""Payload designer: size comparison, code generation, decoding, stored schemas."""

from __future__ import annotations

import base64
import binascii
import uuid
from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import SessionDep, SettingsDep
from app.models import PayloadSchemaRecord
from app.schemas.payload import (
    GeneratedFileOut,
    LayoutRowOut,
    PayloadDecodeIn,
    PayloadDecodeOut,
    PayloadDesignIn,
    PayloadDesignOut,
    PayloadSchemaIn,
    PayloadSchemaOut,
)
from app.services.codegen.generators import generate_all
from app.services.payload.analysis import analyze
from app.services.payload.schema import PayloadError, PayloadSchema, decode

router = APIRouter(prefix="/payload", tags=["payload"])


@router.post("/design", response_model=PayloadDesignOut)
async def design(body: PayloadDesignIn, settings: SettingsDep) -> PayloadDesignOut:
    """Sizes as packed binary / CBOR / JSON, byte layout, and generated C, Python and
    TypeScript code. Stateless: nothing is stored."""
    limit = body.max_payload_bytes or settings.payload_max_bytes
    try:
        a = analyze(body.definition, body.values, limit)
    except PayloadError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    return PayloadDesignOut(
        packed_bytes=a.packed_bytes,
        json_bytes=a.json_bytes,
        cbor_bytes=a.cbor_bytes,
        layout=[LayoutRowOut(**asdict(r)) for r in a.layout],
        sample=a.sample,
        packed_hex=a.packed_hex,
        max_payload_bytes=a.max_payload_bytes,
        warnings=a.warnings,
        files=[
            GeneratedFileOut(language=f.language, filename=f.filename, code=f.code)
            for f in generate_all(body.definition)
        ],
    )


def payload_bytes(hex_value: str | None, b64_value: str | None) -> bytes:
    try:
        if hex_value is not None:
            return bytes.fromhex(hex_value)
        assert b64_value is not None
        return base64.b64decode(b64_value, validate=True)
    except (ValueError, binascii.Error) as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "payload is not valid") from e


@router.post("/decode", response_model=PayloadDecodeOut)
async def decode_payload(body: PayloadDecodeIn) -> PayloadDecodeOut:
    data = payload_bytes(body.payload_hex, body.payload_base64)
    try:
        values = decode(body.definition, data)
    except PayloadError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    return PayloadDecodeOut(values=values, size=len(data))


# ---------- stored schemas ----------

schemas = APIRouter(prefix="/payload-schemas", tags=["payload"])


def _out(r: PayloadSchemaRecord) -> PayloadSchemaOut:
    definition = PayloadSchema.model_validate(r.definition)
    return PayloadSchemaOut(
        id=r.id,
        name=r.name,
        version=r.version,
        description=r.description,
        definition=definition,
        is_example=r.is_example,
        packed_bytes=definition.packed_size,
        created_at=r.created_at,
        updated_at=r.updated_at,
    )


async def _get(session: SessionDep, sid: uuid.UUID) -> PayloadSchemaRecord:
    r = await session.get(PayloadSchemaRecord, sid)
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "payload schema not found")
    return r


def _apply(r: PayloadSchemaRecord, d: PayloadSchema) -> None:
    r.name = d.name
    r.version = d.version
    r.description = d.description
    r.definition = d.model_dump(mode="json")


@schemas.get("", response_model=list[PayloadSchemaOut])
async def list_schemas(session: SessionDep) -> list[PayloadSchemaOut]:
    q = select(PayloadSchemaRecord).order_by(PayloadSchemaRecord.name, PayloadSchemaRecord.version)
    return [_out(r) for r in (await session.execute(q)).scalars()]


@schemas.post("", response_model=PayloadSchemaOut, status_code=status.HTTP_201_CREATED)
async def create_schema(body: PayloadSchemaIn, session: SessionDep) -> PayloadSchemaOut:
    r = PayloadSchemaRecord(is_example=False)
    _apply(r, body.definition)
    session.add(r)
    await session.commit()
    await session.refresh(r)
    return _out(r)


@schemas.get("/{sid}", response_model=PayloadSchemaOut)
async def get_schema(sid: uuid.UUID, session: SessionDep) -> PayloadSchemaOut:
    return _out(await _get(session, sid))


@schemas.put("/{sid}", response_model=PayloadSchemaOut)
async def update_schema(
    sid: uuid.UUID, body: PayloadSchemaIn, session: SessionDep
) -> PayloadSchemaOut:
    r = await _get(session, sid)
    _apply(r, body.definition)
    r.is_example = False
    await session.commit()
    await session.refresh(r)
    return _out(r)


@schemas.delete("/{sid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schema(sid: uuid.UUID, session: SessionDep) -> Response:
    await session.delete(await _get(session, sid))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
