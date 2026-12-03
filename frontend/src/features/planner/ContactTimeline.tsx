import { useCallback, useMemo } from 'react';

import type { Contact, DelayModelResponse } from '../../api/types';
import { formatDateTime, formatDuration, formatTime, type Tz } from '../../lib/format';
import { axisStyle, EChart, tooltipStyle, type EChartsOption } from '../../viz/EChart';
import { seriesColor, type VizTokens } from '../../viz/palette';

const DEVICE_ROW = 'Your device';

interface RenderApi {
  value: (i: number) => number;
  coord: (v: [number, number]) => [number, number];
  size: (v: [number, number]) => [number, number];
  style: () => Record<string, unknown>;
}
interface RenderParams {
  coordSys: { x: number; y: number; width: number; height: number };
}

/** Gantt-style rows: the device's passes, then each ground station's contacts. */
export function ContactTimeline({ delay, tz }: { delay: DelayModelResponse; tz: Tz }) {
  const { rows, satellites, bySat } = useMemo(() => {
    const stationNames = delay.ground_stations.map((g) => g.name);
    const rowsList = [DEVICE_ROW, ...stationNames];
    const sats = [
      ...new Set([...delay.device_passes, ...delay.gs_contacts].map((c) => c.satellite_name)),
    ].sort();
    const grouped = new Map<string, { value: number[]; contact: Contact }[]>();
    const add = (c: Contact, row: string) => {
      const list = grouped.get(c.satellite_name) ?? [];
      list.push({
        value: [rowsList.indexOf(row), Date.parse(c.start), Date.parse(c.end)],
        contact: c,
      });
      grouped.set(c.satellite_name, list);
    };
    delay.device_passes.forEach((c) => add(c, DEVICE_ROW));
    delay.gs_contacts.forEach((c) => add(c, c.ground_station_name ?? 'Ground station'));
    return { rows: rowsList, satellites: sats, bySat: grouped };
  }, [delay]);

  const start = Date.parse(delay.start);
  const end = Date.parse(delay.end);

  const option = useCallback(
    (t: VizTokens): EChartsOption => ({
      useUTC: tz === 'utc',
      color: satellites.map((_, i) => seriesColor(t, i, satellites.length)),
      grid: { left: 170, right: 24, top: 36, bottom: 56 },
      legend: { top: 0, textStyle: { color: t.textPrimary }, itemWidth: 14, itemHeight: 8 },
      tooltip: {
        ...tooltipStyle(t),
        trigger: 'item',
        formatter: (p: { seriesName: string; data: { contact: Contact } }) => {
          const c = p.data.contact;
          const where = c.ground_station_name ?? DEVICE_ROW;
          return (
            `<b>${p.seriesName}</b> · ${where}<br/>` +
            `${formatDateTime(c.start, tz)} – ${formatTime(c.end, tz)}<br/>` +
            `${formatDuration((Date.parse(c.end) - Date.parse(c.start)) / 1000)}, ` +
            `max ${c.max_elevation_deg.toFixed(0)}°`
          );
        },
      },
      xAxis: {
        type: 'time',
        min: start,
        max: end,
        ...axisStyle(t),
        axisLabel: { color: t.textSecondary, hideOverlap: true },
      },
      yAxis: {
        type: 'category',
        data: rows,
        inverse: true,
        ...axisStyle(t),
        // "Example GS - " is stated in the warning banner; drop it so names fit.
        axisLabel: {
          color: t.textPrimary,
          width: 150,
          overflow: 'truncate',
          formatter: (v: string) => v.replace(/^Example GS - /, 'GS: '),
        },
        splitLine: { show: true, lineStyle: { color: t.grid } },
      },
      dataZoom: [
        {
          type: 'inside',
          xAxisIndex: 0,
          startValue: start,
          endValue: Math.min(end, start + 86400e3),
        },
        {
          type: 'slider',
          xAxisIndex: 0,
          height: 18,
          bottom: 8,
          borderColor: t.axis,
          textStyle: { color: t.textSecondary },
        },
      ],
      series: satellites.map((name) => ({
        type: 'custom',
        name,
        encode: { x: [1, 2], y: 0 },
        data: bySat.get(name) ?? [],
        renderItem: (params: RenderParams, api: RenderApi) => {
          const row = api.value(0);
          const s = api.coord([api.value(1), row]);
          const e = api.coord([api.value(2), row]);
          const h = api.size([0, 1])[1] * 0.55;
          const cs = params.coordSys;
          const x0 = Math.max(s[0], cs.x);
          const x1 = Math.min(e[0], cs.x + cs.width);
          if (x1 <= x0) return null;
          return {
            type: 'rect',
            // Minimum 2 px wide so short passes stay visible; 2 px radius on the ends.
            shape: { x: x0, y: s[1] - h / 2, width: Math.max(2, x1 - x0), height: h, r: 2 },
            style: api.style(),
          };
        },
      })),
    }),
    [rows, satellites, bySat, start, end, tz],
  );

  const table = (
    <table className="w-full text-left text-sm tabular-nums">
      <thead>
        <tr>
          <th scope="col">Where</th>
          <th scope="col">Satellite</th>
          <th scope="col">Start</th>
          <th scope="col">End</th>
        </tr>
      </thead>
      <tbody>
        {[...delay.device_passes, ...delay.gs_contacts]
          .sort((a, b) => Date.parse(a.start) - Date.parse(b.start))
          .slice(0, 500)
          .map((c) => (
            <tr key={`${c.satellite_id}-${c.ground_station_id}-${c.start}`}>
              <td>{c.ground_station_name ?? DEVICE_ROW}</td>
              <td>{c.satellite_name}</td>
              <td>{formatDateTime(c.start, tz)}</td>
              <td>{formatTime(c.end, tz)}</td>
            </tr>
          ))}
      </tbody>
    </table>
  );

  return (
    <EChart
      option={option}
      height={Math.max(200, 70 + rows.length * 34)}
      label={`Contact timeline: ${delay.device_passes.length} device passes and ${delay.gs_contacts.length} ground-station contacts. Use the data table for details.`}
      table={table}
      testId="contact-timeline"
    />
  );
}
