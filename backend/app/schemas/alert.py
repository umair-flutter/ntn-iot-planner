from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.models.alert import AlertKind

Operator = Literal[">", ">=", "<", "<="]


class AlertRuleBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    device_id: uuid.UUID | None = Field(None, description="None = every device")
    field: str | None = Field(None, max_length=64, description="Value name (threshold, battery)")
    operator: Operator | None = None
    threshold: float | None = Field(
        None,
        description="threshold/battery_low: the limit; no_data: seconds without data "
        "(default reporting interval + 12 h); delay: factor of the modelled p90 (default 1.5)",
    )
    email_to: list[EmailStr] = Field(default_factory=list, max_length=10)
    webhook_url: str | None = Field(None, max_length=500)
    enabled: bool = True


class AlertRuleIn(AlertRuleBase):
    kind: AlertKind

    @model_validator(mode="after")
    def _by_kind(self) -> Self:
        if self.kind is AlertKind.THRESHOLD and (
            not self.field or self.operator is None or self.threshold is None
        ):
            raise ValueError("a threshold rule needs field, operator and threshold")
        if self.kind is AlertKind.BATTERY_LOW and self.threshold is None:
            raise ValueError("a battery rule needs a threshold")
        if self.kind is AlertKind.NO_DATA and self.threshold is not None and self.threshold < 60:
            raise ValueError("no-data threshold is in seconds and must be at least 60")
        if self.kind is AlertKind.DELAY and self.threshold is not None and self.threshold < 1:
            raise ValueError("delay factor must be at least 1")
        return self


class AlertRuleOut(AlertRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    organisation_id: uuid.UUID
    email_to: list[str]
    webhook_secret: str | None = Field(
        None, description="HMAC key for X-NTN-Signature (engineers and owners only)"
    )
    created_at: datetime

    @model_validator(mode="after")
    def _by_kind(self) -> Self:  # stored rules are already valid
        return self


class AlertTestOut(BaseModel):
    errors: list[str]


class AlertEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    rule_id: uuid.UUID
    rule_name: str
    device_id: uuid.UUID
    device_name: str
    device_simulated: bool
    started_at: datetime
    resolved_at: datetime | None
    message: str
    value: float | None
    notified: list[str]
    last_error: str | None


class EvaluateOut(BaseModel):
    rules: int
    checks: int
    opened: int
    resolved: int
    errors: list[str]
