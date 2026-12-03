import { useQuery } from '@tanstack/react-query';

import type {
  ConstellationSummary,
  Device,
  Invitation,
  Member,
  ModemProfile,
  PayloadSchemaRecord,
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
