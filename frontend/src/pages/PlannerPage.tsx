import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { useSearchParams } from 'react-router';

import { BatteryCharts } from '../features/planner/BatteryCharts';
import { ContactTimeline } from '../features/planner/ContactTimeline';
import { DelayChart } from '../features/planner/DelayChart';
import {
  decodeParams,
  encodeParams,
  isRunnable,
  type PlannerParams,
} from '../features/planner/params';
import { PassTable } from '../features/planner/PassTable';
import { PlannerForm } from '../features/planner/PlannerForm';
import {
  useConstellations,
  useDelayModel,
  useGroundStations,
  useModemProfiles,
  usePasses,
  usePowerPlan,
} from '../features/planner/queries';
import { BatteryCard, DelayCard, NextPassCard } from '../features/planner/SummaryCards';
import { tzLabel } from '../lib/format';

function Section({
  title,
  children,
  aside,
}: {
  title: string;
  children: ReactNode;
  aside?: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-slate-200 p-4 dark:border-slate-700">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p
      role="alert"
      className="rounded-md border border-orange-300 bg-orange-50 p-3 text-sm text-orange-950 dark:border-orange-800 dark:bg-orange-950 dark:text-orange-100"
    >
      ✕ {error instanceof Error ? error.message : 'Request failed'}
    </p>
  );
}

function ShareButton() {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium hover:bg-slate-100 dark:border-slate-600 dark:hover:bg-slate-800"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(window.location.href);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          window.prompt('Copy this link', window.location.href);
        }
      }}
    >
      {copied ? 'Link copied' : 'Copy share link'}
    </button>
  );
}

export function PlannerPage() {
  const [search, setSearch] = useSearchParams();
  const params = useMemo(() => decodeParams(search), [search]);
  const apply = (p: PlannerParams) => setSearch(encodeParams(p));

  const constellations = useConstellations();
  const profiles = useModemProfiles();
  const stations = useGroundStations();

  // First visit: pick the first constellation so a plan shows straight away.
  useEffect(() => {
    const first = constellations.data?.[0];
    if (!params.constellation && first) {
      setSearch(encodeParams({ ...params, constellation: first.slug }), { replace: true });
    }
  }, [constellations.data, params, setSearch]);

  const modemId = params.modem || profiles.data?.[0]?.id;
  const passes = usePasses(params);
  const delay = useDelayModel(params);
  const power = usePowerPlan(params, modemId);
  const busy = passes.isFetching || delay.isFetching || power.isFetching;

  const warnings = [
    ...new Set([
      ...(delay.data?.warnings ?? []),
      ...(power.data?.warnings ?? []).filter((w) => w.startsWith('Example modem')),
      ...(passes.data?.tle_warnings ?? []).map(
        (w) => `TLE for ${w.satellite_name} is ${w.age_days.toFixed(1)} days old: accuracy drops.`,
      ),
    ]),
  ];

  const setTz = (tz: 'local' | 'utc') => apply({ ...params, tz });

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(320px,380px)_1fr]">
      <aside>
        <h1 className="mb-1 text-2xl font-bold">Plan a satellite IoT device</h1>
        <p className="mb-4 text-sm text-slate-600 dark:text-slate-300">
          When can your device reach a satellite, how late will its data arrive, and how long will
          the battery last? No account needed.
        </p>
        <PlannerForm
          params={params}
          constellations={constellations.data ?? []}
          profiles={profiles.data ?? []}
          stations={stations.data ?? []}
          busy={busy}
          onSubmit={apply}
        />
      </aside>

      <div className="min-w-0 space-y-6" aria-busy={busy}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm" role="group" aria-label="Time zone">
            <span>Times in</span>
            {(['local', 'utc'] as const).map((tz) => (
              <button
                key={tz}
                type="button"
                aria-pressed={params.tz === tz}
                onClick={() => setTz(tz)}
                className={`rounded-md border px-2 py-1 ${
                  params.tz === tz
                    ? 'border-sky-700 bg-sky-700 text-white'
                    : 'border-slate-300 dark:border-slate-600'
                }`}
              >
                {tz === 'utc' ? 'UTC' : tzLabel('local')}
              </button>
            ))}
          </div>
          <ShareButton />
        </div>

        {!isRunnable(params) && constellations.data?.length === 0 && (
          <p className="rounded-md border border-dashed border-slate-300 p-4 dark:border-slate-600">
            No constellation is set up yet. An admin can add one with{' '}
            <code>python -m app.cli add-from-celestrak</code>.
          </p>
        )}

        <ErrorNote error={passes.error ?? delay.error ?? power.error ?? constellations.error} />

        {warnings.length > 0 && (
          <ul className="space-y-1 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-100">
            {warnings.map((w) => (
              <li key={w}>
                <span aria-hidden="true">▲ </span>
                {w}
              </li>
            ))}
          </ul>
        )}

        <div className="grid gap-4 md:grid-cols-3">
          <NextPassCard passes={passes.data} tz={params.tz} />
          <DelayCard delay={delay.data} />
          <BatteryCard plan={power.data} />
        </div>

        {delay.data && (
          <Section title="Contact timeline">
            <p className="mb-2 text-sm text-slate-600 dark:text-slate-300">
              Top row: when a satellite is above your device (uplink). Other rows: when the same
              satellites see a ground station (downlink). Scroll or drag the slider to zoom.
            </p>
            <ContactTimeline delay={delay.data} tz={params.tz} />
          </Section>
        )}

        {delay.data && (
          <Section title="How late does data arrive?">
            <DelayChart delay={delay.data} />
          </Section>
        )}

        {power.data && (
          <Section title="Battery life and reporting interval">
            <BatteryCharts plan={power.data} intervalMin={params.intervalMin} />
          </Section>
        )}

        {passes.data && (
          <Section
            title={`Passes (${passes.data.passes.length})`}
            aside={
              <span className="text-sm text-slate-600 dark:text-slate-300">
                Times: {tzLabel(params.tz)}
              </span>
            }
          >
            <PassTable passes={passes.data.passes} tz={params.tz} />
          </Section>
        )}

        <p className="text-xs text-slate-500 dark:text-slate-400">
          Orbit data: CelesTrak GP element sets, propagated with SGP4. Ground stations and modem
          profiles marked as examples are illustrative only, not any operator&apos;s network or a
          vendor&apos;s datasheet. See the delay model documentation for assumptions.
        </p>
      </div>
    </div>
  );
}
