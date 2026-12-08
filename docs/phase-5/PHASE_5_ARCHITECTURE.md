# PHASE 5 — ARCHITECTURE: HOSPITALS & MEDICAL INFRASTRUCTURE

Date: 2026-12-07
Repository: `E:\project\RESQNET-AI`

---

## 1. High-Level Integration Inside the Modular Monolith

Phase 5 extends RESQNET-AI cleanly inside the existing modular monolith without creating parallel services, databases, or fabricated live integrations:

```
apps/main-web (/hospitals, /routes)
apps/rescue-dashboard (KPIs, Intelligence #intel-hospitals, OperationsView HospitalOperationsPanel)
packages/web-geospatial (SharedMap.tsx + buildFacilityFeatures)
        │
        ▼ HTTP/JSON (+ Bearer JWT for operator/verifier routes)
backend/app/api/routes/hospitals.py (/api/v1/hospitals/*)
backend/app/api/routes/rescue_tasks.py (PATCH /rescue-tasks/{id}/facility)
backend/app/api/routes/routing.py (POST /routing/calculate -> destination_facility_id)
        │
        ├──► backend/app/hospitals/ (Domain schemas, exceptions, HospitalRepository, seed)
        ├──► backend/app/rescue_coordination/ (Advisory destination_facility_id association)
        ├──► backend/app/routing/ (SafeRoutingService._resolve_endpoints hospital lookup)
        └──► backend/app/core/models.py (MedicalFacilityModel, FacilityCapacityObservationModel, RescueTaskModel)
```

---

## 2. Core Architectural Principles Enforced

1. **Facility Verification != Capacity Verification != Operational Status:**
   - `verification_status` tracks whether the facility record itself was checked by a `verifier` (`unverified`, `pending_verification`, `verified`, `rejected`, `needs_reverification`).
   - `capacity_verification_status` tracks whether a point-in-time capacity observation was verified (`unverified`, `verified`, `stale`, `unavailable`).
   - `operational_status` (`operational`, `limited`, `temporarily_unavailable`, `closed`, `unknown`) and `emergency_department_status` (`available`, `limited`, `diverting`, `unavailable`, `unknown`) update independently.
2. **Unknown (`null`) Is Never Coerced to Zero (`0`):**
   - Bed/ICU fields remain nullable (`int | None`) end-to-end across SQLAlchemy, FastAPI JSON, TypeScript, Main Web, and Rescue Dashboard (`"Unknown"` in UI vs explicit `"0"` when zero is genuinely reported).
   - Available bed counts are never inferred from total bed counts.
3. **Advisory Safe Routing & Task Association:**
   - Resolving `destination_facility_id` in Phase 4 `POST /routing/calculate` returns a hazard-assessed route classification to the facility (`destination_type="hospital"`) without reserving beds, contacting the hospital, or asserting road safety.
   - Linking `destination_facility_id` to a `RescueTaskModel` via `PATCH /rescue-tasks/{task_id}/facility` is strictly advisory: it never alters task status (`pending`/`assigned`/etc.) and never triggers automated unit/ambulance dispatch.
4. **Public Safety & IDOR Isolation:**
   - Unauthenticated and `citizen` callers see only `verified` facilities with internal dispatch notes and unverified capacity bed counts withheld.
   - All authenticated operational/verifier mutations and unverified reads enforce `organization_id` scoping returning `404 Not Found` across tenant boundaries.
