/**
 * Shared geospatial types for RESQNET-AI web applications.
 *
 * These types are designed to work with both the Main Website (MapLibre)
 * and Rescue Dashboard (migrated to MapLibre) applications.
 */

import type { Feature, FeatureCollection, Point, Polygon, MultiPolygon, Geometry, GeoJsonProperties } from "geojson";

/** WGS84 longitude/latitude coordinate pair. */
export interface Coordinates {
  longitude: number;
  latitude: number;
}

/** Geographic bounding box in WGS84 [west, south, east, north]. */
export type BBox = [number, number, number, number];

/** Geographic bounds with named properties. */
export interface GeoBounds {
  west: number;
  south: number;
  east: number;
  north: number;
}

/** Map projection modes supported by the shared component. */
export type ProjectionMode = "mercator" | "globe";

/** Basemap identifiers. */
export type BasemapId = "default" | "satellite" | "terrain";

/** Event freshness states from provider feeds. */
export type EventFreshness = "current" | "stale" | "unknown";

/** Hazard categories from official providers. */
export type HazardType =
  | "earthquake"
  | "flood"
  | "urban_flood"
  | "cyclone"
  | "tropical_storm"
  | "wildfire"
  | "severe_storm"
  | "extreme_weather"
  | "tsunami"
  | "landslide"
  | "volcanic_activity"
  | "drought"
  | "heatwave"
  | "other";

/** Disaster event from official providers (GDACS, EONET, USGS). */
export interface DisasterEvent {
  id: string;
  hazard: HazardType;
  hazardLabel: string;
  title: string;
  freshness: EventFreshness;
  severity: string | null;
  latitude: number | null;
  longitude: number | null;
  icon: string;
}

/** Public citizen incident marker for map display. */
export interface IncidentMarker {
  incidentId: string;
  category: string;
  label: string;
  latitude: number;
  longitude: number;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
}

/** AOI drawing modes. */
export type DrawingMode = "select" | "polygon" | "rectangle";

/** AOI geometry with metadata. */
export interface AoiGeometry {
  /** GeoJSON type, always "Polygon" for our AOIs. */
  type: "Polygon";
  shape: "polygon" | "rectangle";
  /** One closed linear ring in [longitude, latitude] order, WGS84. */
  coordinates: Array<Array<[number, number]>>;
  /** Bounding box [west, south, east, north]. Computed by aoiFromGeoJson. */
  bbox?: [number, number, number, number];
  /** Centroid [longitude, latitude]. Computed by aoiFromGeoJson. */
  centroid?: [number, number];
  /** Area in square kilometers. Computed by aoiFromGeoJson. */
  areaKm2?: number;
}

/** Map viewport state. */
export interface MapViewport {
  zoom: number;
  bounds: {
    west: number;
    south: number;
    east: number;
    north: number;
  };
}

/** Map focus target for programmatic navigation. */
export interface MapFocus {
  bounds: {
    west: number;
    south: number;
    east: number;
    north: number;
  };
  token: number;
}

/** AOI command for programmatic drawing control. */
export interface AoiCommand {
  kind: "polygon" | "rectangle" | "edit" | "clear";
  token: number;
}

/** Imperative map API for external control. */
export interface MapApi {
  zoomIn: () => void;
  zoomOut: () => void;
  resetNorth: () => void;
  resetView: () => void;
  flyToBounds: (bounds: { west: number; south: number; east: number; north: number }) => void;
  flyToEvent: (longitude: number, latitude: number, zoom?: number) => void;
  getZoom: () => number;
}

/** AOI drawing shape types. */
export type AoiShape = "polygon" | "rectangle";

/** AOI validation result. */
export interface AoiValidationResult {
  valid: boolean;
  reason?: string;
}

/** Verification status values. */
export type VerificationStatus = "unverified" | "under_review" | "corroborated" | "verified" | "rejected";

/** Risk level values. */
export type RiskLevel =
  | "high"
  | "elevated"
  | "lower"
  | "unknown"
  | "critical"
  | "moderate"
  | "low"
  | "insufficient_data";

/** Risk zone polygon for flood extent or reference-cell visualization. */
export interface RiskZonePolygon {
  id: string;
  title: string;
  riskLevel: RiskLevel;
  score: number;
  confidence: "low" | "medium" | "high" | "insufficient";
  depthEstimateCm: number | null;
  source: string;
  provenance: string;
  assessedAt: string;
  freshness: "current" | "stale" | "unavailable";
  methodVersion: string;
  uncertaintyNote: string;
  isDemo: boolean;
  geometry: {
    type: "Polygon" | "MultiPolygon";
    coordinates: number[][][];
  };
}

/** AOI from GeoJSON utility. */
export function aoiFromGeoJson(geometry: { type: "Polygon"; coordinates: Array<Array<[number, number]>> }, shape: "polygon" | "rectangle"): AoiGeometry | null {
  if (geometry.type !== "Polygon") return null;
  const coordinates = geometry.coordinates;
  if (!coordinates || coordinates.length === 0) return null;
  const ring = coordinates[0];
  if (ring.length < 4) return null;
  
  let minLon = Infinity, minLat = Infinity, maxLon = -Infinity, maxLat = -Infinity;
  for (const [lon, lat] of ring) {
    minLon = Math.min(minLon, lon);
    maxLon = Math.max(maxLon, lon);
    minLat = Math.min(minLat, lat);
    maxLat = Math.max(maxLat, lat);
  }
  
  const area = calculatePolygonArea(ring);
  const centroid = calculateCentroid(ring);
  
  return {
    type: "Polygon",
    shape,
    coordinates,
    bbox: [minLon, minLat, maxLon, maxLat],
    centroid,
    areaKm2: area,
  };
}

function calculatePolygonArea(ring: number[][]): number {
  let area = 0;
  for (let i = 0; i < ring.length - 1; i++) {
    const [lon1, lat1] = ring[i];
    const [lon2, lat2] = ring[i + 1];
    area += (lon2 - lon1) * (lat2 + lat1);
  }
  return Math.abs(area / 2) * 111.32 * 111.32; // rough km² conversion
}

function calculateCentroid(ring: number[][]): [number, number] {
  let cx = 0, cy = 0;
  for (const [lon, lat] of ring.slice(0, -1)) {
    cx += lon;
    cy += lat;
  }
  const n = ring.length - 1;
  return [cx / n, cy / n];
}

/** Validate AOI geometry. */
export function validateAoi(aoi: AoiGeometry): { valid: boolean; reason?: string } {
  if (!aoi.coordinates || aoi.coordinates.length === 0) {
    return { valid: false, reason: "AOI has no coordinates" };
  }
  const ring = aoi.coordinates[0];
  if (ring.length < 4) {
    return { valid: false, reason: "AOI must have at least 3 vertices (4 with closing point)" };
  }
  if (aoi.areaKm2 !== undefined && (aoi.areaKm2 < 0.01 || aoi.areaKm2 > 20000)) {
    return { valid: false, reason: "AOI area must be between 0.01 and 20,000 km²" };
  }
  if (aoi.bbox) {
    const [minLon, minLat, maxLon, maxLat] = aoi.bbox;
    if (minLon < -180 || maxLon > 180 || minLat < -90 || maxLat > 90) {
      return { valid: false, reason: "AOI coordinates out of bounds" };
    }
  }
  return { valid: true };
}

/** Compute bounding box of AOI geometry. */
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

/** Compute area of polygon ring in km². */
export function ringAreaKm2(ring: ReadonlyArray<ReadonlyArray<number>>): number {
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
  return Math.abs((total * 6371.0088 * 6371.0088) / 2);
}

/** AOI summary for display. */
export interface AoiSummary {
  shape: "polygon" | "rectangle";
  areaKm2: number;
  vertexCount: number;
  bounds: GeoBounds;
  center: [number, number];
}

/** Summarize AOI geometry for display. */
export function summarizeAoi(geometry: AoiGeometry): AoiSummary | null {
  const validation = validateAoi(geometry);
  if (!validation.valid) {
    return null;
  }
  const ring = geometry.coordinates[0];
  const bounds = aoiBounds(geometry);
  return {
    shape: geometry.shape,
    areaKm2: geometry.areaKm2 ?? ringAreaKm2(ring),
    vertexCount: ring.length - 1,
    bounds,
    center: [
      (bounds.west + bounds.east) / 2,
      (bounds.south + bounds.north) / 2,
    ],
  };
}

export type SegmentHazardCategory =
  | "verified_road_impact"
  | "reported_obstruction"
  | "predicted_flood_risk"
  | "nearby_hazard_unconfirmed"
  | "insufficient_data"
  | "no_observed_hazard";

export interface RouteSegmentOverlay {
  segmentId: string;
  routeIndex: number;
  coordinates: number[][];
  category: SegmentHazardCategory;
  roadName?: string | null;
  lengthKm: number;
  riskScore: number;
}

export interface RouteAlternativeOverlay {
  routeIndex: number;
  routeId: string;
  coordinates: number[][];
  classification: string;
  isSelected: boolean;
  isRecommended: boolean;
}

export interface RoutePointMarker {
  id: string;
  role: "origin" | "destination" | "waypoint";
  label: string;
  latitude: number;
  longitude: number;
}

export interface RoadClosureOverlay {
  id: string;
  title: string;
  closureType: string;
  verificationStatus: string;
  severity: string;
  latitude: number;
  longitude: number;
  source: string;
  observedAt: string;
}

export interface FacilityMarkerOverlay {
  facilityId: string;
  name: string;
  facilityType: string;
  verificationStatus: string;
  operationalStatus: string;
  emergencyDepartmentStatus: string;
  latitude: number;
  longitude: number;
  isDemo?: boolean;
}

export interface ShelterMarkerOverlay {
  shelterId: string;
  name: string;
  locationKind: "shelter" | "safe_zone";
  facilityType: string;
  verificationStatus: string;
  operationalStatus: string;
  physicalSafetyAssessed: boolean;
  latitude: number;
  longitude: number;
  isDemo?: boolean;
}
