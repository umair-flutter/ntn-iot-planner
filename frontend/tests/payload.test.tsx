import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  decodeDefinition,
  encodeDefinition,
  EXAMPLE,
  packedSize,
  type DesignResponse,
} from '../src/features/payload/model';
import { PayloadPage } from '../src/pages/PayloadPage';

describe('payload model', () => {
  it('round-trips a schema (with non-ASCII units) through the URL', () => {
    expect(decodeDefinition(encodeDefinition(EXAMPLE))).toEqual(EXAMPLE);
  });

  it('rejects garbage', () => {
    expect(decodeDefinition('!!!')).toBeNull();
    expect(decodeDefinition(null)).toBeNull();
  });

  it('computes the packed size locally', () => {
    expect(packedSize(EXAMPLE)).toBe(1 + 2 + 1 + 2 + 1);
  });
});

const design: DesignResponse = {
  packed_bytes: 7,
  json_bytes: 70,
  cbor_bytes: 45,
  layout: [
    {
      name: 'temperature',
      type: 'i16',
      offset: 1,
      size: 2,
      physical_min: -327.68,
      physical_max: 327.67,
      resolution: 0.01,
    },
  ],
  sample: { temperature: 21.5 },
  packed_hex: '01660800',
  max_payload_bytes: 50,
  warnings: ['JSON is 70 bytes, over your limit of 50 bytes.'],
  files: [
    { language: 'c', filename: 'env_sensor_payload.h', code: '#define ENV_SENSOR_PAYLOAD_SIZE 7u' },
    { language: 'python', filename: 'env_sensor_payload.py', code: 'SIZE = 7' },
    { language: 'typescript', filename: 'env_sensor_payload.ts', code: 'export const X = 7;' },
  ],
};

let bodies: unknown[] = [];
beforeEach(() => {
  bodies = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (_url, init) => {
    bodies.push(JSON.parse(String(init?.body)));
    return new Response(JSON.stringify(design), {
      headers: { 'Content-Type': 'application/json' },
    });
  });
});

function renderPage(url = '/payload') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <PayloadPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('PayloadPage', () => {
  it('shows sizes, the limit warning and generated code', async () => {
    renderPage('/payload?max=50');
    expect(await screen.findByText('45 bytes')).toBeInTheDocument();
    expect(screen.getByText(/over your limit of 50 bytes/)).toBeInTheDocument();
    expect(screen.getByText('▲ over limit ·')).toBeInTheDocument();
    expect(screen.getByText('#define ENV_SENSOR_PAYLOAD_SIZE 7u')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'Python' }));
    expect(screen.getByText('SIZE = 7')).toBeInTheDocument();
    expect(bodies[0]).toMatchObject({ max_payload_bytes: 50, definition: { name: 'env_sensor' } });
  });

  it('adds a field and updates the local size at once', async () => {
    renderPage();
    expect(screen.getByText(/^7 bytes/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: '+ Add field' }));
    expect(screen.getByText(/^9 bytes/)).toBeInTheDocument(); // new u16
    await waitFor(() =>
      expect(bodies.at(-1)).toMatchObject({
        definition: {
          fields: expect.arrayContaining([expect.objectContaining({ name: 'field_5' })]),
        },
      }),
    );
  });
});
