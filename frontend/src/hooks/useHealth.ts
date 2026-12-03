import { useQuery } from '@tanstack/react-query';

import { ApiError, apiGet, type LiveHealth, type ReadyHealth } from '../api/client';

export function useLiveHealth() {
  return useQuery({
    queryKey: ['health', 'live'],
    queryFn: () => apiGet<LiveHealth>('/health/live'),
    refetchInterval: 30_000,
  });
}

/** Readiness returns 503 with a body when degraded; surface that body rather than an error. */
export function useReadyHealth() {
  return useQuery({
    queryKey: ['health', 'ready'],
    queryFn: async () => {
      try {
        return await apiGet<ReadyHealth>('/health/ready');
      } catch (err) {
        if (err instanceof ApiError && err.status === 503 && err.body) {
          return err.body as ReadyHealth;
        }
        throw err;
      }
    },
    refetchInterval: 30_000,
  });
}
