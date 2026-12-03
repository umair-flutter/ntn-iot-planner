"""Simulator CLI.

    python -m app.simulator backfill --days 3     # history, straight into the database
    python -m app.simulator run                   # live, through HTTP/MQTT ingest
    python -m app.simulator add-devices ORG_ID --count 5 --constellation sateliot

Only devices marked is_simulated are touched.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import MemoryCache, RedisCache, _redis_client
from app.core.config import get_settings
from app.core.eventloop import new_selector_loop
from app.core.logging import configure_logging
from app.core.security import new_api_key
from app.db.session import get_sessionmaker
from app.models import Device, PayloadSchemaRecord
from app.services.orbit.repository import get_constellation
from app.simulator.provider import SimulatedProvider
from app.simulator.runner import LiveSimulator, backfill

# Example sites (cities spread over latitudes), clearly not real customer locations.
SITES = [
    ("Barcelona area", 41.39, 2.17),
    ("Rural Kenya", -0.9, 36.6),
    ("North Atlantic buoy", 55.0, -25.0),
    ("Outback Australia", -25.3, 133.8),
    ("Patagonia", -45.0, -70.0),
    ("Northern Canada", 64.0, -110.0),
    ("Sahel", 14.5, 1.0),
    ("Mongolian steppe", 46.9, 103.8),
]


def _provider() -> SimulatedProvider:
    settings = get_settings()
    try:
        cache: MemoryCache | RedisCache = RedisCache(_redis_client())
    except Exception:
        cache = MemoryCache()
    return SimulatedProvider(get_sessionmaker(), cache, settings)


async def add_devices(
    session: AsyncSession,
    org_id: uuid.UUID,
    count: int,
    constellation: str,
    schema: str,
    interval_s: int,
) -> list[str]:
    c = await get_constellation(session, constellation)
    if c is None:
        raise SystemExit(f"constellation {constellation!r} not found")
    sch = await session.scalar(
        select(PayloadSchemaRecord.id).where(PayloadSchemaRecord.name == schema)
    )
    rnd = random.Random(str(org_id))  # noqa: S311 - jitter for example sites only
    names = []
    for i in range(count):
        site, lat, lon = SITES[i % len(SITES)]
        name = f"sim-{i + 1:02d} {site}"
        if await session.scalar(
            select(Device.id).where(Device.organisation_id == org_id, Device.name == name)
        ):
            continue
        key = new_api_key()
        session.add(
            Device(
                organisation_id=org_id,
                name=name,
                description="Simulated device (orbit model, example ground stations).",
                api_key_prefix=key.prefix,
                api_key_hash=key.hash,
                payload_schema_id=sch,
                constellation_id=c.id,
                latitude=round(lat + rnd.uniform(-0.5, 0.5), 4),
                longitude=round(lon + rnd.uniform(-0.5, 0.5), 4),
                reporting_interval_s=interval_s,
                battery_capacity_mah=3400,
                is_simulated=True,
            )
        )
        names.append(name)
    await session.commit()
    return names


async def main_async(args: argparse.Namespace) -> None:
    settings = get_settings()
    if args.cmd == "backfill":
        print(json.dumps(await backfill(get_sessionmaker(), _provider(), args.days), indent=2))
    elif args.cmd == "run":
        if args.backfill_days:
            await backfill(get_sessionmaker(), _provider(), args.backfill_days)
        sim = LiveSimulator(
            settings, get_sessionmaker(), _provider(), args.api_url, tick_s=args.tick
        )
        await sim.run()
    elif args.cmd == "add-devices":
        async with get_sessionmaker()() as session:
            names = await add_devices(
                session,
                uuid.UUID(args.org_id),
                args.count,
                args.constellation,
                args.schema,
                args.interval,
            )
        print(json.dumps({"added": names}, indent=2))


def main() -> None:
    p = argparse.ArgumentParser(prog="python -m app.simulator", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backfill", help="store history for simulated devices")
    b.add_argument("--days", type=float, default=3.0)
    r = sub.add_parser("run", help="send live simulated readings through ingest")
    r.add_argument("--api-url", default="http://127.0.0.1:8000")
    r.add_argument("--tick", type=float, default=15.0)
    r.add_argument("--backfill-days", type=float, default=0.0)
    a = sub.add_parser("add-devices", help="create simulated devices in an organisation")
    a.add_argument("org_id")
    a.add_argument("--count", type=int, default=5)
    a.add_argument("--constellation", default="sateliot")
    a.add_argument("--schema", default="env_sensor")
    a.add_argument("--interval", type=int, default=3600, help="reporting interval in seconds")
    args = p.parse_args()
    configure_logging(get_settings().log_level)
    with asyncio.Runner(loop_factory=new_selector_loop) as runner:
        runner.run(main_async(args))


if __name__ == "__main__":
    main()
