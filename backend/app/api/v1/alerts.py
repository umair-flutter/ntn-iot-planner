"""Alert rules, alert events and on-demand evaluation (per organisation)."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.auth_deps import OrgAccess, OrgEngineer, OrgViewer
from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.core.config import Settings
from app.models import AlertEvent, AlertRule, Device, Role
from app.schemas.alert import (
    AlertEventOut,
    AlertRuleIn,
    AlertRuleOut,
    AlertTestOut,
    EvaluateOut,
)
from app.services.alerts.engine import evaluate_rules, send_test
from app.services.alerts.notify import Notifier, WebhookUrlError, validate_webhook_url

router = APIRouter(prefix="/orgs/{org_id}", tags=["alerts"])


def notifier_dep(settings: SettingsDep) -> Notifier:
    return Notifier(settings)


NotifierDep = Annotated[Notifier, Depends(notifier_dep)]


def _out(rule: AlertRule, access: OrgAccess) -> AlertRuleOut:
    out = AlertRuleOut.model_validate(rule)
    if access.role.rank < Role.ENGINEER.rank:
        out.webhook_secret = None
    return out


async def _rule(session: SessionDep, org_id: uuid.UUID, rule_id: uuid.UUID) -> AlertRule:
    r = await session.get(AlertRule, rule_id)
    if r is None or r.organisation_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "alert rule not found")
    return r


async def _validate(
    body: AlertRuleIn, session: SessionDep, org_id: uuid.UUID, settings: Settings
) -> None:
    if body.device_id is not None:
        d = await session.get(Device, body.device_id)
        if d is None or d.organisation_id != org_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "device_id: not found")
    if body.webhook_url:
        try:
            validate_webhook_url(body.webhook_url, production=settings.is_production)
        except WebhookUrlError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e


@router.get("/alert-rules", response_model=list[AlertRuleOut])
async def list_rules(access: OrgViewer, session: SessionDep) -> list[AlertRuleOut]:
    rows = await session.execute(
        select(AlertRule)
        .where(AlertRule.organisation_id == access.org_id)
        .order_by(AlertRule.created_at)
    )
    return [_out(r, access) for r in rows.scalars()]


@router.post("/alert-rules", response_model=AlertRuleOut, status_code=status.HTTP_201_CREATED)
async def create_rule(
    body: AlertRuleIn, access: OrgEngineer, session: SessionDep, settings: SettingsDep
) -> AlertRuleOut:
    await _validate(body, session, access.org_id, settings)
    r = AlertRule(
        **body.model_dump(mode="json", exclude={"device_id"}),
        device_id=body.device_id,
        organisation_id=access.org_id,
        webhook_secret=secrets.token_hex(32),
    )
    session.add(r)
    await session.commit()
    await session.refresh(r)
    return _out(r, access)


@router.put("/alert-rules/{rule_id}", response_model=AlertRuleOut)
async def update_rule(
    rule_id: uuid.UUID,
    body: AlertRuleIn,
    access: OrgEngineer,
    session: SessionDep,
    settings: SettingsDep,
) -> AlertRuleOut:
    r = await _rule(session, access.org_id, rule_id)
    await _validate(body, session, access.org_id, settings)
    for k, v in body.model_dump(mode="json", exclude={"device_id"}).items():
        setattr(r, k, v)
    r.device_id = body.device_id
    await session.commit()
    await session.refresh(r)
    return _out(r, access)


@router.delete("/alert-rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_rule(rule_id: uuid.UUID, access: OrgEngineer, session: SessionDep) -> Response:
    await session.delete(await _rule(session, access.org_id, rule_id))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/alert-rules/{rule_id}/test", response_model=AlertTestOut)
async def test_rule(
    rule_id: uuid.UUID,
    access: OrgEngineer,
    session: SessionDep,
    settings: SettingsDep,
    notifier: NotifierDep,
) -> AlertTestOut:
    """Send a test notification (labelled TEST) through the rule's channels."""
    r = await _rule(session, access.org_id, rule_id)
    device = await session.get(Device, r.device_id) if r.device_id else None
    if device is None:
        device = await session.scalar(
            select(Device).where(Device.organisation_id == access.org_id).limit(1)
        )
    if device is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "add a device first")
    return AlertTestOut(errors=await send_test(r, device, notifier, settings))


@router.get("/alert-events", response_model=list[AlertEventOut])
async def list_events(
    access: OrgViewer,
    session: SessionDep,
    open_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[AlertEventOut]:
    q = (
        select(AlertEvent, AlertRule.name, Device.name, Device.is_simulated)
        .join(AlertRule, AlertRule.id == AlertEvent.rule_id)
        .join(Device, Device.id == AlertEvent.device_id)
        .where(AlertEvent.organisation_id == access.org_id)
    )
    if open_only:
        q = q.where(AlertEvent.resolved_at.is_(None))
    q = q.order_by(AlertEvent.started_at.desc()).limit(limit)
    out = []
    event_fields = (
        "id", "rule_id", "device_id", "started_at", "resolved_at",
        "message", "value", "notified", "last_error",
    )  # fmt: skip
    for ev, rule_name, device_name, sim in (await session.execute(q)).all():
        out.append(
            AlertEventOut(
                **{k: getattr(ev, k) for k in event_fields},
                rule_name=rule_name,
                device_name=device_name,
                device_simulated=sim,
            )
        )
    return out


@router.post("/alerts/evaluate", response_model=EvaluateOut)
async def evaluate_now(
    access: OrgEngineer,
    session: SessionDep,
    cache: CacheDep,
    settings: SettingsDep,
    notifier: NotifierDep,
) -> EvaluateOut:
    """Evaluate this organisation's rules now (the worker also does this every minute)."""
    s = await evaluate_rules(session, cache, settings, notifier, organisation_id=access.org_id)
    return EvaluateOut(**asdict(s))
