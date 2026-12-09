/**
 * Pure domain types, validation, and formatting helpers for Phase 2 Flood Intelligence.
 *
 * Strictly separates observed flood conditions (official flood events, public
 * citizen flood reports, and verified incident states) from heuristic predicted
 * risk scores (`flood-heuristic-v1.0`). Never equates Low or Insufficient Data
 * with safety, and never fabricates missing rainfall or extent boundaries.
 */

import type { IncidentMarkerModel, RiskZonePolygon } from "@resqnet/web-geospatial";
import type { PublicIncident } from "./publicIncidents";
import type { DisasterEvent, WeatherContext } from "./types";
import { describeWeatherUnavailable, type WeatherUnavailableDetails } from "./weather";

export type FloodRiskLevel =
  | "low"
  | "moderate"
  | "high"
  | "critical"
  | "insufficient_data";

export type FloodConfidenceLevel = "insufficient" | "low" | "medium" | "high";
export type FloodFreshness = "current" | "stale" | "unavailable";
export type FloodGeometryKind = "monitoring_cell" | "satellite_extent";

export interface FloodFactor {
  name: string;
  label: string;
  available: boolean;
  raw_value: number | null;
  unit: string | null;
  normalized_value: number;
  nominal_weight: number;
  effective_weight: number;
  contribution: number;
  source: string;
  source_type: string;
  freshness: FloodFreshness;
  observation_at: string | null;
  reason: string;
}

export interface FloodWeatherInputs {
  status: "available" | "unavailable";
  freshness: FloodFreshness;
  provider: string;
  observation_at: string | null;
  retrieved_at: string | null;
  forecast_window_start: string | null;
  forecast_window_end: string | null;
  current_precipitation_mm: number | null;
  recent_24h_precipitation_mm: number | null;
  peak_hourly_intensity_mmh: number | null;
  forecast_6h_precipitation_mm: number | null;
  forecast_12h_precipitation_mm: number | null;
  forecast_max_probability_percent: number | null;
  temperature_c: number | null;
  relative_humidity_percent: number | null;
  weather_code: number | null;
  cache_status: "hit" | "miss" | "bypass" | null;
  external_keyed_provider_status: "unconfigured" | "configured_not_implemented";
  unavailable_reason?: WeatherContext["reason"];
  retry_after_seconds?: number | null;
}

export interface FloodObservedEvidence {
  official_events_count: number;
  official_flood_events_count: number;
  verified_incidents_count: number;
  corroborated_incidents_count: number;
  under_review_incidents_count: number;
  unverified_incidents_count: number;
  satellite_extents_count: number;
  nearest_event_km: number | null;
  nearest_incident_km: number | null;
  latest_observed_at: string | null;
  event_source_identifiers: string[];
}

export interface FloodRiskAssessment {
  id: string;
  area_key: string;
  area_name: string;
  latitude: number;
  longitude: number;
  geometry: {
    type: string;
    coordinates: number[][][];
  } | null;
  geometry_kind: FloodGeometryKind;
  is_extent_polygon: boolean;
  risk_level: FloodRiskLevel;
  risk_score: number | null;
  confidence_score: number;
  confidence_level: FloodConfidenceLevel;
  observation_at: string | null;
  calculated_at: string;
  freshness: FloodFreshness;
  method_version: string;
  source_identifiers: string[];
  weather_inputs: FloodWeatherInputs;
  observed_evidence: FloodObservedEvidence;
  contributing_factors: FloodFactor[];
  missing_inputs: string[];
  limitations: string[];
  explanation: string;
  alert_threshold_status: string;
  is_demo: boolean;
  persisted: boolean;
}

export interface FloodZoneItem {
  id: string;
  area_key: string;
  area_name: string;
  latitude: number;
  longitude: number;
  geometry: {
    type: string;
    coordinates: number[][][];
  } | null;
  geometry_kind: FloodGeometryKind;
  is_extent_polygon: boolean;
  risk_level: FloodRiskLevel;
  risk_score: number | null;
  confidence_score: number;
  confidence_level: FloodConfidenceLevel;
  freshness: FloodFreshness;
  method_version: string;
  observation_at: string | null;
  calculated_at: string;
  source_identifiers: string[];
  missing_inputs: string[];
  explanation: string;
  is_demo: boolean;
  persisted: boolean;
}

export interface FloodSourceStatusItem {
  source_id: string;
  name: string;
  role: string;
  status:
    | "available"
    | "degraded"
    | "unavailable"
    | "disabled"
    | "unconfigured"
    | "not_implemented";
  freshness: FloodFreshness;
  last_updated_at: string | null;
  record_count: number | null;
  detail: string;
}

export interface FloodOverviewSummary {
  generated_at: string;
  method_version: string;
  official_flood_events_total: number;
  official_related_storm_events_total: number;
  public_flood_incidents_total: number;
  verified_flood_incidents_total: number;
  unverified_flood_incidents_total: number;
  persisted_assessments_total: number;
  critical_areas_count: number;
  high_risk_areas_count: number;
  insufficient_data_areas_count: number;
  satellite_extents_total: number;
  satellite_extent_available: boolean;
  persistence_available: boolean;
  observed_flood_events: DisasterEvent[];
  observed_flood_incidents: PublicIncident[];
  high_risk_assessments: FloodZoneItem[];
  sources: FloodSourceStatusItem[];
  limitations: string[];
}

export const FLOOD_RISK_LABELS: Record<FloodRiskLevel, string> = {
  low: "Low estimated risk",
  moderate: "Moderate estimated risk",
  high: "High estimated risk",
  critical: "Critical estimated risk",
  insufficient_data: "Insufficient data",
};

export const FLOOD_RISK_TONES: Record<FloodRiskLevel, "neutral" | "warn" | "bad"> = {
  low: "neutral",
  moderate: "warn",
  high: "bad",
  critical: "bad",
  insufficient_data: "neutral",
};

export const FLOOD_SEPARATION_NOTICE =
  "Observed flood events and public reports are displayed separately from heuristic flood-risk estimates (flood-heuristic-v1.0). A predicted high or critical score does not confirm flooding, and low estimated risk or insufficient data never guarantees safety.";

export const FLOOD_EXTENT_UNAVAILABLE_NOTICE =
  "No validated satellite or hydrological inundation polygon is stored for the current view. Highlighted grid squares show heuristic monitoring reference cells only, not actual floodwater boundaries.";

export const FLOOD_ALERT_GATE_NOTICE =
  "Threshold crossings are advisory only and never automatically verify incidents or dispatch emergency SMS/push notifications.";

export function floodRiskLabel(level: FloodRiskLevel): string {
  return FLOOD_RISK_LABELS[level] ?? "Unknown";
}

export function floodRiskScoreText(
  level: FloodRiskLevel,
  score: number | null,
): string {
  if (level === "insufficient_data" || score === null || !Number.isFinite(score)) {
    return "Insufficient data";
  }
  return `${score.toFixed(2)} / 1.00`;
}

export function floodConfidenceText(
  level: FloodConfidenceLevel,
  score: number,
): string {
  const safeScore = Number.isFinite(score) ? Math.min(1, Math.max(0, score)) : 0;
  return `${level.charAt(0).toUpperCase()}${level.slice(1)} (${Math.round(safeScore * 100)}%)`;
}

export function formatRainMm(value: number | null | undefined, unit = "mm"): string {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "Unavailable";
  }
  return `${value.toFixed(1)} ${unit}`;
}

export function extractFloodWeatherUnavailable(
  assessment: Pick<FloodRiskAssessment, "weather_inputs" | "limitations"> | null,
  activeCooldownSeconds: number | null = null,
): WeatherUnavailableDetails | null {
  if (!assessment || assessment.weather_inputs.status !== "unavailable") {
    return null;
  }
  let reason: WeatherContext["reason"] =
    assessment.weather_inputs.unavailable_reason ?? null;
  const matchingLimitation =
    assessment.limitations.find((line) =>
      line.toLowerCase().includes("weather data unavailable"),
    ) ?? "";
  if (!reason && matchingLimitation) {
    const match = /weather data unavailable \(([^)]+)\)/i.exec(matchingLimitation);
    const parsed = match?.[1]?.trim();
    if (
      parsed === "disabled" ||
      parsed === "timeout" ||
      parsed === "rate_limited" ||
      parsed === "provider_error" ||
      parsed === "invalid_response"
    ) {
      reason = parsed;
    }
  }
  let retrySeconds = assessment.weather_inputs.retry_after_seconds ?? null;
  if (retrySeconds === null && matchingLimitation) {
    const retryMatch = /retry[_ ]after(?:_seconds)?[=:\s]+(\d+)/i.exec(
      matchingLimitation,
    );
    if (retryMatch) {
      retrySeconds = Number.parseInt(retryMatch[1], 10);
    }
  }
  if (retrySeconds === null && reason === "rate_limited") {
    retrySeconds = 60;
  }
  return describeWeatherUnavailable(
    {
      status: "unavailable",
      reason,
      message:
        matchingLimitation ||
        "Weather provider inputs are unavailable for this flood evaluation.",
      retry_after_seconds: retrySeconds,
    },
    activeCooldownSeconds,
  );
}

export function isValidPolygonGeometry(
  geometry: { type?: string; coordinates?: unknown } | null | undefined,
): geometry is { type: "Polygon"; coordinates: number[][][] } {
  if (!geometry || geometry.type !== "Polygon" || !Array.isArray(geometry.coordinates)) {
    return false;
  }
  const outerRing = geometry.coordinates[0];
  if (!Array.isArray(outerRing) || outerRing.length < 4) {
    return false;
  }
  for (const point of outerRing) {
    if (
      !Array.isArray(point) ||
      point.length < 2 ||
      typeof point[0] !== "number" ||
      typeof point[1] !== "number" ||
      !Number.isFinite(point[0]) ||
      !Number.isFinite(point[1]) ||
      point[0] < -180 ||
      point[0] > 180 ||
      point[1] < -90 ||
      point[1] > 90
    ) {
      return false;
    }
  }
  return true;
}

export function mapFloodZonesToPolygons(
  zones: readonly FloodZoneItem[],
): RiskZonePolygon[] {
  const mapped: RiskZonePolygon[] = [];
  for (const zone of zones) {
    if (!isValidPolygonGeometry(zone.geometry)) {
      continue;
    }
    mapped.push({
      id: zone.id,
      title: zone.area_name,
      riskLevel: zone.risk_level,
      score: zone.risk_score ?? 0,
      confidence: zone.confidence_level,
      depthEstimateCm: null,
      source: zone.source_identifiers.join(", ") || "heuristic",
      provenance:
        zone.geometry_kind === "satellite_extent"
          ? "Processed satellite surface-water extent"
          : "Synthetic heuristic monitoring reference cell (not actual flood boundary)",
      assessedAt: zone.calculated_at,
      freshness: zone.freshness,
      methodVersion: zone.method_version,
      uncertaintyNote: zone.explanation,
      isDemo: zone.is_demo,
      geometry: zone.geometry,
    });
  }
  return mapped;
}

export function mapFloodIncidentsToMarkers(
  incidents: readonly PublicIncident[],
): IncidentMarkerModel[] {
  const markers: IncidentMarkerModel[] = [];
  for (const inc of incidents) {
    const { latitude, longitude } = inc.location;
    if (
      typeof latitude !== "number" ||
      typeof longitude !== "number" ||
      !Number.isFinite(latitude) ||
      !Number.isFinite(longitude)
    ) {
      continue;
    }
    markers.push({
      incidentId: inc.id,
      category: inc.category,
      label: inc.location.label || inc.summary,
      latitude,
      longitude,
      verificationStatus: inc.verification_status,
      estimatedRisk: inc.estimated_risk,
      isDemo: inc.is_demo,
    });
  }
  return markers;
}

export interface FloodAlertEvaluation {
  assessment_id: string;
  area_key: string;
  area_name: string;
  risk_level: FloodRiskLevel;
  risk_score: number | null;
  confidence_score: number;
  threshold_status: string;
  high_threshold: number;
  critical_threshold: number;
  min_confidence: number;
  deduplicated: boolean;
  draft_created: boolean;
  alert_id: string | null;
  requires_human_verification: boolean;
  auto_dispatched: boolean;
  explanation: string;
  blocking_reasons: string[];
  evaluated_at: string;
}

export interface FloodRiskDistribution {
  critical: number;
  high: number;
  moderate: number;
  low: number;
  insufficient_data: number;
}

export function computeFloodRiskDistribution(
  zones: readonly FloodZoneItem[],
): FloodRiskDistribution {
  const counts: FloodRiskDistribution = {
    critical: 0,
    high: 0,
    moderate: 0,
    low: 0,
    insufficient_data: 0,
  };
  for (const zone of zones) {
    counts[zone.risk_level] = (counts[zone.risk_level] ?? 0) + 1;
  }
  return counts;
}

export function canPersistFloodAssessment(role?: string | null): boolean {
  return (
    role === "verifier" ||
    role === "rescue_operator" ||
    role === "coordinator" ||
    role === "administrator"
  );
}

export function canEvaluateFloodAlerts(role?: string | null): boolean {
  return (
    role === "rescue_operator" ||
    role === "coordinator" ||
    role === "administrator"
  );
}

export function eligibleFloodSupportingIncidents(
  incidents: readonly PublicIncident[],
): PublicIncident[] {
  return incidents.filter(
    (inc) =>
      inc.verification_status === "verified" ||
      inc.verification_status === "corroborated",
  );
}

export function parseManualCoordinates(
  latText: string,
  lonText: string,
): { ok: true; latitude: number; longitude: number } | { ok: false; message: string } {
  const latRaw = latText.trim();
  const lonRaw = lonText.trim();
  if (!latRaw || !lonRaw) {
    return { ok: false, message: "Enter both latitude and longitude." };
  }
  const latitude = Number(latRaw);
  const longitude = Number(lonRaw);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    return { ok: false, message: "Coordinates must be valid numbers." };
  }
  if (latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) {
    return {
      ok: false,
      message: "Latitude must be [-90, 90] and longitude [-180, 180].",
    };
  }
  return { ok: true, latitude, longitude };
}
