"""Plausible sensor values for simulated devices (smooth, deterministic per device)."""

from __future__ import annotations

import hashlib
import math
import uuid
from datetime import datetime
from typing import Any

from app.services.payload.schema import FieldType, PayloadSchema, quantise

KNOWN = {"temperature", "humidity", "battery_mv", "uptime_h", "door_open", "rssi"}


def _noise(seed: bytes, t: datetime, scale: float) -> float:
    h = hashlib.sha256(seed + t.isoformat().encode()).digest()
    return (int.from_bytes(h[:4], "big") / 2**32 - 0.5) * 2 * scale


def values_at(
    device_id: uuid.UUID,
    longitude: float,
    t: datetime,
    schema: PayloadSchema | None,
    first_seen: datetime,
) -> dict[str, Any]:
    """Values for every schema field (or a default set without a schema), quantised so
    they survive packing."""
    seed = device_id.bytes
    # Local solar hour drives a daily temperature cycle peaking mid-afternoon.
    solar_h = (t.hour + t.minute / 60 + longitude / 15) % 24
    base = 12 + (int.from_bytes(seed[:1], "big") % 10)
    temp = base + 6 * math.sin((solar_h - 9) / 24 * 2 * math.pi) + _noise(seed, t, 0.4)
    age_d = max(0.0, (t - first_seen).total_seconds() / 86400)
    raw: dict[str, Any] = {
        "temperature": round(temp, 2),
        "humidity": round(min(100.0, max(5.0, 75 - 2.2 * (temp - base) + _noise(seed, t, 2))), 1),
        "battery_mv": round(3650 - 0.9 * age_d + _noise(seed, t, 4)),
        "uptime_h": int(age_d * 24) % 65535,
        "door_open": _noise(seed, t, 1) > 0.85,
        "rssi": round(-118 + _noise(seed, t, 6)),
    }
    if schema is None:
        return {k: raw[k] for k in ("temperature", "humidity", "battery_mv")}
    out: dict[str, Any] = {}
    for f in schema.fields:
        if f.name in raw:
            v = raw[f.name]
        elif f.type is FieldType.BOOL:
            v = _noise(seed + f.name.encode(), t, 1) > 0.5
        else:
            v = f.default_example() if not isinstance(f.default_example(), bool) else 0
        if f.type is FieldType.BOOL:
            out[f.name] = bool(v)
            continue
        rng = f.physical_range()
        if rng:
            v = min(max(float(v), rng[0]), rng[1])
            v = quantise(f, v)
            out[f.name] = v if f.scaled else int(v)
        else:
            out[f.name] = float(v)
    return out
