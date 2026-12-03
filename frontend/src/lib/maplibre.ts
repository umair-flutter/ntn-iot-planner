/**
 * Load MapLibre on demand (it is large and needs WebGL). MapLibre 6 looks for its worker
 * next to its own module file, which is not where a bundler puts it, so we emit the worker
 * as an asset and tell MapLibre where it is. This also keeps workers on our own origin
 * (no blob: workers), which suits the production Content-Security-Policy.
 */
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';

export type MapLibre = typeof import('maplibre-gl');

let loading: Promise<MapLibre> | null = null;

export function loadMapLibre(): Promise<MapLibre> {
  loading ??= (async () => {
    const lib = await import('maplibre-gl');
    await import('maplibre-gl/dist/maplibre-gl.css');
    lib.setWorkerUrl(new URL(workerUrl, window.location.href).href);
    return lib;
  })();
  return loading;
}
