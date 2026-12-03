"""API schemas for constellations, satellites, TLEs, ground stations and passes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Latitude = Annotated[float, Field(ge=-90, le=90, description="Degrees, WGS84")]
Longitude = Annotated[float, Field(ge=-180, le=180, description="Degrees, WGS84")]
AltitudeM = Annotated[float, Field(ge=-500, le=10_000, description="Metres above ellipsoid")]
Elevation = Annotated[float, Field(ge=0, lt=90, description="Degrees above horizon")]


# ---------- constellations / satellites / TLEs ----------


class ConstellationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9-]{1,63}$")
    description: str | None = Field(default=None, max_length=2000)


class TleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    epoch: datetime
    line1: str
    line2: str
    source: str
    fetched_at: datetime


class SatelliteOut(BaseModel):
    id: uuid.UUID
    norad_id: int
    name: str
    source: str
    active: bool
    latest_tle_epoch: datetime | None
    tle_age_days: float | None
    tle_stale: bool = Field(description="True when the latest TLE is older than the threshold")


class ConstellationOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str | None
    is_custom: bool
    satellite_count: int
    stale_tle_count: int
    oldest_tle_age_days: float | None


class ConstellationDetail(ConstellationOut):
    satellites: list[SatelliteOut]
    stale_after_days: float


class SatellitePositionOut(BaseModel):
    satellite_id: str
    name: str
    norad_id: int
    latitude: float
    longitude: float
    altitude_km: float
    tle_epoch: datetime
    track: list[list[tuple[float, float]]] = Field(
        description="Ground track for the next minutes as (lon, lat) segments, split at "
        "the antimeridian"
    )


class PositionsOut(BaseModel):
    at: datetime
    track_minutes: float
    satellites: list[SatellitePositionOut]


class CelesTrakCandidate(BaseModel):
    norad_id: int
    name: str
    epoch: datetime
    tle_age_days: float


class CelesTrakSearchOut(BaseModel):
    query: str
    from_cache: bool
    results: list[CelesTrakCandidate]


class AddSatellitesIn(BaseModel):
    norad_ids: list[int] = Field(min_length=1, max_length=100)


class TleUploadIn(BaseModel):
    text: str = Field(
        min_length=130, max_length=500_000, description="2-line or 3-line TLE text, any count"
    )


class ImportResult(BaseModel):
    satellites_added: int
    tles_added: int
    tles_unchanged: int
    not_found: list[int] = []
    failed: dict[int, str] = {}
    rate_limited: bool = False


# ---------- ground stations ----------


class GroundStationIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    latitude: Latitude
    longitude: Longitude
    altitude_m: AltitudeM = 0.0
    min_elevation_deg: Elevation = 10.0
    notes: str | None = Field(default=None, max_length=2000)


class GroundStationPatch(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    altitude_m: AltitudeM | None = None
    min_elevation_deg: Elevation | None = None
    notes: str | None = Field(default=None, max_length=2000)


class GroundStationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    altitude_m: float
    min_elevation_deg: float
    is_example: bool
    notes: str | None


# ---------- passes ----------


class PassOut(BaseModel):
    satellite_id: str
    satellite_name: str
    norad_id: int
    aos: datetime
    los: datetime
    tca: datetime
    duration_s: float
    max_elevation_deg: float
    aos_azimuth_deg: float
    los_azimuth_deg: float
    truncated_start: bool
    truncated_end: bool


class TleWarning(BaseModel):
    satellite_id: str
    satellite_name: str
    epoch: datetime
    age_days: float


class Location(BaseModel):
    latitude: float
    longitude: float
    altitude_m: float


class PassesOut(BaseModel):
    constellation_id: uuid.UUID
    constellation_name: str
    location: Location
    start: datetime
    end: datetime
    min_elevation_deg: float
    passes: list[PassOut]
    next_pass: PassOut | None = Field(description="First pass whose LOS is after `now`")
    seconds_to_next_aos: float | None = Field(
        description="0 if a pass is in progress now; null if no pass in the window"
    )
    tle_warnings: list[TleWarning]
    satellites_without_tle: list[str]
    prediction_errors: dict[str, str]
    tle_version: str
    cached: bool
    computed_at: datetime
