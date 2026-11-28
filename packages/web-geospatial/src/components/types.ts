/**
 * Shared component types for the web-geospatial package.
 */

import type { Feature, FeatureCollection, Point } from "geojson";

/** Marker model for events from official providers. */
export interface MarkerModel {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
  severity: string | null;
  latitude: number;
  longitude: number;
  /** Icon is generated at render time by ensureEventIcon; not required on input. */
  icon?: string;
}

/** Public citizen incident marker for map display. */
export interface IncidentMarkerModel {
  incidentId: string;
  category: string;
  label: string;
  latitude: number;
  longitude: number;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
}

/** AOI geometry with metadata. */
export interface AoiGeometry {
  shape: "polygon" | "rectangle";
  coordinates: number[][][];
  bbox: [number, number, number, number];
  centroid: [number, number];
  areaKm2: number;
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

/** Drawing mode for AOI tools. */
export type DrawingMode = "select" | "polygon" | "rectangle";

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

/** Basemap identifier. */
export type BasemapId = "default" | "satellite" | "terrain";

/** Map event freshness values. */
export type EventFreshness = "current" | "stale" | "unknown";

/** Hazard type identifier. */
export type HazardType = string;

/** Verification status values. */
export type VerificationStatus = "unverified" | "under_review" | "corroborated" | "verified" | "rejected";

/** Risk level values. */
export type RiskLevel = "high" | "elevated" | "lower" | "unknown";

/** Event properties for MapLibre feature layers. */
export interface EventFeatureProperties {
  eventId: string;
  hazard: string;
  hazardLabel: string;
  title: string;
  freshness: "current" | "stale" | "unknown";
  severity: string | null;
  icon: string;
  role?: "selected" | "context" | "nearby";
}

/** Cluster properties for MapLibre feature layers. */
export interface ClusterFeatureProperties {
  cluster: true;
  count: number;
  current: number;
  stale: number;
  unknown: number;
  expansionZoom: number;
  longitude: number;
  latitude: number;
  icon: string;
}

/** Incident properties for MapLibre feature layers. */
export interface IncidentFeatureProperties {
  incidentId: string;
  category: string;
  label: string;
  verificationStatus: string;
  estimatedRisk: string | null;
  isDemo: boolean;
  icon: string;
  selected: boolean;
}

/** Risk zone polygon for flood extent visualization. */
export interface RiskZonePolygon {
  id: string;
  title: string;
  riskLevel: "high" | "elevated" | "lower" | "unknown";
  score: number;
  confidence: "low" | "medium" | "high";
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