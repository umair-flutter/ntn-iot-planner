import { useState } from 'react';
import { Link, useNavigate } from 'react-router';

import { Card, Notice, SimulatedBadge } from '../../components/ui';
import { formatDateTime } from '../../lib/format';
import { freshness, FRESHNESS_LABEL, relativeAge } from '../../lib/freshness';
import { FleetMap } from './FleetMap';
import { useOrg } from './FleetLayout';
import { FreshnessBadge } from './FreshnessBadge';
import {
  useAlertEvents,
  useDevices,
  useGroundStations,
  usePositions,
  useReferenceData,
} from './queries';

export function DashboardPage() {
  const org = useOrg();
  const navigate = useNavigate();
  const devices = useDevices(org.organisation_id, 30_000);
  const stations = useGroundStations();
  const { constellations } = useReferenceData();
  const openAlerts = useAlertEvents(org.organisation_id, true);
  const list = devices.data ?? [];

  // Constellations the fleet uses; the first one is shown unless the user picks another.
  const used = [...new Set(list.map((d) => d.constellation_id).filter(Boolean))] as string[];
  const choices = constellations.filter((c) => used.includes(c.id));
  const [picked, setPicked] = useState<string | null>(null);
  const constellationId = picked ?? choices[0]?.id ?? constellations[0]?.id ?? null;
  const positions = usePositions(constellationId);

  const counts = { fresh: 0, late: 0, stale: 0, never: 0 };
  for (const d of list) counts[freshness(d.last_received_at, d.reporting_interval_s)] += 1;
  const anySimulated = list.some((d) => d.is_simulated);
  const sats = positions.data?.satellites ?? [];

  return (
    <div className="space-y-4">
      {anySimulated && (
        <Notice>
          Devices marked ◇ Simulated send data from the built-in simulator (orbit model and example
          ground stations), not from real hardware.
        </Notice>
      )}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-5" aria-label="Fleet summary">
        {(Object.keys(counts) as (keyof typeof counts)[]).map((k) => (
          <li key={k} className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
            <div className="text-sm text-slate-600 dark:text-slate-300">
              <span aria-hidden="true">{FRESHNESS_LABEL[k].icon} </span>
              {FRESHNESS_LABEL[k].text}
            </div>
            <div className="text-2xl font-semibold tabular-nums">{counts[k]}</div>
          </li>
        ))}
        <li className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
          <div className="text-sm text-slate-600 dark:text-slate-300">
            <span aria-hidden="true">▲ </span>Open alerts
          </div>
          <div className="text-2xl font-semibold tabular-nums">{openAlerts.data?.length ?? 0}</div>
        </li>
      </ul>

      <Card
        title="Live map"
        actions={
          constellations.length > 1 ? (
            <label className="text-sm">
              Constellation{' '}
              <select
                className="rounded-md border border-slate-300 bg-white px-2 py-1 dark:border-slate-600 dark:bg-slate-900"
                value={constellationId ?? ''}
                onChange={(e) => setPicked(e.target.value)}
              >
                {constellations.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </label>
          ) : undefined
        }
      >
        <FleetMap
          devices={list}
          stations={stations.data ?? []}
          positions={positions.data}
          onSelectDevice={(id) => navigate(`/app/${org.organisation_id}/devices/${id}`)}
        />
        <p className="mt-2 text-xs text-slate-500 dark:text-slate-400">
          Satellite positions come from each satellite&apos;s latest TLE (SGP4), updated every 10 s
          {positions.data && <> (computed {formatDateTime(positions.data.at, 'local')})</>}. Ground
          stations marked example are not an operator&apos;s real network.
        </p>
        {sats.length > 0 && (
          <details className="mt-2 text-sm">
            <summary className="cursor-pointer">Satellite positions table</summary>
            <table className="mt-2 w-full text-left text-sm">
              <thead>
                <tr>
                  <th scope="col" className="font-medium">
                    Satellite
                  </th>
                  <th scope="col" className="font-medium">
                    Latitude
                  </th>
                  <th scope="col" className="font-medium">
                    Longitude
                  </th>
                  <th scope="col" className="font-medium">
                    Altitude
                  </th>
                  <th scope="col" className="font-medium">
                    TLE age
                  </th>
                </tr>
              </thead>
              <tbody className="tabular-nums">
                {sats.map((s) => (
                  <tr key={s.satellite_id}>
                    <td>{s.name}</td>
                    <td>{s.latitude.toFixed(2)}°</td>
                    <td>{s.longitude.toFixed(2)}°</td>
                    <td>{s.altitude_km.toFixed(0)} km</td>
                    <td>{relativeAge(s.tle_epoch).replace(' ago', '')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        )}
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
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
                <span className="flex items-center gap-2 text-sm text-slate-600 dark:text-slate-300">
                  {relativeAge(d.last_received_at)}
                  <FreshnessBadge
                    lastReceived={d.last_received_at}
                    intervalS={d.reporting_interval_s}
                  />
                </span>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Open alerts">
          {openAlerts.data?.length === 0 && <p className="text-sm">No open alerts.</p>}
          <ul className="space-y-2 text-sm">
            {openAlerts.data?.map((e) => (
              <li key={e.id} className="rounded border border-amber-400 p-2 dark:border-amber-600">
                <div className="font-medium">
                  <span aria-hidden="true">▲ </span>
                  {e.rule_name}
                  {e.device_simulated && <SimulatedBadge />}
                </div>
                <div>{e.message}</div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  since {formatDateTime(e.started_at, 'local')}
                </div>
              </li>
            ))}
          </ul>
          <Link
            className="mt-2 inline-block text-sm underline"
            to={`/app/${org.organisation_id}/alerts`}
          >
            Alert rules and history
          </Link>
        </Card>
      </div>
    </div>
  );
}
