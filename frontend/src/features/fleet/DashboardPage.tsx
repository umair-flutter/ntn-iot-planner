import { Link } from 'react-router';

import { Card, SimulatedBadge } from '../../components/ui';
import { freshness, FRESHNESS_LABEL } from '../../lib/freshness';
import { useOrg } from './FleetLayout';
import { FreshnessBadge } from './FreshnessBadge';
import { useDevices } from './queries';

export function DashboardPage() {
  const org = useOrg();
  const devices = useDevices(org.organisation_id, 30_000);
  const list = devices.data ?? [];
  const counts = { fresh: 0, late: 0, stale: 0, never: 0 };
  for (const d of list) counts[freshness(d.last_received_at, d.reporting_interval_s)] += 1;
  return (
    <div className="space-y-4">
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4" aria-label="Device freshness">
        {(Object.keys(counts) as (keyof typeof counts)[]).map((k) => (
          <li key={k} className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
            <div className="text-sm text-slate-600 dark:text-slate-300">
              <span aria-hidden="true">{FRESHNESS_LABEL[k].icon} </span>
              {FRESHNESS_LABEL[k].text}
            </div>
            <div className="text-2xl font-semibold tabular-nums">{counts[k]}</div>
          </li>
        ))}
      </ul>
      <Card title="Devices">
        {list.length === 0 && (
          <p className="text-sm">
            No devices yet.{' '}
            <Link className="underline" to={`/app/${org.organisation_id}/devices`}>
              Add one
            </Link>
            .
          </p>
        )}
        <ul className="divide-y divide-slate-100 dark:divide-slate-800">
          {list.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <Link
                  className="font-medium hover:underline"
                  to={`/app/${org.organisation_id}/devices/${d.id}`}
                >
                  {d.name}
                </Link>
                {d.is_simulated && <SimulatedBadge />}
              </span>
              <FreshnessBadge
                lastReceived={d.last_received_at}
                intervalS={d.reporting_interval_s}
              />
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
