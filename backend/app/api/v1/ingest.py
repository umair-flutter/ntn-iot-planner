"""Device ingest over HTTP. Authenticated with the device's API key (X-API-Key)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status

from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.core.ratelimit import enforce
from app.schemas.device import IngestBatchIn, IngestOut, ReadingIn
from app.services.ingest.service import IngestError, Item, authenticate, payload_from_text, store

router = APIRouter(tags=["ingest"])


def to_item(r: ReadingIn) -> Item:
    return Item(
        measured_at=r.measured_at,
        values=r.values,
        payload=payload_from_text(r.payload_base64, r.payload_hex),
    )


@router.post("/ingest", response_model=IngestOut, status_code=status.HTTP_202_ACCEPTED)
async def ingest(
    body: ReadingIn | IngestBatchIn,
    session: SessionDep,
    cache: CacheDep,
    settings: SettingsDep,
    x_api_key: Annotated[str | None, Header()] = None,
) -> IngestOut:
    """Store one reading, or a batch (`{"readings": [...]}`) as sent after a
    store-and-forward pass. Each reading has `measured_at` and either decoded `values` or
    packed bytes (`payload_base64` / `payload_hex`) for the device's payload schema."""
    device = await authenticate(session, x_api_key)
    if device is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "missing or invalid X-API-Key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    await enforce(cache, f"ingest:{device.id}", settings.ingest_rate_per_minute)
    readings = body.readings if isinstance(body, IngestBatchIn) else [body]
    try:
        items = [to_item(r) for r in readings]
        res = await store(session, device, items, source="http")
    except IngestError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    return IngestOut(accepted=res.accepted, duplicates=res.duplicates, received_at=res.received_at)
