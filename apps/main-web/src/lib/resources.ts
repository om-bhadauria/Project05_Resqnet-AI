/**
 * Pure Emergency Resources Management domain types, quantity formatters,
 * filters, RBAC capability checks, and validators.
 *
 * Unknown stock quantities remain null ("Unknown") and NEVER coerce to 0.
 * Allocated, dispatched, delivered, and delivery_verified stay strictly distinct.
 */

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

export type UnitOfMeasurement =
  | "pieces"
  | "boxes"
  | "kilograms"
  | "litres"
  | "packs"
  | "units"
  | "pallets"
  | "bottles"
  | "kits"
  | "sets"
  | "other";

export type ResourceCriticality = "critical" | "high" | "medium" | "low";

export type StorageLocationType =
  | "central_warehouse"
  | "regional_warehouse"
  | "hospital_storage"
  | "shelter_storage"
  | "relief_distribution_centre"
  | "temporary_emergency_storage"
  | "other_approved_storage";

export type StorageOperationalStatus =
  | "operational"
  | "limited_capacity"
  | "temporarily_unavailable"
  | "closed"
  | "unknown";

export type VerificationState =
  | "unverified"
  | "pending_verification"
  | "verified"
  | "rejected"
  | "needs_reverification";

export type StockVerificationStatus = "unverified" | "verified" | "stale" | "unavailable";

export interface ResourceCatalogRecord {
  id: string;
  organization_id: string;
  sku_or_reference: string | null;
  name: string;
  category: ResourceCategory;
  description: string | null;
  unit_of_measurement: UnitOfMeasurement;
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

export interface StorageLocationRecord {
  id: string;
  organization_id: string;
  external_source_id: string | null;
  name: string;
  location_type: StorageLocationType;
  linked_facility_id: string | null;
  linked_shelter_id: string | null;
  address_line: string | null;
  city: string | null;
  region_or_state: string | null;
  latitude: number | null;
  longitude: number | null;
  operational_status: StorageOperationalStatus;
  verification_status: VerificationState;
  verified_at: string | null;
  verification_notes: string | null;
  public_contact: string | null;
  internal_contact_note: string | null;
  provenance_source: string;
  source_name: string | null;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
  inventory_item_count: number;
}

export interface InventoryItemRecord {
  id: string;
  organization_id: string;
  resource_id: string;
  resource_name: string;
  resource_category: ResourceCategory;
  unit_of_measurement: UnitOfMeasurement;
  expiry_applicable: boolean;
  low_stock_threshold: number | null;
  storage_location_id: string;
  storage_location_name: string;
  storage_location_type: StorageLocationType;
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
  unit_of_measurement: UnitOfMeasurement;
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

export interface ResourceMonitoringSummary {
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
  flagged_items: InventoryItemRecord[];
  notification_status_note: string;
  generated_at: string;
}

export interface ResourceFilters {
  q: string;
  category: string;
  criticality: string;
  verificationFilter: "" | "verified" | "unverified" | "stale" | "unavailable";
  expiryFilter: "" | "expired" | "expiring_soon" | "low_stock" | "unknown_stock";
  demoScope: "all" | "operational_only" | "demo_only";
}

export const EMPTY_RESOURCE_FILTERS: ResourceFilters = {
  q: "",
  category: "",
  criticality: "",
  verificationFilter: "",
  expiryFilter: "",
  demoScope: "all",
};

export function formatResourceQuantity(
  value: number | null | undefined,
  unit?: string,
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Unknown";
  }
  return unit ? `${value} ${unit}` : String(value);
}

export function canViewOrgResources(role?: string | null): boolean {
  return (
    role === "verifier" ||
    role === "rescue_operator" ||
    role === "coordinator" ||
    role === "administrator"
  );
}

export function canOperateResources(role?: string | null): boolean {
  return (
    role === "rescue_operator" ||
    role === "coordinator" ||
    role === "administrator"
  );
}

export function canApproveOrAllocateResources(role?: string | null): boolean {
  return role === "coordinator" || role === "administrator";
}

export function canVerifyResources(role?: string | null): boolean {
  return role === "verifier";
}

export function filterInventoryItems(
  items: InventoryItemRecord[],
  filters: ResourceFilters,
): InventoryItemRecord[] {
  const needle = filters.q.trim().toLowerCase();
  return items.filter((item) => {
    if (filters.demoScope === "operational_only" && item.is_demo) return false;
    if (filters.demoScope === "demo_only" && !item.is_demo) return false;
    if (filters.category && item.resource_category !== filters.category) return false;
    if (
      filters.verificationFilter &&
      item.verification_status !== filters.verificationFilter
    ) {
      return false;
    }
    if (filters.expiryFilter === "expired" && !item.is_expired) return false;
    if (filters.expiryFilter === "expiring_soon" && !item.is_expiring_soon) return false;
    if (filters.expiryFilter === "low_stock" && !item.is_low_stock) return false;
    if (filters.expiryFilter === "unknown_stock" && item.available_quantity !== null) {
      return false;
    }
    if (needle) {
      const hay = [
        item.resource_name,
        item.resource_category,
        item.storage_location_name,
        item.batch_lot_number,
        item.stock_disclosure,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      if (!hay.includes(needle)) return false;
    }
    return true;
  });
}

export function validateStockObservationInputs(input: {
  totalRecordedQuantity: string;
  availableQuantity: string;
  damagedQuantity: string;
  expiredQuantity: string;
  expiryApplicable: boolean;
  expiryDate: string;
  reason: string;
}): {
  valid: boolean;
  error?: string;
  values?: {
    total_recorded_quantity: number | null;
    available_quantity: number | null;
    damaged_quantity: number;
    expired_quantity: number;
    expiry_date: string | null;
    reason: string;
  };
} {
  const reason = input.reason.trim();
  if (reason.length < 3) {
    return { valid: false, error: "Provide an audit reason (3+ characters)." };
  }

  const parseOptNum = (raw: string): { ok: boolean; val: number | null } => {
    const trimmed = raw.trim();
    if (!trimmed) return { ok: true, val: null };
    const n = Number(trimmed);
    if (!Number.isFinite(n) || n < 0) return { ok: false, val: null };
    return { ok: true, val: n };
  };

  const totalP = parseOptNum(input.totalRecordedQuantity);
  if (!totalP.ok) {
    return { valid: false, error: "Total recorded stock must be >= 0 or blank for Unknown." };
  }
  const availP = parseOptNum(input.availableQuantity);
  if (!availP.ok) {
    return { valid: false, error: "Available stock must be >= 0 or blank for Unknown." };
  }
  const dmgP = parseOptNum(input.damagedQuantity || "0");
  if (!dmgP.ok || dmgP.val === null) {
    return { valid: false, error: "Damaged quantity must be a finite number >= 0." };
  }
  const expP = parseOptNum(input.expiredQuantity || "0");
  if (!expP.ok || expP.val === null) {
    return { valid: false, error: "Expired quantity must be a finite number >= 0." };
  }
  if (
    totalP.val !== null &&
    availP.val !== null &&
    availP.val > totalP.val
  ) {
    return { valid: false, error: "Available stock cannot exceed total recorded stock." };
  }

  const trimmedExpiry = input.expiryDate.trim();
  if (trimmedExpiry && !input.expiryApplicable) {
    return {
      valid: false,
      error: "Expiry date cannot be assigned to resources where expiry is not applicable.",
    };
  }

  return {
    valid: true,
    values: {
      total_recorded_quantity: totalP.val,
      available_quantity: availP.val,
      damaged_quantity: dmgP.val,
      expired_quantity: expP.val,
      expiry_date: trimmedExpiry || null,
      reason,
    },
  };
}
