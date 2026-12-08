/**
 * Pure Safe Routing view-model, validation, and map-overlay adapters.
 * Never fabricates route geometries or guarantees a route is safe.
 */

import type {
  RoadClosureOverlay,
  RouteAlternativeOverlay,
  RoutePointMarker,
  RouteSegmentOverlay,
  SegmentHazardCategory,
} from "@resqnet/web-geospatial";

export type TravelMode = "driving" | "heavy_rescue" | "walking" | "cycling";
export type RoutePreference =
  | "safest_feasible"
  | "balanced"
  | "fastest_avoiding_closures";
export type RouteClassification =
  | "lower_observed_risk"
  | "elevated_risk"
  | "high_risk"
  | "blocked_or_confirmed_affected"
  | "insufficient_data";

export interface RoutingProviderStatus {
  provider: string;
  configured: boolean;
  status: "ready" | "unconfigured" | "unavailable";
  attribution: string | null;
  license: string | null;
  supports_alternatives: boolean;
  supports_avoidance: boolean;
  supported_travel_modes: TravelMode[];
  limitations: string[];
  note: string;
}

export interface RoadClosureItem {
  id: string;
  title: string;
  description: string | null;
  closure_type: string;
  verification_status: string;
  severity: string;
  latitude: number;
  longitude: number;
  radius_meters: number;
  source: string;
  observed_at: string;
  expires_at: string | null;
  freshness: "current" | "stale" | "unavailable";
  is_demo: boolean;
}

export interface SegmentHazardHit {
  hazard_id: string;
  hazard_type: string;
  category: SegmentHazardCategory;
  title: string;
  source: string;
  verification_status: string;
  observation_at: string | null;
  freshness: "current" | "stale" | "unavailable";
  distance_km: number | null;
  intersects_geometry: boolean;
  is_predicted_only: boolean;
  confidence_note: string;
}

export interface EvaluatedRouteSegment {
  segment_index: number;
  segment_id: string;
  road_name: string | null;
  coordinates: number[][];
  length_km: number;
  duration_seconds: number | null;
  category: SegmentHazardCategory;
  risk_score: number;
  confidence: "high" | "medium" | "low" | "insufficient";
  hazard_hits: SegmentHazardHit[];
  freshness: "current" | "stale" | "unavailable";
  limitations: string[];
}

export interface AssessedRouteOption {
  route_index: number;
  route_id: string;
  is_recommended: boolean;
  recommendation_reason: string;
  classification: RouteClassification;
  overall_risk_score: number;
  confidence_level: "high" | "medium" | "low" | "insufficient";
  distance_km: number;
  duration_minutes: number | null;
  geometry: { type: "LineString"; coordinates: number[][] };
  segments: EvaluatedRouteSegment[];
  confirmed_impact_segments: number;
  reported_obstruction_segments: number;
  predicted_flood_segments: number;
  nearby_unconfirmed_segments: number;
  insufficient_data_segments: number;
  clear_within_coverage_segments: number;
  exposure_distance_km: number;
  insufficient_distance_km: number;
  avoidance_enforced: boolean;
  avoidance_warning: string | null;
  stale_sources: string[];
  missing_sources: string[];
  trade_offs: string[];
}

export interface HazardSourceFreshnessRecord {
  source_id: string;
  source_name: string;
  record_count: number;
  latest_observation_at: string | null;
  retrieved_at: string;
  freshness: "current" | "stale" | "unavailable";
  verification_scope: string;
  provenance_note: string;
}

export interface RouteCalculationData {
  assessment_id: string | null;
  rescue_task_id: string | null;
  method_version: string;
  calculated_at: string;
  origin: { latitude: number; longitude: number; label: string | null };
  destination: { latitude: number; longitude: number; label: string | null };
  destination_type: string;
  travel_mode: TravelMode;
  provider: string;
  provider_status: string;
  provider_attribution: string | null;
  avoidance_requested: boolean;
  avoidance_enforced: boolean;
  avoidance_notice: string | null;
  alternative_count: number;
  alternatives_note: string;
  recommended_route_index: number | null;
  overall_classification: RouteClassification;
  routes: AssessedRouteOption[];
  closures_in_corridor: RoadClosureItem[];
  source_freshness: HazardSourceFreshnessRecord[];
  limitations: string[];
  safety_disclaimer: string;
  advisory_only_notice: string;
}

export function validateWgs84CoordinatePair(
  latText: string,
  lonText: string,
): { valid: true; latitude: number; longitude: number } | { valid: false; error: string } {
  const lat = Number(latText.trim());
  const lon = Number(lonText.trim());
  if (!latText.trim() || !lonText.trim() || !Number.isFinite(lat) || !Number.isFinite(lon)) {
    return { valid: false, error: "Latitude and longitude must be finite decimal numbers." };
  }
  if (lat < -90 || lat > 90 || lon < -180 || lon > 180) {
    return { valid: false, error: "Coordinates must fall within WGS84 bounds (-90..90, -180..180)." };
  }
  return { valid: true, latitude: lat, longitude: lon };
}

export function classificationLabel(classification: RouteClassification): string {
  switch (classification) {
    case "lower_observed_risk":
      return "Lower observed risk";
    case "elevated_risk":
      return "Elevated risk";
    case "high_risk":
      return "High risk";
    case "blocked_or_confirmed_affected":
      return "Blocked / confirmed hazard";
    case "insufficient_data":
      return "Insufficient data";
  }
}

export function classificationTone(
  classification: RouteClassification,
): "ok" | "warn" | "bad" | "neutral" {
  switch (classification) {
    case "lower_observed_risk":
      return "ok";
    case "elevated_risk":
      return "warn";
    case "high_risk":
    case "blocked_or_confirmed_affected":
      return "bad";
    case "insufficient_data":
      return "neutral";
  }
}

export function segmentCategoryLabel(category: SegmentHazardCategory): string {
  switch (category) {
    case "verified_road_impact":
      return "Verified closure / flood impact";
    case "reported_obstruction":
      return "Unverified reported obstruction";
    case "predicted_flood_risk":
      return "Predicted flood-risk / satellite extent";
    case "nearby_hazard_unconfirmed":
      return "Nearby hazard (road passability unconfirmed)";
    case "insufficient_data":
      return "Insufficient hazard coverage";
    case "no_observed_hazard":
      return "No hazard reported within loaded feeds";
  }
}

export function mapRouteResultToOverlays(
  result: RouteCalculationData | null,
  selectedRouteIndex: number,
  closures: ReadonlyArray<RoadClosureItem>,
): {
  alternatives: RouteAlternativeOverlay[];
  segments: RouteSegmentOverlay[];
  points: RoutePointMarker[];
  closureOverlays: RoadClosureOverlay[];
  selectedRoute: AssessedRouteOption | null;
} {
  const closureOverlays: RoadClosureOverlay[] = closures.map((c) => ({
    id: c.id,
    title: c.title,
    closureType: c.closure_type,
    verificationStatus: c.verification_status,
    severity: c.severity,
    latitude: c.latitude,
    longitude: c.longitude,
    source: c.source,
    observedAt: c.observed_at,
  }));

  if (!result || result.routes.length === 0) {
    return {
      alternatives: [],
      segments: [],
      points: [],
      closureOverlays,
      selectedRoute: null,
    };
  }

  const selectedRoute =
    result.routes.find((r) => r.route_index === selectedRouteIndex) ??
    result.routes[0];

  const alternatives: RouteAlternativeOverlay[] = result.routes.map((r) => ({
    routeIndex: r.route_index,
    routeId: r.route_id,
    coordinates: r.geometry.coordinates,
    classification: r.classification,
    isSelected: r.route_index === selectedRoute.route_index,
    isRecommended: r.is_recommended,
  }));

  const segments: RouteSegmentOverlay[] = selectedRoute.segments.map((seg) => ({
    segmentId: seg.segment_id,
    routeIndex: selectedRoute.route_index,
    coordinates: seg.coordinates,
    category: seg.category,
    roadName: seg.road_name,
    lengthKm: seg.length_km,
    riskScore: seg.risk_score,
  }));

  const points: RoutePointMarker[] = [
    {
      id: "origin",
      role: "origin",
      label: result.origin.label ?? "Origin",
      latitude: result.origin.latitude,
      longitude: result.origin.longitude,
    },
    {
      id: "destination",
      role: "destination",
      label: result.destination.label ?? "Destination",
      latitude: result.destination.latitude,
      longitude: result.destination.longitude,
    },
  ];

  return {
    alternatives,
    segments,
    points,
    closureOverlays,
    selectedRoute,
  };
}
