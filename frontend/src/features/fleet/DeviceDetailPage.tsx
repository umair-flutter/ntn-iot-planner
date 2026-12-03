import { Link, useParams } from 'react-router';

import { Card, errorText, Notice, SimulatedBadge } from '../../components/ui';
import { formatDateTime, formatDuration } from '../../lib/format';
import { useOrg } from './FleetLayout';
import { FreshnessBadge } from './FreshnessBadge';
import { useDevices, useReadings } from './queries';

export function DeviceDetailPage() {
  const org = useOrg();
  const { deviceId } = useParams();
  const devices = useDevices(org.organisation_id);
  const device = devices.data?.find((d) => d.id === deviceId);
  const readings = useReadings(org.organisation_id, deviceId, 7);
  if (devices.isSuccess && !device) return <Notice tone="error">Device not found.</Notice>;
  if (!device) return <p>Loading…</p>;
  const rows = readings.data ?? [];
  return (
    <div className="space-y-4">
      <p className="text-sm">
        <Link className="underline" to={`/app/${org.organisation_id}/devices`}>
          ← Devices
        </Link>
      </p>
      <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold">
        {device.name}
        {device.is_simulated && <SimulatedBadge />}
        <FreshnessBadge
          lastReceived={device.last_received_at}
          intervalS={device.reporting_interval_s}
        />
      </h1>
      {readings.isError && <Notice tone="error">{errorText(readings.error)}</Notice>}
      <Card title={`Readings, last 7 days (${rows.length})`}>
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-left text-sm">
            <thead className="sticky top-0 bg-white dark:bg-slate-950">
              <tr>
                <th scope="col" className="py-1 pr-3 font-medium">
                  Measured
                </th>
                <th scope="col" className="py-1 pr-3 font-medium">
                  Received
                </th>
                <th scope="col" className="py-1 pr-3 font-medium">
                  Delay
                </th>
                <th scope="col" className="py-1 font-medium">
                  Values
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 500).map((r) => (
                <tr key={r.measured_at} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-1 pr-3 tabular-nums">
                    {formatDateTime(r.measured_at, 'local')}
                  </td>
                  <td className="py-1 pr-3 tabular-nums">
                    {formatDateTime(r.received_at, 'local')}
                  </td>
                  <td className="py-1 pr-3 tabular-nums">{formatDuration(r.delay_s)}</td>
                  <td className="py-1 font-mono text-xs">{JSON.stringify(r.values)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
