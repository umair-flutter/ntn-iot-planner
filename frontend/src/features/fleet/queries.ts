import { useQuery } from '@tanstack/react-query';

import type {
  AlertEvent,
  AlertRule,
  ConstellationSummary,
  DelayModelResponse,
  Device,
  GroundStation,
  Invitation,
  Member,
  ModemProfile,
  PayloadSchemaRecord,
  PositionsResponse,
  Reading,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';

export function useDevices(orgId: string, refetchMs?: number) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'devices'],
    queryFn: () => api.get<Device[]>(`/orgs/${orgId}/devices`),
    refetchInterval: refetchMs,
  });
}

/** Readings of one device over the last `days` days (by measurement time). */
export function useReadings(orgId: string, deviceId: string | undefined, days: number) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'readings', deviceId, days],
    queryFn: () => {
      const start = new Date(Date.now() - days * 86_400_000).toISOString();
      return api.get<Reading[]>(
        `/orgs/${orgId}/devices/${deviceId}/readings?start=${encodeURIComponent(start)}&limit=10000`,
      );
    },
    enabled: Boolean(deviceId),
    refetchInterval: 60_000,
  });
}

export function useMembers(orgId: string) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'members'],
    queryFn: () => api.get<Member[]>(`/orgs/${orgId}/members`),
  });
}

export function useInvitations(orgId: string, enabled: boolean) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'invitations'],
    queryFn: () => api.get<Invitation[]>(`/orgs/${orgId}/invitations`),
    enabled,
  });
}

/** Shared reference data (constellations, schemas, modem profiles) for device forms. */
export function useReferenceData() {
  const { api } = useAuth();
  const constellations = useQuery({
    queryKey: ['constellations'],
    queryFn: () => api.get<ConstellationSummary[]>('/constellations'),
    staleTime: 60_000,
  });
  const schemas = useQuery({
    queryKey: ['payload-schemas'],
    queryFn: () => api.get<PayloadSchemaRecord[]>('/payload-schemas'),
    staleTime: 60_000,
  });
  const modems = useQuery({
    queryKey: ['modem-profiles'],
    queryFn: () => api.get<ModemProfile[]>('/modem-profiles'),
    staleTime: 60_000,
  });
  return {
    constellations: constellations.data ?? [],
    schemas: schemas.data ?? [],
    modems: modems.data ?? [],
  };
}

/** Live satellite positions and 90-minute ground tracks, refreshed every 10 s. */
export function usePositions(constellationId: string | null | undefined) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['positions', constellationId],
    queryFn: () => api.get<PositionsResponse>(`/constellations/${constellationId}/positions`),
    enabled: Boolean(constellationId),
    refetchInterval: 10_000,
    staleTime: 5_000,
  });
}

export function useGroundStations() {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['ground-stations'],
    queryFn: () => api.get<GroundStation[]>('/ground-stations'),
    staleTime: 60_000,
  });
}

export function useAlertRules(orgId: string) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'alert-rules'],
    queryFn: () => api.get<AlertRule[]>(`/orgs/${orgId}/alert-rules`),
  });
}

export function useAlertEvents(orgId: string, openOnly = false) {
  const { api } = useAuth();
  return useQuery({
    queryKey: ['org', orgId, 'alert-events', openOnly],
    queryFn: () =>
      api.get<AlertEvent[]>(`/orgs/${orgId}/alert-events?open_only=${openOnly}&limit=200`),
    refetchInterval: 60_000,
  });
}

/** Modelled delay and contacts for a device's location over the last `days` days. */
export function useDeviceModel(device: Device | undefined, days: number) {
  const { api } = useAuth();
  const ok = Boolean(
    device?.constellation_id && device.latitude !== null && device.longitude !== null,
  );
  return useQuery({
    queryKey: [
      'device-model',
      device?.id,
      device?.constellation_id,
      device?.latitude,
      device?.longitude,
      device?.reporting_interval_s,
      days,
    ],
    queryFn: () => {
      const d = device!;
      // Start on a whole hour so the server's geometry cache can be reused.
      const start = new Date(Math.floor((Date.now() - days * 86_400_000) / 3_600_000) * 3_600_000);
      return api.post<DelayModelResponse>('/delay-model', {
        lat: d.latitude,
        lon: d.longitude,
        alt: d.altitude_m,
        constellation: d.constellation_id,
        days,
        min_el: 15,
        start: start.toISOString(),
        readings_per_day: Math.min(1440, 86400 / d.reporting_interval_s),
        max_samples: 5000,
      });
    },
    enabled: ok,
    staleTime: 10 * 60_000,
  });
}
