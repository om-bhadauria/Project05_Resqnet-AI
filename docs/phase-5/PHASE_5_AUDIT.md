# PHASE 5 — AUDIT: HOSPITALS & MEDICAL INFRASTRUCTURE

Date: 2026-12-07
Repository: `E:\project\RESQNET-AI`
Baseline HEAD: `728c82c0852315d66199602d760eb4d0151fde0b`
Latest Alembic Revision: `20261206_0014` (`backend/migrations/versions/20261206_0014_safe_routing.py`)

---

## 1. Repository & Git Baseline Audit

- `git status --short` preserves all existing uncommitted Phases 2–4 changes, `dist-globe/*`, `.env.example`, and the 23 diagnostic untracked scripts/reports.
- `git diff --cached --name-only` is empty (zero staged files).
- `F:\RESQNET-DATA` was not touched, listed destructively, or modified.
- Production database and `.env` remain untouched.

---

## 2. Reusable Platform Infrastructure Discovered

| Layer | Existing Component | Reuse in Phase 5 |
|---|---|---|
| Backend DB & Core | `backend/app/core/models.py` (`Base`, `OrganizationModel`, `UserModel`, `RescueTaskModel`, `AuditEventModel`, `new_id`, `utc_now`) | Store canonical `medical_facilities`, `facility_capacity_observations`, nullable `rescue_tasks.destination_facility_id`, and `audit_events` |
| Geospatial & Bounding Boxes | `backend/app/core/geo.py` (`haversine_km`, `build_bounding_box_filter`, `validate_wgs84`) | Exact straight-line distance ranking (`km`) and corridor bounding-box queries |
| Security & Auth | `backend/app/api/dependencies.py` (`get_session`, `get_current_user`, `get_current_user_optional`, `require_roles`) & `backend/app/api/middleware.py` | Public vs org-scoped facility discovery, RBAC enforcement, rate limiting |
| Phase 4 Safe Routing | `backend/app/routing/schemas.py` (`DestinationType` already defines `"hospital"`) & `backend/app/routing/service.py` (`_resolve_endpoints`) | Resolve `destination_facility_id` safely into `RouteCalculateRequest` without inventing live route availability |
| Phase 3 Rescue Coordination | `backend/app/rescue_coordination/repository.py`, `schemas.py`, `backend/app/api/routes/rescue_tasks.py` | Add optional advisory `destination_facility_id` association on rescue tasks without auto-dispatch or task status mutation |
| Main Web Shell | `apps/main-web/src/lib/nav.ts` (disabled `"hospitals"` entry), `apps/main-web/src/RootApp.tsx` | Enable `/hospitals` workspace reusing `SharedMap` and existing auth/API client patterns |
| Shared Map | `packages/web-geospatial/src/components/SharedMap.tsx` | Add distinguishable verified vs unverified/pending medical facility overlay source/layers and click handler |
| Rescue Dashboard | `apps/rescue-dashboard/src/components/Intelligence.tsx` (`#intel-hospitals`), `KpiGrid.tsx`, `rescueState.ts` (`buildKpis`), `OperationsView.tsx` | Replace unavailable hospital disclosure cleanly with live verified/scoped facility data, route planning hook, and advisory task linking |
| Citizen Mobile | `apps/citizen-mobile/lib/**/*.dart` | Scan for `hospital|facility|medical|clinic|shelter` returned zero matches; Phase 5 changes stay focused on backend, shared contracts/maps, `main-web`, and `rescue-dashboard` |

---

## 3. Gaps Identified

1. **No canonical facility table or migration:** No SQLAlchemy model or Alembic table exists for hospitals, clinics, trauma centers, or medical facilities.
2. **No capacity observation ledger or freshness model:** No separate timestamped observation table tracks `total_beds`, `available_beds`, `icu_beds`, `available_icu_beds`, `emergency_department_status`, `ambulance_diversion_status`, or capacity verification vs staleness.
3. **No facility contract:** `shared/contracts/` does not yet define `facility.v1.json`.
4. **Routing accepts `"hospital"` string enum only:** `RouteCalculateRequest` has `destination_type="hospital"`, `incident_id`, `rescue_task_id`, `destination_team_id`, but lacks `destination_facility_id`.
5. **Rescue Tasks lack facility linkage:** `RescueTaskModel` lacks `destination_facility_id` for advisory medical destination tracking.
6. **Main Web & Rescue Dashboard placeholders:**
   - `apps/main-web/src/lib/nav.ts` leaves `"hospitals"` disabled (`path: ""`, placeholder notice).
   - `apps/rescue-dashboard/src/components/Intelligence.tsx` (`#intel-hospitals`) and `rescueState.ts` (`buildKpis` `id: "hospitals"`) display `"UNAVAILABLE"` / `"Not in current contract"`.

---

## 4. Safety, Security & Integrity Risks Checked

- **Zero vs Unknown Confusion:** Missing bed/ICU/ambulance counts must remain `null` / `"Unknown"` and MUST NEVER be stored or rendered as `0`. Never infer `available_beds` from `total_beds`.
- **Verification Conflation:** Facility verification (`unverified`, `pending_verification`, `verified`, `rejected`, `needs_reverification`) and capacity verification (`unverified`, `verified`, `stale`, `unavailable`) must be separate attributes, timestamps, and workflows.
- **Operational vs ED Status:** `operational_status` and `emergency_department_status` must remain distinct enums and editable independently.
- **Public Exposure / IDOR:** Unauthenticated and `citizen` callers must only view non-sensitive public/verified facilities (`verification_status == "verified"`, non-rejected) and verified capacity disclosures; internal notes, unverified submissions, and private contact details must remain org-scoped (`404` on cross-org IDOR).
- **Routing / Task Honesty:** Calculating a Safe Route (`Phase 4`, provider `disabled` by default) to a facility must NEVER reserve beds, notify the hospital, dispatch an ambulance, or alter rescue task status.
- **Audit Details Constraint:** `AuditEventModel.details` must coerce all values to `str` to satisfy `AuditEventResponse.details: dict[str, str]`.
- **Method Compatibility:** Existing CORS configuration (`main.py`) allows `GET`, `POST`, `PATCH`, `OPTIONS`, so all Phase 5 mutation endpoints will use `POST` and `PATCH`.

---

## 5. Migration & Implementation Plan

- Chain Alembic revision `20261206_0015` directly onto `down_revision = "20261206_0014"` in `backend/migrations/versions/20261206_0015_hospitals_medical.py`.
- Support both SQLite (`batch_alter_table` for `rescue_tasks.destination_facility_id`) and PostgreSQL cleanly, verified on disposable SQLite (`E:/resqnet-test-tmp/`).
- Preserve all prior Phase 2/4 behavior without tampering with unrelated Phase 2 tests (`test_flood_intelligence_phase2.py` pre-existing failure noted honestly).
