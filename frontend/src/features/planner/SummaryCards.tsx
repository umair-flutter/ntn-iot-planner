import { useEffect, useState } from 'react';

import type { DelayModelResponse, PassesResponse, PowerPlanResponse } from '../../api/types';
import {
  formatCountdown,
  formatDateTime,
  formatDuration,
  formatLife,
  type Tz,
} from '../../lib/format';

function useNow(intervalMs = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-lg border border-slate-200 p-4 dark:border-slate-700">
      <h3 className="text-sm font-medium text-slate-600 dark:text-slate-300">{title}</h3>
      <div className="mt-1">{children}</div>
    </section>
  );
}

export function NextPassCard({ passes, tz }: { passes: PassesResponse | undefined; tz: Tz }) {
  const now = useNow();
  if (!passes) return <Card title="Next pass">…</Card>;
  const next = passes.passes.find((p) => Date.parse(p.los) > now);
  if (!next) {
    return (
      <Card title="Next pass">
        <p className="text-lg">No pass in the next {passes.passes.length ? 'window' : 'days'}</p>
      </Card>
    );
  }
  const inProgress = Date.parse(next.aos) <= now;
  const secs = (Date.parse(inProgress ? next.los : next.aos) - now) / 1000;
  return (
    <Card title="Next pass">
      <p className="text-3xl font-semibold tabular-nums" aria-live="off">
        {inProgress ? 'Now' : formatCountdown(secs)}
      </p>
      <p className="text-sm text-slate-600 dark:text-slate-300">
        {inProgress
          ? `${next.satellite_name} overhead, ${formatDuration(secs)} left`
          : `${next.satellite_name} at ${formatDateTime(next.aos, tz)}`}
        {' · '}max {next.max_elevation_deg.toFixed(0)}° · {formatDuration(next.duration_s)}
      </p>
    </Card>
  );
}

export function DelayCard({ delay }: { delay: DelayModelResponse | undefined }) {
  if (!delay) return <Card title="Delivery delay (store-and-forward)">…</Card>;
  const sf = delay.store_and_forward;
  const bp = delay.bent_pipe;
  return (
    <Card title="Delivery delay (store-and-forward)">
      <p className="text-3xl font-semibold tabular-nums">{formatDuration(sf.median_delay_s)}</p>
      <p className="text-sm text-slate-600 dark:text-slate-300">
        median · p90 {formatDuration(sf.p90_delay_s)} · worst {formatDuration(sf.worst_delay_s)}
      </p>
      <dl className="mt-2 grid grid-cols-3 gap-1 text-center text-sm">
        {(
          [
            ['≤ 1 h', sf.pct_within_1h],
            ['≤ 6 h', sf.pct_within_6h],
            ['≤ 24 h', sf.pct_within_24h],
          ] as const
        ).map(([k, v]) => (
          <div key={k} className="rounded bg-slate-100 py-1 dark:bg-slate-800">
            <dt className="text-xs text-slate-600 dark:text-slate-300">{k}</dt>
            <dd className="font-semibold tabular-nums">{v.toFixed(0)}%</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
        Bent-pipe: median {formatDuration(bp.median_delay_s)}, {bp.delivered}/{bp.readings}{' '}
        delivered. Longest gap with no pass: {formatDuration(sf.longest_gap_s)}.
      </p>
    </Card>
  );
}

export function BatteryCard({ plan }: { plan: PowerPlanResponse | undefined }) {
  if (!plan) return <Card title="Battery life">…</Card>;
  const b = plan.budget;
  return (
    <Card title="Battery life">
      <p className="text-3xl font-semibold tabular-nums">{formatLife(b.battery_life_days)}</p>
      <p className="text-sm text-slate-600 dark:text-slate-300">
        {b.total_mah_per_day.toFixed(2)} mAh/day · {b.sessions_per_day.toFixed(1)} radio
        sessions/day
      </p>
      <p className="mt-2 text-xs text-slate-600 dark:text-slate-300">
        Radio {b.radio_mah_per_day.toFixed(2)} · sensor {b.sensor_mah_per_day.toFixed(2)} · sleep{' '}
        {b.sleep_mah_per_day.toFixed(2)} mAh/day.
        {plan.modem_is_example && ' Uses example modem values.'}
      </p>
    </Card>
  );
}
