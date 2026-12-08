# PHASE 7 — ARCHITECTURE

## Architectural Placement & Modular Monolith Boundaries

Phase 7 — Emergency Resources Management is implemented directly inside the RESQNET-AI modular monolith rather than as a disconnected microservice or standalone inventory database.

### Backend Domain Layer (`backend/app/resources/`)

- `__init__.py` — exports repository and exception symbols.
- `exceptions.py` — domain-specific errors mapped to structured JSON error envelopes in `backend/app/main.py`:
  - `ResourceNotFoundError`, `ResourceStorageNotFoundError`, `ResourceInventoryNotFoundError`, `ResourceRequestNotFoundError`, `ResourceAllocationNotFoundError`, `ResourceDispatchNotFoundError` (`404`)
  - `ResourceConflictError`, `ResourceWorkflowError` (`409`)
  - `ResourceValidationError` (`422`)
- `schemas.py` — strict Pydantic request/response contracts with `extra="forbid"`, `str_strip_whitespace=True`, finite bounds checking, WGS84 coordinate pairing validation, and explicit envelopes (`ResourceCatalogEnvelope`, `ResourceCatalogListEnvelope`, `StorageLocationEnvelope`, `StorageLocationListEnvelope`, `InventoryItemEnvelope`, `InventoryItemListEnvelope`, `StockMovementListEnvelope`, `ResourceRequestEnvelope`, `ResourceRequestListEnvelope`, `ResourceAllocationEnvelope`, `ResourceDispatchEnvelope`, `ResourceMonitoringEnvelope`).
- `repository.py` — `ResourceRepository`, encapsulating all organization-isolated persistence, optimistic locking (`version` conditional `UPDATE` predicates), immutable movement logging (`ResourceStockMovementModel`), monitoring aggregations, and audit recording (`AuditEventModel` via `app.incidents`).
- `seed.py` — deterministic, idempotently seeded demo resources (`seed_demo_resources`) invoked during demo data initialization in `backend/app/incidents/seed.py`.

### FastAPI Transport Layer (`backend/app/api/routes/resources.py`)

Mounted under `/api/v1/resources` in `backend/app/api/router.py` (`resources_router`). Uses existing `get_session` and `require_roles(...)` dependencies.

### Cross-Phase Integration Points

| Integrated Phase | Integration Mechanism | Safety Boundary Enforced |
| --- | --- | --- |
| Phase 1 / Core Auth & Audit | `OrganizationModel`, `UserModel`, `AuditEventModel`, `require_roles` | No unauthenticated endpoints; `citizen` blocked (`403`); repository-level `organization_id` filters prevent cross-org IDOR (`404`). |
| Phase 3 Rescue Coordination | `resource_requests.rescue_task_id` FK + `resource_dispatches.destination_task_id` FK | Linking a request to a rescue task (`PATCH /resources/requests/{id}/task`) never modifies task `status`, `priority`, or `assigned_team_id`; allocation never auto-dispatches teams; delivery never auto-closes tasks. |
| Phase 5 Hospitals & Medical | `resource_storage_locations.linked_facility_id` FK + request `facility_id` + dispatch `destination_facility_id` | Storage capability is explicit per depot; rejected facilities return `409`; no external hospital contact or patient data is accessed. |
| Phase 6 Shelters & Safe Zones | `resource_storage_locations.linked_shelter_id` FK + request `shelter_id` + dispatch `destination_shelter_id` | Safe zones only store or receive supplies when explicitly registered; rejected shelters return `409`; no public exposure of private stock. |

### Frontend Consumers

- **Main Dashboard (`apps/main-web`):** Route `#/resources`, guarded by org operational roles, exposing Resource Catalog, Storage Locations, Batch/Lot Inventory, Monitoring Indicators, Request/Allocation/Dispatch/Delivery chains, Movement Ledger, and Audit Log via `apps/main-web/src/lib/resources.ts`, `apps/main-web/src/data/useResources.ts`, and `apps/main-web/src/pages/ResourcesPage.tsx`.
- **Rescue Dashboard (`apps/rescue-dashboard`):** Integrated into `OperationsView` via `ResourceOperationsPanel.tsx`, displaying org stock, shortages, expiry, unknown stock, request submission, rescue task linking, coordinator approve/allocate controls, operator dispatch/deliver transitions, verifier delivery receipt confirmation, and recent ledger entries.
- **Citizen App (`apps/citizen-mobile`):** Intentionally excluded from internal supply quantities, warehouse coordinates/notes, and dispatch logistics.
