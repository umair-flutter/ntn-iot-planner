import type { Reading } from '../../api/types';

/** Value names that hold numbers in at least one reading, sorted. */
export function numericFields(readings: Reading[]): string[] {
  const names = new Set<string>();
  for (const r of readings) {
    for (const [k, v] of Object.entries(r.values)) {
      if (typeof v === 'number') names.add(k);
    }
  }
  return [...names].sort();
}

/** [time ms, value] pairs for one field, oldest first. */
export function seriesFor(readings: Reading[], field: string): [number, number][] {
  const pts: [number, number][] = [];
  for (const r of readings) {
    const v = r.values[field];
    if (typeof v === 'number') pts.push([Date.parse(r.measured_at), v]);
  }
  return pts.sort((a, b) => a[0] - b[0]);
}

export function quantile(sorted: number[], q: number): number | null {
  if (!sorted.length) return null;
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos);
  const hi = Math.ceil(pos);
  const a = sorted[lo]!;
  const b = sorted[hi]!;
  return a + (b - a) * (pos - lo);
}

export interface DelaySummary {
  count: number;
  median: number | null;
  p90: number | null;
  max: number | null;
}

export function summarize(delaysS: number[]): DelaySummary {
  const s = [...delaysS].sort((a, b) => a - b);
  return {
    count: s.length,
    median: quantile(s, 0.5),
    p90: quantile(s, 0.9),
    max: s.at(-1) ?? null,
  };
}

export interface HistogramBin {
  label: string; // e.g. "2-3 h"
  fromH: number;
  measuredPct: number;
  modelledPct: number;
}

/** Shared bins (hours) for measured and modelled delays, as % of each set. */
export function delayHistogram(measuredS: number[], modelledS: number[]): HistogramBin[] {
  const all = [...measuredS, ...modelledS];
  if (!all.length) return [];
  const maxH = Math.max(...all) / 3600;
  const width = maxH <= 3 ? 0.25 : maxH <= 12 ? 1 : maxH <= 36 ? 2 : 6;
  const n = Math.max(1, Math.ceil((maxH + 1e-9) / width));
  const count = (xs: number[]) => {
    const c = new Array<number>(n).fill(0);
    for (const s of xs) {
      const i = Math.min(n - 1, Math.floor(s / 3600 / width));
      c[i] = (c[i] ?? 0) + 1;
    }
    return c.map((v) => (xs.length ? (100 * v) / xs.length : 0));
  };
  const m = count(measuredS);
  const p = count(modelledS);
  const fmt = (h: number) => (width < 1 ? `${Math.round(h * 60)} min` : `${h} h`);
  return m.map((v, i) => ({
    label: `${fmt(i * width)}–${fmt((i + 1) * width)}`,
    fromH: i * width,
    measuredPct: Math.round(v * 10) / 10,
    modelledPct: Math.round((p[i] ?? 0) * 10) / 10,
  }));
}
