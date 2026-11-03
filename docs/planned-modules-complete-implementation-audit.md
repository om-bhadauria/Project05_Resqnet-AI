# RESQNET-AI — Planned Modules Complete Implementation Audit

- **Audit date:** 2026-11-03
- **Scope:** the 15 Main Website modules that the website currently marks as **Planned**, plus the
  separately requested Incident Management UI change.
- **Application state audited:** `apps/main-web` at commit-time working tree (hash routing,
  `RootApp` mounted), FastAPI backend with the running local service on `127.0.0.1:8000`,
  `apps/rescue-dashboard`, and `apps/citizen-mobile`.
- **Rule applied:** a module is not complete because a route, nav entry, component, table, or
  migration exists. Completion requires the frontend, backend, real data path, and tests to work
  together for the module's stated purpose.

This audit did not modify the database, apply migrations, add dependencies, call new external
providers, or start any module implementation. The only code change is the Incident Management UI
removal recorded in Section 6.

---

## 1. Executive summary

### 1.1 What is actually delivered on the Main Website

`apps/main-web/src/RootApp.tsx` mounts exactly five pages:

| Route | Page | State |
| --- | --- | --- |
| `#/overview` | `OverviewPage` | Working, map-first global overview of ingested events |
| `#/map` and `#/geospatial` | `GeospatialPage` (global / compatibility variant) | Working MapLibre workspace with AOI and event layers |
| `#/events` | `EventsPage` | Working list/detail over official provider events |
| `#/incidents` | `IncidentsPage` | Working public, privacy-reduced incident feed (operator UI removed, Section 6) |
| `#/sources` | `SourcesPage` | Working provider registry, health, manual refresh |

Everything else in `apps/main-web/src/lib/nav.ts` is a disabled nav button labelled **Planned**
(`ENABLED_PATHS` at line 69, `MODULE_UNAVAILABLE_MESSAGE` at line 77). The Overview page also
renders a "Planned modules" list. No planned module has a route or a page.

### 1.2 Result of auditing the 15 planned modules

- **0 of 15** is a complete main-website module today.
- **9 of 15** have meaningful existing backend or data foundations:
  Weather, Cyclone, Earthquake, Flood, Wildfire, Satellite, AI Risk, Rescue Teams, Audit Trail.
- **6 of 15** have no backend domain at all:
  Safe Route Planning, Hospitals & Medical, Shelters & Safe Zones, Emergency Resources,
  Analytics & Insights, Reports & History.
- **0 of 15** requires a database reset, and **none** should start with a migration.
- **Two** modules can be completed at an honest, limited scope with only frontend work:
  **Weather Intelligence** (existing API) and **AI Risk Analysis** (existing rule-based API,
  exposed as a rule-based indicator, not ML).
- **Three more** (Cyclone, Earthquake, Wildfire) can be delivered as **official-event monitoring
  workspaces** using the existing events API and hazard taxonomy, but only at generic-record
  fidelity: track, magnitude/depth, perimeter, and hotspot products do not exist.
- **Seven** cannot be completed without new validated data, credentials, or a processing/analysis
  system: Satellite Intelligence, Flood Intelligence (real extent), ML risk, Safe Routes,
  Hospitals, Shelters, Emergency Resources.

### 1.3 Existing reusable capabilities

| Capability | Evidence | Reuse |
| --- | --- | --- |
| Official event ingestion | GDACS, EONET, USGS adapters; 3 registered sources; manual refresh jobs | Foundation for all hazard workspaces |
| Canonical event read API | `GET /api/v1/events` with hazard, bbox, time, verification, pagination; `GET /events/{id}` | One API for Cyclone, Earthquake, Flood, Wildfire |
| Hazard taxonomy | `GET /api/v1/hazards`, version 1.0; `shared/contracts/hazard_taxonomy.v1.json` | Shared filter vocabulary, no per-hazard enum duplication |
| Map engine and AOI | `GeospatialPage`, MapLibre, terra-draw, clusters, layer controls | Shared geospatial surface |
| Incident APIs | Public projection, review queue, verification state machine, timeline, evidence, mine | Rescue and audit modules |
| Rescue APIs | Teams, tasks, assignment/reassignment, status, history, audit | Rescue Teams workspace |
| Weather API | `GET /api/v1/weather/context` (Open-Meteo, no key), cache, staleness, limitations | Weather Intelligence |
| Risk API | `GET /api/v1/risk/assessments` and `/point`, rule version `flood-rules-v0.1` | AI/risk exposure at demo fidelity |
| Satellite scaffolding | Provider registry, discovery adapters, storage/retrieval, AOI/product/acquisition/job/result tables | Satellite module once credentials and processing exist |
| Audit data | `audit_events` rows written for incidents, rescue tasks, satellite jobs | Audit Trail read model |
| Auth and RBAC | scrypt passwords, HMAC bearer tokens, `citizen` / `verifier` / `rescue_operator` roles, org scoping | Operator-facing modules |
| Async UI primitives | `StatePanel`, bounded API client, retries, envelope validation | Every new page without a new pattern |

### 1.4 Data observed at audit time (read-only)

The running API reported **920 canonical events**; the SQLite file read earlier in the same session
reported 890 rows, so the database grew between the read-only count and the API query (a manual
refresh or service activity). This task did not modify the database.

| Hazard query | Rows returned by `GET /events?hazard=...` |
| --- | ---: |
| `earthquake` | 582 |
| `wildfire` | 327 |
| `cyclone` | 2 |
| `flood` | 0 |

Other observed rows: 4 incidents (all demo fixtures), 3 users, 3 rescue teams, 3 rescue tasks,
7 assignments, 16 audit events, 6 refresh jobs, 3 data sources, 0 satellite rows. The satellite
provider endpoint reported `provider: "disabled"`, `download_enabled: false`,
`processing_enabled: false`. The risk endpoint returned four polygons, all `is_demo: true`.

---

## 2. Readiness classification

The requested six categories are used as the **primary** classification. A module can carry
additional conditions; those are listed in its detailed section.

| # | Category | Modules |
| ---: | --- | --- |
| 1 | Already implemented and working | **None of the 15 as a Main Website module.** Five platform capabilities are complete (ingestion, events API, incident API, rescue API, auth/RBAC). |
| 2 | Partially implemented | Weather Intelligence, Cyclone Monitoring, Earthquake Monitoring, Flood Intelligence, Wildfire Monitoring, Satellite Intelligence, AI Risk Analysis, Rescue Teams, Audit Trail (9) |
| 3 | Requires frontend development | Weather, Cyclone, Earthquake, Flood, Wildfire, AI Risk, Rescue Teams, Analytics, Reports, Audit (10) |
| 4 | Requires backend/API development | Satellite processing, Rescue Teams CRUD, Analytics, Reports, Audit global API, Safe Routes, Hospitals, Shelters, Emergency Resources, hazard-specific event attributes (Cyclone/Earthquake/Wildfire) |
| 5 | Requires external data provider or credentials | Satellite (CDSE/ASF/MPC live access), Safe Routes (routing engine), Cyclone track products, Earthquake ShakeMap, Wildfire hotspots/perimeter, notifications/dispatch |
| 6 | Requires new validated datasets or hardware | Flood extent/depth/exposure, AI/ML risk, Hospital registry, Shelter registry, Resource inventory, Road closures/accessibility |

### 2.1 Per-module classification table

| Module | Primary classification | Secondary conditions | Can start immediately with existing data? |
| --- | --- | --- | --- |
| Weather Intelligence | 3 — frontend | None for the current API | **Yes** |
| Cyclone Monitoring | 3 — frontend (generic records) | 4 and 5 for track/intensity/wind radii | **Yes**, at generic fidelity |
| Earthquake Monitoring | 3 — frontend (generic records) | 4 for magnitude/depth, 5 for ShakeMap | **Yes**, at generic fidelity |
| Flood Intelligence | 6 — validated data | 3 for demo UI, 2 for point heuristic | UI yes; real intelligence no |
| Wildfire Monitoring | 3 — frontend (generic records) | 5 for perimeter/hotspots/spread | **Yes**, at generic fidelity |
| Satellite Intelligence | 5 — credentials | 4 processing engine, 3 frontend, 6 evaluation data | No |
| AI Risk Analysis | 6 — validated data (ML) | 3 to expose the existing rule-based score | Exposure yes; ML no |
| Rescue Teams | 3 — frontend | 4 for team CRUD/availability, 5 for dispatch | **Yes**, with a main-web operator session |
| Safe Route Planning | 4 — backend/API | 5 routing provider, 6 closures/accessibility | No |
| Hospitals & Medical | 4 — backend/API | 6 validated facility/capacity data | No |
| Shelters & Safe Zones | 4 — backend/API | 6 validated shelter/status data | No |
| Emergency Resources | 4 — backend/API | 6 inventory/depot data | No |
| Analytics & Insights | 4 — backend/API | 3 frontend; existing event/incident/rescue data is sufficient | **Yes**, after an aggregation API |
| Reports & History | 4 — backend/API | 3 frontend; existing data is sufficient for operational summaries | **Yes**, after report definitions |
| Audit Trail | 4 — backend/API | 3 frontend; audit rows already exist | **Yes**, with an authorization decision |

### 2.2 Modules completable immediately with existing project data and integrations

"Immediately" means no new external provider, no new validated dataset, and no schema change
unless explicitly noted. Any schema change still requires migration approval.

1. **Weather Intelligence** — one routed page over the existing weather API.
2. **AI Risk Analysis (indicator exposure)** — one routed page over the existing rule-based
   endpoint and demo polygons, labelled as uncalibrated and demo.
3. **Cyclone / Earthquake / Wildfire monitoring (generic event workspaces)** — one shared,
   hazard-parameterized workspace over the events API and map engine.
4. **Rescue Teams (main website)** — UI over the existing rescue APIs, after a main-web operator
   session layer is added.
5. **Audit Trail** — a global read API/UI over existing `audit_events`, after the authorization
   decision (which role may read all audit rows).
6. **Analytics & Insights** — aggregation endpoints over existing events, incidents, rescue tasks,
   and audit rows; no external data.
7. **Reports & History** — operational summaries/exports from existing data; no external data.

---

## 3. Module audits

### 3.1 Weather Intelligence

**Current state**

- Backend endpoint: `backend/app/api/routes/weather.py:17` — `GET /api/v1/weather/context`
  with `latitude` and `longitude`; service injected from app state.
- Provider: `backend/app/weather/provider.py` and `service.py`, Open-Meteo, no API key.
  Cache TTL, stale-after window, provenance, freshness, and limitations are implemented.
- Contract: `shared/contracts/weather_context.v1.json`. Tests: `backend/tests/test_weather_context.py`.
- Frontend: a `WeatherContextCard` exists only in the unmounted legacy `apps/main-web/src/App.tsx:395`;
  `main.tsx` mounts `RootApp` only. There is no route and the nav item is disabled.

**Exact gaps**

- No `/weather` page, route, or nav activation.
- No map point selection feeding the weather request.
- No severe-weather alerts, station observations, historical archive, or forecast horizon UI.
- The legacy card is dead code and must not be counted as delivered.

**Dependencies**

- None external for the current endpoint. Weather provider is already integrated and tested.

**Implementation approach**

1. Add a `WeatherPage` and route; activate the nav item.
2. Reuse the map engine in a point-selection mode (click or coordinate entry) and the existing
   `StatePanel` for loading/error/stale/unavailable.
3. Display provider, freshness, cache age, staleness window, and the limitations list verbatim.
4. Do not add an "alerts" section until an alert provider exists; show "not available" instead.

**Verification criteria**

- Route renders without a backend error; a point request returns and displays temperature, wind,
  precipitation, provenance, and freshness.
- Stale and unavailable states are visible and not presented as current.
- No alert, station, or historical claim appears.
- Frontend tests for state mapping; build and existing suites pass.

**Classification:** 2 partially implemented, 3 requires frontend.

---

### 3.2 Cyclone Monitoring

**Current state**

- GDACS cyclone/tropical-storm records are normalized into canonical events with
  `hazard_category` `cyclone` or `tropical_storm`; the live API returned 2 cyclone rows.
- The events API supports `hazard`, bbox, time, verification, and pagination
  (`backend/app/api/routes/events.py:18`).
- The event model (`backend/app/core/models.py:477`) is hazard-neutral: it stores title,
  description, location label, coordinates, geometry, occurrence/update times, verification,
  and duplicate state. Provider severity/status live on the source record.
- No cyclone page, track, intensity history, wind radii, forecast cone, landfall, or surge data.

**Exact gaps**

- No dedicated route/UI; no hazard-specific rendering.
- No track geometry or intensity time series; the raw provider payload is intentionally not stored,
  and no extraction exists for track fields.
- No official track/intensity provider integration beyond GDACS event records.
- No alert/advisory model.

**Dependencies**

- Frontend workspace: none beyond existing APIs.
- Hazard-specific attributes: backend schema extension and ingestion extraction (migration approval).
- Track/intensity products: external official provider and authorization (5).

**Implementation approach**

1. Phase A: shared hazard workspace filtered to `cyclone` and `tropical_storm`, showing exactly the
   fields that exist, plus explicit "track and intensity not available" states.
2. Phase B: add a hazard detail payload (typed columns or a validated JSON attribute block) and map
   GDACS fields that are actually available; never synthesize a track.
3. Phase C: add an official track provider only after authorization, with provenance and freshness.

**Verification criteria**

- Hazard filter returns only cyclone/tropical-storm events; counts match the API.
- No track, cone, wind radius, or landfall is rendered unless a provider supplied it.
- Empty result is shown as "no ingested records", not "no cyclone risk".
- Backend contract and ingestion tests cover any new field.

**Classification:** 2 partially implemented, 3 frontend, 4 and 5 for real cyclone products.

---

### 3.3 Earthquake Monitoring

**Current state**

- USGS records are ingested as canonical events; the live API returned 582 earthquake rows.
- The events list/detail and map already render these records generically.
- The model has no magnitude or depth column. Source severity is a provider string
  (`backend/app/core/models.py:533`), and USGS magnitude appears only inside provider/title text.
- No dedicated page, magnitude/depth filters, ShakeMap, "did you feel it", or aftershock context.

**Exact gaps**

- Dedicated route and earthquake-specific presentation.
- Magnitude/depth extraction and filtering; these require a schema/ingestion change.
- ShakeMap/intensity and aftershock products require external providers.

**Dependencies**

- Frontend: existing events API.
- Magnitude/depth: backend model + ingestion + contract + migration approval.
- ShakeMap: USGS product integration (5).

**Implementation approach**

1. Phase A: shared hazard workspace filtered to `earthquake`, with generic event fields and honest
   "magnitude/depth not extracted" labels where applicable.
2. Phase B: extract magnitude/depth from USGS into validated fields; add range filters and tests.
3. Phase C: optional ShakeMap/intensity layer behind a provider flag.

**Verification criteria**

- Hazard filter and counts are correct.
- Magnitude/depth only appear when present in the source record; missing values stay missing.
- No intensity, damage, or casualty claim is derived from magnitude alone.
- Contract and ingestion tests pass for the new fields.

**Classification:** 2 partially implemented, 3 frontend, 4 for attributes, 5 for ShakeMap.

---

### 3.4 Flood Intelligence

**Current state**

- Point risk: `GET /api/v1/risk/assessments/point` uses `flood-rules-v0.1`
  (`backend/app/risk_engine/service.py:27`), weather context, and public incident evidence.
- Area risk: `GET /api/v1/risk/assessments?bbox=...` returns four static synthetic polygons, all
  `is_demo: true` (`DEMO_RISK_POLYGONS`, line 53). The live endpoint returned 4 demo features.
- The events API returned 0 `flood` events, so there is no official flood event feed to browse.
- No satellite extent, water mask, terrain filtering, depth, or exposure pipeline.

**Exact gaps**

- No routed flood page; the point-risk card is unmounted legacy code.
- No real flood extent, depth, recurrence, or population/infrastructure exposure.
- The rule engine is explicitly uncalibrated and demo-labelled.
- No hydrological inputs (river gauges, rainfall accumulation, DEM, SAR/optical imagery).

**Dependencies**

- UI: existing point/area risk endpoints.
- Real intelligence: satellite/imagery pipeline, hydrological data, validated calibration datasets,
  and domain validation (5 and 6).

**Implementation approach**

1. Phase A: flood workspace over the existing point assessment and demo polygons, clearly labelled
   "rule-based demo; not calibrated; not an official warning".
2. Phase B: expose the contributing factors and uncertainty already returned by the engine.
3. Phase C (separate authorization): ingestion of real flood observations/extent and a calibrated
   model; do not present demo polygons as live flood extent.

**Verification criteria**

- Demo fixtures are always labelled; no polygon is presented as observed water.
- Missing data produces "unknown", never "safe".
- Point assessment shows method version, inputs, freshness, and uncertainty.
- Any calibration claim is backed by evaluation evidence.

**Classification:** 2 partially implemented, 3 for demo UI, 6 for real flood intelligence.

---

### 3.5 Wildfire Monitoring

**Current state**

- EONET and GDACS wildfire records are ingested as canonical events; the live API returned
  327 wildfire rows.
- No dedicated page; generic events list/map can show these records.
- No perimeter, hotspot, thermal anomaly, smoke, spread, or fire-danger product.

**Exact gaps**

- Dedicated route/UI and wildfire-specific fields.
- Active-fire detections (for example FIRMS) and perimeter products require external providers.
- No burned-area or spread modelling.

**Dependencies**

- Frontend: existing events API.
- Fire products: external provider credentials/authorization and ingestion adapters (5).
- Spread/perimeter modelling: validated datasets and processing (6).

**Implementation approach**

1. Phase A: shared hazard workspace filtered to `wildfire`, clearly labelled as provider event
   records, not a fire perimeter.
2. Phase B: add hotspot/perimeter layers only after a provider is authorized and ingestion is
   implemented with provenance and freshness.

**Verification criteria**

- Only provider-supplied geometry is mapped; no generated perimeter.
- Stale and missing records remain visible.
- Hazard filter counts match the API; no "contained" or "safe" claim.

**Classification:** 2 partially implemented, 3 frontend, 5 for fire products.

---

### 3.6 Satellite Intelligence

**Current state**

- Backend domain exists: provider registry (`backend/app/satellite/registry.py`), CDSE/ASF/MPC
  catalog discovery adapters, storage/retrieval framework, AOIs, products, acquisitions,
  processing jobs, results, and audit tables.
- The provider is `disabled` by default (`backend/app/core/config.py:152`); the live status endpoint
  reported `enabled: false`, `download_enabled: false`, `processing_enabled: false`.
- Processing is explicitly absent: `app.state.satellite_processing_engine = None`
  (`backend/app/main.py:232`).
- Tests exist for registry, MPC STAC discovery, multi-provider behavior, storage, and preflight.
- No satellite frontend page; the nav item is disabled.

**Exact gaps**

- No live provider credentials or operational authorization; CDSE OAuth preflight exists but is not
  verified against production.
- No raster processing, flood extent, confidence, or exposure pipeline.
- No acquisition/download workflow proven with real imagery (storage fails closed without transport).
- No frontend for AOIs, search, jobs, or results.
- No evaluated accuracy dataset.

**Dependencies**

- External provider credentials and explicit authorization (5).
- Processing engine/worker and storage operations (4).
- Evaluation data and domain review (6).
- Frontend (3).

**Implementation approach**

1. Phase A: read-only satellite workspace over the existing provider status, AOIs, products, jobs,
   and results, with every capability shown as disabled until configured. No fake imagery.
2. Phase B: authorize and verify CDSE/ASF/MPC credentials; run one real discovery with provenance.
3. Phase C: implement and validate the processing pipeline on sample scenes before exposing results.
4. Phase D: only then add flood extents/exposure with uncertainty and review states.

**Verification criteria**

- No imagery, extent, or confidence is displayed unless it comes from a recorded acquisition and
  processing result.
- Provider status and limitations are visible; disabled capabilities are not hidden.
- Processing results carry method version, inputs, timestamps, and review state.
- Real-provider verification evidence exists before any "live" claim.

**Classification:** 2 partially implemented, 4 processing, 5 credentials, 6 evaluation.

---

### 3.7 AI Risk Analysis

**Current state**

- `flood-rules-v0.1` produces a deterministic point score from weather, public incidents, and
  static factors; it returns contributions, uncertainty/availability handling, and `is_demo`.
- Four demo area polygons are returned for area queries.
- No ML model, training data, validation, calibration, drift monitoring, or explainability surface
  beyond the rule contributions.
- The point-risk card is unmounted legacy code; no route.

**Exact gaps**

- Dedicated route/UI.
- A trained, validated model and evaluation dataset; there is no ML lifecycle.
- Model registry, versioning, monitoring, and human review of predictions.
- Clear separation of predicted risk from observed incidents and verification (already a project
  invariant, but must be visible in the UI).

**Dependencies**

- UI: existing risk API (3).
- ML: validated historical datasets, labelling, evaluation, and domain approval (6).

**Implementation approach**

1. Phase A: a risk workspace that exposes the rule-based score as an **indicator**, with method
   version, factors, demo labels, and the "not a safety guarantee" warning.
2. Phase B (separate authorization): data collection, model training, offline evaluation, and a
   human-reviewed rollout. Do not call the rule engine "AI" or "predictive ML".

**Verification criteria**

- Method version and demo/real inputs are visible.
- Predicted risk, observed status, and verification remain separate in labels and layout.
- No precision/accuracy claim without an evaluation report.
- Low risk or missing data never renders as "safe".

**Classification:** 2 partially implemented, 3 for exposure, 6 for ML.

---

### 3.8 Rescue Teams

**Current state**

- Backend is implemented and tested: `GET /rescue-teams`, list/create tasks,
  assign/reassign, status transitions, assignment history, and audit
  (`backend/app/api/routes/rescue_tasks.py:24-71`), all restricted to `rescue_operator`.
- The rescue dashboard has a working command center, map, team assignment, task status, and audit.
- The Main Website has no rescue page, no operator session, and no team/task UI.
- Live DB contains 3 teams, 3 tasks, 7 assignments, all seeded demo data.

**Exact gaps**

- No main-web route/UI.
- Main website has no login/session layer for operator roles (it was removed with the operator tab).
- No team CRUD, availability, capabilities, shifts, or resources.
- No dispatch, ETA, location, acceptance, or notifications.

**Dependencies**

- Backend: team CRUD/availability endpoints (4).
- Frontend: main-web operator session and rescue workspace (3).
- Notifications/dispatch: external provider (5), not required for a read/assign workspace.

**Implementation approach**

1. Phase A: decide whether rescue coordination remains dashboard-only or is also a main-web module.
   If main-web, add a minimal operator session and read-only team/task/audit views first.
2. Phase B: team CRUD/availability and assignment UI over the existing lifecycle.
3. Phase C: dispatch/notifications only with explicit operational authorization.

**Verification criteria**

- Operator routes still return 401 without a token and enforce `rescue_operator`.
- Assignment history and audit are visible and match server state.
- Demo teams are labelled as demo; no fabricated availability or location.

**Classification:** 2 partially implemented, 3 frontend, 4 for team CRUD, 5 for dispatch.

---

### 3.9 Safe Route Planning

**Current state**

- No backend model, route, service, provider, or test.
- The rescue dashboard explicitly states that hospital, shelter, safe-zone, evacuation-route, and
  blocked-road data are unavailable and must not be invented.

**Exact gaps**

- Routing engine, graph data, hazard overlays, closures, accessibility constraints, offline maps,
  ETA/risk trade-offs, and audit for route decisions.

**Dependencies**

- Backend/API (4).
- A routing engine/provider (OSRM/Valhalla or equivalent) and road data (5).
- Validated closure/accessibility data (6).

**Implementation approach**

- Do not start with UI. Define the route request/response contract, choose a self-hosted routing
  engine or authorized provider, and ingest closures with provenance. Build the UI only after a
  route can be computed and its hazards are sourced.

**Verification criteria**

- A computed route is reproducible from recorded inputs.
- Every closure/hazard overlay has a source and timestamp.
- No route is labelled "safe"; it is "lower assessed risk" at best.

**Classification:** 4 and 5, with 6 for closures/accessibility.

---

### 3.10 Hospitals & Medical

**Current state**

- No model, API, page, or data. The rescue dashboard shows an explicit unavailable state.

**Exact gaps**

- Facility registry (identity, location, services, capacity, status, freshness), referral routing,
  and authorization for updates.

**Dependencies**

- Backend/API (4) and validated operational data from facility owners/authorities (6).

**Implementation approach**

- Registry first with provenance and freshness; capacity only if an authorized source supplies it.
  Never infer capacity or availability from absence.

**Verification criteria**

- Each facility record has a source and last-updated time.
- Stale/unknown capacity is displayed as unknown.
- No facility is invented to make the map look complete.

**Classification:** 4 and 6.

---

### 3.11 Shelters & Safe Zones

**Current state**

- No model, API, page, or data; explicit unavailable state in the rescue dashboard.

**Exact gaps**

- Shelter registry, capacity, status, accessibility, verification, and audit.

**Dependencies**

- Backend/API (4) and validated municipal/agency data (6).

**Implementation approach**

- Same registry pattern as hospitals. A "safe zone" is a designation requiring authority, not a
  low-risk polygon computed by the platform.

**Verification criteria**

- Status and capacity have sources and timestamps.
- No zone is called "safe" because of low risk or missing data.
- Verification and updates are audited.

**Classification:** 4 and 6.

---

### 3.12 Emergency Resources

**Current state**

- No model, API, page, or data; the nav item is disabled.

**Exact gaps**

- Inventory, depots, requests, allocation, logistics, and audit.

**Dependencies**

- Backend/API (4) and validated inventory/depot data (6).

**Implementation approach**

- Start with a stock/request model and audit trail; do not display quantities without a source.

**Verification criteria**

- Every quantity has a source and timestamp.
- Allocation changes are authorized and audited.
- Missing data is unknown, not zero.

**Classification:** 4 and 6.

---

### 3.13 Analytics & Insights

**Current state**

- No analytics API, page, or aggregate model.
- Source data exists: events, sources, incidents, rescue tasks/assignments, audit events.

**Exact gaps**

- Defined metrics, aggregation endpoints, time windows, filtering, exports, and a page.
- No external data required.

**Dependencies**

- Backend aggregation API (4), then frontend (3).

**Implementation approach**

- Define a small metric set (events by hazard/provider/freshness; incidents by verification/status;
  rescue tasks by state/team; audit counts) with denominators and "unknown" handling. Implement as
  read-only SQL aggregates with contracts and tests.

**Verification criteria**

- Each metric states its definition, window, and source.
- Empty data produces zero with an explicit "no records" note, not a safety conclusion.
- Aggregates reconcile with their underlying list endpoints.

**Classification:** 4 and 3. Immediately completable on existing data.

---

### 3.14 Reports & History

**Current state**

- No report model, generation, storage, or page.
- Existing data can support operational summaries; no external data is required for a basic scope.

**Exact gaps**

- Report templates, parameterized generation, immutability/snapshots, distribution, retention,
  access control, and audit.

**Dependencies**

- Backend/API (4) and frontend (3). PDF/export library selection is a dependency decision.

**Implementation approach**

- Start with a small set of read-only operational summaries (events, incidents, rescue activity)
  rendered from analytics endpoints; add generated files and retention only when required.

**Verification criteria**

- A report states its generation time, data window, and sources.
- Snapshots do not silently change when underlying data changes.
- Access is authorized and downloads are audited.

**Classification:** 4 and 3. Immediately completable at a basic scope.

---

### 3.15 Audit Trail

**Current state**

- Audit rows exist and are written for incident verification/status, rescue assignments/status, and
  satellite jobs. The local DB contained 16 audit events.
- Read APIs exist only per entity: `GET /incidents/{id}/audit`
  (`backend/app/api/routes/incidents.py:257`), `GET /rescue-tasks/{task_id}/audit`
  (`backend/app/api/routes/rescue_tasks.py:71`), `GET /satellite/jobs/{job_id}/audit`
  (`backend/app/api/routes/satellite.py:376`).
- No global list/search/filter endpoint, no global page, and no dedicated admin role.

**Exact gaps**

- Global audit read model with filters (actor, entity type, action, time, organization).
- Authorization decision for who may read the global trail (`verifier`? a new `auditor`/`admin`
  role?). No role should be invented silently.
- Export, retention, and tamper-evidence policy.

**Dependencies**

- Backend/API (4), authorization decision, then frontend (3). Data already exists.

**Implementation approach**

- Define the read contract and authorization first; add a global endpoint with org scoping and
  pagination; build a read-only page with filters. Do not expose cross-organization data to
  existing operator roles without an explicit decision.

**Verification criteria**

- Unauthorized roles receive 401/403; org isolation is tested.
- The page shows real rows only and links each row to its entity when permitted.
- No audit row is editable or deletable from the UI.

**Classification:** 2 (data) plus 4 and 3. Immediately completable after the authorization decision.

---

## 4. Shared capabilities to build first

The user explicitly asked not to build a separate system per hazard. These shared capabilities
should precede module pages.

| # | Shared capability | Why | Used by |
| ---: | --- | --- | --- |
| S1 | Module route activation | `PagePath`, `ENABLED_PATHS`, `RootApp`, `nav.ts`, `PAGE_TITLES`, render tests | Every module |
| S2 | Page scaffold and async states | One loading/empty/error/stale pattern; no per-page ad hoc fetch code | Every module |
| S3 | Event query layer | Hazard, bbox, time, verification, pagination, sorting; wrap the existing events API | Cyclone, Earthquake, Flood, Wildfire, Analytics |
| S4 | Hazard workspace | One parameterized workspace driven by hazard metadata, not four copies | Cyclone, Earthquake, Flood, Wildfire |
| S5 | Map layer registry | Registered sources and toggles for events, risk polygons, AOIs, future weather/satellite layers | Map, Overview, all hazard workspaces |
| S6 | Detail panel and shareable URL contract | One event/incident/assessment detail surface | All modules |
| S7 | Operator session for main web | Token in memory/session, role gate, expiry handling; backend auth unchanged | Rescue Teams, Audit Trail |
| S8 | Analytics read model | Reusable aggregates and definitions | Analytics, Reports, Overview |
| S9 | Hazard attribute extension | One validated attribute block or typed columns, not per-hazard tables duplicated | Cyclone, Earthquake, Wildfire |
| S10 | Provider adapter interface and readiness flags | Existing pattern extended for routing/imagery/notifications with explicit disabled states | Satellite, Routes, Notifications |

### 4.1 Execution sequence

**Wave 0 — shared scaffolding (no new data, no migration)**

1. S1 route activation and S2 page scaffold.
2. S3 event query layer and S6 detail panel.
3. S5 map layer registry, reusing the existing MapLibre engine.
4. S7 main-web operator session, if Rescue Teams/Audit are to be main-web modules.

Gate: existing five pages still pass tests, typecheck, and build; nav planned count is updated
only when a module is actually delivered.

**Wave 1 — modules on existing APIs**

5. Weather Intelligence (S2, S5).
6. Hazard workspace S4 for Cyclone, Earthquake, Wildfire at generic fidelity (S3, S5).
7. AI Risk Analysis indicator workspace (S2, S5, S6).
8. Rescue Teams main-web read/assign workspace (S7), if approved.
9. Audit Trail global read (authorization decision, S7).
10. Analytics & Insights read model (S8).
11. Reports & History basic summaries (S8).

Gate: no provider calls, no fabricated fields; each module's missing depth is stated in the UI.

**Wave 2 — backend extensions using existing providers**

12. Hazard attribute extraction (magnitude/depth, available cyclone/wildfire fields) with
    migration approval, contracts, and ingestion tests.
13. Team CRUD/availability.
14. Public/global audit authorization model.

Gate: migration approval, before/after DB evidence, ingestion fixtures, and no regression in the
existing event counts or pages.

**Wave 3 — external credentials and validated data**

15. Satellite live discovery and processing pipeline.
16. Flood extent/depth/exposure on validated imagery.
17. Hospital, shelter, and resource registries with authorized data.
18. Safe routing with a routing engine and closure data.
19. ML risk lifecycle after an evaluation dataset exists.
20. Notifications/dispatch with explicit operational approval.

Gate: each item has a provider agreement, credentials stored outside the repository, cost/limits,
provenance, evaluation, and an operator runbook.

### 4.2 Dependency map

```
S1 route activation
 └─ S2 page scaffold
     ├─ Weather page
     ├─ S3 event query ── S4 hazard workspace ── Cyclone / Earthquake / Wildfire
     ├─ AI Risk workspace
     ├─ S7 operator session ── Rescue Teams / Audit Trail
     └─ S8 analytics ── Analytics / Reports

S5 map layer registry ── all map-bearing modules

S9 hazard attributes (migration approval) ── richer Cyclone / Earthquake / Wildfire
S10 provider adapters ── Satellite / Routes / Notifications
Satellite processing ── Flood extent/exposure
Validated registries ── Hospitals / Shelters / Resources
Evaluation dataset ── ML risk
```

---

## 5. Module status summary

| Module | Frontend today | Backend today | Real data today | Tests today | Overall |
| --- | --- | --- | --- | --- | --- |
| Weather Intelligence | Not mounted (legacy card only) | Complete endpoint | Live model forecast (Open-Meteo) | Weather tests | Partial |
| Cyclone Monitoring | None (generic events only) | Generic events API | 2 provider rows | Ingestion/event tests | Partial |
| Earthquake Monitoring | None (generic events only) | Generic events API | 582 provider rows | Ingestion/event tests | Partial |
| Flood Intelligence | Not mounted (legacy card only) | Rule-based point + demo polygons | 0 flood events, synthetic risk | Risk tests | Partial |
| Wildfire Monitoring | None (generic events only) | Generic events API | 327 provider rows | Ingestion/event tests | Partial |
| Satellite Intelligence | None | Discovery/storage scaffolding | 0 rows; provider disabled | Satellite tests | Partial |
| AI Risk Analysis | Not mounted | Rule-based point score | Weather + demo incidents | Risk tests | Partial |
| Rescue Teams (main web) | None | Complete lifecycle APIs | Seeded demo teams | Rescue tests | Partial |
| Safe Route Planning | None | None | None | None | Not started |
| Hospitals & Medical | None | None | None | None | Not started |
| Shelters & Safe Zones | None | None | None | None | Not started |
| Emergency Resources | None | None | None | None | Not started |
| Analytics & Insights | None | None | Source data exists | None | Not started |
| Reports & History | None | None | Source data exists | None | Not started |
| Audit Trail | None (per-entity only) | Per-entity audit endpoints | 16 audit rows | Audit tests | Partial |

---

## 6. Incident Management — requested UI change

### 6.1 What changed

The public Incident Management page no longer exposes an operator entry point.

- Removed the **Public incidents / Operator console** tab switch and all tab state from
  `apps/main-web/src/pages/IncidentsPage.tsx`.
- Removed the **Operator sign-in** panel (email/password form), the "Authorized operators" copy,
  the "Back to public incidents" action, and the inline operator queue, verification form, and
  timeline. These were duplicated in the rescue dashboard.
- Removed the "Open the operator console" footnote.
- Reworded the page lede to state that verification and organization-scoped review happen in the
  authorized operator dashboard.
- Removed the now-unused `.rq-view-switch*`, `.rq-login-panel`, `.rq-login-form`, and
  `.rq-login-actions` rules from `apps/main-web/src/styles/shell.css`, including the responsive
  view-switch rule.
- Updated the showcase-mode message from "operator console requires a live backend" to
  "public incident feed requires a live backend".

The public feed, metrics, search, four filters (verification, observed status, severity, record
type), record list, detail panel, reload/retry, loading, empty, and error states are unchanged.
`publicIncidents.ts` and its tests are unchanged.

### 6.2 What did not change

- Backend incident routes, authentication, RBAC, organization scoping, verification state machine,
  evidence access, and audit writes are untouched.
- The public projection is still privacy-reduced by the server: no description, source, reporter,
  organization, evidence, or exact stored coordinate.
- The rescue dashboard still provides the authenticated operator console.
- No database row was read for modification, and no migration was applied.
- `incidentConsole.ts` remains because the public helpers reuse its label/tone maps and the pure
  helper tests remain valid; it is no longer imported by any operator UI in main-web.

### 6.3 Verification evidence

| Check | Command | Result |
| --- | --- | --- |
| TypeScript | `npm run typecheck` in `apps/main-web` | Passed, no output |
| Frontend tests | `npm test` in `apps/main-web` | 253 passed, 0 failed |
| Production build | `npm run build` in `apps/main-web` | Built successfully (84 modules) |
| Public feed | Browser `#/incidents` | 4 records loaded; metrics rendered |
| Search + filter | Search `flood` + Verification `Unverified` + Apply | 4 records reduced to 1 correct record |
| No operator UI | DOM script | `hasOperatorSignIn: false`, `hasOperatorConsoleTab: false`, `tabs: 0`, password inputs `0` |
| No stored token | DOM script | `localStorage` and `sessionStorage` both empty |
| Network | Browser request list | Only `GET /api/v1/incidents`; no `/auth/login` |
| Public access | `curl /api/v1/incidents` | `200` |
| Review queue | `curl /api/v1/incidents/review-queue` | `401` |
| Evidence | `curl /api/v1/incidents/{id}/evidence` | `401` |
| Verification POST | `curl -X POST .../verification` | `401` |
| Timeline | `curl /api/v1/incidents/{id}/timeline` | `401` |

The browser check used the already-running Vite dev server on `127.0.0.1:5173`; the production
build was verified separately and was not used for the browser run. No existing server was
stopped or reconfigured.

### 6.4 Limitation

Authenticated operator workflows were not re-run in this task. The operator UI was removed, and
the backend authorization was verified only by unauthenticated rejection. The rescue dashboard's
authenticated console was not modified.

---

## 7. Verification runs for this audit

All checks were read-only or local and non-destructive.

| Check | Result |
| --- | --- |
| `npm run typecheck` (main-web) | Passed |
| `npm test` (main-web, 23 files) | 253 passed |
| `npm run build` (main-web) | Passed |
| Browser `#/incidents` public flow | Passed (Section 6.3) |
| Unauthenticated operator endpoints | 401 |
| `GET /api/v1/events` | 920 total |
| Hazard distribution | earthquake 582, wildfire 327, cyclone 2, flood 0 |
| `GET /api/v1/risk/assessments?bbox=...` | 4 features, all `is_demo: true` |
| `GET /api/v1/satellite/provider` | `disabled`, downloads false, processing false |
| Database rows | read-only count only; no writes, migrations, or resets |
| Backend suite | Not re-run in full for this audit; no backend source was changed |

---

## 8. Risks, constraints, and what must not be claimed

1. **Do not mark a module complete because a page exists.** The 15 modules have distinct data and
   validation requirements; several can never be completed with the current data.
2. **Do not fabricate hazard products.** There is no cyclone track, earthquake ShakeMap, wildfire
   perimeter, flood extent, satellite raster, hospital capacity, shelter status, resource stock,
   or route engine in the repository today.
3. **Do not call the rule engine AI.** `flood-rules-v0.1` is a deterministic, uncalibrated demo
   heuristic. It must be labelled as such in any new UI.
4. **Do not treat zero flood events as zero flood risk.** The events API returned zero `flood`
   rows; the UI must say "no ingested records".
5. **Do not enable providers implicitly.** Satellite defaults to `disabled`; live CDSE/ASF/MPC
   access requires credentials stored outside the repository and explicit authorization.
6. **Do not change the database to start a module.** Multiple modules can begin without schema
   changes; hazard attribute extraction is the first schema change and needs migration approval.
7. **Do not invent an audit role.** A global audit trail needs an explicit authorization decision;
   current roles are `citizen`, `verifier`, and `rescue_operator`.
8. **Do not present a public incident feed as an emergency service.** The existing disclaimers and
   privacy projection must remain.

---

## 9. Recommended next authorized step

If implementation is authorized, start with **Wave 0 + Wave 1**, in this order:

1. Route activation and the shared page/async scaffold.
2. Event query layer, hazard workspace, and map layer registry.
3. Weather Intelligence, then the hazard workspace for Wildfire, Earthquake, and Cyclone at
   generic event fidelity.
4. AI Risk indicator workspace.
5. Analytics read model and basic Reports, then Audit Trail after the authorization decision.
6. Rescue Teams main-web only if a main-web operator session is explicitly approved.

No provider credentials, migrations, or external data should be introduced until Wave 3 is
separately authorized.

---

## 10. Related documents

- [incident-management-public-view-report.md](incident-management-public-view-report.md)
- [RESQNET-FEATURE-COMPLETION-MATRIX.md](RESQNET-FEATURE-COMPLETION-MATRIX.md)
- [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md)
- [release-readiness-checklist.md](release-readiness-checklist.md)
- [api-contracts.md](api-contracts.md)
