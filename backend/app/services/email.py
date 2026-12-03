"""Outgoing email over SMTP. Without SMTP_HOST configured, messages are only logged."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings

log = logging.getLogger(__name__)


def _send_sync(settings: Settings, to: list[str], subject: str, body: str) -> None:
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = ", ".join(to)
    msg["Subject"] = subject
    msg.set_content(body)
    assert settings.smtp_host
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(msg)


async def send_email(settings: Settings, to: list[str], subject: str, body: str) -> bool:
    """Returns True if the message was handed to an SMTP server."""
    if not settings.smtp_host:
        log.info("email (SMTP not configured, not sent) to=%s subject=%s", to, subject)
        return False
    try:
        await asyncio.to_thread(_send_sync, settings, to, subject, body)
    except (OSError, smtplib.SMTPException):
        log.exception("sending email to %s failed", to)
        return False
    return True
