/**
 * Chart colour tokens. Categorical slots come from the validated reference palette
 * (fixed order, separate steps per mode, CVD-checked on adjacent pairs). Identity is
 * never carried by colour alone: every chart has a legend, labels and a table view.
 */
import type { ResolvedTheme } from '../lib/theme';

export interface VizTokens {
  surface: string;
  textPrimary: string;
  textSecondary: string;
  grid: string;
  axis: string;
  series: string[]; // categorical, fixed order - never cycled
  status: { good: string; warning: string; serious: string; critical: string };
}

const STATUS = { good: '#0aac23', warning: '#fbb315', serious: '#f18a59', critical: '#dc3c3d' };

export const TOKENS: Record<ResolvedTheme, VizTokens> = {
  light: {
    surface: '#ffffff',
    textPrimary: '#191919',
    textSecondary: '#666666',
    grid: '#ececec',
    axis: '#bdbdbd',
    series: [
      '#257de0',
      '#f47230',
      '#00b894',
      '#f2a600',
      '#ee7fac',
      '#008a17',
      '#6a4ce2',
      '#ec4647',
    ],
    status: STATUS,
  },
  dark: {
    surface: '#191919',
    textPrimary: '#efefef',
    textSecondary: '#9c9c9c',
    grid: '#2e2e2e',
    axis: '#555555',
    series: [
      '#338ced',
      '#e76624',
      '#00a888',
      '#d28e05',
      '#e24d8b',
      '#0aac23',
      '#9887ef',
      '#eb6263',
    ],
    status: STATUS,
  },
};

/**
 * Colour for the i-th entity. Past 8 entities colour stops carrying identity (it would
 * need a generated hue): everything takes slot 1 and labels/tooltips identify marks.
 */
export function seriesColor(tokens: VizTokens, index: number, total: number): string {
  if (total > tokens.series.length) return tokens.series[0]!;
  return tokens.series[index % tokens.series.length]!;
}
