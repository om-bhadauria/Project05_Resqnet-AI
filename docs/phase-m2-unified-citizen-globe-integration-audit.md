# RESQNET-AI — Unified Citizen App & 3D Globe Integration Audit

**Date:** 2026-11-02
**Status:** Audit only. No application source, backend, database, dependency, manifest, or APK was modified. No build, test, install, or device run was performed for this report.
**Scope:** Flutter Citizen App (`apps/citizen-mobile`), Main Website geospatial workspace (`apps/main-web`), and the citizen-facing backend boundary (`backend/app`).
**Evidence rule:** Every capability statement below is based on source/config inspection. Where behavior was not executed, the report says so. No screenshots were used as a substitute for source inspection.

---

## 0. Executive decision summary

1. **The existing Citizen app is a working, honest Live reporting client, not yet a geospatial client.** It has authentication, secure session storage, official-event reads, public-incident reads, authenticated submission, duplicate-reference handling, and explicit unavailable states. It has no map, WebView, GPS permission, camera, push, or offline queue.
2. **The existing 3D globe is real MapLibre GL JS globe projection**, not a flat map styled as a sphere. It lives in the active website Overview page, uses MapLibre 6.16.0, TerraDraw 1.39.0 for AOI, supercluster 9.1.0 for clustering, and public OSM / NASA GIBS / AWS Terrain tiles. It is visually and functionally substantial, but it renders **official disaster events only**. It has **no operational incident layer**, no live satellite imagery, no damage assessment, and no geocoder.
3. **The backend has no citizen-scoped incident history endpoint.** The public incident feed is citywide and privacy-reduced. Filtering it on the device to produce “My Reports” would be both incorrect and a privacy regression, so the current app correctly refuses to do that.
4. **Recommended integration approach: B — extract the globe into a renderer-only, reusable web module and host it in a bundled Flutter WebView.** The native Flutter layer owns authentication, API calls, navigation, session handling, and reporting. The web module owns only MapLibre/TerraDraw rendering and emits typed bridge messages. This preserves the verified true-globe implementation while avoiding the full website shell, CORS ambiguity, and token exposure that Approach A would introduce.
5. **One app / one primary APK is feasible, but not by deleting the flavors.** Live and Demo differ in application ID, entry point, app label, INTERNET permission, cleartext policy, authentication path, gateway implementation, and session storage. The unified app needs one package ID and one entry point, with Demo retained as an explicitly isolated mode (or as an internal QA artifact) and with code-level network blocking if it is merged into the Live binary.
6. **Required before the unified app is complete:** a `GET /api/v1/incidents/mine` (and optionally `/incidents/mine/{id}`) citizen-scoped contract with server-side ownership checks, plus a device validation gate for WebView/WebGL performance on a mid-range Android phone.
7. **Nothing here is production-ready.** Release builds still use debug signing, no token refresh/revocation exists, the public location projection is precision reduction rather than anonymization, and the satellite basemap is a static reference composite. The report does not claim otherwise.

---

## 1. Current architecture

### 1.1 Flutter Citizen App

**Composition and entry points**

- `apps/citizen-mobile/lib/main.dart` calls `runLiveApp()`.
- `apps/citizen-mobile/lib/main_live.dart` also calls `runLiveApp()`.
- `apps/citizen-mobile/lib/main_demo.dart` calls `runDemoApp()`.
- `apps/citizen-mobile/lib/demo_app.dart` injects `SimulatedReportGateway` and `InMemorySessionStore`; it deliberately makes no HTTP calls.
- `apps/citizen-mobile/lib/app/app.dart` receives an injected `ReportGateway` and derives `_isDemo = widget.gateway.mode == GatewayMode.simulated`. Live builds an `ApiClient` only when the base URL is non-empty; otherwise it injects `UnavailableEventRepository` and `UnavailableIncidentReadRepository`. Demo bypasses `AuthGate` and opens `AppShell` directly.
- `apps/citizen-mobile/lib/app/auth_gate.dart` owns the restore → splash → login/shell transition, lifecycle expiry re-check, and 401-driven session clearing.
- `apps/citizen-mobile/lib/app/app_shell.dart` is the 5-tab shell.

**Navigation**

Five bottom destinations: Home, Events, Report, My Reports, Profile. Tabs are built lazily on first visit and then kept alive in an `IndexedStack`; Android back returns to Home before exiting. Pressed screens:

- Nearby incidents (`NearbyIncidentsScreen`)
- Emergency information (`EmergencyInfoScreen`)
- Incident status (`IncidentStatusScreen`)

There is currently **no Globe or map destination**.

**Screens and functional status**

| Screen | Source | Status | What is actually functional | What is unavailable or limited |
| --- | --- | --- | --- | --- |
| Home | `lib/features/home/home_screen.dart` | Functional, partial | Greeting, official-event preview (3), public-incident preview (3), quick actions, refresh, demo banner | Notifications button only explains a future capability; no push; no GPS; no map |
| Official Events | `lib/features/events/events_screen.dart` | Functional | Paginated `GET /events` with `limit=20`, `offset`, load-more, pull-to-refresh, loading/empty/error/retry | No filters, search, map, globe, or event detail screen (list rows only) |
| Report | `lib/features/reporting/incident_report_screen.dart` | Functional | Authenticated `POST /incidents`, 10–1000 character description, optional location text, optional paired lat/lon, duplicate 409 reference preservation, demo simulation | No GPS permission, no map picker, no reverse geocode, no photo/evidence, no offline queue; coordinates are manual entry |
| My Reports | `lib/features/incidents/my_reports_screen.dart` | Intentionally unavailable | Shows only the in-memory session reference and a link to its public status | No citizen-scoped history endpoint exists; the screen explicitly refuses to filter the public feed |
| Profile | `lib/features/profile/profile_screen.dart` | Functional, partial | Account email, session expiry, storage state, local sign-out, honest “not revoked on server” note | No token revocation, refresh, role management, or account editing |
| Nearby | `lib/features/incidents/nearby_incidents_screen.dart` | Functional, partial | Public incident feed, refresh, status navigation | Citywide list, not proximity-filtered; display limit 30; no distance sort |
| Incident Status | `lib/features/incidents/incident_status_screen.dart` | Functional, limited | Public projection detail, 404 distinction, refresh | No private description, reporter identity, exact coordinates, internal notes, or timeline |
| Emergency Info | `lib/features/home/emergency_info_screen.dart` | Static | Safety guidance text | No emergency numbers, dispatch, live responder contact, or SOS |

**Authentication and session lifecycle**

- `lib/services/session_manager.dart` restores the stored session, rejects non-`citizen` roles, enforces expiry, and fails closed if secure storage throws.
- Sign-in calls `POST /auth/login`, rejects a non-citizen role, and creates `CitizenSession(accessToken, email, role, expiresAt)` from `expires_in`.
- Sign-out is local. The backend has no revocation route, and the UI says so.
- A secure-storage write failure keeps the session in memory for the process and sets a warning; the app never falls back to plaintext storage.
- `lib/models/session.dart` omits the token from `toString`.
- `lib/services/session_store.dart` uses `FlutterSecureStorage` under key `resqnet.citizen.session.v1`; Demo uses `InMemorySessionStore`.

**Data layer and endpoint usage**

- `lib/core/api_client.dart`: 15-second request timeout, JSON GET/POST, bearer token header, safe network/timeout/malformed-response messages, duplicate helper that reads `details.field == "incident_id"` and `reason`.
- `lib/core/api_transport.dart`: `HttpClient` with a 10-second connection timeout.
- `lib/services/http_report_gateway.dart`: login and submission, including 409 duplicate handling.
- `lib/services/event_repository.dart`: `GET /events?limit=&offset=`, clamps limit to 1–200, parses `data` and `meta.total`.
- `lib/services/incident_repository.dart`: `GET /incidents` and `GET /incidents/{encoded id}`; no token.
- `lib/services/simulated_report_gateway.dart`: deterministic local references; login throws; no HTTP.

**Offline behavior**

- Demo: fully offline by design; no backend reads or writes.
- Live: no persistent event/incident cache and no submission queue. A failed read shows an error/retry state. A failed submit reports failure and does not claim delivery.
- There is no connectivity package, so the app infers failures from HTTP errors rather than from a connectivity signal.

**Submission and duplicate handling**

- The server is authoritative: `POST /incidents` requires a citizen bearer token and sets lifecycle, verification, risk, organization, classification, and timestamps server-side.
- Duplicate detection is server-side, exact-match, same reporter + organization + category + description + location label + coordinates, inside a five-minute window. A duplicate returns 409 with the existing incident ID.
- The Flutter gateway preserves that reference rather than creating a second report.
- The client sends no user, role, organization, verification, risk, or `is_demo` fields.

**Android build configuration**

- `apps/citizen-mobile/android/app/build.gradle.kts`
  - `namespace = "com.resqnet.citizen"`
  - `compileSdk = flutter.compileSdkVersion`; `minSdk = flutter.minSdkVersion`; `targetSdk = flutter.targetSdkVersion` (not pinned in the project)
  - `applicationId = "com.resqnet.citizen"`
  - Flavor dimension `mode`
  - `live`: application ID `com.resqnet.citizen`, label “RESQNET Citizen Live”
  - `demo`: application ID `com.resqnet.citizen.demo`, label “RESQNET Citizen Demo”
  - Release build type still uses `signingConfigs.getByName("debug")`
- `android/settings.gradle.kts`: AGP 8.9.1, Kotlin 2.1.0.
- `android/gradle/wrapper/gradle-wrapper.properties`: Gradle 8.12-all.
- Manifests:
  - `src/main/AndroidManifest.xml`: one launcher activity, no deep links, no permissions.
  - `src/debug/AndroidManifest.xml`: INTERNET + `usesCleartextTraffic="true"` for local development.
  - `src/live/AndroidManifest.xml`: INTERNET.
  - `src/demoDebug/AndroidManifest.xml`: removes INTERNET and sets `usesCleartextTraffic="false"`.
  - `src/profile/AndroidManifest.xml`: INTERNET for profile builds.
- `MainActivity.kt` is a bare `FlutterActivity`.

**Tests and artifacts**

- Six Flutter test files with 75 test declarations (grep count): `app_shell_test.dart`, `demo_variant_test.dart`, `gateway_and_repository_test.dart`, `models_test.dart`, `reporting_flow_test.dart`, `session_manager_test.dart`, plus `test/support/fakes.dart`.
- No `integration_test` directory was found. No test was run during this audit.
- Existing APK artifacts:

| Artifact | Bytes | Approx. MiB | SHA-256 |
| --- | ---: | ---: | --- |
| `artifacts/mobile/RESQNET-Citizen-Demo-0.1.0-debug.apk` | 141,172,202 | 134.6 | `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317` |
| `artifacts/mobile/RESQNET-Citizen-Live-P4-8104-debug.apk` | 155,098,204 | 147.9 | `59ad9b94b9d481d90a63b8be1e556500e70a2e6e22f87ec118c4e5f0ecf66ada` |
| `artifacts/phase-m2/RESQNET-Citizen-Demo-M2-debug.apk` | 178,662,147 | 170.4 | `5489f853dae0af691ab21de6d26543b5a7bf4bbeaa2c51b6cd58ae4f8d91e673` |
| `artifacts/phase-m2/RESQNET-Citizen-Live-M2-debug.apk` | 178,662,147 | 170.4 | `45200fd56bae6da827297b51acf1d11a8e24a36737ecaf280a8efefd0ff45e21` |

The two M2 APKs have identical byte size but different hashes; size alone is not evidence of identical content.

### 1.2 Main Website

**Active application composition**

- `apps/main-web/src/main.tsx` renders `RootApp`.
- `apps/main-web/src/RootApp.tsx` wraps everything in `AppDataProvider` and uses hash routing. Active paths: `/overview`, `/map`, `/geospatial`, `/events`, `/incidents`, `/sources`.
- `/overview` renders `OverviewPage` with the true globe.
- `/map` and `/geospatial` render `GeospatialPage` with MapLibre in flat/mercator mode (the component’s default `projection` is `"mercator"`; `GeospatialPage` does not pass `"globe"`).
- `/events` renders the official event list; `/incidents` is an operational incident console with its own sign-in and protected review-queue calls; `/sources` is the provider/source registry.

**Dormant classic-map code**

- `apps/main-web/src/App.tsx` is a complete Leaflet/react-leaflet classic map application, but it is **not imported anywhere in `src`**.
- `apps/main-web/src/pages/MapPage.tsx` and `apps/main-web/src/components/MapCanvas.tsx` (Leaflet) are also **not referenced by `RootApp`**.
- Leaflet 1.9.4 and react-leaflet 5.0.0 remain installed and the code remains in the tree, but the active website is MapLibre-based. This matters for maintenance and for any “reuse the map” estimate: the verified active globe is MapLibre, not Leaflet.

**Website data layer**

- `src/data/AppDataContext.tsx` loads health, hazards, sources (limit 200), events (page size 200, maximum 3 pages = 600 events), and refresh status in parallel.
- It has **no authentication token** and no user/session concept.
- `src/lib/api.ts` has a 12-second default timeout, two GET retries, zero POST/PATCH retries by default, envelope validation, and GET coalescing unless a token or signal is supplied.
- Offline showcase mode disables all backend requests and shows an offline workspace; it does not fabricate a globe or event data.

**Backend boundary relevant to this audit**

- `backend/app/api/routes/incidents.py` exposes:
  - public `GET /incidents` and `GET /incidents/{id}` using the privacy-reduced `PublicIncidentResponse`;
  - protected `GET /incidents/review-queue`, `GET /incidents/{id}/timeline`, `GET /incidents/{id}/audit`;
  - citizen `POST /incidents`;
  - verifier/operator transitions.
- There is **no route that returns the caller’s own incident history**.
- `backend/app/incidents/public_view.py` withholds reporter identity, organization, source, description, stored geometry, and exact coordinates. Unverified/under-review locations are rounded to 2 decimals (coarse, declared ~1.1 km); corroborated/verified to 3 decimals (approximate, declared ~110 m); rejected records return 404 publicly.
- `backend/app/api/routes/events.py` exposes public `GET /events` and `GET /events/{id}`; events are provider-sourced and explicitly separate from citizen incidents.
- `GET /hazards`, `GET /sources`, `GET /health`, and `GET /ingestion/refresh/status` are public reads used by the website.

### 1.3 What the current system does not contain

- No citizen-scoped incident history.
- No map/globe in Flutter.
- No WebView dependency in Flutter.
- No location, camera, notification, connectivity, or offline-cache dependency in Flutter.
- No operational incident layer on the globe.
- No live satellite, event-time imagery, flood extent, damage assessment, or analysis layer.
- No reverse geocoder.
- No token refresh, revocation, MFA, password reset, or account lockout.
- No release signing configuration; release builds use debug signing.

---

## 2. Exact source file paths

### 2.1 Flutter Citizen App — active source

| Area | Path |
| --- | --- |
| Package/config | `apps/citizen-mobile/pubspec.yaml` |
| Environment example | `apps/citizen-mobile/.env.example` |
| Entry points | `apps/citizen-mobile/lib/main.dart`, `lib/main_live.dart`, `lib/main_demo.dart`, `lib/demo_app.dart` |
| App composition | `lib/app/app.dart` |
| Shell/navigation | `lib/app/app_shell.dart` |
| Auth gate | `lib/app/auth_gate.dart` |
| Theme | `lib/app/theme.dart` |
| Config | `lib/core/app_config.dart` |
| HTTP client/transport | `lib/core/api_client.dart`, `lib/core/api_transport.dart` |
| Session | `lib/services/session_manager.dart`, `lib/services/session_store.dart` |
| Reporting gateway | `lib/services/http_report_gateway.dart`, `lib/services/simulated_report_gateway.dart` |
| Read repositories | `lib/services/event_repository.dart`, `lib/services/incident_repository.dart` |
| Models | `lib/models/session.dart`, `lib/models/report.dart`, `lib/models/disaster_event.dart`, `lib/models/public_incident.dart` |
| Screens | `lib/features/home/home_screen.dart`, `lib/features/home/emergency_info_screen.dart`, `lib/features/events/events_screen.dart`, `lib/features/reporting/incident_report_screen.dart`, `lib/features/incidents/my_reports_screen.dart`, `lib/features/incidents/nearby_incidents_screen.dart`, `lib/features/incidents/incident_status_screen.dart`, `lib/features/profile/profile_screen.dart`, `lib/features/auth/login_screen.dart`, `lib/features/auth/splash_screen.dart` |
| Shared UI | `lib/shared/badges.dart`, `lib/shared/state_views.dart` |
| Tests | `test/app_shell_test.dart`, `test/demo_variant_test.dart`, `test/gateway_and_repository_test.dart`, `test/models_test.dart`, `test/reporting_flow_test.dart`, `test/session_manager_test.dart`, `test/support/fakes.dart` |
| Android build | `android/app/build.gradle.kts`, `android/settings.gradle.kts`, `android/gradle/wrapper/gradle-wrapper.properties` |
| Android manifests | `android/app/src/main/AndroidManifest.xml`, `src/debug/AndroidManifest.xml`, `src/live/AndroidManifest.xml`, `src/demoDebug/AndroidManifest.xml`, `src/profile/AndroidManifest.xml` |
| Android activity | `android/app/src/main/kotlin/.../MainActivity.kt` |
| Artifacts | `artifacts/mobile/*.apk`, `artifacts/phase-m2/*.apk`, `artifacts/phase-m2/SHA256SUMS.txt` |

### 2.2 Main Website — active globe source

| Area | Path |
| --- | --- |
| Package/config | `apps/main-web/package.json`, `package-lock.json`, `.env.example`, `vite.config.ts` |
| Entry/router | `src/main.tsx`, `src/RootApp.tsx` |
| Globe page | `src/pages/OverviewPage.tsx` |
| Flat workspace page | `src/pages/GeospatialPage.tsx` |
| Shared map engine | `src/components/GeospatialMap.tsx` |
| Map style/sources | `src/lib/geospatialStyle.ts` |
| Basemap metadata/AOI validation | `src/lib/geospatial.ts` |
| Globe camera helpers | `src/lib/overview.ts` |
| Clustering | `src/lib/clusters.ts` |
| Region shortcuts | `src/lib/regions.ts` |
| Map view models | `src/lib/viewModel.ts` |
| Loaded-snapshot search | `src/lib/mapSearch.ts` |
| Event detail hook | `src/data/useEventDetail.ts` |
| App data provider | `src/data/AppDataContext.tsx` |
| API client/types | `src/lib/api.ts`, `src/lib/types.ts` |
| Detail/panels/search | `src/components/MapDetailPanel.tsx`, `src/components/MapSearch.tsx`, `src/components/MapLayers.tsx`, `src/components/RefreshPanel.tsx`, `src/components/EventDetail.tsx` |
| Styles | `src/styles/overview.css`, `src/styles/geospatial.css` |
| Tests | `src/geospatial.test.mjs`, `src/overview.test.mjs`, `src/mapUi.test.mjs`, `src/render.test.mjs`, `src/api.test.mjs`, `src/refresh.test.mjs`, and the other `src/*.test.mjs` files listed in `package.json` |
| Dormant classic map | `src/App.tsx`, `src/pages/MapPage.tsx`, `src/components/MapCanvas.tsx` |

### 2.3 Backend and contracts

| Area | Path |
| --- | --- |
| Router | `backend/app/api/router.py` |
| Incident routes | `backend/app/api/routes/incidents.py` |
| Event routes | `backend/app/api/routes/events.py` |
| Auth routes | `backend/app/api/routes/auth.py` |
| Hazard/source routes | `backend/app/api/routes/hazards.py`, `backend/app/api/routes/sources.py` |
| Refresh routes | `backend/app/api/routes/refresh.py` |
| Risk/weather routes | `backend/app/api/routes/risk.py`, `backend/app/api/routes/weather.py` |
| Satellite routes | `backend/app/api/routes/satellite.py` |
| Incident repository | `backend/app/incidents/repository.py` |
| Public projection | `backend/app/incidents/public_view.py` |
| Incident schemas | `backend/app/incidents/schemas.py` |
| Core models | `backend/app/core/models.py` |
| Config | `backend/app/core/config.py` |
| Error envelope | `backend/app/main.py` (around `_error_response`), `backend/app/api/middleware.py` |
| Contracts | `shared/contracts/incident_submission.v1.json`, `shared/contracts/public_incident.v1.json`, `shared/contracts/disaster_event.v1.json` |
| Baseline docs | `docs/architecture.md`, `docs/security.md`, `docs/api-contracts.md`, `docs/phase-m2-citizen-app-shell-report.md`, `docs/phase-b1-geospatial-workspace-2026-10-31.md` |

### 2.4 Prior M2 evidence

`docs/phase-m2-citizen-app-shell-report.md` is the current technical description of the M2 app. Its section 7 documents the exact endpoint mapping, section 10 documents the My Reports authorization assessment, and section 15 documents the known limitations (no device verification, no revocation, no citizen history, no proximity, no push, no camera/evidence, no token refresh, debug signing, large debug APKs).

---

## 3. API contract inventory

### 3.1 Common shape

Success responses use an envelope:

```json
{ "data": {}, "meta": { "request_id": "..." } }
```

List responses add pagination metadata where applicable (`limit`, `offset`, `count`, `total`). Errors use:

```json
{ "error": { "code": "...", "message": "...", "details": {} } }
```

The backend rejects unknown sensitive fields, validates coordinates and timestamps at the boundary, and sets IDs, timestamps, role, organization, classification, and audit context server-side.

### 3.2 Endpoints relevant to the citizen experience

| Method and path | Access | Used by current app | Contract notes |
| --- | --- | --- | --- |
| `POST /api/v1/auth/login` | Public | Flutter | Body `{email, password}`; returns `data.access_token`, `expires_in`, `user.{email,role}`. Bearer token is HMAC-signed with server-defined expiry. |
| `POST /api/v1/incidents` | Citizen bearer | Flutter, web operational console | Body `{category, description, location_text?, latitude?, longitude?, observed_at?}`; server sets unverified/reported/risk/classification. Returns the reporter’s own record, not the public projection. Duplicate returns 409 with existing ID. |
| `GET /api/v1/incidents` | Public | Flutter | Public projection list; optional `bbox`. Citywide, not organization-scoped. No pagination contract in the current route beyond `meta`; the Flutter repository reads the full list. |
| `GET /api/v1/incidents/{id}` | Public | Flutter | Public projection; rejected records return 404. |
| `GET /api/v1/incidents/review-queue` | Verifier/rescue operator bearer | Web operational console | Organization-scoped operational queue; not citizen-accessible. |
| `GET /api/v1/incidents/{id}/timeline` | Verifier/rescue operator bearer | Web operational console | Organization-scoped audit/timeline; not citizen-accessible. |
| `GET /api/v1/incidents/{id}/audit` | Verifier/rescue operator bearer | Web operational console | Organization-scoped audit; not citizen-accessible. |
| `POST /api/v1/incidents/{id}/verification` | Verifier bearer | Web operational console | Verification transition; not citizen-accessible. |
| `PATCH /api/v1/incidents/{id}/observed-status` | Verifier/rescue operator bearer | Web operational console | Lifecycle transition; not citizen-accessible. |
| `GET /api/v1/events` | Public | Flutter, web | Provider-sourced official events. Filters: `hazard`, `bbox`, `occurred_from`, `occurred_to`, `verification_status`; `limit` 1–200; `offset` 0–100000. |
| `GET /api/v1/events/{id}` | Public | Web | One official event. |
| `GET /api/v1/hazards` | Public | Web | Hazard taxonomy for labels/filters. |
| `GET /api/v1/sources` | Public | Web | Provider/source registry and freshness metadata. |
| `GET /api/v1/health` | Public | Web | Liveness/readiness without provider details. |
| `GET /api/v1/ingestion/refresh/status` | Public | Web | Active/latest manual refresh job and cooldown. |
| `GET /api/v1/ingestion/refresh` | Public | Web | Recent refresh jobs. |
| `POST /api/v1/ingestion/refresh` | Public (local demo boundary) | Web | Triggers allowlisted official-provider ingestion; rate-limited and cooldown-guarded; not an authenticated operational action. |
| `GET /api/v1/risk/assessments` | Public demo | Dormant classic map only | Synthetic demo risk polygons; not used by the active globe. |
| `GET /api/v1/risk/assessments/point` | Public demo | Dormant classic map only | Rule-based point risk heuristic; not validated; not used by the active globe. |
| `GET /api/v1/weather/context` | Public | Dormant classic map only | Model rainfall context; not used by the active globe. |
| `GET /api/v1/satellite/provider` | Public | None in these flows | Capability/status only. |
| Protected satellite/rescue/alert routes | Role-scoped bearer | None in Citizen App | Out of scope; must not be exposed to citizens. |

### 3.3 Current citizen app endpoint mapping

| App capability | Endpoint | Auth |
| --- | --- | --- |
| Sign in | `POST /api/v1/auth/login` | None |
| Submit report | `POST /api/v1/incidents` | Citizen bearer |
| Home/Events official feed | `GET /api/v1/events?limit=&offset=` | None |
| Home/Nearby public reports | `GET /api/v1/incidents` | None |
| Public status | `GET /api/v1/incidents/{id}` | None |
| My Reports history | **No endpoint exists** | — |

### 3.4 Current globe endpoint mapping

The active globe/workspace uses the website’s `AppDataContext` and `useEventDetail`:

- `GET /health`
- `GET /hazards`
- `GET /sources?limit=200`
- `GET /events?limit=200&offset=0..400` (maximum 600 loaded records)
- `GET /events?bbox=...&limit=200` for region shortcuts
- `GET /events/{id}` for selected-event revalidation
- `GET /ingestion/refresh/status`

It does **not** call `/incidents`, `/risk`, `/weather`, or `/satellite`. The globe has no authentication token and no user concept. The operational Incident Management page is a separate website page with its own sign-in and review-queue calls; it is not wired to the globe.

### 3.5 Contract gaps for the unified app

- No `GET /incidents/mine`.
- No `GET /incidents/mine/{id}`.
- No contract for a citizen-scoped incident layer on the globe with exact or operational fields.
- No public contract for filtered incident pagination (the public list route currently has no explicit page size/offset parameters; the Flutter repository reads the whole list).
- No token refresh or revocation contract.
- No reverse-geocode contract.
- No offline snapshot/version contract.
- No push/notification contract.

---

## 4. Live versus Demo differences

The flavors are not a cosmetic theme switch. They differ at the Android package, manifest, entry point, dependency wiring, authentication path, and network behavior levels.

| Dimension | Live | Demo |
| --- | --- | --- |
| Entry point | `main.dart` / `main_live.dart` → `runLiveApp()` | `main_demo.dart` → `runDemoApp()` |
| Application ID | `com.resqnet.citizen` | `com.resqnet.citizen.demo` |
| App label | RESQNET Citizen Live | RESQNET Citizen Demo |
| INTERNET | Present in debug and live manifests | Removed in `demoDebug`; cleartext false |
| Auth gate | `AuthGate` (restore/splash/login/shell) | Bypassed; opens `AppShell` directly |
| Report gateway | `HttpReportGateway` → `POST /auth/login`, `POST /incidents` | `SimulatedReportGateway`; no HTTP; deterministic local references |
| Session store | `SecureSessionStore` (`flutter_secure_storage`) | `InMemorySessionStore` |
| Official events | `HttpEventRepository` | `UnavailableEventRepository` |
| Public incidents | `HttpIncidentReadRepository` | `UnavailableIncidentReadRepository` |
| API base URL | Required for release; debug Android fallback `http://10.0.2.2:8000/api/v1` | Not used |
| Home banners | Live prototype/unverified messaging | Standalone demo banner; no fake data |
| My Reports | “Unavailable” explanation; session reference | “Demo has no account/history” message |
| Submission result | Server-issued incident ID; 409 duplicate reference | Simulated reference such as `DEMO-0001` |
| Network proof | INTERNET permission only where configured | Manifest-level no-INTERNET in `demoDebug` |

**Consolidation implications**

1. **Application ID is the install identity.** A single primary APK must choose one package ID. The existing `com.resqnet.citizen` Live package is the natural choice. The Demo package cannot be “upgraded” into the Live package; it installs alongside it and shares no app-private storage.
2. **The entry point is compile-time wiring.** A single `main.dart` must construct the correct gateway/session store. That can be a build-time `--dart-define` switch, a runtime “Demo mode” selection, or a hybrid. It cannot rely on two `main_*.dart` files being selected by the Android flavor if the flavor dimension is removed.
3. **Manifest permissions merge.** A unified Live APK must keep INTERNET for backend access. If Demo is also inside that APK, the manifest-level “Demo has no INTERNET” guarantee is lost. Demo isolation must then be enforced in Dart: inject only the simulated gateway and an in-memory store, and never construct an HTTP transport in Demo mode. A separate `demoDebug` build can remain as an internal QA artifact if the hard manifest proof is still valued.
4. **Cleartext policy.** Debug builds allow cleartext for local development. Release must be HTTPS-only. The unified app must not carry the debug cleartext setting into release.
5. **Existing artifacts must be preserved.** This audit does not delete or rebuild any flavor or APK. Future consolidation should keep the M2 APKs for regression comparison.

**Recommended consolidation policy**

- One application ID: `com.resqnet.citizen`.
- One primary Live APK.
- Live is the default and the only mode that contacts the backend.
- Demo remains available as an explicit, clearly labeled mode inside the unified app if product requires it; it uses only `SimulatedReportGateway` + `InMemorySessionStore` and a code-level network guard.
- Optionally keep a separate `demoDebug` QA build for the manifest-level no-INTERNET proof. That build is not the primary APK.
- Do not silently remove the Demo experience or the existing APKs.

---

## 5. Globe technology and source inventory

All statements in this section are from active source inspection, not screenshots.

### 5.1 Stack and versions

| Component | Version/evidence | Role |
| --- | --- | --- |
| React | `^19.0.0`; lockfile 19.3.1 | UI |
| Vite | `^7.0.0`; lockfile 7.3.7 | Build/dev server |
| TypeScript | `^5.0.0` | Strict typing |
| MapLibre GL JS | `^6.16.0`; lockfile 6.16.0 | WebGL map and true globe projection |
| TerraDraw | `^1.39.0`; lockfile 1.39.0 | Rectangle/polygon/select drawing |
| TerraDraw MapLibre adapter | `^1.5.0`; lockfile 1.5.0 | TerraDraw ↔ MapLibre integration |
| supercluster | `9.1.0` (pinned) | Marker clustering |
| Leaflet | `^1.9.4`; lockfile 1.9.4 | Dormant classic map only |
| react-leaflet | `^5.0.0`; lockfile 5.0.0 | Dormant classic map only |

### 5.2 Active map surfaces

| Route | Component | Projection | Notes |
| --- | --- | --- | --- |
| `/overview` | `OverviewPage` + `GeospatialMap` | `"globe"` | Immersive landing; satellite default; markers hidden below zoom 2.35; responsive landing zoom |
| `/map` | `GeospatialPage` + `GeospatialMap` | default `"mercator"` | Advanced flat workspace |
| `/geospatial` | `GeospatialPage` + `GeospatialMap` | default `"mercator"` | Compatibility/legacy variant of the same workspace |
| `/events`, `/sources`, `/incidents` | Non-map pages | — | Official events, source registry, operational incident console |

The globe is a real MapLibre projection, not a CSS sphere. `GeospatialMap.tsx` calls `map.setProjection({ type: "globe" })` after style load, sets a decorative sky, and records `data-projection` / `data-projection-active` / `data-projection-error` attributes for verification. If the projection call throws, the error is surfaced rather than hidden behind a substitute image.

### 5.3 Basemap sources

| Basemap | Provider | URL | Type | Max native zoom | Caveat |
| --- | --- | --- | --- | ---: | --- |
| Default | OpenStreetMap | `https://tile.openstreetmap.org/{z}/{x}/{y}.png` | Raster | 19 | Reference streets; OSM tile usage policy applies; production should use a contracted provider |
| Satellite | NASA GIBS | `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg` | Raster | 8 | **Static Blue Marble reference composite**, not live, event-time, flood-extent, or damage imagery |
| Terrain | OpenStreetMap + AWS Terrain Tiles | `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png` | `raster-dem` + hillshade | 15 | Relief shading is visual context only; it is not a flood, slope, or exposure model; no 3D terrain mesh is enabled |

All three are keyless. MapTiler is intentionally absent. Attribution is carried in the style sources and in the UI. Satellite is described in code and UI as a static reference composite.

### 5.4 Projection and coordinates

- MapLibre uses `[longitude, latitude]` (WGS84).
- Event markers are built from `event.location.latitude` / `longitude`; records without coordinates are not plotted.
- AOI geometry is a GeoJSON `Polygon` with one closed linear ring in `[longitude, latitude]` order.
- `summarizeAoi` computes bounds and a spherical ring area; it does not invent an analysis footprint.
- The dormant Leaflet code converts GeoJSON `[lon, lat]` to Leaflet `[lat, lon]`; this is not part of the active globe.

### 5.5 Camera, zoom, rotation, and navigation

- Overview center: `OVERVIEW_CENTER = [78.96, 20.59]` (Asia/India facing).
- Overview desktop zoom: `OVERVIEW_ZOOM = 1.98`.
- Overview marker threshold: `OVERVIEW_MARKER_MIN_ZOOM = 2.35`.
- Responsive landing zoom: `overviewLandingZoom(width, height)` clamps to the marker-safe range, with a minimum of 0.9 and a marker-safe cap of 2.13.
- Shared map defaults: center `[18, 8]`, zoom `1.6`, min zoom 0, max zoom 18.
- `maxPitch` is 85 in globe mode and 60 in flat mode; `dragRotate` is enabled.
- Built-in navigation/scale controls are optional; Overview uses custom toolbar/dock controls.
- Map API: `zoomIn`, `zoomOut`, `resetNorth`, `resetView`, `flyToBounds`, `flyToEvent`, `getZoom`.
- Cluster click eases to the cluster center and caps expansion at zoom 12.
- Overview hides markers below `OVERVIEW_MARKER_MIN_ZOOM`; the landing globe stays clean.

### 5.6 Layer management

`buildWorkspaceStyle()` creates one style containing every basemap so event/AOI state survives basemap switches:

- background
- OSM raster layer
- NASA GIBS raster layer (hidden by default)
- hillshade layer (hidden by default)

Basemap switching toggles visibility/opacity/saturation/brightness/contrast via `setLayoutProperty` and `setPaintProperty`; it does not replace the style. Event layers include cluster, cluster-count, unclustered-point, and highlight layers for selected/context/nearby records. Selected and nearby records are partitioned out of clustering so their points remain visible.

### 5.7 Rectangle and polygon AOI

- TerraDraw modes: rectangle, polygon, select.
- While drawing, map panning is disabled to avoid gesture conflicts.
- Escape cancels a draw.
- Edit mode supports drag/midpoints/deletable vertices.
- Validation: exactly one ring; at least three vertices plus closing point; closed ring; no repeated corners; no antimeridian crossing; no self-intersection; maximum 500 vertices; minimum area `0.0001 km²`.
- One AOI at a time; a new draw replaces the previous one.
- Clear and edit commands are explicit.
- The AOI is browser-session context only. It is not saved, not sent to the backend, and not an analysis result, flood extent, or evidence.
- AOI area is computed client-side.

### 5.8 Refresh and contextual panels

- Website shell refresh starts a manual official-provider ingestion job and reports active/latest/cooldown status. It is not a satellite refresh and does not fetch new imagery.
- `AppDataContext` loads up to 600 events (3 × 200) from the official feed.
- Region shortcuts issue `GET /events?bbox=...&limit=200`; they are documented rectangles, not political borders.
- Overview contextual panel shows scope, basemap, AOI, layer/legend state, and selected-event details.
- Geospatial workspace intelligence panel shows scope, basemap, AOI, layers, legend, selected event, nearby loaded records, and shareable event links.
- Map search searches only the loaded snapshot; it is not an external geocoder and does not query a new area.

### 5.9 Functional versus visual-only controls

**Functional**

- Basemap switch (default/satellite/terrain) with real tile layers.
- Zoom in/out, rotate/north reset, reset view.
- Event marker selection, hover popup, cluster expansion.
- Hazard/date/freshness filters over loaded official events.
- Region shortcuts using documented bbox rectangles.
- Loaded-snapshot search.
- Rectangle/polygon AOI draw, edit, clear, validate.
- Contextual panel, legend, event detail, nearby loaded records.
- URL state for basemap/panel/selected event.
- Refresh official-provider ingestion.

**Visual-only or explicitly limited**

- Satellite imagery is a static NASA Blue Marble reference composite, not live or event-time imagery.
- Terrain is hillshade/reference context, not a flood/slope/exposure model, and no 3D terrain mesh is enabled.
- Globe atmosphere/sky is decorative.
- Markers are hidden at globe scale; this is intentional, not missing data.
- Search is not a gazetteer and cannot find places outside loaded records.
- AOI is context only; it does not perform spatial analysis, exposure, or damage assessment.
- “Planned modules” buttons explain that the module is unavailable; they are not working features.
- There is no operational incident layer, no live satellite layer, no flood-extent layer, no damage layer, and no weather/risk layer on the active globe.

### 5.10 API dependencies and configuration

- Website API base URL: `VITE_API_BASE_URL`, default `http://localhost:8000/api/v1`.
- Requests: 12-second timeout; GET retries twice; POST/PATCH default to zero retries; envelope validation; GET coalescing unless token/signal.
- No bearer token in `AppDataContext`; the globe’s event data is public.
- External tile hosts are loaded directly by MapLibre. The WebView origin and tile CORS behavior must be validated before embedding.
- Backend CORS requires explicit origins; wildcard is rejected at startup.

### 5.11 Performance and responsive behavior

- Maximum loaded official events in the website: 600 (3 pages × 200).
- supercluster handles clustering; selected/nearby points are excluded from clusters.
- `ResizeObserver` resizes the MapLibre canvas.
- Responsive CSS breakpoints:
  - `overview.css`: 1100, 860, 640, 420 px; reduced-motion support.
  - `geospatial.css`: 1180, 960, 720, 440 px; reduced-motion support.
- Overview’s landing zoom is computed from viewport dimensions and measured globe growth, capped below the marker threshold.
- Marker counts and cluster expansion are bounded.
- No performance measurement (FPS, memory, cold start, WebGL context loss) was performed in this audit. Any claim about mid-range Android performance would be unverified.

---

## 6. Three mobile integration approaches

### 6.1 Definitions

- **A. Embed the existing globe page in a Flutter WebView.** Load the existing `OverviewPage` (or a built website URL/bundle) inside a WebView, optionally with a JS bridge for event selection.
- **B. Extract the globe into a reusable web module.** Move `GeospatialMap`, `geospatialStyle`, `geospatial`, `overview`, `clusters`, `viewModel`, and the minimum event/marker adapter into a renderer-only module with a typed bridge. The native Flutter layer fetches data and hosts the module in a bundled WebView.
- **C. Build a native Flutter geospatial experience.** Add a Flutter map/MapLibre-native dependency and reimplement globe, basemaps, markers, clusters, AOI, and controls in Dart.

### 6.2 Comparison

| Criterion | A. Existing page in WebView | B. Reusable renderer-only web module | C. Native Flutter |
| --- | --- | --- | --- |
| Existing code reuse | Highest: reuses page, shell-like panels, search, AOI, globe | High: reuses the map engine, style, AOI, clustering; drops website shell/router/data provider | Low: no verified native globe implementation exists in the repo |
| Development complexity | Low initial; high integration/debugging because the full website expects its router, provider, CSS, and data context | Medium: extraction + bridge + bundle + Flutter host; clear seams | High: new map dependency, globe support verification, AOI/clustering/controls reimplementation |
| Mid-range Android performance | Unverified. Full React page + map + website chrome inside WebView; more memory/DOM than a renderer-only module | Unverified but lower than A; renderer-only module, fewer DOM/UI layers | Potentially best, but unverified for true globe; depends on native map engine |
| Touch/gesture support | MapLibre gestures work in browser; WebView/Flutter gesture conflicts and back navigation need handling | Same MapLibre gestures, but full-screen module can own gestures cleanly | Native gestures can be excellent, but you must rebuild every interaction and validate touch AOI |
| WebGL compatibility | Requires WebView WebGL; device/WebView version dependent; no evidence collected | Same WebGL dependency, smaller surface; explicit WebGL failure state possible | Native map engine avoids WebView WebGL, but globe parity/availability is unverified |
| Backend auth/API connectivity | Full website fetches its own API; WebView origin/CORS and token handling are ambiguous | Native owns API calls; module receives public data via bridge; no CORS for API and no token in WebView | Native owns API calls; straightforward bearer handling |
| Offline behavior | Website offline states depend on its build/data provider; caching uncontrolled | Host controls online/offline, can pass last snapshot or explicit empty state; module must not fake data | Host controls everything; can add native cache/queue later |
| Security implications | Broadest: remote/full app content, navigation, token/CORS, caching, JS bridge | Smaller: local bundled assets, strict message schema, no token, no arbitrary navigation | No WebView attack surface; new native dependencies/permissions still need review |
| Maintenance cost | High coupling: website UI changes can break the mobile embed; two release surfaces | Medium: one shared renderer module; website and mobile consume the same engine; bridge contract must be versioned | Highest ongoing: separate native map implementation diverges from the website globe |

### 6.3 Recommendation

**Choose B.** It is the only approach that preserves the verified true MapLibre globe and AOI/clustering behavior while giving the unified app a clean security and data boundary.

Why B over A:

- The active globe page depends on `AppDataProvider`, hash routing, website CSS, the app shell, refresh state, and website-only controls. Embedding the whole page would bring all of that into the mobile app, including a second API client and a second data lifecycle.
- A full-page WebView would either need the existing website’s API/CORS setup or a fragile URL/token handoff. B avoids both by making the module data-agnostic.
- A renderer-only module has a much smaller attack surface: bundled local assets, no arbitrary navigation, no bearer token in the WebView, and a strict message schema.

Why B over C:

- The repository contains a working MapLibre globe; it contains no native Flutter globe implementation. C would discard the verified implementation and require a new map stack whose globe parity and mid-range performance are unknown.
- C is the right fallback only if the B device gate fails and product accepts a native map that may not deliver the same true-globe experience.

**Hard condition:** B is recommended only if a Stage 2 device gate proves that the chosen WebView renders the MapLibre globe with usable touch performance on the target mid-range Android device. If that gate fails, do not ship a fake globe; either fall back to C with an honest map experience or keep the globe unavailable with a clear explanation.

### 6.4 Why not A as the target

A is acceptable as a short-lived spike to prove the existing globe can run in a WebView, but it is not the target architecture:

- It couples mobile releases to website UI changes.
- It duplicates API/auth/session decisions inside the WebView.
- It makes offline and error states harder to keep honest.
- It expands the WebView attack surface for little benefit once B’s extraction is done.

### 6.5 Why not C as the target

C is not justified by current repository evidence:

- No Flutter map/globe dependency exists.
- The native globe capability of any candidate plugin is unverified.
- Reimplementing AOI, clustering, basemap switching, marker semantics, and selected/context/nearby states would be a large, high-risk effort.
- The result could still be less capable than the existing globe, which would violate “without losing functionality.”

---

## 7. Recommended architecture

### 7.1 Target shape

```text
┌─────────────────────────────────────────────────────────────┐
│ Flutter Android app — one package com.resqnet.citizen       │
│                                                             │
│  AuthGate / SessionManager (secure storage, expiry, 401)    │
│  Native API client (bearer token, public reads, writes)     │
│                                                             │
│  Home | Globe | Official Events | Report | My Reports       │
│                                      Profile (app-bar)      │
│                                                             │
│  Globe screen                                               │
│   ├─ bundled renderer-only web module (WebView)             │
│   │   MapLibre globe + basemaps + markers + AOI             │
│   └─ typed postMessage bridge (no token, no API calls)      │
│                                                             │
│  Native screens for event detail, incident detail, report,  │
│  my reports, profile                                        │
└─────────────────────────────────────────────────────────────┘
              │
              ▼
   FastAPI /api/v1 public reads + citizen bearer write/history
```

### 7.2 One app, one primary APK

- Package ID: `com.resqnet.citizen`.
- One launcher entry point: `main.dart`.
- Live is the default mode and the only mode that contacts the backend.
- Demo mode, if retained in the same binary:
  - is selected explicitly and labeled;
  - injects only `SimulatedReportGateway` and `InMemorySessionStore`;
  - never constructs an HTTP transport;
  - has a code-level network guard and tests proving no requests;
  - keeps a visible “Demo — not live” banner.
- Keep the existing `demoDebug` build as an optional internal QA artifact if the manifest-level no-INTERNET proof is still required. The primary APK remains Live.
- Do not delete the old flavors or artifacts during the transition; preserve them for regression comparison.
- Release signing must be configured before the APK is described as production-ready. The current debug signing is a known limitation, not a shipped security decision.

### 7.3 Navigation

Recommended primary navigation:

- Bottom bar: **Home, Globe, Official Events, Report, My Reports** (5 destinations).
- **Profile** via a persistent app-bar avatar/action, opening the existing Profile screen as a first-class destination.

Rationale: Material bottom navigation is comfortable at 3–5 destinations; six labels at 320–360 dp would crowd touch targets. Profile is lower-frequency and fits an app-bar action without losing the screen. If strict six-item bottom navigation is required, test 6 destinations at 320 dp and 360 dp before committing; do not assume it fits.

### 7.4 Screen data sources

| Screen | Primary data | Secondary data | Honest unavailable state |
| --- | --- | --- | --- |
| Home | `GET /health`, `GET /events?limit=3`, `GET /incidents` (public preview) | Session (email/expiry) | Backend unreachable; empty feed is not a safety signal |
| Globe | `GET /events` (official layer), `GET /incidents` with `bbox` (public incident layer) | Basemap tiles from OSM/GIBS/AWS | WebGL unavailable; tiles unavailable; no events loaded; no incidents loaded |
| Official Events | `GET /events?limit=20&offset=...` | `GET /events/{id}` for detail | Empty, error, retry; no invented severity |
| Incident Reporting | `POST /incidents` (citizen bearer) | Session; optional globe-picked coordinates | Not signed in; offline; duplicate 409 with existing reference; submission failure |
| My Reports | New `GET /incidents/mine` (citizen bearer) | New `GET /incidents/mine/{id}` | Endpoint unavailable; empty history; backend error |
| Profile | Session manager | — | Storage warning; expiry; local sign-out only |

### 7.5 Authentication and session handling

- `AuthGate` wraps all six screens, including the Globe. Public globe data could render without a token, but a single gate keeps navigation and session behavior consistent.
- The session token stays in Flutter secure storage and the native API client. It is **not** placed in a WebView URL, DOM, localStorage, or bridge message.
- The globe module receives only public event/incident data. If a future operational layer needs authorization, the native layer fetches it and sends data, not the token.
- On 401, clear the session, close/clear the globe selection, and return to login. On lifecycle resume, re-check expiry as the current app does.
- There is no refresh token; the app re-authenticates after expiry. Do not claim otherwise.
- Sign-out is local; the UI must continue to say the server session was not revoked.

### 7.6 Globe bridge contract

The module is renderer-only. Proposed messages (versioned, validated, no token):

**Host → module**

```json
{ "type": "init", "payload": { "locale": "en", "theme": "dark", "basemap": "satellite", "projection": "globe", "initialCenter": [78.96, 20.59], "initialZoom": 1.98, "markerMinZoom": 2.35 } }
{ "type": "setEvents", "payload": { "revision": 1, "events": [] } }
{ "type": "setIncidents", "payload": { "revision": 1, "incidents": [] } }
{ "type": "selectEvent", "payload": { "eventId": "..." } }
{ "type": "flyTo", "payload": { "latitude": 0, "longitude": 0, "zoom": 5 } }
{ "type": "setBasemap", "payload": { "basemap": "terrain" } }
{ "type": "setOnline", "payload": { "online": false } }
```

**Module → host**

```json
{ "type": "ready", "payload": { "webgl": true, "mapLibreVersion": "6.16.0" } }
{ "type": "eventSelected", "payload": { "eventId": "..." } }
{ "type": "incidentSelected", "payload": { "incidentId": "..." } }
{ "type": "locationPicked", "payload": { "latitude": 0, "longitude": 0, "source": "long-press" } }
{ "type": "viewportChanged", "payload": { "bounds": {}, "zoom": 0, "center": [] } }
{ "type": "aoiChanged", "payload": { "geometry": {}, "areaKm2": 0, "vertexCount": 0 } }
{ "type": "webglUnavailable", "payload": {} }
{ "type": "error", "payload": { "code": "...", "message": "..." } }
```

Rules:

- Validate every inbound message against a schema; ignore unknown types.
- No `eval`, no arbitrary JS injection, no generic “call any method” bridge.
- Bundled local assets; no remote navigation; external links open the system browser.
- The bridge carries public data only. Do not send or accept auth tokens.
- The host owns retry/refresh; the module only renders the latest snapshot and reports local interaction events.

### 7.7 Event and incident separation

Keep the concepts separate in storage, API, labels, and UI:

- **Official disaster event** (`/events`): provider-sourced, full provenance, source severity, freshness, verification state. Not a citizen report.
- **Public incident report** (`/incidents`): citizen observation, privacy-reduced projection, separate verification/risk/observed-status fields. Not an official event.
- **Own incident** (`/incidents/mine`, proposed): the caller’s own record with exact own fields, authorized by ownership.

On the globe:

- Two independent layers with distinct legends and counts: “Official events” and “Public reports (approximate locations)”.
- Never merge a public incident into the official event feed.
- Never present an unverified incident as official or verified.
- Rejected incidents remain absent from the public layer.
- The globe’s incident marker opens the public incident detail available to citizens. It must not promise description/exact coordinates/reporter identity, because the public contract withholds them.

### 7.8 Report prefill from the globe

- The module emits `locationPicked` with WGS84 latitude/longitude.
- The host stores a pending selection and opens the Report screen.
- The form prefills the coordinates and shows a “Picked from globe” chip; the user must still complete the description and submit.
- No auto-submit. No continuous location tracking. No background location permission.
- If the Report screen already has a draft, ask before replacing the coordinates.
- If the user cancels or clears the selection, clear the pending value.
- If the user submits without coordinates, leave both empty; the contract requires both-or-neither.

### 7.9 My Reports

- Use a new citizen-scoped endpoint; do not call `GET /incidents` and filter locally.
- The endpoint must return only records where `reporter_user_id` equals the authenticated user and the record is in the caller’s organization scope.
- The response may include the caller’s own description, exact coordinates, location text, observed/reported timestamps, statuses, risk, source, and classification.
- It must not return another citizen’s record, another organization’s record, or any operational note/audit field.
- Non-owned IDs should return 404, not leak existence.
- Pagination, sorting (newest first), and empty/error states are required.
- Demo mode continues to use local simulated references only.

### 7.10 Offline and unavailable states

- No fabricated globe, events, incidents, or history when the backend/tiles are unavailable.
- Globe: if WebGL fails, show a clear “3D globe unavailable on this device” state; do not substitute a flat image and call it a globe. If tiles fail, keep markers/controls honest and label the basemap unavailable.
- Events/incidents: show the last in-memory snapshot only if it is explicitly labeled with its fetch time; otherwise show unavailable. No persistent cache is assumed.
- Report: disable submission when offline; preserve the draft in memory; do not claim delivery or queue it unless a real queue is implemented.
- My Reports: unavailable if the endpoint/cache is unavailable; do not infer history from the public feed.
- Demo: fully local and explicitly labeled; works without network.
- Connectivity should be inferred from request failures initially. Adding a connectivity package is a separate dependency decision, not part of this audit.

### 7.11 Preserved versus new functionality

**Preserved**

- Live/Demo gateway split and simulated submissions.
- Secure session storage, expiry handling, 401 clearing.
- Official event reads and pagination.
- Public incident reads and public status.
- Authenticated submission, validation, duplicate-reference handling.
- Profile/session details and local sign-out.
- Android INTERNET/cleartext hardening and existing artifacts.

**New**

- Globe screen with MapLibre globe module and bridge.
- Official-event and public-incident layers with separate labels.
- Globe event/incident selection to native details.
- Globe location pick to report prefill.
- Citizen-scoped My Reports contract and screen.
- Single-package/one-primary-APK consolidation.
- Offline/WebGL/tile honest states for the globe.

**Still missing unless separately authorized**

- Live satellite/event-time imagery.
- Flood extent/damage analysis.
- Reverse geocoding.
- Push notifications.
- Photo/evidence upload.
- Token refresh/revocation.
- Production signing.
- Any operational/responder data in the citizen app.

---

## 8. Missing backend capabilities

### 8.1 Must-have: citizen-scoped incident history

**Proposed contract**

```http
GET /api/v1/incidents/mine?limit=20&offset=0
Authorization: Bearer <citizen token>
```

Response: the existing `IncidentListEnvelope` shape, containing only the caller’s own records.

```json
{
  "data": [
    {
      "id": "uuid",
      "category": "flood",
      "description": "own narrative",
      "location": {
        "label": "own location text",
        "latitude": 12.9716,
        "longitude": 77.5946
      },
      "observed_at": "2026-11-02T08:00:00Z",
      "reported_at": "2026-11-02T08:05:00Z",
      "observed_status": "reported",
      "estimated_risk": "unknown",
      "verification_status": "unverified",
      "source": "citizen_report",
      "is_demo": false
    }
  ],
  "meta": { "request_id": "...", "limit": 20, "offset": 0, "count": 1, "total": 1 }
}
```

Optional detail:

```http
GET /api/v1/incidents/mine/{incident_id}
Authorization: Bearer <citizen token>
```

Requirements:

- Derive user and organization from the token; never accept a client-supplied user/org.
- Filter by `reporter_user_id == user.id` and `organization_id == user.organization_id`.
- Return 404 for a non-owned or nonexistent ID.
- Require the `citizen` role; do not expose this route to unauthenticated or operator callers as a citizen history.
- Paginate, sort newest first, and bound the page size.
- Keep the public projection unchanged; do not add own-record fields to it.
- Add a shared contract, backend tests, and docs.
- Tests must cover: citizen A cannot read citizen B in the same organization; cross-organization denial; unauthenticated 401; non-citizen 403; empty history; pagination; own exact fields present; public feed unchanged.

**Why this is required:** the current My Reports screen is correct to refuse local filtering. The public feed is citywide, privacy-reduced, and does not expose the reporter’s own description or exact coordinates. Filtering it would not produce a trustworthy history and could expose other citizens’ records.

### 8.2 Required for the proposed globe incident layer

The existing public `GET /incidents` and `GET /incidents/{id}` are sufficient for a **public, approximate** incident layer. No new backend endpoint is required if the product accepts that layer’s limits:

- location is coarse/approximate;
- description and reporter identity are withheld;
- rejected reports are absent;
- unverified/under-review reports are explicitly unverified.

If the product requires an **operational incident** layer with exact coordinates or internal details, that is a new authorized contract for a different role scope. It must not be bolted onto the public projection and must not be exposed to citizens.

### 8.3 Useful but not blocking

- **Token refresh/revocation.** Current sessions simply expire and the user signs in again. A refresh endpoint and revocation semantics would improve UX and security, but are not required for the first unified build.
- **Reverse geocoding.** The report form currently accepts optional location text. A server-side geocode proxy could turn a picked point into a human label, but it adds a provider, rate limits, privacy, and terms. Not required.
- **Public incident pagination.** The public list route currently has no explicit page parameters. A bounded page contract would help a dense globe/mobile client, but the app can use `bbox` and the existing list at demo scale.
- **Offline snapshot/version contract.** A versioned snapshot endpoint could support honest offline reads. Without it, the app should show unavailable rather than stale data.
- **Push/status notifications.** Requires provider/account decisions and delivery infrastructure. Not in scope.
- **Evidence upload.** Requires untrusted-input validation, storage, malware scanning, access control, and a contract. Not in scope.

### 8.4 Explicitly not missing

- Official event list/detail: implemented.
- Public incident list/detail: implemented.
- Authenticated citizen submission: implemented.
- Duplicate detection with existing reference: implemented.
- Public privacy projection: implemented.
- Hazard taxonomy and source registry: implemented.
- Manual official-source refresh: implemented (with the documented public-trigger limitations).

---

## 9. Security and performance risks

| Risk | Impact | Evidence/current state | Required mitigation |
| --- | --- | --- | --- |
| WebView origin/CORS | API calls from a WebView may fail or force permissive CORS | Website API client uses `fetch`; backend CORS requires explicit origins | Make the module renderer-only; native fetches API; pass public data over bridge. Do not weaken backend CORS. |
| Token exposure in WebView | Bearer token in URL/DOM/localStorage could leak | Current app keeps token in secure storage and native client | Do not pass token to the globe. If a future layer needs auth, pass data only. |
| Arbitrary JS bridge | A broad bridge can become a native-code execution surface | No WebView exists today | Strict message schema, allowlist, no `eval`, no generic method calls, bundled local assets. |
| Remote navigation | WebView could be navigated to untrusted pages | No WebView exists today | Block external navigation; open external links in the system browser; restrict to bundled asset origin. |
| WebGL unavailable | Globe blank or crashes on some devices | MapLibre globe requires WebGL; no device test in this audit | Detect WebGL/context failure; show an honest unavailable state; do not fake a globe. Device gate before Stage 3. |
| Mid-range performance | WebView + MapLibre may be slow or memory-heavy | No FPS/memory measurement; debug APK 170.4 MiB | Measure on target hardware; cap events; cluster; avoid website chrome; provide a fallback decision point. |
| Tile provider terms/availability | OSM/GIBS/AWS may rate-limit or change | Keyless public tiles; OSM production guidance says use a contracted provider | Respect attribution/terms; evaluate a tile provider before scale; do not claim guaranteed availability. |
| Static satellite misread as live | Users may think Blue Marble is current imagery | Source/UI describe it as static reference | Keep the static-reference label in the mobile UI; never call it live/event-time. |
| Public location privacy | Rounded points can still be identifying | Public projection is precision reduction, not anonymization | Keep public layer approximate; do not add exact coordinates; do not claim anonymity. |
| My Reports via public feed | Would expose other citizens’ reports and produce wrong history | Public feed is citywide | Implement `/incidents/mine`; keep the current refusal until then. |
| Demo merged into Live | Manifest-level no-INTERNET proof is lost | Demo currently removes INTERNET | Code-level network guard + tests; keep optional demoDebug QA artifact if proof is required. |
| Cleartext in release | Local HTTP could be used in production | Debug allows cleartext; release should not | Release HTTPS-only; verify merged manifest. |
| Debug signing | Cannot be treated as a production identity | Release uses debug signing | Configure release signing before production claims; do not claim production readiness. |
| Offline behavior | Users may mistake stale/absent data for live | No persistent cache or queue | Explicit offline banners; no fabricated data; disable submit; do not claim delivery. |
| Accessibility | Map-only interactions can exclude users | Map controls have labels; WebView accessibility is unverified | Provide native lists/controls as alternatives; test TalkBack; keep text event/incident lists. |
| APK size | 170 MiB debug artifacts; WebView assets add size | Existing debug APKs are large | Measure release size; do not use debug size as release evidence; consider asset compression. |
| Background/lifecycle | Token expiry or WebView state loss on resume | AuthGate rechecks expiry; WebView behavior unverified | Recheck session on resume; restore map state from host; handle 401 by closing the globe. |

---

## 10. Staged implementation plan

No stage below is authorized by this audit. Each stage requires explicit approval, and the strict boundaries of the current task remain in force until then.

### Stage 0 — Decision and device gate (no product code)

**Goal:** decide Demo policy and prove the WebView/WebGL path is viable before committing.

- Approve one package ID (`com.resqnet.citizen`) and the Demo-mode policy.
- Build a throwaway WebView harness (outside the app source or in an isolated branch) that loads the existing globe module/page.
- Test on the target mid-range Android device: WebGL context, globe render, pan/zoom/rotate, marker tap, cluster, AOI draw, memory, back navigation, rotation, background/foreground.
- Record cold start, map-ready time, frame behavior, crashes/ANRs, and WebView version.
- **Exit gate:** globe renders and is usable; or the project chooses the C fallback with an honest non-globe map.
- **Rollback:** discard the harness; no app source changed.

### Stage 1 — Backend citizen history contract

**Goal:** make My Reports real and authorized.

- Add `GET /api/v1/incidents/mine` (and optional detail).
- Add `shared/contracts/citizen_incident_history.v1.json`.
- Add backend tests for ownership, role, pagination, empty/error, and public-feed non-regression.
- Update `docs/api-contracts.md` and `docs/architecture.md`.
- **Exit gate:** two-citizen isolation test passes; public projection unchanged; contract documented.
- **Rollback:** revert the additive route/contract; no data migration required.

### Stage 2 — Extract the renderer-only globe module

**Goal:** create a reusable module without changing the website’s behavior.

- Extract `GeospatialMap`, `geospatialStyle`, `geospatial`, `overview`, `clusters`, `viewModel`, and the minimal marker/event adapter into a dedicated web module.
- Define the bridge contract from section 7.6.
- Make the module data-agnostic: no `fetch`, no `AppDataContext`, no router, no app shell, no token.
- Keep the main website consuming the same engine so its behavior does not regress.
- Build the module as a static bundle suitable for local APK assets; verify MapLibre worker URL resolution.
- Add module tests for bridge parsing, AOI, marker/cluster behavior, and WebGL failure state.
- **Exit gate:** `npm run typecheck`, module tests, website tests, and website build pass; module contains no API calls.
- **Rollback:** keep the existing website path; ship no module.

### Stage 3 — Flutter Globe screen and bridge

**Goal:** add the sixth screen without disturbing existing flows.

- Add the approved WebView dependency (requires separate dependency approval).
- Bundle the module in app assets; no remote URL.
- Implement the full-screen Globe screen with native top bar and the renderer-only WebView.
- Implement the bridge with strict schema validation; no token.
- Native API client fetches official events and public incidents; pass them to the module.
- Implement WebGL/tile/offline unavailable states.
- Keep the existing five tabs and navigation behavior; add Globe as a destination.
- **Exit gate:** globe loads from local assets on the target device; marker selection reaches native; no token in WebView; back navigation works; offline state is honest.
- **Rollback:** remove the Globe destination and dependency; existing app remains.

### Stage 4 — Interactions and My Reports

**Goal:** complete the required workflows.

- Globe official-event marker → native official event detail (`GET /events/{id}`).
- Globe public-incident marker → native public incident detail (`GET /incidents/{id}`), with public-projection limits stated.
- Globe location pick → Report tab prefill; user confirms and submits; no auto-submit.
- Separate legends/labels/counts for official events and public reports.
- Implement My Reports using `/incidents/mine`; remove the temporary “unavailable” state only when the endpoint is verified.
- Add duplicate handling and offline/unavailable states to the new flows.
- **Exit gate:** end-to-end report from globe pick to submission to My Reports works with a citizen token; another citizen’s records are not visible; official and public layers remain distinct.
- **Rollback:** disable the Globe/My Reports routes; existing reporting remains.

### Stage 5 — Single APK consolidation

**Goal:** one app, one primary APK, without losing working functionality.

- Move to one application ID and one entry point.
- Decide Demo as an in-app mode or an internal QA artifact.
- Merge manifests deliberately: INTERNET for Live; release cleartext false; no location/camera permissions unless separately approved.
- Implement the Demo network guard and tests if Demo is in the same binary.
- Configure release signing (separate security task) before production claims.
- Build one primary Live APK; preserve old flavor artifacts.
- **Exit gate:** one package, one launcher, correct permissions, Demo cannot make network calls, fresh install and upgrade paths verified.
- **Rollback:** restore the previous flavor build configuration; old APKs remain.

### Stage 6 — Validation and hardening

**Goal:** prove the claims or state the gaps.

- Run the full validation matrix in section 11.
- Record device, WebView version, network conditions, and exact results.
- Fix regressions before adding any later-phase provider or operational feature.
- Write a completion report that separates verified behavior from unverified assumptions.
- **Exit gate:** all required checks pass; known limitations are documented; no unverified “production-ready” claim.

---

## 11. Exact validation criteria

No validation command was run during this audit. The following are the pass/fail criteria for the future authorized implementation.

### 11.1 Source and scope

- `git status` shows only intended files for the approved stage.
- No changes to `apps/main-web` behavior unless the module-extraction stage is approved.
- No changes to backend contracts except the additive citizen-history contract.
- No secrets, tokens, credentials, or provider keys in source, logs, fixtures, or screenshots.
- No deletion of existing flavors or APK artifacts.

### 11.2 Contract and backend

| Check | Pass condition |
| --- | --- |
| `GET /incidents/mine` unauthenticated | `401` |
| `GET /incidents/mine` as non-citizen | `403` |
| Citizen A reads own history | Only A’s records; exact own fields present |
| Citizen B in same organization | Cannot see A’s records |
| Citizen in another organization | Cannot see A’s records |
| Non-owned/nonexistent detail ID | `404` |
| Pagination | `limit`/`offset` honored; `meta.total` correct |
| Empty history | Valid empty list, not an error |
| Public feed regression | Public projection fields and 404 behavior unchanged |
| Duplicate submission | `409` with existing incident ID; no second record |
| Validation | Invalid coordinates/description return structured `422` |
| Existing backend suite | All existing tests pass; new ownership tests pass |

### 11.3 Web module

| Check | Pass condition |
| --- | --- |
| `npm run typecheck` | No errors |
| `npm test` | All existing web tests pass |
| `npm run build` | Production build succeeds |
| Module source scan | No `fetch`, no API client, no `AppDataContext`, no router, no token |
| Bridge schema tests | Accepted messages parsed; unknown types ignored; malformed messages rejected |
| Globe render | True globe projection active; no blank canvas |
| AOI tests | Rectangle/polygon validate; self-intersection/too-small/too-many-vertices rejected |
| Worker URL | MapLibre worker loads from bundled assets |
| Tile CORS | OSM/GIBS/AWS tiles load in the target WebView origin; failures shown honestly |
| WebGL failure | Explicit unavailable state; no fake globe image |

### 11.4 Flutter

| Check | Pass condition |
| --- | --- |
| `flutter analyze` | No issues |
| `flutter test` | All existing 75 declarations plus new tests pass |
| New bridge tests | Init/setEvents/select/locationPicked/error/webglUnavailable handled |
| Report prefill tests | Globe coordinates populate the form; no auto-submit; cancel clears |
| My Reports tests | Own-only, empty, loading, error, unauthorized states |
| Session tests | Expired restore → login; 401 → login; non-citizen rejected |
| Demo tests | Simulated gateway only; no HTTP transport constructed; no network calls |
| Widget layout | No overflow at 320×640, 360×640, 412×915, tablet, and landscape |
| Back navigation | Returns to previous state; does not exit unexpectedly |

### 11.5 Android and APK

| Check | Pass condition |
| --- | --- |
| `aapt dump badging` | One package `com.resqnet.citizen`; one launcher; expected label |
| `apkanalyzer manifest permissions` | INTERNET present for Live; no location/camera/storage unless approved |
| Release cleartext | `usesCleartextTraffic` false / HTTPS-only |
| Debug cleartext | Local development only; not in release |
| Fresh install | Installs and launches on clean device |
| Upgrade | Upgrades the previous Live package with the same signing identity; no false data-loss claim |
| Old Demo package | Coexists or is intentionally retired; old artifacts preserved |
| APK size | Measured and reported; debug size not presented as release size |
| Signing | Release signing configured before any production claim |
| Demo network guard | Demo mode makes zero backend requests; verified by test/fake transport and, if separate build, by manifest inspection |

### 11.6 Device and interaction

Run on a physical mid-range Android phone (not only an emulator), and record the Android version, WebView version, RAM, and chipset.

| Workflow | Pass condition |
| --- | --- |
| Globe load | Globe appears within the agreed startup budget; no crash/ANR |
| Pan/zoom/rotate | All gestures respond; no stuck gesture; back still works |
| Marker tap | Correct official event detail opens |
| Incident marker tap | Correct public incident detail opens; public limits stated |
| Cluster tap | Expands to a sensible zoom; no dead end |
| AOI draw/edit/clear | Touch drawing works; validation errors are clear; AOI is not sent to backend |
| Location pick | Long-press/click sets coordinates; Report tab prefills; no auto-submit |
| Report submit | Citizen token required; success returns reference; duplicate preserves reference |
| My Reports | Shows only the signed-in citizen’s own records |
| Session expiry | App returns to login; globe selection/state cleared safely |
| Offline | Globe/tiles/events/incidents show honest unavailable states; no fabricated data; submit disabled |
| Rotation/background | State survives or restores honestly; no duplicate submission |
| Accessibility | TalkBack can reach navigation and non-map equivalents; map controls have labels |
| Stability | No crash, OOM, or ANR during a sustained session |

### 11.7 Security and privacy

- No bearer token appears in a WebView URL, DOM, localStorage, bridge message, log, or screenshot.
- WebView navigation is restricted to bundled assets; external links open the system browser.
- Bridge accepts only known message types and validates payloads.
- Release build is HTTPS-only; debug cleartext is not merged into release.
- Public incident UI never shows description, reporter identity, organization, source, exact coordinates, or internal notes.
- My Reports never calls the public feed to synthesize history.
- Official events and public incidents remain separate in labels, legends, and detail screens.
- Static satellite imagery and hillshade are labeled as reference/context, not live analysis.
- No claim of anonymity, safety, live satellite, real-time dispatch, or production readiness without evidence.

### 11.8 Performance measurement

Record, on the target device:

- Cold start to app interactive.
- Globe screen open to first rendered globe.
- Map-ready to first marker/cluster render.
- Pan/zoom/rotate responsiveness.
- AOI draw responsiveness.
- Memory after 5 minutes of globe use.
- Any WebGL context loss, crash, or ANR.
- Tile failure/retry behavior.

Set numeric pass thresholds explicitly before Stage 3. Do not claim “smooth,” “fast,” or “optimized” without measurements.

### 11.9 Regression and reporting

- Existing Flutter tests pass.
- Existing backend tests pass.
- Existing web tests/typecheck/build pass.
- Public incident contract tests pass unchanged.
- Main website globe behavior is unchanged unless module extraction is approved and verified.
- The completion report lists: changed files, commands and results, device/WebView versions, verified behaviors, unverified behaviors, known limitations, and the next authorized step.
- No service, alert delivery, model, or live imagery is claimed operational without environment/test evidence.

---

## Appendix A — Audit evidence inspected

**Flutter:** `pubspec.yaml`, `.env.example`, all `lib/` entry points, app shell, auth gate, session manager/store, API client/transport, gateways, repositories, models, all feature screens, shared UI, all test files, Android Gradle files, all manifests, Gradle wrapper, artifacts.

**Main website:** `package.json`, `package-lock.json`, `vite.config.ts`, `src/main.tsx`, `src/RootApp.tsx`, `src/App.tsx` (dormant), `OverviewPage`, `GeospatialPage`, `MapPage` (dormant), `GeospatialMap`, `MapCanvas` (dormant), `AppDataContext`, `useEventDetail`, `api.ts`, `geospatial.ts`, `geospatialStyle.ts`, `overview.ts`, `clusters.ts`, `regions.ts`, `viewModel.ts`, `mapSearch.ts`, detail/search/layer/refresh components, overview/geospatial CSS, and the test inventory.

**Backend/contracts:** router, incident/event/auth/hazard/source/refresh/risk/weather/satellite routes, incident repository/public projection/schemas, core models/config, error envelope, shared contracts, and baseline docs.

**Artifacts:** file sizes and SHA-256 values were recomputed read-only; no APK was modified, rebuilt, installed, or deleted.

## Appendix B — Limitations of this audit

1. No build, test, analyze, install, or device run was performed. Test counts are static declarations, not pass results.
2. No WebView/WebGL performance measurement was performed. Any performance conclusion is conditional on Stage 0.
3. No screenshots were used. Visual claims are limited to what the source/styles state.
4. The active website was not run in a browser during this audit; route behavior is derived from source.
5. Mid-range Android performance, tile CORS in a WebView, and MapLibre worker loading from APK assets remain unverified until Stage 0/3.
6. The report intentionally does not claim production readiness. Release signing, token revocation/refresh, production identity, operational privacy, and provider terms remain open.
