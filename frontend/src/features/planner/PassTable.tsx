import { useState } from 'react';

import type { Pass } from '../../api/types';
import { compass, formatDateTime, formatDuration, formatTime, type Tz } from '../../lib/format';

const PAGE = 25;

export function PassTable({ passes, tz }: { passes: Pass[]; tz: Tz }) {
  const [all, setAll] = useState(false);
  const shown = all ? passes : passes.slice(0, PAGE);
  if (passes.length === 0) {
    return <p className="text-sm text-slate-600 dark:text-slate-300">No passes in this window.</p>;
  }
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[640px] text-left text-sm tabular-nums">
          <caption className="sr-only">Satellite passes over the device</caption>
          <thead className="border-b border-slate-200 text-slate-600 dark:border-slate-700 dark:text-slate-300">
            <tr>
              <th scope="col" className="py-2 pr-3 font-medium">
                Satellite
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                AOS
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                LOS
              </th>
              <th scope="col" className="py-2 pr-3 text-right font-medium">
                Duration
              </th>
              <th scope="col" className="py-2 pr-3 text-right font-medium">
                Max el.
              </th>
              <th scope="col" className="py-2 font-medium">
                Direction
              </th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => (
              <tr
                key={`${p.satellite_id}-${p.aos}`}
                className="border-b border-slate-100 dark:border-slate-800"
              >
                <td className="py-1.5 pr-3">{p.satellite_name}</td>
                <td className="py-1.5 pr-3">
                  {formatDateTime(p.aos, tz)}
                  {p.truncated_start && <span title="Pass already in progress"> *</span>}
                </td>
                <td className="py-1.5 pr-3">{formatTime(p.los, tz)}</td>
                <td className="py-1.5 pr-3 text-right">{formatDuration(p.duration_s)}</td>
                <td className="py-1.5 pr-3 text-right">{p.max_elevation_deg.toFixed(1)}°</td>
                <td className="py-1.5">
                  {compass(p.aos_azimuth_deg)} → {compass(p.los_azimuth_deg)}
                  <span className="sr-only">
                    {' '}
                    (azimuth {p.aos_azimuth_deg.toFixed(0)}° to {p.los_azimuth_deg.toFixed(0)}°)
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {passes.length > PAGE && (
        <button
          type="button"
          className="mt-2 text-sm underline underline-offset-2 hover:no-underline"
          onClick={() => setAll((v) => !v)}
        >
          {all ? 'Show fewer' : `Show all ${passes.length} passes`}
        </button>
      )}
    </div>
  );
}
