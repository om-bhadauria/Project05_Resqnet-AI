# Phase 4: Cross-Phase Integration Summary

## 1. Integration Matrix

| Phase | Domain | Integration Point | Status | Contract |
|-------|--------|-------------------|--------|----------|
| 1 | Data Sources / Events | `DisasterEventModel` → corridor hazards | ✅ Implemented | `disaster_event.v1.json` |
| 2 | Flood Intelligence | `FloodRiskAssessmentModel`, `SatelliteFloodExtentModel` → corridor hazards | ✅ Implemented | `risk_assessment.v1.json` |
| 3 | Rescue Coordination | `RescueTeamModel`, `RescueTaskModel` → origin/dest resolution; assessment persistence linked to `rescue_task_id` | ✅ Implemented | — |
| 5 | Hospitals / Medical | `MedicalFacilityModel` → `destination_facility_id` resolution | ✅ Implemented | `facility.v1.json` |
| 6 | Shelters / Safe Zones | `ShelterSafeZoneModel` → `destination_shelter_id` resolution | ✅ Implemented | `shelter.v1.json` |
| 7 | Emergency Resources | `EmergencyResourceModel` → `destination_type=emergency_resource` (enum only; no model linkage yet) | ⚠️ Enum only | `resources.v1.json` |

---

## 2. Phase 3 — Rescue Coordination

### 2.1 Origin/Destination Resolution

**Endpoints used:** `POST /routing/calculate`

| Parameter | Source Model | Resolution Logic | Authorization |
|-----------|--------------|------------------|---------------|
| `origin_team_id` | `RescueTeamModel` | Team base coords required; org-scoped | `rescue_operator`, `coordinator`, `administrator` |
| `destination_team_id` | `RescueTeamModel` | Team base coords required; org-scoped | Same as above |
| `rescue_task_id` | `RescueTaskModel` | Task must exist in org; origin from assigned team if no explicit origin; destination from task's incident | Same as above |

**Code location:** `SafeRoutingService._resolve_endpoints` (lines 224–380)

### 2.2 Assessment Persistence

When `persist_assessment=True` (default) and `rescue_task_id` provided:
- `RouteAssessmentModel.rescue_task_id` = task ID
- `AuditEventModel` includes `"rescue_task_id"` in details
- **Task status unchanged** — no auto-dispatch, no status transition (verified in test line 667–668)

### 2.3 History Access

`GET /routing/assessments?rescue_task_id=...` — returns org-scoped assessments for that task.
`GET /routing/assessments/{id}` — org-scoped detail (404 cross-org).

### 2.4 Sensitive Data Protection

- Team base coordinates **never** exposed to public/citizen callers
- `rescue_task_id` / `origin_team_id` / `destination_team_id` rejected with `403` for unauthenticated/citizen
- `AdvisoryTeamMatch` (Phase 3) explicitly discloses `"straight_line_km (not road route or verified ETA)"`

---

## 3. Phase 2 — Flood Intelligence

### 3.1 Hazard Sources Loaded

In `_load_corridor_hazards`, two Flood Intelligence sources queried:

| Source | Model | Filter | Hazard Type |
|--------|-------|--------|-------------|
| Flood risk assessments | `FloodRiskAssessmentModel` | bbox + `risk_level ∈ {moderate, high, critical}` | `flood_prediction` (monitoring cell) or `satellite_extent` (if `is_extent_polygon`) |
| Satellite flood extents | `SatelliteFloodExtentModel` | bbox envelope overlap (200 most recent) | `satellite_extent` |

### 3.2 Hazard Feature Properties

```python
HazardFeature(
    hazard_type="flood_prediction" | "satellite_extent",
    is_predicted_only=True,           # NEVER treated as confirmed closure
    severity_weight=risk_score or 0.55,
    geometry=frow.geometry,           # Polygon/MultiPolygon from model
    freshness=classify_freshness(..., stale_after_hours=12),
    verification_status="predicted_risk" | "satellite_extent",
)
```

### 3.3 Segment Classification Impact

| Segment Category | Trigger |
|------------------|---------|
| `predicted_flood_risk` | Flood Intelligence zone or satellite extent intersects segment OR distance ≤ 0.25 km |
| `nearby_hazard_unconfirmed` | Flood incident (verified) within 0.50 km |

**Key principle:** `is_predicted_only=True` hazards **never** produce `verified_road_impact`. They contribute to `elevated_risk` or `high_risk` but are explicitly labeled as predicted/uncertain in `confidence_note`.

### 3.4 Freshness & Staleness

- Flood assessments: 12-hour stale window (shortest of all sources)
- Satellite extents: 72-hour stale window
- Stale sources disclosed in `source_freshness` array and route `stale_sources`

---

## 4. Phase 5 — Hospitals & Medical Facilities

### 4.1 Destination Resolution

Parameter: `destination_facility_id` → `MedicalFacilityModel`

| Caller Type | Visibility |
|-------------|------------|
| Public / citizen | Only `verification_status == "verified"` |
| Operational (`verifier`, `rescue_operator`, `coordinator`, `administrator`) | Any non-`rejected` within own org |

**Validation:**
- `HospitalNotFoundError` (404) if not found / not visible
- `InvalidRoutingRequestError` if `verification_status == "rejected"` (org-privileged)
- `InvalidRoutingRequestError` if facility has no coordinates

### 4.2 Capacity & Operational Status

- `RouteCalculationData.destination_type = "hospital"`
- `RouteCalculationData.destination_label = facility.name`
- **Capacity not assumed** — unknown capacity stays unknown; no bed-availability inference
- Facility operational status (`operational`, `limited`, `temporarily_unavailable`, `closed`) available in map layer but not used in routing risk

### 4.3 Integration Tests

`test_hospitals_phase5.py::test_routing_and_rescue_task_integration_without_auto_dispatch` — verifies:
- Route to hospital via `destination_facility_id`
- No task dispatch
- Org-scoped access

---

## 5. Phase 6 — Shelters & Safe Zones

### 5.1 Destination Resolution

Parameter: `destination_shelter_id` → `ShelterSafeZoneModel`

| Caller Type | Visibility |
|-------------|------------|
| Public / citizen | Only `verification_status == "verified"` |
| Operational | Any non-`rejected` within own org |

### 5.2 Location Kind

- `ShelterSafeZoneModel.location_kind` = `shelter` | `safe_zone`
- Maps to `destination_type = "shelter"` or `"safe_zone"`

### 5.3 Physical Safety Distinction

- `ShelterSafeZoneModel.physical_safety_assessed` boolean tracked
- **Low flood risk ≠ verified physical safety** — shelter physical safety is a separate assessment
- Routing risk classification **never** claims shelter is safe based on corridor risk alone

### 5.4 Capacity

- `ShelterCapacityObservationModel` tracks capacity observations
- Unknown capacity remains `null` in API; never defaulted to 0 or "available"

---

## 6. Phase 7 — Emergency Resources

### 6.1 Current State

- `DestinationType` enum includes `"emergency_resource"` (defined in `routing.schemas.py:18`)
- `RouteCalculateRequest.destination_type` accepts it
- **No `EmergencyResourceModel` linkage implemented** — no `destination_resource_id` parameter
- `EmergencyResourceModel` exists (`backend/app/resources/`) but not wired to routing resolution

### 6.2 Intended Integration (Not Yet Built)

Future work would add:
- `destination_resource_id` parameter
- Resolution via `EmergencyResourceModel` (org-scoped, verification-aware)
- Resource type/category filtering for routing relevance

### 6.3 Current Workaround

Route to resource location via explicit coordinates (`destination` lat/lon) with `destination_type="emergency_resource"`.

---

## 7. Shared Cross-Phase Patterns

### 7.1 Authorization Model

| Resource | Public Access | Org Access | Verifier Access |
|----------|---------------|------------|-----------------|
| Incidents (dest) | `verified`/`corroborated` only | All non-rejected | All non-rejected |
| Teams (origin/dest) | ❌ | Operational roles only | Operational roles only |
| Tasks (origin/dest) | ❌ | Operational roles only | Operational roles only |
| Facilities (dest) | `verified` only | All non-rejected | All non-rejected |
| Shelters (dest) | `verified` only | All non-rejected | All non-rejected |
| Assessments (read) | ❌ | Operational + verifier | Operational + verifier |
| Closures (list) | `verified`/`corroborated` | All statuses in org | All statuses in org |
| Closures (verify) | ❌ | ❌ | ✅ Only |

### 7.2 Audit Consistency

All cross-phase writes create `AuditEventModel` with:
- `organization_id`, `actor_user_id`
- `action` (e.g., `route_assessment.calculated`, `road_closure.verification_changed`)
- `entity_type`, `entity_id`
- `reason`, `details` (JSON)

### 7.3 Demo Flag Propagation

`is_demo` from source models (`IncidentModel`, `RescueTeamModel`, `MedicalFacilityModel`, `ShelterSafeZoneModel`, `FloodRiskAssessmentModel`, `SatelliteFloodExtentModel`, `DisasterEventModel`, `RoadClosureModel`) → `RouteAssessmentModel.is_demo` → `RouteCalculationData` → frontend badges.

### 7.4 Disclaimer Propagation

Every `RouteCalculationData` includes:
```python
safety_disclaimer = (
    "Assessed route classification indicates observed or predicted hazard exposure "
    "relative to current data; it is NOT a guarantee of road safety or passability."
)
advisory_only_notice = (
    "Route recommendations are strictly decision support. RESQNET never "
    "automatically dispatches teams or guarantees passable roads."
)
```

---

## 8. Unavailable External Dependencies

| Dependency | Phase | Status | Impact on Routing |
|------------|-------|--------|-------------------|
| Live DOT / traffic feed | 4 | ❌ Not connected | Closures only from RESQNET registry |
| Live OSRM / ORS server | 4 | ❌ Unconfigured | Default `disabled`; no road geometry |
| External hospital registry (OSM/NASA/HA) | 5 | ❌ Not connected | Manual entry only |
| External shelter registry (FEMA/RedCross) | 6 | ❌ Not connected | Manual entry only |
| DEM / elevation / bridge clearance | 4 | ❌ No data | Heavy-rescue uses OSM HGV profile only |
| Live team GPS telemetry | 3 | ❌ No integration | Team base coords static only |
| Real-time capacity feeds (beds, shelter space) | 5,6 | ❌ Not connected | Unknown capacity stays unknown |

---

## 9. Contract Compatibility

All cross-phase data exchanges use **shared contracts** (`shared/contracts/*.v1.json`):

| Contract | Used By |
|----------|---------|
| `route.v1.json` | Routing API, frontend types, map overlays |
| `facility.v1.json` | Hospital API, map markers |
| `shelter.v1.json` | Shelter API, map markers |
| `resources.v1.json` | Emergency Resources API |
| `risk_assessment.v1.json` | Flood Intelligence zones on map |
| `disaster_event.v1.json` | Disaster events on map |

No contract changes introduced by Phase 4 — routing contract is additive and versioned.

---

## 10. Integration Test Coverage

| Test File | Coverage |
|-----------|----------|
| `test_safe_routing_phase4.py::test_security_idor...` | Task/team auth, cross-org IDOR, public closure filter, task non-mutation |
| `test_hospitals_phase5.py::test_routing_and_rescue_task_integration...` | Hospital destination + task linkage |
| `test_rescue_coordination_phase3.py` | Team/task lifecycle (pre-routing) |
| `test_flood_intelligence_phase2.py` | Flood zones + satellite extents (pre-routing) |

No end-to-end integration test spanning all phases in a single scenario — each phase tests its own routing touchpoints.