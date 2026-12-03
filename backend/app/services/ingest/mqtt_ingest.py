"""MQTT ingest: subscribes to ``orgs/{org}/devices/{device}/up`` and stores readings.

Message formats (the broker's ACL already restricts each device to its own topic):

* JSON, the same body as ``POST /api/v1/ingest``: one reading or ``{"readings": [...]}``.
* Binary, for the smallest uplinks: 4-byte little-endian Unix time (seconds, UTC) of the
  measurement, followed by the packed payload for the device's payload schema.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import struct
import uuid
from datetime import UTC, datetime

import aiomqtt
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models import Device
from app.schemas.device import IngestBatchIn, ReadingIn
from app.services.ingest.mqtt_admin import UPLINK_PATTERN, DynsecProvisioner
from app.services.ingest.service import IngestError, IngestResult, Item, payload_from_text, store

log = logging.getLogger(__name__)

TOPIC_RE = re.compile(r"^orgs/(?P<org>[0-9a-f-]{36})/devices/(?P<device>[0-9a-f-]{36})/up$")
MAX_MESSAGE = 64 * 1024


def parse_message(payload: bytes) -> list[Item]:
    if len(payload) > MAX_MESSAGE:
        raise IngestError("message too large")
    text: str | None
    try:
        text = payload.decode()
    except UnicodeDecodeError:
        text = None
    if text is not None and text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
            body: ReadingIn | IngestBatchIn = (
                IngestBatchIn.model_validate(data)
                if isinstance(data, dict) and "readings" in data
                else ReadingIn.model_validate(data)
            )
        except (json.JSONDecodeError, ValidationError) as e:
            raise IngestError(f"invalid JSON message: {e}") from e
        readings = body.readings if isinstance(body, IngestBatchIn) else [body]
        return [
            Item(
                measured_at=r.measured_at,
                values=r.values,
                payload=payload_from_text(r.payload_base64, r.payload_hex),
            )
            for r in readings
        ]
    if len(payload) < 5:
        raise IngestError("binary message needs a 4-byte timestamp and a payload")
    (ts,) = struct.unpack_from("<I", payload)
    return [Item(measured_at=datetime.fromtimestamp(ts, UTC), payload=bytes(payload[4:]))]


async def handle_message(
    session: AsyncSession, topic: str, payload: bytes, received_at: datetime | None = None
) -> IngestResult:
    m = TOPIC_RE.match(topic)
    if not m:
        raise IngestError(f"unexpected topic {topic!r}")
    device = await session.get(Device, uuid.UUID(m["device"]))
    if device is None or str(device.organisation_id) != m["org"]:
        raise IngestError("unknown device for this topic")
    return await store(session, device, parse_message(payload), "mqtt", received_at)


async def run(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    if settings.mqtt_ingest_password is None:
        raise SystemExit("MQTT_INGEST_PASSWORD is not set; MQTT ingest is disabled")
    if settings.mqtt_admin_password is not None:
        await DynsecProvisioner(settings).ensure_ingest_account()
    backoff = 1.0
    while True:
        try:
            async with aiomqtt.Client(
                settings.mqtt_host,
                settings.mqtt_port,
                username=settings.mqtt_ingest_user,
                password=settings.mqtt_ingest_password.get_secret_value(),
                identifier="ntn-ingest",
                clean_session=False,
            ) as client:
                await client.subscribe(UPLINK_PATTERN, qos=1)
                log.info("MQTT ingest subscribed to %s", UPLINK_PATTERN)
                backoff = 1.0
                async for msg in client.messages:
                    raw = msg.payload
                    data = raw if isinstance(raw, bytes) else str(raw).encode()
                    try:
                        async with sessionmaker() as session:
                            res = await handle_message(session, str(msg.topic), data)
                        log.debug("stored %s from %s", res.accepted, msg.topic)
                    except IngestError as e:
                        log.warning("rejected message on %s: %s", msg.topic, e)
        except aiomqtt.MqttError as e:
            log.warning("MQTT connection lost (%s); reconnecting in %.0f s", e, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60.0)
