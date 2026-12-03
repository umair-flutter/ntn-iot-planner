"""Delay model, power plan and modem profiles. Delay and power are public (planner mode)."""

from __future__ import annotations

import math
import uuid

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import select

from app.api.deps import CacheDep, SessionDep, SettingsDep
from app.models import ModemProfile
from app.schemas.planning import (
    ContactOut,
    DelayModelIn,
    DelayModelOut,
    DelayOptionsIn,
    DelayStatsOut,
    ModemProfileIn,
    ModemProfileOut,
    PlanLocationIn,
    PowerBudgetOut,
    PowerPlanIn,
    PowerPlanOut,
    StationRef,
    SweepPoint,
)
from app.services.delay.model import DelayOptions, DelayResult
from app.services.orbit.repository import get_constellation
from app.services.planning import Geometry, compute_geometry, run_delay_models
from app.services.power.model import BatteryParams, ModemParams, power_budget

router = APIRouter(tags=["planning"])


def _options(o: DelayOptionsIn) -> DelayOptions:
    return DelayOptions(**o.model_dump())


def _stats(r: DelayResult) -> DelayStatsOut:
    return DelayStatsOut(**r.stats.__dict__)


def _sample(r: DelayResult, n: int) -> list[float]:
    delays = [d.delay_s for d in r.deliveries if d.delay_s is not None]
    if n == 0 or not delays:
        return []
    step = max(1, math.ceil(len(delays) / n))
    return [round(d, 1) for d in delays[::step]]


async def _geometry(
    body: PlanLocationIn, session: SessionDep, cache: CacheDep, settings: SettingsDep
) -> Geometry:
    c = await get_constellation(session, body.constellation)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "constellation not found")
    return await compute_geometry(
        session,
        cache,
        settings,
        c,
        latitude=body.lat,
        longitude=body.lon,
        altitude_m=body.alt,
        min_elevation_deg=body.min_el,
        days=body.days,
        start=body.start,
        ground_station_ids=None
        if body.ground_station_ids is None
        else [str(i) for i in body.ground_station_ids],
    )


def _warnings(g: Geometry) -> list[str]:
    w: list[str] = []
    if not g.stations:
        w.append("No ground stations selected: store-and-forward cannot deliver anything.")
    if any(s.is_example for s in g.stations):
        w.append("Uses EXAMPLE ground stations, not an operator's real network.")
    if g.stale_satellites:
        w.append(f"TLEs older than the stale threshold: {', '.join(g.stale_satellites)}.")
    if g.satellites_without_tle:
        w.append(f"Satellites without any TLE (ignored): {', '.join(g.satellites_without_tle)}.")
    if not g.device_passes:
        w.append("No satellite passes over this location in the window.")
    return w


@router.post("/delay-model", response_model=DelayModelOut)
async def delay_model(
    body: DelayModelIn, session: SessionDep, cache: CacheDep, settings: SettingsDep
) -> DelayModelOut:
    """Store-and-forward delivery delay vs a bent-pipe link for one device location."""
    g = await _geometry(body, session, cache, settings)
    cmp = run_delay_models(g, body.readings_per_day, _options(body.options))
    in_window = [p for p in g.device_passes if p.start < g.end]
    return DelayModelOut(
        start=g.start,
        end=g.end,
        horizon=g.horizon,
        readings_per_day=body.readings_per_day,
        store_and_forward=_stats(cmp.store_and_forward),
        bent_pipe=_stats(cmp.bent_pipe),
        sf_delays_s=_sample(cmp.store_and_forward, body.max_samples),
        bp_delays_s=_sample(cmp.bent_pipe, body.max_samples),
        device_passes=[ContactOut(**p.__dict__) for p in in_window],
        gs_contacts=[ContactOut(**c.__dict__) for c in g.gs_contacts if c.start < g.end],
        ground_stations=[
            StationRef(id=s.id, name=s.name, is_example=s.is_example) for s in g.stations
        ],
        warnings=_warnings(g),
        cached_geometry=g.cached,
    )


@router.post("/power-plan", response_model=PowerPlanOut)
async def power_plan(
    body: PowerPlanIn, session: SessionDep, cache: CacheDep, settings: SettingsDep
) -> PowerPlanOut:
    """Battery life at the chosen reporting rate, and a sweep over reporting intervals.

    Uses the delay model's real number of radio sessions per day (bundling and pass
    availability included) unless `sessions_per_day` is given.
    """
    if body.modem_profile_id is not None:
        profile = await session.get(ModemProfile, body.modem_profile_id)
        if profile is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "modem profile not found")
        modem = ModemParams(
            profile.tx_current_ma,
            profile.rx_current_ma,
            profile.sleep_current_ua,
            profile.attach_time_s,
            profile.session_time_s,
            profile.tx_duty,
        )
        name, is_example = profile.name, profile.is_example
    else:
        assert body.modem is not None
        modem = ModemParams(**body.modem.model_dump())
        name, is_example = "Custom modem parameters", False
    battery = BatteryParams(**body.battery.model_dump())
    options = _options(body.options)
    warnings: list[str] = []
    if is_example:
        warnings.append("Example modem values: replace with your modem's datasheet.")

    geometry = None
    if body.sessions_per_day is None:
        assert body.location is not None
        geometry = await _geometry(body.location, session, cache, settings)
        warnings += _warnings(geometry)

    def sessions_for(rpd: float) -> tuple[float, float | None, float | None]:
        if geometry is None:
            assert body.sessions_per_day is not None
            # Manual mode: sessions scale with readings, capped by the given value.
            return min(body.sessions_per_day, rpd), None, None
        sf = run_delay_models(geometry, rpd, options).store_and_forward.stats
        return sf.sessions_per_day, sf.median_delay_s, sf.p90_delay_s

    if body.sessions_per_day is not None:
        chosen_sessions = body.sessions_per_day
    else:
        chosen_sessions = sessions_for(body.readings_per_day)[0]
    budget = power_budget(
        modem, battery, sessions_per_day=chosen_sessions, readings_per_day=body.readings_per_day
    )

    sweep: list[SweepPoint] = []
    for minutes in sorted(set(body.sweep_interval_min)):
        rpd = 1440.0 / minutes
        s, med, p90 = sessions_for(rpd)
        b = power_budget(modem, battery, sessions_per_day=s, readings_per_day=rpd)
        sweep.append(
            SweepPoint(
                interval_min=minutes,
                readings_per_day=round(rpd, 4),
                sessions_per_day=s,
                battery_life_days=round(b.battery_life_days, 2),
                median_delay_s=med,
                p90_delay_s=p90,
            )
        )

    return PowerPlanOut(
        modem_name=name,
        modem_is_example=is_example,
        sessions_source="manual" if geometry is None else "delay_model",
        budget=PowerBudgetOut(**budget.__dict__, battery_life_years=budget.battery_life_years),
        sweep=sweep,
        warnings=warnings,
    )


# ---------- modem profiles ----------

profiles = APIRouter(prefix="/modem-profiles", tags=["modem-profiles"])


async def _profile(session: SessionDep, pid: uuid.UUID) -> ModemProfile:
    p = await session.get(ModemProfile, pid)
    if p is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "modem profile not found")
    return p


@profiles.get("", response_model=list[ModemProfileOut])
async def list_profiles(session: SessionDep) -> list[ModemProfile]:
    return list((await session.execute(select(ModemProfile).order_by(ModemProfile.name))).scalars())


@profiles.post("", response_model=ModemProfileOut, status_code=status.HTTP_201_CREATED)
async def create_profile(body: ModemProfileIn, session: SessionDep) -> ModemProfile:
    p = ModemProfile(**body.model_dump(), is_example=False)
    session.add(p)
    await session.commit()
    await session.refresh(p)
    return p


@profiles.get("/{pid}", response_model=ModemProfileOut)
async def get_profile(pid: uuid.UUID, session: SessionDep) -> ModemProfile:
    return await _profile(session, pid)


@profiles.put("/{pid}", response_model=ModemProfileOut)
async def update_profile(pid: uuid.UUID, body: ModemProfileIn, session: SessionDep) -> ModemProfile:
    p = await _profile(session, pid)
    for k, v in body.model_dump().items():
        setattr(p, k, v)
    p.is_example = False  # once edited, the values are the user's own
    await session.commit()
    await session.refresh(p)
    return p


@profiles.delete("/{pid}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_profile(pid: uuid.UUID, session: SessionDep) -> Response:
    await session.delete(await _profile(session, pid))
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
