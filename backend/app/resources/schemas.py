from __future__ import annotations

from datetime import datetime
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import PaginatedResponseMeta, ResponseMeta


ResourceCategory = Literal[
    "food_rations",
    "drinking_water",
    "medicines",
    "medical_equipment",
    "first_aid_supplies",
    "rescue_equipment",
    "protective_equipment",
    "communication_equipment",
    "transportation_resources",
    "power_lighting_equipment",
    "sanitation_supplies",
    "shelter_supplies",
    "other_emergency_resources",
]

UnitOfMeasurement = Literal[
    "pieces",
    "boxes",
    "kilograms",
    "litres",
    "packs",
    "units",
    "pallets",
    "bottles",
    "kits",
    "sets",
    "other",
]

ResourceCriticality = Literal["critical", "high", "medium", "low"]

StorageLocationType = Literal[
    "central_warehouse",
    "regional_warehouse",
    "hospital_storage",
    "shelter_storage",
    "relief_distribution_centre",
    "temporary_emergency_storage",
    "other_approved_storage",
]

StorageOperationalStatus = Literal[
    "operational",
    "limited_capacity",
    "temporarily_unavailable",
    "closed",
    "unknown",
]

VerificationState = Literal[
    "unverified",
    "pending_verification",
    "verified",
    "rejected",
    "needs_reverification",
]

StockVerificationStatus = Literal["unverified", "verified", "stale", "unavailable"]
StockFreshness = Literal["current", "stale", "unknown"]

ResourceProvenanceSource = Literal[
    "official_registry_import",
    "manual_operator_entry",
    "partner_inventory_feed",
    "seeded_demo",
]

RequestOriginType = Literal[
    "rescue_task",
    "hospital",
    "shelter",
    "safe_zone",
    "rescue_team",
    "coordination_centre",
    "other_approved",
]

RequestStatus = Literal[
    "draft",
    "submitted",
    "under_review",
    "approved",
    "partially_approved",
    "rejected",
    "cancelled",
    "fulfilled",
    "closed",
]

AllocationStatus = Literal[
    "allocated",
    "partially_dispatched",
    "dispatched",
    "cancelled",
    "returned",
]

DispatchDestinationKind = Literal[
    "warehouse",
    "hospital",
    "shelter",
    "safe_zone",
    "rescue_task",
    "distribution_centre",
    "other_approved",
]

DispatchStatus = Literal[
    "dispatched",
    "in_transit",
    "delivered",
    "delivery_verified",
    "cancelled",
    "returned",
]

MovementType = Literal[
    "observation",
    "adjustment_add",
    "adjustment_remove",
    "reserved",
    "reservation_released",
    "dispatched",
    "in_transit",
    "delivered",
    "delivery_verified",
    "damaged_marked",
    "expired_marked",
    "returned",
]


# ---------------------------------------------------------------------------
# Catalog Resources
# ---------------------------------------------------------------------------


class ResourceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    sku_or_reference: str | None = Field(default=None, max_length=120)
    name: str = Field(..., min_length=2, max_length=200)
    category: ResourceCategory
    description: str | None = Field(default=None, max_length=2000)
    unit_of_measurement: UnitOfMeasurement
    criticality: ResourceCriticality = "medium"
    storage_requirements: str | None = Field(default=None, max_length=240)
    expiry_applicable: bool = False
    low_stock_threshold: float | None = Field(default=None, ge=0.0, le=10_000_000.0)
    provenance_source: ResourceProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    is_demo: bool = False
    reason: str = Field(..., min_length=3, max_length=500)


class ResourceUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=200)
    category: ResourceCategory | None = None
    description: str | None = Field(default=None, max_length=2000)
    unit_of_measurement: UnitOfMeasurement | None = None
    criticality: ResourceCriticality | None = None
    storage_requirements: str | None = Field(default=None, max_length=240)
    expiry_applicable: bool | None = None
    low_stock_threshold: float | None = Field(default=None, ge=0.0, le=10_000_000.0)
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    reason: str = Field(..., min_length=3, max_length=500)


class ResourceCatalogResponse(BaseModel):
    id: str
    organization_id: str
    sku_or_reference: str | None = None
    name: str
    category: ResourceCategory
    description: str | None = None
    unit_of_measurement: UnitOfMeasurement
    criticality: ResourceCriticality
    storage_requirements: str | None = None
    expiry_applicable: bool
    low_stock_threshold: float | None = None
    provenance_source: ResourceProvenanceSource
    source_name: str | None = None
    source_reference: str | None = None
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    total_available_quantity: float | None = None
    total_reserved_quantity: float = 0.0
    total_dispatched_quantity: float = 0.0
    total_delivered_quantity: float = 0.0
    total_damaged_quantity: float = 0.0
    total_expired_quantity: float = 0.0
    location_count: int = 0
    has_unknown_stock_locations: bool = False


# ---------------------------------------------------------------------------
# Storage Locations
# ---------------------------------------------------------------------------


class StorageLocationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    external_source_id: str | None = Field(default=None, max_length=160)
    name: str = Field(..., min_length=2, max_length=200)
    location_type: StorageLocationType
    linked_facility_id: str | None = None
    linked_shelter_id: str | None = None
    address_line: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    region_or_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    operational_status: StorageOperationalStatus = "unknown"
    public_contact: str | None = Field(default=None, max_length=160)
    internal_contact_note: str | None = Field(default=None, max_length=500)
    provenance_source: ResourceProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    submit_for_verification: bool = True
    is_demo: bool = False
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_location(self) -> StorageLocationCreateRequest:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together, or both omitted when unknown.")
        if self.latitude is not None and self.longitude is not None:
            if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
                raise ValueError("Coordinates must be finite WGS84 decimals.")
        if self.linked_facility_id and self.linked_shelter_id:
            raise ValueError("Specify at most one linked facility or shelter per storage location.")
        return self


class StorageLocationVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_status: VerificationState
    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class StorageLocationStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    operational_status: StorageOperationalStatus
    reason: str = Field(..., min_length=3, max_length=500)


class StorageLocationResponse(BaseModel):
    id: str
    organization_id: str
    external_source_id: str | None = None
    name: str
    location_type: StorageLocationType
    linked_facility_id: str | None = None
    linked_shelter_id: str | None = None
    address_line: str | None = None
    city: str | None = None
    region_or_state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    operational_status: StorageOperationalStatus
    verification_status: VerificationState
    verified_at: datetime | None = None
    verification_notes: str | None = None
    public_contact: str | None = None
    internal_contact_note: str | None = None
    provenance_source: ResourceProvenanceSource
    source_name: str | None = None
    source_reference: str | None = None
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    inventory_item_count: int = 0


# ---------------------------------------------------------------------------
# Inventory Observations, Adjustments & Movements
# ---------------------------------------------------------------------------


class InventoryObservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    resource_id: str
    storage_location_id: str
    batch_lot_number: str | None = Field(default=None, max_length=100)
    expiry_date: datetime | None = None
    total_recorded_quantity: float | None = Field(default=None, ge=0.0, le=100_000_000.0)
    available_quantity: float | None = Field(default=None, ge=0.0, le=100_000_000.0)
    damaged_quantity: float = Field(default=0.0, ge=0.0, le=100_000_000.0)
    expired_quantity: float = Field(default=0.0, ge=0.0, le=100_000_000.0)
    observed_at: datetime | None = None
    expires_observation_at: datetime | None = None
    provenance_source: ResourceProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_quantities(self) -> InventoryObservationRequest:
        for val in (
            self.total_recorded_quantity,
            self.available_quantity,
            self.damaged_quantity,
            self.expired_quantity,
        ):
            if val is not None and not math.isfinite(val):
                raise ValueError("Quantities must be finite non-negative numbers.")
        if (
            self.total_recorded_quantity is not None
            and self.available_quantity is not None
            and self.available_quantity > self.total_recorded_quantity
        ):
            raise ValueError("available_quantity cannot exceed total_recorded_quantity.")
        if self.total_recorded_quantity is not None and self.available_quantity is None:
            usable = max(0.0, self.total_recorded_quantity - self.damaged_quantity - self.expired_quantity)
            self.available_quantity = usable
        return self


class InventoryVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_status: StockVerificationStatus
    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class InventoryAdjustmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    adjustment_type: Literal["add_usable", "remove_usable", "mark_damaged", "mark_expired"]
    quantity: float = Field(..., gt=0.0, le=100_000_000.0)
    expected_version: int | None = Field(default=None, ge=1)
    source_name: str | None = Field(default=None, max_length=160)
    reason: str = Field(..., min_length=3, max_length=500)


class InventoryItemResponse(BaseModel):
    id: str
    organization_id: str
    resource_id: str
    resource_name: str
    resource_category: ResourceCategory
    unit_of_measurement: UnitOfMeasurement
    expiry_applicable: bool
    low_stock_threshold: float | None = None
    storage_location_id: str
    storage_location_name: str
    storage_location_type: StorageLocationType
    batch_lot_number: str | None = None
    expiry_date: datetime | None = None
    is_expired: bool = False
    is_expiring_soon: bool = False
    is_low_stock: bool = False
    total_recorded_quantity: float | None = None
    available_quantity: float | None = None
    reserved_quantity: float = 0.0
    dispatched_quantity: float = 0.0
    delivered_quantity: float = 0.0
    damaged_quantity: float = 0.0
    expired_quantity: float = 0.0
    verification_status: StockVerificationStatus
    freshness: StockFreshness
    is_stale: bool
    observed_at: datetime | None = None
    expires_observation_at: datetime | None = None
    provenance_source: ResourceProvenanceSource
    source_name: str | None = None
    verified_at: datetime | None = None
    verification_notes: str | None = None
    version: int
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    stock_disclosure: str


class StockMovementResponse(BaseModel):
    id: str
    organization_id: str
    inventory_item_id: str
    resource_id: str
    storage_location_id: str
    movement_type: MovementType
    quantity_delta: float | None = None
    quantity_after_total: float | None = None
    quantity_after_available: float | None = None
    quantity_after_reserved: float
    quantity_after_dispatched: float
    quantity_after_delivered: float
    quantity_after_damaged: float
    quantity_after_expired: float
    reference_entity_type: str | None = None
    reference_entity_id: str | None = None
    actor_user_id: str | None = None
    reason: str
    provenance_source: ResourceProvenanceSource
    observed_at: datetime
    is_demo: bool
    created_at: datetime


# ---------------------------------------------------------------------------
# Resource Requests, Approvals, Allocations & Dispatches
# ---------------------------------------------------------------------------


class ResourceRequestItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    resource_id: str
    requested_quantity: float = Field(..., gt=0.0, le=100_000_000.0)
    notes: str | None = Field(default=None, max_length=500)


class ResourceRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin_type: RequestOriginType
    rescue_task_id: str | None = None
    facility_id: str | None = None
    shelter_id: str | None = None
    rescue_team_id: str | None = None
    priority: ResourceCriticality = "medium"
    justification: str = Field(..., min_length=3, max_length=2000)
    required_by_at: datetime | None = None
    submit_immediately: bool = True
    is_demo: bool = False
    idempotency_key: str | None = Field(default=None, max_length=128)
    items: list[ResourceRequestItemCreate] = Field(..., min_length=1, max_length=50)


class ResourceRequestStatusDecisionItem(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_item_id: str
    approved_quantity: float = Field(..., ge=0.0, le=100_000_000.0)


class ResourceRequestReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["under_review", "approved", "partially_approved", "rejected", "cancelled", "closed"]
    item_decisions: list[ResourceRequestStatusDecisionItem] = Field(default_factory=list)
    expected_version: int | None = Field(default=None, ge=1)
    reason: str = Field(..., min_length=3, max_length=500)


class ResourceRequestTaskLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    rescue_task_id: str | None = None
    expected_version: int | None = Field(default=None, ge=1)
    reason: str = Field(..., min_length=3, max_length=500)


class ResourceAllocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_item_id: str
    inventory_item_id: str
    quantity: float = Field(..., gt=0.0, le=100_000_000.0)
    expected_inventory_version: int | None = Field(default=None, ge=1)
    idempotency_key: str | None = Field(default=None, max_length=128)
    reason: str = Field(..., min_length=3, max_length=500)


class ResourceAllocationReleaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(..., min_length=3, max_length=500)


class ResourceDispatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    quantity: float = Field(..., gt=0.0, le=100_000_000.0)
    destination_kind: DispatchDestinationKind
    destination_storage_id: str | None = None
    destination_facility_id: str | None = None
    destination_shelter_id: str | None = None
    destination_task_id: str | None = None
    destination_label: str = Field(..., min_length=2, max_length=200)
    transport_reference: str | None = Field(default=None, max_length=160)
    reason: str = Field(..., min_length=3, max_length=500)


class DispatchDeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    delivered_quantity: float = Field(..., ge=0.0, le=100_000_000.0)
    damaged_in_transit_quantity: float = Field(default=0.0, ge=0.0, le=100_000_000.0)
    delivery_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class DispatchVerifyDeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class DispatchTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reason: str = Field(..., min_length=3, max_length=500)


class ResourceRequestItemResponse(BaseModel):
    id: str
    resource_id: str
    resource_name: str
    unit_of_measurement: UnitOfMeasurement
    requested_quantity: float
    approved_quantity: float | None = None
    allocated_quantity: float
    dispatched_quantity: float
    delivered_quantity: float
    verified_delivered_quantity: float
    shortage_quantity: float
    notes: str | None = None


class ResourceAllocationResponse(BaseModel):
    id: str
    organization_id: str
    request_id: str
    request_item_id: str
    inventory_item_id: str
    resource_id: str
    resource_name: str
    storage_location_id: str
    storage_location_name: str
    allocated_quantity: float
    dispatched_quantity: float
    status: AllocationStatus
    allocated_by_user_id: str
    reason: str
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class ResourceDispatchResponse(BaseModel):
    id: str
    organization_id: str
    allocation_id: str
    request_id: str
    inventory_item_id: str
    destination_kind: DispatchDestinationKind
    destination_storage_id: str | None = None
    destination_facility_id: str | None = None
    destination_shelter_id: str | None = None
    destination_task_id: str | None = None
    destination_label: str
    dispatched_quantity: float
    delivered_quantity: float | None = None
    damaged_in_transit_quantity: float
    shortage_quantity: float
    status: DispatchStatus
    transport_reference: str | None = None
    dispatched_by_user_id: str
    dispatched_at: datetime
    in_transit_at: datetime | None = None
    delivered_by_user_id: str | None = None
    delivered_at: datetime | None = None
    delivery_notes: str | None = None
    delivery_verified_by_user_id: str | None = None
    delivery_verified_at: datetime | None = None
    delivery_verification_notes: str | None = None
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class ResourceRequestResponse(BaseModel):
    id: str
    organization_id: str
    origin_type: RequestOriginType
    rescue_task_id: str | None = None
    facility_id: str | None = None
    shelter_id: str | None = None
    rescue_team_id: str | None = None
    priority: ResourceCriticality
    justification: str
    required_by_at: datetime | None = None
    status: RequestStatus
    requested_by_user_id: str
    reviewed_by_user_id: str | None = None
    reviewed_at: datetime | None = None
    review_reason: str | None = None
    version: int
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    items: list[ResourceRequestItemResponse]
    allocations: list[ResourceAllocationResponse] = Field(default_factory=list)
    dispatches: list[ResourceDispatchResponse] = Field(default_factory=list)


class ResourceMonitoringSummary(BaseModel):
    total_catalog_resources: int
    total_storage_locations: int
    verified_storage_locations: int
    total_inventory_lots: int
    unknown_stock_lots: int
    low_stock_lots: int
    out_of_stock_lots: int
    stale_stock_lots: int
    unverified_stock_lots: int
    expiring_soon_lots: int
    expired_lots: int
    damaged_lots: int
    open_requests: int
    pending_dispatches: int
    unverified_deliveries: int
    flagged_items: list[InventoryItemResponse] = Field(default_factory=list)
    notification_status_note: str
    generated_at: datetime


# ---------------------------------------------------------------------------
# Response Envelopes
# ---------------------------------------------------------------------------


class ResourceCatalogEnvelope(BaseModel):
    data: ResourceCatalogResponse
    meta: ResponseMeta


class ResourceCatalogListEnvelope(BaseModel):
    data: list[ResourceCatalogResponse]
    meta: PaginatedResponseMeta


class StorageLocationEnvelope(BaseModel):
    data: StorageLocationResponse
    meta: ResponseMeta


class StorageLocationListEnvelope(BaseModel):
    data: list[StorageLocationResponse]
    meta: PaginatedResponseMeta


class InventoryItemEnvelope(BaseModel):
    data: InventoryItemResponse
    meta: ResponseMeta


class InventoryItemListEnvelope(BaseModel):
    data: list[InventoryItemResponse]
    meta: PaginatedResponseMeta


class StockMovementListEnvelope(BaseModel):
    data: list[StockMovementResponse]
    meta: PaginatedResponseMeta


class ResourceRequestEnvelope(BaseModel):
    data: ResourceRequestResponse
    meta: ResponseMeta


class ResourceRequestListEnvelope(BaseModel):
    data: list[ResourceRequestResponse]
    meta: PaginatedResponseMeta


class ResourceAllocationEnvelope(BaseModel):
    data: ResourceAllocationResponse
    meta: ResponseMeta


class ResourceDispatchEnvelope(BaseModel):
    data: ResourceDispatchResponse
    meta: ResponseMeta


class ResourceMonitoringEnvelope(BaseModel):
    data: ResourceMonitoringSummary
    meta: ResponseMeta
