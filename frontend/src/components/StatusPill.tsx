type Tone = 'ok' | 'warn' | 'error' | 'pending';

// Colour is never the only signal: every pill carries a text label and an icon glyph.
const TONES: Record<Tone, { cls: string; icon: string }> = {
  ok: { cls: 'bg-sky-100 text-sky-900 dark:bg-sky-900 dark:text-sky-100', icon: '●' },
  warn: { cls: 'bg-amber-100 text-amber-900 dark:bg-amber-900 dark:text-amber-100', icon: '▲' },
  error: {
    cls: 'bg-orange-200 text-orange-950 dark:bg-orange-900 dark:text-orange-100',
    icon: '✕',
  },
  pending: { cls: 'bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-200', icon: '…' },
};

export function StatusPill({ tone, label }: { tone: Tone; label: string }) {
  const t = TONES[tone];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-sm font-medium ${t.cls}`}
    >
      <span aria-hidden="true">{t.icon}</span>
      {label}
    </span>
  );
}
