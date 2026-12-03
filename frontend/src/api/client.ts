/** Minimal typed fetch wrapper for the backend REST API (`/api/v1`). */

export const API_BASE = '/api/v1';

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, body: unknown) {
    super(`API request failed with status ${status}`);
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

export async function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  });
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export interface LiveHealth {
  status: 'ok';
  app: string;
  version: string;
  environment: string;
}

export interface ReadyHealth {
  status: 'ok' | 'degraded';
  checks: Record<string, string>;
}
