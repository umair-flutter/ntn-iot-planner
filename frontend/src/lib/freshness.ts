/**
 * Freshness of a device's data. With store-and-forward, data normally arrives in bursts
 * hours apart, so "fresh" allows the reporting interval plus a contact-gap allowance
 * (default 12 h, about the longest gap seen for a small LEO constellation).
 */

export type Freshness = 'fresh' | 'late' | 'stale' | 'never';

export const GAP_ALLOWANCE_S = 12 * 3600;

export function freshness(
  lastReceivedIso: string | null,
  reportingIntervalS: number,
  now = Date.now(),
  allowanceS = GAP_ALLOWANCE_S,
): Freshness {
  if (!lastReceivedIso) return 'never';
  const age = (now - Date.parse(lastReceivedIso)) / 1000;
  const budget = reportingIntervalS + allowanceS;
  if (age <= budget) return 'fresh';
  if (age <= 2 * budget) return 'late';
  return 'stale';
}

export const FRESHNESS_LABEL: Record<Freshness, { icon: string; text: string; cls: string }> = {
  fresh: {
    icon: '●',
    text: 'Fresh',
    cls: 'border-green-600 text-green-800 dark:border-green-500 dark:text-green-300',
  },
  late: {
    icon: '▲',
    text: 'Late',
    cls: 'border-amber-500 text-amber-900 dark:border-amber-400 dark:text-amber-200',
  },
  stale: {
    icon: '■',
    text: 'Stale',
    cls: 'border-red-600 text-red-800 dark:border-red-500 dark:text-red-300',
  },
  never: {
    icon: '○',
    text: 'No data',
    cls: 'border-slate-400 text-slate-600 dark:text-slate-300',
  },
};

export function relativeAge(iso: string | null, now = Date.now()): string {
  if (!iso) return 'never';
  const s = Math.max(0, (now - Date.parse(iso)) / 1000);
  if (s < 90) return `${Math.round(s)} s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  if (s < 2 * 86400) return `${(s / 3600).toFixed(1)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}
