# RESQNET-AI — Phase 7 Repository Audit: Emergency Resources Management

**Date:** 2026-12-08  
**Repository:** `E:\project\RESQNET-AI`  
**Starting HEAD:** `728c82c0852315d66199602d760eb4d0151fde0b`  
**Verified Current Single Alembic Head:** `20261206_0016` (`backend/migrations/versions/20261206_0016_shelters_safe_zones.py`)

---

## 1. Initial Git & Safety Baseline

- `git rev-parse HEAD` confirmed at `728c82c0852315d66199602d760eb4d0151fde0b`.
- `git diff --cached --name-only` is empty (zero staged files).
- `git status --short` line count is `128`, preserving `.env.example`, `apps/main-web/dist-globe/*` (`index-Bu-9MFQH.js`), existing Phases 2–6 changes, and diagnostic untracked files.
- `F:\RESQNET-DATA`, `.env`, and production Supabase remain untouched.

---

## 2. Existing Architecture Audited

### Backend
- **Database Models (`backend/app/core/models.py`):** Existing tables cover `organizations`, `users`, `incidents`, `rescue_teams`, `rescue_tasks` (including nullable `destination_facility_id` and `destination_shelter_id` plus optimistic `version`), `audit_events`, `medical_facilities`, `facility_capacity_observations`, `shelters_safe_zones`, `shelter_capacity_observations`. No resource catalog, storage warehouse, inventory item, batch/expiry, stock movement ledger, request, allocation, or dispatch tables exist.
- **RBAC (`backend/app/api/dependencies.py`, `incidents/seed.py`):** Existing platform roles are `citizen`, `verifier`, `rescue_operator`, `coordinator`, and `administrator`. Separation of duties patterns are established in Phases 3, 5, and 6 (`verifier` vs coordination roles).
- **Integrations:** Phase 3 (`RescueRepository`) owns task lifecycle and advisory destination associations (`destination_facility_id`, `destination_shelter_id`); Phase 5 (`MedicalFacilityModel`) owns hospitals; Phase 6 (`ShelterSafeZoneModel`) owns shelters and safe zones. Neither assumes intrinsic storage capacity for inventory allocation without an explicit Phase 7 `ResourceStorageLocationModel`.

### Main Dashboard (`apps/main-web`)
- `apps/main-web/src/lib/nav.ts` line 247 retains the disabled placeholder slot `id: "resources"`, `label: "Emergency Resources"`, `path: ""`, with `"Emergency resource logistics are not implemented in this phase."`
- Shared design tokens, cards, filters, and data hooks (`AppDataContext`, `OperatorSessionContext`, `AppShell`) are immediately reusable.

### Rescue Dashboard (`apps/rescue-dashboard`)
- `OperationsView.tsx` renders task coordination, `SafeRoutingPanel`, `HospitalOperationsPanel`, `ShelterOperationsPanel`, and the audit timeline, but has no resource-request creation, task-request linking, allocation/dispatch progress view, or shortage visibility.

### Citizen Mobile (`apps/citizen-mobile`)
- Audited citizen workflows (`home_screen.dart`, `app_shell.dart`). Because emergency resource inventories, warehouse addresses, stock counts, and dispatch transfers constitute sensitive operational/logistical data and must not be exposed publicly, **no citizen-facing Flutter inventory exposure is appropriate** in Phase 7. Internal operational inventory and logistics remain restricted to authorized organization roles.

---

## 3. Gaps Identified & Phase 7 Requirements

1. **Domain & Migration:** Add migration `20261207_0017_emergency_resources.py` (chained cleanly from `20261206_0016`) adding `resources_catalog`, `resource_storage_locations`, `resource_inventory_items`, immutable `resource_stock_movements`, `resource_requests`, `resource_request_items`, `resource_allocations`, and `resource_dispatches`.
2. **Quantity & Expiry Semantics:** Enforce nullable `total_recorded_quantity` and `available_quantity` (`None` = `Unknown`, distinct from explicit `0`), negative-stock prevention, expiry dates disallowed when `expiry_applicable=False` or handled per batch lot, damaged/expired stock isolated from usable stock, and append-only immutable movement history.
3. **Strict Stage Separation:** Enforce distinct workflows across `Requested -> Approved -> Allocated -> Dispatched -> In Transit -> Delivered -> Delivery Verified`, with transactional concurrency checks (`version`), idempotency keys on request creation & allocation, and role-enforced boundaries (`coordinator`/`administrator` approval & allocation; `verifier` physical stock & delivery verification; `citizen`/public `401`/`403` blocked).
4. **Dashboards & Testing:** Enable `/resources` in Main Web, integrate `ResourceOperationsPanel` into Rescue Dashboard Operations (without mutating task status/priority or auto-dispatching teams), and add full backend, frontend, migration, and security test coverage.
