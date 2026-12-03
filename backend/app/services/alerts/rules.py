"""Alert conditions as pure functions, so they can be tested without a database.

Every rule kind looks at a snapshot of one device (`DeviceSnapshot`) and returns a
`Finding`: firing or not, with a human-readable message. `None` means the rule cannot be
judged right now (e.g. the field is missing), which leaves any open alert unchanged.
"""

from __future__ import annotations

import operator
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from app.models.alert import AlertKind

GAP_ALLOWANCE_S = 12 * 3600  # same allowance as the dashboard's freshness badge
DEFAULT_DELAY_FACTOR = 1.5
DEFAULT_BATTERY_FIELD = "battery_mv"
MIN_DELAY_SAMPLES = 3

OPERATORS: dict[str, Callable[[float, float], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
}


@dataclass(frozen=True)
class RuleSpec:
    kind: AlertKind
    field: str | None = None
    operator: str | None = None
    threshold: float | None = None


@dataclass(frozen=True)
class DeviceSnapshot:
    name: str
    reporting_interval_s: int
    created_at: datetime
    last_received_at: datetime | None
    latest_values: dict[str, object] | None = None
    recent_delays_s: list[float] = field(default_factory=list)  # received in the last 24 h
    predicted_p90_s: float | None = None  # modelled store-and-forward p90 for this device


@dataclass(frozen=True)
class Finding:
    firing: bool
    message: str
    value: float | None = None


def _fmt_duration(s: float) -> str:
    if s < 3600:
        return f"{s / 60:.0f} min"
    if s < 2 * 86400:
        return f"{s / 3600:.1f} h"
    return f"{s / 86400:.1f} d"


def _number(values: dict[str, object] | None, name: str) -> float | None:
    if not values or name not in values:
        return None
    v = values[name]
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    return float(v)


def default_no_data_s(interval_s: int) -> float:
    return interval_s + GAP_ALLOWANCE_S


def evaluate(rule: RuleSpec, d: DeviceSnapshot, now: datetime) -> Finding | None:
    match rule.kind:
        case AlertKind.THRESHOLD | AlertKind.BATTERY_LOW:
            battery = rule.kind is AlertKind.BATTERY_LOW
            name = rule.field or (DEFAULT_BATTERY_FIELD if battery else "")
            op = rule.operator or ("<" if battery else None)
            if op not in OPERATORS or rule.threshold is None:
                return None
            v = _number(d.latest_values, name)
            if v is None:
                return None
            firing = OPERATORS[op](v, rule.threshold)
            what = "battery" if battery else "value"
            return Finding(
                firing,
                f"{d.name}: {what} {name} = {v:g} ({op} {rule.threshold:g} "
                f"{'is' if firing else 'is not'} met)",
                v,
            )
        case AlertKind.NO_DATA:
            limit = rule.threshold or default_no_data_s(d.reporting_interval_s)
            since = d.last_received_at or d.created_at
            age = (now - since).total_seconds()
            firing = age > limit
            last = (
                "never received data"
                if d.last_received_at is None
                else (f"last data {_fmt_duration(age)} ago")
            )
            return Finding(firing, f"{d.name}: {last} (limit {_fmt_duration(limit)})", age)
        case AlertKind.DELAY:
            if d.predicted_p90_s is None or len(d.recent_delays_s) < MIN_DELAY_SAMPLES:
                return None
            factor = rule.threshold or DEFAULT_DELAY_FACTOR
            median = statistics.median(d.recent_delays_s)
            limit = factor * d.predicted_p90_s
            firing = median > limit
            return Finding(
                firing,
                f"{d.name}: median delivery delay {_fmt_duration(median)} over the last 24 h "
                f"vs {_fmt_duration(d.predicted_p90_s)} modelled p90 (limit {factor:g}x)",
                median,
            )
    return None
