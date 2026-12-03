import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from '../src/App';
import type { Device, Reading, TokenResponse } from '../src/api/types';
import { AuthProvider } from '../src/auth/AuthContext';
import { fromForm, toForm } from '../src/features/fleet/AlertsPage';
import {
  delayHistogram,
  numericFields,
  seriesFor,
  summarize,
} from '../src/features/fleet/deviceStats';
import { footprintsGeoJSON, tracksGeoJSON } from '../src/features/fleet/FleetMap';
import { circleRing, footprintRadiusKm } from '../src/lib/geo';
import { ThemeProvider } from '../src/lib/theme';
import { fixtureFor } from './fixtures/planner';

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
}));
vi.mock('maplibre-gl/dist/maplibre-gl.css', () => ({}));

const H = 3600;
const reading = (h: number, delayH: number, values: Reading['values']): Reading => ({
  measured_at: new Date(Date.now() - h * H * 1000).toISOString(),
  received_at: new Date(Date.now() - (h - delayH) * H * 1000).toISOString(),
  delay_s: delayH * H,
  values,
  source: 'simulator',
});

describe('device statistics', () => {
  const rows = [
    reading(3, 1, { temperature: 20, ok: true }),
    reading(2, 2, { temperature: 21, humidity: 40 }),
    reading(1, 4, { temperature: 22 }),
  ];
  it('finds numeric fields and orders series by time', () => {
    expect(numericFields(rows)).toEqual(['humidity', 'temperature']);
    expect(seriesFor(rows, 'temperature').map((p) => p[1])).toEqual([20, 21, 22]);
  });
  it('summarises and bins delays', () => {
    expect(summarize([H, 2 * H, 4 * H])).toEqual({
      count: 3,
      median: 2 * H,
      p90: 3.6 * H,
      max: 4 * H,
    });
    expect(summarize([]).median).toBeNull();
    const bins = delayHistogram([H, 2 * H, 4 * H], [2.5 * H, 2.5 * H]);
    expect(bins[0]?.label).toBe('0 h–1 h'); // 1 h bins up to 12 h
    expect(bins.reduce((a, b) => a + b.measuredPct, 0)).toBeCloseTo(100, 0);
    expect(bins.find((b) => b.fromH === 2)?.modelledPct).toBe(100);
    expect(delayHistogram([], [])).toEqual([]);
  });
});

describe('map geometry', () => {
  it('computes footprints like the backend', () => {
    expect(footprintRadiusKm(550, 10)).toBeCloseTo(1668, -1);
    const ring = circleRing(0, 179, 500);
    expect(ring[0]).toEqual(ring.at(-1));
    expect(Math.max(...ring.map((p) => p[0]))).toBeGreaterThan(180); // continuous, not wrapped
    const gs = {
      id: 'g',
      name: 'GS',
      latitude: 60,
      longitude: 10,
      altitude_m: 0,
      min_elevation_deg: 10,
      is_example: true,
      notes: null,
    };
    expect(footprintsGeoJSON([gs], null).features).toHaveLength(0);
    expect(footprintsGeoJSON([gs], 550).features).toHaveLength(1);
    const tracks = tracksGeoJSON({
      at: '',
      track_minutes: 90,
      satellites: [
        {
          satellite_id: 's',
          name: 'S',
          norad_id: 1,
          latitude: 0,
          longitude: 0,
          altitude_km: 550,
          tle_epoch: '',
          track: [
            [
              [0, 0],
              [1, 1],
            ],
            [
              [-179, 2],
              [-178, 3],
            ],
          ],
        },
      ],
    });
    expect(tracks.features).toHaveLength(2);
  });
});

describe('alert rule form', () => {
  it('shows hours for no-data rules and sends seconds', () => {
    const r = {
      name: 'quiet',
      kind: 'no_data' as const,
      device_id: null,
      field: 'x',
      operator: '>' as const,
      threshold: 7200,
      email_to: [],
      webhook_url: '',
      enabled: true,
    };
    expect(toForm(r).threshold).toBe(2);
    const sent = fromForm({ ...r, threshold: 2 });
    expect(sent).toMatchObject({ threshold: 7200, field: null, operator: null, webhook_url: null });
    const thr = fromForm({ ...r, kind: 'threshold', threshold: 30, field: 'temperature' });
    expect(thr).toMatchObject({ threshold: 30, field: 'temperature', operator: '>' });
  });
});

// ---------- pages ----------

const ORG = 'org-1';
const TOKEN: TokenResponse = {
  access_token: 'tok',
  token_type: 'bearer',
  expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
  user: {
    id: 'u1',
    email: 'ada@example.com',
    name: 'Ada',
    memberships: [
      { organisation_id: ORG, organisation_name: 'Lab', organisation_slug: 'lab', role: 'viewer' },
    ],
  },
};
const DEVICE: Device = {
  id: 'd1',
  organisation_id: ORG,
  name: 'sim-01 Barcelona',
  external_id: null,
  description: null,
  payload_schema_id: null,
  constellation_id: 'c-test',
  modem_profile_id: null,
  latitude: 41.4,
  longitude: 2.2,
  altitude_m: 0,
  reporting_interval_s: 3600,
  battery_capacity_mah: null,
  is_simulated: true,
  api_key_prefix: 'abc',
  last_measured_at: new Date(Date.now() - 2 * H * 1000).toISOString(),
  last_received_at: new Date(Date.now() - H * 1000).toISOString(),
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
  mqtt_topic: 't',
};

beforeEach(() => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input);
    const json = (b: unknown, status = 200) =>
      new Response(JSON.stringify(b), { status, headers: { 'Content-Type': 'application/json' } });
    if (url.endsWith('/auth/refresh')) return json(TOKEN);
    if (url.endsWith(`/orgs/${ORG}/devices`)) return json([DEVICE]);
    if (url.includes('/readings?')) {
      return json([reading(3, 2, { temperature: 20 }), reading(2, 3, { temperature: 21 })]);
    }
    if (url.includes('/alert-events')) {
      return json([
        {
          id: 'e1',
          rule_id: 'r1',
          rule_name: 'Quiet device',
          device_id: 'd1',
          device_name: DEVICE.name,
          device_simulated: true,
          started_at: new Date().toISOString(),
          resolved_at: null,
          message: 'sim-01 Barcelona: last data 14.0 h ago',
          value: 50400,
          notified: ['email'],
          last_error: null,
        },
      ]);
    }
    if (url.endsWith('/constellations')) {
      return json([{ id: 'c-test', name: 'Test constellation', slug: 'test' }]);
    }
    if (url.includes('/positions')) {
      return json({
        at: new Date().toISOString(),
        track_minutes: 90,
        satellites: [
          {
            satellite_id: 's1',
            name: 'TESTSAT-1',
            norad_id: 1,
            latitude: 12.5,
            longitude: -3.25,
            altitude_km: 550,
            tle_epoch: new Date().toISOString(),
            track: [
              [
                [0, 0],
                [1, 1],
              ],
            ],
          },
        ],
      });
    }
    if (url.endsWith('/delay-model')) return json(fixtureFor('/api/v1/delay-model'));
    if (/\/(ground-stations|payload-schemas|modem-profiles)$/.test(url)) return json([]);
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

describe('fleet pages', () => {
  it('dashboard shows freshness, open alerts and live satellites', async () => {
    renderAt(`/app/${ORG}`);
    const summary = await screen.findByRole('list', { name: 'Fleet summary' });
    expect(await within(summary).findByText('Open alerts')).toBeInTheDocument();
    expect(await screen.findByText('sim-01 Barcelona: last data 14.0 h ago')).toBeInTheDocument();
    expect(screen.getByText(/built-in simulator/)).toBeInTheDocument();
    expect(await screen.findByText('TESTSAT-1')).toBeInTheDocument(); // positions table
    expect(screen.getByText(/map could not be loaded/i)).toBeInTheDocument(); // no WebGL
  });

  it('device page compares measured delay with the model', async () => {
    renderAt(`/app/${ORG}/devices/d1`);
    expect(await screen.findByRole('heading', { name: /sim-01 Barcelona/ })).toBeInTheDocument();
    expect(
      await screen.findByRole('img', { name: /measured delivery delays compared/i }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole('img', { name: /temperature over time, 2 readings/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Download CSV' })).toBeInTheDocument();
    expect(await screen.findByText(/Contacts in this period/)).toBeInTheDocument();
  });
});
