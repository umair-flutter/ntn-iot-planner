"""Evaluate enabled alert rules against current device data and record transitions.

An alert opens (and notifies) when a rule starts firing for a device, and resolves (and
notifies again) when it stops. While it stays open nothing more is sent.
"""

from __future__ import annotations

import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import Cache
from app.core.config import Settings
from app.models import AlertEvent, AlertKind, AlertRule, Constellation, Device, Reading
from app.services.alerts.notify import Notification, Notifier
from app.services.alerts.rules import DeviceSnapshot, Finding, RuleSpec, evaluate
from app.services.delay.model import DelayOptions
from app.services.planning import compute_geometry, run_delay_models

log = logging.getLogger(__name__)
MODEL_DAYS = 2.0
MIN_ELEVATION_DEG = 15.0


@dataclass
class EvaluationSummary:
    rules: int = 0
    checks: int = 0
    opened: int = 0
    resolved: int = 0
    errors: list[str] = field(default_factory=list)


async def predicted_p90(
    session: AsyncSession, cache: Cache, settings: Settings, device: Device
) -> float | None:
    """Modelled store-and-forward p90 delay for the device's location and constellation."""
    if device.constellation_id is None or device.latitude is None or device.longitude is None:
        return None
    c = await session.get(Constellation, device.constellation_id)
    if c is None:
        return None
    g = await compute_geometry(
        session, cache, settings, c,
        latitude=device.latitude, longitude=device.longitude, altitude_m=device.altitude_m,
        min_elevation_deg=MIN_ELEVATION_DEG, days=MODEL_DAYS,
    )  # fmt: skip
    res = run_delay_models(g, 86400 / device.reporting_interval_s, DelayOptions())
    return res.store_and_forward.stats.p90_delay_s


def _notification(
    event: str, rule: AlertRule, device: Device, f: Finding, at: datetime, base_url: str
) -> Notification:
    sim = "[SIMULATED DEVICE] " if device.is_simulated else ""
    verb = {"alert.triggered": "ALERT", "alert.resolved": "RESOLVED", "alert.test": "TEST"}[event]
    subject = f"[NTN] {verb}: {rule.name} - {sim}{device.name}"
    link = f"{base_url}/app/{device.organisation_id}/devices/{device.id}"
    text = f"{verb}: {rule.name}\n\n{sim}{f.message}\n\nAt: {at.isoformat()}\nDevice: {link}\n"
    payload = {
        "at": at.isoformat(),
        "rule": {"id": str(rule.id), "name": rule.name, "kind": rule.kind},
        "device": {"id": str(device.id), "name": device.name, "simulated": device.is_simulated},
        "organisation_id": str(device.organisation_id),
        "message": f.message,
        "value": f.value,
        "url": link,
    }
    return Notification(event, subject, text, payload)


async def evaluate_rules(
    session: AsyncSession,
    cache: Cache,
    settings: Settings,
    notifier: Notifier,
    *,
    organisation_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> EvaluationSummary:
    now = now or datetime.now(UTC)
    q = select(AlertRule).where(AlertRule.enabled.is_(True))
    if organisation_id:
        q = q.where(AlertRule.organisation_id == organisation_id)
    rules = list((await session.execute(q)).scalars())
    summary = EvaluationSummary(rules=len(rules))
    if not rules:
        return summary

    org_ids = {r.organisation_id for r in rules}
    devices = list(
        (await session.execute(select(Device).where(Device.organisation_id.in_(org_ids)))).scalars()
    )
    by_org: dict[uuid.UUID, list[Device]] = defaultdict(list)
    for d in devices:
        by_org[d.organisation_id].append(d)
    ids = [d.id for d in devices]

    latest: dict[uuid.UUID, dict[str, object]] = {}
    if ids:
        rows = await session.execute(
            select(Reading.device_id, Reading.values)
            .where(Reading.device_id.in_(ids))
            .ext(distinct_on(Reading.device_id))
            .order_by(Reading.device_id, Reading.measured_at.desc())
        )
        latest = {r[0]: r[1] for r in rows}

    delays: dict[uuid.UUID, list[float]] = defaultdict(list)
    p90: dict[uuid.UUID, float | None] = {}
    if any(r.kind == AlertKind.DELAY for r in rules) and ids:
        rows = await session.execute(
            select(Reading.device_id, Reading.delay_s).where(
                Reading.device_id.in_(ids), Reading.received_at >= now - timedelta(hours=24)
            )
        )
        for did, delay in rows:
            delays[did].append(delay)

    open_events = {
        (e.rule_id, e.device_id): e
        for e in (
            await session.execute(
                select(AlertEvent).where(
                    AlertEvent.rule_id.in_([r.id for r in rules]),
                    AlertEvent.resolved_at.is_(None),
                )
            )
        ).scalars()
    }

    outbox: list[tuple[AlertRule, Device, AlertEvent, Notification]] = []
    for rule in rules:
        spec = RuleSpec(AlertKind(rule.kind), rule.field, rule.operator, rule.threshold)
        targets = [d for d in by_org[rule.organisation_id] if rule.device_id in (None, d.id)]
        for d in targets:
            if spec.kind is AlertKind.DELAY and d.id not in p90:
                try:
                    p90[d.id] = await predicted_p90(session, cache, settings, d)
                except Exception as e:
                    log.warning("delay model for %s failed: %s", d.id, e)
                    p90[d.id] = None
            snap = DeviceSnapshot(
                name=d.name,
                reporting_interval_s=d.reporting_interval_s,
                created_at=d.created_at,
                last_received_at=d.last_received_at,
                latest_values=latest.get(d.id),
                recent_delays_s=delays.get(d.id, []),
                predicted_p90_s=p90.get(d.id),
            )
            summary.checks += 1
            f = evaluate(spec, snap, now)
            if f is None:
                continue
            ev = open_events.get((rule.id, d.id))
            if f.firing and ev is None:
                ev = AlertEvent(
                    rule_id=rule.id, organisation_id=d.organisation_id, device_id=d.id,
                    started_at=now, message=f.message, value=f.value, notified=[],
                )  # fmt: skip
                session.add(ev)
                summary.opened += 1
                n = _notification("alert.triggered", rule, d, f, now, settings.public_base_url)
                outbox.append((rule, d, ev, n))
            elif not f.firing and ev is not None:
                ev.resolved_at = now
                summary.resolved += 1
                n = _notification("alert.resolved", rule, d, f, now, settings.public_base_url)
                outbox.append((rule, d, ev, n))
    await session.commit()

    for rule, _d, ev, n in outbox:
        res = await notifier.deliver(n, rule.email_to, rule.webhook_url, rule.webhook_secret)
        ev.notified = sorted({*ev.notified, *res.channels})
        ev.last_error = "; ".join(res.errors) or None
        summary.errors.extend(res.errors)
    if outbox:
        await session.commit()
    return summary


async def send_test(
    rule: AlertRule, device: Device, notifier: Notifier, settings: Settings
) -> list[str]:
    """Send a clearly labelled test notification. Returns delivery errors."""
    f = Finding(True, f"Test notification for rule '{rule.name}'. No condition was checked.")
    n = _notification("alert.test", rule, device, f, datetime.now(UTC), settings.public_base_url)
    res = await notifier.deliver(n, rule.email_to, rule.webhook_url, rule.webhook_secret)
    return res.errors
