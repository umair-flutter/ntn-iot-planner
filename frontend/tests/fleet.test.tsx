import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from '../src/App';
import type { Device, TokenResponse } from '../src/api/types';
import { AuthProvider } from '../src/auth/AuthContext';
import { freshness, relativeAge } from '../src/lib/freshness';
import { ThemeProvider } from '../src/lib/theme';

vi.mock('../src/viz/EChart', async (orig) => ({
  ...(await orig<typeof import('../src/viz/EChart')>()),
  EChart: ({ label }: { label: string }) => <div role="img" aria-label={label} />,
}));
vi.mock('maplibre-gl', () => ({
  Map: class {
    constructor() {
      throw new Error('no WebGL in tests');
    }
  },
  Marker: class {},
  Popup: class {},
}));
vi.mock('maplibre-gl/dist/maplibre-gl.css', () => ({}));

const ORG = 'org-1';
const TOKEN: TokenResponse = {
  access_token: 'tok-1',
  token_type: 'bearer',
  expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
  user: {
    id: 'u1',
    email: 'ada@example.com',
    name: 'Ada',
    memberships: [
      { organisation_id: ORG, organisation_name: 'Lab', organisation_slug: 'lab', role: 'owner' },
    ],
  },
};
const DEVICE: Device = {
  id: 'd1',
  organisation_id: ORG,
  name: 'probe-1',
  external_id: null,
  description: null,
  payload_schema_id: null,
  constellation_id: null,
  modem_profile_id: null,
  latitude: 41.4,
  longitude: 2.2,
  altitude_m: 0,
  reporting_interval_s: 3600,
  battery_capacity_mah: null,
  is_simulated: true,
  api_key_prefix: 'abcdef123456',
  last_measured_at: new Date(Date.now() - 2 * 3600_000).toISOString(),
  last_received_at: new Date(Date.now() - 3600_000).toISOString(),
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  mqtt_topic: `orgs/${ORG}/devices/d1/up`,
};

let signedIn = false;
let calls: { method: string; url: string; auth: string | null; body: unknown }[] = [];
let devices: Device[] = [];

function json(body: unknown, status = 200) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

beforeEach(() => {
  signedIn = false;
  calls = [];
  devices = [DEVICE];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const body = init?.body ? JSON.parse(String(init.body)) : null;
    calls.push({ method, url, auth: headers.Authorization ?? null, body });
    if (url.endsWith('/auth/refresh'))
      return signedIn ? json(TOKEN) : json({ detail: 'no session' }, 401);
    if (url.endsWith('/auth/login')) {
      signedIn = true;
      return json(TOKEN);
    }
    if (url.endsWith(`/orgs/${ORG}/devices`) && method === 'POST') {
      const d = {
        ...DEVICE,
        id: 'd2',
        name: body.name,
        is_simulated: false,
        last_received_at: null,
      };
      devices = [...devices, d];
      return json(
        { device: d, api_key: 'ntn_secretkey', mqtt_username: 'd2', mqtt_provisioned: true },
        201,
      );
    }
    if (url.endsWith(`/orgs/${ORG}/devices`)) return json(devices);
    if (/\/(constellations|payload-schemas|modem-profiles)$/.test(url)) return json([]);
    return json({ detail: 'not found' }, 404);
  });
});

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <ThemeProvider>
          <MemoryRouter initialEntries={[url]}>
            <App />
          </MemoryRouter>
        </ThemeProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe('freshness', () => {
  const now = Date.parse('2026-06-01T12:00:00Z');
  const ago = (h: number) => new Date(now - h * 3600_000).toISOString();
  it('allows the interval plus 12 h before data is late', () => {
    expect(freshness(null, 3600, now)).toBe('never');
    expect(freshness(ago(12.9), 3600, now)).toBe('fresh');
    expect(freshness(ago(14), 3600, now)).toBe('late');
    expect(freshness(ago(27), 3600, now)).toBe('stale');
    expect(relativeAge(ago(3), now)).toBe('3.0 h ago');
  });
});

describe('fleet', () => {
  it('sends anonymous visitors to sign in, then to their organisation', async () => {
    const user = userEvent.setup();
    renderAt('/app');
    expect(await screen.findByRole('heading', { name: /sign in/i })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/email/i), 'ada@example.com');
    await user.type(screen.getByLabelText(/password/i), 'a long enough password');
    await user.click(screen.getByRole('button', { name: /sign in/i }));
    expect(await screen.findByRole('link', { name: 'probe-1' })).toBeInTheDocument();
    expect(screen.getByText('◇ Simulated')).toBeInTheDocument();
    const deviceCall = calls.find((c) => c.url.endsWith(`/orgs/${ORG}/devices`));
    expect(deviceCall?.auth).toBe('Bearer tok-1');
  });

  it('creates a device and shows its key once', async () => {
    signedIn = true;
    const user = userEvent.setup();
    renderAt(`/app/${ORG}/devices`);
    await user.click(await screen.findByRole('button', { name: /add device/i }));
    await user.type(screen.getByLabelText(/^name/i), 'probe-2');
    await user.click(screen.getByRole('button', { name: /create device/i }));
    const reveal = await screen.findByRole('heading', { name: /api key for probe-2/i });
    const card = reveal.closest('section')!;
    expect(within(card).getByText('ntn_secretkey')).toBeInTheDocument();
    expect(within(card).getByText(/shown only once/i)).toBeInTheDocument();
    const post = calls.find((c) => c.method === 'POST' && c.url.endsWith('/devices'));
    expect(post?.body).toMatchObject({ name: 'probe-2' });
    await user.click(within(card).getByRole('button', { name: /i have stored the key/i }));
    expect(screen.queryByText('ntn_secretkey')).not.toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'probe-2' })).toBeInTheDocument();
    expect(screen.getAllByText('No data').length).toBeGreaterThan(0);
  });
});
