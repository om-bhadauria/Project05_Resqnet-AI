# Phase 2 — Flood Intelligence Repository & Architecture Audit

**Date:** 2026-12-06  
**Repository Baseline:** `main` @ `728c82c0852315d66199602d760eb4d0151fde0b`  
**Audit Scope:** Read-only code, schema, contract, and frontend workspace inspection across `backend/`, `apps/main-web/`, `packages/web-geospatial/`, `shared/contracts/`, and `.env.example`. (No secrets read from `.env`; no production DB or `F:\RESQNET-DATA` touched.)

---

## 1. What Already Exists

### Backend
- **Application Core & Database (`backend/app/core/`):**
  - FastAPI modular monolith (`backend/app/main.py`) with `Database` session/transaction wrappers (`SQLAlchemy 2.0.48`), normalizing PostgreSQL URLs to `postgresql+psycopg://` (`psycopg 3.3.2`) and supporting local SQLite (`resqnet-local.db`).
  - Rate-limiting & size-capping ASGI middleware (`backend/app/api/middleware.py`) and strict role-based auth (`require_roles`, `get_current_user_optional` in `backend/app/api/dependencies.py`).
- **Official Disaster Events (`backend/app/events/`, `backend/app/ingestion/`):**
  - `DisasterEventModel` (`disaster_events`) & `EventSourceRecordModel` (`event_source_records`) store canonical ingested events from GDACS, NASA EONET, and USGS, including `flood`, `cyclone`, and `severe_storm` records with source provenance, payload hashes, duplicate status, and WGS84 coordinates.
  - `GET /api/v1/events` supports `hazard`, `bbox` (including antimeridian wrapping), `provider_id`, `country`, `severity`, `occurred_from`, `occurred_to`, `verification_status`, and pagination.
- **Public & Operational Incidents (`backend/app/incidents/`):**
  - `IncidentModel` (`incidents`) stores `flood` and `urban_waterlogging` reports with strict separation between `verification_status` (`unverified`, `under_review`, `corroborated`, `verified`, `rejected`), `observed_status`, `estimated_risk`, and `is_demo`.
  - `SqlAlchemyIncidentRepository.list_public()` returns precision-reduced public projections without reporter PII.
- **Weather Context (`backend/app/weather/`):**
  - `OpenMeteoProvider` (`https://api.open-meteo.com/v1/forecast`, keyless) + `WeatherService` + TTL/LRU `WeatherContextCache` (60s TTL, 128 entries, ~110m rounding) exposed via `GET /api/v1/weather/context`.
  - Returns `WeatherCurrent` (`precipitation_mm`, `rain_mm`, `showers_mm`, `temperature_c`, `relative_humidity_percent`, `wind_speed_kmh`, `wind_gusts_kmh`, `cloud_cover_percent`, `weather_code`), `WeatherForecast` (6h precipitation sum + probability), `freshness` (`current`, `stale`, `unavailable`), and `WeatherProvenance`.
- **Rule-Based Point & Polygon Risk (`backend/app/risk_engine/`):**
  - `GET /api/v1/risk/assessments` serves persisted `SatelliteFloodExtentModel` rows (if any) or 4 static Bengaluru `DEMO_RISK_POLYGONS`.
  - `GET /api/v1/risk/assessments/point` implements `flood-rules-v0.1` (weather + public incidents) and `flood-rules-v0.2-evidence-backed` (adds overlapping `SatelliteFloodExtentModel` evidence), returning a GeoJSON `FeatureCollection` with normalized factor weights and contributions.
- **Satellite Catalog & Processing Foundation (`backend/app/satellite/`):**
  - Catalog adapters for `copernicus_cdse` (OAuth2), `asf` (public SAR search), and `mpc` (public STAC search), plus real local optical Sentinel-2 L2A (`processing.py`) and SAR Sentinel-1 GRD (`sar.py`) raster pipelines, GeoJSON export (`geojson.py`), storage bounds (`F:\RESQNET-DATA`), and ORM tables (`satellite_aois`, `satellite_products`, `satellite_acquisitions`, `satellite_processing_jobs`, `satellite_analysis_results`, `satellite_flood_extents`).
- **Alerts & Notifications (`backend/app/notifications/`, `backend/app/api/routes/alerts.py`):**
  - Manual workflow (`draft -> approved -> processing -> sent / partially_delivered / failed`) enforcing role gates (`coordinator` / `rescue_operator` / `administrator`), eligible supporting incident (`corroborated` / `verified`), `is_simulation` fencing, `AuditEventModel` logging, and `MockNotificationProvider` default (`notifications_enabled=False`).

### Frontend (`apps/main-web` & `packages/web-geospatial`)
- **Sidebar Placeholder:** `apps/main-web/src/lib/nav.ts` already defines `"flood"` (`"Flood Intelligence"`) under `"Monitoring & Intelligence"`, currently disabled (`path: ""`).
- **Map Engine (`packages/web-geospatial/src/components/SharedMap.tsx`):** Reusable MapLibre GL JS component supporting `mercator`/`globe` projections, keyless basemaps (`default`, `satellite`, `terrain`), clustered official markers (`markers`), citizen incident markers (`incidents`), polygon `riskZones`, popup tooltips, cursor telemetry, AOI drawing, and `onLocationPick`.
- **Existing Sibling Workspaces:** `WeatherPage.tsx`, `RiskAnalysisPage.tsx`, `HazardMonitoringPage.tsx` (`/earthquake`, `/cyclone`, `/wildfire`), `SatellitePage.tsx`, and `SourcesPage.tsx` establish shared design tokens, UTC formatting, missing-input panels, and safety disclaimers.

### Infrastructure & Migrations
- 11 Alembic migrations in `backend/migrations/versions/` ending at head `cdc98fdc5093`, supporting SQLite (`batch_alter_table`) and PostgreSQL (`postgresql+psycopg`).
- Pinned dependencies in `backend/requirements.txt`: `fastapi==0.162.0`, `SQLAlchemy==2.0.48`, `alembic==1.18.4`, `httpx==0.28.1`, `psycopg[binary]==3.3.2`, `rasterio==1.5.2`, `pytest==9.1.1`.

---

## 2. What Is Partially Implemented vs. Missing

| Area | Current State | Phase 2 Gap |
| --- | --- | --- |
| **Persistent Risk Model** | No `RiskAssessmentModel` / `flood_risk_assessments` table exists in `backend/app/core/models.py`; point assessments are stateless and demo polygons are hardcoded lists. | Need an additive, reversible `FloodRiskAssessmentModel` (storing area geometry/point, risk level, risk score, independent confidence, timestamps, source IDs, freshness, weather inputs, contributing factors, missing inputs, limitations, and history) + graceful degradation if migration is not yet applied to an environment. |
| **Rainfall & Past Accumulation** | `OpenMeteoProvider` fetches current instantaneous values + 12h hourly forecast (`_forecast_window` sums 6h). | Missing `past_hours=24` recent accumulated rainfall (`past_24h_precipitation_mm`), peak hourly rainfall intensity (`mm/h`), extended 12h forecast metrics, weather warning flags, and explicit separation of recent-past vs current vs forecast data kinds. |
| **Risk Methodology & Categories** | `risk_engine` supports `high`, `elevated`, `lower`, `unknown` using only current rainfall, 6h forecast, incidents, and optional satellite extents. | Phase 2 requires `low`, `moderate`, `high`, `critical`, `insufficient_data`, independent numeric `confidence_score` + `confidence_level`, explicit incorporation of 24h accumulated rainfall, peak intensity, official flood disaster events, verified citizen incidents, and satellite extents, plus explicit listing of unconfigured inputs (elevation, slope, drainage, river gauges). |
| **Satellite Processing Runtime** | Raster/SAR algorithms exist in `backend/app/satellite/processing.py` & `sar.py`, but `app.state.satellite_processing_engine` is `None` in HTTP startup (`main.py:262`), `satellite_provider` defaults to `disabled`, and `POST /jobs/{id}/start` returns `blocked` (`processor_unavailable`). | Must cleanly surface real DB `SatelliteFloodExtentModel` records if present, report `satellite_status` & HTTP processor unavailability honestly (`catalog_only` / `processor_unavailable`), and **never** invent flood extent polygons or fake imagery. |
| **Flood Intelligence API** | `/api/v1/risk/assessments*` serves legacy v0.1/v0.2 point cell & Bengaluru demo polygons. | Need dedicated `/api/v1/flood/*` routes: overview summary, monitoring zones (preserving real satellite extents vs labeled heuristic reference cells), area/point risk assessment (`assess`), persisted assessment history (`GET/POST /flood/assessments`), flood source readiness (`GET /flood/sources`), and operator threshold evaluation (`POST /flood/alerts/evaluate`). |
| **Main Dashboard Flood UI** | `Flood Intelligence` nav item is disabled (`path: ""`). | Enable `/flood` (`FloodIntelligencePage`), integrating Overview KPIs, Interactive Flood Map (observed flood events + public flood incidents + clearly separated risk cells/satellite extents + legend + layer toggles), Area Details panel, and Data Quality/Limitation cards. |
| **Alert Threshold Integration** | Alerts require a `corroborated`/`verified` supporting incident or manual draft; no flood-risk threshold evaluator exists. | Add configurable threshold evaluation (`flood_alert_*` settings) that explains threshold crossings, deduplicates candidates, logs `AuditEventModel`, requires authenticated operator role + verification gate, and never auto-dispatches notifications. |

---

## 3. Reusable Modules & Proposed Boundaries

- **Reuse directly:**
  - `WeatherService` & `OpenMeteoProvider` (`backend/app/weather/`) — extend compatibly with `past_hours=24` accumulation & peak intensity without breaking `GET /api/v1/weather/context`.
  - `SqlAlchemyIncidentRepository.list_public()` (`backend/app/incidents/`) and `list_events()` (`backend/app/events/`) — reuse for observed flood incidents and GDACS/EONET/USGS flood events without duplicating event/incident tables.
  - `SatelliteService` / `SatelliteFloodExtentModel` (`backend/app/satellite/`) — inspect persisted extents & provider registry readiness without altering `F:\RESQNET-DATA` or auto-downloading imagery.
  - `SqlAlchemyAlertRepository` / `AuditEventModel` (`backend/app/notifications/`, `backend/app/core/models.py`) — integrate threshold evaluation safely with strict manual approval fences.
  - `SharedMap` (`packages/web-geospatial/`) — extend with optional zone click callback & `critical`/`insufficient_data` color mapping rather than building a second map component.
- **Keep isolated:**
  - New domain module `backend/app/flood/` (`schemas.py`, `methodology.py`, `repository.py`, `service.py`) + router `backend/app/api/routes/flood.py`.
  - Preserve existing `/api/v1/risk/*` (`risk_engine`), `/api/v1/weather/context`, and Phase 1 `/api/v1/ingestion/refresh*` contracts unchanged for full backward compatibility.

---

## 4. External Services Requiring Configuration & Honest Non-Claims

1. **Open-Meteo (`https://api.open-meteo.com/v1/forecast`):** Keyless and enabled by default (`RESQNET_WEATHER_PROVIDER=open_meteo`); outputs are gridded NWP model context, **not** calibrated physical rain-gauge station telemetry.
2. **Optional Keyed Weather / River-Gauge APIs (`WEATHER_API_KEY`):** Currently no keyed external station API is integrated; if `WEATHER_API_KEY` is unset, `flood/sources` must explicitly report keyed gauge/warning feeds as `unconfigured` (and if configured in env without an active adapter, report `not_implemented`).
3. **DEM Terrain / Slope / Hydrological River Network / Municipal Drainage Datasets:** Not present in this repository or local PostgreSQL/SQLite; every assessment must record these in `missing_inputs` rather than fabricating terrain weights.
4. **Live Satellite Raster Processing (`copernicus_cdse` / `asf` / `mpc`):** HTTP API runtime leaves `satellite_processing_engine = None` and `RESQNET_SATELLITE_PROVIDER=disabled` by default. Flood extents appear **only** when persisted `SatelliteFloodExtentModel` rows exist; otherwise the map and API state `"No validated satellite flood extent is available for this area"`.
