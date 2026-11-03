/**
 * Map intelligence derived only from data the website has already loaded.
 *
 * There is no geocoding provider in this phase. Region results come from the
 * documented envelopes in `regions.ts`; country and place results come from
 * provider attributes and event location labels in the loaded snapshot. The UI
 * must present these as loaded-record results, never as a global gazetteer.
 */

import { hasCoordinates } from "./format";
import { REGIONS, type GeoBounds } from "./regions";
import type { DisasterEvent } from "./types";

const EARTH_RADIUS_KM = 6371.0088;
const DEFAULT_NEARBY_LIMIT = 8;
const DEFAULT_LOCATION_LIMIT = 8;
const DEFAULT_EVENT_LIMIT = 5;
const MIN_FOCUS_SPAN_DEGREES = 0.6;

export interface CoordinatePoint {
  latitude: number;
  longitude: number;
}

function validPoint(point: CoordinatePoint): boolean {
  return hasCoordinates(point.latitude, point.longitude);
}

/**
 * Great-circle distance in kilometres. Returns null for unusable coordinates
 * rather than silently treating them as the origin.
 */
export function haversineKm(
  from: CoordinatePoint,
  to: CoordinatePoint,
): number | null {
  if (!validPoint(from) || !validPoint(to)) {
    return null;
  }
  const toRadians = (value: number) => (value * Math.PI) / 180;
  const deltaLat = toRadians(to.latitude - from.latitude);
  const deltaLon = toRadians(to.longitude - from.longitude);
  const lat1 = toRadians(from.latitude);
  const lat2 = toRadians(to.latitude);
  const a =
    Math.sin(deltaLat / 2) ** 2 +
    Math.cos(lat1) * Math.cos(lat2) * Math.sin(deltaLon / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

export interface NearbyLoadedEvent {
  event: DisasterEvent;
  distanceKm: number;
}

/**
 * Other loaded records within `radiusKm` of the selected event. The selected
 * record is excluded, records without usable coordinates are excluded, and
 * results are sorted by distance. This is deliberately not a global search.
 */
export function nearbyLoadedEvents(
  events: readonly DisasterEvent[],
  selected: { id: string } & CoordinatePoint,
  radiusKm: number,
  limit: number = DEFAULT_NEARBY_LIMIT,
): NearbyLoadedEvent[] {
  if (
    !Number.isFinite(radiusKm) ||
    radiusKm <= 0 ||
    !validPoint(selected)
  ) {
    return [];
  }
  const results: NearbyLoadedEvent[] = [];
  for (const event of events) {
    if (event.id === selected.id) {
      continue;
    }
    if (!hasCoordinates(event.location.latitude, event.location.longitude)) {
      continue;
    }
    const distanceKm = haversineKm(selected, {
      latitude: event.location.latitude as number,
      longitude: event.location.longitude as number,
    });
    if (distanceKm === null || distanceKm > radiusKm) {
      continue;
    }
    results.push({ event, distanceKm });
  }
  results.sort((left, right) => {
    if (left.distanceKm !== right.distanceKm) {
      return left.distanceKm - right.distanceKm;
    }
    return left.event.id.localeCompare(right.event.id);
  });
  return results.slice(0, Math.max(1, limit));
}

function normalizedLabel(value: string): string {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

function countryForEvent(event: DisasterEvent): string | null {
  const primary =
    event.sources.find((source) => source.is_primary) ?? event.sources[0];
  const ordered = primary
    ? [primary, ...event.sources.filter((source) => source !== primary)]
    : event.sources;
  for (const source of ordered) {
    const value = source.attributes?.country;
    if (typeof value === "string" && value.trim()) {
      return value.trim();
    }
  }
  return null;
}

function boundsForEvents(events: readonly DisasterEvent[]): GeoBounds | null {
  let west = Infinity;
  let south = Infinity;
  let east = -Infinity;
  let north = -Infinity;
  let found = false;
  for (const event of events) {
    const latitude = event.location.latitude;
    const longitude = event.location.longitude;
    if (!hasCoordinates(latitude, longitude)) {
      continue;
    }
    found = true;
    west = Math.min(west, longitude as number);
    east = Math.max(east, longitude as number);
    south = Math.min(south, latitude as number);
    north = Math.max(north, latitude as number);
  }
  return found ? { west, south, east, north } : null;
}

export interface LoadedLocation {
  id: string;
  kind: "country" | "place";
  label: string;
  /** Loaded records carrying this label, including records without coordinates. */
  count: number;
  /** Records that can actually be fitted on the map. */
  mappableCount: number;
  eventIds: string[];
  bounds: GeoBounds;
}

export interface LoadedLocationIndex {
  countries: LoadedLocation[];
  places: LoadedLocation[];
}

interface LocationBucket {
  label: string;
  events: DisasterEvent[];
}

function addToBucket(
  buckets: Map<string, LocationBucket>,
  label: string,
  event: DisasterEvent,
): void {
  const key = normalizedLabel(label);
  if (!key) {
    return;
  }
  const existing = buckets.get(key);
  if (existing) {
    if (!existing.events.some((entry) => entry.id === event.id)) {
      existing.events.push(event);
    }
    return;
  }
  buckets.set(key, { label: label.trim().replace(/\s+/g, " "), events: [event] });
}

function bucketsToLocations(
  buckets: Map<string, LocationBucket>,
  kind: LoadedLocation["kind"],
): LoadedLocation[] {
  const locations: LoadedLocation[] = [];
  for (const [key, bucket] of buckets) {
    const bounds = boundsForEvents(bucket.events);
    if (!bounds) {
      // A result the map cannot move to would be a dead action.
      continue;
    }
    const mappable = bucket.events.filter((event) =>
      hasCoordinates(event.location.latitude, event.location.longitude),
    );
    locations.push({
      id: `${kind}:${key}`,
      kind,
      label: bucket.label,
      count: bucket.events.length,
      mappableCount: mappable.length,
      eventIds: bucket.events.map((event) => event.id),
      bounds,
    });
  }
  return locations.sort((left, right) => {
    if (left.count !== right.count) {
      return right.count - left.count;
    }
    return left.label.localeCompare(right.label);
  });
}

/**
 * Countries are taken only from the documented `country` attribute; provider
 * `place` text is not relabelled as a country. Place results use the event
 * location label exactly as supplied.
 */
export function buildLocationIndex(
  events: readonly DisasterEvent[],
): LoadedLocationIndex {
  const countries = new Map<string, LocationBucket>();
  const places = new Map<string, LocationBucket>();
  for (const event of events) {
    const country = countryForEvent(event);
    if (country) {
      addToBucket(countries, country, event);
    }
    const label = event.location.label;
    if (typeof label === "string" && label.trim()) {
      addToBucket(places, label, event);
    }
  }
  return {
    countries: bucketsToLocations(countries, "country"),
    places: bucketsToLocations(places, "place"),
  };
}

export type MapLocationKind = "region" | "country" | "place";

export interface MapSearchLocation {
  id: string;
  kind: MapLocationKind;
  label: string;
  detail: string;
  count: number | null;
  /** Null only for the Global region, which resets to the world view. */
  bounds: GeoBounds | null;
  regionId?: string;
}

function matchScore(label: string, query: string): number | null {
  const normalized = normalizedLabel(label);
  if (normalized.startsWith(query)) {
    return 0;
  }
  if (normalized.includes(query)) {
    return 1;
  }
  return null;
}

const KIND_ORDER: Record<MapLocationKind, number> = {
  region: 0,
  country: 1,
  place: 2,
};

/**
 * Region, country, and place results for a query. Unknown queries return an
 * empty list: no place is invented and no external service is called.
 */
export function searchLoadedLocations(
  index: LoadedLocationIndex,
  query: string,
  limit: number = DEFAULT_LOCATION_LIMIT,
): MapSearchLocation[] {
  const normalized = normalizedLabel(query);
  if (!normalized) {
    return [];
  }
  const ranked: Array<{ score: number; result: MapSearchLocation }> = [];

  for (const region of REGIONS) {
    const labelScore = matchScore(region.label, normalized);
    const descriptionScore = region.description
      .toLowerCase()
      .includes(normalized)
      ? 2
      : null;
    const score = labelScore ?? descriptionScore;
    if (score === null) {
      continue;
    }
    ranked.push({
      score,
      result: {
        id: `region:${region.id}`,
        kind: "region",
        label: region.label,
        detail: region.description,
        count: null,
        bounds: region.bbox,
        regionId: region.id,
      },
    });
  }

  for (const location of [...index.countries, ...index.places]) {
    const score = matchScore(location.label, normalized);
    if (score === null) {
      continue;
    }
    ranked.push({
      score,
      result: {
        id: location.id,
        kind: location.kind,
        label: location.label,
        detail:
          location.kind === "country"
            ? `${location.count} loaded record${location.count === 1 ? "" : "s"} · country attribute`
            : `${location.count} loaded record${location.count === 1 ? "" : "s"} · provider place label`,
        count: location.count,
        bounds: location.bounds,
      },
    });
  }

  ranked.sort((left, right) => {
    if (left.score !== right.score) {
      return left.score - right.score;
    }
    const kindDelta =
      KIND_ORDER[left.result.kind] - KIND_ORDER[right.result.kind];
    if (kindDelta !== 0) {
      return kindDelta;
    }
    return left.result.label.localeCompare(right.result.label);
  });

  return ranked.slice(0, Math.max(1, limit)).map((entry) => entry.result);
}

export interface MapSearchEvent {
  id: string;
  eventId: string;
  label: string;
  detail: string;
  hazard: string;
  hazardLabel: string;
}

/**
 * Disaster-event results are returned separately so the UI can never present
 * an event as a geographic place or a place as an event.
 */
export function searchLoadedEvents(
  events: readonly DisasterEvent[],
  query: string,
  limit: number = DEFAULT_EVENT_LIMIT,
): MapSearchEvent[] {
  const normalized = normalizedLabel(query);
  if (!normalized) {
    return [];
  }
  const ranked: Array<{ score: number; result: MapSearchEvent }> = [];
  for (const event of events) {
    const titleScore = matchScore(event.title, normalized);
    const locationScore = event.location.label
      ? matchScore(event.location.label, normalized)
      : null;
    const hazardScore = matchScore(event.hazard_label, normalized);
    const score = titleScore ?? locationScore ?? hazardScore;
    if (score === null) {
      continue;
    }
    ranked.push({
      score,
      result: {
        id: `event:${event.id}`,
        eventId: event.id,
        label: event.title,
        detail: event.location.label ?? "Provider event record",
        hazard: event.hazard,
        hazardLabel: event.hazard_label,
      },
    });
  }
  ranked.sort((left, right) => {
    if (left.score !== right.score) {
      return left.score - right.score;
    }
    return left.result.label.localeCompare(right.result.label);
  });
  return ranked.slice(0, Math.max(1, limit)).map((entry) => entry.result);
}

/** A very small single-point bounds would zoom past the useful context. */
export function focusBounds(
  bounds: GeoBounds,
  minSpanDegrees: number = MIN_FOCUS_SPAN_DEGREES,
): GeoBounds {
  const lonSpan = bounds.east - bounds.west;
  const latSpan = bounds.north - bounds.south;
  const lonPad = lonSpan >= minSpanDegrees ? 0 : (minSpanDegrees - lonSpan) / 2;
  const latPad = latSpan >= minSpanDegrees ? 0 : (minSpanDegrees - latSpan) / 2;
  return {
    west: Math.max(-180, bounds.west - lonPad),
    south: Math.max(-90, bounds.south - latPad),
    east: Math.min(180, bounds.east + lonPad),
    north: Math.min(90, bounds.north + latPad),
  };
}

/** Display distance without pretending to metre precision. */
export function formatDistanceKm(distanceKm: number): string {
  if (!Number.isFinite(distanceKm)) {
    return "Distance unavailable";
  }
  if (distanceKm < 10) {
    return `${distanceKm.toFixed(1)} km`;
  }
  return `${Math.round(distanceKm)} km`;
}
