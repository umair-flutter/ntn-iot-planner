import { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router';

import { useAuth } from '../../auth/AuthContext';
import { Button, Card, errorText, Notice, SimulatedBadge } from '../../components/ui';
import { formatDateTime, formatDuration, tzLabel, type Tz } from '../../lib/format';
import { relativeAge } from '../../lib/freshness';
import { ContactTimeline } from '../planner/ContactTimeline';
import { DelayHistogram, DelaySummaryTable, ValueChart } from './DeviceCharts';
import { numericFields } from './deviceStats';
import { useOrg } from './FleetLayout';
import { FreshnessBadge } from './FreshnessBadge';
import { useDeviceModel, useDevices, useReadings } from './queries';

const RANGES = [1, 3, 7];

export function DeviceDetailPage() {
  const org = useOrg();
  const { api } = useAuth();
  const { deviceId } = useParams();
  const [days, setDays] = useState(3);
  const [tz, setTz] = useState<Tz>('local');
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const devices = useDevices(org.organisation_id, 60_000);
  const device = devices.data?.find((d) => d.id === deviceId);
  const readings = useReadings(org.organisation_id, deviceId, days);
  const model = useDeviceModel(device, days);
  const rows = useMemo(() => readings.data ?? [], [readings.data]);
  const fields = useMemo(() => numericFields(rows), [rows]);
  const measured = useMemo(() => rows.map((r) => r.delay_s), [rows]);

  if (devices.isSuccess && !device) return <Notice tone="error">Device not found.</Notice>;
  if (!device) return <p>Loading…</p>;
  const canModel =
    device.constellation_id !== null && device.latitude !== null && device.longitude !== null;

  const download = async () => {
    setDownloadError(null);
    const start = new Date(Date.now() - days * 86_400_000).toISOString();
    try {
      await api.download(
        `/orgs/${org.organisation_id}/readings.csv?device_id=${device.id}&start=${encodeURIComponent(start)}`,
        `${device.name}.csv`,
      );
    } catch (e) {
      setDownloadError(errorText(e));
    }
  };

  return (
    <div className="space-y-4">
      <p className="text-sm">
        <Link className="underline" to={`/app/${org.organisation_id}/devices`}>
          ← Devices
        </Link>
      </p>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold">
          {device.name}
          {device.is_simulated && <SimulatedBadge />}
          <FreshnessBadge
            lastReceived={device.last_received_at}
            intervalS={device.reporting_interval_s}
          />
        </h1>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <fieldset className="flex gap-1">
            <legend className="sr-only">Time range</legend>
            {RANGES.map((d) => (
              <Button
                key={d}
                variant={d === days ? 'primary' : 'secondary'}
                aria-pressed={d === days}
                onClick={() => setDays(d)}
              >
                {d === 1 ? '24 h' : `${d} days`}
              </Button>
            ))}
          </fieldset>
          <label>
            <span className="sr-only">Time zone</span>
            <select
              className="rounded-md border border-slate-300 bg-white px-2 py-1.5 dark:border-slate-600 dark:bg-slate-900"
              value={tz}
              onChange={(e) => setTz(e.target.value as Tz)}
            >
              <option value="local">{tzLabel('local')}</option>
              <option value="utc">UTC</option>
            </select>
          </label>
          <Button onClick={() => void download()}>Download CSV</Button>
        </div>
      </div>
      {downloadError && <Notice tone="error">{downloadError}</Notice>}
      <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <div>
          <dt className="text-slate-600 dark:text-slate-300">Last received</dt>
          <dd className="font-medium">{relativeAge(device.last_received_at)}</dd>
        </div>
        <div>
          <dt className="text-slate-600 dark:text-slate-300">Last measured</dt>
          <dd className="font-medium">{relativeAge(device.last_measured_at)}</dd>
        </div>
        <div>
          <dt className="text-slate-600 dark:text-slate-300">Reporting interval</dt>
          <dd className="font-medium">{formatDuration(device.reporting_interval_s)}</dd>
        </div>
        <div>
          <dt className="text-slate-600 dark:text-slate-300">Readings in range</dt>
          <dd className="font-medium tabular-nums">{rows.length}</dd>
        </div>
      </dl>
      {readings.isError && <Notice tone="error">{errorText(readings.error)}</Notice>}

      <Card title="Delivery delay: measured vs model">
        <p className="mb-2 text-sm text-slate-600 dark:text-slate-300">
          Delay = received at minus measured at. The model replays the same period at this location
          with store-and-forward through the constellation and ground stations
          {model.data?.ground_stations.some((g) => g.is_example) && ' (example ground stations)'}.
        </p>
        {!canModel && (
          <Notice>Set a location and constellation on the device to compare with the model.</Notice>
        )}
        {model.isError && <Notice tone="error">Model: {errorText(model.error)}</Notice>}
        {rows.length === 0 && !readings.isLoading && (
          <p className="text-sm">No readings in this range.</p>
        )}
        {rows.length > 0 && (
          <div className="grid items-start gap-4 lg:grid-cols-[1fr_auto]">
            <DelayHistogram measuredS={measured} modelledS={model.data?.sf_delays_s ?? null} />
            <DelaySummaryTable measuredS={measured} modelledS={model.data?.sf_delays_s ?? null} />
          </div>
        )}
      </Card>

      {model.data && (
        <Card title="Contacts in this period">
          <p className="mb-2 text-sm text-slate-600 dark:text-slate-300">
            When a satellite was over the device (upload) and over each ground station (download),
            predicted from TLEs.
          </p>
          <ContactTimeline delay={model.data} tz={tz} />
        </Card>
      )}

      {fields.length > 0 && (
        <Card title="Values">
          <div className="grid gap-4 md:grid-cols-2">
            {fields.map((f) => (
              <div key={f}>
                <h3 className="text-sm font-medium">{f}</h3>
                <ValueChart readings={rows} field={f} tz={tz} />
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card title={`Latest readings (${Math.min(rows.length, 200)} of ${rows.length})`}>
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
                <th scope="col" className="py-1 pr-3 font-medium">
                  Source
                </th>
                <th scope="col" className="py-1 font-medium">
                  Values
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 200).map((r) => (
                <tr key={r.measured_at} className="border-t border-slate-100 dark:border-slate-800">
                  <td className="py-1 pr-3 tabular-nums">{formatDateTime(r.measured_at, tz)}</td>
                  <td className="py-1 pr-3 tabular-nums">{formatDateTime(r.received_at, tz)}</td>
                  <td className="py-1 pr-3 tabular-nums">{formatDuration(r.delay_s)}</td>
                  <td className="py-1 pr-3">{r.source}</td>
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
