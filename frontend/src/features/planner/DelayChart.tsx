import { useCallback, useMemo } from 'react';

import type { DelayModelResponse, DelayStats } from '../../api/types';
import { formatDuration } from '../../lib/format';
import { axisStyle, EChart, tooltipStyle, type EChartsOption } from '../../viz/EChart';
import type { VizTokens } from '../../viz/palette';

/**
 * Cumulative share of ALL readings delivered within a given delay. Undelivered readings
 * never count, so a curve that tops out below 100 % shows readings that never arrived.
 */
export function cdfPoints(samples: number[], stats: DelayStats): [number, number][] {
  if (!samples.length || !stats.readings) return [];
  const sorted = [...samples].sort((a, b) => a - b);
  const scale = (100 * stats.delivered) / stats.readings;
  const pts: [number, number][] = [[0, 0]];
  sorted.forEach((s, i) => pts.push([s / 3600, ((i + 1) / sorted.length) * scale]));
  return pts;
}

export function DelayChart({ delay }: { delay: DelayModelResponse }) {
  const sf = useMemo(() => cdfPoints(delay.sf_delays_s, delay.store_and_forward), [delay]);
  const bp = useMemo(() => cdfPoints(delay.bp_delays_s, delay.bent_pipe), [delay]);

  const option = useCallback(
    (t: VizTokens): EChartsOption => {
      const line = (name: string, data: [number, number][], color: string) => ({
        type: 'line',
        name,
        data,
        step: 'end',
        showSymbol: false,
        color,
        lineStyle: { width: 2 },
        emphasis: { focus: 'series' },
      });
      return {
        grid: { left: 8, right: 24, top: 36, bottom: 8, containLabel: true },
        legend: { top: 0, textStyle: { color: t.textPrimary } },
        tooltip: {
          ...tooltipStyle(t),
          trigger: 'axis',
          axisPointer: { type: 'line', lineStyle: { color: t.axis } },
          valueFormatter: (v: number) => `${v.toFixed(1)} %`,
        },
        xAxis: {
          type: 'value',
          name: 'Delay (hours)',
          nameLocation: 'middle',
          nameGap: 26,
          min: 0,
          ...axisStyle(t),
        },
        yAxis: {
          type: 'value',
          name: '% of readings delivered',
          min: 0,
          max: 100,
          ...axisStyle(t, 'y'),
        },
        series: [line('Store-and-forward', sf, t.series[0]!), line('Bent-pipe', bp, t.series[1]!)],
      };
    },
    [sf, bp],
  );

  const rows: [string, (s: DelayStats) => string][] = [
    ['Delivered', (s) => `${s.delivered} / ${s.readings}`],
    ['Median', (s) => formatDuration(s.median_delay_s)],
    ['p90', (s) => formatDuration(s.p90_delay_s)],
    ['Worst', (s) => formatDuration(s.worst_delay_s)],
    ['≤ 1 h', (s) => `${s.pct_within_1h.toFixed(1)} %`],
    ['≤ 6 h', (s) => `${s.pct_within_6h.toFixed(1)} %`],
    ['≤ 24 h', (s) => `${s.pct_within_24h.toFixed(1)} %`],
    ['Longest gap', (s) => formatDuration(s.longest_gap_s)],
    ['Radio sessions/day', (s) => s.sessions_per_day.toFixed(2)],
  ];
  const table = (
    <table className="w-full text-left text-sm tabular-nums">
      <thead>
        <tr>
          <th scope="col">Measure</th>
          <th scope="col">Store-and-forward</th>
          <th scope="col">Bent-pipe</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, f]) => (
          <tr key={name}>
            <th scope="row" className="font-normal">
              {name}
            </th>
            <td>{f(delay.store_and_forward)}</td>
            <td>{f(delay.bent_pipe)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <EChart
      option={option}
      height={300}
      label={`Delivery delay distribution. Store-and-forward median ${formatDuration(
        delay.store_and_forward.median_delay_s,
      )}; bent-pipe median ${formatDuration(delay.bent_pipe.median_delay_s)}.`}
      table={table}
      testId="delay-chart"
    />
  );
}
