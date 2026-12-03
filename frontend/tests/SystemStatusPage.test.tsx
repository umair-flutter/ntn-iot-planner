import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { SystemStatusPage } from '../src/pages/SystemStatusPage';

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <SystemStatusPage />
    </QueryClientProvider>,
  );
}

describe('SystemStatusPage', () => {
  it('shows API version and a degraded dependency from a 503 readiness response', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith('/health/live')) {
        return jsonResponse(200, { status: 'ok', app: 'x', version: '0.1.0', environment: 'test' });
      }
      return jsonResponse(503, {
        status: 'degraded',
        checks: { database: 'ok', redis: 'error: ConnectionError' },
      });
    });

    renderPage();

    expect(await screen.findByText('v0.1.0 · test')).toBeInTheDocument();
    expect(await screen.findByText('error: ConnectionError')).toBeInTheDocument();
    expect(screen.getByText('database')).toBeInTheDocument();
  });

  it('shows unreachable when the API is down', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(jsonResponse(502, null));
    renderPage();
    expect(await screen.findByText('Unreachable')).toBeInTheDocument();
  });
});
