import { keepPreviousData, useQuery } from '@tanstack/react-query';

import { apiGet, apiPost } from '../../api/client';
import type {
  ConstellationSummary,
  DelayModelResponse,
  GroundStation,
  ModemProfile,
  PassesResponse,
  PowerPlanResponse,
} from '../../api/types';
import { isRunnable, type PlannerParams } from './params';

export function useConstellations() {
  return useQuery({
    queryKey: ['constellations'],
    queryFn: () => apiGet<ConstellationSummary[]>('/constellations'),
    staleTime: 60_000,
  });
}

export function useModemProfiles() {
  return useQuery({
    queryKey: ['modem-profiles'],
    queryFn: () => apiGet<ModemProfile[]>('/modem-profiles'),
    staleTime: 60_000,
  });
}

export function useGroundStations() {
  return useQuery({
    queryKey: ['ground-stations'],
    queryFn: () => apiGet<GroundStation[]>('/ground-stations'),
    staleTime: 60_000,
  });
}

export function location(p: PlannerParams) {
  return {
    lat: p.lat,
    lon: p.lon,
    alt: p.alt,
    constellation: p.constellation,
    days: p.days,
    min_el: p.minEl,
  };
}

export function delayOptions(p: PlannerParams) {
  return {
    bundle: p.bundle,
    min_pass_duration_s: p.minPassS,
    session_s: p.sessionS,
    buffer_limit_messages: p.bufferLimit,
    ground_latency_s: p.groundLatencyS,
  };
}

export function usePasses(p: PlannerParams) {
  const qs = new URLSearchParams({
    lat: String(p.lat),
    lon: String(p.lon),
    alt: String(p.alt),
    constellation: p.constellation,
    days: String(p.days),
    min_el: String(p.minEl),
  });
  return useQuery({
    queryKey: ['passes', qs.toString()],
    queryFn: () => apiGet<PassesResponse>(`/passes?${qs.toString()}`),
    enabled: isRunnable(p),
    placeholderData: keepPreviousData,
    refetchInterval: 5 * 60_000,
  });
}

export function useDelayModel(p: PlannerParams) {
  const body = {
    ...location(p),
    readings_per_day: 1440 / p.intervalMin,
    options: delayOptions(p),
  };
  return useQuery({
    queryKey: ['delay-model', body],
    queryFn: () => apiPost<DelayModelResponse>('/delay-model', body),
    enabled: isRunnable(p),
    placeholderData: keepPreviousData,
  });
}

export function usePowerPlan(p: PlannerParams, modemId: string | undefined) {
  const body = {
    battery: {
      capacity_mah: p.capacityMah,
      derating_pct: p.deratingPct,
      sensor_charge_uah: p.sensorUah,
    },
    modem_profile_id: modemId,
    readings_per_day: 1440 / p.intervalMin,
    location: location(p),
    options: delayOptions(p),
    sweep_interval_min: [5, 10, 15, 30, 60, 120, 240, 360, 720, 1440],
  };
  return useQuery({
    queryKey: ['power-plan', body],
    queryFn: () => apiPost<PowerPlanResponse>('/power-plan', body),
    enabled: isRunnable(p) && Boolean(modemId),
    placeholderData: keepPreviousData,
  });
}
