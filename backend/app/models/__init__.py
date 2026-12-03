"""Import every model here so Alembic autogenerate sees the full metadata."""

from app.models.base import Base
from app.models.ground_station import GroundStation
from app.models.modem_profile import ModemProfile
from app.models.orbit import Constellation, Satellite, Tle, TleSource
from app.models.organisation import Organisation
from app.models.payload_schema import PayloadSchemaRecord

__all__ = [
    "Base",
    "Constellation",
    "GroundStation",
    "ModemProfile",
    "Organisation",
    "PayloadSchemaRecord",
    "Satellite",
    "Tle",
    "TleSource",
]
