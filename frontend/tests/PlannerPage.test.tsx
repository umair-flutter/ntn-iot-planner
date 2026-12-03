import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { ThemeProvider } from '../src/lib/theme';
import { PlannerPage } from '../src/pages/PlannerPage';
import { fixtureFor } from './fixtures/planner';

// Charts and the map need canvas/WebGL; their data is covered by tables and unit tests.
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

let calls: { url: string; body: unknown }[] = [];

beforeEach(() => {
  calls = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input);
    calls.push({ url, body: init?.body ? JSON.parse(String(init.body)) : null });
    const body = fixtureFor(url);
    return new Response(JSON.stringify(body), {
      status: body === null ? 404 : 200,
      headers: { 'Content-Type': 'application/json' },
    });
  });
});

function renderAt(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ThemeProvider>
        <MemoryRouter initialEntries={[url]}>
          <PlannerPage />
        </MemoryRouter>
      </ThemeProvider>
    </QueryClientProvider>,
  );
}

describe('PlannerPage', () => {
  it('picks the first constellation and shows the plan', async () => {
    renderAt('/');
    expect(await screen.findByText('4 h 30 min')).toBeInTheDocument(); // S&F median
    expect(screen.getByText('6.8 years')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Passes (1)' })).toBeInTheDocument();
    const table = screen.getByRole('table', { name: /passes over the device/i });
    expect(within(table).getByText('TESTSAT-1')).toBeInTheDocument();
    // Example data is labelled as such.
    expect(screen.getByText(/examples, not an operator network/)).toBeInTheDocument();
    expect(screen.getByText(/Example modem values/)).toBeInTheDocument();
  });

  it('sends the URL parameters to the API', async () => {
    renderAt('/?c=test-constellation&lat=-10.5&lon=20&every=15&bundle=0');
    await screen.findByText('4 h 30 min');
    const delayCall = calls.find((c) => c.url.endsWith('/delay-model'));
    expect(delayCall?.body).toMatchObject({
      lat: -10.5,
      lon: 20,
      constellation: 'test-constellation',
      readings_per_day: 96,
      options: { bundle: false },
    });
  });

  it('falls back to coordinate inputs when the map cannot load', async () => {
    renderAt('/?c=test-constellation');
    expect(await screen.findByText(/map could not be loaded/i)).toBeInTheDocument();
    const lat = screen.getByRole('spinbutton', { name: /Latitude/ });
    await userEvent.clear(lat);
    await userEvent.type(lat, '12');
    expect(
      (screen.getByRole('form', { name: 'Planner inputs' }) as HTMLFormElement).checkValidity(),
    ).toBe(true);
    await userEvent.click(screen.getByRole('button', { name: 'Run plan' }));
    await waitFor(() => expect(calls.some((c) => c.url.includes('lat=12'))).toBe(true));
  });
});
