# Phase 4: Safe Routing Architecture

## 1. Component Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                      FastAPI Application                         │
├─────────────────────────────────────────────────────────────────┤
│  /api/v1/routing/                                               │
│  ├── GET    /provider          → RoutingProviderStatus          │
│  ├── POST   /calculate         → RouteCalculationData           │
│  ├── GET    /assessments       → RouteAssessmentSummaryItem[]   │
│  ├── GET    /assessments/{id}  → RouteAssessmentSummaryItem     │
│  ├── GET    /closures          → RoadClosureResponse[]          │
│  ├── POST   /closures          → RoadClosureResponse            │
│  └── PATCH  /closures/{id}/vfy → RoadClosureResponse            │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    SafeRoutingService                            │
│  - resolve endpoints (incident, team, facility, shelter, custom)│
│  - load corridor hazards (closures, incidents, flood zones,     │
│    satellite extents, disaster events)                          │
│  - build avoidance polygons from verified closures              │
│  - delegate to RoutingProvider                                   │
│  - assess each route option via methodology                     │
│  - compare alternatives per preference                          │
│  - persist assessment (audited)                                 │
└─────────────────────────────────────────────────────────────────┘
                              │
              ┌───────────────┼───────────────┐
              ▼               ▼               ▼
┌─────────────────────┐ ┌───────────────┐ ┌─────────────────────┐
│  UnconfiguredRtgPrv │ │ OsrmRoutingPrv │ │ OpenRouteSvcPrv     │
│  (disabled default) │ │ (no avoidance)│ │ (avoids polygons)   │
└─────────────────────┘ └───────────────┘ └─────────────────────┘
```

## 2. Provider Selection & Configuration

**Source of truth:** `backend/app/core/config.py` → `Settings` dataclass

| Setting | Default | Description |
|---------|---------|-------------|
| `routing_provider` | `disabled` | One of: `disabled`, `osrm`, `openrouteservice` |
| `routing_base_url` | `""` | Validated HTTP(S) URL; required for `osrm`, optional for `openrouteservice` |
| `routing_api_key` | `""` | Server-side secret (`repr=False`); required for `openrouteservice` |
| `routing_timeout_seconds` | `10.0` | Request timeout |
| `routing_max_alternatives` | `3` | Max alternatives from provider (1–5) |
| `routing_max_waypoints` | `5` | Max intermediate waypoints (2–10) |

**Selection logic** (`build_routing_provider` in `providers.py:483`):
1. Read `settings.routing_provider` (lowercased)
2. `disabled` → `UnconfiguredRoutingProvider`
3. `osrm` → `OsrmRoutingProvider` (requires `routing_base_url`)
4. `openrouteservice` → `OpenRouteServiceProvider` (requires `routing_api_key`; base URL defaults to `https://api.openrouteservice.org`)
5. Unknown → `UnconfiguredRoutingProvider` with error reason

**No runtime override** — provider choice is server-config only; clients cannot supply URLs.

## 3. Request Flow

### 3.1 Endpoint Resolution (`_resolve_endpoints`)

Priority order for origin:
1. Explicit `origin` coordinates
2. `origin_team_id` → `RescueTeamModel` base coords (requires `rescue_operator`/`coordinator`/`administrator`)
3. `rescue_task_id` → assigned team base coords (requires operational role)

Priority order for destination:
1. Explicit `destination` coordinates
2. `incident_id` → `IncidentModel` coords (public: only `corroborated`/`verified`; org: any non-rejected)
3. `destination_facility_id` → `MedicalFacilityModel` coords (public: only `verified`; org: any non-rejected)
4. `destination_shelter_id` → `ShelterSafeZoneModel` coords (public: only `verified`; org: any non-rejected)
5. `destination_team_id` → `RescueTeamModel` base coords (requires operational role)
6. `rescue_task_id` → incident coords (same as `incident_id`)

### 3.2 Corridor Hazard Loading (`_load_corridor_hazards`)

Bounding box: `±0.25°` (~27 km) around all waypoints.

Sources queried in order:

| # | Model / Table | Filter | Verification Split |
|---|---------------|--------|-------------------|
| 1 | `RoadClosureModel` | bbox, active, not `resolved`, not expired | `verified`/`corroborated` → `verified_closure`; `unverified` → `reported_obstruction` |
| 2 | `IncidentModel` | bbox, not `resolved`, not `rejected` | `verified`/`corroborated` → `flood_incident`; `unverified` → `reported_obstruction` |
| 3 | `FloodRiskAssessmentModel` | bbox, `risk_level` ∈ {moderate, high, critical} | `is_extent_polygon` → `satellite_extent`; else `flood_prediction` (both `is_predicted_only=True`) |
| 4 | `SatelliteFloodExtentModel` | bbox (envelope overlap) | `satellite_extent` (`is_predicted_only=True`) |
| 5 | `DisasterEventModel` | bbox, not `confirmed_duplicate` | `disaster_event` (`is_predicted_only=False`) |

Each source produces `HazardFeature` records with:
- `hazard_id`, `hazard_type`, `title`, `source`, `verification_status`, `observation_at`
- `freshness` (via `classify_freshness` with source-specific stale windows)
- `geometry` (GeoJSON Polygon/MultiPolygon/LineString) or point+radius
- `is_predicted_only`, `is_demo`

Freshness windows: Closures `24h`, Incidents `24h`, Flood assessments `12h`, Satellite `72h`, Events `72h`.

### 3.3 Avoidance Polygon Construction

Only `verified_closure` hazards feed `build_avoidance_geojson_polygon`:
- Polygon geometries → outer rings as-is
- Point hazards → square buffer (`radius_km` ≥ 0.05 km)
- Combined into `MultiPolygon` GeoJSON
- Passed to provider only if `payload.avoid_verified_closures=True` AND provider `supports_avoidance=True`

### 3.4 Provider Delegation

```python
provider_result = self._provider.calculate_routes(
    points=[origin, *waypoints, destination],
    travel_mode=payload.travel_mode,
    alternatives=payload.alternatives,
    avoid_polygons=avoid_polygons,
)
```

Returns `ProviderRoutingResult`:
- `provider` name, `provider_status` ("ready" | "test_double")
- `routes: list[ProviderRouteOption]` (geometry, distance, duration, steps)
- `avoidance_enforced` (bool), `avoidance_note` (str | None)

### 3.5 Route Assessment (`assess_route_option`)

Per route option:
1. Split into segments ≤ 0.5 km (along step boundaries or linear interpolation)
2. For each segment, compute distance/intersection against all hazards
3. Assign segment category per thresholds (see `route-risk-methodology.md`)
4. Aggregate segment counts → route classification & risk score
5. Build `AssessedRouteOption` with:
   - Per-segment: category, risk_score, confidence, hazard_hits, freshness, limitations
   - Route-level: classification, overall_risk_score, confidence_level, exposure/insufficient distances
   - Source freshness summary, trade-offs, avoidance enforcement disclosure

### 3.6 Alternative Comparison (`compare_assessed_routes`)

Preferences:
- `safest_feasible` (default): classification rank → confirmed → reported → predicted → insufficient → distance
- `balanced`: blocked penalty → classification rank → combined risk+distance score
- `fastest_avoiding_closures`: blocked penalty → incomplete penalty → duration → risk

Returns re-ordered list with `is_recommended` flag and human-readable `recommendation_reason`.

### 3.7 Persistence & Audit

If `persist_assessment=True` (default):
- Creates `RouteAssessmentModel` row with full `summary_json`
- `organization_id`, `rescue_task_id`, `created_by_user_id`
- `AuditEventModel`: `route_assessment.calculated` with classification, provider, task ID

## 4. Geometry Handling

| Aspect | Implementation |
|--------|----------------|
| Coordinate order | WGS84 `[longitude, latitude]` in all GeoJSON; explicit `latitude`/`longitude` fields for points |
| Segment splitting | `split_route_into_segments` — preserves step road names, interpolates duration proportionally |
| Point-to-segment | `distance_point_to_segment_km` — WGS84 planar approx with latitude-scaled longitude |
| Polygon containment | `point_in_ring` — ray-casting (Jordan curve) |
| Segment-polygon intersection | `_segments_intersect` — orientation test with edge cases (collinear, endpoint on boundary) |
| Geometry validation | `_validate_coords_list` in providers — bounds `[-180,180] × [-90,90]`, min 2 points |
| Provider response | OSRM: GeoJSON LineString; ORS: GeoJSON FeatureCollection with LineString geometries |

## 5. Failure Behavior

| Failure Point | Behavior | Client Response |
|---------------|----------|-----------------|
| Provider = `disabled` | `UnconfiguredRoutingProvider.calculate_routes` raises `RoutingConfigurationError` | `503 routing_not_configured` |
| Provider timeout (`httpx.TimeoutException`) | `RoutingTimeoutError` | `504 routing_timeout` |
| Provider HTTP 429 | `RoutingRateLimitError` with `retry_after_seconds` | `429 routing_rate_limited`, `Retry-After` header |
| Provider HTTP ≥500 | `RoutingProviderUnavailableError` | `502 routing_provider_unavailable` |
| Provider HTTP 400 (OSRM) / 400 (ORS) | `RoutingNoRouteFoundError` | `422 routing_no_route` |
| Provider malformed JSON | `RoutingMalformedResponseError` | `502 routing_invalid_response` |
| Provider empty routes | `RoutingNoRouteFoundError` | `422 routing_no_route` |
| ORS auth failure (401/403) | `RoutingConfigurationError` | `503 routing_not_configured` |
| Avoidance requested but provider cannot enforce | `avoidance_enforced=False`, `avoidance_note` explains | Included in `RouteCalculationData.avoidance_notice` |
| No current hazard coverage in corridor | `insufficient_data` classification, `confidence_level="insufficient"` | Disclaimed in `safety_disclaimer` |

## 6. Key Data Models (Backend → API → Frontend)

```
RouteCalculateRequest  →  SafeRoutingService  →  RouteCalculationData
    ├── origin/dest/waypoints          ├── assessed alternatives
    ├── travel_mode/preference         ├── per-segment hazards & freshness
    ├── avoid_verified_closures        ├── source freshness records
    ├── include_predicted_flood_zones  ├── closures in corridor
    └── optional ID refs               ├── safety_disclaimer + advisory_only_notice

ProviderRoutingResult  →  assess_route_option  →  AssessedRouteOption
    ├── geometry, distance, duration       ├── route_id, classification
    ├── steps (road_name, coords)          ├── segments[] (EvaluatedRouteSegment)
    └── avoidance_enforced/note            ├── overall_risk_score, confidence_level
                                           ├── exposure/insufficient distances
                                           └── trade-offs, stale_sources, missing_sources
```

## 7. Frontend Integration

- **Main Dashboard** (`/routes`): `SafeRoutePlanningPage.tsx` — form, provider status banner, alternative list, `SharedMap` with route/segment/closure layers, segment inspector, source freshness panel.
- **Rescue Dashboard**: `SafeRoutingPanel.tsx` — task-scoped routing, team origin auto-fill, closure reporting/verification (verifier-only button), assessment history.
- **Shared Map** (`@resqnet/web-geospatial`): `RouteAlternativeOverlay`, `RouteSegmentOverlay`, `RoutePointMarker`, `RoadClosureOverlay` → MapLibre layers with risk-color coding.
- **Cross-client contract**: `shared/contracts/route.v1.json` — enums for `travel_mode`, `destination_type`, `route_classification`, `segment_hazard_category`.

## 8. Security & Privacy Boundaries

- Provider URLs never from request — server `Settings` only (SSRF prevention)
- API keys never logged or returned (`repr=False`)
- Team/Task coordinates require operational role; public cannot resolve them
- Assessment history org-scoped (404 cross-org)
- Closure verification: `verifier` role only
- Public closure list: `verified`/`corroborated` only
- Rate limit: dedicated `routing_calculate` bucket (default 20/min)