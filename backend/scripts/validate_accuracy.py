"""Validate pass prediction accuracy against a reference and write a Markdown report.

Sources:
  crosscheck  Independent in-repo reference (raw sgp4 + own frames + brute-force search).
              Offline. Checks frames and event finding, not SGP4 vs reality.
  n2yo        N2YO.com radio passes API (needs a free API key in N2YO_API_KEY). Uses the
              TLE N2YO itself uses, so differences measure prediction maths only.
  csv         Pass times you exported yourself (e.g. from Heavens-Above), with columns
              aos_utc,tca_utc,los_utc[,max_elevation_deg] in ISO 8601 UTC. Give the TLE
              that source used with --tle-file, or differences include TLE age effects.

The satellite is chosen with --norad (the ISS, 25544, is a convenient public target
because every reference site lists it). Examples:

  python scripts/validate_accuracy.py --source crosscheck --tle-file iss.tle
  N2YO_API_KEY=... python scripts/validate_accuracy.py --source n2yo --lat 41.39 --lon 2.17
  python scripts/validate_accuracy.py --source csv --csv heavens_above.csv --tle-file iss.tle
"""

from __future__ import annotations

import argparse
import csv
import os
import statistics
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.orbit.celestrak import USER_AGENT
from app.services.orbit.passes import Pass, SatelliteElements, predict_passes
from app.services.orbit.reference import reference_passes
from app.services.orbit.tle import ParsedTle, parse_tle_pair, parse_tle_text

TARGET_S = 30.0
N2YO = "https://api.n2yo.com/rest/v1/satellite"
CELESTRAK = "https://celestrak.org/NORAD/elements/gp.php"


@dataclass
class RefPass:
    aos: datetime
    tca: datetime | None
    los: datetime
    max_el: float | None


@dataclass
class Row:
    ours: Pass
    ref: RefPass

    @property
    def d_aos(self) -> float:
        return (self.ours.aos - self.ref.aos).total_seconds()

    @property
    def d_los(self) -> float:
        return (self.ours.los - self.ref.los).total_seconds()

    @property
    def d_tca(self) -> float | None:
        return None if self.ref.tca is None else (self.ours.tca - self.ref.tca).total_seconds()


def _utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=UTC)


def tle_from_celestrak(norad: int) -> ParsedTle:
    r = httpx.get(
        CELESTRAK,
        params={"CATNR": norad, "FORMAT": "TLE"},
        headers={"User-Agent": USER_AGENT},
        timeout=20,
    )
    r.raise_for_status()
    return parse_tle_text(r.text)[0]


def n2yo_reference(args: argparse.Namespace, key: str) -> tuple[ParsedTle, list[RefPass]]:
    with httpx.Client(timeout=30, headers={"User-Agent": USER_AGENT}) as http:
        tle_json = http.get(f"{N2YO}/tle/{args.norad}", params={"apiKey": key}).json()
        l1, l2 = tle_json["tle"].replace("\r", "").split("\n")[:2]
        tle = parse_tle_pair(l1, l2, name=tle_json["info"]["satname"])
        url = (
            f"{N2YO}/radiopasses/{args.norad}/{args.lat}/{args.lon}/{args.alt}/"
            f"{min(int(args.days), 10)}/{int(args.min_el)}/"
        )
        data = http.get(url, params={"apiKey": key}).json()
    refs = [
        RefPass(_utc(p["startUTC"]), _utc(p["maxUTC"]), _utc(p["endUTC"]), float(p["maxEl"]))
        for p in data.get("passes", [])
    ]
    return tle, refs


def csv_reference(path: Path) -> list[RefPass]:
    def parse(v: str) -> datetime:
        dt = datetime.fromisoformat(v.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=UTC)

    with path.open(newline="", encoding="utf-8") as f:
        return [
            RefPass(
                parse(r["aos_utc"]),
                parse(r["tca_utc"]) if r.get("tca_utc") else None,
                parse(r["los_utc"]),
                float(r["max_elevation_deg"]) if r.get("max_elevation_deg") else None,
            )
            for r in csv.DictReader(f)
        ]


def match(ours: list[Pass], refs: list[RefPass], limit: int) -> tuple[list[Row], int]:
    rows: list[Row] = []
    unmatched = 0
    for ref in refs:
        mid = ref.tca or ref.aos + (ref.los - ref.aos) / 2
        best = min(ours, key=lambda p: abs((p.tca - mid).total_seconds()), default=None)
        if best is None or abs((best.tca - mid).total_seconds()) > 300:
            unmatched += 1
            continue
        rows.append(Row(best, ref))
        if len(rows) >= limit:
            break
    return rows, unmatched


def report(
    args: argparse.Namespace, tle: ParsedTle, rows: list[Row], unmatched: int, source_desc: str
) -> str:
    errs = [abs(e) for r in rows for e in (r.d_aos, r.d_los)]
    tca = [abs(r.d_tca) for r in rows if r.d_tca is not None]
    worst = max(errs) if errs else float("nan")
    mean_err = statistics.fmean(errs) if errs else float("nan")
    verdict = "PASS" if rows and worst <= TARGET_S and unmatched == 0 else "FAIL"
    lines = [
        f"### {source_desc}",
        "",
        f"- Run: {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        f"- Satellite: {tle.name} (NORAD {tle.norad_id}), "
        f"TLE epoch {tle.epoch:%Y-%m-%d %H:%M:%S} UTC",
        f"- Observer: {args.lat}, {args.lon}, {args.alt} m; min elevation {args.min_el} deg; "
        f"{args.days} days",
        f"- Passes compared: {len(rows)} (unmatched reference passes: {unmatched})",
        f"- AOS/LOS error: max {worst:.2f} s, mean {mean_err:.2f} s",
        f"- TCA error: max {max(tca) if tca else float('nan'):.2f} s",
        f"- Target AOS/LOS within +/-{TARGET_S:.0f} s: **{verdict}**",
        "",
        "| # | AOS (ours, UTC) | dAOS s | dLOS s | dTCA s | max el ours | max el ref |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(rows, 1):
        d_tca = "" if r.d_tca is None else f"{r.d_tca:+.2f}"
        ref_el = "" if r.ref.max_el is None else f"{r.ref.max_el:.1f}"
        lines.append(
            f"| {i} | {r.ours.aos:%Y-%m-%d %H:%M:%S} | {r.d_aos:+.2f} | {r.d_los:+.2f} | "
            f"{d_tca} | {r.ours.max_elevation_deg:.1f} | {ref_el} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--source", choices=["crosscheck", "n2yo", "csv"], required=True)
    p.add_argument("--norad", type=int, default=25544)
    p.add_argument("--lat", type=float, default=41.39)
    p.add_argument("--lon", type=float, default=2.17)
    p.add_argument("--alt", type=float, default=50.0)
    p.add_argument("--days", type=float, default=3.0)
    p.add_argument("--min-el", type=float, default=10.0)
    p.add_argument("--max-passes", type=int, default=20)
    p.add_argument("--start", help="ISO UTC start (default: now, or TLE epoch for files)")
    p.add_argument("--tle-file", type=Path)
    p.add_argument("--csv", type=Path)
    p.add_argument("--report", type=Path, help="append the Markdown section to this file")
    args = p.parse_args()

    tle: ParsedTle | None = None
    if args.tle_file:
        tle = next(
            r
            for r in parse_tle_text(args.tle_file.read_text(encoding="utf-8"))
            if r.norad_id == args.norad
        )

    if args.source == "n2yo":
        key = os.environ.get("N2YO_API_KEY")
        if not key:
            p.error("set N2YO_API_KEY (free key from https://www.n2yo.com/api/)")
        tle, refs = n2yo_reference(args, key)
        start = min(r.aos for r in refs) - timedelta(minutes=30) if refs else datetime.now(UTC)
        desc = "External: N2YO radio passes API (same TLE as N2YO)"
    else:
        tle = tle or tle_from_celestrak(args.norad)
        start = (
            datetime.fromisoformat(args.start)
            if args.start
            else max(tle.epoch, datetime.now(UTC) - timedelta(days=1))
        )
        if args.source == "csv":
            if not args.csv:
                p.error("--csv is required with --source csv")
            refs = csv_reference(args.csv)
            start = min(r.aos for r in refs) - timedelta(minutes=30)
            desc = f"External: user-supplied CSV ({args.csv.name})"
        else:
            end = start + timedelta(days=args.days)
            refs = [
                RefPass(r.aos, r.tca, r.los, r.max_elevation_deg)
                for r in reference_passes(
                    tle.line1, tle.line2, args.lat, args.lon, args.alt, start, end, args.min_el
                )
            ]
            desc = "Internal cross-check: independent sgp4 + frames + brute-force search"

    end = max(r.los for r in refs) + timedelta(minutes=30) if refs else start + timedelta(days=1)
    ours = predict_passes(
        [SatelliteElements(str(tle.norad_id), tle.name, tle.norad_id, tle.line1, tle.line2)],
        latitude=args.lat,
        longitude=args.lon,
        altitude_m=args.alt,
        start=start,
        end=end,
        min_elevation_deg=args.min_el,
    ).passes
    rows, unmatched = match(ours, refs, args.max_passes)
    text = report(args, tle, rows, unmatched, desc)
    print(text)
    if args.report:
        with args.report.open("a", encoding="utf-8") as f:
            f.write("\n" + text)
    return 0 if "**PASS**" in text else 1


if __name__ == "__main__":
    sys.exit(main())
