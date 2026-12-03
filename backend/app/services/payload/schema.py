"""Payload schemas: a flat list of typed fields packed little-endian, byte-aligned.

The packed format is what the generated C encoder writes and what the HTTP/MQTT ingest
decodes. Optional fixed-point scaling stores a physical value as an integer:
``physical = raw * scale + offset``. Floats are IEEE-754 binary32.

The functions here are the reference implementation: generated decoders are tested
against them, and ingest uses them directly.
"""

from __future__ import annotations

import json
import math
import re
import struct
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, Field, field_validator, model_validator

C_KEYWORDS = frozenset(
    [
        "auto",
        "break",
        "case",
        "char",
        "const",
        "continue",
        "default",
        "do",
        "double",
        "else",
        "enum",
        "extern",
        "float",
        "for",
        "goto",
        "if",
        "inline",
        "int",
        "long",
        "register",
        "restrict",
        "return",
        "short",
        "signed",
        "sizeof",
        "static",
        "struct",
        "switch",
        "typedef",
        "union",
        "unsigned",
        "void",
        "volatile",
        "while",
        "bool",
        "true",
        "false",
        "_Bool",
        "NULL",
    ]
)
# Python / TypeScript names the generated code would shadow.
RESERVED = C_KEYWORDS | frozenset(
    [
        "and",
        "as",
        "assert",
        "async",
        "await",
        "class",
        "def",
        "del",
        "elif",
        "except",
        "finally",
        "from",
        "global",
        "import",
        "in",
        "is",
        "lambda",
        "nonlocal",
        "not",
        "or",
        "pass",
        "raise",
        "try",
        "with",
        "yield",
        "None",
        "True",
        "False",
        "data",
        "view",
        "offset",
        "buf",
        "len",
        "out",
        "self",
        "function",
        "let",
        "var",
        "new",
        "this",
        "delete",
        "typeof",
        "instanceof",
    ]
)
IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

MAX_FIELDS = 64


class FieldType(StrEnum):
    U8 = "u8"
    I8 = "i8"
    U16 = "u16"
    I16 = "i16"
    U32 = "u32"
    I32 = "i32"
    F32 = "f32"
    BOOL = "bool"


# struct format char, size in bytes, min raw, max raw
TYPE_INFO: dict[FieldType, tuple[str, int, int, int]] = {
    FieldType.U8: ("B", 1, 0, 2**8 - 1),
    FieldType.I8: ("b", 1, -(2**7), 2**7 - 1),
    FieldType.U16: ("H", 2, 0, 2**16 - 1),
    FieldType.I16: ("h", 2, -(2**15), 2**15 - 1),
    FieldType.U32: ("I", 4, 0, 2**32 - 1),
    FieldType.I32: ("i", 4, -(2**31), 2**31 - 1),
    FieldType.F32: ("f", 4, 0, 0),
    FieldType.BOOL: ("B", 1, 0, 1),
}

INTEGER_TYPES = frozenset(
    {FieldType.U8, FieldType.I8, FieldType.U16, FieldType.I16, FieldType.U32, FieldType.I32}
)


def _check_ident(v: str) -> str:
    if not IDENT_RE.match(v):
        raise ValueError(
            "use 1-32 characters: lower-case letters, digits and _, starting with a letter"
        )
    if v in RESERVED:
        raise ValueError(f"'{v}' is a reserved word in C, Python or TypeScript")
    return v


Identifier = Annotated[str, Field(min_length=1, max_length=32)]


class PayloadField(BaseModel):
    name: Identifier
    type: FieldType
    scale: float = Field(1.0, gt=0, description="Integer types: physical = raw * scale + offset")
    offset: float = 0.0
    unit: str | None = Field(None, max_length=16)
    description: str | None = Field(None, max_length=200)
    example: float | None = Field(None, description="Example physical value for size estimates")

    _check_name = field_validator("name")(_check_ident)

    @model_validator(mode="after")
    def _scaling_only_for_integers(self) -> PayloadField:
        if self.type not in INTEGER_TYPES and (self.scale != 1.0 or self.offset != 0.0):
            raise ValueError(f"{self.name}: scale and offset apply to integer types only")
        return self

    @property
    def size(self) -> int:
        return TYPE_INFO[self.type][1]

    @property
    def scaled(self) -> bool:
        return self.type in INTEGER_TYPES and (self.scale != 1.0 or self.offset != 0.0)

    def physical_range(self) -> tuple[float, float] | None:
        """Smallest and largest physical value the field can carry (None for f32/bool)."""
        if self.type not in INTEGER_TYPES:
            return None
        _, _, lo, hi = TYPE_INFO[self.type]
        return (lo * self.scale + self.offset, hi * self.scale + self.offset)

    def default_example(self) -> float | bool:
        if self.example is not None:
            return bool(self.example) if self.type is FieldType.BOOL else self.example
        if self.type is FieldType.BOOL:
            return True
        if self.type is FieldType.F32:
            return 21.5
        rng = self.physical_range()
        assert rng is not None
        # A value with as many digits as the type can hold: a realistic JSON size.
        raw = (TYPE_INFO[self.type][3] * 2) // 3
        return quantise(self, raw * self.scale + self.offset) if rng else 0


class PayloadSchema(BaseModel):
    name: Identifier
    description: str | None = Field(None, max_length=500)
    version: int = Field(1, ge=0, le=255)
    version_byte: bool = Field(
        False, description="Prefix every message with one byte holding the schema version"
    )
    fields: list[PayloadField] = Field(min_length=1, max_length=MAX_FIELDS)

    _check_name = field_validator("name")(_check_ident)

    @model_validator(mode="after")
    def _unique_names(self) -> PayloadSchema:
        seen: set[str] = set()
        for f in self.fields:
            if f.name in seen:
                raise ValueError(f"duplicate field name '{f.name}'")
            seen.add(f.name)
        if self.version_byte and "version" in seen:
            raise ValueError("'version' is used by the version byte; rename the field")
        return self

    @property
    def packed_size(self) -> int:
        return int(self.version_byte) + sum(f.size for f in self.fields)

    def layout(self) -> list[tuple[PayloadField, int]]:
        """(field, byte offset) pairs."""
        out = []
        pos = int(self.version_byte)
        for f in self.fields:
            out.append((f, pos))
            pos += f.size
        return out

    def struct_format(self) -> str:
        return (
            "<"
            + ("B" if self.version_byte else "")
            + "".join(TYPE_INFO[f.type][0] for f in self.fields)
        )

    def example_values(self) -> dict[str, float | bool]:
        return {f.name: f.default_example() for f in self.fields}


class PayloadError(ValueError):
    """A value or message does not fit the schema."""


def to_raw(f: PayloadField, value: float | bool) -> int | float:
    if f.type is FieldType.BOOL:
        return 1 if value else 0
    if f.type is FieldType.F32:
        return float(value)
    raw = round((float(value) - f.offset) / f.scale)
    _, _, lo, hi = TYPE_INFO[f.type]
    if not lo <= raw <= hi:
        rng = f.physical_range()
        raise PayloadError(f"{f.name}={value} is outside the field's range {rng}")
    return raw


def from_raw(f: PayloadField, raw: int | float) -> float | bool:
    if f.type is FieldType.BOOL:
        return bool(raw)
    if f.type is FieldType.F32:
        return float(raw)
    if not f.scaled:
        return int(raw)
    return round(raw * f.scale + f.offset, 10)


def quantise(f: PayloadField, value: float) -> float:
    """The value the receiver will see after scaling to an integer and back."""
    out = from_raw(f, to_raw(f, value))
    return float(out)


def encode(schema: PayloadSchema, values: dict[str, Any]) -> bytes:
    missing = [f.name for f in schema.fields if f.name not in values]
    if missing:
        raise PayloadError(f"missing value(s): {', '.join(missing)}")
    raws: list[int | float] = [schema.version] if schema.version_byte else []
    for f in schema.fields:
        v = values[f.name]
        if isinstance(v, bool) and f.type is not FieldType.BOOL:
            raise PayloadError(f"{f.name}: expected a number")
        if not isinstance(v, (int, float, bool)):
            raise PayloadError(f"{f.name}: expected a number")
        if isinstance(v, float) and not math.isfinite(v) and f.type is not FieldType.F32:
            raise PayloadError(f"{f.name}: value must be finite")
        raws.append(to_raw(f, v))
    return struct.pack(schema.struct_format(), *raws)


def decode(schema: PayloadSchema, data: bytes) -> dict[str, float | bool]:
    if len(data) != schema.packed_size:
        raise PayloadError(f"expected {schema.packed_size} bytes, got {len(data)}")
    raws = list(struct.unpack(schema.struct_format(), data))
    if schema.version_byte:
        version = raws.pop(0)
        if version != schema.version:
            raise PayloadError(f"schema version {version} does not match {schema.version}")
    return {f.name: from_raw(f, r) for f, r in zip(schema.fields, raws, strict=True)}


# ---------------------------------------------------------------------------- sizes


def json_size(values: dict[str, Any]) -> int:
    """Compact JSON, as a device would send it (no whitespace)."""
    return len(json.dumps(values, separators=(",", ":")).encode())


def _cbor_head(major: int, n: int) -> bytes:
    if n < 24:
        return bytes([major << 5 | n])
    for code, fmt in ((24, ">B"), (25, ">H"), (26, ">I"), (27, ">Q")):
        if n < 1 << (8 * struct.calcsize(fmt)):
            return bytes([major << 5 | code]) + struct.pack(fmt, n)
    raise ValueError("integer too large for CBOR")


def cbor_encode(value: Any) -> bytes:
    """Minimal CBOR (RFC 8949) for maps of text keys to numbers and booleans.

    Floats use the shortest form that is exact (half, single or double), as the
    deterministic encoding rules recommend; integral numbers are encoded as integers.
    """
    if value is True:
        return b"\xf5"
    if value is False:
        return b"\xf4"
    if isinstance(value, float) and value.is_integer() and abs(value) < 2**63:
        value = int(value)
    if isinstance(value, int):
        return _cbor_head(0, value) if value >= 0 else _cbor_head(1, -1 - value)
    if isinstance(value, float):
        for code, fmt in ((0xF9, ">e"), (0xFA, ">f")):
            try:
                packed = struct.pack(fmt, value)
            except OverflowError:
                continue
            if struct.unpack(fmt, packed)[0] == value or (
                math.isnan(value) and math.isnan(struct.unpack(fmt, packed)[0])
            ):
                return bytes([code]) + packed
        return b"\xfb" + struct.pack(">d", value)
    if isinstance(value, str):
        raw = value.encode()
        return _cbor_head(3, len(raw)) + raw
    if isinstance(value, dict):
        out = _cbor_head(5, len(value))
        for k, v in value.items():
            out += cbor_encode(k) + cbor_encode(v)
        return out
    raise TypeError(f"cannot CBOR-encode {type(value).__name__}")


def cbor_size(values: dict[str, Any]) -> int:
    return len(cbor_encode(values))
