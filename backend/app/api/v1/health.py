from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from app import __version__
from app.core.config import Settings, get_settings
from app.services.health import DEFAULT_CHECKS, Check, run_checks

router = APIRouter(prefix="/health", tags=["health"])


class LiveResponse(BaseModel):
    status: Literal["ok"]
    app: str
    version: str
    environment: str


class ReadyResponse(BaseModel):
    status: Literal["ok", "degraded"]
    checks: dict[str, str]


def get_checks() -> dict[str, Check]:
    return DEFAULT_CHECKS


@router.get("/live", response_model=LiveResponse)
async def live(settings: Annotated[Settings, Depends(get_settings)]) -> LiveResponse:
    """Liveness: the process is up. Never touches dependencies."""
    return LiveResponse(
        status="ok", app=settings.app_name, version=__version__, environment=settings.environment
    )


@router.get(
    "/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse, "description": "A dependency is unavailable"}},
)
async def ready(
    response: Response, checks: Annotated[dict[str, Check], Depends(get_checks)]
) -> ReadyResponse:
    """Readiness: database and Redis reachable. Returns 503 if any check fails."""
    results = await run_checks(checks)
    healthy = all(v == "ok" for v in results.values())
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="ok" if healthy else "degraded", checks=results)
