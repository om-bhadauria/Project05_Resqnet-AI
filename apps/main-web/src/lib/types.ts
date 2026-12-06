/**
 * Read-only shapes exposed by the Phase 1A/1B backend contracts.
 *
 * Only fields the API actually returns are modelled. Nothing here invents a
 * risk score, a verification claim, or an "active" flag: those distinctions
 * belong to the server and must stay visible in the UI.
 */

export type EventFreshness = "current" | "stale" | "unknown";
export type SourceFreshness = EventFreshness | "unavailable";
export type SourceAvailabilityStatus =
  | "healthy"
  | "degraded"
  | "unavailable"
  | "disabled"
  | "unknown";
export type VerificationStatus =
  | "unverified"
  | "under_review"
  | "corroborated"
  | "verified"
  | "rejected"
  | "unknown";
export type DuplicateStatus = "none" | "suspected" | "confirmed";

export type ProviderAttributeValue = string | number | boolean | null;
export type ProviderAttributes = Record<string, ProviderAttributeValue>;

export interface EventSourceRecord {
  provider_id: string;
  provider_name: string;
  external_event_id: string;
  source_url: string | null;
  source_severity: string | null;
  source_status: string | null;
  retrieved_at: string | null;
  source_updated_at: string | null;
  ingested_at: string;
  attribution: string | null;
  license_url: string | null;
  raw_reference: string | null;
  raw_payload_hash: string | null;
  attributes: ProviderAttributes | null;
  is_primary: boolean;
}

export interface DisasterEvent {
  id: string;
  hazard: string;
  hazard_label: string;
  title: string;
  description: string | null;
  location: {
    label: string | null;
    latitude: number | null;
    longitude: number | null;
  };
  geometry: Record<string, unknown> | null;
  occurrence_at: string | null;
  first_detected_at: string;
  last_updated_at: string;
  verification_status: VerificationStatus;
  freshness: EventFreshness;
  source_severity: string | null;
  source_status: string | null;
  sources: EventSourceRecord[];
  duplicate: {
    status: DuplicateStatus;
    of_event_id: string | null;
    reason: string | null;
  };
  created_at: string;
  updated_at: string;
}

export interface HazardDefinition {
  id: string;
  label: string;
  description: string;
  legacy_incident_categories: string[];
}

export interface HazardTaxonomy {
  version: string;
  hazards: HazardDefinition[];
  legacy_incident_category_mapping: Record<string, string>;
}

export interface DataSourceRecord {
  id: string;
  name: string;
  category: string;
  documentation_url: string | null;
  data_format: string | null;
  geographic_coverage: string | null;
  supported_hazards: string[];
  authentication: { required: boolean; note: string | null };
  attribution: string | null;
  license_url: string | null;
  enabled: boolean;
  expected_update_interval_minutes: number | null;
  last_successful_update_at: string | null;
  last_attempted_update_at: string | null;
  last_successful_ingestion_at: string | null;
  last_ingestion_attempted_at: string | null;
  last_received_records: number | null;
  last_accepted_records: number | null;
  last_inserted_records?: number | null;
  last_rejected_records: number | null;
  last_updated_records: number | null;
  last_duplicate_records: number | null;
  last_error_category: string | null;
  freshness: SourceFreshness;
  status?: SourceAvailabilityStatus;
  created_at: string;
  updated_at: string;
}

export interface HealthData {
  status: string;
  service: string;
  mode: string;
  storage: string;
}

export interface ResponseMeta {
  request_id: string;
}

export interface PaginatedMeta extends ResponseMeta {
  limit: number;
  offset: number;
  count: number;
  total: number;
}

export interface Envelope<T> {
  data: T;
  meta: ResponseMeta | PaginatedMeta;
}

export interface PaginatedEnvelope<T> {
  data: T[];
  meta: PaginatedMeta;
}

export type LoadState = "idle" | "loading" | "ready" | "error";

export type RefreshJobStatus =
  | "queued"
  | "running"
  | "succeeded"
  | "partial"
  | "failed"
  | "interrupted"
  | "cancelled";

export type RefreshProviderStatus =
  | "pending"
  | "running"
  | "succeeded"
  | "partial"
  | "failed";

export interface RefreshProviderProgress {
  provider_id: string;
  status: RefreshProviderStatus;
  received: number;
  accepted: number;
  rejected: number;
  inserted: number;
  updated: number;
  duplicates: number;
  error_category: string | null;
  error_detail: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface RefreshTotals {
  providers_total: number;
  providers_completed: number;
  providers_succeeded: number;
  providers_failed: number;
  received: number;
  accepted: number;
  rejected: number;
  inserted: number;
  updated: number;
  duplicates: number;
}

export interface RefreshJob {
  id: string;
  status: RefreshJobStatus;
  trigger: string;
  requested_providers: string[];
  providers: RefreshProviderProgress[];
  totals: RefreshTotals;
  requested_at: string;
  started_at: string | null;
  finished_at: string | null;
  cooldown_until: string | null;
  error_category: string | null;
  error_detail: string | null;
}

export interface RefreshStatusData {
  mode: "manual";
  allowed_providers: string[];
  active_job: RefreshJob | null;
  latest_job: RefreshJob | null;
  cooldown_active: boolean;
  cooldown_retry_after_seconds: number;
  cooldown_until: string | null;
}

export type WeatherStatus = "available" | "unavailable";
export type WeatherFreshness = "current" | "stale" | "unavailable";
export type WeatherUnavailableReason =
  | "disabled"
  | "timeout"
  | "rate_limited"
  | "provider_error"
  | "invalid_response";

/** Units are optional so an older deployed backend still renders honestly. */
export interface WeatherUnits {
  precipitation: "mm";
  probability: "percent";
  temperature?: "celsius";
  wind_speed?: "km/h";
}

export interface WeatherCurrent {
  time: string;
  precipitation_mm: number;
  rain_mm?: number | null;
  showers_mm?: number | null;
  temperature_c?: number | null;
  apparent_temperature_c?: number | null;
  relative_humidity_percent?: number | null;
  wind_speed_kmh?: number | null;
  wind_gusts_kmh?: number | null;
  wind_direction_deg?: number | null;
  weather_code?: number | null;
  cloud_cover_percent?: number | null;
  data_kind: "model_current";
  note: string;
}

export interface WeatherForecast {
  start: string;
  end: string;
  precipitation_sum_mm: number;
  max_probability_percent?: number | null;
  temperature_min_c?: number | null;
  temperature_max_c?: number | null;
  max_wind_speed_kmh?: number | null;
  data_kind: "model_forecast";
  note: string;
}

export interface WeatherProvenance {
  provider: string;
  provider_url: string;
  attribution: string;
  license: string;
  retrieval: "backend_adapter";
  is_demo: boolean;
}

export interface WeatherCacheInfo {
  status: "hit" | "miss" | "bypass";
  cached_at?: string | null;
  ttl_seconds: number;
  age_seconds?: number | null;
  key_precision_decimals: number;
}

export interface WeatherContext {
  status: WeatherStatus;
  reason: WeatherUnavailableReason | null;
  message: string;
  location: { latitude: number; longitude: number };
  units: WeatherUnits;
  current: WeatherCurrent | null;
  forecast: WeatherForecast | null;
  retrieved_at: string;
  freshness: WeatherFreshness;
  stale_after_minutes: number;
  retry_after_seconds?: number | null;
  cache?: WeatherCacheInfo | null;
  provenance: WeatherProvenance;
  limitations: string[];
}

export interface GeoJsonPolygon {
  type: "Polygon";
  coordinates: number[][][];
}
