"""Generated C, Python and TypeScript code against the reference codec.

Python always runs. TypeScript needs Node.js >= 22.18 (built-in type stripping) and C
needs a C compiler (cc/gcc/clang); those tests are skipped when the tool is missing. CI
has both.
"""

from __future__ import annotations

import importlib.util
import json
import random
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from app.services.codegen.generators import (
    generate_c,
    generate_python,
    generate_typescript,
)
from app.services.payload.schema import (
    TYPE_INFO,
    FieldType,
    PayloadSchema,
    decode,
)

SCHEMAS = [
    {
        "name": "all_types",
        "version": 7,
        "version_byte": True,
        "description": "Every field type */ with a nasty comment",
        "fields": [
            {"name": "a_u8", "type": "u8"},
            {"name": "a_i8", "type": "i8"},
            {"name": "a_u16", "type": "u16", "unit": "mV"},
            {"name": "a_i16", "type": "i16", "scale": 0.01, "offset": -40, "unit": "°C"},
            {"name": "a_u32", "type": "u32"},
            {"name": "a_i32", "type": "i32", "scale": 1e-7},
            {"name": "a_f32", "type": "f32", "description": "line\nbreak"},
            {"name": "a_bool", "type": "bool"},
        ],
    },
    {"name": "tiny", "fields": [{"name": "level", "type": "u8", "scale": 0.5}]},
]


def _schemas() -> list[PayloadSchema]:
    return [PayloadSchema.model_validate(s) for s in SCHEMAS]


def random_messages(schema: PayloadSchema, n: int, seed: int = 1) -> list[bytes]:
    """Random raw values, including each type's extremes."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        raws: list[int | float] = [schema.version] if schema.version_byte else []
        for f in schema.fields:
            _, _, lo, hi = TYPE_INFO[f.type]
            if f.type is FieldType.F32:
                v = struct.unpack("<f", struct.pack("<f", rng.uniform(-1e6, 1e6)))[0]
            elif f.type is FieldType.BOOL:
                v = rng.randint(0, 1)
            else:
                v = (lo, hi, rng.randint(lo, hi))[min(i, 2)]
            raws.append(v)
        out.append(struct.pack(schema.struct_format(), *raws))
    return out


@pytest.mark.parametrize("schema", _schemas(), ids=lambda s: s.name)
def test_python_round_trip(schema: PayloadSchema, tmp_path: Path) -> None:
    gen = generate_python(schema)
    path = tmp_path / gen.filename
    path.write_text(gen.code, encoding="utf-8")
    spec = importlib.util.spec_from_file_location(f"gen_{schema.name}", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.modules.pop(spec.name, None)
    assert schema.packed_size == mod.SIZE
    for data in random_messages(schema, 50):
        decoded = mod.decode(data)
        ref = decode(schema, data)
        assert {f.name: getattr(decoded, f.name) for f in schema.fields} == pytest.approx(ref)
        assert mod.encode(decoded) == data


@pytest.mark.parametrize("schema", _schemas(), ids=lambda s: s.name)
def test_generated_code_mentions_layout(schema: PayloadSchema) -> None:
    for gen in (generate_c(schema), generate_python(schema), generate_typescript(schema)):
        assert f"{schema.packed_size} bytes, little-endian" in gen.code
        assert "*/ with" not in gen.code  # user text cannot close a comment


def _node() -> str | None:
    node = shutil.which("node")
    if not node:
        return None
    ver = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    major, minor = (int(x) for x in ver.strip().lstrip("v").split(".")[:2])
    return node if (major, minor) >= (22, 18) else None


TS_DRIVER = """
import {{ readFileSync }} from 'node:fs';
import * as m from './{module}';
const msgs: string[] = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const out = msgs.map((h) => {{
  const bytes = Uint8Array.from(h.match(/../g)!.map((b) => parseInt(b, 16)));
  const v = m.decode{pascal}(bytes);
  const again = Buffer.from(m.encode{pascal}(v)).toString('hex');
  return {{ values: v, hex: again }};
}});
console.log(JSON.stringify(out));
"""


@pytest.mark.parametrize("schema", _schemas(), ids=lambda s: s.name)
def test_typescript_round_trip(schema: PayloadSchema, tmp_path: Path) -> None:
    node = _node()
    if node is None:
        pytest.skip("Node.js >= 22.18 not available")
    gen = generate_typescript(schema)
    (tmp_path / gen.filename).write_text(gen.code, encoding="utf-8")
    pascal = "".join(p.capitalize() for p in schema.name.split("_"))
    (tmp_path / "driver.ts").write_text(
        TS_DRIVER.format(module=gen.filename, pascal=pascal), encoding="utf-8"
    )
    msgs = random_messages(schema, 30)
    (tmp_path / "msgs.json").write_text(json.dumps([m.hex() for m in msgs]))
    res = subprocess.run(
        [node, "driver.ts", "msgs.json"], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert res.returncode == 0, res.stderr
    for data, row in zip(msgs, json.loads(res.stdout), strict=True):
        assert row["values"] == pytest.approx(decode(schema, data))
        assert row["hex"] == data.hex()


C_DRIVER = r"""
#include <stdio.h>
#include <stdlib.h>
#include "{header}"

int main(int argc, char **argv) {{
    for (int i = 1; i < argc; i++) {{
        uint8_t in[{size}], out[{size}];
        for (size_t j = 0; j < {size}; j++) {{
            unsigned v;
            sscanf(argv[i] + 2 * j, "%2x", &v);
            in[j] = (uint8_t)v;
        }}
        {t} p;
        if ({n}_payload_decode(in, {size}, &p) != 0) return 2;
        if ({n}_payload_decode(in, {size} - 1, &p) != -1) return 3;
        if ({n}_payload_encode(&p, out, {size} - 1) != 0) return 4;
        if ({n}_payload_encode(&p, out, sizeof out) != {size}) return 5;
        {prints}
        for (size_t j = 0; j < {size}; j++) printf("%02x", out[j]);
        printf("\n");
    }}
    return 0;
}}
"""

C_FMT = {
    FieldType.U8: ("%u", "unsigned"),
    FieldType.I8: ("%d", "int"),
    FieldType.U16: ("%u", "unsigned"),
    FieldType.I16: ("%d", "int"),
    FieldType.U32: ("%lu", "unsigned long"),
    FieldType.I32: ("%ld", "long"),
    FieldType.F32: ("%.9g", "double"),
    FieldType.BOOL: ("%u", "unsigned"),
}


@pytest.mark.parametrize("schema", _schemas(), ids=lambda s: s.name)
def test_c_round_trip(schema: PayloadSchema, tmp_path: Path) -> None:
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler available")
    gen = generate_c(schema)
    (tmp_path / gen.filename).write_text(gen.code, encoding="utf-8")
    prints = " ".join(
        f'printf("{C_FMT[f.type][0]} ", ({C_FMT[f.type][1]})p.{f.name});' for f in schema.fields
    )
    (tmp_path / "driver.c").write_text(
        C_DRIVER.format(
            header=gen.filename,
            size=schema.packed_size,
            t=f"{schema.name}_payload_t",
            n=schema.name,
            prints=prints,
        )
    )
    exe = tmp_path / "driver"
    build = subprocess.run(
        [cc, "-std=c99", "-Wall", "-Wextra", "-Wconversion", "-Werror", "-pedantic",
         "-o", str(exe), "driver.c"],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert build.returncode == 0, build.stderr
    msgs = random_messages(schema, 30)
    res = subprocess.run(
        [str(exe), *[m.hex() for m in msgs]], capture_output=True, text=True, check=False
    )
    assert res.returncode == 0, (res.returncode, res.stderr)
    for data, line in zip(msgs, res.stdout.splitlines(), strict=True):
        *raw_strs, hex_out = line.split()
        assert hex_out == data.hex()
        raws = list(struct.unpack(schema.struct_format(), data))
        if schema.version_byte:
            raws.pop(0)
        for f, s, r in zip(schema.fields, raw_strs, raws, strict=True):
            assert float(s) == pytest.approx(float(r), rel=1e-7), f.name


def test_c_helpers_compile_and_clamp(tmp_path: Path) -> None:
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if cc is None:
        pytest.skip("no C compiler available")
    schema = _schemas()[0]
    gen = generate_c(schema)
    (tmp_path / gen.filename).write_text(gen.code, encoding="utf-8")
    (tmp_path / "h.c").write_text(
        f'#include <stdio.h>\n#include "{gen.filename}"\n'
        "int main(void) {\n"
        '  printf("%d %d %d %.2f\\n", all_types_a_i16_to_raw(21.5), '
        "all_types_a_i16_to_raw(1e9), all_types_a_i16_to_raw(-1e9), "
        "all_types_a_i16_from_raw(6150));\n"
        "  return 0;\n}\n"
    )
    exe = tmp_path / "h"
    build = subprocess.run(
        [cc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-o", str(exe), "h.c"],
        cwd=tmp_path, capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert build.returncode == 0, build.stderr
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True).stdout.split()
    # (21.5 - -40) / 0.01 = 6150; clamped to the i16 range; 6150 * 0.01 - 40 = 21.5
    assert out == ["6150", "32767", "-32768", "21.50"]
