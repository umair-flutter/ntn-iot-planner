"""Admin command line.

python -m app.cli seed-ground-stations
python -m app.cli celestrak-search SATELIOT
python -m app.cli create-constellation "Sateliot" --slug sateliot
python -m app.cli add-from-celestrak sateliot --search SATELIOT
python -m app.cli add-from-celestrak iss --catnr 25544
python -m app.cli upload-tles my-test-sats path/to/file.tle
python -m app.cli refresh-tles
python -m app.cli demo            # demo organisation with simulated devices (not production)
"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.models import (
    Constellation,
    GroundStation,
    ModemProfile,
    PayloadSchemaRecord,
    TleSource,
)
from app.services.orbit.refresh import refresh_all
from app.services.orbit.repository import add_tle, get_constellation, slugify, upsert_satellite
from app.services.orbit.tle import ParsedTle, parse_tle_text
from app.services.payload.schema import PayloadSchema
from app.workers.runtime import Resources, run

SEED_DIR = Path(__file__).parent / "seed"
SEED_FILE = SEED_DIR / "example_ground_stations.json"


def _print(obj: Any) -> None:
    print(json.dumps(obj, indent=2, default=str))


async def seed_ground_stations(res: Resources) -> dict[str, int]:
    data = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    existing = set((await res.session.execute(select(GroundStation.name))).scalars())
    added = 0
    for st in data["stations"]:
        if st["name"] in existing:
            continue
        res.session.add(
            GroundStation(
                **st,
                is_example=True,
                notes="Example location for modelling only. Not an operator ground station.",
            )
        )
        added += 1
    await res.session.commit()
    return {"added": added, "already_present": len(data["stations"]) - added}


async def seed_modem_profiles(res: Resources) -> dict[str, int]:
    data = json.loads((SEED_DIR / "example_modem_profiles.json").read_text(encoding="utf-8"))
    existing = set((await res.session.execute(select(ModemProfile.name))).scalars())
    added = 0
    for p in data["profiles"]:
        if p["name"] in existing:
            continue
        res.session.add(
            ModemProfile(
                **p,
                is_example=True,
                notes="Generic example values, not from any vendor datasheet. "
                "Replace with your modem's datasheet.",
            )
        )
        added += 1
    await res.session.commit()
    return {"added": added, "already_present": len(data["profiles"]) - added}


async def seed_payload_schemas(res: Resources) -> dict[str, int]:
    data = json.loads((SEED_DIR / "example_payload_schemas.json").read_text(encoding="utf-8"))
    q = select(PayloadSchemaRecord.name).where(PayloadSchemaRecord.organisation_id.is_(None))
    existing = set((await res.session.execute(q)).scalars())
    added = 0
    for raw in data["schemas"]:
        d = PayloadSchema.model_validate(raw)
        if d.name in existing:
            continue
        res.session.add(
            PayloadSchemaRecord(
                name=d.name,
                version=d.version,
                description=d.description,
                definition=d.model_dump(mode="json"),
                is_example=True,
            )
        )
        added += 1
    await res.session.commit()
    return {"added": added, "already_present": len(data["schemas"]) - added}


async def seed_examples(res: Resources) -> dict[str, dict[str, int]]:
    return {
        "ground_stations": await seed_ground_stations(res),
        "modem_profiles": await seed_modem_profiles(res),
        "payload_schemas": await seed_payload_schemas(res),
    }


async def _store(
    res: Resources, slug: str, records: list[ParsedTle], source: TleSource
) -> dict[str, int]:
    c = await get_constellation(res.session, slug)
    if c is None:
        raise SystemExit(f"constellation {slug!r} not found; create it first")
    new = 0
    for rec in records:
        sat = await upsert_satellite(res.session, c, rec, source)
        new += await add_tle(res.session, sat, rec, source)
    if source == TleSource.UPLOAD:
        c.is_custom = True
    await res.session.commit()
    return {"satellites": len(records), "new_tles": new}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed-ground-stations", help="add the EXAMPLE ground stations")
    sub.add_parser("seed-examples", help="add EXAMPLE ground stations and modem profiles")
    p = sub.add_parser("celestrak-search", help="search CelesTrak by name")
    p.add_argument("name")
    p = sub.add_parser("create-constellation")
    p.add_argument("name")
    p.add_argument("--slug")
    p.add_argument("--description")
    p = sub.add_parser("add-from-celestrak", help="add satellites to a constellation")
    p.add_argument("constellation", help="slug or id")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--search", help="add every satellite whose name contains this")
    g.add_argument("--catnr", type=int, nargs="+", help="NORAD catalogue numbers")
    p = sub.add_parser("upload-tles", help="add satellites from a TLE text file")
    p.add_argument("constellation")
    p.add_argument("file", type=Path)
    sub.add_parser("refresh-tles", help="fetch new TLEs for all CelesTrak satellites now")
    p = sub.add_parser("demo", help="seed examples plus a demo organisation with simulated devices")
    p.add_argument("--email", default=os.environ.get("DEMO_EMAIL", "demo@example.com"))
    p.add_argument("--devices", type=int, default=6)
    args = parser.parse_args(argv)

    if args.cmd == "seed-ground-stations":
        _print(run(seed_ground_stations))

    elif args.cmd == "seed-examples":
        _print(run(seed_examples))

    elif args.cmd == "celestrak-search":

        async def _search(res: Resources) -> list[dict[str, Any]]:
            result = await res.celestrak.search_by_name(args.name)
            now = datetime.now(UTC)
            return [
                {
                    "norad_id": r.norad_id,
                    "name": r.name,
                    "epoch": r.epoch,
                    "age_days": round(r.age_days(now), 2),
                }
                for r in result.records
            ]

        _print(run(_search))

    elif args.cmd == "create-constellation":

        async def _create(res: Resources) -> dict[str, str]:
            c = Constellation(
                name=args.name, slug=args.slug or slugify(args.name), description=args.description
            )
            res.session.add(c)
            await res.session.commit()
            return {"id": str(c.id), "slug": c.slug}

        _print(run(_create))

    elif args.cmd == "add-from-celestrak":

        async def _add(res: Resources) -> dict[str, Any]:
            if args.search:
                records = (await res.celestrak.search_by_name(args.search)).records
                missing: list[int] = []
            else:
                records, missing = [], []
                for n in args.catnr:
                    rec = await res.celestrak.fetch_by_catnr(n)
                    (records.append(rec) if rec else missing.append(n))
            out: dict[str, Any] = await _store(
                res, args.constellation, records, TleSource.CELESTRAK
            )
            out["not_found"] = missing
            return out

        _print(run(_add))

    elif args.cmd == "upload-tles":
        records = parse_tle_text(args.file.read_text(encoding="utf-8"))

        async def _upload(res: Resources) -> dict[str, int]:
            return await _store(res, args.constellation, records, TleSource.UPLOAD)

        _print(run(_upload))

    elif args.cmd == "demo":
        from app.demo import seed_demo

        if get_settings().is_production:
            raise SystemExit("refusing to seed demo data with ENVIRONMENT=production")
        password = os.environ.get("DEMO_PASSWORD") or secrets.token_urlsafe(12)

        async def _demo(res: Resources) -> dict[str, Any]:
            await seed_examples(res)
            out = asdict(
                await seed_demo(
                    res.session, res.celestrak,
                    email=args.email, password=password, devices=args.devices,
                )
            )  # fmt: skip
            if out["created_user"]:
                out["password"] = password
            else:
                out["note"] = "the demo user already existed; its password is unchanged"
            return out

        _print(run(_demo))

    elif args.cmd == "refresh-tles":

        async def _refresh(res: Resources) -> dict[str, Any]:
            return asdict(await refresh_all(res.session, res.celestrak))

        _print(run(_refresh))

    return 0


if __name__ == "__main__":
    sys.exit(main())
