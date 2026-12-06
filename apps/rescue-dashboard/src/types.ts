export type RiskLevel = "high" | "elevated" | "lower" | "unknown";

export type VerificationStatus =
  | "unverified"
  | "under_review"
  | "corroborated"
  | "verified"
  | "rejected";

export type ObservedStatus = "reported" | "triaged" | "active" | "resolved";

export interface IncidentLocation {
  label: string;
  latitude: number | null;
  longitude: number | null;
}

export interface Coordinates {
  latitude: number;
  longitude: number;
}

export interface Incident {
  id: string;
  category: string;
  description: string;
  location: IncidentLocation;
  observed_at: string;
  reported_at: string;
  observed_status: ObservedStatus | string;
  estimated_risk: RiskLevel;
  verification_status: VerificationStatus;
  source: string;
  is_demo: boolean;
  data_classification?: "demo" | "operational";
}

export type TeamAvailability =
  | "available"
  | "monitoring"
  | "unavailable"
  | "assigned";

export interface Team {
  id: string;
  name: string;
  capability: string;
  availability: TeamAvailability;
  is_demo: boolean;
}

export type RescueTaskStatus =
  | "draft"
  | "assigned"
  | "in_progress"
  | "completed"
  | "cancelled";

export interface RescueTask {
  id: string;
  incident_id: string;
  assigned_team_id: string | null;
  title: string;
  priority: string;
  status: RescueTaskStatus;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface TimelineEvent {
  id: string;
  occurred_at: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_user_id: string | null;
  reason: string;
  details: Record<string, string>;
  task_title: string | null;
  task_status: string | null;
  team_name: string | null;
  previous_team_name: string | null;
}

export interface User {
  id: string;
  organization_id: string;
  email: string;
  role: string;
}

export interface LoginData {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
  demo_session?: boolean;
}

export interface Envelope<T> {
  data: T;
  meta: { request_id: string };
}

export interface PaginatedMeta {
  request_id: string;
  limit: number;
  offset: number;
  count: number;
  total: number;
}

export type EventAttribute = string | number | boolean | null;

export interface EventSource {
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
  raw_reference?: string | null;
  raw_payload_hash?: string | null;
  attributes?: Record<string, EventAttribute> | null;
  is_primary: boolean;
}

export interface EventDuplicate {
  status: string;
  of_event_id: string | null;
  reason: string | null;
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
  verification_status: string;
  freshness: string;
  source_severity: string | null;
  source_status: string | null;
  sources: EventSource[];
  duplicate?: EventDuplicate | null;
  created_at?: string;
  updated_at?: string;
}

export interface EventListEnvelope {
  data: DisasterEvent[];
  meta: PaginatedMeta;
}

export interface DataSource {
  id: string;
  name: string;
  category: string;
  documentation_url: string | null;
  data_format: string;
  geographic_coverage: string;
  supported_hazards: string[];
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
  freshness: string;
  status?: "healthy" | "degraded" | "unavailable" | "disabled" | "unknown";
}

export interface RefreshProviderResult {
  provider_id: string;
  status: string;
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

export interface RefreshJob {
  id: string;
  status: string;
  trigger: string;
  requested_providers: string[];
  providers: RefreshProviderResult[];
  totals: Record<string, number>;
  requested_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  cooldown_until: string | null;
  error_category: string | null;
  error_detail: string | null;
}

export interface RefreshStatus {
  mode: string;
  allowed_providers: string[];
  active_job: RefreshJob | null;
  latest_job: RefreshJob | null;
}

export interface VerificationAction {
  status: VerificationStatus;
  label: string;
  tone: string;
}

export interface IncidentFilters {
  search: string;
  verificationStatus: string;
  observedStatus: string;
  estimatedRisk: string;
  recordMode: string;
}

export type IncidentSortOption = "priority" | "newest" | "risk" | "status";

export type ViewId = "command" | "operations";

/** min longitude, min latitude, max longitude, max latitude (WGS84). */
export type BBox = [number, number, number, number];

export type LayerId =
  | "incidents"
  | "events"
  | "satellite"
  | "teams"
  | "hospitals"
  | "shelters"
  | "safe-zones"
  | "routes"
  | "blocked-roads";

export interface LayerDefinition {
  id: LayerId;
  label: string;
  available: boolean;
  note: string;
}

export type AlertSeverity = "info" | "warning" | "critical" | "extreme";

export type AlertStatus =
  | "draft"
  | "pending_approval"
  | "approved"
  | "queued"
  | "sent"
  | "partially_delivered"
  | "failed"
  | "cancelled";

export interface GeoAlertItem {
  id: string;
  organization_id: string;
  created_by_user_id: string;
  approved_by_user_id: string | null;
  supporting_incident_id: string | null;
  title: string;
  message: string;
  severity: AlertSeverity;
  status: AlertStatus;
  target_area_type: string;
  center_latitude: number | null;
  center_longitude: number | null;
  radius_km: number | null;
  target_zone: string | null;
  channels: string[];
  is_simulation: boolean;
  created_at: string;
  approved_at: string | null;
  dispatched_at: string | null;
}

export type AlertDeliveryStatus =
  | "simulated"
  | "prepared"
  | "awaiting_user_action"
  | "messaging_app_opened"
  | "confirmed"
  | "delivered"
  | "failed"
  | "skipped_simulation"
  | "opted_out"
  | "cancelled";

export interface AlertDeliveryStats {
  total_recipients: number;
  delivered_count: number;
  failed_count: number;
  skipped_simulation_count: number;
  opted_out_count: number;
  simulated_count?: number;
  messaging_app_opened_count?: number;
  by_channel: Record<string, number>;
}

export interface AlertDeliveryAttempt {
  id: string;
  alert_id: string;
  recipient_user_id: string | null;
  recipient_contact: string;
  channel: string;
  status: AlertDeliveryStatus | string;
  provider: string;
  provider_message_id: string | null;
  error_code: string | null;
  error_detail: string | null;
  retry_count: number;
  dispatched_at: string;
  delivered_at: string | null;
}

export interface AlertDeliveriesData {
  stats: AlertDeliveryStats;
  attempts: AlertDeliveryAttempt[];
}

export interface AlertCreatePayload {
  supporting_incident_id?: string;
  title: string;
  message: string;
  severity: AlertSeverity;
  target_area_type?: string;
  center_latitude?: number;
  center_longitude?: number;
  radius_km?: number;
  target_zone?: string;
  channels?: string[];
  is_simulation?: boolean;
  reason: string;
}

export type SatelliteEvidenceCategory =
  | "surface_water_observation"
  | "persistent_surface_water"
  | "new_surface_water_observation"
  | "potential_flood_change"
  | "validated_flood_evidence"
  | "uncertain"
  | "baseline_unavailable"
  | "satellite_unavailable";

export interface SatelliteEvidenceMetadata {
  product_id?: string | null;
  mission?: string | null;
  sensor?: string | null;
  area_km2: number;
  evidence_category: SatelliteEvidenceCategory;
  baseline_status?: string | null;
  scl_status?: string | null;
  valid_coverage_percent?: number | null;
  confidence: string;
  observed_at?: string | null;
  limitations: string[];
  storage_sha256?: string | null;
  source: string;
}

export interface SatelliteExtentProperties {
  id: string;
  title: string;
  risk_level: RiskLevel;
  score: number;
  confidence: "low" | "medium" | "high";
  depth_estimate_cm?: number | null;
  source: string;
  provenance: string;
  assessed_at: string;
  freshness: "current" | "stale" | "unavailable";
  method_version: string;
  uncertainty_note: string;
  is_demo: boolean;
  satellite_evidence?: SatelliteEvidenceMetadata | null;
}

export interface SatelliteExtentFeature {
  type: "Feature";
  id: string;
  geometry: {
    type: "Polygon" | "MultiPolygon";
    coordinates: number[][][] | number[][][][];
  };
  properties: SatelliteExtentProperties;
}

export interface IncidentSatelliteContext {
  incident_id: string;
  latitude: number;
  longitude: number;
  satellite_status: "available" | "unavailable";
  water_detected: boolean;
  evidence_category: SatelliteEvidenceCategory;
  sensor?: string | null;
  mission?: string | null;
  observed_at?: string | null;
  area_km2?: number | null;
  confidence?: string | null;
  baseline_status?: string | null;
  scl_status?: string | null;
  valid_coverage_percent?: number | null;
  point_risk_score?: number | null;
  point_risk_level?: string | null;
  limitations: string[];
  disclaimer: string;
}

