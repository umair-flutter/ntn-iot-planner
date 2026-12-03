"""API schemas for the payload designer."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.services.payload.schema import PayloadSchema

Value = bool | int | float


class PayloadDesignIn(BaseModel):
    definition: PayloadSchema
    values: dict[str, Value] | None = Field(
        None, description="Physical values for the sample message; defaults to examples"
    )
    max_payload_bytes: int | None = Field(
        None,
        gt=0,
        le=65535,
        description="Warn when a format exceeds this size. Use your operator's documented "
        "limit; none is built in.",
    )


class LayoutRowOut(BaseModel):
    name: str
    type: str
    offset: int
    size: int
    physical_min: float | None
    physical_max: float | None
    resolution: float | None


class GeneratedFileOut(BaseModel):
    language: Literal["c", "python", "typescript"]
    filename: str
    code: str


class PayloadDesignOut(BaseModel):
    packed_bytes: int
    json_bytes: int
    cbor_bytes: int
    layout: list[LayoutRowOut]
    sample: dict[str, Value]
    packed_hex: str
    max_payload_bytes: int | None
    warnings: list[str]
    files: list[GeneratedFileOut]


class PayloadDecodeIn(BaseModel):
    definition: PayloadSchema
    payload_hex: str | None = Field(None, max_length=131070)
    payload_base64: str | None = Field(None, max_length=87384)

    @model_validator(mode="after")
    def _one_payload(self) -> PayloadDecodeIn:
        if (self.payload_hex is None) == (self.payload_base64 is None):
            raise ValueError("give exactly one of payload_hex or payload_base64")
        return self


class PayloadDecodeOut(BaseModel):
    values: dict[str, Value]
    size: int


class PayloadSchemaIn(BaseModel):
    definition: PayloadSchema


class PayloadSchemaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    version: int
    description: str | None
    definition: PayloadSchema
    is_example: bool
    packed_bytes: int
    created_at: datetime
    updated_at: datetime
