"""Celery tasks."""

from __future__ import annotations

import logging
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from app.services.alerts.engine import evaluate_rules
from app.services.alerts.notify import Notifier
from app.services.orbit.refresh import refresh_all
from app.workers.celery_app import celery_app
from app.workers.runtime import Resources, run

logger = logging.getLogger(__name__)


@celery_app.task(name="system.ping")
def ping() -> dict[str, str]:
    """Round-trip check that the worker is consuming from the broker."""
    return {"status": "pong", "at": datetime.now(UTC).isoformat()}


@celery_app.task(name="orbit.refresh_tles")
def refresh_tles() -> dict[str, Any]:
    """Fetch new TLEs for every active CelesTrak satellite. Scheduled by beat."""

    async def _go(res: Resources) -> dict[str, Any]:
        return asdict(await refresh_all(res.session, res.celestrak))

    summary = run(_go)
    logger.info("TLE refresh: %s", summary)
    return summary


@celery_app.task(name="alerts.evaluate")
def evaluate_alerts() -> dict[str, Any]:
    """Evaluate every enabled alert rule. Scheduled by beat (ALERT_EVAL_SECONDS)."""

    async def _go(res: Resources) -> dict[str, Any]:
        s = await evaluate_rules(res.session, res.cache, res.settings, Notifier(res.settings))
        return asdict(s)

    summary = run(_go)
    if summary["opened"] or summary["resolved"]:
        logger.info("alerts: %s", summary)
    return summary
