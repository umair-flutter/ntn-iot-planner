import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router';

import type { Device, DeviceInput, DeviceKey } from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import { Button, Card, errorText, Notice, SimulatedBadge } from '../../components/ui';
import { relativeAge } from '../../lib/freshness';
import { DeviceForm } from './DeviceForm';
import { useOrg } from './FleetLayout';
import { FreshnessBadge } from './FreshnessBadge';
import { useDevices } from './queries';

function KeyReveal({ k, onClose }: { k: DeviceKey; onClose: () => void }) {
  const origin = window.location.origin;
  const curl =
    `curl -X POST ${origin}/api/ingest \\\n  -H "X-API-Key: ${k.api_key}" \\\n` +
    `  -H "Content-Type: application/json" \\\n` +
    `  -d '{"measured_at":"2026-01-01T12:00:00Z","values":{"temperature":21.5}}'`;
  return (
    <Card title={`API key for ${k.device.name}`}>
      <Notice tone="warning">
        Copy this key now and store it on the device. It is shown only once; we keep only a hash.
        Rotate the key if it is lost.
      </Notice>
      <dl className="mt-3 grid gap-2 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="font-medium">API key</dt>
        <dd>
          <code className="break-all rounded bg-slate-100 px-1 dark:bg-slate-800">{k.api_key}</code>{' '}
          <Button onClick={() => navigator.clipboard.writeText(k.api_key)}>Copy</Button>
        </dd>
        <dt className="font-medium">MQTT</dt>
        <dd>
          {k.mqtt_provisioned ? (
            <>
              user <code>{k.mqtt_username}</code>, password = the API key, publish to{' '}
              <code className="break-all">{k.device.mqtt_topic}</code>
            </>
          ) : (
            'Broker account not created (MQTT admin not configured or broker unreachable). HTTP works.'
          )}
        </dd>
      </dl>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer">HTTP example</summary>
        <pre className="mt-2 overflow-auto rounded bg-slate-100 p-2 text-xs dark:bg-slate-800">
          {curl}
        </pre>
      </details>
      <Button className="mt-3" onClick={onClose}>
        I have stored the key
      </Button>
    </Card>
  );
}

export function DevicesPage() {
  const org = useOrg();
  const { api } = useAuth();
  const qc = useQueryClient();
  const devices = useDevices(org.organisation_id, 30_000);
  const canEdit = org.role !== 'viewer';
  const [mode, setMode] = useState<{ kind: 'new' } | { kind: 'edit'; device: Device } | null>(null);
  const [key, setKey] = useState<DeviceKey | null>(null);
  const base = `/orgs/${org.organisation_id}/devices`;
  const refresh = () => qc.invalidateQueries({ queryKey: ['org', org.organisation_id, 'devices'] });

  const save = useMutation({
    mutationFn: (d: DeviceInput) =>
      mode?.kind === 'edit'
        ? api.patch<Device>(`${base}/${mode.device.id}`, d).then(() => null)
        : api.post<DeviceKey>(base, d),
    onSuccess: (res) => {
      setMode(null);
      if (res) setKey(res);
      void refresh();
    },
  });
  const rotate = useMutation({
    mutationFn: (d: Device) => api.post<DeviceKey>(`${base}/${d.id}/rotate-key`),
    onSuccess: (res) => {
      setKey(res);
      void refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (d: Device) => api.del(`${base}/${d.id}`),
    onSuccess: () => void refresh(),
  });
  const exportCsv = useMutation({
    mutationFn: () => api.download(`${base.replace('/devices', '')}/readings.csv`, 'readings.csv'),
  });
  const err = save.error ?? rotate.error ?? remove.error ?? exportCsv.error;

  return (
    <div className="space-y-4">
      {key && <KeyReveal k={key} onClose={() => setKey(null)} />}
      {err && <Notice tone="error">{errorText(err)}</Notice>}
      {mode && (
        <Card title={mode.kind === 'edit' ? `Edit ${mode.device.name}` : 'New device'}>
          <DeviceForm
            initial={mode.kind === 'edit' ? mode.device : undefined}
            busy={save.isPending}
            onSubmit={(d) => save.mutate(d)}
            onCancel={() => setMode(null)}
          />
        </Card>
      )}
      <Card
        title={`Devices (${devices.data?.length ?? 0})`}
        actions={
          <span className="flex gap-2">
            <Button
              onClick={() => exportCsv.mutate()}
              disabled={exportCsv.isPending}
              title="All devices, last 7 days, UTC"
            >
              Export CSV (7 days)
            </Button>
            {canEdit && !mode && (
              <Button variant="primary" onClick={() => setMode({ kind: 'new' })}>
                + Add device
              </Button>
            )}
          </span>
        }
      >
        {devices.isError && <Notice tone="error">{errorText(devices.error)}</Notice>}
        {devices.data?.length === 0 && <p className="text-sm">No devices yet.</p>}
        {devices.data && devices.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <caption className="sr-only">Devices in this organisation</caption>
              <thead className="border-b border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300">
                <tr>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Device
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Data
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Last received
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Last measured
                  </th>
                  <th scope="col" className="py-2 pr-3 font-medium">
                    Every
                  </th>
                  <th scope="col" className="py-2 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {devices.data.map((d) => (
                  <tr key={d.id} className="border-b border-slate-100 dark:border-slate-800">
                    <td className="py-2 pr-3">
                      <Link
                        to={`/app/${org.organisation_id}/devices/${d.id}`}
                        className="font-medium underline-offset-2 hover:underline"
                      >
                        {d.name}
                      </Link>
                      {d.is_simulated && <SimulatedBadge />}
                      <div className="text-xs text-slate-500 dark:text-slate-400">
                        key {d.api_key_prefix}…
                      </div>
                    </td>
                    <td className="py-2 pr-3">
                      <FreshnessBadge
                        lastReceived={d.last_received_at}
                        intervalS={d.reporting_interval_s}
                      />
                    </td>
                    <td className="py-2 pr-3 tabular-nums">{relativeAge(d.last_received_at)}</td>
                    <td className="py-2 pr-3 tabular-nums">{relativeAge(d.last_measured_at)}</td>
                    <td className="py-2 pr-3 tabular-nums">
                      {Math.round(d.reporting_interval_s / 60)} min
                    </td>
                    <td className="whitespace-nowrap py-2 text-right">
                      {canEdit && (
                        <span className="inline-flex gap-1">
                          <Button onClick={() => setMode({ kind: 'edit', device: d })}>Edit</Button>
                          <Button
                            onClick={() =>
                              window.confirm(
                                `Rotate the key of ${d.name}? The old key stops working at once.`,
                              ) && rotate.mutate(d)
                            }
                          >
                            Rotate key
                          </Button>
                          <Button
                            variant="danger"
                            onClick={() =>
                              window.confirm(
                                `Delete ${d.name} and all its readings? This cannot be undone.`,
                              ) && remove.mutate(d)
                            }
                          >
                            Delete
                          </Button>
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
