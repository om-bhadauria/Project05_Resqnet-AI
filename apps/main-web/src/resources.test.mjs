import assert from "node:assert/strict";
import test from "node:test";

import { loadTestModule } from "./test/harness.mjs";

const ui = await loadTestModule();
const { resources } = ui;

const SAMPLE_LOTS = [
  {
    id: "lot-1",
    organization_id: "org-1",
    resource_id: "res-water",
    resource_name: "Potable Water",
    resource_category: "drinking_water",
    unit_of_measurement: "litres",
    expiry_applicable: false,
    low_stock_threshold: 100,
    storage_location_id: "loc-1",
    storage_location_name: "North Depot",
    storage_location_type: "central_warehouse",
    batch_lot_number: "WTR-01",
    expiry_date: null,
    is_expired: false,
    is_expiring_soon: false,
    is_low_stock: false,
    total_recorded_quantity: 500,
    available_quantity: 420,
    reserved_quantity: 80,
    dispatched_quantity: 0,
    delivered_quantity: 0,
    damaged_quantity: 0,
    expired_quantity: 0,
    verification_status: "verified",
    freshness: "current",
    is_stale: false,
    observed_at: "2026-12-07T00:00:00Z",
    expires_observation_at: null,
    provenance_source: "official_registry_import",
    source_name: "Central Depot",
    verified_at: "2026-12-07T00:00:00Z",
    verification_notes: null,
    version: 1,
    is_demo: true,
    created_at: "2026-12-07T00:00:00Z",
    updated_at: "2026-12-07T00:00:00Z",
    stock_disclosure: "Verified potable water",
  },
  {
    id: "lot-2",
    organization_id: "org-1",
    resource_id: "res-med",
    resource_name: "First Aid Kit",
    resource_category: "first_aid_supplies",
    unit_of_measurement: "kits",
    expiry_applicable: true,
    low_stock_threshold: 25,
    storage_location_id: "loc-2",
    storage_location_name: "Hospital Store",
    storage_location_type: "hospital_storage",
    batch_lot_number: "MED-02",
    expiry_date: "2026-12-10T00:00:00Z",
    is_expired: false,
    is_expiring_soon: true,
    is_low_stock: true,
    total_recorded_quantity: 40,
    available_quantity: 0,
    reserved_quantity: 0,
    dispatched_quantity: 0,
    delivered_quantity: 0,
    damaged_quantity: 40,
    expired_quantity: 0,
    verification_status: "unverified",
    freshness: "stale",
    is_stale: true,
    observed_at: "2026-12-06T00:00:00Z",
    expires_observation_at: null,
    provenance_source: "manual_operator_entry",
    source_name: "Hospital Depot",
    verified_at: null,
    verification_notes: null,
    version: 1,
    is_demo: true,
    created_at: "2026-12-06T00:00:00Z",
    updated_at: "2026-12-06T00:00:00Z",
    stock_disclosure: "Damaged kits isolated",
  },
  {
    id: "lot-3",
    organization_id: "org-1",
    resource_id: "res-pump",
    resource_name: "Dewatering Pump",
    resource_category: "rescue_equipment",
    unit_of_measurement: "units",
    expiry_applicable: false,
    low_stock_threshold: 5,
    storage_location_id: "loc-1",
    storage_location_name: "North Depot",
    storage_location_type: "central_warehouse",
    batch_lot_number: "PMP-03",
    expiry_date: null,
    is_expired: false,
    is_expiring_soon: false,
    is_low_stock: false,
    total_recorded_quantity: null,
    available_quantity: null,
    reserved_quantity: 0,
    dispatched_quantity: 0,
    delivered_quantity: 0,
    damaged_quantity: 0,
    expired_quantity: 0,
    verification_status: "unavailable",
    freshness: "unknown",
    is_stale: false,
    observed_at: null,
    expires_observation_at: null,
    provenance_source: "manual_operator_entry",
    source_name: null,
    verified_at: null,
    verification_notes: null,
    version: 1,
    is_demo: true,
    created_at: "2026-12-07T00:00:00Z",
    updated_at: "2026-12-07T00:00:00Z",
    stock_disclosure: "Count pending",
  },
];

test("formatResourceQuantity keeps missing null values distinct from explicit zero", () => {
  assert.equal(resources.formatResourceQuantity(null, "units"), "Unknown");
  assert.equal(resources.formatResourceQuantity(undefined, "units"), "Unknown");
  assert.equal(resources.formatResourceQuantity(0, "units"), "0 units");
  assert.equal(resources.formatResourceQuantity(12, "litres"), "12 litres");
});

test("filterInventoryItems filters by category, verification status, expiring soon, unknown, and search", () => {
  assert.equal(
    resources.filterInventoryItems(SAMPLE_LOTS, {
      ...resources.EMPTY_RESOURCE_FILTERS,
      category: "first_aid_supplies",
    }).length,
    1,
  );
  assert.equal(
    resources.filterInventoryItems(SAMPLE_LOTS, {
      ...resources.EMPTY_RESOURCE_FILTERS,
      expiryFilter: "expiring_soon",
    }).map((item) => item.id).join(","),
    "lot-2",
  );
  assert.equal(
    resources.filterInventoryItems(SAMPLE_LOTS, {
      ...resources.EMPTY_RESOURCE_FILTERS,
      expiryFilter: "unknown_stock",
    }).map((item) => item.id).join(","),
    "lot-3",
  );
  assert.equal(
    resources.filterInventoryItems(SAMPLE_LOTS, {
      ...resources.EMPTY_RESOURCE_FILTERS,
      verificationFilter: "verified",
    }).map((item) => item.id).join(","),
    "lot-1",
  );
  assert.equal(
    resources.filterInventoryItems(SAMPLE_LOTS, {
      ...resources.EMPTY_RESOURCE_FILTERS,
      q: "pump",
    }).map((item) => item.id).join(","),
    "lot-3",
  );
});

test("validateStockObservationInputs rejects negative values, overflow, and expiry on non-expiring items", () => {
  const neg = resources.validateStockObservationInputs({
    totalRecordedQuantity: "-1",
    availableQuantity: "0",
    damagedQuantity: "0",
    expiredQuantity: "0",
    expiryApplicable: false,
    expiryDate: "",
    reason: "Cycle count",
  });
  assert.equal(neg.valid, false);

  const overflow = resources.validateStockObservationInputs({
    totalRecordedQuantity: "10",
    availableQuantity: "15",
    damagedQuantity: "0",
    expiredQuantity: "0",
    expiryApplicable: false,
    expiryDate: "",
    reason: "Cycle count",
  });
  assert.equal(overflow.valid, false);

  const badExpiry = resources.validateStockObservationInputs({
    totalRecordedQuantity: "10",
    availableQuantity: "10",
    damagedQuantity: "0",
    expiredQuantity: "0",
    expiryApplicable: false,
    expiryDate: "2026-12-20",
    reason: "Cycle count",
  });
  assert.equal(badExpiry.valid, false);

  const unknownValid = resources.validateStockObservationInputs({
    totalRecordedQuantity: "",
    availableQuantity: "",
    damagedQuantity: "0",
    expiredQuantity: "0",
    expiryApplicable: false,
    expiryDate: "",
    reason: "Cycle count pending confirmation",
  });
  assert.equal(unknownValid.valid, true);
  assert.equal(unknownValid.values?.available_quantity, null);
});

test("resource role helpers enforce strict RBAC boundaries", () => {
  assert.equal(resources.canViewOrgResources("citizen"), false);
  assert.equal(resources.canViewOrgResources("verifier"), true);
  assert.equal(resources.canOperateResources("verifier"), false);
  assert.equal(resources.canOperateResources("rescue_operator"), true);
  assert.equal(resources.canApproveOrAllocateResources("rescue_operator"), false);
  assert.equal(resources.canApproveOrAllocateResources("coordinator"), true);
  assert.equal(resources.canVerifyResources("coordinator"), false);
  assert.equal(resources.canVerifyResources("verifier"), true);
});
