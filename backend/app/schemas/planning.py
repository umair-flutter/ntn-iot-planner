"""Schemas for the delay model, modem profiles and power planning."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.orbit import AltitudeM, Elevation, Latitude, Longitude


class DelayOptionsIn(BaseModel):
    bundle: bool = Field(True, description="Send all queued readings in one session per pass")
    min_pass_duration_s: float = Field(60, ge=0, le=3600)
    session_s: float = Field(30, gt=0, le=600, description="One attach + transfer session")
    buffer_limit_messages: int | None = Field(
        None, ge=1, le=10_000_000, description="Per-satellite store limit; null = unlimited"
    )
    ground_latency_s: float = Field(0, ge=0, le=86400)


class PlanLocationIn(BaseModel):
    lat: Latitude
    lon: Longitude
    alt: AltitudeM = 0.0
    constellation: str = Field(min_length=1, max_length=64)
    days: float = Field(3.0, gt=0, le=7)
    min_el: Elevation = 15.0
    ground_station_ids: list[uuid.UUID] | None = Field(
        None, description="Ground stations to use; null = all"
    )
    start: datetime | None = Field(None, description="Window start (UTC); default now")


class DelayModelIn(PlanLocationIn):
    readings_per_day: float = Field(24, gt=0, le=1440)
    options: DelayOptionsIn = DelayOptionsIn()
    max_samples: int = Field(2000, ge=0, le=20000, description="Delay samples to return")


class DelayStatsOut(BaseModel):
    readings: int
    delivered: int
    undelivered: int
    median_delay_s: float | None
    p90_delay_s: float | None
    worst_delay_s: float | None
    mean_delay_s: float | None
    pct_within_1h: float
    pct_within_6h: float
    pct_within_24h: float
    longest_gap_s: float = Field(description="Longest time with no usable link")
    sessions: int
    sessions_per_day: float


class ContactOut(BaseModel):
    satellite_id: str
    satellite_name: str
    start: datetime
    end: datetime
    max_elevation_deg: float
    ground_station_id: str | None = None
    ground_station_name: str | None = None


class StationRef(BaseModel):
    id: uuid.UUID
    name: str
    is_example: bool


class DelayModelOut(BaseModel):
    start: datetime
    end: datetime
    horizon: datetime
    readings_per_day: float
    store_and_forward: DelayStatsOut
    bent_pipe: DelayStatsOut
    sf_delays_s: list[float] = Field(description="Sample of delivered S&F delays")
    bp_delays_s: list[float] = Field(description="Sample of delivered bent-pipe delays")
    device_passes: list[ContactOut]
    gs_contacts: list[ContactOut]
    ground_stations: list[StationRef]
    warnings: list[str]
    cached_geometry: bool


# ---------- modem profiles ----------


class ModemParamsIn(BaseModel):
    tx_current_ma: float = Field(ge=0, le=5000)
    rx_current_ma: float = Field(ge=0, le=5000)
    sleep_current_ua: float = Field(ge=0, le=100_000)
    attach_time_s: float = Field(ge=0, le=3600)
    session_time_s: float = Field(ge=0, le=3600)
    tx_duty: float = Field(0.3, ge=0, le=1)


class ModemProfileIn(ModemParamsIn):
    name: str = Field(min_length=2, max_length=120)
    notes: str | None = Field(None, max_length=2000)


class ModemProfileOut(ModemProfileIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_example: bool


# ---------- power plan ----------


class BatteryIn(BaseModel):
    capacity_mah: float = Field(gt=0, le=1_000_000)
    derating_pct: float = Field(20, ge=0, lt=100)
    sensor_charge_uah: float = Field(
        0, ge=0, le=1_000_000, description="Charge per reading (uAh). uAh = mJ / V / 3.6"
    )


DEFAULT_SWEEP_MIN: list[float] = [5, 10, 15, 30, 60, 120, 240, 360, 720, 1440]


class PowerPlanIn(BaseModel):
    battery: BatteryIn
    modem_profile_id: uuid.UUID | None = None
    modem: ModemParamsIn | None = None
    readings_per_day: float = Field(24, gt=0, le=1440)
    sessions_per_day: float | None = Field(
        None,
        ge=0,
        le=100_000,
        description="Manual override. If omitted, `location` is required and the delay "
        "model's real session count is used.",
    )
    location: PlanLocationIn | None = None
    options: DelayOptionsIn = DelayOptionsIn()
    sweep_interval_min: list[float] = Field(
        default_factory=lambda: list(DEFAULT_SWEEP_MIN), max_length=40
    )

    @model_validator(mode="after")
    def _check(self) -> PowerPlanIn:
        if (self.modem_profile_id is None) == (self.modem is None):
            raise ValueError("give exactly one of modem_profile_id or modem")
        if self.sessions_per_day is None and self.location is None:
            raise ValueError("give sessions_per_day or location")
        if any(m <= 0 or m > 7 * 1440 for m in self.sweep_interval_min):
            raise ValueError("sweep intervals must be in (0, 10080] minutes")
        return self


class PowerBudgetOut(BaseModel):
    sessions_per_day: float
    readings_per_day: float
    radio_mah_per_day: float
    sensor_mah_per_day: float
    sleep_mah_per_day: float
    total_mah_per_day: float
    usable_capacity_mah: float
    battery_life_days: float
    battery_life_years: float
    active_fraction: float


class SweepPoint(BaseModel):
    interval_min: float
    readings_per_day: float
    sessions_per_day: float
    battery_life_days: float
    median_delay_s: float | None = None
    p90_delay_s: float | None = None


class PowerPlanOut(BaseModel):
    modem_name: str
    modem_is_example: bool
    sessions_source: str = Field(description="'delay_model' or 'manual'")
    budget: PowerBudgetOut
    sweep: list[SweepPoint]
    warnings: list[str]
