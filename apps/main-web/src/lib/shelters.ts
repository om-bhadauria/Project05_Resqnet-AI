/**
 * Pure Shelter & Designated Safe Zone view models, filters, and validators.
 *
 * Unknown capacity/occupancy remains null ("Unknown") and is NEVER coerced to 0.
 * Modelled flood risk is contextual only and NEVER implies physical safety.
 */

import type { ShelterMarkerOverlay } from "@resqnet/web-geospatial";
import { validateWgs84CoordinatePair } from "./safeRouting";
import { validateProximityInputs } from "./hospitals";

export type LocationKind = "shelter" | "safe_zone";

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

export type CapacityVerificationStatus =
  | "unverified"
  | "verified"
  | "stale"
  | "unavailable";

export type CapabilityState =
  | "available"
  | "unavailable"
  | "unknown"
  | "not_applicable";

export type ShelterProvenanceSource =
  | "official_registry_import"
  | "manual_operator_entry"
  | "partner_shelter_feed"
  | "seeded_demo";

export const ESSENTIAL_CAPABILITY_LABELS: Record<string, string> = {
  drinking_water: "Drinking water",
  toilets: "Toilets",
  electricity: "Electricity",
  food_availability: "Food availability",
  medical_support: "Medical support",
  first_aid: "First aid",
  communication_connectivity: "Communication connectivity",
  sleeping_arrangements: "Sleeping arrangements",
  child_friendly_facilities: "Child-friendly facilities",
  womens_facilities: "Women's facilities",
  disability_accessibility: "Disability accessibility",
  wheelchair_accessibility: "Wheelchair accessibility",
  special_needs_accommodation: "Special-needs accommodation",
  transportation_access: "Transportation access",
};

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
  provenance_source: ShelterProvenanceSource | null;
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
  risk_level: string | null;
  risk_score: number | null;
  confidence_score: number | null;
  confidence_level: string | null;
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
  location_kind: LocationKind;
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
  essential_capabilities: Record<string, CapabilityState>;
  provenance_source: ShelterProvenanceSource;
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

export interface ShelterFloodRiskDetail {
  shelter_id: string;
  shelter_name: string;
  location_kind: LocationKind;
  verification_status: ShelterVerificationStatus;
  operational_status: ShelterOperationalStatus;
  physical_safety_assessed: boolean;
  physical_safety_note: string | null;
  safety_distinction_notice: string;
  persisted_assessment: Record<string, unknown> | null;
  live_assessment: {
    risk_level: string;
    risk_score: number | null;
    confidence_level: string;
    confidence_score: number;
    freshness: string;
    calculated_at: string;
    method_version: string;
    missing_inputs: string[];
    limitations: string[];
    explanation: string;
  };
}

export interface ShelterSummary {
  total_locations: number;
  shelters_count: number;
  safe_zones_count: number;
  verified_locations: number;
  pending_or_unverified_locations: number;
  needs_reverification_locations: number;
  rejected_locations: number;
  operational_locations: number;
  limited_capacity_locations: number;
  unavailable_or_closed_locations: number;
  unknown_operational_locations: number;
  current_verified_capacity_locations: number;
  unknown_or_unverified_capacity_locations: number;
  wheelchair_accessible_locations: number;
  demo_locations: number;
  by_facility_type: Record<string, number>;
  generated_at: string;
  disclaimer: string;
}

export interface ShelterFilters {
  q: string;
  locationKind: string;
  facilityType: string;
  operationalStatus: string;
  verificationStatus: string;
  essentialService: string;
  accessibilityOnly: "all" | "wheelchair" | "disability";
  availableCapacityOnly: boolean;
  floodRiskLevel: string;
  demoScope: "all" | "operational_only" | "demo_only";
}

export const EMPTY_SHELTER_FILTERS: ShelterFilters = {
  q: "",
  locationKind: "",
  facilityType: "",
  operationalStatus: "",
  verificationStatus: "",
  essentialService: "",
  accessibilityOnly: "all",
  availableCapacityOnly: false,
  floodRiskLevel: "",
  demoScope: "all",
};

export function locationKindLabel(kind: LocationKind | string): string {
  return kind === "safe_zone" ? "Designated Safe Zone" : "Emergency Shelter";
}

export function shelterFacilityTypeLabel(kind: ShelterFacilityType | string): string {
  switch (kind) {
    case "government_shelter":
      return "Government Shelter";
    case "relief_camp":
      return "Relief Camp";
    case "community_shelter":
      return "Community Shelter";
    case "designated_school_building":
      return "School / Public Building";
    case "temporary_evacuation_center":
      return "Temporary Evacuation Center";
    case "emergency_assembly_point":
      return "Emergency Assembly Point";
    case "designated_safe_zone":
      return "Designated Safe Zone";
    default:
      return "Other Approved Location";
  }
}

export function shelterOperationalLabel(
  status: ShelterOperationalStatus | string,
): string {
  switch (status) {
    case "operational":
      return "Operational";
    case "limited_capacity":
      return "Limited Capacity";
    case "temporarily_unavailable":
      return "Temporarily Unavailable";
    case "closed":
      return "Closed";
    default:
      return "Status Unknown";
  }
}

export function shelterVerificationLabel(
  status: ShelterVerificationStatus | string,
): string {
  switch (status) {
    case "verified":
      return "Verified Location";
    case "pending_verification":
      return "Pending Verification";
    case "needs_reverification":
      return "Needs Re-verification";
    case "rejected":
      return "Rejected";
    default:
      return "Unverified";
  }
}

export function capabilityStateLabel(state: CapabilityState | string): string {
  switch (state) {
    case "available":
      return "Available";
    case "unavailable":
      return "Unavailable";
    case "not_applicable":
      return "Not Applicable";
    default:
      return "Unknown";
  }
}

export function formatCapacityValue(value: number | null): string {
  if (value === null || value === undefined) {
    return "Unknown";
  }
  return String(value);
}

export function formatCapacitySummary(cap: ShelterCapacityObservation): string {
  return `Avail ${formatCapacityValue(cap.available_capacity)} · Occ ${formatCapacityValue(cap.current_occupancy)} / Total ${formatCapacityValue(cap.total_capacity)}`;
}

export function shelterToMapOverlay(item: ShelterRecord): ShelterMarkerOverlay {
  return {
    shelterId: item.id,
    name: item.name,
    locationKind: item.location_kind,
    facilityType: item.facility_type,
    verificationStatus: item.verification_status,
    operationalStatus: item.operational_status,
    physicalSafetyAssessed: item.physical_safety_assessed,
    latitude: item.latitude,
    longitude: item.longitude,
    isDemo: item.is_demo,
  };
}

export function filterShelters(
  items: ShelterRecord[],
  filters: ShelterFilters,
): ShelterRecord[] {
  const qNeedle = filters.q.trim().toLowerCase();

  return items.filter((item) => {
    if (filters.demoScope === "operational_only" && item.is_demo) return false;
    if (filters.demoScope === "demo_only" && !item.is_demo) return false;
    if (filters.locationKind && item.location_kind !== filters.locationKind) {
      return false;
    }
    if (filters.facilityType && item.facility_type !== filters.facilityType) {
      return false;
    }
    if (
      filters.operationalStatus &&
      item.operational_status !== filters.operationalStatus
    ) {
      return false;
    }
    if (
      filters.verificationStatus &&
      item.verification_status !== filters.verificationStatus
    ) {
      return false;
    }
    if (
      filters.essentialService &&
      item.essential_capabilities?.[filters.essentialService] !== "available"
    ) {
      return false;
    }
    if (
      filters.accessibilityOnly === "wheelchair" &&
      item.essential_capabilities?.wheelchair_accessibility !== "available"
    ) {
      return false;
    }
    if (
      filters.accessibilityOnly === "disability" &&
      item.essential_capabilities?.disability_accessibility !== "available"
    ) {
      return false;
    }
    if (
      filters.availableCapacityOnly &&
      !(
        item.capacity.available_capacity !== null &&
        item.capacity.available_capacity > 0
      )
    ) {
      return false;
    }
    if (
      filters.floodRiskLevel &&
      item.flood_risk_context?.risk_level !== filters.floodRiskLevel
    ) {
      return false;
    }
    if (qNeedle) {
      const hay = [
        item.name,
        item.description,
        item.city,
        item.region_or_state,
        item.address_line,
        item.facility_type,
        item.location_kind,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!hay.includes(qNeedle)) return false;
    }
    return true;
  });
}

function parseOptionalWholeInt(raw: string): {
  valid: boolean;
  value: number | null;
  error?: string;
} {
  const trimmed = raw.trim();
  if (!trimmed) return { valid: true, value: null };
  if (!/^\d+$/.test(trimmed)) {
    return {
      valid: false,
      value: null,
      error: "Counts must be non-negative whole numbers or left blank for Unknown.",
    };
  }
  return { valid: true, value: Number.parseInt(trimmed, 10) };
}

export function validateShelterCapacityPayload(input: {
  totalCapacity: string;
  currentOccupancy: string;
  availableCapacity: string;
  reason: string;
}): {
  valid: boolean;
  error?: string;
  values?: {
    total_capacity: number | null;
    current_occupancy: number | null;
    available_capacity: number | null;
    reason: string;
  };
} {
  const reason = input.reason.trim();
  if (reason.length < 3) {
    return { valid: false, error: "Provide an audit reason (3+ characters)." };
  }
  const totalP = parseOptionalWholeInt(input.totalCapacity);
  if (!totalP.valid) return { valid: false, error: `Total capacity: ${totalP.error}` };
  const occP = parseOptionalWholeInt(input.currentOccupancy);
  if (!occP.valid) return { valid: false, error: `Current occupancy: ${occP.error}` };
  const availP = parseOptionalWholeInt(input.availableCapacity);
  if (!availP.valid) return { valid: false, error: `Available capacity: ${availP.error}` };

  if (
    totalP.value !== null &&
    occP.value !== null &&
    occP.value > totalP.value
  ) {
    return { valid: false, error: "Current occupancy cannot exceed total capacity." };
  }
  if (
    totalP.value !== null &&
    availP.value !== null &&
    availP.value > totalP.value
  ) {
    return { valid: false, error: "Available capacity cannot exceed total capacity." };
  }
  if (
    totalP.value !== null &&
    occP.value !== null &&
    availP.value !== null &&
    availP.value !== totalP.value - occP.value
  ) {
    return {
      valid: false,
      error: "Available capacity must equal total capacity minus current occupancy.",
    };
  }

  return {
    valid: true,
    values: {
      total_capacity: totalP.value,
      current_occupancy: occP.value,
      available_capacity: availP.value,
      reason,
    },
  };
}

export function validateShelterCreatePayload(input: {
  name: string;
  locationKind: LocationKind;
  facilityType: ShelterFacilityType;
  latitude: string;
  longitude: string;
  reason: string;
}): {
  valid: boolean;
  error?: string;
  latitude?: number;
  longitude?: number;
} {
  if (input.name.trim().length < 2) {
    return { valid: false, error: "Name must be at least 2 characters." };
  }
  if (
    input.locationKind === "shelter" &&
    (input.facilityType === "emergency_assembly_point" ||
      input.facilityType === "designated_safe_zone")
  ) {
    return {
      valid: false,
      error: "Safe-zone facility types must be registered with location_kind='safe_zone'.",
    };
  }
  const coords = validateWgs84CoordinatePair(input.latitude, input.longitude);
  if (!coords.valid) {
    return { valid: false, error: coords.error };
  }
  if (input.reason.trim().length < 3) {
    return { valid: false, error: "Provide an audit reason (3+ characters)." };
  }
  return { valid: true, latitude: coords.latitude, longitude: coords.longitude };
}

export const validateShelterProximityInputs = validateProximityInputs;
