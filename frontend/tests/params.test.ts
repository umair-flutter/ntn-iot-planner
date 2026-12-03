import { describe, expect, it } from 'vitest';

import { DEFAULTS, decodeParams, encodeParams, isRunnable } from '../src/features/planner/params';

describe('planner URL params', () => {
  it('round-trips every field through the query string', () => {
    const p = {
      ...DEFAULTS,
      lat: -33.86,
      lon: 151.2,
      constellation: 'sateliot',
      intervalMin: 15,
      bundle: false,
      bufferLimit: 50,
      modem: '0b8f6c1e-7d3a-4c55-9a8e-2f4b6d1c9e00',
      tz: 'utc' as const,
    };
    expect(decodeParams(encodeParams(p))).toEqual(p);
  });

  it('falls back to defaults for garbage and out-of-range values', () => {
    const p = decodeParams(new URLSearchParams('lat=999&lon=abc&days=-1&tz=mars'));
    expect(p.lat).toBe(DEFAULTS.lat);
    expect(p.lon).toBe(DEFAULTS.lon);
    expect(p.days).toBe(DEFAULTS.days);
    expect(p.tz).toBe(DEFAULTS.tz);
  });

  it('is runnable only with a constellation', () => {
    expect(isRunnable(DEFAULTS)).toBe(false);
    expect(isRunnable({ ...DEFAULTS, constellation: 'x' })).toBe(true);
  });
});
