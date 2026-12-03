"""Import every model here so Alembic autogenerate sees the full metadata."""

from app.models.base import Base
from app.models.organisation import Organisation

__all__ = ["Base", "Organisation"]
