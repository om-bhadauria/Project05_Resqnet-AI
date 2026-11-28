# RESQNET-AI — Phase 1 Stabilization Report

**Date:** 2026-11-05 (Phase 1.2 corrections applied 2026-11-06)  
**Status:** Documentation-only stabilization. No application code, database, dependency, environment, or deployment change was made.  
**Phase status:** Phase 1 complete; Phase 1.1 and Phase 1.2 documentation corrections complete; Phase 2 validation baseline and CI is next. Deployment is a blocked phase requiring separate written authorization.  
**Scope:** Main Website, Rescue Dashboard, Citizen Flutter App, FastAPI Backend.

---

## 1. Purpose and method

This phase establishes a factual baseline before the product completion and 3D redesign work. It answers four questions:

1. What exists today, and where?
2. Which map implementation should become canonical?
3. What is a realistic 3D geospatial architecture?
4. What can be implemented next, in what order, without inventing capability?

Evidence was collected by static inspection of source files, manifests, migrations, contracts, tests, documentation, and artifacts, plus read-only SQLite queries against `resqnet-local.db`. Existing runtime reports were read but **not re-executed** in this phase. No feature is described as working unless code and available evidence support it.

Evidence labels used in this document and the companion documents:

| Label | Meaning |
|---|---|
| **Verified** | Confirmed in current source, schema, test definitions, or read-only database state. |
| **Documented** | Reported by an earlier runtime/test document or artifact, but not re-executed in Phase 1. |
| **Unverified** | Code exists but current runtime behavior, credentials, or external availability was not confirmed. |
| **Partial** | A subset exists; important parts are missing or fail closed. |
| **Planned** | Navigation, contracts, or documentation exist, but no working implementation. |
| **Absent** | No implementation found. |
| **Blocked** | Requires data, credentials, infrastructure, policy approval, or a prior dependency. |

---

## 2. Repository map and entry points

### 2.1 Top-level layout

```text
RESQNET-AI/
├── apps/
│   ├── main-web/             React 19 + Vite 7 + TypeScript
│   ├── rescue-dashboard/     React 19 + Vite 7 + TypeScript
│   └── citizen-mobile/       Flutter + Android
├── backend/
│   ├── app/                  FastAPI modular monolith
│   ├── migrations/versions/  Alembic 0001–0007
│   └── tests/                31 pytest modules
├── shared/contracts/         16 versioned JSON contracts
├── docs/                     Phase, audit, runtime, and architecture reports
├── artifacts/                Screenshots, APKs, e2e result JSON (untracked)
├── tests/                    Only .gitkeep; no cross-app tests
├── render.yaml               Render blueprint
├── resqnet-local.db          Active development database (revision 0007)
└── test.db                   Legacy empty database
```

There is **no root workspace manifest** (no root `package.json`, `pnpm-workspace.yaml`, or `turbo.json`). The two web applications are independent npm projects. This matters for any shared-package proposal: sharing code requires a deliberate workspace or package strategy.

### 2.2 Application entry points

| Application | Entry point | Boot path |
|---|---|---|
| Main Website | `apps/main-web/src/main.tsx` | Imports `RootApp`, `styles/tokens.css`, `styles/shell.css`; `RootApp.tsx` uses hash routing and lazy pages. |
| Rescue Dashboard | `apps/rescue-dashboard/src/main.tsx` | Imports `App` and `styles.css`; `App.tsx` owns login, demo boot, and three views (`command`, `operations`, `intelligence`). |
| Citizen Mobile | `apps/citizen-mobile/lib/main.dart` | Chooses Live or Demo from `resolveCitizenAppMode()`; Live builds `HttpReportGateway` from `resolveApiBaseUrl()`. |
| Backend | `backend/app/main.py` | `create_app()` builds middleware, lifespan, providers, routers, and exception handlers. |

The main website and rescue dashboard are separate Vite builds with separate deployment targets. No public deployment currently exists. The mobile app consumes the same backend and, for the globe, a bundled renderer-only web module.

### 2.3 Backend composition

`backend/app/main.py` wires:

- **Middleware order:** the effective request order is **request ID → CORS → structured server error → request body limit → rate limit**. This is the reverse of the `add_middleware` registration order in `backend/app/main.py:270-292`. Starlette wraps middleware so the last registered middleware is outermost; the request-ID function middleware is registered last and therefore runs first. The current order intentionally keeps rate-limit rejections inside CORS and request-ID handling.
- **Lifespan:** optional demo seeding when `seed_demo_data` is enabled; storage instance lock; refresh and download recovery.
- **Providers:** event ingestion adapters, Open-Meteo weather, satellite provider registry, storage service, download manager.
- **Exception handlers:** domain errors mapped to safe API responses.
- **Satellite limits:** `app.state.satellite_download_transport = None` and `app.state.satellite_processing_engine = None` (lines 228 and 232). Downloads and processing therefore fail closed.

The API is a modular monolith. Domain boundaries are `incidents`, `events`, `hazards`, `sources`, `ingestion`, `rescue_coordination`, `risk_engine`, `weather`, `satellite`, and `storage`. `notifications/` exists but contains only `.gitkeep`.

---

## 3. Shared API surface and contracts

### 3.1 Route inventory

There are **55 route decorators across 11 modules**, all under `/api/v1` through `backend/app/api/router.py`.

| Module | Routes | Authority / notes |
|---|---:|---|
| `health.py` | 1 | Public health. |
| `auth.py` | 2 | Login; demo session restricted to demo/development/test and loopback hosts. |
| `incidents.py` | 12 | Public list/detail; citizen submit and mine; verifier/operator review queue, timeline, verification, observed status, audit; evidence upload and owner-scoped retrieval. |
| `events.py` | 2 | Public official-event list/detail. |
| `hazards.py` | 1 | Public hazard taxonomy. |
| `sources.py` | 2 | Public source registry. |
| `refresh.py` | 4 | Ingestion status/run/job detail. |
| `rescue_tasks.py` | 7 | `rescue_operator` only; org-scoped teams, tasks, assignment, status, history, audit. |
| `risk.py` | 2 | Synthetic polygon assessments and point assessment. |
| `weather.py` | 1 | Coordinate-based weather context. |
| `satellite.py` | 21 | Public provider status; role-gated storage, AOIs, discovery, products, acquisition, jobs, audit, results. |

### 3.2 Contracts

`shared/contracts/` contains 16 JSON contracts covering incidents, events, sources, hazards, provenance, freshness, risk, weather, and satellite AOI/product/acquisition/job/result/discovery. The contracts are a useful cross-client vocabulary, but there are **no cross-application contract tests** in `tests/`; contract drift is therefore not automatically detected.

### 3.3 Authentication and authorization

- Passwords are hashed with scrypt; bearer tokens are HMAC-signed with an expiry (`backend/app/auth/security.py`).
- `require_roles(...)` and organization scoping guard sensitive routes.
- Public incident responses use a privacy-reduced projection: no exact coordinates, reporter identity, source, or description.
- Evidence storage locators are never returned by the API.
- The demo session endpoint is not a production backdoor: it requires demo mode, seed data, a development/test environment, and a loopback host.

### 3.4 Primary data flows

```text
Citizen (Flutter) ──submit report/evidence──▶ FastAPI incidents ──▶ SQLite/PostgreSQL
Public web ──read events/incidents/sources──▶ FastAPI public routes
Verifier/operator (Rescue Dashboard) ──review/verify/assign──▶ FastAPI guarded routes
Ingestion refresh ──GDACS/EONET/USGS──▶ event catalogue
Risk point request ──public incidents + Open-Meteo──▶ rule-based assessment
Satellite request ──registry/discovery──▶ provider adapter (metadata only)
```

No flow currently delivers notifications or dispatches a real rescue team.

---

## 4. Map architecture assessment

### 4.1 Current implementations

| Implementation | Location | Dependencies | What it actually does | Assessment |
|---|---|---|---|---|
| **MapLibre workspace/globe** | `apps/main-web/src/components/GeospatialMap.tsx` | `maplibre-gl@^6.16.0`, `terra-draw@^1.39.0`, `terra-draw-maplibre-gl-adapter@^1.5.0`, `supercluster@9.1.0` | Globe or Mercator projection, raster OSM/NASA GIBS basemaps, Terrarium DEM hillshade, marker and cluster layers, incident/event selection, Terra Draw AOI editing, imperative camera API. | **Canonical candidate.** Richest capability, current entry path, already supports globe and terrain. |
| **Legacy Leaflet dashboard** | `apps/main-web/src/App.tsx` | `leaflet@^1.9.4`, `react-leaflet@^5.0.0`, `@types/leaflet` | Imports Leaflet at line 2 and `MapContainer`/`TileLayer` at lines 5–13; renders map containers around lines 1354–1595 and 2012–2036. Includes a citizen report modal. | **Not mounted.** `main.tsx` renders `RootApp`, not `App`. It remains typechecked and keeps Leaflet in the dependency graph. It is legacy/dead UI. |
| **Rescue custom renderer** | `apps/rescue-dashboard/src/components/RescueMap.tsx` | React only; no map library | Custom Mercator/tile math (`projectMercator`, `unprojectMercator`, `lonToTileX`, `latToTileY` in `rescueState.ts`); renders OSM raster tiles as `<img>` elements over a positioned surface; clusters events and incidents. | **Functional but limited.** No globe, terrain, vector styling, 3D, or AOI tooling. Duplicates geospatial math. |

The main website therefore has **two map architectures in one package**, and the repository has **three map renderers across two web apps**. The current main web entry imports only `tokens.css` and `shell.css`. `apps/main-web/src/styles.css` is **orphaned CSS with no importer** and must not be classified as the Leaflet stylesheet; `App.tsx` imports `leaflet/dist/leaflet.css` instead. This is a maintenance and consistency risk, not a runtime feature.

### 4.2 Recommendation: MapLibre as the canonical foundation

**Recommended canonical engine:** MapLibre GL JS.

Reasons grounded in the current repository:

1. **It is already the live path.** `RootApp` renders the MapLibre-based Overview and Geospatial pages; the legacy Leaflet `App` is not mounted.
2. **It covers the required near-term layers.** The current style supports raster satellite/reference basemaps, `raster-dem` terrain, hillshade, GeoJSON sources, clustered points, and `fill-extrusion` is available for building footprints.
3. **It supports the existing interaction model.** Terra Draw provides polygon/rectangle AOI selection and editing. The imperative camera API already exposes zoom, reset, and fly-to operations.
4. **It already powers the mobile renderer bundle.** The renderer-only `globe-module` (`GlobeModule.tsx`, `bridge.ts`, `contract.ts`, `mapping.ts`, `webgl.ts`) is bundled into Flutter and speaks a validated, credential-free message protocol. Mobile does not import the desktop React component; one engine keeps behavior aligned while the delivery artifacts remain separate.
5. **It avoids a second geospatial runtime.** Adding CesiumJS for the base experience would duplicate camera, layer, marker, and AOI logic and increase bundle and memory cost.
6. **It is keyless for the current sources.** OSM, NASA GIBS, and AWS Terrain Tiles require no application key, although production tile usage still needs a contracted provider and attribution review.

**Constraints to record honestly:**

- MapLibre's globe is a projection mode, not a full 3D geocentric engine.
- Terrain is a 2.5D surface: elevation and hillshade exist, but there is no volumetric analysis, clipping, or native 3D Tiles support.
- Production OSM tile usage must not rely on the public community endpoint.
- MapLibre does not provide building geometry or flood depth; those remain data problems.

### 4.3 Can the Rescue Dashboard reuse the canonical map?

**Yes, with a medium-cost extraction.** The current `GeospatialMap` is not directly importable because it depends on main-web-specific modules:

- `lib/geospatial` for AOI types and validation,
- `lib/geospatialStyle` for basemaps,
- `lib/clusters`, `lib/regions`, `lib/viewModel` for markers and bounds,
- `components/geospatialMapIcons` for icons.

Recommended extraction boundary:

```text
shared/web-geospatial/            (new package later; not created in Phase 1)
├── style/                        basemap style builder + attribution
├── markers/                      generic marker, incident, event, cluster models
├── camera/                       zoom/reset/fly-to helpers
├── aoi/                          Terra Draw adapter and GeoJSON conversion
└── react/                        <RescueMapView> component with adapter props
```

The rescue dashboard would pass its existing `Incident` and `DisasterEvent` arrays through adapter functions into generic marker models. It already has `incidentCoordinates()` and `eventCoordinates()` in `rescueState.ts`, so the data mapping is straightforward. The dashboard would gain globe, terrain, vector layers, and future 3D support without maintaining tile math.

**Two delivery artifacts, not one shared package.** The desktop React package serves Main Website and Rescue Dashboard. The Citizen App does not import that package; it consumes the renderer-only globe bundle built by `npm run build:globe`, copied into Flutter assets by `apps/citizen-mobile/tool/sync_globe_assets.sh`, and loaded through a WebView. Any shared-map change must preserve the Vite worker `?url` import and `setWorkerUrl` call in `GeospatialMap.tsx` (lines 11 and 56), then rebuild the globe bundle, synchronize assets, run Flutter analysis/tests, and rebuild the APK before the change is accepted. A desktop package release must never be described as updating mobile by itself.

Because the repository has no npm workspace, there are two viable integration options:

| Option | Cost | Trade-off |
|---|---|---|
| Add a root workspace and `shared/web-geospatial` package | Medium | Cleanest long-term ownership; requires build and deployment changes. |
| Extract a local package under `apps/rescue-dashboard` and later promote it | Low/medium | Faster, but duplicates until promotion; risks divergence. |

**Recommendation:** create the shared workspace during the implementation phase, not now. Phase 1 records the boundary and props contract only.

### 4.4 What should happen to the legacy Leaflet implementation?

**Do not delete it in this phase.** Recommended disposition:

1. Mark it explicitly as legacy in documentation and keep it unmounted.
2. Confirm no route, test, or build artifact depends on it.
3. Keep it for one stabilization cycle so any overlooked workflow can be compared.
4. After MapLibre parity is demonstrated and approved, remove `App.tsx`, the Leaflet/react-leaflet dependencies, and the corresponding types in a dedicated change. Treat orphaned `src/styles.css` as a separate cleanup requiring an import/build audit; do not assume it is Leaflet-owned.
5. Do not migrate the Leaflet report modal into the public website until the product decision on citizen reporting from web is explicit. The current citizen reporting path is the Flutter app.

No deletion, rename, or migration was performed in Phase 1.

---

## 5. Frontend architecture notes

### 5.1 Main Website

- Hash routing (`#/path`) is implemented in `RootApp.tsx` and `lib/router.ts`; this supports static hosting without server rewrites, although both Vercel configs also provide SPA rewrites.
- `AppDataContext` supplies events, incidents, sources, and refresh state.
- Navigation-enabled routes: overview, map, events, incidents, sources, weather, earthquake, cyclone, wildfire, analytics, reports, risk.
- Disabled planned routes: Flood Intelligence, Satellite Intelligence, Rescue Teams, Safe Route Planning, Hospitals, Shelters, Emergency Resources, Audit Trail.
- The current visual system is token-based (`tokens.css`, `shell.css`, page CSS). `apps/main-web/src/styles.css` is orphaned CSS with no importer and uses a different bright-cyan palette; it is not the Leaflet stylesheet. `App.tsx` imports `leaflet/dist/leaflet.css`.

### 5.2 Rescue Dashboard

- No router; `App.tsx` switches between command, operations, and intelligence views.
- Demo auto-login is enabled unless `VITE_DISABLE_DEMO_AUTOLOGIN=true`; the backend still refuses demo sessions outside permitted environments.
- Uses a separate CSS variable set (`--bg`, `--accent: #4fd8ff`, `--critical`, etc.) rather than the main-web `--rq-*` tokens.
- Only two unit test modules exist (`rescueState.test.mjs`, `disasterEvents.test.mjs`), which is thin for the most privileged UI.

### 5.3 Citizen Mobile

- Mobile-first Material UI with guest-first entry, secure session storage, Live/Demo modes, GPS, camera evidence, reporting, My Reports, and a WebView globe.
- Demo mode blocks network at the API boundary via `NetworkGuard`.
- No offline queue, local database, push notifications, SOS, SMS, BLE, Wi-Fi Direct, LoRa, or mesh transport.
- The desktop sidebar/dashboard layout must not be imposed on this app.

---

## 6. Tests and validation commands

### 6.1 Defined commands (not executed in Phase 1)

| Layer | Command | Notes |
|---|---|---|
| Backend | `pytest` from `backend/` | 31 test modules; `pyproject.toml` sets `testpaths = ["tests"]`, `pythonpath = ["."]`, and an isolated temp dir. |
| Backend focused | `pytest tests/test_api.py tests/test_hardening.py ...` | Use for targeted changes. |
| Main web typecheck | `npm run typecheck` in `apps/main-web` | `tsc --noEmit`. |
| Main web tests | `npm run test` in `apps/main-web` | Explicit list of 27 `node --test` modules. |
| Main web build | `npm run build` in `apps/main-web` | Typecheck + Vite build. |
| Globe build | `npm run build:globe` in `apps/main-web` | Separate renderer-only config. |
| Rescue typecheck | `npm run typecheck` in `apps/rescue-dashboard` | `tsc --noEmit`. |
| Rescue tests | `npm run test` in `apps/rescue-dashboard` | 2 modules only. |
| Rescue build | `npm run build` in `apps/rescue-dashboard` | Typecheck + Vite build. |
| Flutter analyze | `flutter analyze` in `apps/citizen-mobile` | Requires the working Flutter toolchain. |
| Flutter tests | `flutter test` in `apps/citizen-mobile` | 17 test files. |
| Flutter builds | `flutter build apk --flavor live --dart-define=RESQNET_API_BASE_URL=...` | Release requires the API base URL. |

### 6.2 Existing evidence

- Backend, main-web, and Flutter test suites have historical runtime reports under `docs/runtime-test-*.md` and `docs/phase-*` reports.
- E2E JSON and screenshots exist under `artifacts/`.
- APK artifacts exist for Live and Demo variants.
- There is **no CI workflow**, so none of these checks is enforced on change.
- Current pass status, current live provider status, and physical-device status are **unverified** until a later phase runs them.

---

## 7. Capability and dependency ledger

| Capability | State | Evidence | Blocker / next dependency |
|---|---|---|---|
| Citizen incident submission | Verified | `incidents.py`, mobile reporting flow, tests | Production deployment and account provisioning. |
| Evidence upload/retrieval | Verified (code/test), no runtime rows | `IncidentEvidenceModel`, evidence routes, 0 rows in dev DB | Production object/file storage and malware scanning policy. |
| Verifier workflow | Verified | Review queue, transitions, timeline, audit, tests | Production roles/accounts. |
| Rescue coordination | Verified (demo data) | 7 routes, operations UI, 3 demo teams/tasks | Real organizational data; dispatch is explicitly not implemented. |
| Official event ingestion | Verified by DB records | 920 rows from GDACS/EONET/USGS | Freshness monitoring and production refresh schedule. |
| Weather context | Partial / unverified live | Open-Meteo adapter, cache, limitations, tests | Production network policy and live verification. |
| Point risk | Partial (heuristic) | `flood-rules-v0.1`, 0.40/0.25/0.35 weights, 2 km / 180 min | Validated hydrology, calibration data, uncertainty review. |
| Synthetic flood polygons | Demo only | Four `DEMO_RISK_POLYGONS` | Real flood extent dataset and method. |
| Satellite discovery | Partial | CDSE/ASF/MPC registry and adapters | CDSE credentials, MPC phase completion, live verification. |
| Satellite download | Absent/blocked | `satellite_download_transport = None` | Provider auth, download implementation, storage capacity. |
| Satellite processing | Absent/blocked | `satellite_processing_engine = None` | Processing pipeline and validated flood method. |
| Satellite UI | Planned | Nav entry disabled | Backend products and a real data path. |
| MapLibre globe projection (not full 3D) | Verified | Globe projection, sky, pitch; no geocentric scene graph, buildings, 3D Tiles, or volumetric depth | None for the projection; full 3D content remains missing. |
| Terrain | Verified as 2.5D | Terrarium `raster-dem` + hillshade | Higher-resolution terrain and analysis tooling. |
| 3D buildings | Planned/blocked | No building dataset or extrusion layer | Licensed footprints/heights and attribution. |
| Flood extent/depth 3D | Planned/blocked | No extent/depth data | Validated flood product. |
| Offline communication | Absent | No local queue/DB/mesh/SMS | Product decision and mobile architecture. |
| Notifications | Absent | `notifications/` only `.gitkeep` | Delivery policy, provider approval, credentials. |
| SOS | Absent | Profile text says not in phase | Safety policy and operational ownership. |
| Production deployment | Blocked | `render.yaml`, linked Vercel projects, no deployment; deployment hold applies | Separate written deployment authorization, Render/Postgres provisioning, and public URL verification. |
| CI | Absent | No `.github` or GitLab CI | Repository policy and runner choice. |
| Cross-app contract tests | Absent | `tests/` only `.gitkeep` | Test harness and ownership. |

**Data honesty rule:** the 4 incidents are seeded demos; the 920 events are unverified official-provider catalogue records; metadata discovery is not downloaded imagery; and satellite tables contain zero rows.

---

## 8. Risks and uncertainties

1. **Map divergence:** three renderers produce different marker, popup, and interaction behavior. The longer the legacy Leaflet path remains, the more likely an accidental import or style regression.
2. **Unverified and paused deployment:** production behavior, CORS, and storage are untested, and deployment is blocked pending separate written authorization. Render's free PostgreSQL expiry and disabled satellite storage remain material constraints.
3. **Credential-dependent features:** CDSE authentication and satellite download cannot be validated without credentials and explicit authorization.
4. **Data-dependent 3D:** buildings and flood depth cannot be implemented responsibly without licensed, provenance-tracked datasets.
5. **Test asymmetry:** backend/main-web coverage is broad; rescue dashboard coverage and cross-app contracts are weak.
6. **Style drift:** main web and rescue dashboard use different token values for the same semantic roles.
7. **Demo auto-login:** the rescue dashboard’s default demo boot is acceptable locally but must be explicitly disabled in a production build.
8. **Deployment hold bypass:** the roadmap and capability ledger must keep deployment visibly blocked; a local build or preview server is not a public deployment and must not be reported as one.
9. **Desktop/mobile artifact skew:** a shared desktop React package does not update the Flutter WebView bundle. Mobile changes require `build:globe`, asset synchronization, Flutter analysis/tests, and an APK rebuild; skipping these leaves the app on stale map behavior.

---

## 9. Phase 1 deliverables

- `docs/PHASE_1_STABILIZATION_REPORT.md` — this baseline.
- `docs/GEOSPATIAL_3D_ARCHITECTURE.md` — 3D technology and data architecture.
- `docs/SHARED_DESIGN_SYSTEM.md` — unified desktop visual system.
- `docs/IMPLEMENTATION_ROADMAP.md` — dependency-ordered implementation plan.

No source, database, dependency, environment, or deployment changes were made. Phase 1.1 produced `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md`; Phase 1.2 applied P0-1 through P0-8 and produced `docs/PHASE_1_2_CORRECTION_REPORT.md`. Those are follow-up documentation activities, not new Phase 1 capability.

---

## Appendix A — Primary files inspected

Backend: `backend/app/main.py`, `backend/app/api/routes/*.py`, `backend/app/core/models.py`, `backend/app/core/config.py`, `backend/app/auth/security.py`, `backend/app/api/dependencies.py`, `backend/app/risk_engine/service.py`, `backend/app/satellite/registry.py`, `backend/app/satellite/service.py`, `backend/app/weather/service.py`, `backend/pyproject.toml`, `backend/requirements.txt`, `backend/migrations/versions/*`.

Web: `apps/main-web/src/main.tsx`, `RootApp.tsx`, `App.tsx`, `components/GeospatialMap.tsx`, `components/AppShell.tsx`, `lib/nav.ts`, `lib/geospatialStyle.ts`, `lib/geospatial.ts`, `globe-module/contract.ts`, `styles/tokens.css`, `styles/shell.css`, `styles.css`, `package.json`, `vite.config.ts`, `vite.globe.config.ts`; `apps/rescue-dashboard/src/main.tsx`, `App.tsx`, `api.ts`, `rescueState.ts`, `components/RescueMap.tsx`, `styles.css`, `package.json`.

Mobile: `apps/citizen-mobile/lib/main.dart`, `lib/core/app_config.dart`, `lib/core/app_mode.dart`, `lib/core/network_guard.dart`, `lib/services/session_store.dart`, `pubspec.yaml`, Android manifest.

Shared/config/docs: `shared/contracts/*.json`, `render.yaml`, `docs/runtime-test-*.md`, `docs/phase-*`, `artifacts/phase-1-operational-foundation/*`, repository tree and Git status.

Database: read-only inspection of `resqnet-local.db` (revision `20261103_0007`); no writes.
