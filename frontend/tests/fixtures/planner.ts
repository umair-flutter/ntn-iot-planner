/** Mock API responses shared by Vitest and Playwright. Synthetic values, not real passes. */
import type {
  ConstellationSummary,
  DelayModelResponse,
  DelayStats,
  GroundStation,
  ModemProfile,
  PassesResponse,
  PowerPlanResponse,
} from '../../src/api/types';

const H = 3600;
const now = Date.now();
const iso = (offsetS: number) => new Date(now + offsetS * 1000).toISOString();

export const constellations: ConstellationSummary[] = [
  {
    id: 'c1',
    name: 'Test constellation',
    slug: 'test-constellation',
    description: null,
    is_custom: true,
    satellite_count: 2,
    stale_tle_count: 0,
    oldest_tle_age_days: 0.5,
  },
];

export const profiles: ModemProfile[] = [
  {
    id: 'm1',
    name: 'Example modem A (example values)',
    tx_current_ma: 200,
    rx_current_ma: 40,
    sleep_current_ua: 5,
    attach_time_s: 10,
    session_time_s: 30,
    tx_duty: 0.2,
    is_example: true,
    notes: null,
  },
];

export const stations: GroundStation[] = [
  {
    id: 'g1',
    name: 'Example GS - test area',
    latitude: 40,
    longitude: 0,
    altitude_m: 0,
    min_elevation_deg: 5,
    is_example: true,
    notes: null,
  },
];

export const passes: PassesResponse = {
  constellation_id: 'c1',
  constellation_name: 'Test constellation',
  location: { latitude: 41.39, longitude: 2.17, altitude_m: 50 },
  start: iso(0),
  end: iso(3 * 86400),
  min_elevation_deg: 15,
  passes: [
    {
      satellite_id: 's1',
      satellite_name: 'TESTSAT-1',
      norad_id: 90001,
      aos: iso(H),
      los: iso(H + 420),
      tca: iso(H + 210),
      duration_s: 420,
      max_elevation_deg: 54.2,
      aos_azimuth_deg: 200,
      los_azimuth_deg: 20,
      truncated_start: false,
      truncated_end: false,
    },
  ],
  next_pass: null,
  seconds_to_next_aos: H,
  tle_warnings: [],
  satellites_without_tle: [],
  prediction_errors: {},
  tle_version: 'v',
  cached: false,
  computed_at: iso(0),
};

const stats = (median: number, delivered: number): DelayStats => ({
  readings: 10,
  delivered,
  undelivered: 10 - delivered,
  median_delay_s: median,
  p90_delay_s: median * 2,
  worst_delay_s: median * 3,
  mean_delay_s: median,
  pct_within_1h: 10,
  pct_within_6h: 60,
  pct_within_24h: 100,
  longest_gap_s: 5 * H,
  sessions: 6,
  sessions_per_day: 2,
});

export const delay: DelayModelResponse = {
  start: iso(0),
  end: iso(3 * 86400),
  horizon: iso(5 * 86400),
  readings_per_day: 24,
  store_and_forward: stats(4.5 * H, 10),
  bent_pipe: stats(20 * H, 3),
  sf_delays_s: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((i) => i * H),
  bp_delays_s: [10, 20, 30].map((i) => i * H),
  device_passes: [
    {
      satellite_id: 's1',
      satellite_name: 'TESTSAT-1',
      start: iso(H),
      end: iso(H + 420),
      max_elevation_deg: 54,
      ground_station_id: null,
      ground_station_name: null,
    },
  ],
  gs_contacts: [
    {
      satellite_id: 's1',
      satellite_name: 'TESTSAT-1',
      start: iso(2 * H),
      end: iso(2 * H + 500),
      max_elevation_deg: 40,
      ground_station_id: 'g1',
      ground_station_name: 'Example GS - test area',
    },
  ],
  ground_stations: [{ id: 'g1', name: 'Example GS - test area', is_example: true }],
  warnings: ['Ground stations used are examples, not an operator network.'],
  cached_geometry: false,
};

export const power: PowerPlanResponse = {
  modem_name: 'Example modem A (example values)',
  modem_is_example: true,
  sessions_source: 'delay_model',
  budget: {
    sessions_per_day: 2,
    readings_per_day: 24,
    radio_mah_per_day: 0.5,
    sensor_mah_per_day: 0.48,
    sleep_mah_per_day: 0.12,
    total_mah_per_day: 1.1,
    usable_capacity_mah: 2720,
    battery_life_days: 2472.7,
    battery_life_years: 6.77,
    active_fraction: 0.001,
  },
  sweep: [15, 60, 240].map((m) => ({
    interval_min: m,
    readings_per_day: 1440 / m,
    sessions_per_day: 2,
    battery_life_days: 1000 + m * 10,
    median_delay_s: 4 * H,
    p90_delay_s: 8 * H,
  })),
  warnings: ['Example modem values: replace them with your modem datasheet.'],
};

/** Route an API URL to its fixture (null when unknown). */
export function fixtureFor(url: string): unknown {
  const path = new URL(url, 'http://x').pathname;
  if (path.endsWith('/constellations')) return constellations;
  if (path.endsWith('/modem-profiles')) return profiles;
  if (path.endsWith('/ground-stations')) return stations;
  if (path.endsWith('/passes')) return passes;
  if (path.endsWith('/delay-model')) return delay;
  if (path.endsWith('/power-plan')) return power;
  return null;
}
