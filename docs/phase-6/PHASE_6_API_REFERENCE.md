# RESQNET-AI — Phase 6 API Reference

All endpoints sit under `/api/v1` and return standard RESQNET `{"data": ..., "meta": {"request_id": ...}}` envelopes (with paginated metadata for collection listings).

## 1. Shelters & Safe Zones Registry (`/shelters*` & `/safe-zones*`)

| Method & Path | Access | Summary |
| :--- | :--- | :--- |
| `GET /api/v1/shelters` | Public / Optional Auth | Lists locations (`location_kind`, `facility_type`, `operational_status`, `verification_status`, `has_available_capacity`, `essential_service`, `wheelchair_accessible`, `disability_accessible`, `flood_risk_level`, `q`, `is_demo`, `lat`, `lon`, `radius_km`, `limit`, `offset`). Public & `citizen` only see `verification_status == "verified"` with internal notes redacted. |
| `GET /api/v1/shelters/summary` | Public / Optional Auth | Counts separated by `location_kind`, verification state, operational state, capacity verification/freshness, wheelchair availability, and demo flag. |
| `GET /api/v1/shelters/{shelter_id}` | Public / Optional Auth | Location detail (with straight-line km if `lat`/`lon` passed). Cross-org non-public -> `404`. |
| `POST /api/v1/shelters` | `rescue_operator`, `coordinator`, `administrator` | Registers a shelter or safe zone. Forces initial `verification_status` to `pending_verification` or `unverified` and `physical_safety_assessed=False`. Validates finite WGS84 coordinates and rejects `safe_zone` facility types when `location_kind="shelter"` (`422`). |
| `PATCH /api/v1/shelters/{shelter_id}` | Operator / Coordinator / Admin | Updates metadata or coordinates. Any latitude/longitude change on a `verified` location automatically transitions it to `needs_reverification`, clears `verified_at`, and resets `physical_safety_assessed=False`. |
| `PATCH /api/v1/shelters/{shelter_id}/capabilities` | Operator / Coordinator / Admin | Partially updates the 14 canonical `essential_capabilities` (`available`, `unavailable`, `unknown`, `not_applicable`) while preserving untouched keys. Blocked (`409`) if `rejected`. |
| `PATCH /api/v1/shelters/{shelter_id}/status` | Operator / Coordinator / Admin | Transitions operational status (`operational`, `limited_capacity`, `temporarily_unavailable`, `closed`, `unknown`). Blocked (`409`) if `rejected`. |
| `PATCH /api/v1/shelters/{shelter_id}/verification` | `verifier` ONLY | Sets `verification_status`, optional `physical_safety_assessed`, and `physical_safety_note`. Rejecting clears `verified_at` and resets `physical_safety_assessed=False`. Operators/coordinators receive `403`. |
| `POST /api/v1/shelters/{shelter_id}/capacity` | Operator / Coordinator / Admin | Appends an immutable `ShelterCapacityObservationModel` snapshot. Enforces `current_occupancy <= total_capacity`, `available_capacity == total_capacity - current_occupancy` when all three are present, `expires_at > observed_at`, and allows `null` for unknown fields (never coerces missing to `0`). |
| `PATCH /api/v1/shelters/{shelter_id}/capacity/{observation_id}/verification` | `verifier` ONLY | Transitions observation `capacity_verification_status` (`verified`, `unverified`, `stale`, `unavailable`). |
| `GET /api/v1/shelters/{shelter_id}/capacity-history` | Public / Optional Auth | Paginated historical capacity snapshots. Public/citizen restricted to verified locations. |
| `GET /api/v1/shelters/{shelter_id}/flood-risk` | Public / Optional Auth | Runs/returns Phase 2 `FloodIntelligenceService` context for `(latitude, longitude)` alongside explicit `safety_distinction_notice` stating that low flood risk does not certify physical structural safety. |
| `GET /api/v1/shelters/{shelter_id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Returns organization-scoped chronological audit trail entries for the location (`404` across organizations). |
| `GET/POST/PATCH /api/v1/safe-zones*` | Mirrors `/shelters*` | Enforces `location_kind="safe_zone"` across queries, summary, detail (`404` on shelter IDs), creation, updates, capabilities, status, verification, capacity, capacity verification, capacity-history, flood-risk, and audit endpoints. |

## 2. Integrated Downstream Endpoints

- `POST /api/v1/routing/calculate`: Accepts `destination_shelter_id` (`Optional[str]`). Resolves verified/organization-scoped shelter or safe-zone endpoint server-side, sets `destination_type` to `"safe_zone"` or `"shelter"`, blocks `rejected` destinations (`422`), returns `404` for cross-org IDs, and fails closed (`503`) if the routing provider is disabled.
- `POST /api/v1/rescue-tasks` & `PATCH /api/v1/rescue-tasks/{task_id}/shelter`: Accepts/updates `destination_shelter_id` (`TaskShelterAssociationRequest`) with an audit `reason` and optional `expected_version`. Strictly advisory: preserves task status, assigned team, and notification state.
