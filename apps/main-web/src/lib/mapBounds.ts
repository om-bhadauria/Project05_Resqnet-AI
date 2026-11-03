/**
 * Bounding-box serialization for the map viewport.
 *
 * Kept free of Leaflet imports so the coordinate clamping and decimal
 * formatting stay testable without a DOM. The map supplies its bounds;
 * this module only clamps them to WGS84 limits and formats west,south,east,north
 * in the order the events API expects.
 */

export interface LatLngBoundsLike {
  getWest(): number;
  getSouth(): number;
  getEast(): number;
  getNorth(): number;
}

export interface MapBoundsLike {
  getBounds(): LatLngBoundsLike;
}

export function viewportBounds(map: MapBoundsLike): string {
  const bounds = map.getBounds();
  const clamp = (value: number, limit: number) =>
    Math.max(-limit, Math.min(limit, value));
  return [
    clamp(bounds.getWest(), 180).toFixed(5),
    clamp(bounds.getSouth(), 90).toFixed(5),
    clamp(bounds.getEast(), 180).toFixed(5),
    clamp(bounds.getNorth(), 90).toFixed(5),
  ].join(",");
}
