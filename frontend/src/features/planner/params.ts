/**
 * Planner state <-> URL query string. The URL is the source of truth, so any result
 * can be shared by copying the link. Unknown or out-of-range values fall back to
 * defaults instead of breaking the page.
 */

export interface PlannerParams {
  lat: number;
  lon: number;
  alt: number;
  constellation: string;
  days: number;
  minEl: number;
  intervalMin: number; // reporting interval
  bundle: boolean;
  minPassS: number;
  sessionS: number;
  bufferLimit: number | null;
  groundLatencyS: number;
  capacityMah: number;
  deratingPct: number;
  sensorUah: number;
  modem: string; // modem profile id, or '' for the first available
  tz: 'local' | 'utc';
}

export const DEFAULTS: PlannerParams = {
  lat: 41.39,
  lon: 2.17,
  alt: 50,
  constellation: '',
  days: 3,
  minEl: 15,
  intervalMin: 60,
  bundle: true,
  minPassS: 60,
  sessionS: 30,
  bufferLimit: null,
  groundLatencyS: 0,
  capacityMah: 3400,
  deratingPct: 20,
  sensorUah: 20,
  modem: '',
  tz: 'local',
};

type NumKey = {
  [K in keyof PlannerParams]: PlannerParams[K] extends number ? K : never;
}[keyof PlannerParams];

/** [query key, min, max] for numeric fields. */
const NUMERIC: Record<NumKey, [string, number, number]> = {
  lat: ['lat', -90, 90],
  lon: ['lon', -180, 180],
  alt: ['alt', -500, 10000],
  days: ['days', 0.1, 7],
  minEl: ['min_el', 0, 89.9],
  intervalMin: ['every', 1, 10080],
  minPassS: ['min_pass', 0, 3600],
  sessionS: ['session', 1, 600],
  groundLatencyS: ['latency', 0, 86400],
  capacityMah: ['mah', 1, 1_000_000],
  deratingPct: ['derate', 0, 99],
  sensorUah: ['sensor_uah', 0, 1_000_000],
};

function num(raw: string | null, min: number, max: number, fallback: number): number {
  if (raw === null || raw.trim() === '') return fallback;
  const v = Number(raw);
  return Number.isFinite(v) && v >= min && v <= max ? v : fallback;
}

export function decodeParams(search: URLSearchParams): PlannerParams {
  const p: PlannerParams = { ...DEFAULTS };
  for (const [field, [key, min, max]] of Object.entries(NUMERIC) as [
    NumKey,
    [string, number, number],
  ][]) {
    p[field] = num(search.get(key), min, max, DEFAULTS[field]);
  }
  const slug = search.get('c') ?? '';
  p.constellation = /^[a-z0-9-]{1,64}$|^[0-9a-f-]{36}$/.test(slug) ? slug : '';
  p.bundle = search.get('bundle') !== '0';
  const buf = search.get('buffer');
  p.bufferLimit = buf === null ? null : num(buf, 1, 10_000_000, NaN) || null;
  const modem = search.get('modem') ?? '';
  p.modem = /^[0-9a-f-]{36}$/.test(modem) ? modem : '';
  p.tz = search.get('tz') === 'utc' ? 'utc' : 'local';
  return p;
}

export function encodeParams(p: PlannerParams): URLSearchParams {
  const out = new URLSearchParams();
  out.set('c', p.constellation);
  for (const [field, [key]] of Object.entries(NUMERIC) as [NumKey, [string, number, number]][]) {
    out.set(key, String(p[field]));
  }
  if (!p.bundle) out.set('bundle', '0');
  if (p.bufferLimit !== null) out.set('buffer', String(p.bufferLimit));
  if (p.modem) out.set('modem', p.modem);
  if (p.tz === 'utc') out.set('tz', 'utc');
  return out;
}

export function isRunnable(p: PlannerParams): boolean {
  return p.constellation !== '';
}
