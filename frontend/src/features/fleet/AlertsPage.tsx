import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import type {
  AlertKind,
  AlertOperator,
  AlertRule,
  AlertRuleInput,
  Device,
  EvaluateResult,
} from '../../api/types';
import { useAuth } from '../../auth/AuthContext';
import {
  Button,
  Card,
  errorText,
  Field,
  inputClass,
  Notice,
  SimulatedBadge,
} from '../../components/ui';
import { formatDateTime } from '../../lib/format';
import { useOrg } from './FleetLayout';
import { useAlertEvents, useAlertRules, useDevices } from './queries';

export const KINDS: Record<AlertKind, { label: string; help: string; thresholdLabel: string }> = {
  threshold: {
    label: 'Value threshold',
    help: 'Fires when the latest value of a field crosses a limit.',
    thresholdLabel: 'Limit',
  },
  battery_low: {
    label: 'Battery low',
    help: 'Fires when the battery field (default battery_mv) is below the limit.',
    thresholdLabel: 'Battery limit',
  },
  no_data: {
    label: 'No data',
    help: 'Fires when nothing has arrived for longer than the limit. Leave empty for the reporting interval + 12 h, which allows for store-and-forward gaps.',
    thresholdLabel: 'Hours without data (optional)',
  },
  delay: {
    label: 'Delay worse than predicted',
    help: "Fires when the median delivery delay over 24 h exceeds the model's 90th percentile times the factor. Needs a location and constellation on the device.",
    thresholdLabel: 'Factor (optional, default 1.5)',
  },
};

const EMPTY: AlertRuleInput = {
  name: '',
  kind: 'no_data',
  device_id: null,
  field: null,
  operator: '>',
  threshold: null,
  email_to: [],
  webhook_url: null,
  enabled: true,
};

/** The form shows hours for no-data rules; the API stores seconds. */
export function toForm(r: AlertRuleInput): AlertRuleInput {
  return r.kind === 'no_data' && r.threshold !== null ? { ...r, threshold: r.threshold / 3600 } : r;
}

export function fromForm(r: AlertRuleInput): AlertRuleInput {
  const out: AlertRuleInput = {
    ...r,
    field: r.kind === 'threshold' || r.kind === 'battery_low' ? r.field || null : null,
    operator: r.kind === 'threshold' ? r.operator : null,
    webhook_url: r.webhook_url || null,
  };
  if (r.kind === 'no_data' && r.threshold !== null) out.threshold = Math.round(r.threshold * 3600);
  return out;
}

function RuleForm({
  initial,
  devices,
  busy,
  onSubmit,
  onCancel,
}: {
  initial: AlertRuleInput;
  devices: Device[];
  busy: boolean;
  onSubmit: (r: AlertRuleInput) => void;
  onCancel: () => void;
}) {
  const [r, setR] = useState<AlertRuleInput>(toForm(initial));
  const [emails, setEmails] = useState(initial.email_to.join(', '));
  const set = (patch: Partial<AlertRuleInput>) => setR((x) => ({ ...x, ...patch }));
  const k = KINDS[r.kind];
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(
      fromForm({
        ...r,
        email_to: emails
          .split(/[,\s]+/)
          .map((x) => x.trim())
          .filter(Boolean),
      }),
    );
  };
  return (
    <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2" aria-label="Alert rule">
      <Field label="Name">
        <input
          required
          maxLength={120}
          className={inputClass}
          value={r.name}
          onChange={(e) => set({ name: e.target.value })}
        />
      </Field>
      <Field label="Type" hint={k.help}>
        <select
          className={inputClass}
          value={r.kind}
          onChange={(e) => set({ kind: e.target.value as AlertKind, threshold: null })}
        >
          {(Object.keys(KINDS) as AlertKind[]).map((x) => (
            <option key={x} value={x}>
              {KINDS[x].label}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Devices">
        <select
          className={inputClass}
          value={r.device_id ?? ''}
          onChange={(e) => set({ device_id: e.target.value || null })}
        >
          <option value="">All devices</option>
          {devices.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
              {d.is_simulated ? ' (simulated)' : ''}
            </option>
          ))}
        </select>
      </Field>
      {(r.kind === 'threshold' || r.kind === 'battery_low') && (
        <Field
          label="Field"
          hint={
            r.kind === 'battery_low' ? 'Default: battery_mv' : 'Name of a value, e.g. temperature'
          }
        >
          <input
            className={inputClass}
            required={r.kind === 'threshold'}
            value={r.field ?? ''}
            placeholder={r.kind === 'battery_low' ? 'battery_mv' : ''}
            onChange={(e) => set({ field: e.target.value })}
          />
        </Field>
      )}
      <div className="grid grid-cols-[auto_1fr] gap-2">
        {r.kind === 'threshold' && (
          <Field label="When">
            <select
              className={inputClass}
              value={r.operator ?? '>'}
              onChange={(e) => set({ operator: e.target.value as AlertOperator })}
            >
              {(['>', '>=', '<', '<='] as AlertOperator[]).map((o) => (
                <option key={o}>{o}</option>
              ))}
            </select>
          </Field>
        )}
        <Field label={k.thresholdLabel}>
          <input
            type="number"
            step="any"
            className={inputClass}
            required={r.kind === 'threshold' || r.kind === 'battery_low'}
            value={r.threshold ?? ''}
            onChange={(e) =>
              set({ threshold: e.target.value === '' ? null : Number(e.target.value) })
            }
          />
        </Field>
      </div>
      <Field label="Email to" hint="Comma-separated, up to 10">
        <input className={inputClass} value={emails} onChange={(e) => setEmails(e.target.value)} />
      </Field>
      <Field label="Webhook URL" hint="POST JSON, signed with X-NTN-Signature (HMAC-SHA256)">
        <input
          type="url"
          className={inputClass}
          value={r.webhook_url ?? ''}
          onChange={(e) => set({ webhook_url: e.target.value })}
        />
      </Field>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={r.enabled}
          onChange={(e) => set({ enabled: e.target.checked })}
        />
        Enabled
      </label>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" variant="primary" disabled={busy}>
          Save rule
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function describe(rule: AlertRule): string {
  switch (rule.kind) {
    case 'threshold':
      return `${rule.field} ${rule.operator} ${rule.threshold}`;
    case 'battery_low':
      return `${rule.field ?? 'battery_mv'} < ${rule.threshold}`;
    case 'no_data':
      return rule.threshold
        ? `no data for ${(rule.threshold / 3600).toFixed(1)} h`
        : 'no data for interval + 12 h';
    case 'delay':
      return `median delay > ${rule.threshold ?? 1.5} × modelled p90`;
  }
}

export function AlertsPage() {
  const org = useOrg();
  const { api } = useAuth();
  const qc = useQueryClient();
  const canEdit = org.role !== 'viewer';
  const base = `/orgs/${org.organisation_id}`;
  const rules = useAlertRules(org.organisation_id);
  const events = useAlertEvents(org.organisation_id);
  const devices = useDevices(org.organisation_id);
  const [editing, setEditing] = useState<AlertRule | 'new' | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ['org', org.organisation_id] });
  const deviceName = (id: string | null) =>
    id ? (devices.data?.find((d) => d.id === id)?.name ?? 'unknown device') : 'All devices';

  const save = useMutation({
    mutationFn: (r: AlertRuleInput) =>
      editing && editing !== 'new'
        ? api.put<AlertRule>(`${base}/alert-rules/${editing.id}`, r)
        : api.post<AlertRule>(`${base}/alert-rules`, r),
    onSuccess: () => {
      setEditing(null);
      void refresh();
    },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.del(`${base}/alert-rules/${id}`),
    onSuccess: () => void refresh(),
  });
  const test = useMutation({
    mutationFn: (id: string) => api.post<{ errors: string[] }>(`${base}/alert-rules/${id}/test`),
    onSuccess: (r) =>
      setInfo(
        r.errors.length
          ? `Test sent with problems: ${r.errors.join('; ')}`
          : 'Test notification sent.',
      ),
  });
  const evaluate = useMutation({
    mutationFn: () => api.post<EvaluateResult>(`${base}/alerts/evaluate`),
    onSuccess: (r) => {
      setInfo(`Checked ${r.checks} rule/device pairs: ${r.opened} opened, ${r.resolved} resolved.`);
      void refresh();
    },
  });
  const err = save.error ?? remove.error ?? test.error ?? evaluate.error;

  return (
    <div className="space-y-4">
      {err && <Notice tone="error">{errorText(err)}</Notice>}
      {info && <Notice tone="success">{info}</Notice>}
      {editing && (
        <Card title={editing === 'new' ? 'New alert rule' : `Edit ${editing.name}`}>
          <RuleForm
            initial={editing === 'new' ? EMPTY : editing}
            devices={devices.data ?? []}
            busy={save.isPending}
            onSubmit={(r) => save.mutate(r)}
            onCancel={() => setEditing(null)}
          />
        </Card>
      )}
      <Card
        title="Alert rules"
        actions={
          canEdit ? (
            <span className="flex gap-2">
              <Button onClick={() => evaluate.mutate()} disabled={evaluate.isPending}>
                Check now
              </Button>
              {!editing && (
                <Button variant="primary" onClick={() => setEditing('new')}>
                  + Add rule
                </Button>
              )}
            </span>
          ) : undefined
        }
      >
        <p className="mb-2 text-sm text-slate-600 dark:text-slate-300">
          Rules are checked every minute. An alert notifies once when it starts and once when it
          clears.
        </p>
        {rules.data?.length === 0 && <p className="text-sm">No rules yet.</p>}
        <ul className="divide-y divide-slate-100 dark:divide-slate-800">
          {rules.data?.map((r) => (
            <li
              key={r.id}
              className="flex flex-wrap items-start justify-between gap-2 py-2 text-sm"
            >
              <div>
                <div className="font-medium">
                  {r.name}
                  {!r.enabled && <span className="ml-2 text-xs text-slate-500">(disabled)</span>}
                </div>
                <div className="text-slate-600 dark:text-slate-300">
                  {KINDS[r.kind].label}: {describe(r)} · {deviceName(r.device_id)}
                </div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {r.email_to.length ? `email ${r.email_to.join(', ')}` : 'no email'}
                  {r.webhook_url ? ` · webhook ${r.webhook_url}` : ''}
                </div>
                {r.webhook_url && r.webhook_secret && (
                  <details className="text-xs">
                    <summary className="cursor-pointer">Webhook signing secret</summary>
                    <code className="break-all">{r.webhook_secret}</code>
                  </details>
                )}
              </div>
              {canEdit && (
                <span className="flex gap-1">
                  <Button onClick={() => test.mutate(r.id)}>Send test</Button>
                  <Button onClick={() => setEditing(r)}>Edit</Button>
                  <Button
                    variant="danger"
                    onClick={() =>
                      window.confirm(`Delete rule ${r.name} and its history?`) &&
                      remove.mutate(r.id)
                    }
                  >
                    Delete
                  </Button>
                </span>
              )}
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Alert history">
        {events.data?.length === 0 && <p className="text-sm">No alerts yet.</p>}
        {events.data && events.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <thead className="text-slate-600 dark:text-slate-300">
                <tr>
                  <th scope="col" className="py-1 pr-3 font-medium">
                    State
                  </th>
                  <th scope="col" className="py-1 pr-3 font-medium">
                    Rule
                  </th>
                  <th scope="col" className="py-1 pr-3 font-medium">
                    Device
                  </th>
                  <th scope="col" className="py-1 pr-3 font-medium">
                    Started
                  </th>
                  <th scope="col" className="py-1 pr-3 font-medium">
                    Details
                  </th>
                  <th scope="col" className="py-1 font-medium">
                    Sent via
                  </th>
                </tr>
              </thead>
              <tbody>
                {events.data.map((e) => (
                  <tr
                    key={e.id}
                    className="border-t border-slate-100 align-top dark:border-slate-800"
                  >
                    <td className="py-1 pr-3 whitespace-nowrap">
                      {e.resolved_at ? (
                        <span>
                          <span aria-hidden="true">✓ </span>Resolved
                        </span>
                      ) : (
                        <span className="font-medium text-amber-800 dark:text-amber-300">
                          <span aria-hidden="true">▲ </span>Open
                        </span>
                      )}
                    </td>
                    <td className="py-1 pr-3">{e.rule_name}</td>
                    <td className="py-1 pr-3">
                      {e.device_name}
                      {e.device_simulated && <SimulatedBadge />}
                    </td>
                    <td className="py-1 pr-3 tabular-nums">
                      {formatDateTime(e.started_at, 'local')}
                    </td>
                    <td className="py-1 pr-3">{e.message}</td>
                    <td className="py-1">
                      {e.notified.join(', ') || '–'}
                      {e.last_error && (
                        <div className="text-xs text-orange-800 dark:text-orange-300">
                          {e.last_error}
                        </div>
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
