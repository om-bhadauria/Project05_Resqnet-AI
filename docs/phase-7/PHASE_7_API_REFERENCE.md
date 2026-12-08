# PHASE 7 — API REFERENCE

All endpoints are mounted under `/api/v1/resources` and require valid organization authentication (`401` if unauthenticated, `403` for citizens or insufficient role, `404` for cross-organization records).

## Catalog & Monitoring

| Method & Path | Required Roles | Notes |
| --- | --- | --- |
| `GET /api/v1/resources` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Filter by `category`, `criticality`, `q`, `is_demo`; paginated (`limit`, `offset`). |
| `POST /api/v1/resources` | `rescue_operator`, `coordinator`, `administrator` | Creates resource catalog entry (`201`); duplicate SKU returns `409`. |
| `GET /api/v1/resources/{resource_id}` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Resource details + org-aggregated stock totals and `has_unknown_stock_locations` flag. |
| `PATCH /api/v1/resources/{resource_id}` | `rescue_operator`, `coordinator`, `administrator` | Updates metadata/threshold with required `reason`. |
| `GET /api/v1/resources/monitoring` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Summarizes unknown, low-stock, zero-stock, stale, unverified, expiring/expired, damaged lots + `notification_status_note`. |
| `GET /api/v1/resources/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Organization-scoped resource domain `AuditEventModel` records. |

## Storage Locations

| Method & Path | Required Roles | Notes |
| --- | --- | --- |
| `GET /api/v1/resources/storage-locations` | Org operational roles | Filter by `location_type`, `operational_status`, `verification_status`, `is_demo`. |
| `POST /api/v1/resources/storage-locations` | Operator roles | Enforces paired WGS84 coordinates and validates linked hospital/shelter (`409` if rejected). |
| `PATCH /api/v1/resources/storage-locations/{location_id}/verification` | `verifier` only | Transitions location verification state (`verified`, `rejected`, etc.). |
| `PATCH /api/v1/resources/storage-locations/{location_id}/status` | Operator roles | Updates operational readiness; rejects already `rejected` locations (`409`). |

## Inventory Observations, Adjustments & Movements

| Method & Path | Required Roles | Notes |
| --- | --- | --- |
| `GET /api/v1/resources/inventory` | Org operational roles | Batch/lot listing with `freshness`, `is_stale`, `is_expired`, `is_expiring_soon`, `is_low_stock`, and `stock_disclosure`. |
| `POST /api/v1/resources/inventory/observations` | Operator roles | Records physical intake/count (`total_recorded_quantity`, `available_quantity`, optional `batch_lot_number`). Rejects `expiry_date` if `expiry_applicable=False` (`422`). |
| `PATCH /api/v1/resources/inventory/{item_id}/verification` | `verifier` only | Independently sets physical stock verification status. |
| `POST /api/v1/resources/inventory/{item_id}/adjustments` | `coordinator`, `administrator` | Supports `add_usable`, `remove_usable`, `mark_damaged`, `mark_expired` with optional `expected_version` (`409` on conflict or negative stock). |
| `GET /api/v1/resources/movements` | Org operational roles | Append-only ledger filtered by `inventory_item_id` or `resource_id`. |

## Requests, Approvals, Allocations & Dispatches

| Method & Path | Required Roles | Notes |
| --- | --- | --- |
| `GET /api/v1/resources/requests` | Org operational roles | Filter by `status`, `rescue_task_id`, `facility_id`, `shelter_id`, `is_demo`. |
| `GET /api/v1/resources/requests/{request_id}` | Org operational roles | Full request with items, allocations, and dispatches. |
| `POST /api/v1/resources/requests` | Operator roles | Supports `Idempotency-Key` header/body (`201` deduplicated); validates task/hospital/shelter/team FKs. |
| `PATCH /api/v1/resources/requests/{request_id}/task` | Operator roles | Associates request with a `RescueTaskModel` without modifying task status/priority/team. |
| `POST /api/v1/resources/requests/{request_id}/review` | `coordinator`, `administrator` | Transitions `submitted`/`under_review` to `approved`, `partially_approved`, `rejected`, etc. |
| `POST /api/v1/resources/requests/{request_id}/allocations` | `coordinator`, `administrator` | Atomic conditional stock reservation; supports `Idempotency-Key` and `expected_inventory_version` (`409` on race/shortage/expired). |
| `POST /api/v1/resources/allocations/{allocation_id}/release` | `coordinator`, `administrator` | Returns un-dispatched reservation from `reserved_quantity` back to `available_quantity`. |
| `POST /api/v1/resources/allocations/{allocation_id}/dispatch` | Operator roles | Moves stock from `reserved` -> `dispatched`, recording destination and transport reference. |
| `PATCH /api/v1/resources/dispatches/{dispatch_id}/in-transit` | Operator roles | Transitions `dispatched` -> `in_transit`. |
| `PATCH /api/v1/resources/dispatches/{dispatch_id}/deliver` | Operator roles | Records `delivered_quantity`, `damaged_in_transit_quantity`, and computed `shortage_quantity` (`status="delivered"`). |
| `PATCH /api/v1/resources/dispatches/{dispatch_id}/verify-delivery` | `verifier` only | Independently verifies receipt (`status="delivery_verified"`); blocked (`409`) prior to `delivered`. |
