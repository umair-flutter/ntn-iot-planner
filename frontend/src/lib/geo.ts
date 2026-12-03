/** Small spherical-Earth helpers for map overlays. */

export const EARTH_RADIUS_KM = 6371;
const rad = (d: number) => (d * Math.PI) / 180;
const deg = (r: number) => (r * 180) / Math.PI;

/** Ground radius (km) seeing a satellite at `altitudeKm` at or above `minElevationDeg`. */
export function footprintRadiusKm(altitudeKm: number, minElevationDeg: number): number {
  const e = rad(minElevationDeg);
  const r = EARTH_RADIUS_KM;
  return r * (Math.acos((r * Math.cos(e)) / (r + altitudeKm)) - e);
}

/**
 * Closed ring of [lon, lat] points `radiusKm` from a centre. Longitudes stay continuous
 * around the centre (they may pass ±180), which MapLibre draws correctly.
 */
export function circleRing(
  lat: number,
  lon: number,
  radiusKm: number,
  steps = 72,
): [number, number][] {
  const d = radiusKm / EARTH_RADIUS_KM;
  const la1 = rad(lat);
  const ring: [number, number][] = [];
  for (let i = 0; i <= steps; i++) {
    const b = rad((360 * i) / steps);
    const la2 = Math.asin(Math.sin(la1) * Math.cos(d) + Math.cos(la1) * Math.sin(d) * Math.cos(b));
    const dlon = Math.atan2(
      Math.sin(b) * Math.sin(d) * Math.cos(la1),
      Math.cos(d) - Math.sin(la1) * Math.sin(la2),
    );
    ring.push([Math.round((lon + deg(dlon)) * 1000) / 1000, Math.round(deg(la2) * 1000) / 1000]);
  }
  return ring;
}
