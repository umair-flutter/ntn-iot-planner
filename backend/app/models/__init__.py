"""Import every model here so Alembic autogenerate sees the full metadata."""

from app.models.alert import AlertEvent, AlertKind, AlertRule
from app.models.auth import Invitation, Membership, RefreshToken, Role, User
from app.models.base import Base
from app.models.device import Device, Reading
from app.models.ground_station import GroundStation
from app.models.modem_profile import ModemProfile
from app.models.orbit import Constellation, Satellite, Tle, TleSource
from app.models.organisation import Organisation
from app.models.payload_schema import PayloadSchemaRecord

__all__ = [
    "AlertEvent",
    "AlertKind",
    "AlertRule",
    "Base",
    "Constellation",
    "Device",
    "GroundStation",
    "Invitation",
    "Membership",
    "ModemProfile",
    "Organisation",
    "PayloadSchemaRecord",
    "Reading",
    "RefreshToken",
    "Role",
    "Satellite",
    "Tle",
    "TleSource",
    "User",
]
