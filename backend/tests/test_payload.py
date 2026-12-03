"""Payload schema, reference encoder/decoder, CBOR/JSON sizes and analysis."""

from __future__ import annotations

import struct

import pytest
from pydantic import ValidationError

from app.services.payload.analysis import analyze
from app.services.payload.schema import (
    PayloadError,
    PayloadSchema,
    cbor_encode,
    decode,
    encode,
    json_size,
)

SENSOR = {
    "name": "soil_sensor",
    "version": 3,
    "version_byte": True,
    "fields": [
        {"name": "temperature", "type": "i16", "scale": 0.01, "unit": "°C"},
        {"name": "moisture", "type": "u8", "scale": 0.5, "unit": "%"},
        {"name": "battery_mv", "type": "u16", "unit": "mV"},
        {"name": "pressure", "type": "f32", "unit": "hPa"},
        {"name": "door_open", "type": "bool"},
        {"name": "counter", "type": "u32"},
        {"name": "rssi", "type": "i8", "unit": "dBm"},
        {"name": "lat", "type": "i32", "scale": 1e-7, "unit": "deg"},
    ],
}


def schema(d: dict | None = None) -> PayloadSchema:  # type: ignore[type-arg]
    return PayloadSchema.model_validate(d or SENSOR)


class TestValidation:
    @pytest.mark.parametrize("name", ["Temp", "1abc", "a-b", "x" * 33, "", "int", "class"])
    def test_rejects_bad_field_names(self, name: str) -> None:
        with pytest.raises(ValidationError):
            schema({"name": "s", "fields": [{"name": name, "type": "u8"}]})

    def test_rejects_duplicate_names(self) -> None:
        with pytest.raises(ValidationError, match="duplicate"):
            schema({"name": "s", "fields": [{"name": "a", "type": "u8"}] * 2})

    def test_scale_only_for_integers(self) -> None:
        with pytest.raises(ValidationError, match="integer types only"):
            schema({"name": "s", "fields": [{"name": "a", "type": "f32", "scale": 2}]})

    def test_version_name_clash_with_version_byte(self) -> None:
        with pytest.raises(ValidationError, match="version byte"):
            schema(
                {"name": "s", "version_byte": True, "fields": [{"name": "version", "type": "u8"}]}
            )

    def test_needs_fields(self) -> None:
        with pytest.raises(ValidationError):
            schema({"name": "s", "fields": []})


class TestReferenceCodec:
    def test_size_and_layout(self) -> None:
        s = schema()
        assert s.packed_size == 1 + 2 + 1 + 2 + 4 + 1 + 4 + 1 + 4
        offsets = [off for _, off in s.layout()]
        assert offsets == [1, 3, 4, 6, 10, 11, 15, 16]

    def test_known_bytes_little_endian(self) -> None:
        s = schema(
            {"name": "s", "fields": [{"name": "a", "type": "u16"}, {"name": "b", "type": "i16"}]}
        )
        assert encode(s, {"a": 0x1234, "b": -2}) == bytes([0x34, 0x12, 0xFE, 0xFF])

    def test_round_trip_with_scaling(self) -> None:
        s = schema()
        values = {
            "temperature": -12.34,
            "moisture": 37.5,
            "battery_mv": 3600,
            "pressure": 1013.25,
            "door_open": True,
            "counter": 4_000_000_000,
            "rssi": -117,
            "lat": 41.3901234,
        }
        data = encode(s, values)
        assert data[0] == 3  # version byte
        assert decode(s, data) == pytest.approx(values)

    def test_out_of_range_is_an_error(self) -> None:
        s = schema({"name": "s", "fields": [{"name": "t", "type": "i8", "scale": 0.5}]})
        assert decode(s, encode(s, {"t": 63.5})) == {"t": 63.5}
        with pytest.raises(PayloadError, match="outside"):
            encode(s, {"t": 64})

    def test_missing_and_wrong_types(self) -> None:
        s = schema({"name": "s", "fields": [{"name": "a", "type": "u8"}]})
        with pytest.raises(PayloadError, match="missing"):
            encode(s, {})
        with pytest.raises(PayloadError, match="number"):
            encode(s, {"a": "5"})

    def test_decode_checks_length_and_version(self) -> None:
        s = schema()
        good = encode(s, s.example_values())
        with pytest.raises(PayloadError, match="expected"):
            decode(s, good[:-1])
        with pytest.raises(PayloadError, match="version"):
            decode(s, b"\x09" + good[1:])

    def test_examples_fit_their_fields(self) -> None:
        s = schema()
        decode(s, encode(s, s.example_values()))


class TestSizes:
    # RFC 8949 Appendix A test vectors.
    @pytest.mark.parametrize(
        ("value", "hex_"),
        [
            (0, "00"),
            (23, "17"),
            (24, "1818"),
            (100, "1864"),
            (1000, "1903e8"),
            (1000000, "1a000f4240"),
            (-1, "20"),
            (-1000, "3903e7"),
            (1.5, "f93e00"),
            (65504.5, "fa477fe080"),
            (1.1, "fb3ff199999999999a"),
            (3.4028234663852886e38, "fa7f7fffff"),
            (-4.1, "fbc010666666666666"),
            (True, "f5"),
            (False, "f4"),
            ("a", "6161"),
            ({"a": 1}, "a1616101"),
        ],
    )
    def test_cbor_vectors(self, value: object, hex_: str) -> None:
        assert cbor_encode(value).hex() == hex_

    def test_json_size_is_compact(self) -> None:
        assert json_size({"a": 1, "b": True}) == len('{"a":1,"b":true}')

    def test_packed_is_smallest(self) -> None:
        a = analyze(schema())
        assert a.packed_bytes == 20
        assert a.packed_bytes < a.cbor_bytes < a.json_bytes
        assert bytes.fromhex(a.packed_hex) == encode(schema(), a.sample)

    def test_limit_warning_only_when_configured(self) -> None:
        assert not [w for w in analyze(schema()).warnings if "limit" in w]
        a = analyze(schema(), max_payload_bytes=50)
        msgs = " ".join(a.warnings)
        assert "JSON is" in msgs and "over your limit of 50 bytes" in msgs
        assert "Packed binary" not in msgs

    def test_quantisation_warning(self) -> None:
        a = analyze(schema(), {"temperature": 21.234})
        assert a.sample["temperature"] == 21.23
        assert any("temperature: 21.234 is sent as 21.23" in w for w in a.warnings)

    def test_unknown_values_rejected(self) -> None:
        with pytest.raises(PayloadError, match="unknown"):
            analyze(schema(), {"nope": 1})

    def test_layout_ranges(self) -> None:
        rows = {r.name: r for r in analyze(schema()).layout}
        assert rows["moisture"].physical_max == 127.5
        assert rows["temperature"].physical_min == pytest.approx(-327.68)
        assert rows["pressure"].physical_min is None


def test_struct_format_matches_python_struct() -> None:
    s = schema()
    assert struct.calcsize(s.struct_format()) == s.packed_size
