# Phase 4: Safe Routing & Emergency Route Planning — Baseline Audit

**Audit Date:** 2026-12-07  
**Repository:** `E:\project\RESQNET-AI`  
**Baseline HEAD:** `728c82c0852315d66199602d760eb4d0151fde0b` (with uncommitted Phase 2 & Phase 3 changes preserved)

---

## 1. Existing Functionality & Reusable Modules

### 1.1 Backend (`backend/app/`)
- **Spatial & Geographic Utilities:**
  - `backend/app/core/geo.py`: `parse_bbox()`, `haversine_km()`, `EARTH_RADIUS_KM = 6371.0088`.
  - `backend/app/core/spatial.py`: SQLite/PostGIS dual-mode `get_spatial_backend()`, `build_bounding_box_filter()`, `build_distance_dwithin_filter()`.
  - `backend/app/satellite/geometry.py`: Polygon bounding/validation patterns.
- **Flood Intelligence (Phase 2):**
  - `backend/app/flood/methodology.py` (`FLOOD_METHOD_VERSION = "flood-heuristic-v1.0"`, `monitoring_cell_geometry`), `repository.py` (`FloodRepository`), `service.py` (`FloodIntelligenceService.list_zones()`, combining `FloodRiskAssessmentModel`, `SatelliteFloodExtentModel`, and flood `DisasterEventModel` records with `freshness`, `confidence_score`, `risk_level`).
- **Incidents & Events:**
  - `IncidentModel` (`incidents`): WGS84 `latitude`, `longitude`, `category`, `estimated_risk`, `verification_status`, `observed_status`, `observed_at`, `reported_at`, `is_demo`, `organization_id`.
  - `DisasterEventModel` (`disaster_events`): `latitude`, `longitude`, GeoJSON `geometry`, `hazard_category`, `severity_band`, `occurrence_at`.
  - `SatelliteFloodExtentModel` (`satellite_flood_extents`): GeoJSON `Polygon`/`MultiPolygon` `geometry`, `area_km2`, `confidence`, `observed_at`, `is_demo`.
- **Rescue Coordination (Phase 3):**
  - `RescueTeamModel` (`rescue_teams`) and `RescueTaskModel` (`rescue_tasks`): optional team base WGS84 coordinates, task lifecycle & organization isolation; `AdvisoryTeamMatch` already discloses `"straight_line_km (not road route or verified ETA)"`.
- **Platform Patterns:**
  - `backend/app/core/config.py`: `Settings` configuration discipline (`satellite_provider = "disabled"` default, secret `repr=False`, URL validation).
  - `backend/app/weather/provider.py`: `httpx`-based adapter interface with explicit timeouts, rate-limit handling, attribution, license, and unavailable states.
  - `backend/app/api/middleware.py`: `RateLimitMiddleware` & `RequestBodyLimitMiddleware`.

### 1.2 Frontend & Geospatial (`packages/` & `apps/`)
- **`packages/web-geospatial/` (`@resqnet/web-geospatial` v0.1.0):**
  - `SharedMap.tsx`: MapLibre GL (`^6.16.0`) shared map supporting OSM/GIBS/Terrain basemaps, Supercluster event markers, incident markers, flood `RISK_ZONE_SOURCE` / `RISK_ZONE_LAYER` polygons, `TerraDraw` AOI tools, hover popups, click & contextmenu (`onLocationPick`) callbacks.
  - Existing defects noted: `packages/web-geospatial` has `0` test files (`src/**/*.test.ts` matches none); `src/components/types.ts` vs `src/lib/types.ts` duplicate `RiskZonePolygon`; `clustering.ts:262` passes hardcoded zoom `14`.
- **`apps/main-web/`:**
  - `src/lib/nav.ts` already includes disabled placeholder `item("routes", "Safe Route Planning", "", "route", "Route planning is not implemented in this phase.")` and `IconName` `"route"`.
  - `FloodIntelligencePage.tsx` provides the established `<SharedMap>` + region selector + methodology/breakdown layout pattern.
- **`apps/rescue-dashboard/`:**
  - `src/rescueState.ts` (`MAP_LAYERS`) & `src/components/Intelligence.tsx` explicitly mark `routes` and `blocked-roads` as `available: false` (`UNAVAILABLE`).

---

## 2. Missing Capabilities & Blocked/Unconfigured External Integrations
1. **Routing Engine / Provider:** Zero existing routing code (`osrm`, `openrouteservice`, `graphhopper`). Must implement a provider-independent adapter layer defaulting safely to `disabled`/`unconfigured` unless operator env vars are configured.
2. **Road Closure / Obstruction Registry:** No `road_closures` table, ingestion, or verification model exists (`blocked-roads` was explicitly marked unavailable).
3. **Hospital / Shelter / Facility Feeds:** Zero hospital or shelter datasets exist in backend (`hospitals`/`shelters` remain unconfigured/external unless operator supplies coordinates explicitly).
4. **DEM / Elevation / Traffic / Live Team GPS Feeds:** Absent in local data (`FloodWeatherInputs` already documents missing DEM/river gauge data); Phase 4 must never fabricate elevation, road speeds, live traffic, or vehicle tracking.
5. **Map Polyline / Segment Layers:** `SharedMap.tsx` lacks `LineString` route layers, alternative comparison selection, closure/obstruction pins, and per-segment click selection.
6. **Cross-Client Contract:** `shared/contracts/route.v1.json` does not exist yet.

---

## 3. Proposed Phase 4 Architecture
1. **Provider Interface (`backend/app/routing/providers.py`):**
   - `RoutingProvider` protocol supporting `OsrmRoutingProvider` (HTTP `/route/v1/`, no avoidance polygon enforcement), `OpenRouteServiceProvider` (HTTP `/v2/directions/`, supports `avoid_polygons`), and fail-closed `DisabledRoutingProvider` (`unconfigured`).
   - Strict SSRF guard: provider base URLs come ONLY from `Settings` (validated HTTP/HTTPS, never user-supplied request URLs).
2. **Database & Contracts (`20261206_0014_safe_routing.py`, `shared/contracts/route.v1.json`):**
   - Add `road_closures` (verified/reported road obstructions with geometry, severity, source, observation/expiry timestamps, org scope) and `route_assessments` (audited advisory route evaluations optionally linked to `rescue_task_id`).
3. **Deterministic Segment Risk & Alternative Evaluator (`backend/app/routing/risk_evaluator.py`, `methodology.py`):**
   - Split routes into sub-segments; perform true geometric point-to-segment distance and segment-to-polygon intersection tests against verified closures, unverified reports, verified/corroborated flood incidents, satellite flood extents, and Flood Intelligence predictions.
   - Keep `verified_road_impact`, `reported_obstruction`, `predicted_flood_risk`, `nearby_hazard_unconfirmed`, `insufficient_data`, and `no_observed_hazard` strictly distinct.
   - Aggregate segments into honest classifications (`blocked_or_confirmed_affected`, `high_risk`, `elevated_risk`, `lower_observed_risk`, `insufficient_data`) and rank alternatives on risk/completeness trade-offs rather than shortest distance alone.
4. **FastAPI Routes (`backend/app/api/routes/routing.py`):**
   - Provider readiness, route calculation/comparison, assessment detail/history (org-scoped for rescue tasks/team destinations; redacted/bounded public route planning excluding private team coordinates/contacts), and road closure reporting/verification/resolution endpoints protected by RBAC, rate limiting, and coordinate validation.
5. **Map & Dashboards:**
   - Extend `@resqnet/web-geospatial` `SharedMap.tsx` cleanly with route/segment/closure/waypoint layers and segment inspection callbacks + unit tests.
   - Enable `/routes` (`Safe Route Planning`) in `apps/main-web`.
   - Integrate advisory Task Route Planning & Road Closure reporting into `apps/rescue-dashboard` (`OperationsView` / `SafeRoutingPanel`), strictly advisory with zero auto-dispatch.

## 4. Provider Licensing & Attribution Summary
- **OSRM (`RESQNET_ROUTING_PROVIDER=osrm`):** BSD-2-Clause software; underlying OSM map data requires `© OpenStreetMap contributors` (ODbL). Default public router is unsuitable for high-rate production dispatch (self-hosted OSRM instance recommended).
- **openrouteservice (`RESQNET_ROUTING_PROVIDER=openrouteservice`):** Requires server-side API key (`RESQNET_ROUTING_API_KEY`); rate-limited per plan; attribution `© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors`.
