import { useState, type FormEvent, type ReactNode } from 'react';

import type { ConstellationSummary, GroundStation, ModemProfile } from '../../api/types';
import { LocationMap } from './LocationMap';
import type { PlannerParams } from './params';

interface Props {
  params: PlannerParams;
  constellations: ConstellationSummary[];
  profiles: ModemProfile[];
  stations: GroundStation[];
  busy: boolean;
  onSubmit: (p: PlannerParams) => void;
}

const field =
  'mt-1 block w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-slate-900 ' +
  'focus:border-sky-600 focus:outline-none focus:ring-2 focus:ring-sky-600/30 ' +
  'dark:border-slate-600 dark:bg-slate-900 dark:text-slate-100';

function Num({
  label,
  value,
  onChange,
  min,
  max,
  step = 'any',
  unit,
  hint,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step?: number | 'any';
  unit?: string;
  hint?: string;
}) {
  return (
    <label className="block text-sm">
      <span className="font-medium">
        {label}
        {unit && <span className="font-normal text-slate-500 dark:text-slate-400"> ({unit})</span>}
      </span>
      <input
        type="number"
        className={field}
        value={Number.isFinite(value) ? value : ''}
        min={min}
        max={max}
        step={step}
        required
        onChange={(e) => onChange(e.target.valueAsNumber)}
      />
      {hint && (
        <span className="mt-0.5 block text-xs text-slate-500 dark:text-slate-400">{hint}</span>
      )}
    </label>
  );
}

function Fieldset({ legend, children }: { legend: string; children: ReactNode }) {
  return (
    <fieldset className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
      <legend className="px-1 text-sm font-semibold">{legend}</legend>
      <div className="grid grid-cols-2 gap-3">{children}</div>
    </fieldset>
  );
}

export function PlannerForm({ params, constellations, profiles, stations, busy, onSubmit }: Props) {
  const [draft, setDraft] = useState(params);
  // A new URL (submit, back button, shared link) resets the draft; the map stays mounted.
  const [seen, setSeen] = useState(params);
  if (seen !== params) {
    setSeen(params);
    setDraft(params);
  }
  const set = <K extends keyof PlannerParams>(k: K, v: PlannerParams[K]) =>
    setDraft((d) => ({ ...d, [k]: v }));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit(draft);
  };

  return (
    <form onSubmit={submit} className="space-y-4" aria-label="Planner inputs">
      <LocationMap
        lat={draft.lat}
        lon={draft.lon}
        stations={stations}
        onPick={(lat, lon) => setDraft((d) => ({ ...d, lat, lon }))}
      />

      <Fieldset legend="Device location">
        <Num
          label="Latitude"
          unit="°"
          value={draft.lat}
          min={-90}
          max={90}
          onChange={(v) => set('lat', v)}
        />
        <Num
          label="Longitude"
          unit="°"
          value={draft.lon}
          min={-180}
          max={180}
          onChange={(v) => set('lon', v)}
        />
        <Num
          label="Altitude"
          unit="m"
          value={draft.alt}
          min={-500}
          max={10000}
          onChange={(v) => set('alt', v)}
        />
        <Num
          label="Min. elevation"
          unit="°"
          value={draft.minEl}
          min={0}
          max={89.9}
          onChange={(v) => set('minEl', v)}
          hint="Lowest usable angle above the horizon"
        />
      </Fieldset>

      <Fieldset legend="Satellites">
        <label className="col-span-2 block text-sm">
          <span className="font-medium">Constellation</span>
          <select
            className={field}
            value={draft.constellation}
            required
            onChange={(e) => set('constellation', e.target.value)}
          >
            {constellations.length === 0 && <option value="">No constellations yet</option>}
            {constellations.map((c) => (
              <option key={c.id} value={c.slug}>
                {c.name} ({c.satellite_count} satellites
                {c.stale_tle_count ? `, ${c.stale_tle_count} stale TLE` : ''})
              </option>
            ))}
          </select>
        </label>
        <Num
          label="Days to predict"
          value={draft.days}
          min={0.1}
          max={7}
          onChange={(v) => set('days', v)}
        />
        <Num
          label="Report every"
          unit="min"
          value={draft.intervalMin}
          min={1}
          max={10080}
          onChange={(v) => set('intervalMin', v)}
        />
      </Fieldset>

      <details className="rounded-lg border border-slate-200 p-3 dark:border-slate-700">
        <summary className="cursor-pointer text-sm font-semibold">Delay model options</summary>
        <div className="mt-3 grid grid-cols-2 gap-3">
          <label className="col-span-2 flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={draft.bundle}
              onChange={(e) => set('bundle', e.target.checked)}
            />
            Bundle queued readings into one uplink per pass
          </label>
          <Num
            label="Skip passes shorter than"
            unit="s"
            value={draft.minPassS}
            min={0}
            max={3600}
            onChange={(v) => set('minPassS', v)}
          />
          <Num
            label="Session length"
            unit="s"
            value={draft.sessionS}
            min={1}
            max={600}
            onChange={(v) => set('sessionS', v)}
          />
          <label className="block text-sm">
            <span className="font-medium">Satellite buffer</span>
            <span className="text-slate-500 dark:text-slate-400">
              {' '}
              (messages, blank = unlimited)
            </span>
            <input
              type="number"
              className={field}
              min={1}
              value={draft.bufferLimit ?? ''}
              onChange={(e) =>
                set(
                  'bufferLimit',
                  Number.isFinite(e.target.valueAsNumber) ? e.target.valueAsNumber : null,
                )
              }
            />
          </label>
          <Num
            label="Ground latency"
            unit="s"
            value={draft.groundLatencyS}
            min={0}
            max={86400}
            onChange={(v) => set('groundLatencyS', v)}
          />
        </div>
      </details>

      <Fieldset legend="Battery and modem">
        <Num
          label="Capacity"
          unit="mAh"
          value={draft.capacityMah}
          min={1}
          max={1000000}
          onChange={(v) => set('capacityMah', v)}
        />
        <Num
          label="Derating"
          unit="%"
          value={draft.deratingPct}
          min={0}
          max={99}
          onChange={(v) => set('deratingPct', v)}
          hint="Ageing, temperature, cut-off"
        />
        <Num
          label="Sensor charge per reading"
          unit="µAh"
          value={draft.sensorUah}
          min={0}
          max={1000000}
          onChange={(v) => set('sensorUah', v)}
          hint="µAh = mJ ÷ V ÷ 3.6"
        />
        <label className="block text-sm">
          <span className="font-medium">Modem profile</span>
          <select
            className={field}
            value={draft.modem || profiles[0]?.id || ''}
            onChange={(e) => set('modem', e.target.value)}
          >
            {profiles.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      </Fieldset>

      <button
        type="submit"
        disabled={!draft.constellation}
        className="w-full rounded-md bg-sky-700 px-4 py-2 font-semibold text-white hover:bg-sky-800 focus:outline-none focus:ring-2 focus:ring-sky-600 focus:ring-offset-2 disabled:opacity-60 dark:focus:ring-offset-slate-950"
      >
        {busy ? 'Calculating…' : 'Run plan'}
      </button>
    </form>
  );
}
