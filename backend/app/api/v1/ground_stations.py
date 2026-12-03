"""Ground station CRUD. Write endpoints will require a role once auth lands (Phase 6)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import GroundStation
from app.schemas.orbit import GroundStationIn, GroundStationOut, GroundStationPatch

router = APIRouter(prefix="/ground-stations", tags=["ground-stations"])


async def _require(session: SessionDep, gs_id: uuid.UUID) -> GroundStation:
    gs = await session.get(GroundStation, gs_id)
    if gs is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "ground station not found")
    return gs


@router.get("", response_model=list[GroundStationOut])
async def list_ground_stations(session: SessionDep) -> list[GroundStation]:
    rows = await session.execute(select(GroundStation).order_by(GroundStation.name))
    return list(rows.scalars())


@router.post("", response_model=GroundStationOut, status_code=status.HTTP_201_CREATED)
async def create_ground_station(body: GroundStationIn, session: SessionDep) -> GroundStation:
    # User-created stations are never examples; only the seed command sets is_example.
    gs = GroundStation(**body.model_dump(), is_example=False)
    session.add(gs)
    await session.commit()
    await session.refresh(gs)
    return gs


@router.get("/{gs_id}", response_model=GroundStationOut)
async def get_ground_station(gs_id: uuid.UUID, session: SessionDep) -> GroundStation:
    return await _require(session, gs_id)


@router.patch("/{gs_id}", response_model=GroundStationOut)
async def update_ground_station(
    gs_id: uuid.UUID, body: GroundStationPatch, session: SessionDep
) -> GroundStation:
    gs = await _require(session, gs_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is None and key != "notes":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{key} cannot be null")
        setattr(gs, key, value)
    await session.commit()
    await session.refresh(gs)
    return gs


@router.delete("/{gs_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_ground_station(gs_id: uuid.UUID, session: SessionDep) -> Response:
    gs = await _require(session, gs_id)
    await session.delete(gs)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
