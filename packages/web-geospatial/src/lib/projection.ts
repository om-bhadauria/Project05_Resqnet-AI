/**
 * Web Mercator projection utilities.
 *
 * Pure functions for coordinate transformation, suitable for both MapLibre
 * and Canvas 2D renderers. No React or browser dependencies.
 */

/** WGS84 coordinate pair. */
export interface Coordinates {
  latitude: number;
  longitude: number;
}

/** World pixel coordinates for Web Mercator at integer zoom (256 px tiles). */
export interface WorldPoint {
  x: number;
  y: number;
}

/** Latitude/longitude bounds. */
export interface Bounds {
  minLat: number;
  minLon: number;
  maxLat: number;
  maxLon: number;
}

/** Maximum latitude for Web Mercator (clamped to avoid infinite Y). */
export const MERCATOR_MAX_LAT = 85.05112878;

/** Convert WGS84 latitude/longitude to Web Mercator world pixels at a zoom level. */
export function projectMercator(
  latitude: number,
  longitude: number,
  zoom: number,
): { x: number; y: number } {
  const clampedLat = Math.max(-MERCATOR_MAX_LAT, Math.min(MERCATOR_MAX_LAT, latitude));
  const size = 256 * 2 ** zoom;
  const x = ((longitude + 180) / 360) * size;
  const sin = Math.sin((clampedLat * Math.PI) / 180);
  const y = (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * size;
  return { x, y };
}

/** Convert Web Mercator world pixels back to WGS84 latitude/longitude. */
export function unprojectMercator(
  x: number,
  y: number,
  zoom: number,
): { latitude: number; longitude: number } {
  const size = 256 * 2 ** zoom;
  const longitude = (x / size) * 360 - 180;
  const n = Math.PI - (2 * Math.PI * y) / size;
  const latitude = (180 / Math.PI) * Math.atan(Math.sinh(n));
  return { latitude, longitude };
}

/** Convert longitude to tile X coordinate at a zoom level. */
export function lonToTileX(longitude: number, zoom: number): number {
  return ((longitude + 180) / 360) * 2 ** zoom;
}

/** Convert latitude to tile Y coordinate at a zoom level. */
export function latToTileY(latitude: number, zoom: number): number {
  const clamped = Math.max(-85.05112878, Math.min(85.05112878, latitude));
  const rad = (clamped * Math.PI) / 180;
  return ((1 - Math.log(Math.tan(rad) + 1 / Math.cos(rad)) / Math.PI) / 2) * 2 ** zoom;
}

/** Convert tile X to longitude at a zoom level. */
export function tileXToLon(tileX: number, zoom: number): number {
  return (tileX / 2 ** zoom) * 360 - 180;
}

/** Convert tile Y to latitude at a zoom level. */
export function tileYToLat(tileY: number, zoom: number): number {
  const n = Math.PI - (2 * Math.PI * tileY) / 2 ** zoom;
  return (180 / Math.PI) * Math.atan(Math.sinh(n));
}

/** Compute bounding box from an array of coordinates. */
export function boundsOf(points: Array<{ latitude: number; longitude: number }>): Bounds | null {
  if (points.length === 0) return null;
  let minLat = 90;
  let minLon = 180;
  let maxLat = -90;
  let maxLon = -180;
  for (const point of points) {
    minLat = Math.min(minLat, point.latitude);
    maxLat = Math.max(maxLat, point.latitude);
    minLon = Math.min(minLon, point.longitude);
    maxLon = Math.max(maxLon, point.longitude);
  }
  return { minLat, minLon, maxLat, maxLon };
}

/**
 * Choose a center and integer zoom that fits the bounds in a viewport.
 * A single point gets a street-level default rather than an infinite zoom.
 */
export function fitView(
  bounds: { minLat: number; minLon: number; maxLat: number; maxLon: number } | null,
  width: number,
  height: number,
  padding = 56,
): { latitude: number; longitude: number; zoom: number } {
  if (!bounds) {
    return { latitude: 12.9716, longitude: 77.5946, zoom: 11 };
  }
  const center = {
    latitude: (bounds.minLat + bounds.maxLat) / 2,
    longitude: (bounds.minLon + bounds.maxLon) / 2,
  };
  const usableWidth = Math.max(80, width - padding * 2);
  const usableHeight = Math.max(80, height - padding * 2);
  const lonSpan = Math.max(0.002, bounds.maxLon - bounds.minLon);
  const latSpan = Math.max(0.002, bounds.maxLat - bounds.minLat);
  const zoomLon = Math.log2((360 * usableWidth) / (lonSpan * 256));
  const zoomLat = Math.log2(
    (360 * usableHeight * Math.cos((center.latitude * Math.PI) / 180)) /
      (latSpan * 256),
  );
  const zoom = Math.max(
    2,
    Math.min(17, Math.floor(Math.min(zoomLon, zoomLat))),
  );
  return { ...center, zoom };
}

/** Viewport bounding box for the visible map, used to request official events. */
export function viewportBBox(
  latitude: number,
  longitude: number,
  zoom: number,
  width: number,
  height: number,
): [number, number, number, number] {
  const center = projectMercator(latitude, longitude, zoom);
  const northWest = unprojectMercator(
    center.x - width / 2,
    center.y - height / 2,
    zoom,
  );
  const southEast = unprojectMercator(
    center.x + width / 2,
    center.y + height / 2,
    zoom,
  );
  return [
    Math.max(-180, northWest.longitude),
    Math.max(-85.05112878, southEast.latitude),
    Math.min(180, southEast.longitude),
    Math.min(85.05112878, northWest.latitude),
  ];
}

/** Convert world pixel coordinates to screen coordinates relative to map origin. */
export function worldToScreen(
  world: { x: number; y: number },
  origin: { x: number; y: number },
): { left: number; top: number } {
  return {
    left: world.x - origin.x,
    top: world.y - origin.y,
  };
}

/** Check if a screen point is within the visible viewport (with margin). */
export function isPointInViewport(
  screen: { left: number; top: number },
  width: number,
  height: number,
  margin = 40,
): boolean {
  return (
    screen.left >= -margin &&
    screen.top >= -margin &&
    screen.left <= width + margin &&
    screen.top <= height + margin
  );
}