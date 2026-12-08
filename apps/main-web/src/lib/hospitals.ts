/**
 * Pure medical facility, capacity observation, and form-validation helpers.
 * Strictly preserves unknown (null) capacity separately from zero (0), and
 * keeps facility verification distinct from capacity verification.
 */

import type { FacilityMarkerOverlay } from "@resqnet/web-geospatial";
import { validateWgs84CoordinatePair } from "./safeRouting";

export type FacilityType =
  | "hospital"
  | "clinic"
  | "trauma_center"
  | "field_hospital"
  | "medical_supply_hub"
  | "other";

export type OperationalStatus =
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

export type CapacityFreshness = "current" | "stale" | "unknown";

export type AmbulanceDiversionStatus =
  | "accepting"
  | "limited"
  | "diverting"
  | "unknown";

export type FacilityProvenanceSource =
  | "official_registry_import"
  | "manual_operator_entry"
  | "partner_facility_feed"
  | "seeded_demo";

export interface CapacityObservation {
  id: string;
  facility_id: string;
  total_beds: number | null;
  available_beds: number | null;
  icu_beds: number | null;
  available_icu_beds: number | null;
  ambulance_diversion_status: AmbulanceDiversionStatus;
  emergency_department_status: EmergencyDepartmentStatus;
  operational_status_snapshot: OperationalStatus;
  capacity_verification_status: CapacityVerificationStatus;
  freshness: CapacityFreshness;
  is_stale: boolean;
  provenance_source: FacilityProvenanceSource | null;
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
  external_source_id: string | null;
  name: string;
  facility_type: FacilityType;
  address_line: string | null;
  city: string | null;
  region_or_state: string | null;
  postal_code: string | null;
  country: string | null;
  latitude: number;
  longitude: number;
  operational_status: OperationalStatus;
  emergency_department_status: EmergencyDepartmentStatus;
  services_capabilities: string[];
  public_contact: string | null;
  dispatch_contact_note: string | null;
  verification_status: FacilityVerificationStatus;
  verification_notes: string | null;
  provenance_source: FacilityProvenanceSource;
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
  capacity: CapacityObservation;
}

export interface FacilitySummary {
  total_facilities: number;
  verified_facilities: number;
  pending_or_unverified_facilities: number;
  needs_reverification_facilities: number;
  rejected_facilities: number;
  operational_facilities: number;
  limited_facilities: number;
  unavailable_or_closed_facilities: number;
  unknown_operational_facilities: number;
  current_verified_capacity_facilities: number;
  unknown_or_unverified_capacity_facilities: number;
  demo_facilities: number;
  by_facility_type: Record<string, number>;
  generated_at: string;
  disclaimer: string;
}

export interface FacilityFilters {
  q: string;
  facilityType: string;
  operationalStatus: string;
  verificationStatus: string;
  capability: string;
  demoScope: "all" | "operational_only" | "demo_only";
}

export const EMPTY_FACILITY_FILTERS: FacilityFilters = {
  q: "",
  facilityType: "",
  operationalStatus: "",
  verificationStatus: "",
  capability: "",
  demoScope: "all",
};

export function facilityTypeLabel(kind: FacilityType | string): string {
  switch (kind) {
    case "hospital":
      return "Hospital";
    case "clinic":
      return "Clinic";
    case "trauma_center":
      return "Trauma Center";
    case "field_hospital":
      return "Field Hospital";
    case "medical_supply_hub":
      return "Medical Supply Hub";
    default:
      return "Other Facility";
  }
}

export function operationalStatusLabel(status: OperationalStatus | string): string {
  switch (status) {
    case "operational":
      return "Operational";
    case "limited":
      return "Limited";
    case "temporarily_unavailable":
      return "Temporarily Unavailable";
    case "closed":
      return "Closed";
    default:
      return "Unknown Status";
  }
}

export function edStatusLabel(status: EmergencyDepartmentStatus | string): string {
  switch (status) {
    case "available":
      return "ED Accepting";
    case "limited":
      return "ED Limited";
    case "diverting":
      return "ED Diverting";
    case "unavailable":
      return "ED Unavailable";
    default:
      return "ED Status Unknown";
  }
}

export function facilityVerificationLabel(
  status: FacilityVerificationStatus | string,
): string {
  switch (status) {
    case "verified":
      return "Verified Facility";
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

export function capacityVerificationLabel(
  status: CapacityVerificationStatus | string,
): string {
  switch (status) {
    case "verified":
      return "Verified Capacity";
    case "stale":
      return "Stale Capacity";
    case "unavailable":
      return "Capacity Unavailable";
    default:
      return "Unverified Capacity";
  }
}

export function formatBedMetric(value: number | null): string {
  if (value === null || value === undefined) {
    return "Unknown";
  }
  return String(value);
}

export function formatBedFraction(
  available: number | null,
  total: number | null,
): string {
  if (available === null && total === null) {
    return "Unknown";
  }
  return `${formatBedMetric(available)} / ${formatBedMetric(total)}`;
}

export function facilityToMapOverlay(item: MedicalFacility): FacilityMarkerOverlay {
  return {
    facilityId: item.id,
    name: item.name,
    facilityType: item.facility_type,
    verificationStatus: item.verification_status,
    operationalStatus: item.operational_status,
    emergencyDepartmentStatus: item.emergency_department_status,
    latitude: item.latitude,
    longitude: item.longitude,
    isDemo: item.is_demo,
  };
}

export function filterFacilities(
  items: MedicalFacility[],
  filters: FacilityFilters,
): MedicalFacility[] {
  const qNeedle = filters.q.trim().toLowerCase();
  const capNeedle = filters.capability.trim().toLowerCase();

  return items.filter((item) => {
    if (filters.demoScope === "operational_only" && item.is_demo) return false;
    if (filters.demoScope === "demo_only" && !item.is_demo) return false;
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
      capNeedle &&
      !item.services_capabilities.some((cap) =>
        cap.toLowerCase().includes(capNeedle),
      )
    ) {
      return false;
    }
    if (qNeedle) {
      const haystack = [
        item.name,
        item.city,
        item.region_or_state,
        item.address_line,
        item.facility_type,
        ...item.services_capabilities,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!haystack.includes(qNeedle)) return false;
    }
    return true;
  });
}

export function parseOptionalBedInput(raw: string): {
  valid: boolean;
  value: number | null;
  error?: string;
} {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { valid: true, value: null };
  }
  if (!/^\d+$/.test(trimmed)) {
    return {
      valid: false,
      value: null,
      error: "Bed counts must be non-negative whole integers or left blank for unknown.",
    };
  }
  return { valid: true, value: Number.parseInt(trimmed, 10) };
}

export function validateCapacityPayload(input: {
  totalBeds: string;
  availableBeds: string;
  icuBeds: string;
  availableIcuBeds: string;
  reason: string;
}): {
  valid: boolean;
  error?: string;
  values?: {
    total_beds: number | null;
    available_beds: number | null;
    icu_beds: number | null;
    available_icu_beds: number | null;
    reason: string;
  };
} {
  const reason = input.reason.trim();
  if (reason.length < 3) {
    return { valid: false, error: "Provide a brief audit reason (3+ characters)." };
  }
  const totalParsed = parseOptionalBedInput(input.totalBeds);
  if (!totalParsed.valid) return { valid: false, error: `Total beds: ${totalParsed.error}` };
  const availParsed = parseOptionalBedInput(input.availableBeds);
  if (!availParsed.valid) return { valid: false, error: `Available beds: ${availParsed.error}` };
  const icuParsed = parseOptionalBedInput(input.icuBeds);
  if (!icuParsed.valid) return { valid: false, error: `ICU beds: ${icuParsed.error}` };
  const availIcuParsed = parseOptionalBedInput(input.availableIcuBeds);
  if (!availIcuParsed.valid) {
    return { valid: false, error: `Available ICU beds: ${availIcuParsed.error}` };
  }
  if (
    totalParsed.value !== null &&
    availParsed.value !== null &&
    availParsed.value > totalParsed.value
  ) {
    return { valid: false, error: "Available beds cannot exceed total beds." };
  }
  if (
    icuParsed.value !== null &&
    availIcuParsed.value !== null &&
    availIcuParsed.value > icuParsed.value
  ) {
    return { valid: false, error: "Available ICU beds cannot exceed total ICU beds." };
  }
  if (
    totalParsed.value !== null &&
    icuParsed.value !== null &&
    icuParsed.value > totalParsed.value
  ) {
    return { valid: false, error: "ICU beds cannot exceed total beds." };
  }

  return {
    valid: true,
    values: {
      total_beds: totalParsed.value,
      available_beds: availParsed.value,
      icu_beds: icuParsed.value,
      available_icu_beds: availIcuParsed.value,
      reason,
    },
  };
}

export function validateFacilityCreatePayload(input: {
  name: string;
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
    return { valid: false, error: "Facility name must be at least 2 characters." };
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

export function validateProximityInputs(
  latRaw: string,
  lonRaw: string,
  radiusRaw: string,
): {
  valid: boolean;
  error?: string;
  query: { lat?: number; lon?: number; radiusKm?: number };
} {
  const latTrim = latRaw.trim();
  const lonTrim = lonRaw.trim();
  const radTrim = radiusRaw.trim();

  if (!latTrim && !lonTrim && !radTrim) {
    return { valid: true, query: {} };
  }
  if (!latTrim || !lonTrim) {
    return {
      valid: false,
      error: "Provide both reference latitude and longitude for proximity ranking.",
      query: {},
    };
  }
  const coords = validateWgs84CoordinatePair(latTrim, lonTrim);
  if (!coords.valid) {
    return { valid: false, error: coords.error, query: {} };
  }
  let radiusKm: number | undefined;
  if (radTrim) {
    const rad = Number(radTrim);
    if (!Number.isFinite(rad) || rad <= 0 || rad > 20000) {
      return {
        valid: false,
        error: "Radius km must be a finite number between 0 and 20000.",
        query: {},
      };
    }
    radiusKm = rad;
  }
  return {
    valid: true,
    query: { lat: coords.latitude, lon: coords.longitude, radiusKm },
  };
}
