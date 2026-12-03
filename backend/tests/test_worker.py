from __future__ import annotations

from app.workers.celery_app import celery_app
from app.workers.tasks import ping


def test_celery_uses_utc_and_json() -> None:
    assert celery_app.conf.timezone == "UTC"
    assert celery_app.conf.accept_content == ["json"]


def test_ping_task_runs_eagerly() -> None:
    result = ping.apply().get()
    assert result["status"] == "pong"
    assert result["at"].endswith("+00:00")
