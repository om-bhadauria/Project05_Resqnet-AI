# RESQNET-AI Comprehensive Core Feature Audit

- **Audit date:** 2026-11-01
- **Repository:** `E:\project\RESQNET-AI`
- **Scope:** Main website, FastAPI backend and data layer, citizen Flutter app, rescue dashboard, and the four cross-application workflows requested.
- **Mode:** Read-only source and artifact inspection. No application source, database, migration, APK, screenshot, report, or test was modified. No provider feed was fetched, no SMS/notification was sent, no rescue assignment was created, and no Git write was performed.

This document records what is actually implemented, what is only represented in the UI, and what is absent. A page, button, route, or table is not treated as completion evidence by itself. Every status below is supported by the cited source or by a test/build result recorded in the final section.

---

## 1. Executive summary

RESQNET-AI is currently **two working products joined by one backend**, not a completed three-application platform:

1. A **read-only global disaster-intelligence website** that displays official provider records on an immersive MapLibre globe and map, with filters, provenance, freshness, and a manual ingestion-refresh control.
2. An **incident-verification and rescue-coordination console** (the "rescue dashboard") that consumes citizen reports and lets a verifier promote or reject them and an operator assign teams and move task status.

The citizen Flutter app is a **single-screen reporting client** with a real login-and-submit path, but every report it creates is hard-coded as demo data. There is **no satellite or flood-detection pipeline** of any kind: no Sentinel-1/Sentinel-2 acquisition, no Copernicus integration, no flood-extent extraction, no permanent-water masking, no terrain filtering, no exposure model, and no satellite confidence or report generation. Satellite basemaps, official GDACS flood event records, synthetic risk polygons, and a weather-plus-incident point heuristic are the only flood-adjacent capabilities, and none of them is satellite flood detection.

The most consequential gaps are:

- **Satellite/flood intelligence is absent**, not partially built.
- **Citizen reports are permanently demo-flagged** in the backend (`is_demo=True`, `source="citizen_report_demo"`), so the "Live" app does not create operational reports.
- **The main website is not connected to incidents, rescue, risk, weather, or audit**, and has no authentication.
- **Manual refresh is an unauthenticated write-capable endpoint** that can trigger real provider ingestion.
- **No notification, alert-delivery, registration, scheduler, analytics, reports, routes, hospitals, shelters, or resources capability exists.**
- **The rescue dashboard has no automated tests**, and its session is memory-only.

---

## 2. Repository and runtime inventory

| Area | Location | Technology | Runtime evidence |
|---|---|---|---|
| Main website | `apps/main-web` | React 19, Vite 7, strict TypeScript, MapLibre GL 6.16, Leaflet 1.9 (legacy) | `npm test` 224 pass; `tsc --noEmit` pass |
| Rescue dashboard | `apps/rescue-dashboard` | React 19, Vite 7, strict TypeScript | `tsc --noEmit` pass; no test script |
| Citizen mobile | `apps/citizen-mobile` | Flutter/Dart, Android Live + Demo flavors | 20 tests pass with Flutter 3.35.7 |
| Backend | `backend` | FastAPI 0.162, SQLAlchemy 2.0, Alembic, SQLite/PostgreSQL | 215 pass, 3 skipped, 1 known time-dependent failure |
| Shared contracts | `shared/contracts` | 10 JSON Schema v1 documents | Inspected |
| Evidence | `artifacts` | APKs, screenshots, phase reports | Two APKs present; overview screenshots present |

Backend dependencies are pinned in `backend/requirements.txt`: FastAPI, Uvicorn, pytest, httpx, SQLAlchemy, Alembic, and `psycopg[binary]`. There is no authentication library, scheduler, queue, object-storage client, geospatial raster library (`rasterio`, `rioxarray`, `GDAL`), Sentinel/Copernicus client, notification provider, or analytics stack. There is no CI configuration, Dockerfile, or deployment manifest in the repository.

---

## 3. Main website audit

### 3.1 Routing and navigation reality

`apps/main-web/src/lib/nav.ts:68-73` enables exactly four paths:

```ts
"/overview", "/map", "/events", "/sources"
```

`/geospatial` is also routable as an internal alias of the same map engine (`nav.ts:288-294`, `RootApp.tsx`), but it is not a separate nav entry. Every other nav item is rendered as a disabled placeholder with a message saying the module is not implemented in this phase (`nav.ts:120-258`). Selecting it shows `MODULE_UNAVAILABLE_MESSAGE` ("This module is planned but not yet available.") rather than navigating (`nav.ts:273-286`).

There is **no login, registration, session, role gate, or protected route** anywhere in the routed main website. `main.tsx` mounts only `RootApp`; the 2,114-line legacy `App.tsx` is not mounted, so its citizen login, incident submission, weather card, and old map are dead runtime code.

### 3.2 Module-by-module result

| # | Module | UI in routed app | Backend API | Persistence | Real data | Verdict |
|---|---|---|---|---|---|---|
| 1 | Overview / immersive globe | Yes | Events, hazards, sources, health, refresh status | Read-only event tables | Official provider records when ingested | Functional read-only overview; partial platform feature |
| 2 | Global Disaster Map | Yes | Events, hazards, sources | Read-only | Official provider records | Functional read-only map; no analysis |
| 3 | Disaster Events | Yes | `GET /events`, `GET /events/{id}` | `disaster_events`, `event_source_records` | Yes | Functionally complete for browsing |
| 4 | Data Sources | Yes | `GET /sources`, refresh status/start | `data_sources`, `refresh_jobs` | Yes (health metadata) | Functional; refresh security gap |
| 5 | Weather Intelligence | No (disabled nav) | `GET /weather/context` | No persistence (bounded cache) | Open-Meteo model data | Backend only; no routed UI |
| 6 | Cyclone Monitoring | No | No cyclone-specific API | Generic event rows only | GDACS TC records may appear | No module; incidental data only |
| 7 | Earthquake Monitoring | No | No dedicated API | Generic event rows only | USGS records may appear | No module; incidental data only |
| 8 | Flood Intelligence | No | Point-risk and synthetic area-risk APIs | Static code-defined polygons | Synthetic polygons + weather | No module; demo heuristic only |
| 9 | Wildfire Monitoring | No | No dedicated API | Generic event rows only | EONET/GDACS records may appear | No module; incidental data only |
| 10 | Satellite Intelligence | No | None | None | None | Not started |
| 11 | AI Risk Analysis | No | Rule-based point risk | No model or assessment table | Weather + incidents; synthetic | No AI/ML; backend demo only |
| 12 | Incident Management | No main-web route | Incident APIs exist | `incidents`, `audit_events` | Demo-flagged citizen reports | Handled only in rescue dashboard |
| 13 | Rescue Teams | No | Rescue APIs exist | Teams/tasks/assignments | Demo teams and tasks | Handled only in rescue dashboard |
| 14 | Safe Route Planning | No | None | None | None | Not started |
| 15 | Hospitals & Medical | No | None | None | None | Not started |
| 16 | Shelters & Safe Zones | No | None | None | None | Not started |
| 17 | Emergency Resources | No | None | None | None | Not started |
| 18 | Analytics & Insights | No | None | None | None | Not started |
| 19 | Reports & History | No | None | None | None | Not started |
| 20 | Audit Trail | No | Incident/task audit endpoints | `audit_events` | Real audit rows for incidents/tasks | Data exists; no global page |

### 3.3 Working modules in depth

**Overview (`apps/main-web/src/pages/OverviewPage.tsx`, 1,249 lines).** A full-screen MapLibre globe centered on Asia/India with basemap switching, event filters, a timeline, layer controls, area-of-interest drawing, search, a floating toolbar, a bottom dock, a context panel, recent-record cards, and a data-provenance panel. It loads its data from `AppDataProvider` (`apps/main-web/src/data/AppDataContext.tsx`), which requests health, hazards, sources, events (up to three pages of 200), and refresh status. It does **not** request weather, risk, incidents, rescue, or satellites. The globe is real MapLibre (`projection: globe`), not an image, and landing zoom is responsive (`lib/overview.ts`). The initial landing is marker-free by design. Tests: `overview.test.mjs` (6), `render.test.mjs` (25), `viewModel.test.mjs` (30), among others.

**Global Disaster Map (`apps/main-web/src/pages/GeospatialPage.tsx`, 1,315 lines).** A MapLibre workspace with reference basemaps, event layers and clusters, hazard/freshness/scope filters, map search, a legend, event detail, and rectangle/polygon AOI drawing. `/map` and `/geospatial` both render it with `global`/`legacy` variants. The AOI is explicitly drawing context only: it is not saved, not sent to the backend, and not an analysis result, flood extent, or evidence (`apps/main-web/src/lib/geospatial.ts:353`). Tests: `geospatial.test.mjs` (12), `mapUi.test.mjs` (9), `mapSearch.test.mjs` (8), `clusters.test.mjs` (8), `mapBounds.test.mjs` (2).

**Disaster Events (`apps/main-web/src/pages/EventsPage.tsx`, 594 lines).** Freshness views, hazard/freshness/provider/text/scope filters, search, pagination, event detail, shareable URLs, and provenance. Event detail shows hazard, freshness, verification, duplicate status, location, provider timestamps, provider impact, timeline, licence/attribution, and raw attributes (`components/EventDetail.tsx`). There is no event verification action, no weather card, no risk card, and no incident action. Tests: `eventDetail.test.mjs` (11), `format.test.mjs` (10), `router.test.mjs` (6), plus render/view-model coverage.

**Data Sources (`apps/main-web/src/pages/SourcesPage.tsx`, 255 lines).** Provider registry cards, health counters, licensing note, an explicit "no scheduler" statement, and a manual refresh panel that starts a job and polls status. The backend route `POST /api/v1/ingestion/refresh` has **no authentication dependency** (`backend/app/api/routes/refresh.py:66-83`); it is protected only by an in-process rate limit, single-flight, and a 30-second cooldown. Tests: `refresh.test.mjs` (23), `api.test.mjs` (17).

### 3.4 Features that exist only in source, not at runtime

- `apps/main-web/src/App.tsx` (2,114 lines): legacy citizen login, incident submission, Leaflet map, weather context card, and point-risk card. It is imported by nothing; `main.tsx` mounts only `RootApp`. This is dead runtime code, although pure helpers it imports (`incidentState.ts`, `pointRiskState.ts`) have tests.
- `apps/main-web/src/PointRiskCard.tsx`: a complete point-risk display component, but no routed page imports it. The only importer is the unmounted legacy `App.tsx`.
- `apps/main-web/src/pages/MapPage.tsx` (792 lines) and `components/MapCanvas.tsx`: legacy Leaflet map, not routed.
- The main website therefore has **no visible weather, risk, incident, rescue, or audit surface**, even though the backend and unmounted components exist.

### 3.5 Main-website API and behavior limits

`apps/main-web/src/lib/api.ts` is a typed client with a 12-second timeout, two retries for GET, zero POST retries, response-envelope validation, in-flight request deduplication, and classified errors. It sends no `Authorization` header and has no token/session concept. The app is read-only apart from the manual refresh POST. In showcase mode (`AppDataContext`), zero backend requests are made and bundled fixtures are used.

Bugs and limitations found:

- Refresh can be triggered by any client because the endpoint is unauthenticated.
- The app cannot display citizen incidents, verification state, rescue tasks, or audit even though the data exists.
- The map's AOI cannot be analyzed or persisted, so it cannot become a satellite/flood analysis boundary.
- No pagination beyond the event fetch loop's three pages (600 records) for the global overview.
- No route-level authorization, because there are no authenticated routes.

---

## 4. Backend, data, and security audit

### 4.1 Architecture

FastAPI app factory in `backend/app/main.py`, API prefix `/api/v1`, SQLAlchemy 2.x sessions, Alembic migrations, and Pydantic response envelopes. Domain modules: `auth`, `incidents`, `events`, `hazards`, `sources`, `ingestion`, `refresh` (inside ingestion), `rescue_coordination`, `risk_engine`, `weather`. `satellite` and `notifications` exist only as directories containing `.gitkeep`.

Middleware: rate limiting, request-body size limit, structured server-error handling, CORS with explicit origins, and request IDs (`main.py:127-131`). Lifespan performs refresh-job recovery and optional demo seeding. There is no scheduler, queue, worker process, cache server, object storage, or outbound notification client.

### 4.2 Database models and migrations

`backend/app/core/models.py` defines:

- `organizations`, `users`
- `incidents`
- `rescue_teams`, `rescue_tasks`, `rescue_task_assignments`
- `audit_events`
- `data_sources`, `refresh_jobs`
- `disaster_events`, `event_source_records`

Four migrations exist (`backend/migrations/versions`): initial workflow schema, hazard-neutral events, ingestion health/attributes, and refresh jobs. There is **no** table for satellite scenes, imagery, flood extents, water masks, weather observations, risk assessments, alerts/notifications, shelters, hospitals, routes, resources, reports, analytics, sessions, refresh tokens, or event-verification history.

`organizations`/`users`/`incidents`/rescue/audit tables implement the operator workflow. `disaster_events` and `incidents` are deliberately separate: events are provider-ingested canonical records; incidents are citizen reports with organization, reporter, verification, and audit. There is no conversion or foreign key between an event and an incident.

### 4.3 Route and authorization matrix

| Route | Auth | Notes |
|---|---|---|
| `GET /health`, `GET /hazards` | Public | Informational |
| `GET /events`, `GET /events/{id}` | Public | Read-only canonical events |
| `GET /sources`, `GET /sources/{id}` | Public | Read-only registry |
| `POST /auth/login` | Public | Only auth route; no register/refresh/logout |
| `GET /incidents` | Public | Rejected incidents hidden |
| `GET /incidents/{id}` | Public | Coarse/approximate public projection |
| `GET /incidents/review-queue` | verifier, rescue_operator | Organization-scoped |
| `GET /incidents/{id}/timeline` | verifier, rescue_operator | Organization-scoped |
| `POST /incidents` | citizen | Organization from server-side user |
| `POST /incidents/{id}/verification` | verifier | State machine + audit |
| `PATCH /incidents/{id}/observed-status` | verifier, rescue_operator | State machine + audit |
| `GET /incidents/{id}/audit` | verifier, rescue_operator | Organization-scoped |
| `GET /rescue-teams`, `/rescue-tasks` | rescue_operator | Organization-scoped |
| `POST /rescue-tasks` | rescue_operator | Incident must belong to org |
| `POST /rescue-tasks/{id}/assignments` | rescue_operator | Available org team only |
| `PATCH /rescue-tasks/{id}/status` | rescue_operator | State machine; releases team on close |
| `GET /rescue-tasks/{id}/assignments`, `/audit` | rescue_operator | Organization-scoped |
| `GET /weather/context` | **Public** | Rate-limited; external provider call |
| `GET /risk/assessments`, `/risk/assessments/point` | **Public** | Rate-limited; point route calls weather |
| `GET /ingestion/refresh/status`, `GET /ingestion/refresh` | **Public** | Read-only job views |
| `POST /ingestion/refresh` | **Public** | **Can trigger real provider ingestion** |
| `GET /ingestion/refresh/{id}` | **Public** | Read-only |

### 4.4 Authentication and authorization

`backend/app/auth/security.py` and `backend/app/auth/service.py` implement scrypt password hashing and HMAC-SHA256 bearer tokens carrying `sub` and `exp`; comparison is constant-time, unknown users traverse a dummy hash to reduce timing leakage, and inactive users are rejected. `require_roles` returns 403 for authenticated users with the wrong role. There is no registration, refresh token, logout/revocation list, password reset, MFA, or account administration.

Organization isolation is enforced in the incident and rescue repositories by requiring the actor's `organization_id` when reading or mutating organization-scoped data, and it is covered by `test_verification_console.py` (4 tests) and incident/rescue API tests. Public incident reads intentionally cross the organization boundary but return a reduced projection.

### 4.5 Public privacy projection

`backend/app/incidents/public_view.py` is the privacy boundary for the public incident feed:

- Unverified and under-review coordinates are rounded to **2 decimals (~1,100 m)**.
- Corroborated/verified coordinates are rounded to **3 decimals (~110 m)**.
- Free-text descriptions and precise labels are replaced with category-based summaries; rejected incidents are excluded by the repository.
- `data_classification` is `"demo"` when `is_demo` is true.

This is precision reduction, not anonymization. A 110 m radius can still identify a building or household in dense areas, and repeated reports can be correlated. The public feed is currently unused by any routed main-web page, so the exposure is limited to the API.

### 4.6 Official event ingestion

Three adapters are registered (`backend/app/ingestion/registry.py`): GDACS, NASA EONET, and USGS. `IngestionService` (`backend/app/ingestion/service.py`) owns provider isolation, source registration, per-record savepoints, canonical validation, idempotent upsert, content hashing, and health counters. A provider failure does not stop the others; one invalid record is rejected without losing valid records; a transaction failure is recorded in a fresh transaction. Same-provider records are idempotent on `(source_id, external_event_id)`. Cross-provider near-matches within 50 km and 6 hours are flagged `suspected` but never merged (`backend/app/events/dedupe.py`).

Provenance and freshness are strong: event source records store provider, external ID, URL, severity, status, retrieval time, provider update time, attribution, licence, raw reference, payload hash, and attributes. Event freshness uses **only provider-supplied update timestamps**; retrieval time is deliberately excluded, and missing provider timestamps produce `unknown`, never `current` (`events/repository.py`). Events are stale after 360 minutes; sources default to 1,440 minutes without an expected interval (`core/freshness.py`).

Ingestion is **manual only**. `backend/app/ingestion/refresh.py` explicitly implements no scheduler, no polling, no arbitrary-URL input, one active job via a unique `active_key`, a 30-second post-run cooldown, a single worker thread, per-provider progress, and startup recovery of interrupted jobs. `test_refresh_phase1c2.py` has 18 tests.

### 4.7 Event verification and event audit

There is **no event verification workflow**. `create_event` refuses any starting verification status other than `unverified` or `unknown`; `upsert_event` preserves verification and duplicate state; no route mutates an event's verification status; no event audit table or timeline exists. The verification/audit machinery applies to **citizen incidents**, not official events. This is a deliberate separation, but it means the "Data verification" expectation for official events is not implemented beyond provenance and freshness.

### 4.8 Citizen incidents

`POST /incidents` requires a citizen bearer token, derives organization/reporter/timestamps server-side, validates category and descriptions, starts `unverified`, and writes an `incident.created` audit event. However, `backend/app/incidents/repository.py:139-141` hard-codes:

```python
verification_status=VerificationStatus.unverified.value,
source="citizen_report_demo",
is_demo=True,
```

Every report is therefore demo data, including reports from the "Live" Flutter build. There are no attachments, idempotency keys, duplicate detection, notifications, severity derivation, or registration.

The verification state machine is implemented and audited: `unverified → under_review → corroborated/verified/rejected`, with terminal `verified`/`rejected`; observed status has its own transitions. Audit events are organization-scoped and exposed per incident. Tests: `test_verification_console.py` (4), `test_public_projection.py` (7), plus API/hardening coverage.

### 4.9 Rescue coordination

`backend/app/rescue_coordination/repository.py` implements lists for teams/tasks, task creation from an organization-owned incident, assignment/reassignment to an available organization team (releasing the previous team and recording assignment history), a status machine (`draft → cancelled`; `assigned → in_progress/cancelled`; `in_progress → completed/cancelled`), team release on close, and task audit. There is **no team CRUD, availability management UI/API, resource inventory, dispatch, notification, map, SLA, or completion-to-incident feedback**.

### 4.10 Weather and risk

Weather (`backend/app/weather`) calls Open-Meteo for current precipitation/rain/showers and a 12-hour forecast, with timeouts, rate-limit and malformed-response handling, a 60-second bounded cache, and 60-minute staleness. It is model data, not station observations, and has no alerting.

Risk (`backend/app/risk_engine/service.py`) has two distinct things:

1. **Area assessments:** four hard-coded synthetic Bengaluru polygons, `is_demo=True`, source `simulated_catchment_model_v0`, method `hydrologic-heuristic-v0.2`, scores 0.86/0.64/0.58/0.28. These are not derived from live terrain, rainfall, satellite imagery, or a hydraulic model.
2. **Point assessment:** method `flood-rules-v0.1`, combining current rainfall (0.40), forecast rainfall (0.25), and eligible incident evidence (0.35). Incidents within 2 km and 180 minutes contribute by verification state. Thresholds are 0.35/0.65. The code explicitly states it is not a validated or calibrated flood model.

There is no ML model, training data, satellite fusion, depth estimate, population exposure, or report generation.

### 4.11 Security and operational gaps

- `POST /ingestion/refresh` is unauthenticated and can perform real outbound provider ingestion.
- `GET /risk/assessments/point` and `GET /weather/context` are unauthenticated and can trigger outbound provider calls (rate-limited only).
- No registration, refresh token, logout/revocation, password reset, MFA, or admin account lifecycle.
- No scheduler or durable job queue; a restart interrupts an in-flight refresh (recovered as `interrupted`).
- No notification/alert delivery, SMS, push, or email.
- No CI/CD, container build, deployment manifest, backup/restore procedure, or observability beyond structured logs and health.
- No data-retention policy, deletion workflow, or consent handling for citizen reports and precise locations.
- Public precision reduction is coarse but not anonymization.
- Rate limiting and body limits are in-process; they do not coordinate across multiple server processes.
- Test harness: `backend/pyproject.toml` sets `--basetemp=backend/.test-tmp`, which resolves incorrectly when pytest is launched from `backend/` (it becomes `backend/backend/.test-tmp`). Tests pass when the base temp is overridden or the suite is launched from the repository root.

### 4.12 Backend test evidence

Nineteen test files contain 190 `test_` functions. Coverage includes API contracts, hazard taxonomy, events, dedupe, source registry, public projection, ingestion adapters/service/HTTP, refresh jobs, transaction reliability, verification console, rescue/workflow API, risk engine/API, weather, hardening, and contract validation. Live-connectivity tests are skipped unless `RESQNET_P1B_LIVE_DB` points to a pre-populated database; they are read-only. There are no tests for satellite, notifications, analytics, reports, or a registration lifecycle because those features do not exist.

---

## 5. Satellite and flood detection audit

### 5.1 Verdict

**No satellite-derived flood detection exists.** The repository contains no Sentinel-1 SAR processing, no Sentinel-2 optical processing, no Copernicus Data Space authentication or search, no pre/post-event pairing, no flood-extent classification, no permanent-water masking, no terrain/DEM false-positive filtering, no settlement or infrastructure estimation, no population-exposure model, no satellite confidence score, and no satellite report.

Source evidence:

- `backend/app/satellite/` contains only `.gitkeep`; `backend/app/notifications/` contains only `.gitkeep`.
- A repository-wide search for `Sentinel`, `Copernicus`, `CDSE`, `sentinelhub`, `SAR`, `flood extent`, `water mask`, `permanent water`, `NDWI`, `backscatter`, `inundation`, and `population exposure` in Python/TypeScript/Dart found **no implementation references**. The only matches are a test asserting `"riverine inundation"` is not a hazard identifier and a UI disclaimer saying an AOI is not a flood extent or evidence.
- `backend/requirements.txt` has no raster, geospatial, or satellite client dependency.
- `backend/app/risk_engine/service.py` is a weather/incident heuristic plus synthetic polygons; it does not read imagery.

### 5.2 What does exist, and why it is not satellite flood detection

| Capability | What exists | Why it does not qualify |
|---|---|---|
| Satellite imagery | NASA GIBS, OSM, AWS Terrarium basemaps in MapLibre | Basemaps are visual context; no scene search, acquisition, or analysis |
| Flood event data | GDACS flood records via official RSS | Provider-reported events, not derived from imagery by RESQNET |
| Area flood risk | Four static synthetic Bengaluru polygons | Code-defined demo geometries, no live inputs |
| Point flood risk | Weather + nearby incident evidence heuristic | No imagery, no extent, no depth, no calibration |
| Rainfall context | Open-Meteo current + 12-hour forecast | Model data; not fused into a flood extent or impact estimate |
| AOI drawing | Rectangle/polygon in the map UI | Explicitly session-only context, not analysis or evidence |
| Impact/population | GDACS may supply a provider population value in attributes | Provider-supplied only; not computed exposure |

### 5.3 Missing satellite/flood pipeline (requested checklist)

- Sentinel-1 SAR GRD/SLC acquisition, orbit handling, calibration, speckle filtering, terrain correction.
- Sentinel-2 optical acquisition, cloud masking, index computation (NDWI/MNDWI), water classification.
- Copernicus Data Space / Sentinel Hub credentials, OAuth/token handling, catalog search by AOI/time, and download/stream processing.
- Pre-event vs post-event pairing and change detection.
- Flood-extent vector/raster output, area calculation, and confidence/uncertainty.
- Permanent-water and seasonal-water exclusion.
- DEM/slope/terrain and urban false-positive filtering (radar shadow, layover, double bounce).
- Settlement/building/infrastructure intersection and population-exposure estimation.
- Satellite provenance (scene IDs, acquisition times, processing version, cloud/coverage metadata), review state, and report generation.
- Any asynchronous processing job, storage for scenes/masks/extents, or map layer for an analyzed extent.

### 5.4 Implications

The "Satellite Intelligence" and "Flood Intelligence" nav items are disabled placeholders. The map's AOI tool cannot be used as an analysis boundary because the AOI never leaves the browser. Any future satellite work must add credentials, storage, a processing queue, geospatial dependencies, and an analysis/audit model before UI claims of flood detection can be made.

---

## 6. Citizen Flutter app audit

### 6.1 Architecture

`apps/citizen-mobile` is a Flutter app with two entrypoints and two Android product flavors:

- Live: `main_live.dart` → `HttpReportGateway` → `http://10.0.2.2:8000/api/v1` by default on an Android emulator; release builds require `RESQNET_API_BASE_URL`.
- Demo: `main_demo.dart` → `SimulatedReportGateway`; no HTTP gateway is constructed. The UI banner says "SIMULATION ONLY · NOTHING IS SENT" and references are `DEMO-0001`-style.

Both share `app.dart`, `report_screen.dart`, `report_gateway.dart`, and the same form. `pubspec.yaml` declares only Flutter and `flutter_lints`; there are no plugins for location, camera, image picking, secure storage, connectivity, notifications, maps, or offline databases.

### 6.2 Feature status

| Feature | Status | Evidence |
|---|---|---|
| Live/Demo build separation | Working | Flavors in `android/app/build.gradle.kts:35-48`; separate entrypoints |
| Login | Working for seeded accounts | `report_screen.dart`; `POST /auth/login`; citizen role enforced |
| Registration | Absent | No UI, no backend route |
| Session persistence | Absent | Token held in memory; re-login after restart |
| GPS/location permission | Absent | `AndroidManifest.xml` has no location permission; no plugin; manual lat/lon fields only |
| Map picker | Absent | No map dependency |
| Incident report | Working | Category (flood/urban waterlogging), description ≥10 chars, optional text location, optional latitude/longitude |
| Image/evidence upload | Absent | No picker/camera plugin, no upload endpoint, no attachments table |
| Emergency help | Absent | No screen, number, or action |
| Alerts/notifications | Absent | No push/local notification dependency |
| Offline queue | Absent | Demo mode is a simulation, not an offline store-and-forward queue |
| Report history/status | Absent | No list, status, or timeline screen |
| Android build | Partial | Debug APKs exist; release uses debug signing |
| Tests | Working | 20 tests pass |

Live submission requires authentication and a citizen role; it rejects one-sided coordinates, uses a 15-second timeout, maps transport/API failures to readable errors, and clears the session on 401. It sends `POST /incidents` with a bearer token. The backend then stores the report as **demo** data, which is the single most important product/backend mismatch in the app.

### 6.3 Android configuration and artifacts

- `applicationId` live: `com.resqnet.citizen`; demo: `com.resqnet.citizen.demo`.
- `INTERNET` is added only by the Live flavor (`android/app/src/live/AndroidManifest.xml`) and debug/profile manifests; the demo debug manifest explicitly removes it. Release Live builds do not enable cleartext traffic, so a plain-HTTP backend is not reachable in release.
- No location, camera, storage, notification, or foreground-service permissions.
- `build.gradle.kts:50-55` signs release with the debug keystore, with a TODO to add real signing.
- Preserved APKs: `artifacts/mobile/RESQNET-Citizen-Demo-0.1.0-debug.apk` (~135 MB) and `artifacts/mobile/RESQNET-Citizen-Live-P4-8104-debug.apk` (~148 MB). These are debug builds; they are not store-ready.
- Fresh test run: 20/20 pass using Flutter 3.35.7. The default `flutter` on PATH (3.47.8) remains subject to the previously documented SAC/toolchain constraint; the audit did not change it.

---

## 7. Rescue dashboard audit

### 7.1 What works

`apps/rescue-dashboard/src/App.tsx` is a single 1,189-line page. It:

- Logs in through `POST /auth/login` and accepts only `verifier` or `rescue_operator` roles.
- Loads the organization's `GET /incidents/review-queue`, selected incident `GET /incidents/{id}/timeline`, `GET /rescue-teams`, and `GET /rescue-tasks`.
- Submits `POST /incidents/{id}/verification` for allowed transitions, with a reason.
- Creates a rescue task for the selected incident (`POST /rescue-tasks`), reusing an open task when one exists.
- Assigns or reassigns an available team (`POST /rescue-tasks/{id}/assignments`).
- Changes task status (`PATCH /rescue-tasks/{id}/status`) and displays assignment history and audit timeline.
- Displays estimated risk, observed status, and verification as separate indicators, with the "lower risk is not a safety guarantee" note.

The backend enforces roles and organization scoping, so the dashboard's security depends on the server rather than the client. TypeScript typecheck passes.

### 7.2 Limitations

- **No automated tests** and no test script in `package.json`.
- Token and user are React state only (`App.tsx:222-223`); reloading loses the session.
- Default API URL is `http://localhost:8000/api/v1` (`App.tsx:107-109`); deployment requires `VITE_API_BASE_URL`.
- No map or geospatial situational awareness.
- No queue search, filters, sorting, or pagination.
- No team creation/editing, availability management, resource inventory, or dispatch.
- No completion-to-incident update, notification, or handoff.
- No shared contract types; interfaces are hand-written and can drift from the backend.
- No explicit retry/backoff policy beyond manual reload/refresh; fetch errors are surfaced but not queued.
- Risk shown is the incident's stored `estimated_risk`, not a live risk assessment.

---

## 8. Cross-application integration summary

Detailed step tables are in `docs/RESQNET-INTEGRATION-DEPENDENCY-MAP.md`.

| Workflow | Working steps | Missing/broken steps | Status |
|---|---|---|---|
| A. Citizen report → backend → operator verification | Flutter login; `POST /incidents`; review queue; verification; audit; timeline | Report is hard-coded demo; no attachments/GPS; main website never shows incidents; no notification to operator/citizen | Partial |
| B. Official event → risk → map | GDACS/EONET/USGS ingestion; canonical events; freshness/provenance; globe/map/event detail | No risk derived from official events; map does not call risk/weather; no event verification | Partial |
| C. Satellite → flood → impact | None | Entire pipeline absent | Not started |
| D. Verified incident → rescue assignment → completion | Verification; task creation; team assignment/reassignment; status lifecycle; audit | No team/resource management; no dispatch/notification; completion does not feed back to incident or public feed | Partial |

---

## 9. Verification performed during this audit

No source, database, migration, artifact, or test was modified. Safe checks only:

| Check | Command | Result |
|---|---|---|
| Main-web tests | `npm test` in `apps/main-web` | **224 passed, 0 failed, 0 skipped** |
| Main-web typecheck | `npm run typecheck` | **Exit 0** |
| Dashboard typecheck | `npm run typecheck` | **Exit 0** |
| Dashboard tests | none defined | **Not available** |
| Flutter tests | `flutter-3.35.7/bin/flutter test` in `apps/citizen-mobile` | **20 passed** |
| Backend tests | `pytest tests` with an explicit temp base | **215 passed, 3 skipped, 1 failed** |
| Backend live-connectivity tests | gated by `RESQNET_P1B_LIVE_DB` | **3 skipped by design; no provider calls made** |

The single backend failure is `tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health`: it expects freshness `current` from a fixed fixture timestamp, but wall-clock time makes the record older than the 360-minute threshold, so the assertion observes `stale`. This is a time-dependent test defect, consistent with the previously recorded baseline; it is not evidence that ingestion is broken. The test was not modified.

The backend suite also exposed a harness issue: `backend/pyproject.toml` sets `--basetemp=backend/.test-tmp`. When pytest is launched from `backend/`, the path becomes `backend/backend/.test-tmp` and all fixture-based tests error before running. The audit ran with `--basetemp=.test-tmp` to obtain a valid result. This should be fixed in the test configuration, not worked around permanently.

---

## 10. Audit limitations

- No provider ingestion, weather call, SMS, or rescue assignment was triggered; live connectivity is inferred from adapter code and the optional read-only test module, not exercised in this audit.
- No physical device install was performed. APK presence and size were verified; runtime behavior comes from source and the preserved phase reports.
- No database rows were queried directly. Persistence findings come from models, migrations, repositories, and tests, which is sufficient to establish schema and behavior but not current production data volume.
- The main website and dashboard were not re-rendered in a browser during this audit; prior screenshots and the current test/typecheck results are the evidence. The Overview screenshots in `artifacts/immersive-overview-20261101/refine-20261101/` remain valid for the landing/toolbar change.
- Status labels describe the code as inspected on 2026-11-01, not a product commitment.
