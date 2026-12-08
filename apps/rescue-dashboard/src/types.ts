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
  | "assigned"
  | "en_route"
  | "on_scene"
  | "busy"
  | "unavailable"
  | "offline";

export interface Team {
  id: string;
  name: string;
  capability: string;
  specialization?: string | null;
  capabilities?: string[];
  team_leader?: string | null;
  member_count?: number;
  contact_reference?: string | null;
  operating_area?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  availability: TeamAvailability;
  active_task_count?: number;
  is_demo: boolean;
  status_updated_at?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export type RescueTaskStatus =
  | "draft"
  | "pending"
  | "assigned"
  | "accepted"
  | "en_route"
  | "on_scene"
  | "in_progress"
  | "completed"
  | "cancelled"
  | "rejected";

export type RescueTaskPriority = "low" | "medium" | "high" | "critical";

export type RescueTaskOutcome =
  | "resolved_on_site"
  | "evacuated"
  | "stabilized"
  | "referred"
  | "false_alarm"
  | "unable_to_locate"
  | "other";

export interface RescueTask {
  id: string;
  incident_id: string;
  assigned_team_id: string | null;
  destination_facility_id?: string | null;
  destination_shelter_id?: string | null;
  title: string;
  description?: string | null;
  priority: string;
  priority_score?: number | null;
  priority_factors?: Record<string, unknown> | null;
  priority_override_reason?: string | null;
  priority_overridden_by?: string | null;
  status: RescueTaskStatus;
  completion_notes?: string | null;
  outcome?: string | null;
  rejection_reason?: string | null;
  version?: number;
  is_demo: boolean;
  accepted_at?: string | null;
  en_route_at?: string | null;
  on_scene_at?: string | null;
  completed_at?: string | null;
  cancelled_at?: string | null;
  rejected_at?: string | null;
  created_at: string;
  updated_at: string;
  notification_status?: string | null;
}

export interface RescueTeamCreatePayload {
  name: string;
  capability: string;
  specialization?: string | null;
  capabilities?: string[];
  team_leader?: string | null;
  member_count?: number;
  contact_reference?: string | null;
  operating_area?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  availability?: TeamAvailability;
  is_demo?: boolean;
  reason?: string;
}

export interface RescueTaskAssignmentRecord {
  id: string;
  rescue_task_id: string;
  previous_team_id: string | null;
  assigned_team_id: string;
  actor_user_id: string;
  reason: string;
  assigned_at: string;
}

export interface AdvisoryTeamMatch {
  team_id: string;
  team_name: string;
  capability: string;
  specialization?: string | null;
  availability: TeamAvailability;
  eligible_for_assignment: boolean;
  advisory_score: number;
  active_task_count: number;
  straight_line_distance_km: number | null;
  distance_basis: string;
  reasons: string[];
  missing_factors: string[];
  is_demo: boolean;
}

export interface AdvisoryMatchData {
  incident_id: string;
  incident_category: string;
  incident_risk: string;
  suggested_priority: RescueTaskPriority;
  suggested_priority_score: number;
  priority_factors: Record<string, unknown>;
  disclaimer: string;
  matches: AdvisoryTeamMatch[];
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
  verification_status: "unverified" | "corroborated" | "verified" | "resolved";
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

export interface RouteSegmentHit {
  hazard_id: string;
  hazard_type: string;
  category: string;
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
  category: string;
  risk_score: number;
  confidence: string;
  hazard_hits: RouteSegmentHit[];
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
  confidence_level: string;
  distance_km: number;
  duration_minutes: number | null;
  segments: EvaluatedRouteSegment[];
  confirmed_impact_segments: number;
  reported_obstruction_segments: number;
  predicted_flood_segments: number;
  nearby_unconfirmed_segments: number;
  insufficient_data_segments: number;
  clear_within_coverage_segments: number;
  avoidance_enforced: boolean;
  avoidance_warning: string | null;
  stale_sources: string[];
  trade_offs: string[];
}

export interface RouteCalculationData {
  assessment_id: string | null;
  rescue_task_id: string | null;
  method_version: string;
  calculated_at: string;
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
  source_freshness: Array<{
    source_id: string;
    source_name: string;
    record_count: number;
    freshness: string;
    provenance_note: string;
  }>;
  safety_disclaimer: string;
  advisory_only_notice: string;
}

export interface RouteAssessmentSummaryItem {
  id: string;
  rescue_task_id: string | null;
  origin_label: string | null;
  destination_label: string | null;
  destination_type: string;
  travel_mode: TravelMode;
  provider: string;
  overall_classification: RouteClassification;
  avoidance_requested: boolean;
  avoidance_enforced: boolean;
  is_demo: boolean;
  calculated_at: string;
}

export type FacilityType =
  | "hospital"
  | "clinic"
  | "trauma_center"
  | "field_hospital"
  | "medical_supply_hub"
  | "other";

export type FacilityOperationalStatus =
  | "operational"
  | "limited"
  | "temporarily_unavailable"
  | "closed"
  | "unknown";

export type EmergencyDepartmentStatus =
  | "available"
  | "limited"
  | "diverting"
  | "unavailable"
  | "unknown";

export type FacilityVerificationStatus =
  | "unverified"
  | "pending_verification"
  | "verified"
  | "rejected"
  | "needs_reverification";

export type CapacityVerificationStatus =
  | "unverified"
  | "verified"
  | "stale"
  | "unavailable";

export interface FacilityCapacityObservation {
  id: string;
  facility_id: string;
  total_beds: number | null;
  available_beds: number | null;
  icu_beds: number | null;
  available_icu_beds: number | null;
  ambulance_diversion_status: "accepting" | "limited" | "diverting" | "unknown";
  emergency_department_status: EmergencyDepartmentStatus;
  operational_status_snapshot: FacilityOperationalStatus;
  capacity_verification_status: CapacityVerificationStatus;
  freshness: "current" | "stale" | "unknown";
  is_stale: boolean;
  provenance_source: string | null;
  source_name: string | null;
  notes: string | null;
  observed_at: string | null;
  expires_at: string | null;
  verified_at: string | null;
  verification_notes: string | null;
  capacity_disclosure: string;
  is_demo: boolean;
}

export interface MedicalFacility {
  id: string;
  organization_id: string | null;
  name: string;
  facility_type: FacilityType;
  address_line: string | null;
  city: string | null;
  region_or_state: string | null;
  latitude: number;
  longitude: number;
  operational_status: FacilityOperationalStatus;
  emergency_department_status: EmergencyDepartmentStatus;
  services_capabilities: string[];
  public_contact: string | null;
  dispatch_contact_note: string | null;
  verification_status: FacilityVerificationStatus;
  provenance_source: string;
  source_name: string | null;
  verified_at: string | null;
  last_status_updated_at: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  straight_line_km: number | null;
  private_fields_redacted: boolean;
  disclaimer: string;
  capacity: FacilityCapacityObservation;
}

export type ShelterLocationKind = "shelter" | "safe_zone";

export type ShelterFacilityType =
  | "government_shelter"
  | "relief_camp"
  | "community_shelter"
  | "designated_school_building"
  | "temporary_evacuation_center"
  | "emergency_assembly_point"
  | "designated_safe_zone"
  | "other_approved_location";

export type ShelterOperationalStatus =
  | "operational"
  | "limited_capacity"
  | "temporarily_unavailable"
  | "closed"
  | "unknown";

export type ShelterVerificationStatus =
  | "unverified"
  | "pending_verification"
  | "verified"
  | "rejected"
  | "needs_reverification";

export type ShelterCapabilityState =
  | "available"
  | "unavailable"
  | "unknown"
  | "not_applicable";

export interface ShelterCapacityObservation {
  id: string;
  shelter_id: string;
  total_capacity: number | null;
  current_occupancy: number | null;
  available_capacity: number | null;
  operational_status_snapshot: ShelterOperationalStatus;
  capacity_verification_status: CapacityVerificationStatus;
  freshness: "current" | "stale" | "unknown";
  is_stale: boolean;
  provenance_source: string | null;
  source_name: string | null;
  notes: string | null;
  observed_at: string | null;
  expires_at: string | null;
  verified_at: string | null;
  verification_notes: string | null;
  capacity_disclosure: string;
  is_demo: boolean;
}

export interface ShelterFloodRiskSummary {
  assessment_id: string | null;
  area_key: string;
  status: "assessed" | "unassessed";
  risk_level: "low" | "moderate" | "high" | "critical" | "insufficient_data" | null;
  risk_score: number | null;
  confidence_score: number | null;
  confidence_level: "high" | "medium" | "low" | "insufficient" | null;
  freshness: "current" | "stale" | "unavailable" | "unknown";
  is_stale: boolean;
  assessed_at: string | null;
  method_version: string | null;
  missing_inputs: string[];
  physical_safety_verified: boolean;
  safety_limitation: string;
}

export interface ShelterRecord {
  id: string;
  organization_id: string | null;
  external_source_id: string | null;
  location_kind: ShelterLocationKind;
  facility_type: ShelterFacilityType;
  name: string;
  description: string | null;
  address_line: string | null;
  city: string | null;
  region_or_state: string | null;
  postal_code: string | null;
  country: string | null;
  latitude: number;
  longitude: number;
  public_contact: string | null;
  internal_operational_note: string | null;
  operational_status: ShelterOperationalStatus;
  verification_status: ShelterVerificationStatus;
  verification_notes: string | null;
  physical_safety_assessed: boolean;
  physical_safety_note: string | null;
  essential_capabilities: Record<string, ShelterCapabilityState>;
  provenance_source: string;
  source_name: string | null;
  source_reference: string | null;
  verified_at: string | null;
  last_status_updated_at: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  straight_line_km: number | null;
  private_fields_redacted: boolean;
  disclaimer: string;
  capacity: ShelterCapacityObservation;
  flood_risk_context: ShelterFloodRiskSummary;
}

export type ResourceCategory =
  | "food_rations"
  | "drinking_water"
  | "medicines"
  | "medical_equipment"
  | "first_aid_supplies"
  | "rescue_equipment"
  | "protective_equipment"
  | "communication_equipment"
  | "transportation_resources"
  | "power_lighting_equipment"
  | "sanitation_supplies"
  | "shelter_supplies"
  | "other_emergency_resources";

export type ResourceCriticality = "critical" | "high" | "medium" | "low";
export type StockVerificationStatus = "unverified" | "verified" | "stale" | "unavailable";

export interface ResourceCatalogItem {
  id: string;
  organization_id: string;
  sku_or_reference: string | null;
  name: string;
  category: ResourceCategory;
  description: string | null;
  unit_of_measurement: string;
  criticality: ResourceCriticality;
  storage_requirements: string | null;
  expiry_applicable: boolean;
  low_stock_threshold: number | null;
  provenance_source: string;
  source_name: string | null;
  source_reference: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  total_available_quantity: number | null;
  total_reserved_quantity: number;
  total_dispatched_quantity: number;
  total_delivered_quantity: number;
  total_damaged_quantity: number;
  total_expired_quantity: number;
  location_count: number;
  has_unknown_stock_locations: boolean;
}

export interface StorageLocation {
  id: string;
  organization_id: string;
  external_source_id: string | null;
  name: string;
  location_type: string;
  linked_facility_id: string | null;
  linked_shelter_id: string | null;
  city: string | null;
  region_or_state: string | null;
  latitude: number | null;
  longitude: number | null;
  operational_status: string;
  verification_status: string;
  verified_at: string | null;
  verification_notes: string | null;
  provenance_source: string;
  source_name: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  inventory_item_count: number;
}

export interface InventoryLot {
  id: string;
  organization_id: string;
  resource_id: string;
  resource_name: string;
  resource_category: ResourceCategory;
  unit_of_measurement: string;
  expiry_applicable: boolean;
  low_stock_threshold: number | null;
  storage_location_id: string;
  storage_location_name: string;
  storage_location_type: string;
  batch_lot_number: string | null;
  expiry_date: string | null;
  is_expired: boolean;
  is_expiring_soon: boolean;
  is_low_stock: boolean;
  total_recorded_quantity: number | null;
  available_quantity: number | null;
  reserved_quantity: number;
  dispatched_quantity: number;
  delivered_quantity: number;
  damaged_quantity: number;
  expired_quantity: number;
  verification_status: StockVerificationStatus;
  freshness: "current" | "stale" | "unknown";
  is_stale: boolean;
  observed_at: string | null;
  expires_observation_at: string | null;
  provenance_source: string;
  source_name: string | null;
  verified_at: string | null;
  verification_notes: string | null;
  version: number;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  stock_disclosure: string;
}

export interface ResourceRequestItemRecord {
  id: string;
  resource_id: string;
  resource_name: string;
  unit_of_measurement: string;
  requested_quantity: number;
  approved_quantity: number | null;
  allocated_quantity: number;
  dispatched_quantity: number;
  delivered_quantity: number;
  verified_delivered_quantity: number;
  shortage_quantity: number;
  notes: string | null;
}

export interface ResourceAllocationRecord {
  id: string;
  organization_id: string;
  request_id: string;
  request_item_id: string;
  inventory_item_id: string;
  resource_id: string;
  resource_name: string;
  storage_location_id: string;
  storage_location_name: string;
  allocated_quantity: number;
  dispatched_quantity: number;
  status: string;
  allocated_by_user_id: string;
  reason: string;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface ResourceDispatchRecord {
  id: string;
  organization_id: string;
  allocation_id: string;
  request_id: string;
  inventory_item_id: string;
  destination_kind: string;
  destination_storage_id: string | null;
  destination_facility_id: string | null;
  destination_shelter_id: string | null;
  destination_task_id: string | null;
  destination_label: string;
  dispatched_quantity: number;
  delivered_quantity: number | null;
  damaged_in_transit_quantity: number;
  shortage_quantity: number;
  status: "dispatched" | "in_transit" | "delivered" | "delivery_verified" | "cancelled" | "returned";
  transport_reference: string | null;
  dispatched_by_user_id: string;
  dispatched_at: string;
  in_transit_at: string | null;
  delivered_at: string | null;
  delivery_notes: string | null;
  delivery_verified_at: string | null;
  delivery_verification_notes: string | null;
  is_demo: boolean;
}

export interface ResourceRequestRecord {
  id: string;
  organization_id: string;
  origin_type: string;
  rescue_task_id: string | null;
  facility_id: string | null;
  shelter_id: string | null;
  rescue_team_id: string | null;
  priority: ResourceCriticality;
  justification: string;
  required_by_at: string | null;
  status: string;
  requested_by_user_id: string;
  reviewed_by_user_id: string | null;
  reviewed_at: string | null;
  review_reason: string | null;
  version: number;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  items: ResourceRequestItemRecord[];
  allocations: ResourceAllocationRecord[];
  dispatches: ResourceDispatchRecord[];
}

export interface StockMovementRecord {
  id: string;
  inventory_item_id: string;
  resource_id: string;
  storage_location_id: string;
  movement_type: string;
  quantity_delta: number | null;
  quantity_after_total: number | null;
  quantity_after_available: number | null;
  quantity_after_reserved: number;
  quantity_after_dispatched: number;
  quantity_after_delivered: number;
  quantity_after_damaged: number;
  quantity_after_expired: number;
  reference_entity_type: string | null;
  reference_entity_id: string | null;
  actor_user_id: string | null;
  reason: string;
  observed_at: string;
  is_demo: boolean;
  created_at: string;
}

export interface ResourceMonitoring {
  total_catalog_resources: number;
  total_storage_locations: number;
  verified_storage_locations: number;
  total_inventory_lots: number;
  unknown_stock_lots: number;
  low_stock_lots: number;
  out_of_stock_lots: number;
  stale_stock_lots: number;
  unverified_stock_lots: number;
  expiring_soon_lots: number;
  expired_lots: number;
  damaged_lots: number;
  open_requests: number;
  pending_dispatches: number;
  unverified_deliveries: number;
  flagged_items: InventoryLot[];
  notification_status_note: string;
  generated_at: string;
}
