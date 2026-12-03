from fastapi import APIRouter

from app.api.v1 import constellations, ground_stations, health, passes, planning

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(constellations.router)
api_router.include_router(ground_stations.router)
api_router.include_router(passes.router)
api_router.include_router(planning.router)
api_router.include_router(planning.profiles)
