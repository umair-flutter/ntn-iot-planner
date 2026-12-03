"""TLE refresh: fetch new element sets for CelesTrak-sourced satellites and keep history."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Constellation, Satellite, TleSource
from app.services.orbit.celestrak import CelesTrakClient, CelesTrakError, CelesTrakRateLimitedError
from app.services.orbit.repository import add_tle

logger = logging.getLogger(__name__)


@dataclass
class RefreshSummary:
    checked: int = 0
    new_tles: int = 0
    unchanged: int = 0
    not_found: list[int] = field(default_factory=list)
    failed: dict[int, str] = field(default_factory=dict)
    rate_limited: bool = False


async def refresh_satellites(
    session: AsyncSession,
    client: CelesTrakClient,
    satellites: list[Satellite],
    *,
    pause_s: float = 1.0,
) -> RefreshSummary:
    """Fetch the latest TLE for each satellite (one CATNR request each, cached).

    Stops early if CelesTrak rate-limits us. Commits once at the end.
    """
    summary = RefreshSummary()
    for i, sat in enumerate(satellites):
        if sat.source != TleSource.CELESTRAK:
            continue
        summary.checked += 1
        try:
            rec = await client.fetch_by_catnr(sat.norad_id)
        except CelesTrakRateLimitedError:
            summary.rate_limited = True
            logger.warning("CelesTrak rate limit hit; stopping refresh")
            break
        except CelesTrakError as exc:
            summary.failed[sat.norad_id] = str(exc)
            continue
        if rec is None:
            summary.not_found.append(sat.norad_id)
            continue
        if await add_tle(session, sat, rec, TleSource.CELESTRAK):
            summary.new_tles += 1
        else:
            summary.unchanged += 1
        if pause_s and i < len(satellites) - 1:
            await asyncio.sleep(pause_s)  # be gentle with CelesTrak
    await session.commit()
    return summary


async def refresh_all(session: AsyncSession, client: CelesTrakClient) -> RefreshSummary:
    sats = list(
        (
            await session.execute(
                select(Satellite)
                .join(Constellation)
                .where(Satellite.active.is_(True), Satellite.source == TleSource.CELESTRAK)
                .order_by(Satellite.norad_id)
            )
        ).scalars()
    )
    # The same NORAD ID can appear in several constellations; fetch it once.
    seen: set[int] = set()
    unique: list[Satellite] = []
    duplicates: list[Satellite] = []
    for s in sats:
        (duplicates if s.norad_id in seen else unique).append(s)
        seen.add(s.norad_id)
    summary = await refresh_satellites(session, client, unique)
    if duplicates and not summary.rate_limited:
        # Served from the client cache: no extra network requests.
        extra = await refresh_satellites(session, client, duplicates, pause_s=0)
        summary.new_tles += extra.new_tles
        summary.unchanged += extra.unchanged
    return summary
