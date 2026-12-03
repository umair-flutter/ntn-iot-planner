/** Formatting helpers. Times are stored as UTC ISO strings and shown in the chosen zone. */

export type Tz = 'local' | 'utc';

export function formatDateTime(iso: string, tz: Tz): string {
  const d = new Date(iso);
  return new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
    timeZone: tz === 'utc' ? 'UTC' : undefined,
  }).format(d);
}

export function formatTime(iso: string, tz: Tz): string {
  return new Intl.DateTimeFormat(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
    timeZone: tz === 'utc' ? 'UTC' : undefined,
  }).format(new Date(iso));
}

export function tzLabel(tz: Tz): string {
  if (tz === 'utc') return 'UTC';
  return Intl.DateTimeFormat().resolvedOptions().timeZone || 'local time';
}

/** 0 -> "0 s", 75 -> "1 min 15 s", 5400 -> "1 h 30 min", 90000 -> "1 d 1 h". */
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) return '–';
  const s = Math.round(Math.abs(seconds));
  const d = Math.floor(s / 86400);
  const h = Math.floor((s % 86400) / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (d > 0) return h ? `${d} d ${h} h` : `${d} d`;
  if (h > 0) return m ? `${h} h ${m} min` : `${h} h`;
  if (m > 0) return sec ? `${m} min ${sec} s` : `${m} min`;
  return `${sec} s`;
}

/** Countdown "1:02:03" (h:mm:ss) or "02:03" under an hour. */
export function formatCountdown(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  const mm = String(m).padStart(2, '0');
  const ss = String(sec).padStart(2, '0');
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

export function formatLife(days: number): string {
  if (!Number.isFinite(days)) return 'unlimited';
  if (days >= 365.25) return `${(days / 365.25).toFixed(1)} years`;
  if (days >= 60) return `${(days / 30.44).toFixed(1)} months`;
  return `${days.toFixed(0)} days`;
}

export function formatInterval(minutes: number): string {
  if (minutes >= 1440 && minutes % 1440 === 0) return `${minutes / 1440} d`;
  if (minutes >= 60 && minutes % 60 === 0) return `${minutes / 60} h`;
  return `${minutes} min`;
}

/** Compass point for an azimuth in degrees. */
export function compass(az: number): string {
  const pts = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'];
  return pts[Math.round((((az % 360) + 360) % 360) / 45) % 8] ?? 'N';
}
