import { useState, type FormEvent } from 'react';

import type { Device, DeviceInput } from '../../api/types';
import { Button, Field, inputClass } from '../../components/ui';
import { useReferenceData } from './queries';

const EMPTY: DeviceInput = {
  name: '',
  external_id: null,
  description: null,
  payload_schema_id: null,
  constellation_id: null,
  modem_profile_id: null,
  latitude: null,
  longitude: null,
  altitude_m: 0,
  reporting_interval_s: 3600,
  battery_capacity_mah: null,
  is_simulated: false,
};

const num = (v: string) => (v === '' ? null : Number(v));

export function DeviceForm({
  initial,
  onSubmit,
  onCancel,
  busy,
}: {
  initial?: Device;
  onSubmit: (d: DeviceInput) => void;
  onCancel: () => void;
  busy: boolean;
}) {
  const ref = useReferenceData();
  const [d, setD] = useState<DeviceInput>(initial ? { ...EMPTY, ...initial } : EMPTY);
  const set = <K extends keyof DeviceInput>(k: K, v: DeviceInput[K]) =>
    setD((x) => ({ ...x, [k]: v }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(d);
  };
  return (
    <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2" aria-label="Device">
      <Field label="Name">
        <input
          required
          maxLength={120}
          className={inputClass}
          value={d.name}
          onChange={(e) => set('name', e.target.value)}
        />
      </Field>
      <Field label="Serial / external id" hint="Optional">
        <input
          className={inputClass}
          value={d.external_id ?? ''}
          onChange={(e) => set('external_id', e.target.value || null)}
        />
      </Field>
      <Field label="Latitude (°)" hint="Deployed location; used for pass and delay predictions">
        <input
          type="number"
          step="any"
          min={-90}
          max={90}
          className={inputClass}
          value={d.latitude ?? ''}
          onChange={(e) => set('latitude', num(e.target.value))}
        />
      </Field>
      <Field label="Longitude (°)">
        <input
          type="number"
          step="any"
          min={-180}
          max={180}
          className={inputClass}
          value={d.longitude ?? ''}
          onChange={(e) => set('longitude', num(e.target.value))}
        />
      </Field>
      <Field label="Reporting interval (minutes)">
        <input
          type="number"
          min={1}
          max={10080}
          required
          className={inputClass}
          value={d.reporting_interval_s / 60}
          onChange={(e) => set('reporting_interval_s', Math.round(Number(e.target.value) * 60))}
        />
      </Field>
      <Field label="Battery capacity (mAh)" hint="Optional; for battery alerts and estimates">
        <input
          type="number"
          min={1}
          className={inputClass}
          value={d.battery_capacity_mah ?? ''}
          onChange={(e) => set('battery_capacity_mah', num(e.target.value))}
        />
      </Field>
      <Field label="Payload schema" hint="Needed to decode packed (binary) uplinks">
        <select
          className={inputClass}
          value={d.payload_schema_id ?? ''}
          onChange={(e) => set('payload_schema_id', e.target.value || null)}
        >
          <option value="">None (JSON values only)</option>
          {ref.schemas.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} v{s.version} ({s.packed_bytes} bytes){s.is_example ? ' – example' : ''}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Constellation" hint="For the predicted delay and contact plan">
        <select
          className={inputClass}
          value={d.constellation_id ?? ''}
          onChange={(e) => set('constellation_id', e.target.value || null)}
        >
          <option value="">None</option>
          {ref.constellations.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </Field>
      <Field label="Modem profile">
        <select
          className={inputClass}
          value={d.modem_profile_id ?? ''}
          onChange={(e) => set('modem_profile_id', e.target.value || null)}
        >
          <option value="">None</option>
          {ref.modems.map((m) => (
            <option key={m.id} value={m.id}>
              {m.name}
            </option>
          ))}
        </select>
      </Field>
      <label className="flex items-center gap-2 self-end pb-2 text-sm">
        <input
          type="checkbox"
          checked={d.is_simulated}
          onChange={(e) => set('is_simulated', e.target.checked)}
        />
        Simulated device (the simulator sends its data)
      </label>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" variant="primary" disabled={busy}>
          {initial ? 'Save' : 'Create device'}
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}
