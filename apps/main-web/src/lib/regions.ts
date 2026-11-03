/**
 * Documented regional envelopes used for real backend bounding-box queries.
 *
 * These are approximate rectangles for an API bbox, not political borders and
 * not hazard footprints. Adjacent regions overlap where the envelope does, and
 * the UI says so: the map is the source of truth for what a rectangle covers.
 * Every value is static reference metadata; no event or count is derived here.
 */

export interface GeoBounds {
  west: number;
  south: number;
  east: number;
  north: number;
}

export interface RegionDefinition {
  id: string;
  label: string;
  /** `null` means no bbox restriction (global snapshot). */
  bbox: GeoBounds | null;
  /** Shown as a title/aria description so the rectangle is never implied. */
  description: string;
}

export const REGIONS: readonly RegionDefinition[] = [
  {
    id: "global",
    label: "Global",
    bbox: null,
    description:
      "No geographic restriction. Uses the bounded event snapshot loaded by the website.",
  },
  {
    id: "asia",
    label: "Asia",
    bbox: { west: 25, south: -11, east: 150, north: 82 },
    description:
      "Approximate Asia envelope: 25°E–150°E, 11°S–82°N. Overlaps Europe in the west and Oceania in the south-east.",
  },
  {
    id: "india",
    label: "India",
    bbox: { west: 68, south: 6, east: 98, north: 36 },
    description:
      "Approximate India envelope: 68°E–98°E, 6°N–36°N. Includes surrounding seas and neighbouring land inside the rectangle.",
  },
  {
    id: "europe",
    label: "Europe",
    bbox: { west: -25, south: 34, east: 60, north: 72 },
    description:
      "Approximate Europe envelope: 25°W–60°E, 34°N–72°N, including Iceland and the western Mediterranean.",
  },
  {
    id: "north_america",
    label: "North America",
    bbox: { west: -170, south: 5, east: -50, north: 75 },
    description:
      "Approximate North America envelope: 170°W–50°W, 5°N–75°N, including Central America and the Caribbean.",
  },
  {
    id: "south_america",
    label: "South America",
    bbox: { west: -82, south: -56, east: -34, north: 13 },
    description:
      "Approximate South America envelope: 82°W–34°W, 56°S–13°N.",
  },
  {
    id: "africa",
    label: "Africa",
    bbox: { west: -20, south: -36, east: 52, north: 38 },
    description:
      "Approximate Africa envelope: 20°W–52°E, 36°S–38°N, including Madagascar.",
  },
  {
    id: "oceania",
    label: "Oceania",
    bbox: { west: 110, south: -50, east: 180, north: 0 },
    description:
      "Approximate Oceania envelope: 110°E–180°E, 50°S–0°, including Australia, New Zealand, and western Pacific islands. Islands east of 180° are outside the API bbox range.",
  },
];

const REGION_BY_ID = new Map(REGIONS.map((region) => [region.id, region]));

export function regionById(id: string | null | undefined): RegionDefinition {
  return REGION_BY_ID.get(id ?? "") ?? REGIONS[0];
}

/** Serialize bounds in the API's `min_lon,min_lat,max_lon,max_lat` order. */
export function bboxParam(bounds: GeoBounds): string {
  return [
    bounds.west.toFixed(5),
    bounds.south.toFixed(5),
    bounds.east.toFixed(5),
    bounds.north.toFixed(5),
  ].join(",");
}

/** Parse the same order, refusing reversed or out-of-range rectangles. */
export function parseBounds(value: string | null | undefined): GeoBounds | null {
  if (!value) {
    return null;
  }
  const parts = value.split(",").map((part) => Number(part.trim()));
  if (parts.length !== 4 || parts.some((part) => !Number.isFinite(part))) {
    return null;
  }
  const [west, south, east, north] = parts;
  if (
    west < -180 ||
    east > 180 ||
    south < -90 ||
    north > 90 ||
    west > east ||
    south > north
  ) {
    return null;
  }
  return { west, south, east, north };
}

/**
 * Intersection used when the map viewport is panned inside a selected region.
 * `null` means the visible rectangle and the region do not overlap.
 */
export function intersectBounds(
  left: GeoBounds,
  right: GeoBounds,
): GeoBounds | null {
  const west = Math.max(left.west, right.west);
  const south = Math.max(left.south, right.south);
  const east = Math.min(left.east, right.east);
  const north = Math.min(left.north, right.north);
  if (west > east || south > north) {
    return null;
  }
  return { west, south, east, north };
}

export function regionContains(
  region: RegionDefinition,
  latitude: number,
  longitude: number,
): boolean {
  if (!region.bbox) {
    return true;
  }
  const { west, south, east, north } = region.bbox;
  return (
    Number.isFinite(latitude) &&
    Number.isFinite(longitude) &&
    latitude >= south &&
    latitude <= north &&
    longitude >= west &&
    longitude <= east
  );
}

export function regionSummary(region: RegionDefinition): string {
  if (!region.bbox) {
    return "Global scope · no geographic bbox";
  }
  const { west, south, east, north } = region.bbox;
  const lon = `${Math.abs(west)}°${west < 0 ? "W" : "E"}–${Math.abs(east)}°${east < 0 ? "W" : "E"}`;
  const lat = `${Math.abs(south)}°${south < 0 ? "S" : "N"}–${Math.abs(north)}°${north < 0 ? "S" : "N"}`;
  return `${lon}, ${lat}`;
}
