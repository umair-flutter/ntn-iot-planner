import { BarChart, CustomChart, LineChart, ScatterChart } from 'echarts/charts';
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
} from 'echarts/components';
import * as echarts from 'echarts/core';
import { SVGRenderer } from 'echarts/renderers';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { useTheme } from '../lib/theme';
import { TOKENS, type VizTokens } from './palette';

echarts.use([
  LineChart,
  BarChart,
  ScatterChart,
  CustomChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  DataZoomComponent,
  MarkLineComponent,
  SVGRenderer,
]);

export type EChartsOption = echarts.EChartsCoreOption;

interface Props {
  /** Build the option from theme tokens, so dark mode gets its own steps. */
  option: (t: VizTokens) => EChartsOption;
  height: number;
  /** Accessible name; the visual chart is summarised, the table carries the data. */
  label: string;
  /** Data table shown on demand (accessibility, print, colour-vision deficiency). */
  table?: ReactNode;
  testId?: string;
}

export function EChart({ option, height, label, table, testId }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const { resolved } = useTheme();
  const [showTable, setShowTable] = useState(false);
  const tokens = TOKENS[resolved];

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const chart = echarts.init(el, undefined, { renderer: 'svg' });
    chartRef.current = chart;
    const ro =
      typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => chart.resize());
    ro?.observe(el);
    return () => {
      ro?.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(
      {
        backgroundColor: 'transparent',
        textStyle: { color: tokens.textSecondary, fontFamily: 'inherit' },
        animation: false,
        ...option(tokens),
      },
      { notMerge: true },
    );
  }, [option, tokens]);

  return (
    <figure className="m-0" data-testid={testId}>
      <div ref={ref} role="img" aria-label={label} style={{ height, width: '100%' }} />
      {table && (
        <figcaption className="mt-1">
          <button
            type="button"
            className="text-sm text-slate-600 underline underline-offset-2 hover:no-underline dark:text-slate-300"
            aria-expanded={showTable}
            onClick={() => setShowTable((v) => !v)}
          >
            {showTable ? 'Hide data table' : 'Show data table'}
          </button>
          {showTable && <div className="mt-2 max-h-72 overflow-auto">{table}</div>}
        </figcaption>
      )}
    </figure>
  );
}

/**
 * Shared axis styling: recessive grid and axes, text in text tokens. A y-axis title sits
 * above the axis, left-aligned, so it is never clipped by the plot edge.
 */
export function axisStyle(t: VizTokens, axis: 'x' | 'y' = 'x') {
  return {
    axisLine: { lineStyle: { color: t.axis } },
    axisTick: { show: false },
    axisLabel: { color: t.textSecondary },
    splitLine: { lineStyle: { color: t.grid } },
    nameTextStyle:
      axis === 'y' ? { color: t.textSecondary, align: 'left' } : { color: t.textSecondary },
  };
}

export function tooltipStyle(t: VizTokens) {
  return {
    backgroundColor: t.surface,
    borderColor: t.axis,
    textStyle: { color: t.textPrimary },
    confine: true,
  };
}
