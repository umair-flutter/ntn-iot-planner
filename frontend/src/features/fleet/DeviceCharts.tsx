import { useCallback, useMemo } from 'react';

import type { Reading } from '../../api/types';
import { formatDateTime, formatDuration, type Tz } from '../../lib/format';
import { axisStyle, EChart, tooltipStyle, type EChartsOption } from '../../viz/EChart';
import type { VizTokens } from '../../viz/palette';
import { delayHistogram, seriesFor, summarize } from './deviceStats';

/** One small chart per value: a single measure, so a single colour and no legend. */
export function ValueChart({
  readings,
  field,
  tz,
}: {
  readings: Reading[];
  field: string;
  tz: Tz;
}) {
  const data = useMemo(() => seriesFor(readings, field), [readings, field]);
  const option = useCallback(
    (t: VizTokens): EChartsOption => ({
      grid: { left: 56, right: 16, top: 28, bottom: 28 },
      tooltip: {
        ...tooltipStyle(t),
        trigger: 'axis',
        axisPointer: { type: 'line', lineStyle: { color: t.axis } },
        valueFormatter: (v: number) => String(Math.round(v * 1000) / 1000),
      },
      xAxis: { type: 'time', ...axisStyle(t) },
      yAxis: { type: 'value', scale: true, ...axisStyle(t, 'y') },
      series: [
        {
          type: 'line',
          name: field,
          data,
          showSymbol: data.length < 60,
          symbolSize: 8,
          lineStyle: { width: 2, color: t.series[0] },
          itemStyle: { color: t.series[0] },
        },
      ],
    }),
    [data, field],
  );
  return (
    <EChart
      option={option}
      height={180}
      label={`${field} over time, ${data.length} readings`}
      table={
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              <th scope="col" className="font-medium">
                Measured
              </th>
              <th scope="col" className="font-medium">
                {field}
              </th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {[...data]
              .reverse()
              .slice(0, 300)
              .map(([ts, v]) => (
                <tr key={ts}>
                  <td>{formatDateTime(new Date(ts).toISOString(), tz)}</td>
                  <td>{v}</td>
                </tr>
              ))}
          </tbody>
        </table>
      }
    />
  );
}

/** Measured delivery delays next to the model's prediction for the same place and period. */
export function DelayHistogram({
  measuredS,
  modelledS,
}: {
  measuredS: number[];
  modelledS: number[] | null;
}) {
  const bins = useMemo(() => delayHistogram(measuredS, modelledS ?? []), [measuredS, modelledS]);
  const option = useCallback(
    (t: VizTokens): EChartsOption => ({
      grid: { left: 48, right: 16, top: 68, bottom: 48 },
      legend: { top: 0, left: 0, textStyle: { color: t.textSecondary }, itemGap: 16 },
      tooltip: {
        ...tooltipStyle(t),
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        valueFormatter: (v: number) => `${v}%`,
      },
      xAxis: {
        type: 'category',
        data: bins.map((b) => b.label),
        name: 'Delivery delay',
        nameLocation: 'middle',
        nameGap: 30,
        ...axisStyle(t),
      },
      yAxis: { type: 'value', name: '% of readings', ...axisStyle(t, 'y') },
      series: [
        {
          type: 'bar',
          name: 'Measured',
          data: bins.map((b) => b.measuredPct),
          itemStyle: { color: t.series[0], borderRadius: [4, 4, 0, 0] },
          barGap: '10%',
        },
        ...(modelledS
          ? [
              {
                type: 'bar',
                name: 'Model (store-and-forward)',
                data: bins.map((b) => b.modelledPct),
                itemStyle: { color: t.series[1], borderRadius: [4, 4, 0, 0] },
              },
            ]
          : []),
      ],
    }),
    [bins, modelledS],
  );
  return (
    <EChart
      option={option}
      height={260}
      label="Histogram of measured delivery delays compared with the modelled delays"
      testId="delay-histogram"
      table={
        <table className="w-full text-left text-sm">
          <thead>
            <tr>
              <th scope="col" className="font-medium">
                Delay
              </th>
              <th scope="col" className="font-medium">
                Measured
              </th>
              <th scope="col" className="font-medium">
                Model
              </th>
            </tr>
          </thead>
          <tbody className="tabular-nums">
            {bins.map((b) => (
              <tr key={b.label}>
                <td>{b.label}</td>
                <td>{b.measuredPct}%</td>
                <td>{modelledS ? `${b.modelledPct}%` : '–'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      }
    />
  );
}

export function DelaySummaryTable({
  measuredS,
  modelledS,
}: {
  measuredS: number[];
  modelledS: number[] | null;
}) {
  const m = summarize(measuredS);
  const p = modelledS ? summarize(modelledS) : null;
  const row = (name: string, a: number | null, b: number | null | undefined) => (
    <tr className="border-t border-slate-100 dark:border-slate-800">
      <th scope="row" className="py-1 pr-4 text-left font-medium">
        {name}
      </th>
      <td className="py-1 pr-4 whitespace-nowrap tabular-nums">{formatDuration(a)}</td>
      <td className="py-1 whitespace-nowrap tabular-nums">{p ? formatDuration(b) : '–'}</td>
    </tr>
  );
  return (
    <table className="text-sm">
      <caption className="sr-only">Delivery delay, measured and modelled</caption>
      <thead>
        <tr>
          <th scope="col" />
          <th scope="col" className="pr-4 text-left font-medium">
            Measured ({m.count})
          </th>
          <th scope="col" className="text-left font-medium">
            Model
          </th>
        </tr>
      </thead>
      <tbody>
        {row('Median', m.median, p?.median)}
        {row('90th percentile', m.p90, p?.p90)}
        {row('Worst', m.max, p?.max)}
      </tbody>
    </table>
  );
}
