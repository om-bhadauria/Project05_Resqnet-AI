import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { hospitals } = ui;

function sampleFacility(overrides = {}) {
  return {
    id: "fac-1",
    organization_id: "org-1",
    external_source_id: null,
    name: "Central Trauma Hospital",
    facility_type: "trauma_center",
    address_line: "100 Main Road",
    city: "Bengaluru",
    region_or_state: "Karnataka",
    postal_code: null,
    country: "IN",
    latitude: 12.9765,
    longitude: 77.5993,
    operational_status: "operational",
    emergency_department_status: "available",
    services_capabilities: ["emergency", "trauma", "icu"],
    public_contact: "+91-000-000-0000",
    dispatch_contact_note: null,
    verification_status: "verified",
    verification_notes: null,
    provenance_source: "manual_operator_entry",
    source_name: "State Registry",
    source_reference: null,
    verified_at: "2026-12-07T06:00:00Z",
    last_status_updated_at: "2026-12-07T06:00:00Z",
    is_demo: false,
    created_at: "2026-12-07T05:00:00Z",
    updated_at: "2026-12-07T06:00:00Z",
    straight_line_km: 1.4,
    private_fields_redacted: false,
    disclaimer: "Sample disclaimer",
    capacity: {
      id: "obs-1",
      facility_id: "fac-1",
      total_beds: 100,
      available_beds: null,
      icu_beds: 12,
      available_icu_beds: 0,
      ambulance_diversion_status: "accepting",
      emergency_department_status: "available",
      operational_status_snapshot: "operational",
      capacity_verification_status: "verified",
      freshness: "current",
      is_stale: false,
      provenance_source: "manual_operator_entry",
      source_name: "Hospital Shift Desk",
      notes: null,
      observed_at: "2026-12-07T06:00:00Z",
      expires_at: null,
      verified_at: "2026-12-07T06:10:00Z",
      verification_notes: null,
      capacity_disclosure: "Unreported beds are null.",
      is_demo: false,
    },
    ...overrides,
  };
}

test("formatBedMetric keeps null strictly as Unknown and preserves explicit 0", () => {
  assert.equal(hospitals.formatBedMetric(null), "Unknown");
  assert.equal(hospitals.formatBedMetric(undefined), "Unknown");
  assert.equal(hospitals.formatBedMetric(0), "0");
  assert.equal(hospitals.formatBedMetric(14), "14");
  assert.equal(hospitals.formatBedFraction(null, 100), "Unknown / 100");
  assert.equal(hospitals.formatBedFraction(null, null), "Unknown");
  assert.equal(hospitals.formatBedFraction(0, 12), "0 / 12");
});

test("validateCapacityPayload keeps blank fields null and rejects inconsistent counts", () => {
  const blankOk = hospitals.validateCapacityPayload({
    totalBeds: "50",
    availableBeds: "",
    icuBeds: "",
    availableIcuBeds: "",
    reason: "Partial shift capacity check",
  });
  assert.equal(blankOk.valid, true);
  assert.deepEqual(blankOk.values, {
    total_beds: 50,
    available_beds: null,
    icu_beds: null,
    available_icu_beds: null,
    reason: "Partial shift capacity check",
  });

  const availExceedsTotal = hospitals.validateCapacityPayload({
    totalBeds: "20",
    availableBeds: "25",
    icuBeds: "",
    availableIcuBeds: "",
    reason: "Bad bed numbers",
  });
  assert.equal(availExceedsTotal.valid, false);
  assert.match(availExceedsTotal.error, /exceed total beds/i);

  const negativeRejected = hospitals.validateCapacityPayload({
    totalBeds: "-5",
    availableBeds: "",
    icuBeds: "",
    availableIcuBeds: "",
    reason: "Negative test",
  });
  assert.equal(negativeRejected.valid, false);
});

test("filterFacilities separates demo scope, capability, operational state, and verification state", () => {
  const items = [
    sampleFacility(),
    sampleFacility({
      id: "fac-demo",
      name: "Demo Clinic",
      facility_type: "clinic",
      operational_status: "limited",
      verification_status: "pending_verification",
      services_capabilities: ["triage"],
      is_demo: true,
    }),
  ];

  assert.equal(
    hospitals.filterFacilities(items, {
      ...hospitals.EMPTY_FACILITY_FILTERS,
      demoScope: "operational_only",
    }).length,
    1,
  );
  assert.equal(
    hospitals.filterFacilities(items, {
      ...hospitals.EMPTY_FACILITY_FILTERS,
      capability: "icu",
    })[0].id,
    "fac-1",
  );
  assert.equal(
    hospitals.filterFacilities(items, {
      ...hospitals.EMPTY_FACILITY_FILTERS,
      verificationStatus: "pending_verification",
    })[0].id,
    "fac-demo",
  );
});

test("validateFacilityCreatePayload checks WGS84 coordinates and reason", () => {
  assert.equal(
    hospitals.validateFacilityCreatePayload({
      name: "Field Post Alpha",
      latitude: "95",
      longitude: "77.5",
      reason: "Valid reason",
    }).valid,
    false,
  );
  const ok = hospitals.validateFacilityCreatePayload({
    name: "Field Post Alpha",
    latitude: "12.9716",
    longitude: "77.5946",
    reason: "Field unit survey entry",
  });
  assert.equal(ok.valid, true);
  assert.equal(ok.latitude, 12.9716);
  assert.equal(ok.longitude, 77.5946);
});

test("validateProximityInputs enforces paired finite WGS84 coordinates and positive radius", () => {
  assert.deepEqual(hospitals.validateProximityInputs("", "", ""), {
    valid: true,
    query: {},
  });
  assert.equal(
    hospitals.validateProximityInputs("12.97", "", "").valid,
    false,
  );
  assert.equal(
    hospitals.validateProximityInputs("95", "77.5", "").valid,
    false,
  );
  assert.equal(
    hospitals.validateProximityInputs("12.97", "77.59", "-5").valid,
    false,
  );
  const ok = hospitals.validateProximityInputs("12.9716", "77.5946", "10");
  assert.equal(ok.valid, true);
  assert.deepEqual(ok.query, { lat: 12.9716, lon: 77.5946, radiusKm: 10 });
});
