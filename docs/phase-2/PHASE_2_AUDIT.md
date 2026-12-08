# PHASE 2 — FLOOD INTELLIGENCE AUDIT

**Repository Baseline:** `HEAD = 728c82c0852315d66199602d760eb4d0151fde0b` (`git diff --cached --name-only` empty)  
**Alembic Head:** `20261207_0017 (head)` (with Phase 2 migration at `20261206_0012_flood_risk_assessments.py`, revising `cdc98fdc5093`)  
**Previous Phase 2 Baseline Notes:** [flood-intelligence-audit.md](file:///e:/project/RESQNET-AI/docs/phase-2/flood-intelligence-audit.md)

## 1. Inspected Components & Verified Implementation

### Backend (`backend/app/flood/`, `backend/app/weather/`, `backend/app/api/routes/flood.py`)
- **Domain Modules:** `backend/app/flood/schemas.py`, `methodology.py`, `repository.py`, `service.py`, `__init__.py`.
- **Database Model & Migration:** `FloodRiskAssessmentModel` (`flood_risk_assessments`) in [models.py](file:///e:/project/RESQNET-AI/backend/app/core/models.py) and [20261206_0012_flood_risk_assessments.py](file:///e:/project/RESQNET-AI/backend/migrations/versions/20261206_0012_flood_risk_assessments.py) with indexes on `area_key`, `latitude`, `longitude`, `risk_level`, `calculated_at`, `created_at`, plus composite `(area_key, calculated_at)` and `(risk_level, calculated_at)`.
- **Reused Infrastructure:**
  - `WeatherService` + `OpenMeteoProvider` (`backend/app/weather/`) with 24h trailing precipitation (`past_hours=24`), hourly peak intensity, 6h/12h forecast horizons, 60s LRU/TTL cache, and timeout/rate-limit/malformed error handling.
  - `list_events()` (`backend/app/events/`) and `list_sources()` (`backend/app/sources/`) for GDACS, NASA EONET, and USGS hazard records.
  - `SqlAlchemyIncidentRepository.list_public()` (`backend/app/incidents/`) for precision-reduced `flood` / `urban_waterlogging` public reports without reporter PII.
  - `SatelliteFloodExtentModel` via `_find_satellite_evidence_for_point()` (`backend/app/risk_engine/service.py`).
  - `SqlAlchemyAlertRepository` (`backend/app/notifications/`) & `AuditEventModel` (`backend/app/core/models.py`).

### Main Dashboard (`apps/main-web`)
- Route `#/flood` in `nav.ts` and `RootApp.tsx`.
- [floodIntelligence.ts](file:///e:/project/RESQNET-AI/apps/main-web/src/lib/floodIntelligence.ts), [useFloodIntelligence.ts](file:///e:/project/RESQNET-AI/apps/main-web/src/data/useFloodIntelligence.ts), and [FloodIntelligencePage.tsx](file:///e:/project/RESQNET-AI/apps/main-web/src/pages/FloodIntelligencePage.tsx) integrated with `SharedMap` (`@resqnet/web-geospatial`).

## 2. Audit Findings & Defects Resolved

1. **Known Failing Test (`test_flood_api_end_to_end_persistence_rbac_and_alert_fencing`):**
   - Root cause: Test pinned `NOW = 2026-12-06T18:00:00Z` on seeded events/incidents and `WeatherService`, but omitted overriding FastAPI dependency `get_flood_now`. Once wall-clock time passed >12h beyond `NOW`, `INCIDENT_LOOKBACK_HOURS = 12` excluded the seeded verified incident, reducing `usable_weight` from `0.30` to `0.15` (`confidence_score = 0.1975` -> `"insufficient"` instead of `"low"`). Fixed by binding `app.dependency_overrides[get_flood_now] = lambda: NOW`.
2. **Duplicate & Rejected Event Guard Missing in `methodology.py` & `service.py`:**
   - `_event_signal` and `list_zones` previously counted rejected events or confirmed/suspected duplicates (`duplicate.status`). Added explicit filtering of `rejected`, `confirmed`/`suspected` duplicates, and identical `(hazard, lat3, lon3, title)` fingerprints in `methodology.py` and `service.py`, plus `inc.id` deduplication in `_incident_signal`.
3. **Domain-Level Negative/Non-Finite Rainfall Validation Missing in `assess_flood_risk`:**
   - Added explicit finite non-negative validation across all rainfall fields inside `assess_flood_risk` (`ValueError`) even when called directly outside `OpenMeteoProvider`.
4. **Antimeridian Pagination Defect in `FloodRepository.list_assessments`:**
   - Replaced post-pagination Python filtering when `bounds[0] > bounds[2]` with SQL `or_(longitude >= west, longitude <= east)` so `total` and `limit`/`offset` match across the antimeridian.
5. **Main Dashboard Workflow Completeness (`FloodIntelligencePage.tsx` & `useFloodIntelligence.ts`):**
   - Added Risk-Level Distribution summary across active zones (`computeFloodRiskDistribution`), Area Assessment History fetching/display (`GET /flood/assessments/{area_key}/history`), and RBAC-gated Snapshot Persistence (`POST /flood/assessments`) + Advisory Alert Threshold Evaluation (`POST /flood/alerts/evaluate`).
6. **Administrator Role Parity (`backend/app/api/routes/flood.py`):**
   - Added `administrator` to `POST /flood/assessments` and `POST /flood/alerts/evaluate` (and `coordinator` to `POST /flood/assessments`) while preserving strict `401`/`403` isolation for unauthenticated/citizen/verifier gates.
