import { StatusPill } from '../components/StatusPill';
import { useLiveHealth, useReadyHealth } from '../hooks/useHealth';

export function SystemStatusPage() {
  const live = useLiveHealth();
  const ready = useReadyHealth();

  return (
    <section aria-labelledby="status-heading" className="space-y-4">
      <h2 id="status-heading" className="text-lg font-semibold">
        System status
      </h2>

      <dl className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-slate-200 p-4 dark:border-slate-700">
          <dt className="text-sm text-slate-500 dark:text-slate-400">API</dt>
          <dd className="mt-1">
            {live.isPending && <StatusPill tone="pending" label="Checking" />}
            {live.isError && <StatusPill tone="error" label="Unreachable" />}
            {live.data && (
              <span className="flex flex-wrap items-center gap-2">
                <StatusPill tone="ok" label="Up" />
                <span className="text-sm text-slate-600 dark:text-slate-300">
                  v{live.data.version} · {live.data.environment}
                </span>
              </span>
            )}
          </dd>
        </div>

        {ready.data &&
          Object.entries(ready.data.checks).map(([name, result]) => (
            <div
              key={name}
              className="rounded-lg border border-slate-200 p-4 dark:border-slate-700"
            >
              <dt className="text-sm capitalize text-slate-500 dark:text-slate-400">{name}</dt>
              <dd className="mt-1">
                <StatusPill
                  tone={result === 'ok' ? 'ok' : 'error'}
                  label={result === 'ok' ? 'OK' : result}
                />
              </dd>
            </div>
          ))}
      </dl>
    </section>
  );
}
