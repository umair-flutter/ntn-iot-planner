"""Import every model here so Alembic autogenerate sees the full metadata."""

from app.models.base import Base
from app.models.ground_station import GroundStation
from app.models.orbit import Constellation, Satellite, Tle, TleSource
from app.models.organisation import Organisation

__all__ = [
    "Base",
    "Constellation",
    "GroundStation",
    "Organisation",
    "Satellite",
    "Tle",
    "TleSource",
]
