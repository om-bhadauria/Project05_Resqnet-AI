# Phase 8: Cross-Phase Integration Audit

## 1. Integration Overview

RESQNET-AI implements a **modular monolith** where each phase owns its domain but shares:
- Database (PostgreSQL/SQLite)
- Authentication/Authorization (JWT, RBAC)
- Audit infrastructure (`AuditEventModel`)
- Spatial utilities (`haversine_km`, `build_bounding_box_filter`)
- Configuration (`Settings` dataclass)
- API contracts (`shared/contracts/*.v1.json`)

---

## 2. Integration Matrix

| Phase | Domain | Produces | Consumes | Integration Status |
|-------|--------|----------|----------|-------------------|
| 1 | Data Sources / Events | `DisasterEventModel`, `EventSourceRecordModel` | — | ✅ Foundation |
| 2 | Flood Intelligence | `FloodRiskAssessmentModel`, `SatelliteFloodExtentModel` | Phase 1 events | ✅ Verified |
| 3 | Rescue Coordination | `RescueTeamModel`, `RescueTaskModel` | Phase 1, 2 | ✅ Verified |
| 4 | Safe Routing | `RoadClosureModel`, `RouteAssessmentModel` | Phase 1, 2, 3 | ✅ Verified |
| 5 | Hospitals | `MedicalFacilityModel`, `FacilityCapacityObservationModel` | Phase 3 | ✅ Verified |
| 6 | Shelters | `ShelterSafeZoneModel`, `ShelterCapacityObservationModel` | Phase 3 | ✅ Verified |
| 7 | Emergency Resources | `ResourceCatalogModel`, `ResourceRequestModel`, `ResourceDispatchModel` | Phase 3, 5, 6 | ⚠️ Partial |

---

## 3. Verified Integration Points

### 3.1 Phase 1 → Phase 2 (Events → Flood Intelligence)

**Mechanism:** `FloodIntelligenceService.list_zones()` queries `DisasterEventModel` (hazard_category=flood) alongside `FloodRiskAssessmentModel` and `SatelliteFloodExtentModel`.

**Test:** `test_flood_api_end_to_end_persistence_rbac_and_alert_fencing` (`test_flood_intelligence_phase2.py`)

**Data Flow:**
```
GDACS/EONET/USGS → DisasterEventModel → FloodIntelligenceService → FloodRiskAssessmentModel
                                    ↓
                            SatelliteFloodExtentModel (from satellite)
```

### 3.2 Phase 1 → Phase 3 (Events → Rescue Coordination)

**Mechanism:** `RescueTaskModel.incident_id` FK to `IncidentModel`. Task creation requires incident to be `verified` or `corroborated`.

**Test:** `test_rescue_task_requires_reviewed_incident_and_inherits_classification` (`test_operational_foundation.py`)

**Authorization:** Only `rescue_operator`, `coordinator`, `administrator` can create tasks.

### 3.3 Phase 1 → Phase 4 (Events → Routing Hazards)

**Mechanism:** `SafeRoutingService._load_corridor_hazards()` queries `IncidentModel` (verified/corroborated) as `flood_incident` hazards; unverified as `reported_obstruction`.

**Test:** `test_alternative_comparison_closure_blocking_flood_zones_stale_and_insufficient_data` (`test_safe_routing_phase4.py`)

**Hazard Categories:**
| Incident Verification | Hazard Type | Threshold |
|----------------------|-------------|-----------|
| Verified/Corroborated | `flood_incident` | ≤ 0.15 km → `verified_road_impact` |
| Unverified | `reported_obstruction` | ≤ 0.12 km → `reported_obstruction` |

### 3.4 Phase 2 → Phase 4 (Flood → Routing Hazards)

**Mechanism:** Same `_load_corridor_hazards()` queries:
- `FloodRiskAssessmentModel` (risk_level ≥ moderate) → `flood_prediction` / `satellite_extent`
- `SatelliteFloodExtentModel` → `satellite_extent`

**Hazard Categories:**
| Source | Hazard Type | `is_predicted_only` | Category if Intersects |
|--------|-------------|---------------------|------------------------|
| FloodRiskAssessment (cell) | `flood_prediction` | Yes | `predicted_flood_risk` |
| FloodRiskAssessment (extent) | `satellite_extent` | Yes | `predicted_flood_risk` |
| SatelliteFloodExtentModel | `satellite_extent` | Yes | `predicted_flood_risk` |

**Key Principle:** `is_predicted_only=True` hazards **never** produce `verified_road_impact`. They contribute to `elevated_risk` or `high_risk` with explicit uncertainty labels.

**Test:** Same as 3.3 — verifies predicted flood segments classified correctly.

### 3.5 Phase 3 → Phase 4 (Rescue Coordination → Routing)

**Mechanism:** `SafeRoutingService._resolve_endpoints()` accepts:
- `rescue_task_id` → resolves to task's incident coordinates
- `origin_team_id` → team base coordinates
- `destination_team_id` → team base coordinates

**Authorization:** Requires `rescue_operator`, `coordinator`, or `administrator` role.

**Test:** `test_security_idor_sensitive_destinations_and_rate_limiting` (`test_safe_routing_phase4.py`)

**Persistence:** `RouteAssessmentModel.rescue_task_id` links assessment to task. **Task status unchanged** — no auto-dispatch.

**Test:** `test_security_idor_sensitive_destinations_and_rate_limiting` verifies `task_after["status"] == "assigned"`.

### 3.6 Phase 3 → Phase 5 (Rescue → Hospitals)

**Mechanism:** `RescueTaskModel.destination_facility_id` FK to `MedicalFacilityModel`.

**Resolution:** `SafeRoutingService._resolve_endpoints()` accepts `destination_facility_id`.

**Visibility:**
| Caller | Sees |
|--------|------|
| Public/Citizen | Only `verification_status == "verified"` |
| Operational | Any non-`rejected` in own org |

**Test:** `test_routing_and_rescue_task_integration_without_auto_dispatch` (`test_hospitals_phase5.py`)

### 3.7 Phase 3 → Phase 6 (Rescue → Shelters)

**Mechanism:** `RescueTaskModel.destination_shelter_id` FK to `ShelterSafeZoneModel`.

**Resolution:** Same as hospitals via `_resolve_endpoints()`.

**Location Kind:** `ShelterSafeZoneModel.location_kind` = `shelter` | `safe_zone` → maps to `destination_type`.

**Physical Safety:** `physical_safety_assessed` boolean tracked separately. Low flood risk **never** implies physical safety.

**Test:** `test_flood_intelligence_routing_and_advisory_task_association` (`test_shelters_phase6.py`)

### 3.8 Phase 3 → Phase 7 (Rescue → Resources)

**Mechanism:** `ResourceRequestModel` has optional `rescue_task_id` FK.

**Request Origin Types:**
```python
origin_type: Literal["rescue_task", "medical_facility", "shelter_safe_zone", "resource_storage_location", "rescue_team"]
```

**Test:** `test_request_approval_atomic_allocation_release_dispatch_and_verified_delivery` (`test_resources_phase7.py`)

### 3.9 Phase 5 → Phase 7 (Hospitals → Resources)

**Mechanism:** `ResourceDispatchModel.destination_facility_id` FK to `MedicalFacilityModel`.

**Storage Linkage:** `ResourceStorageLocationModel.linked_facility_id` FK.

**Test:** `test_rescue_task_and_hospital_integration_safety_boundaries` (`test_resources_phase7.py`)

### 3.10 Phase 6 → Phase 7 (Shelters → Resources)

**Mechanism:** `ResourceDispatchModel.destination_shelter_id` FK to `ShelterSafeZoneModel`.

**Storage Linkage:** `ResourceStorageLocationModel.linked_shelter_id` FK.

**Test:** Same as 3.9.

---

## 4. Shared Infrastructure

### 4.1 Spatial Utilities

| Utility | Location | Used By |
|---------|----------|---------|
| `haversine_km()` | `backend/app/core/geo.py` | All phases (distance calc) |
| `build_bounding_box_filter()` | `backend/app/core/spatial.py` | All phases (spatial queries) |
| `point_in_ring()` | `backend/app/routing/methodology.py` | Phase 4 (polygon containment) |
| `_segments_intersect()` | `backend/app/routing/methodology.py` | Phase 4 (segment-polygon) |

### 4.2 Configuration

Single `Settings` dataclass (`backend/app/core/config.py`) with phase-specific sections:
- `weather_*`, `satellite_*`, `routing_*`, `storage_*`, `notification_*`, `flood_*`

### 4.3 Rate Limiting

Per-endpoint buckets via `RateLimitMiddleware`:
- `auth`, `incident_create`, `incident_evidence`, `weather`, `flood_assess`, `refresh`, `satellite`, `routing_calculate`, `default`

### 4.4 Audit

Single `AuditEventModel` table with domain-specific `action` namespaces.

---

## 5. Contract Compatibility

### 5.1 Shared Contracts (`shared/contracts/`)

| Contract | Version | Consumers |
|----------|---------|-----------|
| `disaster_event.v1.json` | 1.0 | Phase 1, 2, 3, 4 |
| `incident_submission.v1.json` | 1.0 | Phase 1 (citizen) |
| `public_incident.v1.json` | 1.0 | Phase 1 (public), 3, 4 |
| `risk_assessment.v1.json` | 1.0 | Phase 2, 4, 6 |
| `route.v1.json` | 1.0 | Phase 4 (frontend/backend) |
| `facility.v1.json` | 1.0 | Phase 5, 7 |
| `shelter.v1.json` | 1.0 | Phase 6, 7 |
| `resources.v1.json` | 1.0 | Phase 7 |
| `weather_context.v1.json` | 1.0 | Phase 1, 2 |

**Validation:** `test_contracts_phase1a.py::test_phase_1a_contracts_are_valid_json_schemas`

### 5.2 Breaking Change Policy

- Contracts are versioned (`v1`, `v2`, ...)
- New fields: optional, additive
- Removed fields: deprecated in vN, removed in vN+1
- Enum additions: backward compatible

---

## 6. Identified Gaps

### 6.1 Resource-to-Routing Integration (Phase 7 → Phase 4)

**Status:** Enum exists, no implementation.

**Missing:**
- `RouteCalculateRequest.destination_resource_id` parameter
- Resolution in `SafeRoutingService._resolve_endpoints()` for `EmergencyResourceModel` (not yet modeled)
- `DestinationType.emergency_resource` → coordinate resolution

**Impact:** Cannot route directly to emergency resource locations via resource ID.

### 6.2 Cross-Phase Correlation IDs

**Status:** Not implemented.

**Missing:** No shared `correlation_id` / `trace_id` propagated across:
- Task creation → Route assessment → Resource request
- Alert creation → Dispatch → Delivery

### 6.3 Unified Audit Query

**Status:** Not implemented.

**Missing:** No cross-domain audit endpoint. Each domain exposes its own `/audit` or `/timeline`.

### 6.4 External Registry Integrations

| Registry | Phase | Status |
|----------|-------|--------|
| OSM/Overpass (hospitals) | 5 | ❌ Not connected |
| FEMA/Red Cross (shelters) | 6 | ❌ Not connected |
| DOT/Traffic feeds (closures) | 4 | ❌ Not connected |
| Live OSRM/ORS | 4 | ❌ Disabled by default |
| DEM/Elevation | 4 | ❌ No data |

---

## 7. Data Consistency Rules

### 7.1 Cross-Phase Invariants

| Invariant | Enforced By | Test |
|-----------|-------------|------|
| Task incident must be verified/corroborated | Service layer | `test_rescue_task_requires_reviewed_incident` |
| Route assessment links to valid task | FK + service check | `test_security_idor...` |
| Resource request from task references valid task | FK | `test_request_approval...` |
| Dispatch destination matches request origin | Service logic | `test_rescue_task_and_hospital_integration...` |
| Hospital capacity unknown ≠ 0 | Nullable columns | `test_hardened_capacity_timezone_unavailable...` |
| Shelter physical safety ≠ flood risk | Separate boolean | `test_shelters_phase6.py` |

### 7.2 Soft Deletes / Archival

| Model | Soft Delete Field | Archived By |
|-------|-------------------|-------------|
| `IncidentModel` | `observed_status == "resolved"` | Status transition |
| `RescueTaskModel` | `status` ∈ {`completed`, `cancelled`, `rejected`} | Status transition |
| `RoadClosureModel` | `verification_status == "resolved"` OR `expires_at < now` | Auto-filtered |
| `MedicalFacilityModel` | `verification_status == "rejected"` | Excluded from queries |
| `ShelterSafeZoneModel` | `verification_status == "rejected"` | Excluded from queries |

---

## 8. Test Coverage Summary

| Integration | Test File | Key Tests |
|-------------|-----------|-----------|
| 1→2 (Events→Flood) | `test_flood_intelligence_phase2.py` | `test_flood_api_end_to_end...` |
| 1→3 (Events→Rescue) | `test_operational_foundation.py` | `test_rescue_task_requires_reviewed_incident...` |
| 1→4 (Events→Routing) | `test_safe_routing_phase4.py` | `test_alternative_comparison_closure_blocking...` |
| 2→4 (Flood→Routing) | `test_safe_routing_phase4.py` | Same (predicted flood segments) |
| 3→4 (Rescue→Routing) | `test_safe_routing_phase4.py` | `test_security_idor_sensitive_destinations...` |
| 3→5 (Rescue→Hospitals) | `test_hospitals_phase5.py` | `test_routing_and_rescue_task_integration...` |
| 3→6 (Rescue→Shelters) | `test_shelters_phase6.py` | `test_flood_intelligence_routing...` |
| 3→7 (Rescue→Resources) | `test_resources_phase7.py` | `test_request_approval_atomic_allocation...` |
| 5→7 (Hospitals→Resources) | `test_resources_phase7.py` | `test_rescue_task_and_hospital_integration...` |
| 6→7 (Shelters→Resources) | `test_resources_phase7.py` | Same |

**All integration tests pass.**

---

## 9. Recommendations

### 9.1 Immediate (Phase 8 Scope)

1. **Add correlation ID propagation** — Middleware generates `X-Correlation-ID`, passes via `request.state`, included in all `AuditEventModel.details`
2. **Complete resource-to-routing** — Add `destination_resource_id` parameter, implement `EmergencyResourceModel` or extend resolution
3. **Add routing audit endpoint** — `GET /routing/assessments/{id}/audit` for consistency

### 9.2 Near-Term

1. **External registry adapters** — Optional sync from OSM, FEMA, DOT feeds
2. **Live routing provider config** — Document OSRM/ORS deployment
3. **Unified audit dashboard API** — Cross-domain query with filters

### 9.3 Long-Term

1. **Event-driven architecture** — Replace polling with message bus for cross-phase triggers
2. **CQRS for read models** — Separate audit/analytics read replicas
3. **Formal contract testing** — Pact/Schema Registry for shared contracts