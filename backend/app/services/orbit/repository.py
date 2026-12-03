"""Database operations for constellations, satellites and TLE history."""

from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Constellation, Satellite, Tle, TleSource
from app.services.orbit.passes import SatelliteElements
from app.services.orbit.tle import ParsedTle


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:64] or "constellation"


async def get_constellation(session: AsyncSession, ref: str) -> Constellation | None:
    """Look a constellation up by UUID or slug."""
    try:
        return await session.get(Constellation, uuid.UUID(ref))
    except ValueError:
        return (
            await session.execute(select(Constellation).where(Constellation.slug == ref))
        ).scalar_one_or_none()


async def upsert_satellite(
    session: AsyncSession, constellation: Constellation, rec: ParsedTle, source: TleSource
) -> Satellite:
    sat = (
        await session.execute(
            select(Satellite).where(
                Satellite.constellation_id == constellation.id,
                Satellite.norad_id == rec.norad_id,
            )
        )
    ).scalar_one_or_none()
    if sat is None:
        sat = Satellite(
            constellation_id=constellation.id, norad_id=rec.norad_id, name=rec.name, source=source
        )
        session.add(sat)
        await session.flush()
    return sat


async def add_tle(
    session: AsyncSession, satellite: Satellite, rec: ParsedTle, source: TleSource
) -> bool:
    """Store a TLE unless one with the same epoch exists. Returns True if inserted."""
    stmt = (
        pg_insert(Tle)
        .values(
            id=uuid.uuid4(),
            satellite_id=satellite.id,
            epoch=rec.epoch,
            line1=rec.line1,
            line2=rec.line2,
            source=source,
        )
        .on_conflict_do_nothing(index_elements=["satellite_id", "epoch"])
        .returning(Tle.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none() is not None


def _latest_tles_query(constellation_id: uuid.UUID) -> Select[Satellite, Tle]:
    return (
        select(Satellite, Tle)
        .join(Tle, Tle.satellite_id == Satellite.id)
        .where(Satellite.constellation_id == constellation_id, Satellite.active.is_(True))
        .ext(distinct_on(Satellite.id))
        .order_by(Satellite.id, Tle.epoch.desc())
    )


@dataclass(frozen=True)
class LatestElements:
    satellites: list[SatelliteElements]
    epochs: dict[str, datetime]  # satellite_id -> TLE epoch
    without_tle: list[str]  # names of active satellites that have no TLE yet
    version: str  # changes whenever any satellite's latest TLE changes


async def latest_elements(session: AsyncSession, constellation: Constellation) -> LatestElements:
    rows = (await session.execute(_latest_tles_query(constellation.id))).all()
    sats: list[SatelliteElements] = []
    epochs: dict[str, datetime] = {}
    digest = hashlib.sha256()
    for sat, tle in sorted(rows, key=lambda r: r[0].norad_id):
        sid = str(sat.id)
        sats.append(SatelliteElements(sid, sat.name, sat.norad_id, tle.line1, tle.line2))
        epochs[sid] = tle.epoch
        digest.update(f"{sid}:{tle.id};".encode())

    with_tle = {s.satellite_id for s in sats}
    all_active = (
        await session.execute(
            select(Satellite.id, Satellite.name).where(
                Satellite.constellation_id == constellation.id, Satellite.active.is_(True)
            )
        )
    ).all()
    without = sorted(name for sid, name in all_active if str(sid) not in with_tle)
    return LatestElements(
        satellites=sats, epochs=epochs, without_tle=without, version=digest.hexdigest()[:16]
    )


async def latest_epoch_by_satellite(
    session: AsyncSession, constellation_id: uuid.UUID
) -> dict[uuid.UUID, datetime]:
    rows = (await session.execute(_latest_tles_query(constellation_id))).all()
    return {sat.id: tle.epoch for sat, tle in rows}
