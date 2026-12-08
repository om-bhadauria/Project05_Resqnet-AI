import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { shelters } = ui;

function sampleShelter(overrides = {}) {
  return {
    id: "sh-1",
    organization_id: "org-1",
    external_source_id: null,
    location_kind: "shelter",
    facility_type: "designated_school_building",
    name: "East Ward School Shelter",
    description: "Verified multi-classroom shelter",
    address_line: "12 Ridge Road",
    city: "Bengaluru",
    region_or_state: "Karnataka",
    postal_code: null,
    country: "IN",
    latitude: 12.978,
    longitude: 77.602,
    public_contact: "+91-000-000-1111",
    internal_operational_note: null,
    operational_status: "operational",
    verification_status: "verified",
    verification_notes: null,
    physical_safety_assessed: false,
    physical_safety_note: null,
    essential_capabilities: {
      drinking_water: "available",
      toilets: "available",
      electricity: "unknown",
      food_availability: "unknown",
      medical_support: "unavailable",
      first_aid: "available",
      communication_connectivity: "unknown",
      sleeping_arrangements: "available",
      child_friendly_facilities: "unknown",
      womens_facilities: "available",
      disability_accessibility: "available",
      wheelchair_accessibility: "available",
      special_needs_accommodation: "unknown",
      transportation_access: "available",
    },
    provenance_source: "manual_operator_entry",
    source_name: "Municipal Shelter Registry",
    source_reference: null,
    verified_at: "2026-12-07T06:00:00Z",
    last_status_updated_at: "2026-12-07T06:00:00Z",
    is_demo: false,
    created_at: "2026-12-07T05:00:00Z",
    updated_at: "2026-12-07T06:00:00Z",
    straight_line_km: 1.2,
    private_fields_redacted: false,
    disclaimer: "Modelled flood risk is contextual only.",
    capacity: {
      id: "cap-1",
      shelter_id: "sh-1",
      total_capacity: 200,
      current_occupancy: 40,
      available_capacity: 160,
      operational_status_snapshot: "operational",
      capacity_verification_status: "verified",
      freshness: "current",
      is_stale: false,
      provenance_source: "manual_operator_entry",
      source_name: "Warden Desk",
      notes: null,
      observed_at: "2026-12-07T06:00:00Z",
      expires_at: null,
      verified_at: "2026-12-07T06:05:00Z",
      verification_notes: null,
      capacity_disclosure: "Missing counts stay Unknown.",
      is_demo: false,
    },
    flood_risk_context: {
      assessment_id: "fa-1",
      area_key: "12.9780,77.6020",
      status: "assessed",
      risk_level: "low",
      risk_score: 0.18,
      confidence_score: 0.55,
      confidence_level: "medium",
      freshness: "recent",
      is_stale: false,
      assessed_at: "2026-12-07T05:50:00Z",
      method_version: "flood-v1",
      missing_inputs: [],
      physical_safety_verified: false,
      safety_limitation: "Low flood risk does NOT establish physical safety.",
    },
    ...overrides,
  };
}

test("formatCapacityValue preserves explicit 0 and renders null as Unknown", () => {
  assert.equal(shelters.formatCapacityValue(null), "Unknown");
  assert.equal(shelters.formatCapacityValue(undefined), "Unknown");
  assert.equal(shelters.formatCapacityValue(0), "0");
  assert.equal(shelters.formatCapacityValue(160), "160");
  const summary = shelters.formatCapacitySummary({
    total_capacity: 200,
    current_occupancy: null,
    available_capacity: 0,
  });
  assert.equal(summary, "Avail 0 · Occ Unknown / Total 200");
});

test("validateShelterCapacityPayload keeps blanks null and checks arithmetic invariants", () => {
  const partial = shelters.validateShelterCapacityPayload({
    totalCapacity: "120",
    currentOccupancy: "",
    availableCapacity: "",
    reason: "Partial check-in count",
  });
  assert.equal(partial.valid, true);
  assert.deepEqual(partial.values, {
    total_capacity: 120,
    current_occupancy: null,
    available_capacity: null,
    reason: "Partial check-in count",
  });

  const mismatch = shelters.validateShelterCapacityPayload({
    totalCapacity: "120",
    currentOccupancy: "30",
    availableCapacity: "80",
    reason: "Bad sum",
  });
  assert.equal(mismatch.valid, false);
  assert.match(mismatch.error, /total capacity minus current occupancy/i);

  const overflow = shelters.validateShelterCapacityPayload({
    totalCapacity: "100",
    currentOccupancy: "105",
    availableCapacity: "0",
    reason: "Overflow",
  });
  assert.equal(overflow.valid, false);
  assert.match(overflow.error, /cannot exceed total capacity/i);
});

test("validateShelterCreatePayload enforces location_kind vs safe_zone types and WGS84 bounds", () => {
  const mismatched = shelters.validateShelterCreatePayload({
    name: "Central Assembly Square",
    locationKind: "shelter",
    facilityType: "designated_safe_zone",
    latitude: "12.975",
    longitude: "77.601",
    reason: "Create test",
  });
  assert.equal(mismatched.valid, false);
  assert.match(mismatched.error, /location_kind='safe_zone'/);

  const ok = shelters.validateShelterCreatePayload({
    name: "Central Assembly Square",
    locationKind: "safe_zone",
    facilityType: "designated_safe_zone",
    latitude: "12.975",
    longitude: "77.601",
    reason: "Create test",
  });
  assert.equal(ok.valid, true);
});

test("filterShelters supports classification, services, accessibility, available capacity, flood risk, and demo scope", () => {
  const s1 = sampleShelter({ id: "s1", is_demo: false });
  const sz = sampleShelter({
    id: "sz1",
    name: "Highland Assembly Plaza",
    location_kind: "safe_zone",
    facility_type: "designated_safe_zone",
    is_demo: true,
    essential_capabilities: {
      ...s1.essential_capabilities,
      wheelchair_accessibility: "unavailable",
      drinking_water: "available",
    },
    capacity: {
      ...s1.capacity,
      available_capacity: null,
    },
    flood_risk_context: {
      ...s1.flood_risk_context,
      risk_level: "moderate",
    },
  });

  const list = [s1, sz];
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, locationKind: "safe_zone" }).length, 1);
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, accessibilityOnly: "wheelchair" }).length, 1);
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, availableCapacityOnly: true }).length, 1);
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, floodRiskLevel: "moderate" }).length, 1);
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, demoScope: "operational_only" }).length, 1);
  assert.equal(shelters.filterShelters(list, { ...shelters.EMPTY_SHELTER_FILTERS, essentialService: "drinking_water" }).length, 2);
});
