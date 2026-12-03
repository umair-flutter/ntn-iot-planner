from fastapi import APIRouter, Depends

from app.api.auth_deps import reference_writer
from app.api.v1 import (
    alerts,
    auth,
    constellations,
    devices,
    export,
    ground_stations,
    health,
    ingest,
    orgs,
    passes,
    payload,
    planning,
)

api_router = APIRouter()
reference = [Depends(reference_writer)]
api_router.include_router(health.router)
api_router.include_router(constellations.router, dependencies=reference)
api_router.include_router(ground_stations.router, dependencies=reference)
api_router.include_router(passes.router)
api_router.include_router(planning.router)
api_router.include_router(planning.profiles, dependencies=reference)
api_router.include_router(payload.router)
api_router.include_router(payload.schemas, dependencies=reference)
api_router.include_router(auth.router)
api_router.include_router(orgs.router)
api_router.include_router(orgs.invitations)
api_router.include_router(devices.router)
api_router.include_router(ingest.router)
api_router.include_router(alerts.router)
api_router.include_router(export.router)
