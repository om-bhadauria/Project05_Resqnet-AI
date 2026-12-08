# PHASE 7 — DATA MODEL & MIGRATION

## Shared Contract

Cross-client enumerations, invariants, role matrices, and schema contracts are defined in [resources.v1.json](file:///e:/project/RESQNET-AI/shared/contracts/resources.v1.json).

## Database Tables (`20261207_0017_emergency_resources.py`, revises `20261206_0016`)

### 1. `resources_catalog`
Canonical per-organization supply definitions.
- Keys & constraints: PK `id`, FK `organization_id -> organizations.id`, FK `created_by_user_id -> users.id`, unique `uq_resources_catalog_org_sku (organization_id, sku_or_reference)`.
- Attributes: `name`, `category` (13 categories), `description`, `unit_of_measurement` (`pieces`, `boxes`, `kilograms`, `litres`, `packs`, `units`, `pallets`, `bottles`, `kits`, `sets`, `other`), `criticality` (`critical`, `high`, `medium`, `low`), `storage_requirements`, `expiry_applicable` (boolean), `low_stock_threshold`, `provenance_source`, `source_name`, `source_reference`, `is_demo`, `created_at`, `updated_at`.

### 2. `resource_storage_locations`
Organization warehouses, depots, hospital pharmacies, shelter stores, and temporary staging locations.
- Keys & constraints: PK `id`, FKs `organization_id`, `linked_facility_id -> medical_facilities.id`, `linked_shelter_id -> shelters_safe_zones.id`, `created_by_user_id`, `verified_by_user_id`, unique `uq_res_storage_org_ext_id (organization_id, external_source_id)`.
- Attributes: `name`, `location_type`, `address_line`, `city`, `region_or_state`, `postal_code`, `country`, `latitude`, `longitude`, `operational_status`, `verification_status`, `verified_at`, `verification_notes`, `public_contact`, `internal_contact_note`, `provenance_source`, `source_name`, `source_reference`, `is_demo`, timestamps.

### 3. `resource_inventory_items`
Batch/lot-level stock state per `(organization_id, resource_id, storage_location_id, batch_lot_key)`.
- Keys & constraints: PK `id`, FKs to `organizations`, `resources_catalog`, `resource_storage_locations`, `users`, unique `uq_res_inv_org_res_loc_batch`.
- Quantity separation:
  - `total_recorded_quantity` (nullable float — `NULL` means Unknown)
  - `available_quantity` (nullable float — `NULL` means Unknown)
  - `reserved_quantity` (non-null float >= 0)
  - `dispatched_quantity` (non-null float >= 0)
  - `delivered_quantity` (non-null float >= 0)
  - `damaged_quantity` (non-null float >= 0)
  - `expired_quantity` (non-null float >= 0)
- Versioning & provenance: `version` integer (optimistic lock counter), `verification_status`, `observed_at`, `expires_observation_at`, `expiry_date`, `provenance_source`, `source_name`, `verified_by_user_id`, `verified_at`, `verification_notes`, `is_demo`.

### 4. `resource_stock_movements`
Append-only ledger recording every observation, manual adjustment, reservation, reservation release, dispatch, in-transit update, delivery confirmation, and delivery verification.
- Captures `movement_type`, `quantity_delta`, complete post-transition stock snapshots (`quantity_after_total`, `available`, `reserved`, `dispatched`, `delivered`, `damaged`, `expired`), `reference_entity_type`, `reference_entity_id`, `actor_user_id`, `reason`, `provenance_source`, `observed_at`, `is_demo`, `created_at`.

### 5. `resource_requests` & `resource_request_items`
- `resource_requests`: PK `id`, `organization_id`, unique `uq_res_req_org_idempotency (organization_id, idempotency_key)`, `origin_type`, optional FKs `rescue_task_id`, `facility_id`, `shelter_id`, `rescue_team_id`, `priority`, `justification`, `required_by_at`, `status` (`draft`, `submitted`, `under_review`, `approved`, `partially_approved`, `rejected`, `cancelled`, `fulfilled`, `closed`), `requested_by_user_id`, `reviewed_by_user_id`, `reviewed_at`, `review_reason`, `version`, `is_demo`.
- `resource_request_items`: FK `request_id`, `resource_id`, `requested_quantity`, `approved_quantity`, `allocated_quantity`, `dispatched_quantity`, `delivered_quantity`, `verified_delivered_quantity`, `shortage_quantity`, `notes`.

### 6. `resource_allocations` & `resource_dispatches`
- `resource_allocations`: links `request_id`, `request_item_id`, `inventory_item_id` with unique `uq_res_alloc_org_idempotency (organization_id, idempotency_key)`, `allocated_quantity`, `dispatched_quantity`, `status`, `allocated_by_user_id`, `reason`, `is_demo`.
- `resource_dispatches`: links `allocation_id`, `request_id`, `inventory_item_id`, explicit destination (`destination_kind`, `destination_storage_id`, `destination_facility_id`, `destination_shelter_id`, `destination_task_id`, `destination_label`), `dispatched_quantity`, `delivered_quantity`, `damaged_in_transit_quantity`, `shortage_quantity`, `status` (`dispatched`, `in_transit`, `delivered`, `delivery_verified`, `cancelled`, `returned`), `transport_reference`, per-stage actors & timestamps (`dispatched_by_user_id`/`dispatched_at`, `in_transit_at`, `delivered_by_user_id`/`delivered_at`, `delivery_verified_by_user_id`/`delivery_verified_at`).

## Alembic Migration Verification

Revision `20261207_0017` (`down_revision = "20261206_0016"`) is SQLite and PostgreSQL compatible, reversible (`drop_table` in reverse dependency order), and verified on disposable SQLite (`upgrade head -> downgrade 20261206_0016 -> upgrade head -> current == 20261207_0017 (head)`). No production migrations were executed.
