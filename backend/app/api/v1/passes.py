from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.schemas.orbit import PassesOut
from app.services.orbit.pass_service import passes_for_location
from app.services.orbit.repository import get_constellation

router = APIRouter(tags=["passes"])


@router.get("/passes", response_model=PassesOut)
async def get_passes(
    session: SessionDep,
    cache: CacheDep,
    settings: SettingsDep,
    lat: Annotated[float, Query(ge=-90, le=90, description="Latitude, degrees")],
    lon: Annotated[float, Query(ge=-180, le=180, description="Longitude, degrees")],
    constellation: Annotated[str, Query(description="Constellation slug or id")],
    alt: Annotated[float, Query(ge=-500, le=10_000, description="Altitude, metres")] = 0.0,
    days: Annotated[float, Query(gt=0, le=14, description="Prediction window, days")] = 1.0,
    min_el: Annotated[float, Query(ge=0, lt=90, description="Minimum elevation, deg")] = 15.0,
) -> PassesOut:
    """Satellite passes over a location from now for `days` days (max 7 by default)."""
    if days > settings.pass_max_days:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"days must be <= {settings.pass_max_days}"
        )
    c = await get_constellation(session, constellation)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "constellation not found")
    return await passes_for_location(
        session,
        cache,
        settings,
        c,
        latitude=lat,
        longitude=lon,
        altitude_m=alt,
        days=days,
        min_elevation_deg=min_el,
    )
