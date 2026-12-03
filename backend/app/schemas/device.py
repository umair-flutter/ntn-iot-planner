"""Device and ingest schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Value = bool | int | float | None


class DeviceBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    external_id: str | None = Field(None, max_length=120)
    description: str | None = Field(None, max_length=2000)
    payload_schema_id: uuid.UUID | None = None
    constellation_id: uuid.UUID | None = None
    modem_profile_id: uuid.UUID | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    altitude_m: float = Field(0.0, ge=-500, le=10000)
    reporting_interval_s: int = Field(3600, ge=60, le=7 * 86400)
    battery_capacity_mah: float | None = Field(None, gt=0, le=1_000_000)
    is_simulated: bool = False

    @model_validator(mode="after")
    def _both_coordinates(self) -> DeviceBase:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("give both latitude and longitude, or neither")
        return self


class DeviceIn(DeviceBase):
    pass


class DeviceUpdate(BaseModel):
    """PATCH: only the fields sent are changed."""

    name: str | None = Field(None, min_length=1, max_length=120)
    external_id: str | None = Field(None, max_length=120)
    description: str | None = Field(None, max_length=2000)
    payload_schema_id: uuid.UUID | None = None
    constellation_id: uuid.UUID | None = None
    modem_profile_id: uuid.UUID | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    altitude_m: float | None = Field(None, ge=-500, le=10000)
    reporting_interval_s: int | None = Field(None, ge=60, le=7 * 86400)
    battery_capacity_mah: float | None = Field(None, gt=0, le=1_000_000)
    is_simulated: bool | None = None


class DeviceOut(DeviceBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID
    api_key_prefix: str
    last_measured_at: datetime | None
    last_received_at: datetime | None
    created_at: datetime
    updated_at: datetime
    mqtt_topic: str


class DeviceKeyOut(BaseModel):
    """The API key is shown only here, once. Store it on the device."""

    device: DeviceOut
    api_key: str
    mqtt_username: str
    mqtt_provisioned: bool


class ReadingIn(BaseModel):
    measured_at: AwareDatetime = Field(description="When the device sampled it (UTC)")
    values: dict[str, Value] | None = Field(None, description="Decoded values")
    payload_base64: str | None = Field(
        None, max_length=8192, description="Packed bytes for the device's payload schema"
    )
    payload_hex: str | None = Field(None, max_length=8192)

    @model_validator(mode="after")
    def _one(self) -> ReadingIn:
        given = sum(x is not None for x in (self.values, self.payload_base64, self.payload_hex))
        if given != 1:
            raise ValueError("give exactly one of values, payload_base64 or payload_hex")
        return self


class IngestBatchIn(BaseModel):
    readings: list[ReadingIn] = Field(min_length=1, max_length=500)


class IngestOut(BaseModel):
    accepted: int
    duplicates: int
    received_at: datetime


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    measured_at: datetime
    received_at: datetime
    delay_s: float
    values: dict[str, Any]
    source: str
