"""Device registry (per organisation) and reading queries."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import or_, select

from app.api.auth_deps import OrgEngineer, OrgViewer
from app.api.deps import SessionDep, SettingsDep
from app.core.security import new_api_key
from app.models import (
    Constellation,
    Device,
    ModemProfile,
    PayloadSchemaRecord,
    Reading,
)
from app.schemas.device import DeviceIn, DeviceKeyOut, DeviceOut, DeviceUpdate, ReadingOut
from app.services.ingest.mqtt_admin import MqttProvisioner, device_topic, get_provisioner

router = APIRouter(prefix="/orgs/{org_id}/devices", tags=["devices"])


def provisioner_dep(settings: SettingsDep) -> MqttProvisioner:
    return get_provisioner(settings)


ProvisionerDep = Annotated[MqttProvisioner, Depends(provisioner_dep)]


def device_out(d: Device) -> DeviceOut:
    return DeviceOut.model_validate(
        {**{c: getattr(d, c) for c in DeviceOut.model_fields if c != "mqtt_topic"},
         "mqtt_topic": device_topic(d.organisation_id, d.id)}
    )  # fmt: skip


async def _device(session: SessionDep, org_id: uuid.UUID, device_id: uuid.UUID) -> Device:
    d = await session.get(Device, device_id)
    if d is None or d.organisation_id != org_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "device not found")
    return d


async def _check_refs(session: SessionDep, org_id: uuid.UUID, data: dict[str, object]) -> None:
    """Referenced schema/constellation/modem must be shared (no org) or this org's own."""
    for key, model in (
        ("payload_schema_id", PayloadSchemaRecord),
        ("constellation_id", Constellation),
        ("modem_profile_id", ModemProfile),
    ):
        ref = data.get(key)
        if ref is None:
            continue
        found = await session.scalar(
            select(model.id).where(
                model.id == ref,
                or_(model.organisation_id.is_(None), model.organisation_id == org_id),
            )
        )
        if found is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} not found")


async def _name_free(
    session: SessionDep, org_id: uuid.UUID, name: str, exclude: uuid.UUID | None = None
) -> None:
    q = select(Device.id).where(Device.organisation_id == org_id, Device.name == name)
    if exclude:
        q = q.where(Device.id != exclude)
    if await session.scalar(q):
        raise HTTPException(status.HTTP_409_CONFLICT, "a device with this name exists")


@router.get("", response_model=list[DeviceOut])
async def list_devices(access: OrgViewer, session: SessionDep) -> list[DeviceOut]:
    rows = await session.execute(
        select(Device).where(Device.organisation_id == access.org_id).order_by(Device.name)
    )
    return [device_out(d) for d in rows.scalars()]


@router.post("", response_model=DeviceKeyOut, status_code=status.HTTP_201_CREATED)
async def create_device(
    body: DeviceIn, access: OrgEngineer, session: SessionDep, mqtt: ProvisionerDep
) -> DeviceKeyOut:
    data = body.model_dump()
    await _check_refs(session, access.org_id, data)
    await _name_free(session, access.org_id, body.name)
    key = new_api_key()
    d = Device(
        **data,
        organisation_id=access.org_id,
        api_key_prefix=key.prefix,
        api_key_hash=key.hash,
    )
    session.add(d)
    await session.commit()
    await session.refresh(d)
    ok = await mqtt.upsert_device(d.organisation_id, d.id, key.key)
    return DeviceKeyOut(
        device=device_out(d), api_key=key.key, mqtt_username=str(d.id), mqtt_provisioned=ok
    )


@router.get("/{device_id}", response_model=DeviceOut)
async def get_device(device_id: uuid.UUID, access: OrgViewer, session: SessionDep) -> DeviceOut:
    return device_out(await _device(session, access.org_id, device_id))


@router.patch("/{device_id}", response_model=DeviceOut)
async def update_device(
    device_id: uuid.UUID, body: DeviceUpdate, access: OrgEngineer, session: SessionDep
) -> DeviceOut:
    d = await _device(session, access.org_id, device_id)
    data = body.model_dump(exclude_unset=True)
    await _check_refs(session, access.org_id, data)
    if data.get("name"):
        await _name_free(session, access.org_id, data["name"], exclude=d.id)
    for k, v in data.items():
        if k in {"name", "altitude_m", "reporting_interval_s", "is_simulated"} and v is None:
            continue  # not nullable
        setattr(d, k, v)
    if (d.latitude is None) != (d.longitude is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "give both latitude and longitude, or neither"
        )
    await session.commit()
    await session.refresh(d)
    return device_out(d)


@router.post("/{device_id}/rotate-key", response_model=DeviceKeyOut)
async def rotate_key(
    device_id: uuid.UUID, access: OrgEngineer, session: SessionDep, mqtt: ProvisionerDep
) -> DeviceKeyOut:
    """Issue a new API key. The old key stops working immediately (HTTP and MQTT)."""
    d = await _device(session, access.org_id, device_id)
    key = new_api_key()
    d.api_key_prefix, d.api_key_hash = key.prefix, key.hash
    await session.commit()
    await session.refresh(d)
    ok = await mqtt.upsert_device(d.organisation_id, d.id, key.key)
    return DeviceKeyOut(
        device=device_out(d), api_key=key.key, mqtt_username=str(d.id), mqtt_provisioned=ok
    )


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: uuid.UUID, access: OrgEngineer, session: SessionDep, mqtt: ProvisionerDep
) -> Response:
    d = await _device(session, access.org_id, device_id)
    await session.delete(d)
    await session.commit()
    await mqtt.delete_device(device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{device_id}/readings", response_model=list[ReadingOut])
async def readings(
    device_id: uuid.UUID,
    access: OrgViewer,
    session: SessionDep,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: Annotated[int, Query(ge=1, le=10000)] = 1000,
) -> list[Reading]:
    """Newest first, by measurement time."""
    await _device(session, access.org_id, device_id)
    q = select(Reading).where(
        Reading.device_id == device_id, Reading.organisation_id == access.org_id
    )
    if start:
        q = q.where(Reading.measured_at >= start)
    if end:
        q = q.where(Reading.measured_at < end)
    q = q.order_by(Reading.measured_at.desc()).limit(limit)
    return list((await session.execute(q)).scalars())
