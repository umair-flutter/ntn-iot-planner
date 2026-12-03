import { freshness, FRESHNESS_LABEL, relativeAge } from '../../lib/freshness';

export function FreshnessBadge({
  lastReceived,
  intervalS,
}: {
  lastReceived: string | null;
  intervalS: number;
}) {
  const f = freshness(lastReceived, intervalS);
  const l = FRESHNESS_LABEL[f];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-xs font-medium ${l.cls}`}
      title={`Last data received ${relativeAge(lastReceived)}. Fresh = within the reporting interval plus 12 h for store-and-forward gaps.`}
    >
      <span aria-hidden="true">{l.icon}</span>
      {l.text}
    </span>
  );
}
