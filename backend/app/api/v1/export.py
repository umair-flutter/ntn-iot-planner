"""CSV export of readings. Simulated devices are marked in a `simulated` column."""

from __future__ import annotations

import csv
import io
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from app.api.auth_deps import OrgViewer
from app.api.deps import SessionDep
from app.models import Device, Reading

router = APIRouter(prefix="/orgs/{org_id}", tags=["export"])

MAX_ROWS = 500_000
BATCH = 5_000
FIXED = ["device_id", "device_name", "simulated", "measured_at", "received_at", "delay_s", "source"]


def safe_cell(v: object) -> object:
    """Stop spreadsheet formula injection: text starting with = + - @ (or a tab/CR) is
    prefixed with an apostrophe. Numbers are left alone."""
    if isinstance(v, str) and v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


@router.get("/readings.csv", response_class=StreamingResponse)
async def export_readings(
    access: OrgViewer,
    session: SessionDep,
    device_id: Annotated[list[uuid.UUID] | None, Query()] = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> StreamingResponse:
    """Readings by measurement time (default: the last 7 days), one column per value.
    Times are UTC (ISO 8601)."""
    end = end or datetime.now(UTC)
    start = start or end - timedelta(days=7)
    if start >= end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "start must be before end")
    devices = {
        d.id: d
        for d in (
            await session.execute(select(Device).where(Device.organisation_id == access.org_id))
        ).scalars()
    }
    ids = list(devices) if not device_id else [i for i in device_id if i in devices]
    if device_id and len(ids) != len(set(device_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "device not found")
    where = (
        Reading.organisation_id == access.org_id,
        Reading.device_id.in_(ids),
        Reading.measured_at >= start,
        Reading.measured_at < end,
    )
    keys_q = select(func.jsonb_object_keys(Reading.values)).where(*where).distinct()
    keys = sorted(str(k) for k in (await session.execute(keys_q)).scalars())

    async def rows() -> AsyncIterator[str]:
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow([*FIXED, *(safe_cell(k) for k in keys)])
        last: tuple[datetime, uuid.UUID] | None = None
        sent = 0
        while sent < MAX_ROWS:
            q = select(Reading).where(*where)
            if last is not None:
                q = q.where(
                    (Reading.measured_at > last[0])
                    | ((Reading.measured_at == last[0]) & (Reading.device_id > last[1]))
                )
            q = q.order_by(Reading.measured_at, Reading.device_id).limit(BATCH)
            batch = list((await session.execute(q)).scalars())
            if not batch:
                break
            for r in batch:
                d = devices[r.device_id]
                w.writerow([
                    r.device_id, safe_cell(d.name), str(d.is_simulated).lower(),
                    _iso(r.measured_at), _iso(r.received_at), round(r.delay_s, 1), r.source,
                    *(safe_cell(r.values.get(k, "")) for k in keys),
                ])  # fmt: skip
            sent += len(batch)
            last = (batch[-1].measured_at, batch[-1].device_id)
            yield buf.getvalue()
            buf.seek(0)
            buf.truncate()
        if buf.getvalue():
            yield buf.getvalue()

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%MZ")
    return StreamingResponse(
        rows(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="readings-{stamp}.csv"'},
    )
