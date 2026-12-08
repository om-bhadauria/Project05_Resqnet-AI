# PHASE 5 — API REFERENCE

Base Prefix: `/api/v1`

---

## 1. Medical Facility Endpoints (`/hospitals`)

| Method | Path | Roles | Purpose & Behavior |
|---|---|---|---|
| `GET` | `/api/v1/hospitals` | Public / Optional JWT | Paginated facility list with filters (`facility_type`, `operational_status`, `emergency_department_status`, `verification_status`, `capability`, `q`, `is_demo`, `include_rejected`) and Haversine proximity ranking (`lat`, `lon`, `radius_km`). Public/citizens see `verified` only with internal notes & unverified bed counts redacted. |
| `GET` | `/api/v1/hospitals/summary` | Public / Optional JWT | Aggregated facility, operational, verification, capacity freshness, and `is_demo` summary across visible scope. |
| `GET` | `/api/v1/hospitals/{facility_id}` | Public / Optional JWT | Detailed facility record with optional `lat`/`lon` `straight_line_km`. Returns `404` for cross-org records or public access to non-verified records. |
| `POST` | `/api/v1/hospitals` | `rescue_operator`, `coordinator`, `administrator` | Register a facility. Always starts `unverified` or `pending_verification`. Enforces unique `external_source_id` per org (`409`). Logs `hospital.registered`. |
| `PATCH` | `/api/v1/hospitals/{facility_id}` | `rescue_operator`, `coordinator`, `administrator` | Edit facility metadata/coordinates/capabilities. Automatically moves previously `verified` records to `needs_reverification` when identity or coordinates change. |
| `PATCH` | `/api/v1/hospitals/{facility_id}/status` | `rescue_operator`, `coordinator`, `administrator` | Update `operational_status` and/or `emergency_department_status` without changing facility verification or capacity verification. |
| `PATCH` | `/api/v1/hospitals/{facility_id}/verification` | `verifier` only | Transition `verification_status` (`verified`, `pending_verification`, `needs_reverification`, `rejected`). Does not auto-verify capacity. |
| `POST` | `/api/v1/hospitals/{facility_id}/capacity` | `rescue_operator`, `coordinator`, `administrator` | Record a timestamped bed/ICU/diversion snapshot (`capacity_verification_status="unverified"`). Missing fields stay `null`. |
| `PATCH` | `/api/v1/hospitals/{facility_id}/capacity/{observation_id}/verification` | `verifier` only | Verify or mark capacity observation `verified`, `stale`, `unavailable`, or `unverified` independently of facility verification. |
| `GET` | `/api/v1/hospitals/{facility_id}/capacity-history` | Public / Optional JWT | Paginated capacity observations sorted newest first (verified-only on public view). |
| `GET` | `/api/v1/hospitals/{facility_id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Organization-scoped audit log entries for `entity_type="medical_facility"`. |

---

## 2. Phase 3 & Phase 4 Integration Endpoints

| Method | Path | Roles | Behavior |
|---|---|---|---|
| `POST` | `/api/v1/rescue-tasks` | `rescue_operator`, `coordinator`, `administrator` | Accepts optional `destination_facility_id` (validates same org & non-rejected). |
| `PATCH` | `/api/v1/rescue-tasks/{task_id}/facility` | `rescue_operator`, `coordinator`, `administrator` | Sets or clears `destination_facility_id` using optimistic lock (`expected_version`) and logs `rescue_task.facility_associated` without changing task status or assigning/dispatching units. |
| `POST` | `/api/v1/routing/calculate` | Public (`verified` facility) / Ops (`org` facility) | Accepts `destination_facility_id`, resolves facility coordinates into `destination_type="hospital"`, propagates `is_demo`, blocks `rejected` (`422`) and cross-org IDOR (`404`), without reserving beds or mutating facility/task state. |
