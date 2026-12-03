import { describe, expect, it } from 'vitest';

import { cdfPoints } from '../src/features/planner/DelayChart';
import { compass, formatCountdown, formatDuration } from '../src/lib/format';
import { delay } from './fixtures/planner';

describe('format', () => {
  it.each([
    [0, '0 s'],
    [75, '1 min 15 s'],
    [5400, '1 h 30 min'],
    [90000, '1 d 1 h'],
    [null, '–'],
  ])('formatDuration(%s) = %s', (s, out) => expect(formatDuration(s)).toBe(out));

  it('formats countdowns', () => {
    expect(formatCountdown(123)).toBe('02:03');
    expect(formatCountdown(3723)).toBe('1:02:03');
  });

  it('maps azimuths to compass points', () => {
    expect(compass(0)).toBe('N');
    expect(compass(359)).toBe('N');
    expect(compass(90)).toBe('E');
    expect(compass(225)).toBe('SW');
  });
});

describe('cdfPoints', () => {
  it('reaches 100 % when every reading is delivered', () => {
    const pts = cdfPoints(delay.sf_delays_s, delay.store_and_forward);
    expect(pts[0]).toEqual([0, 0]);
    expect(pts.at(-1)).toEqual([10, 100]);
  });

  it('tops out at the delivered share when readings are lost', () => {
    const pts = cdfPoints(delay.bp_delays_s, delay.bent_pipe);
    expect(pts.at(-1)![1]).toBeCloseTo(30);
  });

  it('is empty with no samples', () => {
    expect(cdfPoints([], delay.bent_pipe)).toEqual([]);
  });
});
