"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache, get_cache
from app.core.config import Settings, get_settings
from app.db.session import get_session
from app.services.orbit.celestrak import CelesTrakClient

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CacheDep = Annotated[Cache, Depends(get_cache)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_celestrak_client(cache: CacheDep, settings: SettingsDep) -> CelesTrakClient:
    return CelesTrakClient(
        cache,
        settings.celestrak_base_url,
        min_interval_s=settings.celestrak_min_interval_minutes * 60,
        backoff_s=settings.celestrak_backoff_minutes * 60,
    )


CelesTrakDep = Annotated[CelesTrakClient, Depends(get_celestrak_client)]
