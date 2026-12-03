"""Celery application. Beat drives scheduled jobs (TLE refresh, pass pre-computation).

Run locally:
    celery -A app.workers.celery_app worker --beat --loglevel=INFO
"""

from __future__ import annotations

from celery import Celery
from celery.schedules import schedule

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "ntn_iot_planner",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.tasks"],
)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    result_expires=3600,
    beat_schedule={
        "refresh-tles": {
            "task": "orbit.refresh_tles",
            "schedule": schedule(run_every=settings.tle_refresh_hours * 3600),
            # A missed run is simply skipped: the next one fetches the same data.
            "options": {"expires": settings.tle_refresh_hours * 3600 - 60},
        },
        "evaluate-alerts": {
            "task": "alerts.evaluate",
            "schedule": schedule(run_every=settings.alert_eval_seconds),
            "options": {"expires": settings.alert_eval_seconds},
        },
    },
)
