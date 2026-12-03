/** Types mirroring the backend's Pydantic schemas (see /docs). */

export interface ConstellationSummary {
  id: string;
  name: string;
  slug: string;
  description: string | null;
  is_custom: boolean;
  satellite_count: number;
  stale_tle_count: number;
  oldest_tle_age_days: number | null;
}

export interface Pass {
  satellite_id: string;
  satellite_name: string;
  norad_id: number;
  aos: string;
  los: string;
  tca: string;
  duration_s: number;
  max_elevation_deg: number;
  aos_azimuth_deg: number;
  los_azimuth_deg: number;
  truncated_start: boolean;
  truncated_end: boolean;
}

export interface TleWarning {
  satellite_id: string;
  satellite_name: string;
  epoch: string;
  age_days: number;
}

export interface PassesResponse {
  constellation_id: string;
  constellation_name: string;
  location: { latitude: number; longitude: number; altitude_m: number };
  start: string;
  end: string;
  min_elevation_deg: number;
  passes: Pass[];
  next_pass: Pass | null;
  seconds_to_next_aos: number | null;
  tle_warnings: TleWarning[];
  satellites_without_tle: string[];
  prediction_errors: Record<string, string>;
  tle_version: string;
  cached: boolean;
  computed_at: string;
}

export interface DelayOptions {
  bundle: boolean;
  min_pass_duration_s: number;
  session_s: number;
  buffer_limit_messages: number | null;
  ground_latency_s: number;
}

export interface PlanLocation {
  lat: number;
  lon: number;
  alt: number;
  constellation: string;
  days: number;
  min_el: number;
  ground_station_ids?: string[] | null;
}

export interface DelayStats {
  readings: number;
  delivered: number;
  undelivered: number;
  median_delay_s: number | null;
  p90_delay_s: number | null;
  worst_delay_s: number | null;
  mean_delay_s: number | null;
  pct_within_1h: number;
  pct_within_6h: number;
  pct_within_24h: number;
  longest_gap_s: number;
  sessions: number;
  sessions_per_day: number;
}

export interface Contact {
  satellite_id: string;
  satellite_name: string;
  start: string;
  end: string;
  max_elevation_deg: number;
  ground_station_id: string | null;
  ground_station_name: string | null;
}

export interface DelayModelResponse {
  start: string;
  end: string;
  horizon: string;
  readings_per_day: number;
  store_and_forward: DelayStats;
  bent_pipe: DelayStats;
  sf_delays_s: number[];
  bp_delays_s: number[];
  device_passes: Contact[];
  gs_contacts: Contact[];
  ground_stations: { id: string; name: string; is_example: boolean }[];
  warnings: string[];
  cached_geometry: boolean;
}

export interface ModemProfile {
  id: string;
  name: string;
  tx_current_ma: number;
  rx_current_ma: number;
  sleep_current_ua: number;
  attach_time_s: number;
  session_time_s: number;
  tx_duty: number;
  is_example: boolean;
  notes: string | null;
}

export interface PowerBudget {
  sessions_per_day: number;
  readings_per_day: number;
  radio_mah_per_day: number;
  sensor_mah_per_day: number;
  sleep_mah_per_day: number;
  total_mah_per_day: number;
  usable_capacity_mah: number;
  battery_life_days: number;
  battery_life_years: number;
  active_fraction: number;
}

export interface SweepPoint {
  interval_min: number;
  readings_per_day: number;
  sessions_per_day: number;
  battery_life_days: number;
  median_delay_s: number | null;
  p90_delay_s: number | null;
}

export interface PowerPlanResponse {
  modem_name: string;
  modem_is_example: boolean;
  sessions_source: 'delay_model' | 'manual';
  budget: PowerBudget;
  sweep: SweepPoint[];
  warnings: string[];
}

export interface GroundStation {
  id: string;
  name: string;
  latitude: number;
  longitude: number;
  altitude_m: number;
  min_elevation_deg: number;
  is_example: boolean;
  notes: string | null;
}

// ---------- auth, organisations, devices ----------

export type Role = 'owner' | 'engineer' | 'viewer';

export interface Membership {
  organisation_id: string;
  organisation_name: string;
  organisation_slug: string;
  role: Role;
}

export interface Me {
  id: string;
  email: string;
  name: string;
  memberships: Membership[];
}

export interface TokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_at: string;
  user: Me;
}

export interface Member {
  user_id: string;
  email: string;
  name: string;
  role: Role;
  joined_at: string;
}

export interface Invitation {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
}

export interface InvitationCreated extends Invitation {
  accept_url: string;
  email_sent: boolean;
}

export interface InvitationPreview {
  organisation_name: string;
  email: string;
  role: Role;
  expired: boolean;
  accepted: boolean;
}

export interface DeviceInput {
  name: string;
  external_id: string | null;
  description: string | null;
  payload_schema_id: string | null;
  constellation_id: string | null;
  modem_profile_id: string | null;
  latitude: number | null;
  longitude: number | null;
  altitude_m: number;
  reporting_interval_s: number;
  battery_capacity_mah: number | null;
  is_simulated: boolean;
}

export interface Device extends DeviceInput {
  id: string;
  organisation_id: string;
  api_key_prefix: string;
  last_measured_at: string | null;
  last_received_at: string | null;
  created_at: string;
  updated_at: string;
  mqtt_topic: string;
}

export interface DeviceKey {
  device: Device;
  api_key: string;
  mqtt_username: string;
  mqtt_provisioned: boolean;
}

export interface Reading {
  measured_at: string;
  received_at: string;
  delay_s: number;
  values: Record<string, number | boolean | null>;
  source: 'http' | 'mqtt' | 'simulator';
}

export interface PayloadSchemaRecord {
  id: string;
  name: string;
  version: number;
  description: string | null;
  is_example: boolean;
  packed_bytes: number;
}

// ---------- live map, alerts ----------

export interface SatellitePosition {
  satellite_id: string;
  name: string;
  norad_id: number;
  latitude: number;
  longitude: number;
  altitude_km: number;
  tle_epoch: string;
  track: [number, number][][];
}

export interface PositionsResponse {
  at: string;
  track_minutes: number;
  satellites: SatellitePosition[];
}

export type AlertKind = 'threshold' | 'no_data' | 'delay' | 'battery_low';
export type AlertOperator = '>' | '>=' | '<' | '<=';

export interface AlertRuleInput {
  name: string;
  kind: AlertKind;
  device_id: string | null;
  field: string | null;
  operator: AlertOperator | null;
  threshold: number | null;
  email_to: string[];
  webhook_url: string | null;
  enabled: boolean;
}

export interface AlertRule extends AlertRuleInput {
  id: string;
  organisation_id: string;
  webhook_secret: string | null;
  created_at: string;
}

export interface AlertEvent {
  id: string;
  rule_id: string;
  rule_name: string;
  device_id: string;
  device_name: string;
  device_simulated: boolean;
  started_at: string;
  resolved_at: string | null;
  message: string;
  value: number | null;
  notified: string[];
  last_error: string | null;
}

export interface EvaluateResult {
  rules: number;
  checks: number;
  opened: number;
  resolved: number;
  errors: string[];
}
