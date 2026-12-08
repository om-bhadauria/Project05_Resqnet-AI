# PHASE 7 — RBAC & SECURITY

## Role Separation Matrix

| Capability | Unauth | `citizen` | `rescue_operator` | `coordinator` | `administrator` | `verifier` |
| --- | --- | --- | --- | --- | --- | --- |
| View catalog, storage, inventory, requests, movements, monitoring, audit | 401 | 403 | Yes (org) | Yes (org) | Yes (org) | Yes (org) |
| Create/update resource catalog & storage locations; log stock observations | 401 | 403 | Yes | Yes | Yes | 403 |
| Verify storage locations, stock observations, or delivery receipts | 401 | 403 | 403 | 403 | 403 | Yes |
| Adjust inventory balances (`add_usable`, `remove_usable`, `mark_damaged`, `mark_expired`) | 401 | 403 | 403 | Yes | Yes | 403 |
| Create resource requests & link to rescue tasks | 401 | 403 | Yes | Yes | Yes | 403 |
| Review / approve / reject requests, allocate stock, release reservations | 401 | 403 | 403 | Yes | Yes | 403 |
| Dispatch allocations, mark in transit, record delivery confirmation | 401 | 403 | Yes | Yes | Yes | 403 |

## Organization Isolation & IDOR Protection

- All repository reads and mutations scope every query explicitly with `.where(Model.organization_id == actor.organization_id)`.
- Any cross-organization lookup (`resource_id`, `storage_location_id`, `inventory_item_id`, `request_id`, `allocation_id`, `dispatch_id`, linked `facility_id`, linked `shelter_id`, `rescue_task_id`, `rescue_team_id`, or `movements` filter) returns HTTP `404` (`Resource*NotFoundError`), preventing cross-tenant existence leakage.
- No operational resource endpoints are anonymous; citizens and public disaster endpoints receive zero internal warehouse addresses, contacts, stock quantities, or dispatch records.

## Safety & Input Validation Controls

- All request schemas forbid unknown JSON fields (`ConfigDict(extra="forbid")`), reject `NaN`/`Infinity`, enforce bounded lengths/quantities, require finite WGS84 coordinates in paired latitude/longitude combinations, and mandate a non-empty audit `reason` (`min_length=3`) on every write transition.
- Every creation, verification, adjustment, approval/rejection, task link, allocation, release, dispatch, delivery confirmation, and delivery verification writes both a `ResourceStockMovementModel` (when stock state changes) and an immutable `AuditEventModel` row.
