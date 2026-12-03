import { useCallback } from 'react';

import type { PowerPlanResponse } from '../../api/types';
import { formatDuration, formatInterval, formatLife } from '../../lib/format';
import { axisStyle, EChart, tooltipStyle, type EChartsOption } from '../../viz/EChart';
import type { VizTokens } from '../../viz/palette';

/**
 * Two small charts sharing the same x axis (reporting interval) instead of one dual-axis
 * chart: battery life in one, delivery delay in the other.
 */
export function BatteryCharts({
  plan,
  intervalMin,
}: {
  plan: PowerPlanResponse;
  intervalMin: number;
}) {
  const labels = plan.sweep.map((p) => formatInterval(p.interval_min));
  const chosen = plan.sweep.findIndex((p) => p.interval_min === intervalMin);

  const lifeOption = useCallback(
    (t: VizTokens): EChartsOption => ({
      grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
      tooltip: {
        ...tooltipStyle(t),
        trigger: 'axis',
        valueFormatter: (v: number) => formatLife(v * 365.25),
      },
      xAxis: {
        type: 'category',
        data: labels,
        name: 'Report every',
        nameLocation: 'middle',
        nameGap: 28,
        ...axisStyle(t),
        splitLine: { show: false },
      },
      yAxis: { type: 'value', name: 'Battery life (years)', min: 0, ...axisStyle(t, 'y') },
      series: [
        {
          type: 'line',
          name: 'Battery life',
          data: plan.sweep.map((p, i) => ({
            value: +(p.battery_life_days / 365.25).toFixed(2),
            symbolSize: i === chosen ? 12 : 8,
            label:
              i === chosen
                ? { show: true, position: 'top', color: t.textPrimary, formatter: 'your plan' }
                : undefined,
          })),
          color: t.series[0],
          lineStyle: { width: 2 },
          symbol: 'circle',
        },
      ],
    }),
    [plan, labels, chosen],
  );

  const delayOption = useCallback(
    (t: VizTokens): EChartsOption => ({
      grid: { left: 8, right: 24, top: 36, bottom: 8, containLabel: true },
      legend: { top: 0, textStyle: { color: t.textPrimary } },
      tooltip: {
        ...tooltipStyle(t),
        trigger: 'axis',
        valueFormatter: (v: number | null) => (v === null ? '–' : formatDuration(v * 3600)),
      },
      xAxis: {
        type: 'category',
        data: labels,
        name: 'Report every',
        nameLocation: 'middle',
        nameGap: 28,
        ...axisStyle(t),
        splitLine: { show: false },
      },
      yAxis: { type: 'value', name: 'Delay (hours)', min: 0, ...axisStyle(t, 'y') },
      series: [
        ['Median delay', 'median_delay_s', t.series[0]],
        ['p90 delay', 'p90_delay_s', t.series[1]],
      ].map(([name, key, color]) => ({
        type: 'line',
        name,
        color,
        symbol: 'circle',
        symbolSize: 8,
        lineStyle: { width: 2 },
        data: plan.sweep.map((p) => {
          const v = p[key as 'median_delay_s' | 'p90_delay_s'];
          return v === null ? null : +(v / 3600).toFixed(2);
        }),
      })),
    }),
    [plan, labels],
  );

  const table = (
    <table className="w-full text-left text-sm tabular-nums">
      <thead>
        <tr>
          <th scope="col">Report every</th>
          <th scope="col">Sessions/day</th>
          <th scope="col">Battery life</th>
          <th scope="col">Median delay</th>
          <th scope="col">p90 delay</th>
        </tr>
      </thead>
      <tbody>
        {plan.sweep.map((p) => (
          <tr key={p.interval_min}>
            <td>{formatInterval(p.interval_min)}</td>
            <td>{p.sessions_per_day.toFixed(2)}</td>
            <td>{formatLife(p.battery_life_days)}</td>
            <td>{formatDuration(p.median_delay_s)}</td>
            <td>{formatDuration(p.p90_delay_s)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div>
        <h4 className="mb-1 text-sm font-medium">Battery life vs reporting interval</h4>
        <EChart
          option={lifeOption}
          height={260}
          testId="battery-chart"
          table={table}
          label="Battery life for each reporting interval; reporting less often lasts longer."
        />
      </div>
      <div>
        <h4 className="mb-1 text-sm font-medium">Delivery delay vs reporting interval</h4>
        <EChart
          option={delayOption}
          height={260}
          label="Median and p90 delivery delay for each reporting interval."
        />
      </div>
    </div>
  );
}
