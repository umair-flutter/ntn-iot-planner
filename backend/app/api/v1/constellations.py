"""Constellations, satellites, TLE history, live positions and CelesTrak search.

Reads are public. Writes and the CelesTrak search need a signed-in user (see
`reference_writer` in the API router).
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import CelesTrakDep, SessionDep, SettingsDep
from app.models import Constellation, Satellite, Tle, TleSource
from app.schemas.orbit import (
    AddSatellitesIn,
    CelesTrakCandidate,
    CelesTrakSearchOut,
    ConstellationCreate,
    ConstellationDetail,
    ConstellationOut,
    ImportResult,
    PositionsOut,
    SatelliteOut,
    SatellitePositionOut,
    TleOut,
    TleUploadIn,
)
from app.services.orbit.celestrak import CelesTrakError, CelesTrakRateLimitedError
from app.services.orbit.refresh import refresh_satellites
from app.services.orbit.repository import (
    add_tle,
    get_constellation,
    latest_elements,
    latest_epoch_by_satellite,
    slugify,
    upsert_satellite,
)
from app.services.orbit.tle import TleError, parse_tle_text
from app.services.orbit.tracks import positions

router = APIRouter(tags=["constellations"])


async def _require(session: SessionDep, ref: str) -> Constellation:
    c = await get_constellation(session, ref)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "constellation not found")
    return c


async def _existing_norad_ids(session: SessionDep, c: Constellation) -> set[int]:
    rows = await session.execute(
        select(Satellite.norad_id).where(Satellite.constellation_id == c.id)
    )
    return set(rows.scalars())


def _age_days(epoch: datetime | None, now: datetime) -> float | None:
    return None if epoch is None else round((now - epoch).total_seconds() / 86400.0, 3)


async def _summaries(
    session: SessionDep, c: Constellation, stale_days: float
) -> tuple[ConstellationOut, list[SatelliteOut]]:
    now = datetime.now(UTC)
    epochs = await latest_epoch_by_satellite(session, c.id)
    sats: list[SatelliteOut] = []
    for s in c.satellites:
        age = _age_days(epochs.get(s.id), now)
        sats.append(
            SatelliteOut(
                id=s.id,
                norad_id=s.norad_id,
                name=s.name,
                source=s.source.value,
                active=s.active,
                latest_tle_epoch=epochs.get(s.id),
                tle_age_days=age,
                tle_stale=age is None or age > stale_days,
            )
        )
    ages = [s.tle_age_days for s in sats if s.tle_age_days is not None]
    summary = ConstellationOut(
        id=c.id,
        name=c.name,
        slug=c.slug,
        description=c.description,
        is_custom=c.is_custom,
        satellite_count=len(sats),
        stale_tle_count=sum(1 for s in sats if s.active and s.tle_stale),
        oldest_tle_age_days=max(ages) if ages else None,
    )
    return summary, sats


@router.get("/constellations", response_model=list[ConstellationOut])
async def list_constellations(session: SessionDep, settings: SettingsDep) -> list[ConstellationOut]:
    rows = (
        await session.execute(
            select(Constellation)
            .options(selectinload(Constellation.satellites))
            .order_by(Constellation.name)
        )
    ).scalars()
    return [(await _summaries(session, c, settings.tle_stale_days))[0] for c in rows]


@router.post(
    "/constellations", response_model=ConstellationDetail, status_code=status.HTTP_201_CREATED
)
async def create_constellation(
    body: ConstellationCreate, session: SessionDep, settings: SettingsDep
) -> ConstellationDetail:
    c = Constellation(
        name=body.name, slug=body.slug or slugify(body.name), description=body.description
    )
    session.add(c)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "slug already in use") from exc
    return await get_constellation_detail(c.slug, session, settings)


@router.get("/constellations/{ref}", response_model=ConstellationDetail)
async def get_constellation_detail(
    ref: str, session: SessionDep, settings: SettingsDep
) -> ConstellationDetail:
    c = await _require(session, ref)
    await session.refresh(c, ["satellites"])
    summary, sats = await _summaries(session, c, settings.tle_stale_days)
    return ConstellationDetail(
        **summary.model_dump(), satellites=sats, stale_after_days=settings.tle_stale_days
    )


@router.get("/constellations/{ref}/positions", response_model=PositionsOut)
async def constellation_positions(
    ref: str,
    session: SessionDep,
    response: Response,
    track_minutes: Annotated[float, Query(ge=0, le=300)] = 90,
    step_s: Annotated[float, Query(ge=10, le=600)] = 60,
) -> PositionsOut:
    """Where each satellite is now (sub-satellite point, from its latest TLE) and its
    ground track for the next `track_minutes`."""
    c = await _require(session, ref)
    latest = await latest_elements(session, c)
    now = datetime.now(UTC).replace(microsecond=0)
    pos = positions(latest.satellites, now, track_minutes, step_s)
    response.headers["Cache-Control"] = "public, max-age=5"
    return PositionsOut(
        at=now,
        track_minutes=track_minutes,
        satellites=[
            SatellitePositionOut(**asdict(p), tle_epoch=latest.epochs[p.satellite_id]) for p in pos
        ],
    )


@router.delete("/constellations/{ref}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_constellation(ref: str, session: SessionDep) -> Response:
    c = await _require(session, ref)
    await session.delete(c)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/celestrak/search", response_model=CelesTrakSearchOut)
async def search_celestrak(
    client: CelesTrakDep,
    name: Annotated[str, Query(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9 ()_.\-]+$")],
) -> CelesTrakSearchOut:
    """Search CelesTrak by satellite name (substring), e.g. `SATELIOT`. Cached for 2 h."""
    try:
        result = await client.search_by_name(name)
    except CelesTrakRateLimitedError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except CelesTrakError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    now = datetime.now(UTC)
    return CelesTrakSearchOut(
        query=name.upper(),
        from_cache=result.from_cache,
        results=[
            CelesTrakCandidate(
                norad_id=r.norad_id, name=r.name, epoch=r.epoch, tle_age_days=r.age_days(now)
            )
            for r in result.records
        ],
    )


@router.post("/constellations/{ref}/satellites", response_model=ImportResult)
async def add_celestrak_satellites(
    ref: str, body: AddSatellitesIn, session: SessionDep, client: CelesTrakDep
) -> ImportResult:
    """Add satellites by NORAD catalogue number, fetching their current TLE from CelesTrak."""
    c = await _require(session, ref)
    existing = await _existing_norad_ids(session, c)
    result = ImportResult(satellites_added=0, tles_added=0, tles_unchanged=0)
    for norad_id in dict.fromkeys(body.norad_ids):
        try:
            rec = await client.fetch_by_catnr(norad_id)
        except CelesTrakRateLimitedError:
            result.rate_limited = True
            break
        except CelesTrakError as exc:
            result.failed[norad_id] = str(exc)
            continue
        if rec is None:
            result.not_found.append(norad_id)
            continue
        sat = await upsert_satellite(session, c, rec, TleSource.CELESTRAK)
        if rec.norad_id not in existing:
            result.satellites_added += 1
            existing.add(rec.norad_id)
        if await add_tle(session, sat, rec, TleSource.CELESTRAK):
            result.tles_added += 1
        else:
            result.tles_unchanged += 1
    await session.commit()
    return result


@router.post("/constellations/{ref}/tles", response_model=ImportResult)
async def upload_tles(ref: str, body: TleUploadIn, session: SessionDep) -> ImportResult:
    """Upload TLE text (custom or test satellites). Marks the constellation as custom."""
    c = await _require(session, ref)
    try:
        records = parse_tle_text(body.text)
    except TleError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"invalid TLE: {exc}") from exc
    if not records:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "no TLE records found")
    existing = await _existing_norad_ids(session, c)
    result = ImportResult(satellites_added=0, tles_added=0, tles_unchanged=0)
    for rec in records:
        sat = await upsert_satellite(session, c, rec, TleSource.UPLOAD)
        if rec.norad_id not in existing:
            result.satellites_added += 1
            existing.add(rec.norad_id)
        if await add_tle(session, sat, rec, TleSource.UPLOAD):
            result.tles_added += 1
        else:
            result.tles_unchanged += 1
    c.is_custom = True
    await session.commit()
    return result


@router.post("/constellations/{ref}/refresh", response_model=ImportResult)
async def refresh_constellation(
    ref: str, session: SessionDep, client: CelesTrakDep
) -> ImportResult:
    """Fetch new TLEs now for this constellation's CelesTrak satellites (cached 2 h)."""
    c = await _require(session, ref)
    await session.refresh(c, ["satellites"])
    summary = await refresh_satellites(session, client, [s for s in c.satellites if s.active])
    return ImportResult(
        satellites_added=0,
        tles_added=summary.new_tles,
        tles_unchanged=summary.unchanged,
        not_found=summary.not_found,
        failed=summary.failed,
        rate_limited=summary.rate_limited,
    )


@router.get("/satellites/{satellite_id}/tles", response_model=list[TleOut])
async def tle_history(
    satellite_id: uuid.UUID,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[TleOut]:
    """TLE history for one satellite, newest first."""
    if await session.get(Satellite, satellite_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "satellite not found")
    rows = (
        await session.execute(
            select(Tle)
            .where(Tle.satellite_id == satellite_id)
            .order_by(Tle.epoch.desc())
            .limit(limit)
        )
    ).scalars()
    return [TleOut.model_validate(t) for t in rows]


@router.delete("/satellites/{satellite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_satellite(satellite_id: uuid.UUID, session: SessionDep) -> Response:
    sat = await session.get(Satellite, satellite_id)
    if sat is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "satellite not found")
    await session.delete(sat)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
