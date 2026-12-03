/**
 * Session handling. The access token lives only in memory; the refresh token is an
 * httpOnly cookie the browser sends to /api/v1/auth. On load we try a silent refresh,
 * and we refresh again shortly before the access token expires.
 */
import { useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import { ApiError, apiDownload, apiRequest, saveBlob } from '../api/client';
import type { Me, TokenResponse } from '../api/types';

type Status = 'loading' | 'anonymous' | 'authenticated';

export interface Api {
  get<T>(path: string): Promise<T>;
  post<T>(path: string, body?: unknown): Promise<T>;
  patch<T>(path: string, body: unknown): Promise<T>;
  put<T>(path: string, body: unknown): Promise<T>;
  del(path: string): Promise<void>;
  /** Download a file (e.g. CSV) with the session's token. */
  download(path: string, fallbackName: string): Promise<void>;
}

interface AuthState {
  status: Status;
  user: Me | null;
  login(email: string, password: string): Promise<Me>;
  register(body: {
    email: string;
    name: string;
    password: string;
    organisation_name?: string;
    invitation_token?: string;
  }): Promise<Me>;
  logout(): Promise<void>;
  reloadUser(): Promise<void>;
  api: Api;
}

const AuthContext = createContext<AuthState | null>(null);

let refreshing: Promise<TokenResponse | null> | null = null;

/** One refresh at a time, shared by everything that needs it. */
function refreshOnce(): Promise<TokenResponse | null> {
  refreshing ??= apiRequest<TokenResponse>('/auth/refresh', { method: 'POST' })
    .catch(() => null)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>('loading');
  const [user, setUser] = useState<Me | null>(null);
  const token = useRef<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const scheduled = useRef<() => void>(() => undefined);

  const accept = useCallback((t: TokenResponse | null) => {
    clearTimeout(timer.current);
    if (!t) {
      token.current = null;
      setUser(null);
      setStatus('anonymous');
      return null;
    }
    token.current = t.access_token;
    setUser(t.user);
    setStatus('authenticated');
    const ms = Date.parse(t.expires_at) - Date.now() - 60_000;
    timer.current = setTimeout(() => scheduled.current(), Math.max(ms, 5_000));
    return t.user;
  }, []);

  useEffect(() => {
    scheduled.current = () => void refreshOnce().then(accept);
    void refreshOnce().then(accept);
    return () => clearTimeout(timer.current);
  }, [accept]);

  const call = useCallback(
    async <T,>(path: string, init: RequestInit = {}): Promise<T> => {
      try {
        return await apiRequest<T>(path, { ...init, token: token.current });
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 401) throw e;
        const t = accept(await refreshOnce());
        if (!t) throw e;
        return apiRequest<T>(path, { ...init, token: token.current });
      }
    },
    [accept],
  );

  const api = useMemo<Api>(
    () => ({
      get: (p) => call(p),
      post: (p, body) =>
        call(p, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) }),
      patch: (p, body) => call(p, { method: 'PATCH', body: JSON.stringify(body) }),
      put: (p, body) => call(p, { method: 'PUT', body: JSON.stringify(body) }),
      del: (p) => call(p, { method: 'DELETE' }),
      async download(p, fallbackName) {
        let res = await apiDownload(p, token.current);
        if (res.status === 401 && accept(await refreshOnce())) {
          res = await apiDownload(p, token.current);
        }
        if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null));
        const cd = res.headers.get('Content-Disposition') ?? '';
        const name = /filename="([^"]+)"/.exec(cd)?.[1] ?? fallbackName;
        saveBlob(await res.blob(), name);
      },
    }),
    [call, accept],
  );

  const value = useMemo<AuthState>(
    () => ({
      status,
      user,
      api,
      async login(email, password) {
        const t = await apiRequest<TokenResponse>('/auth/login', {
          method: 'POST',
          body: JSON.stringify({ email, password }),
        });
        return accept(t)!;
      },
      async register(body) {
        const t = await apiRequest<TokenResponse>('/auth/register', {
          method: 'POST',
          body: JSON.stringify(body),
        });
        return accept(t)!;
      },
      async logout() {
        await apiRequest('/auth/logout', { method: 'POST' }).catch(() => undefined);
        accept(null);
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] === 'org' });
      },
      async reloadUser() {
        setUser(await call<Me>('/auth/me'));
      },
    }),
    [status, user, api, accept, call, queryClient],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth needs <AuthProvider>');
  return ctx;
}
