# RESQNET-AI Integration and Dependency Map

- **Audit date:** 2026-11-01
- **Purpose:** Show how the three applications and the backend connect today, which steps of each required workflow actually work, and the exact dependencies that must be satisfied before the missing steps can be built.
- **Companion documents:** `RESQNET-COMPREHENSIVE-FEATURE-AUDIT.md`, `RESQNET-FEATURE-COMPLETION-MATRIX.md`, `RESQNET-TECHNICAL-GAP-ANALYSIS.md`, `RESQNET-IMPLEMENTATION-ROADMAP.md`.

---

## 1. System topology as implemented

```text
                         ┌──────────────────────────────────────────┐
                         │ FastAPI  /api/v1                         │
                         │                                          │
  Main website ─────────▶│ health, hazards, sources, events          │
  (public, no auth)      │ ingestion/refresh (POST unauthenticated) │
                         │ weather, risk (public)                    │
                         │                                          │
  Rescue dashboard ─────▶│ auth/login                               │
  (verifier/operator)    │ incidents (queue, timeline, verify)       │
                         │ rescue-teams, rescue-tasks, assignments   │
                         │ audit (per incident/task)                 │
                         │                                          │
  Citizen Flutter app ──▶│ auth/login, POST /incidents               │
  (Live; Demo offline)   │                                          │
                         └───────────────┬──────────────────────────┘
                                         │
                    ┌────────────────────┼─────────────────────┐
                    ▼                    ▼                     ▼
            SQLite / PostgreSQL    GDACS/EONET/USGS       Open-Meteo
            events, incidents,     (manual refresh)       (weather, public)
            rescue, audit, jobs
```

There is **one backend** shared by all clients. There are **two separate data domains**:

- **Official disaster events** — provider-ingested, read-only, public, no organization, no verification workflow.
- **Citizen incidents** — authenticated, organization-scoped, demo-flagged, verification workflow, audit, and rescue tasks.

Nothing converts an event into an incident or links them. The main website sees only events. The dashboard sees only incidents/rescue. The citizen app writes incidents. This is the central integration fact.

---

## 2. Shared contracts

| Contract | Producer | Consumer(s) | Status |
|---|---|---|---|
| `hazard_taxonomy.v1.json` | Backend `/hazards` | Main web, clients | Present |
| `disaster_event.v1.json` | Backend events | Main web, tests | Present |
| `provenance.v1.json` | Backend event source records | Main web, tests | Present |
| `data_freshness.v1.json` | Backend events/sources | Main web, tests | Present |
| `source_registry.v1.json` | Backend sources | Main web, tests | Present |
| `public_incident.v1.json` | Backend public incident projection | Tests; no routed web consumer | Present, unused by UI |
| `incident_submission.v1.json` | Flutter/backend | Flutter, backend tests | Present |
| `incident_timeline.v1.json` | Backend timeline | Rescue dashboard (hand-written types) | Present, not used for type generation |
| `risk_assessment.v1.json` | Backend risk | Tests; `apps/main-web/src/PointRiskCard.tsx` (orphan) | Present, unused in routed UI |
| `weather_context.v1.json` | Backend weather | Tests; legacy unmounted card | Present, unused in routed UI |
| Rescue team/task/assignment contract | Backend rescue routes | Rescue dashboard | **Missing** |
| Auth/login/token contract | Backend auth | Flutter, dashboard | **Missing** |
| Satellite scene/extent/confidence contract | Future satellite service | Future UI | **Missing** |
| Notification/alert contract | Future notification service | Future clients | **Missing** |
| Analytics/report contract | Future analytics service | Future UI | **Missing** |

The dashboard's interfaces are hand-written in `apps/rescue-dashboard/src/App.tsx`; they are not validated against any shared schema. This is the most likely drift point today.

---

## 3. Flow A — Citizen report → backend → operator verification

### 3.1 Step trace

| # | Step | Implementation | Status | Evidence |
|---|---|---|---|---|
| A1 | Citizen signs in | Flutter `HttpReportGateway.login` → `POST /auth/login` | Working | `apps/citizen-mobile/lib/http_report_gateway.dart`; `backend/app/api/routes/auth.py` |
| A2 | Citizen role enforced | Flutter checks role == citizen; backend `require_roles("citizen")` | Working | Widget test "Live rejects an account that is not a citizen"; `routes/incidents.py:74-79` |
| A3 | Citizen validates report | Category, description ≥10 chars, optional text location, optional manual lat/lon | Working | `apps/citizen-mobile/lib/report_screen.dart`; widget and gateway tests |
| A4 | Citizen submits | `POST /incidents` with bearer token, 15 s timeout | Working | `http_report_gateway.dart`; `test/report_gateway_test.dart` |
| A5 | Backend derives org/reporter/times | Server-side actor and UTC timestamps | Working | `incidents/repository.py:119-149` |
| A6 | Backend records report | Starts `unverified`, writes `incident.created` audit | Working | Same; `audit_events` |
| A7 | **Operational classification** | **Hard-coded `is_demo=True`, `source="citizen_report_demo"`** | **Broken for "live"** | `incidents/repository.py:139-141` |
| A8 | Operator signs in | Dashboard `POST /auth/login`, verifier/operator only | Working | `apps/rescue-dashboard/src/App.tsx:377` |
| A9 | Operator loads queue | `GET /incidents/review-queue`, org-scoped | Working | `App.tsx:258`; `routes/incidents.py:41-50` |
| A10 | Operator reads timeline | `GET /incidents/{id}/timeline` | Working | `App.tsx:289-290` |
| A11 | Operator verifies/rejects | `POST /incidents/{id}/verification` with reason | Working | `App.tsx:423-424`; state machine + audit |
| A12 | Operator changes observed status | `PATCH /incidents/{id}/observed-status` | Working (API) | `routes/incidents.py:99-105`; dashboard action set |
| A13 | Citizen receives receipt/status | No notification; no "my reports" screen | Missing | `notifications/` empty; Flutter has one screen |
| A14 | Main website shows the incident | No routed page calls incidents | Missing | `AppDataContext` endpoint list |
| A15 | Attachments/GPS evidence | No upload, no location permission | Missing | `pubspec.yaml`; `AndroidManifest.xml` |

### 3.2 Verdict

The **technical path works**: a seeded citizen can log in, submit a report, and an operator can see and verify it with an audit trail. The **product path is incomplete**: the report is permanently demo data, the citizen gets no feedback, the website cannot display it, and there is no evidence or precise location.

### 3.3 What must change, in order

1. Server-controlled operational/demo classification (G-02), with visible badges in every client.
2. Receipt and status notification (G-05), including consent.
3. Public incident layer on the main website respecting the privacy projection (G-04, G-10).
4. Attachments and GPS with permissions (G-11, mobile roadmap).
5. Idempotency and duplicate detection (G-20).

---

## 4. Flow B — Official event → risk → map

### 4.1 Step trace

| # | Step | Implementation | Status | Evidence |
|---|---|---|---|---|
| B1 | Provider fetch | GDACS RSS, EONET, USGS adapters | Working when triggered | `backend/app/ingestion/providers/` |
| B2 | Trigger | Manual refresh only; POST is unauthenticated | Working, unsafe | `ingestion/refresh.py`; `routes/refresh.py:66-83` |
| B3 | Parse/validate | Adapter-specific parsing, canonical event validation | Working | `ingestion/service.py`; provider tests |
| B4 | Persist event | Canonical event + source record, content hash | Working | `events/repository.py`; `event_source_records` |
| B5 | Idempotent retry | `(source_id, external_event_id)` unique + savepoint retry | Working | `ingestion/service.py` |
| B6 | Cross-provider duplicate flag | 50 km / 6 h near-match → `suspected`, no merge | Working | `events/dedupe.py` |
| B7 | Provider health | Counters, success/failure, freshness | Working | `sources/repository.py`; `/sources` |
| B8 | Read events | `GET /events` with filters/pagination | Working | `routes/events.py` |
| B9 | Map/globe display | MapLibre globe and map, clusters, detail, provenance | Working | `apps/main-web/src/pages/OverviewPage.tsx`, `apps/main-web/src/pages/GeospatialPage.tsx` |
| B10 | Freshness classification | Provider timestamps only; stale after 360 min | Working | `core/freshness.py`; `events/repository.py` |
| B11 | **Risk from the event** | Point risk uses weather + incidents; no event ID input; area scores are static | **Missing** | `backend/app/risk_engine/service.py`; `shared/contracts/risk_assessment.v1.json` |
| B12 | **Risk layer on the map** | PointRiskCard is orphaned; no risk layer | **Missing** | `apps/main-web/src/PointRiskCard.tsx` import search |
| B13 | **Event verification/review** | No event mutation or event audit | **Missing** | `events/repository.py`; no route |
| B14 | Event ↔ incident correlation | No `related_event_id` or proximity linking | **Missing** | Models and repositories |
| B15 | Automated refresh | No scheduler | **Missing** | `backend/app/ingestion/refresh.py` docstring |

### 4.2 Verdict

The event-to-map half is real and well engineered. The **risk step is not integrated with official events at all**: the map does not call the risk API, and the risk API does not accept an event. Any claim that official events feed a risk model is currently false. The only risk surfaces are an orphaned UI card and public API endpoints.

### 4.3 What must change, in order

1. Protect refresh and decide who can ingest (G-03).
2. Define risk semantics for events (event-conditioned hazard exposure vs. point flood heuristic) and extend the contract (G-14).
3. Add a risk/weather layer to the map and event detail, or explicitly keep risk out of the website (G-04).
4. Add event review states and audit if "verified event" is a product claim (G-09).
5. Add event-to-incident linking for operator context (G-24).

---

## 5. Flow C — Satellite → flood → impact

### 5.1 Step trace

| # | Step | Implementation | Status |
|---|---|---|---|
| C1 | Operator/user selects AOI | Browser-only rectangle/polygon | Exists as UI context, not an analysis input |
| C2 | Satellite catalog search | None | Missing |
| C3 | Credentials / Copernicus auth | None | Missing |
| C4 | Pre-event scene selection | None | Missing |
| C5 | Post-event scene selection | None | Missing |
| C6 | SAR calibration/speckle/terrain correction | None | Missing |
| C7 | Optical cloud masking/index | None | Missing |
| C8 | Water/flood classification | None | Missing |
| C9 | Permanent-water exclusion | None | Missing |
| C10 | DEM/terrain/urban false-positive filtering | None | Missing |
| C11 | Flood extent vector/raster + area | None | Missing |
| C12 | Confidence/uncertainty | None | Missing |
| C13 | Settlement/infrastructure intersection | None | Missing |
| C14 | Population exposure | None | Missing |
| C15 | Scene/processing provenance | None | Missing |
| C16 | Extent layer on map | None | Missing |
| C17 | Impact/risk report | None | Missing |
| C18 | Review/audit of an extent | None | Missing |

### 5.2 Verdict

Flow C has **no working step after the AOI drawing**. The AOI itself is explicitly not an analysis input: it stays in browser memory, is not saved or sent to the backend, and is not a flood extent or evidence (`apps/main-web/src/lib/geospatial.ts:353`).

### 5.3 Dependency chain for a credible MVP

```text
Credentials/approval
   └─> Catalog search (CDSE/Sentinel Hub)
        └─> Scene storage + metadata
             └─> Pre/post pairing
                  └─> SAR/optical preprocessing
                       └─> Water classification
                            └─> Permanent-water + DEM/urban filtering
                                 └─> Extent geometry + confidence
                                      └─> Exposure intersection
                                           └─> Risk/impact report
                                                └─> Map layer + review/audit
```

Each arrow requires the previous step's output and a stored provenance record. None can be replaced by a basemap or a synthetic polygon.

---

## 6. Flow D — Verified incident → rescue assignment → completion

### 6.1 Step trace

| # | Step | Implementation | Status | Evidence |
|---|---|---|---|---|
| D1 | Verified incident exists | Incident verification state machine | Working | `incidents/repository.py`; backend tests |
| D2 | Operator opens incident | Dashboard selected incident | Working | `App.tsx` |
| D3 | Operator creates task | `POST /rescue-tasks` for an org incident | Working | `routes/rescue_tasks.py:34-39` |
| D4 | Reuse open task | Dashboard reuses an existing open task for the incident | Working | `App.tsx:470-500` |
| D5 | List teams | `GET /rescue-teams`, org-scoped | Working | `routes/rescue_tasks.py:24-27` |
| D6 | Assign/reassign team | `POST /rescue-tasks/{id}/assignments`; available team only; previous team released; history recorded | Working | `rescue_coordination/repository.py:73-102` |
| D7 | Change status | `PATCH /rescue-tasks/{id}/status`; state machine; team released on close | Working | `repository.py:104-122` |
| D8 | Audit | Task audit and assignment history; incident timeline merges audit and task history | Working | `repository.py:124-154`; timeline tests |
| D9 | **Dispatch/notification to team** | No notification channel | **Missing** | `notifications/` empty |
| D10 | **Team location/ETA/acceptance** | No location, ETA, or acceptance model | **Missing** | Models |
| D11 | **Resource allocation** | No inventory or allocation | **Missing** | Models |
| D12 | **Completion feedback to incident/public feed** | Task completes; incident is not updated; public projection unchanged | **Missing** | `backend/app/rescue_coordination/repository.py`; `backend/app/incidents/public_view.py` |
| D13 | **Main-web rescue view** | No routed rescue page | **Missing** | `apps/main-web/src/lib/nav.ts`; `apps/main-web/src/data/AppDataContext.tsx` |
| D14 | **Operational data** | Incidents and teams are demo/seeded | **Partial** | `is_demo=True`; seed data |

### 6.2 Verdict

The **coordination state machine works** for seeded demo data: create, assign, reassign, status, audit. It is a real workflow, not a mock UI. It stops short of dispatch, resources, notification, and closing the loop back to the incident or public feed.

### 6.3 What must change, in order

1. Operational incident flag (G-02) and team/resource management (G-12).
2. Notification/dispatch with demo gating (G-05).
3. Completion feedback and incident timeline update (G-13).
4. Dashboard tests before adding more complexity (G-08).
5. Main-web rescue visibility if the website is the platform front door (G-04).

---

## 7. Component dependency graph

```text
shared/contracts
   ├─> main-web api client ──> pages
   ├─> Flutter gateways ─────> report screen
   └─> dashboard types (currently hand-written)

auth/login + RBAC
   ├─> incident submission (citizen)
   ├─> review queue / verification (verifier)
   ├─> rescue tasks / assignments (operator)
   └─> [future] protected refresh, event review, audit, reports

ingestion adapters ──> IngestionService ──> events repository ──> read APIs ──> main web
        │                                       │
        └─> source health                       └─> dedupe/freshness/provenance

incident repository ──> verification state machine ──> audit events
        │                        │
        │                        └─> timeline API ──> dashboard
        └─> rescue tasks ──> assignments ──> status ──> audit

weather provider ──┐
incident evidence ─┼─> point risk ──> [orphan UI / public API]
synthetic polygons ┘

[future] durable jobs ──> satellite ingestion ──> flood extent ──> exposure ──> impact report
        │
        └─> notifications ──> dispatch / citizen feedback
```

Critical observation: **the two main graphs (events and incidents) do not intersect**. The only shared infrastructure is the FastAPI process, the database, auth for incidents, and the frontend design system. There is no shared domain event, no correlation ID across domains, and no notification bus.

---

## 8. Reusable components

| Component | Path | Reuse |
|---|---|---|
| Provider adapter protocol and registry | `backend/app/ingestion/adapter.py`, `backend/app/ingestion/registry.py` | Add satellite/weather/alert providers behind the same isolation pattern |
| Ingestion service | `backend/app/ingestion/service.py` | Reuse per-record savepoints, hashing, health counters for any feed |
| Refresh job bookkeeping | `backend/app/ingestion/refresh.py` | Reuse single-flight/cooldown semantics for other bounded jobs |
| Event repository and dedupe | `backend/app/events/` | Reuse canonical event/provenance model; extend for event review |
| Freshness helpers | `backend/app/core/freshness.py` | Reuse for satellite scenes, weather, shelters, resources |
| Auth/RBAC and org scoping | `backend/app/auth/`, incident/rescue repositories | Reuse for event review, reports, satellite jobs |
| Incident state machine and audit | `backend/app/incidents/` | Pattern for event review and resource requests |
| Rescue repository | `backend/app/rescue_coordination/` | Extend for teams/resources/dispatch |
| Weather service/cache | `backend/app/weather/` | Reuse cache/error pattern for any external provider |
| Typed API client | `apps/main-web/src/lib/api.ts` | Add bearer support; reuse retries/envelope validation |
| MapLibre engine and geospatial helpers | `apps/main-web/src/components/GeospatialMap.tsx`, `lib/geospatial.ts`, `lib/clusters.ts` | Add flood-extent/risk/team layers |
| Shared UI shell and event detail | `apps/main-web/src/components/` | Reuse badges, provenance, timelines, panels |
| Pure state helpers and Node tests | `apps/main-web/src/*.test.mjs`, `lib/*.test.mjs` | Pattern for dashboard tests |
| Live/Demo Flutter gateway split | `apps/citizen-mobile/lib/report_gateway.dart` | Add offline queue and evidence gateway behind the same interface |
| Shared contracts | `shared/contracts/` | Extend for rescue/auth/satellite/notifications |

---

## 9. Integration verification gaps

There is **no automated end-to-end test** that starts an isolated backend, migrates a temporary database, logs in a citizen, submits a report, logs in a verifier, verifies it, logs in an operator, creates a task, assigns a team, changes status, and checks the audit. The backend tests cover these steps individually; the clients are tested separately. The preserved runtime reports describe manual rehearsals, but they are not CI tests.

Recommended first integration test (safe, isolated, no real provider calls, no SMS, no real assignments outside the temporary DB):

1. Create a temporary SQLite database and run migrations.
2. Seed demo org/users/teams.
3. Start the FastAPI app with a fake weather/HTTP transport and demo data enabled.
4. Drive Flow A and Flow D through the API.
5. Assert incident verification, task assignment, status transitions, and audit rows.
6. Assert the public projection hides rejected/unverified precise data.
7. Tear down the temporary database.

Do not point this test at a shared database, real provider credentials, or a real notification channel.

---

## 10. Integration summary table

| Workflow | Technically working | Product-complete | Blocking gap |
|---|---|---|---|
| A. Citizen → backend → verification | Yes, for seeded demo users | No | Demo flag, no notification/attachments/GPS, no web visibility |
| B. Event → risk → map | Event → map only | No | Risk not event-conditioned or routed; no event review |
| C. Satellite → flood → impact | No | No | Entire pipeline and infrastructure missing |
| D. Verified incident → rescue → completion | Yes, for seeded demo data | No | No dispatch/resources/notification/incident feedback |
| Shared backend | Yes | Partial | Auth gaps, no contracts for half the domains |
