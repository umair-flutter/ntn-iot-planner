"""Alert delivery by email and signed webhook.

Webhooks: POST JSON with `X-NTN-Event` and `X-NTN-Signature: sha256=<hex HMAC of the
body with the rule's secret>`. Redirects are not followed. Unless WEBHOOK_ALLOW_PRIVATE is
set, URLs that resolve to private, loopback, link-local or otherwise internal addresses
are refused, so a webhook cannot be used to reach services inside the server's network.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import socket
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.config import Settings
from app.services.email import send_email

log = logging.getLogger(__name__)


class WebhookUrlError(ValueError):
    pass


def validate_webhook_url(url: str, *, production: bool) -> None:
    """Static checks at save time (no DNS)."""
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise WebhookUrlError("webhook URL must be an http(s) URL with a host")
    if production and parts.scheme != "https":
        raise WebhookUrlError("webhook URL must use https")
    if parts.username or parts.password:
        raise WebhookUrlError("webhook URL must not contain credentials")


def _is_internal(addr: str) -> bool:
    ip = ipaddress.ip_address(addr.split("%")[0])
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


async def resolve_public(host: str) -> None:
    """Raise WebhookUrlError if `host` resolves to any internal address."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as e:
        raise WebhookUrlError(f"cannot resolve {host}") from e
    if not infos or any(_is_internal(str(i[4][0])) for i in infos):
        raise WebhookUrlError(f"{host} resolves to an internal address")


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class Notification:
    event: str  # alert.triggered | alert.resolved | alert.test
    subject: str
    text: str
    payload: dict[str, Any]


@dataclass
class Delivery:
    channels: list[str]
    errors: list[str]


class Notifier:
    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        self.settings = settings
        self.http = http

    async def webhook(self, url: str, secret: str, n: Notification) -> None:
        validate_webhook_url(url, production=self.settings.is_production)
        host = urlsplit(url).hostname
        assert host
        if not self.settings.webhook_allow_private:
            await resolve_public(host)
        body = json.dumps({"event": n.event, **n.payload}, default=str).encode()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "ntn-iot-planner-alerts",
            "X-NTN-Event": n.event,
            "X-NTN-Signature": sign(secret, body),
        }
        client = self.http or httpx.AsyncClient()
        try:
            r = await client.post(
                url, content=body, headers=headers, timeout=10, follow_redirects=False
            )
        finally:
            if self.http is None:
                await client.aclose()
        if r.status_code >= 300:
            raise WebhookUrlError(f"webhook answered HTTP {r.status_code}")

    async def deliver(
        self, n: Notification, email_to: list[str], webhook_url: str | None, secret: str
    ) -> Delivery:
        d = Delivery(channels=[], errors=[])
        if email_to:
            if await send_email(self.settings, email_to, n.subject, n.text):
                d.channels.append("email")
            else:
                d.errors.append("email not sent (SMTP not configured or failed)")
        if webhook_url:
            try:
                await self.webhook(webhook_url, secret, n)
                d.channels.append("webhook")
            except (WebhookUrlError, httpx.HTTPError) as e:
                log.warning("webhook %s failed: %s", webhook_url, e)
                d.errors.append(f"webhook: {e}")
        return d
