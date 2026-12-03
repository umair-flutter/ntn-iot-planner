"""The accuracy script's CSV path: known offsets in the reference must be reported."""

from __future__ import annotations

import csv
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.services.orbit.reference import reference_passes
from app.services.orbit.tle import parse_tle_text

BACKEND = Path(__file__).resolve().parents[1]
TLE_FILE = BACKEND / "tests" / "fixtures" / "celestrak_catnr_25544.tle"


def _run_with_offset(tmp_path: Path, offset_s: float) -> subprocess.CompletedProcess[str]:
    tle = parse_tle_text(TLE_FILE.read_text())[0]
    start = datetime(2026, 12, 3, 12, tzinfo=UTC)
    refs = reference_passes(
        tle.line1, tle.line2, 41.39, 2.17, 50, start, start + timedelta(days=1), 10
    )
    path = tmp_path / "ref.csv"
    shift = timedelta(seconds=offset_s)
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["aos_utc", "tca_utc", "los_utc", "max_elevation_deg"])
        for r in refs:
            w.writerow(
                [
                    (r.aos + shift).isoformat(),
                    (r.tca + shift).isoformat(),
                    (r.los + shift).isoformat(),
                    f"{r.max_elevation_deg:.1f}",
                ]
            )
    return subprocess.run(  # noqa: S603 - fixed argv, test input only
        [
            sys.executable,
            "scripts/validate_accuracy.py",
            "--source",
            "csv",
            "--csv",
            str(path),
            "--tle-file",
            str(TLE_FILE),
        ],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_small_offset_passes(tmp_path: Path) -> None:
    out = _run_with_offset(tmp_path, 5.0)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "**PASS**" in out.stdout
    assert "max 5.1" in out.stdout or "max 5.0" in out.stdout or "max 5.2" in out.stdout


def test_offset_beyond_target_fails(tmp_path: Path) -> None:
    out = _run_with_offset(tmp_path, 45.0)
    assert out.returncode == 1
    assert "**FAIL**" in out.stdout
