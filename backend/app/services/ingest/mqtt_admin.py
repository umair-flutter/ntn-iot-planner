"""Per-device MQTT accounts through Mosquitto's dynamic security plugin.

Each device gets username = device id, password = its API key, and a role that may only
publish to ``orgs/{org}/devices/{device}/up``. The ingest service gets a role that may
subscribe to ``orgs/+/devices/+/up``. Commands go over ``$CONTROL/dynamic-security/v1``
with the broker's admin account.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any, Protocol

import aiomqtt

from app.core.config import Settings

log = logging.getLogger(__name__)

CONTROL = "$CONTROL/dynamic-security/v1"
UPLINK_PATTERN = "orgs/+/devices/+/up"


def device_topic(org_id: uuid.UUID, device_id: uuid.UUID) -> str:
    return f"orgs/{org_id}/devices/{device_id}/up"


class MqttProvisioner(Protocol):
    async def upsert_device(self, org_id: uuid.UUID, device_id: uuid.UUID, key: str) -> bool: ...
    async def delete_device(self, device_id: uuid.UUID) -> bool: ...


class NullProvisioner:
    """Used when no broker admin password is configured: MQTT ingest is then off."""

    async def upsert_device(self, org_id: uuid.UUID, device_id: uuid.UUID, key: str) -> bool:
        return False

    async def delete_device(self, device_id: uuid.UUID) -> bool:
        return False


class ProvisioningError(Exception):
    pass


class DynsecProvisioner:
    def __init__(self, settings: Settings, timeout_s: float = 5.0) -> None:
        assert settings.mqtt_admin_password is not None
        self._s = settings
        self._timeout = timeout_s

    async def _run(self, commands: list[dict[str, Any]]) -> list[dict[str, Any]]:
        assert self._s.mqtt_admin_password is not None
        async with aiomqtt.Client(
            self._s.mqtt_host,
            self._s.mqtt_port,
            username=self._s.mqtt_admin_user,
            password=self._s.mqtt_admin_password.get_secret_value(),
            identifier=f"ntn-admin-{uuid.uuid4().hex[:8]}",
            timeout=self._timeout,
        ) as client:
            await client.subscribe(f"{CONTROL}/response")
            await client.publish(CONTROL, json.dumps({"commands": commands}), qos=1)
            async with asyncio.timeout(self._timeout):
                async for msg in client.messages:
                    body = json.loads(bytes(msg.payload))
                    responses: list[dict[str, Any]] = body.get("responses", [])
                    return responses
        raise ProvisioningError("no response from broker")

    @staticmethod
    def _errors(responses: list[dict[str, Any]], ok: set[str] | None = None) -> list[str]:
        allowed = ok or set()
        return [
            f"{r.get('command')}: {r['error']}"
            for r in responses
            if r.get("error") and r["error"] not in allowed
        ]

    async def upsert_device(self, org_id: uuid.UUID, device_id: uuid.UUID, key: str) -> bool:
        user = str(device_id)
        role = f"device-{device_id}"
        try:
            # Delete-then-create keeps it idempotent (rotation, re-provisioning).
            await self._run(
                [
                    {"command": "deleteClient", "username": user},
                    {"command": "deleteRole", "rolename": role},
                ]
            )
            res = await self._run(
                [
                    {
                        "command": "createRole",
                        "rolename": role,
                        "acls": [
                            {
                                "acltype": "publishClientSend",
                                "topic": device_topic(org_id, device_id),
                                "priority": 0,
                                "allow": True,
                            }
                        ],
                    },
                    {
                        "command": "createClient",
                        "username": user,
                        "password": key,
                        "roles": [{"rolename": role, "priority": 0}],
                    },
                ]
            )
        except (aiomqtt.MqttError, TimeoutError, OSError, ProvisioningError):
            log.warning("MQTT provisioning for device %s failed", device_id, exc_info=True)
            return False
        errors = self._errors(res)
        if errors:
            log.warning("MQTT provisioning for device %s: %s", device_id, errors)
        return not errors

    async def delete_device(self, device_id: uuid.UUID) -> bool:
        try:
            await self._run(
                [
                    {"command": "deleteClient", "username": str(device_id)},
                    {"command": "deleteRole", "rolename": f"device-{device_id}"},
                ]
            )
        except (aiomqtt.MqttError, TimeoutError, OSError, ProvisioningError):
            log.warning("MQTT de-provisioning for device %s failed", device_id, exc_info=True)
            return False
        return True

    async def ensure_ingest_account(self) -> None:
        """Create (or reset) the ingest service account. Raises when the broker refuses."""
        assert self._s.mqtt_ingest_password is not None
        user, role = self._s.mqtt_ingest_user, "ntn-ingest"
        await self._run(
            [
                {"command": "deleteClient", "username": user},
                {"command": "deleteRole", "rolename": role},
            ]
        )
        res = await self._run(
            [
                {
                    "command": "createRole",
                    "rolename": role,
                    "acls": [
                        {
                            "acltype": "subscribePattern",
                            "topic": UPLINK_PATTERN,
                            "priority": 0,
                            "allow": True,
                        }
                    ],
                },
                {
                    "command": "createClient",
                    "username": user,
                    "password": self._s.mqtt_ingest_password.get_secret_value(),
                    "roles": [{"rolename": role, "priority": 0}],
                },
            ]
        )
        errors = self._errors(res)
        if errors:
            raise ProvisioningError("; ".join(errors))


def get_provisioner(settings: Settings) -> MqttProvisioner:
    if settings.mqtt_admin_password is None:
        return NullProvisioner()
    return DynsecProvisioner(settings)
