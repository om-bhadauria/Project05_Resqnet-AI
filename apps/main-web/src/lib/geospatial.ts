/**
 * Pure definitions for the Phase B1 geospatial workspace: basemap metadata,
 * area-of-interest geometry validation/summary, workspace URL state, and
 * telemetry formatting.
 *
 * Nothing here fetches imagery, invents analysis results, or turns an AOI into
 * a hazard claim. The satellite basemap is described as a static reference
 * composite because that is what the keyless NASA GIBS layer provides.
 */

import type { GeoBounds } from "./regions";

export type BasemapId = "default" | "satellite" | "terrain";

export interface BasemapDefinition {
  id: BasemapId;
  label: string;
  provider: string;
  summary: string;
  attribution: string;
  /** Shown in the workspace so a reference basemap is never read as analysis. */
  imageryNote: string;
  maxNativeZoom: number;
  /** Reserved for a future restricted client key; false for every B1 basemap. */
  requiresKey: boolean;
}

export const BASEMAPS: readonly BasemapDefinition[] = [
  {
    id: "default",
    label: "Default",
    provider: "OpenStreetMap",
    summary: "Dark reference streets",
    attribution: "© OpenStreetMap contributors (ODbL)",
    imageryNote:
      "Reference street tiles. They are not affected-area, hazard, or analysis imagery.",
    maxNativeZoom: 19,
    requiresKey: false,
  },
  {
    id: "satellite",
    label: "Satellite",
    provider: "NASA GIBS",
    summary: "Blue Marble reference composite",
    attribution:
      "Imagery: NASA GIBS · Blue Marble Shaded Relief and Bathymetry",
    imageryNote:
      "Static NASA Blue Marble reference composite. It is not live, event-time, flood-extent, or damage-assessment imagery and must not be read as evidence of current conditions.",
    maxNativeZoom: 8,
    requiresKey: false,
  },
  {
    id: "terrain",
    label: "Terrain",
    provider: "OpenStreetMap + AWS Terrain Tiles",
    summary: "Relief shading over reference streets",
    attribution:
      "© OpenStreetMap contributors · Elevation: AWS Terrain Tiles (Mapzen Terrarium)",
    imageryNote:
      "Relief shading is derived from elevation tiles. It is visual context only, not a flood, slope, or exposure model.",
    maxNativeZoom: 15,
    requiresKey: false,
  },
];

export const BASEMAP_IDS: readonly BasemapId[] = BASEMAPS.map(
  (basemap) => basemap.id,
);

export const DEFAULT_BASEMAP: BasemapId = "default";

export function parseBasemapId(
  value: string | null | undefined,
): BasemapId {
  const normalized = value?.trim().toLowerCase();
  return normalized === "satellite" || normalized === "terrain"
    ? normalized
    : "default";
}

export function basemapById(id: BasemapId): BasemapDefinition {
  return BASEMAPS.find((basemap) => basemap.id === id) ?? BASEMAPS[0];
}

export type AoiShape = "rectangle" | "polygon";

export interface AoiGeometry {
  type: "Polygon";
  shape: AoiShape;
  /** One closed linear ring in [longitude, latitude] order, WGS84. */
  coordinates: Array<Array<[number, number]>>;
}

export type AoiValidation =
  | { valid: true }
  | { valid: false; reason: string };

export const AOI_MAX_VERTICES = 500;
export const AOI_MIN_AREA_KM2 = 0.0001;
const EARTH_RADIUS_KM = 6371.0088;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * Convert a Terra Draw GeoJSON feature geometry into the workspace model.
 * Unknown or malformed geometry returns null; the map does not invent a shape.
 */
export function aoiFromGeoJson(
  value: unknown,
  shape: AoiShape,
): AoiGeometry | null {
  if (!isRecord(value) || value.type !== "Polygon") {
    return null;
  }
  const coordinates = value.coordinates;
  if (
    !Array.isArray(coordinates) ||
    coordinates.length !== 1 ||
    !Array.isArray(coordinates[0])
  ) {
    return null;
  }
  const ring: Array<[number, number]> = [];
  for (const position of coordinates[0] as unknown[]) {
    if (!Array.isArray(position) || position.length < 2) {
      return null;
    }
    const longitude = Number(position[0]);
    const latitude = Number(position[1]);
    if (!Number.isFinite(longitude) || !Number.isFinite(latitude)) {
      return null;
    }
    ring.push([longitude, latitude]);
  }
  return { type: "Polygon", shape, coordinates: [ring] };
}

function samePosition(
  left: [number, number],
  right: [number, number],
): boolean {
  return (
    Math.abs(left[0] - right[0]) < 1e-9 &&
    Math.abs(left[1] - right[1]) < 1e-9
  );
}

function orientation(
  a: [number, number],
  b: [number, number],
  c: [number, number],
): number {
  return (
    (b[0] - a[0]) * (c[1] - a[1]) -
    (b[1] - a[1]) * (c[0] - a[0])
  );
}

function between(
  value: number,
  start: number,
  end: number,
): boolean {
  return (
    value >= Math.min(start, end) - 1e-12 &&
    value <= Math.max(start, end) + 1e-12
  );
}

function segmentsIntersect(
  a: [number, number],
  b: [number, number],
  c: [number, number],
  d: [number, number],
): boolean {
  const first = orientation(a, b, c);
  const second = orientation(a, b, d);
  const third = orientation(c, d, a);
  const fourth = orientation(c, d, b);
  const epsilon = 1e-12;
  if (
    Math.abs(first) < epsilon &&
    Math.abs(second) < epsilon &&
    Math.abs(third) < epsilon &&
    Math.abs(fourth) < epsilon
  ) {
    return (
      (between(c[0], a[0], b[0]) && between(c[1], a[1], b[1])) ||
      (between(d[0], a[0], b[0]) && between(d[1], a[1], b[1])) ||
      (between(a[0], c[0], d[0]) && between(a[1], c[1], d[1])) ||
      (between(b[0], c[0], d[0]) && between(b[1], c[1], d[1]))
    );
  }
  return (
    (first > 0) !== (second > 0) &&
    (third > 0) !== (fourth > 0)
  );
}

export function ringAreaKm2(
  ring: ReadonlyArray<readonly [number, number]>,
): number {
  let total = 0;
  for (let index = 0; index < ring.length; index += 1) {
    const current = ring[index];
    const next = ring[(index + 1) % ring.length];
    total +=
      ((next[0] - current[0]) * Math.PI) / 180 *
      (2 +
        Math.sin((current[1] * Math.PI) / 180) +
        Math.sin((next[1] * Math.PI) / 180));
  }
  return Math.abs((total * EARTH_RADIUS_KM * EARTH_RADIUS_KM) / 2);
}

export function validateAoi(geometry: AoiGeometry): AoiValidation {
  const ring = geometry.coordinates[0];
  if (!ring || geometry.coordinates.length !== 1) {
    return { valid: false, reason: "The area must have exactly one outline." };
  }
  if (ring.length < 4) {
    return {
      valid: false,
      reason: "The outline needs at least three corners plus a closing point.",
    };
  }
  if (!samePosition(ring[0], ring[ring.length - 1])) {
    return { valid: false, reason: "The outline is not closed." };
  }
  const vertices = ring.length - 1;
  if (vertices < 3) {
    return { valid: false, reason: "The outline needs at least three corners." };
  }
  if (vertices > AOI_MAX_VERTICES) {
    return {
      valid: false,
      reason: `The outline has ${vertices} corners; the B1 limit is ${AOI_MAX_VERTICES}.`,
    };
  }

  for (let index = 0; index < ring.length; index += 1) {
    const [longitude, latitude] = ring[index];
    if (
      !Number.isFinite(longitude) ||
      !Number.isFinite(latitude) ||
      longitude < -180 ||
      longitude > 180 ||
      latitude < -90 ||
      latitude > 90
    ) {
      return {
        valid: false,
        reason: "Every corner must be a valid WGS84 longitude and latitude.",
      };
    }
    const next = ring[(index + 1) % ring.length];
    if (index < ring.length - 1) {
      if (samePosition(ring[index], next)) {
        return {
          valid: false,
          reason: "The outline contains a repeated corner.",
        };
      }
      if (Math.abs(next[0] - longitude) > 180) {
        return {
          valid: false,
          reason:
            "The outline crosses the antimeridian, which B1 does not support.",
        };
      }
    }
  }

  const edges = ring.length - 1;
  for (let first = 0; first < edges; first += 1) {
    for (let second = first + 1; second < edges; second += 1) {
      if (second === first + 1 || (first === 0 && second === edges - 1)) {
        continue;
      }
      if (
        segmentsIntersect(
          ring[first],
          ring[first + 1],
          ring[second],
          ring[second + 1],
        )
      ) {
        return {
          valid: false,
          reason: "The outline intersects itself.",
        };
      }
    }
  }

  const area = ringAreaKm2(ring);
  if (!Number.isFinite(area) || area < AOI_MIN_AREA_KM2) {
    return {
      valid: false,
      reason: "The outline is too small to describe an area.",
    };
  }
  return { valid: true };
}

export interface AoiSummary {
  shape: AoiShape;
  areaKm2: number;
  vertexCount: number;
  bounds: GeoBounds;
  center: [number, number];
}

export function aoiBounds(geometry: AoiGeometry): GeoBounds {
  const ring = geometry.coordinates[0];
  let west = 180;
  let east = -180;
  let south = 90;
  let north = -90;
  for (const [longitude, latitude] of ring) {
    west = Math.min(west, longitude);
    east = Math.max(east, longitude);
    south = Math.min(south, latitude);
    north = Math.max(north, latitude);
  }
  return { west, east, south, north };
}

export function summarizeAoi(
  geometry: AoiGeometry,
): AoiSummary | null {
  const validation = validateAoi(geometry);
  if (!validation.valid) {
    return null;
  }
  const ring = geometry.coordinates[0];
  const bounds = aoiBounds(geometry);
  return {
    shape: geometry.shape,
    areaKm2: ringAreaKm2(ring),
    vertexCount: ring.length - 1,
    bounds,
    center: [
      (bounds.west + bounds.east) / 2,
      (bounds.south + bounds.north) / 2,
    ],
  };
}

export const AOI_SCOPE_NOTE =
  "The area of interest is drawing context only. It stays in this browser session, is not saved or sent to the backend, and is not an analysis result, flood extent, or evidence.";

export type WorkspacePanel = "open" | "closed";

export interface WorkspaceState {
  basemap: BasemapId;
  panel: WorkspacePanel;
}

export const BASEMAP_QUERY_KEY = "basemap";
export const PANEL_QUERY_KEY = "panel";

export function workspaceStateFromQuery(
  query: URLSearchParams,
): WorkspaceState {
  return {
    basemap: parseBasemapId(query.get(BASEMAP_QUERY_KEY)),
    panel:
      query.get(PANEL_QUERY_KEY) === "closed" ? "closed" : "open",
  };
}

export function withWorkspaceState(
  query: URLSearchParams,
  patch: Partial<WorkspaceState>,
): URLSearchParams {
  const next = new URLSearchParams(query);
  if (patch.basemap) {
    if (patch.basemap === DEFAULT_BASEMAP) {
      next.delete(BASEMAP_QUERY_KEY);
    } else {
      next.set(BASEMAP_QUERY_KEY, patch.basemap);
    }
  }
  if (patch.panel) {
    if (patch.panel === "open") {
      next.delete(PANEL_QUERY_KEY);
    } else {
      next.set(PANEL_QUERY_KEY, "closed");
    }
  }
  return next;
}

export function formatCoordinatePair(
  latitude: number,
  longitude: number,
): string {
  if (
    !Number.isFinite(latitude) ||
    !Number.isFinite(longitude) ||
    latitude < -90 ||
    latitude > 90 ||
    longitude < -180 ||
    longitude > 180
  ) {
    return "—";
  }
  const lat = `${Math.abs(latitude).toFixed(4)}° ${latitude >= 0 ? "N" : "S"}`;
  const lng = `${Math.abs(longitude).toFixed(4)}° ${longitude >= 0 ? "E" : "W"}`;
  return `${lat} · ${lng}`;
}

export function formatZoomLevel(zoom: number): string {
  return Number.isFinite(zoom) ? `z ${zoom.toFixed(1)}` : "z —";
}

export function formatAoiArea(areaKm2: number): string {
  if (!Number.isFinite(areaKm2) || areaKm2 < 0) {
    return "—";
  }
  if (areaKm2 >= 1000) {
    return `${Math.round(areaKm2).toLocaleString("en-US")} km²`;
  }
  if (areaKm2 >= 100) {
    return `${areaKm2.toFixed(0)} km²`;
  }
  if (areaKm2 >= 10) {
    return `${areaKm2.toFixed(1)} km²`;
  }
  if (areaKm2 >= 1) {
    return `${areaKm2.toFixed(2)} km²`;
  }
  if (areaKm2 >= 0.01) {
    return `${areaKm2.toFixed(3)} km²`;
  }
  return "<0.01 km²";
}

function latitudeLabel(value: number): string {
  return `${Math.abs(value).toFixed(2)}°${value >= 0 ? "N" : "S"}`;
}

function longitudeLabel(value: number): string {
  return `${Math.abs(value).toFixed(2)}°${value >= 0 ? "E" : "W"}`;
}

export function formatBounds(bounds: GeoBounds): string {
  return `${latitudeLabel(bounds.south)}–${latitudeLabel(
    bounds.north,
  )}, ${longitudeLabel(bounds.west)}–${longitudeLabel(bounds.east)}`;
}
