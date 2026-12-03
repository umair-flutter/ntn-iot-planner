import { useEffect, useMemo, useRef, useState } from 'react';

import type { Device, GroundStation, PositionsResponse } from '../../api/types';
import { freshness, FRESHNESS_LABEL } from '../../lib/freshness';
import { circleRing, footprintRadiusKm } from '../../lib/geo';
import { useTheme } from '../../lib/theme';
import { TOKENS } from '../../viz/palette';

type MapLibre = typeof import('maplibre-gl');
type GeoJSON = import('geojson').FeatureCollection;

const STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL ?? 'https://tiles.openfreemap.org/styles/positron';

const EMPTY: GeoJSON = { type: 'FeatureCollection', features: [] };

export interface FleetMapProps {
  devices: Device[];
  stations: GroundStation[];
  positions: PositionsResponse | undefined;
  onSelectDevice?: (id: string) => void;
}

export function tracksGeoJSON(p: PositionsResponse | undefined): GeoJSON {
  if (!p) return EMPTY;
  return {
    type: 'FeatureCollection',
    features: p.satellites.flatMap((s) =>
      s.track.map((seg) => ({
        type: 'Feature' as const,
        properties: { name: s.name },
        geometry: { type: 'LineString' as const, coordinates: seg },
      })),
    ),
  };
}

export function satellitesGeoJSON(p: PositionsResponse | undefined): GeoJSON {
  if (!p) return EMPTY;
  return {
    type: 'FeatureCollection',
    features: p.satellites.map((s) => ({
      type: 'Feature' as const,
      properties: { name: s.name, alt: s.altitude_km },
      geometry: { type: 'Point' as const, coordinates: [s.longitude, s.latitude] },
    })),
  };
}

/** Ground-station footprints: where a satellite at the constellation's mean altitude is
 * above the station's minimum elevation, i.e. where it can download data. */
export function footprintsGeoJSON(stations: GroundStation[], altitudeKm: number | null): GeoJSON {
  if (!altitudeKm) return EMPTY;
  return {
    type: 'FeatureCollection',
    features: stations.map((g) => ({
      type: 'Feature' as const,
      properties: { name: g.name },
      geometry: {
        type: 'Polygon' as const,
        coordinates: [
          circleRing(g.latitude, g.longitude, footprintRadiusKm(altitudeKm, g.min_elevation_deg)),
        ],
      },
    })),
  };
}

function setData(map: import('maplibre-gl').Map, id: string, data: GeoJSON) {
  const src = map.getSource(id) as import('maplibre-gl').GeoJSONSource | undefined;
  src?.setData(data);
}

export function FleetMap({ devices, stations, positions, onSelectDevice }: FleetMapProps) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import('maplibre-gl').Map | null>(null);
  const libRef = useRef<MapLibre | null>(null);
  const selectRef = useRef(onSelectDevice);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const { resolved } = useTheme();
  const t = TOKENS[resolved];
  useEffect(() => {
    selectRef.current = onSelectDevice;
  }, [onSelectDevice]);

  const meanAlt = useMemo(() => {
    const s = positions?.satellites ?? [];
    return s.length ? s.reduce((a, x) => a + x.altitude_km, 0) / s.length : null;
  }, [positions]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const lib = await import('maplibre-gl');
        await import('maplibre-gl/dist/maplibre-gl.css');
        if (cancelled || !container.current) return;
        libRef.current = lib;
        const map = new lib.Map({
          container: container.current,
          style: STYLE_URL,
          center: [10, 30],
          zoom: 1,
          attributionControl: { compact: true },
        });
        map.addControl(new lib.NavigationControl({ showCompass: false }), 'top-right');
        map.on('load', () => {
          for (const id of ['footprints', 'tracks', 'satellites']) {
            map.addSource(id, { type: 'geojson', data: EMPTY });
          }
          map.addLayer({
            id: 'footprints-fill',
            type: 'fill',
            source: 'footprints',
            paint: { 'fill-color': '#00b894', 'fill-opacity': 0.08 },
          });
          map.addLayer({
            id: 'footprints-line',
            type: 'line',
            source: 'footprints',
            paint: { 'line-color': '#008a17', 'line-width': 1, 'line-dasharray': [2, 2] },
          });
          map.addLayer({
            id: 'tracks',
            type: 'line',
            source: 'tracks',
            paint: { 'line-color': '#257de0', 'line-width': 1.5, 'line-opacity': 0.7 },
          });
          map.addLayer({
            id: 'satellites',
            type: 'circle',
            source: 'satellites',
            paint: {
              'circle-radius': 5,
              'circle-color': '#257de0',
              'circle-stroke-color': '#ffffff',
              'circle-stroke-width': 2,
            },
          });
          map.addLayer({
            id: 'satellite-labels',
            type: 'symbol',
            source: 'satellites',
            layout: {
              'text-field': ['get', 'name'],
              // A font the default tile server provides; override with VITE_MAP_FONT.
              'text-font': [import.meta.env.VITE_MAP_FONT ?? 'Noto Sans Regular'],
              'text-size': 11,
              'text-offset': [0, 1.2],
              'text-anchor': 'top',
            },
            paint: {
              'text-halo-color': '#ffffff',
              'text-halo-width': 1.5,
              'text-color': '#191919',
            },
          });
          setLoaded(true);
        });
        mapRef.current = map;
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded) return;
    setData(map, 'tracks', tracksGeoJSON(positions));
    setData(map, 'satellites', satellitesGeoJSON(positions));
  }, [positions, loaded]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded) return;
    setData(map, 'footprints', footprintsGeoJSON(stations, meanAlt));
  }, [stations, meanAlt, loaded]);

  // Devices and ground stations as HTML markers: shape + text, not colour alone.
  useEffect(() => {
    const lib = libRef.current;
    const map = mapRef.current;
    if (!lib || !map || !loaded) return;
    const markers = [
      ...stations.map((g) => {
        const el = document.createElement('div');
        el.className = 'gs-marker';
        el.title = `Ground station ${g.name}${g.is_example ? ' (example)' : ''}`;
        return new lib.Marker({ element: el }).setLngLat([g.longitude, g.latitude]);
      }),
      ...devices
        .filter((d) => d.latitude !== null && d.longitude !== null)
        .map((d) => {
          const state = freshness(d.last_received_at, d.reporting_interval_s);
          const f = FRESHNESS_LABEL[state];
          const el = document.createElement('button');
          el.type = 'button';
          el.className = 'device-marker';
          el.dataset.freshness = state;
          el.textContent = f.icon;
          el.title = `${d.name}${d.is_simulated ? ' (simulated)' : ''}: ${f.text}`;
          el.setAttribute('aria-label', el.title);
          el.addEventListener('click', () => selectRef.current?.(d.id));
          return new lib.Marker({ element: el }).setLngLat([d.longitude!, d.latitude!]);
        }),
    ];
    markers.forEach((m) => m.addTo(map));
    return () => markers.forEach((m) => m.remove());
  }, [devices, stations, loaded]);

  if (failed) {
    return (
      <p className="rounded-md border border-dashed border-slate-300 p-4 text-sm text-slate-600 dark:border-slate-600 dark:text-slate-300">
        The map could not be loaded (it needs WebGL and internet access for tiles). The device and
        satellite tables below show the same information.
      </p>
    );
  }
  return (
    <div>
      <div
        ref={container}
        className="h-80 w-full overflow-hidden rounded-md border border-slate-200 sm:h-[28rem] dark:border-slate-700"
        role="region"
        aria-label="Map of devices, satellites, their ground tracks for the next 90 minutes and ground-station coverage"
      />
      <ul
        className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600 dark:text-slate-300"
        aria-label="Map legend"
      >
        <li className="flex items-center gap-1">
          <span
            aria-hidden="true"
            className="inline-block h-2.5 w-2.5 rounded-full border-2 border-white"
            style={{ background: t.series[0] }}
          />
          Satellite now
        </li>
        <li className="flex items-center gap-1">
          <span
            aria-hidden="true"
            className="inline-block h-0.5 w-5"
            style={{ background: t.series[0] }}
          />
          Ground track, next {positions?.track_minutes ?? 90} min
        </li>
        <li className="flex items-center gap-1">
          <span
            aria-hidden="true"
            className="inline-block h-3 w-4 border border-dashed border-green-700 bg-emerald-500/10"
          />
          Ground-station coverage (can download)
        </li>
        <li className="flex items-center gap-1">
          <span aria-hidden="true" className="gs-marker inline-block" /> Ground station
        </li>
        <li>Devices: ● fresh ▲ late ■ stale ○ no data</li>
      </ul>
    </div>
  );
}
