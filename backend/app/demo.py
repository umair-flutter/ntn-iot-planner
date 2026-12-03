"""One-command demo: a labelled demo organisation with simulated devices.

Idempotent: running it again only fills in what is missing. It never touches other
organisations. The satellites are the real Sateliot objects from CelesTrak; if CelesTrak
cannot be reached, a recorded CelesTrak snapshot shipped with the app is used instead
(the planner flags its TLEs as stale until the worker refreshes them).
"""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models import (
    AlertRule,
    Constellation,
    Membership,
    Organisation,
    Satellite,
    TleSource,
    User,
)
from app.services.auth import create_organisation
from app.services.orbit.celestrak import CelesTrakClient, CelesTrakError
from app.services.orbit.repository import add_tle, upsert_satellite
from app.services.orbit.tle import parse_tle_text
from app.simulator.__main__ import add_devices

log = logging.getLogger(__name__)

DEMO_ORG = "Demo organisation (simulated data)"
SNAPSHOT = Path(__file__).parent / "seed" / "sateliot_celestrak_snapshot.tle"
SLUG = "sateliot"


@dataclass
class DemoResult:
    email: str
    organisation_id: str
    constellation: str
    tle_source: str
    devices_added: list[str] = field(default_factory=list)
    created_user: bool = False


async def ensure_constellation(
    session: AsyncSession, celestrak: CelesTrakClient
) -> tuple[Constellation, str]:
    c = await session.scalar(select(Constellation).where(Constellation.slug == SLUG))
    if c is None:
        c = Constellation(
            name="Sateliot",
            slug=SLUG,
            description="Satellites named SATELIOT in the CelesTrak catalogue.",
        )
        session.add(c)
        await session.flush()
    have = await session.scalar(
        select(func.count()).select_from(Satellite).where(Satellite.constellation_id == c.id)
    )
    if have:
        return c, "existing"
    try:
        records = (await celestrak.search_by_name("SATELIOT")).records
        source = "CelesTrak (live)"
    except CelesTrakError as e:
        log.warning("CelesTrak unreachable (%s); using the bundled snapshot", e)
        records = []
    if not records:
        records = parse_tle_text(SNAPSHOT.read_text(encoding="utf-8"))
        source = "bundled CelesTrak snapshot (refreshed by the worker when online)"
    for rec in records:
        sat = await upsert_satellite(session, c, rec, TleSource.CELESTRAK)
        await add_tle(session, sat, rec, TleSource.CELESTRAK)
    await session.commit()
    return c, source


async def seed_demo(
    session: AsyncSession,
    celestrak: CelesTrakClient,
    *,
    email: str,
    password: str,
    devices: int = 6,
) -> DemoResult:
    constellation, tle_source = await ensure_constellation(session, celestrak)

    email = email.lower()
    user = await session.scalar(select(User).where(User.email == email))
    created = user is None
    if user is None:
        user = User(email=email, name="Demo user", password_hash=hash_password(password))
        session.add(user)
        await session.flush()
    org = await session.scalar(
        select(Organisation)
        .join(Membership, Membership.organisation_id == Organisation.id)
        .where(Membership.user_id == user.id, Organisation.name == DEMO_ORG)
    )
    if org is None:
        org = await create_organisation(session, DEMO_ORG, user)
    await session.commit()

    added = await add_devices(session, org.id, devices, SLUG, "env_sensor", 3600)

    if not await session.scalar(select(AlertRule.id).where(AlertRule.organisation_id == org.id)):
        session.add_all(
            [
                AlertRule(
                    organisation_id=org.id, name="No data (demo)", kind="no_data",
                    email_to=[email], webhook_secret=secrets.token_hex(32),
                ),
                AlertRule(
                    organisation_id=org.id, name="Battery below 3.3 V (demo)",
                    kind="battery_low", field="battery_mv", operator="<", threshold=3300,
                    email_to=[email], webhook_secret=secrets.token_hex(32),
                ),
            ]
        )  # fmt: skip
        await session.commit()
    return DemoResult(
        email=email,
        organisation_id=str(org.id),
        constellation=constellation.slug,
        tle_source=tle_source,
        devices_added=added,
        created_user=created,
    )
