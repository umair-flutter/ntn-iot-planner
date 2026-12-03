import { useEffect, useRef, useState } from 'react';

import type { GroundStation } from '../../api/types';

// MapLibre is loaded on demand: it is large and needs WebGL.
type MapLibre = typeof import('maplibre-gl');

const STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL ?? 'https://tiles.openfreemap.org/styles/positron';

interface Props {
  lat: number;
  lon: number;
  stations: GroundStation[];
  onPick: (lat: number, lon: number) => void;
}

/** Click (or drag the marker) to choose the device location. Inputs remain the keyboard path. */
export function LocationMap({ lat, lon, stations, onPick }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<import('maplibre-gl').Map | null>(null);
  const markerRef = useRef<import('maplibre-gl').Marker | null>(null);
  const libRef = useRef<MapLibre | null>(null);
  const onPickRef = useRef(onPick);
  const [failed, setFailed] = useState(false);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    onPickRef.current = onPick;
  }, [onPick]);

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
          center: [lon, lat],
          zoom: 2,
          attributionControl: { compact: true },
        });
        map.addControl(new lib.NavigationControl({ showCompass: false }), 'top-right');
        const marker = new lib.Marker({ draggable: true, color: '#257de0' })
          .setLngLat([lon, lat])
          .addTo(map);
        marker.on('dragend', () => {
          const p = marker.getLngLat();
          onPickRef.current(round(p.lat), round(wrap(p.lng)));
        });
        map.on('click', (e) => onPickRef.current(round(e.lngLat.lat), round(wrap(e.lngLat.lng))));
        mapRef.current = map;
        markerRef.current = marker;
        setReady(true);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
      mapRef.current?.remove();
      mapRef.current = null;
    };
    // The map is created once; position updates are handled below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    markerRef.current?.setLngLat([lon, lat]);
  }, [lat, lon]);

  useEffect(() => {
    const lib = libRef.current;
    const map = mapRef.current;
    if (!lib || !map) return;
    const markers = stations.map((g) => {
      const el = document.createElement('div');
      el.className = 'gs-marker';
      el.title = `${g.name}${g.is_example ? ' (example, not an operator station)' : ''}`;
      return new lib.Marker({ element: el }).setLngLat([g.longitude, g.latitude]).addTo(map);
    });
    return () => markers.forEach((m) => m.remove());
  }, [stations, ready]);

  if (failed) {
    return (
      <p className="rounded-md border border-dashed border-slate-300 p-4 text-sm text-slate-600 dark:border-slate-600 dark:text-slate-300">
        The map could not be loaded (it needs WebGL and internet access for tiles). Enter
        coordinates in the fields instead.
      </p>
    );
  }
  return (
    <div
      ref={container}
      className="h-64 w-full overflow-hidden rounded-md border border-slate-200 sm:h-80 dark:border-slate-700"
      aria-label="Map: click to set the device location. Squares are ground stations."
      role="application"
    />
  );
}

function round(v: number): number {
  return Math.round(v * 10000) / 10000;
}

function wrap(lon: number): number {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}
