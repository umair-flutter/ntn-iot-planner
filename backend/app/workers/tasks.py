"""Celery tasks."""

from __future__ import annotations

from datetime import UTC, datetime

from app.workers.celery_app import celery_app


@celery_app.task(name="system.ping")
def ping() -> dict[str, str]:
    """Round-trip check that the worker is consuming from the broker."""
    return {"status": "pong", "at": datetime.now(UTC).isoformat()}
