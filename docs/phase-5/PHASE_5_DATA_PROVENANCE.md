# PHASE 5 — DATA PROVENANCE & HONESTY DISCLOSURES

---

## 1. Provenance Categories

Every `MedicalFacilityModel` and `FacilityCapacityObservationModel` records an explicit `provenance_source`:

- `official_registry_import`: Imported or transcribed from an official government/public health registry; still starts `unverified` or `pending_verification` until reviewed by a `verifier`.
- `manual_operator_entry`: Entered manually by an authorized organization operator; includes `source_name` and optional audit `reason`.
- `partner_facility_feed`: Recorded from an authenticated partner hospital feed (no external live partner feed is enabled automatically in this build).
- `seeded_demo`: Local demonstration fixtures (`is_demo = True`, explicitly titled `(Demo Facility)`). Seeded demo fixtures never mix invisibly into operational counts (`?is_demo=false` and UI filters isolate them).

---

## 2. Unknown vs Zero Semantics

| Condition | Stored Value | API Serialization | Main Web & Rescue Dashboard UI |
|---|---|---|---|
| Bed/ICU count not reported | `NULL` (`None`) | `null` | `"Unknown"` (`formatBedMetric` / `formatFacilityBedValue`) |
| Zero beds explicitly reported open | `0` | `0` | `"0"` |
| No capacity observations exist | No row (`latest_capacity_observation_id = NULL`) | Nested `capacity_verification_status = "unavailable"`, `freshness = "unknown"`, all counts `null` | `"Capacity Unavailable"`, `"Unknown / Unknown"` |
| Observation older than 6 hours or past `expires_at` | Timestamp preserved | `is_stale = true`, `freshness = "stale"` | `"Stale"` badge + explicit disclosure |

---

## 3. Proximity & Routing Limitations Disclosed in API & UI

- `straight_line_km` uses great-circle Haversine distance (`app.core.geo.haversine_km`), explicitly labeled `"straight-line"` — NEVER presented as road distance or ambulance drive time.
- Phase 4 Safe Routing (`POST /api/v1/routing/calculate`) defaults to `RESQNET_ROUTING_PROVIDER=disabled` locally; when unconfigured it returns `503` / `unconfigured` disclosure cleanly without fabricating geometry, and when configured it assesses hazard exposure without guaranteeing passable roads or hospital admission.
