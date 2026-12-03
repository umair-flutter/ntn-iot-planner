/** Minimal typed fetch wrapper for the backend REST API (`/api/v1`). */

export const API_BASE = '/api/v1';

export class ApiError extends Error {
  readonly status: number;
  readonly body: unknown;

  constructor(status: number, body: unknown) {
    super(apiErrorMessage(status, body));
    this.name = 'ApiError';
    this.status = status;
    this.body = body;
  }
}

function apiErrorMessage(status: number, body: unknown): string {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail) && detail[0] && typeof detail[0] === 'object') {
      const first = detail[0] as { msg?: string; loc?: unknown[] };
      const where = Array.isArray(first.loc) ? first.loc.slice(1).join('.') : '';
      return `${where ? `${where}: ` : ''}${first.msg ?? 'invalid request'}`;
    }
  }
  return `Request failed (HTTP ${status})`;
}

type Init = RequestInit & { token?: string | null };

export async function apiRequest<T>(path: string, init: Init = {}): Promise<T> {
  const { token, headers, ...rest } = init;
  const res = await fetch(`${API_BASE}${path}`, {
    ...rest,
    headers: {
      Accept: 'application/json',
      ...(rest.body && !(rest.body instanceof FormData)
        ? { 'Content-Type': 'application/json' }
        : {}),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...headers,
    },
  });
  if (res.status === 204) return undefined as T;
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as T;
}

export function apiGet<T>(path: string, init?: Init): Promise<T> {
  return apiRequest<T>(path, init);
}

export function apiPost<T>(path: string, data: unknown, init?: Init): Promise<T> {
  return apiRequest<T>(path, { ...init, method: 'POST', body: JSON.stringify(data) });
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

/** GET a file (e.g. CSV) and hand it to the browser as a download. */
export async function apiDownload(path: string, token: string | null): Promise<Response> {
  return fetch(`${API_BASE}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
}

export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
