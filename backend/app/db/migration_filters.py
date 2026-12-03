"""Objects Alembic autogenerate should not manage."""

from __future__ import annotations

from typing import Any


def include_object(
    obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any
) -> bool:
    # TimescaleDB creates "<table>_<time column>_idx" when a hypertable is created.
    return not (
        type_ == "index" and reflected and compare_to is None and name == "readings_measured_at_idx"
    )
