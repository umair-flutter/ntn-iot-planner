"""Size comparison and layout for the payload designer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.services.payload.schema import (
    FieldType,
    PayloadError,
    PayloadSchema,
    cbor_size,
    encode,
    json_size,
    quantise,
)


@dataclass(frozen=True)
class LayoutRow:
    name: str
    type: str
    offset: int
    size: int
    physical_min: float | None
    physical_max: float | None
    resolution: float | None


@dataclass
class Analysis:
    packed_bytes: int
    json_bytes: int
    cbor_bytes: int
    layout: list[LayoutRow]
    sample: dict[str, Any]
    packed_hex: str
    max_payload_bytes: int | None
    warnings: list[str] = field(default_factory=list)


def analyze(
    schema: PayloadSchema,
    values: dict[str, Any] | None = None,
    max_payload_bytes: int | None = None,
) -> Analysis:
    """Encode a sample message three ways and compare sizes.

    ``values`` are physical values; missing ones use each field's example. The JSON and
    CBOR sizes use the values the receiver would see after fixed-point quantisation, so all
    three formats carry the same information.
    """
    raw_values = {**schema.example_values(), **(values or {})}
    unknown = set(raw_values) - {f.name for f in schema.fields}
    if unknown:
        raise PayloadError(f"unknown field(s): {', '.join(sorted(unknown))}")

    warnings: list[str] = []
    sample: dict[str, Any] = {}
    for f in schema.fields:
        v = raw_values[f.name]
        if f.type is FieldType.BOOL:
            sample[f.name] = bool(v)
        elif f.type is FieldType.F32:
            sample[f.name] = float(v)
        else:
            q = quantise(f, float(v))
            if abs(q - float(v)) > 1e-9:
                warnings.append(f"{f.name}: {v} is sent as {q} (resolution {f.scale}).")
            sample[f.name] = q if f.scaled else int(q)

    packed = encode(schema, sample)
    sizes = {
        "Packed binary": len(packed),
        "CBOR": cbor_size(sample),
        "JSON": json_size(sample),
    }
    if max_payload_bytes is not None:
        for fmt, n in sizes.items():
            if n > max_payload_bytes:
                warnings.append(
                    f"{fmt} is {n} bytes, over your limit of {max_payload_bytes} bytes."
                )

    layout = []
    for f, off in schema.layout():
        rng = f.physical_range()
        layout.append(
            LayoutRow(
                name=f.name,
                type=f.type.value,
                offset=off,
                size=f.size,
                physical_min=rng[0] if rng else None,
                physical_max=rng[1] if rng else None,
                resolution=f.scale if rng else None,
            )
        )
    return Analysis(
        packed_bytes=sizes["Packed binary"],
        json_bytes=sizes["JSON"],
        cbor_bytes=sizes["CBOR"],
        layout=layout,
        sample=sample,
        packed_hex=packed.hex(),
        max_payload_bytes=max_payload_bytes,
        warnings=warnings,
    )
