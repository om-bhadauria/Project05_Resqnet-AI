# RESQNET-AI Implementation Roadmap

- **Audit date:** 2026-11-01
- **Inputs:** `RESQNET-COMPREHENSIVE-FEATURE-AUDIT.md`, `RESQNET-FEATURE-COMPLETION-MATRIX.md`, `RESQNET-TECHNICAL-GAP-ANALYSIS.md`, `RESQNET-INTEGRATION-DEPENDENCY-MAP.md`
- **Planning rule:** build in dependency order, not screen order. A UI phase that depends on an unbuilt data path is sequenced after that path, even if the screen looks more demo-ready.

Effort is expressed in **person-days** for a small team with the existing stack. Ranges reflect uncertainty about credentials, data licensing, and operational approval. They are planning estimates, not commitments.

---

## 1. Current position

| Layer | What is already reusable | What is missing |
|---|---|---|
| Backend core | FastAPI app, SQLAlchemy models, Alembic, auth/RBAC, org scoping, rate/body/CORS/error middleware, audit table | Accounts lifecycle, durable jobs, notifications, contracts for rescue/auth/satellite |
| Global disaster intelligence | GDACS/EONET/USGS adapters, ingestion service, idempotent events, dedupe, provenance, freshness, source health, refresh jobs | Scheduler, event review, risk/weather layers, incident visibility |
| Satellite/flood | MapLibre engine, AOI drawing, basemaps, event layers | Entire acquisition/processing/extent/exposure/confidence pipeline |
| Weather/hazard monitoring | Open-Meteo context API, cache, error handling, hazard taxonomy | Dedicated cyclone/earthquake/flood/wildfire pages, alerts, station data |
| Rescue coordination | Teams/tasks/assignments/status/audit, org scoping, dashboard console | Team/resource management, dispatch, notifications, map, tests |
| Citizen mobile | Live/Demo architecture, login, validated report form, HTTP gateway, 20 tests | Operational reporting, registration, GPS, evidence, offline, alerts, history |
| Analytics/reporting | Audit rows and event/incident/rescue data to aggregate | Analytics models, report generation, exports, global audit |
| Release/ops | Preserved APKs, typechecks, test suites, phase docs | CI/CD, deployment, signing, observability, backups |

The shortest credible path to a **truthful, impressive demo** is not the shortest path to a production platform. Both are sequenced below.

---

## 2. Phase overview

| Phase | Name | Depends on | Effort (person-days) | Primary outcome |
|---|---|---|---:|---|
| P0 | Baseline, guardrails, and truthfulness | — | 4–6 | Green, reproducible checks; no misleading claims; test harness fixed |
| P1 | Core backend and account lifecycle | P0 | 8–12 | Real accounts, protected operator actions, operational/demo classification |
| P2 | Global disaster intelligence completion | P1 | 8–12 | Event review, risk/weather on map, incident visibility, scheduler decision |
| P3 | Satellite/flood foundation | P0, P1; credentials | 20–30 | Sentinel ingestion → flood extent → confidence → provenance |
| P4 | Weather and hazard monitoring | P1, P2 | 10–14 | Cyclone/earthquake/flood/wildfire/weather workspaces and alerts |
| P5 | Rescue coordination completion | P1, P2 | 10–14 | Team/resource management, dispatch, notification, completion feedback |
| P6 | Citizen mobile v2 | P1, P5 (notification) | 12–18 | Registration, GPS, evidence, offline queue, alerts, history |
| P7 | Analytics, reporting, and global audit | P1, P2, P5 | 8–12 | Aggregates, reports/exports, searchable audit |
| P8 | Integration validation and release | P0–P7 | 6–10 | End-to-end tests, security review, signed build, demo runbook |
| | **Total** | | **86–128** | |

Critical path: **P0 → P1 → P3 → P7/P8**. Satellite work is the longest pole and the most credential-dependent; start its prerequisites early even if the UI comes later.

---

## 3. Phase detail

### P0 — Baseline, guardrails, and truthfulness (4–6 days)

**Why first.** The audit found a red backend suite, a cwd-dependent test harness, unauthenticated write-capable refresh, and UI claims that can be misread. Fixing these prevents every later phase from building on a shaky baseline.

**Work.**

1. Fix `backend/pyproject.toml` base-temp path; document one canonical test command; add a CI job that runs it.
2. Freeze the clock in the ingestion freshness test (G-19); do not weaken the threshold.
3. Add a truthful capability banner to the main website and dashboard: which data is official, which is demo, which modules are unavailable.
4. Add a **demo/operational** badge everywhere an incident, task, or team is shown.
5. Add repository checks: no secrets, no committed `.env`, no generated DB, artifact checksums.
6. Decide and document the public/private boundary for refresh, weather, and risk endpoints.

**Exit criteria.** Backend suite green; web tests/typecheck green; Flutter tests green; no UI implies satellite flood detection; one documented test/deploy command.

**Reuse.** Existing test files, `docs/local-development.md`, `docs/security.md`.

---

### P1 — Core backend and account lifecycle (8–12 days)

**Why here.** Accounts and authorization unlock every operator surface and remove the seeded-account dependency. Operational/demo classification must be server-controlled before any "live" claim.

**Work.**

1. Registration, email/phone verification, password reset, login, refresh/rotation, logout/revocation, inactive/disabled accounts.
2. Organization invitations and role assignment with audit; admin-only user management.
3. Server-controlled `is_demo`/data-classification: deployment policy, not client input. Keep seeded demo data separate.
4. Protect `POST /ingestion/refresh`, `GET /risk/*`, and `GET /weather/*` according to the P0 decision; audit the actor for refresh.
5. Idempotency keys for incident submission; near-duplicate detection for operator review.
6. Extend shared contracts: auth, rescue, notification, analytics (schemas can precede implementations).
7. Secure token storage plan for dashboard and mobile (short-lived access + revocable refresh).

**Exit criteria.** A new citizen can register and submit; a new verifier/operator can be invited and act; refresh requires authorization; demo and operational records are distinguishable by API and UI; contract tests cover new payloads.

**Reuse.** `backend/app/auth/security.py`, `backend/app/auth/dependencies.py`, org-scoped repositories, audit model.

**Do not start P3 UI or P6 before this phase's identity/classification work is stable.**

---

### P2 — Global disaster intelligence completion (8–12 days)

**Why here.** The event pipeline is already strong. This phase connects it to the operational domain and closes the "risk/weather/incident invisible on the website" gap.

**Work.**

1. Event review workflow: reviewer assignment, states, reasons, audit, public projection that separates provider-reported from RESQNET-reviewed.
2. Risk semantics: decide whether official events feed an event-conditioned exposure layer or remain a separate point heuristic. Extend `shared/contracts/risk_assessment.v1.json` accordingly.
3. Add risk/weather context to the map and event detail, using the orphaned `PointRiskCard` only after review; otherwise rebuild it as a routed component.
4. Read-only public incident layer on the website respecting `backend/app/incidents/public_view.py` precision; add a clear "unverified report" treatment.
5. Server-side summary/aggregate endpoint for the overview; show "N of M" instead of silently capping at 600 events.
6. Optional scheduler decision: if automated ingestion is approved, add a scheduled job that calls the same service; otherwise keep manual and document it prominently.
7. Add contract tests for every new UI payload.

**Exit criteria.** A reviewer can review an event; a map user can see risk/weather context with provenance; a public incident appears without precise unverified coordinates; overview counts are truthful.

**Reuse.** `backend/app/events/` repository/dedupe/freshness, `backend/app/ingestion/refresh.py` job pattern, MapLibre engine, shared UI badges.

---

### P3 — Satellite/flood foundation (20–30 days)

**Why here.** It is the largest gap and the headline capability. It must not begin with UI; it begins with credentials, storage, and a reproducible processing path.

**Work.**

1. **Access and governance:** obtain Copernicus Data Space/Sentinel Hub credentials and terms; document allowed use, attribution, quotas, and retention. This is a hard prerequisite.
2. **Infrastructure:** durable job queue/worker, object storage for scenes/masks/extents, PostGIS or a documented geometry store, raster dependencies (`rasterio`/`rioxarray`/GDAL), metrics.
3. **Scene catalog:** search Sentinel-1 GRD (and optional Sentinel-2 L2A) by AOI/time; store scene ID, acquisition time, orbit, polarization, cloud/coverage, provider provenance.
4. **Pre/post pairing:** select baseline and event scenes with quality checks; reject unusable pairs with an explicit reason.
5. **SAR preprocessing:** calibration, speckle filtering, terrain correction, nodata masking.
6. **Water classification:** threshold/algorithm with sensitivity analysis; optional optical NDWI cross-check.
7. **False-positive control:** permanent-water exclusion, DEM slope/height filtering, radar shadow/layover and urban double-bounce handling.
8. **Extent output:** vector/raster extent, area, confidence/uncertainty, processing version.
9. **Exposure:** intersect with settlement/building/population layers; report exposed estimates with uncertainty.
10. **API/contract:** `satellite_scene`, `flood_extent`, `exposure_estimate` contracts; async job status; authorized access.
11. **UI:** AOI becomes an analysis request; show extent, confidence, scene provenance, processing time, and explicit limitations. Never show a basemap as analysis.
12. **Validation:** compare against official flood reports or a labeled benchmark; document accuracy and failure modes. Do not claim operational accuracy without evidence.

**Exit criteria.** For a documented AOI and event, the system retrieves scenes, produces a labeled flood extent with confidence and provenance, intersects exposure, stores the result, and displays it with limitations. If any step is unavailable, the UI says so instead of substituting a heuristic.

**Reuse.** `backend/app/ingestion/service.py` isolation pattern, `backend/app/ingestion/refresh.py` job semantics, freshness helpers, MapLibre layers, AOI UI.

**Risks.** Credential delay, quota limits, cloud cover, SAR processing complexity, terrain false positives, licensing. Plan a fallback demo that shows the pipeline status honestly, not a fabricated extent.

---

### P4 — Weather and hazard monitoring (10–14 days)

**Why here.** Once P2 establishes map/risk surfaces, dedicated hazard workspaces can reuse the event feed and weather service without new data infrastructure.

**Work.**

1. Weather workspace: current/forecast, provenance, staleness, map integration, no-alert disclaimer until alerts exist.
2. Cyclone workspace: GDACS tracks/intensity/wind radii where supplied; track map, timeline, landfall context.
3. Earthquake workspace: USGS magnitude/depth/time, map, list, detail; optional ShakeMap link if licensed.
4. Flood workspace: official flood events, point/area risk with demo labels, and a clear "satellite extent not available" state until P3 ships.
5. Wildfire workspace: EONET/GDACS records, map, detail; no invented perimeter.
6. Hazard-specific filters and saved views; shared event detail.
7. Alerts only after P1 consent + P5 notification infrastructure; otherwise read-only.

**Exit criteria.** Each hazard page uses real provider records with provenance and freshness; no page implies a capability it does not have; weather/risk labels remain explicit.

**Reuse.** Event repository, hazard taxonomy, map engine, EventDetail, freshness.

---

### P5 — Rescue coordination completion (10–14 days)

**Why here.** The state machine is already good. This phase turns it into an operational coordination tool and closes the loop to the incident.

**Work.**

1. Team CRUD, capabilities, availability/shift windows, active/disabled state.
2. Resource inventory, depots, requests, allocation, and consumption with audit.
3. Dispatch: task offer, accept/decline, ETA, location, contact policy (no secrets in logs).
4. Completion evidence and incident feedback: task completion updates the incident timeline/status according to policy.
5. Notifications for assignment/status changes, gated for demo data.
6. Dashboard map: incidents, teams, task locations, simple geofences; no route planning yet.
7. Queue filters, sorting, pagination, SLA indicators.
8. Dashboard tests: pure state helpers, component tests, one isolated end-to-end workflow.
9. Session persistence with secure storage and idle timeout.

**Exit criteria.** An operator can create/manage a team, allocate resources, dispatch a task, see acceptance, complete it, and observe the incident timeline update; demo records cannot notify real recipients; dashboard tests pass.

**Reuse.** `rescue_coordination/repository.py`, incident timeline/audit, dashboard console, contracts.

---

### P6 — Citizen mobile v2 (12–18 days)

**Why here.** It depends on P1 accounts and P5 notifications. Building GPS/evidence/offline before identity and operational classification would create rework.

**Work.**

1. Registration, verification, login, refresh/logout, secure token storage.
2. Location permission flow, GPS capture, map picker, accuracy display, privacy controls, manual fallback.
3. Evidence capture: camera/gallery, compression, upload, malware scan, signed access, retention.
4. Offline queue: local store, retry/backoff, conflict handling, sync status, idempotency keys.
5. Report history and status: "my reports", verification state, operator feedback, withdrawal policy.
6. Emergency help: offline emergency numbers, location share, confirmation; no false promise of dispatch.
7. Alerts: push/local notifications with subscriptions, quiet hours, consent, demo gating.
8. Accessibility and localization pass; device matrix.
9. Integration tests against an isolated backend; golden tests for critical screens.
10. Release build with owner keystore, HTTPS endpoint, signed artifact, install verification.

**Exit criteria.** A new citizen can register, grant location, attach a photo, submit online or offline, see status, and receive an alert; demo builds never contact the network; release artifact is signed and verified on a physical device.

**Reuse.** Live/Demo gateway interface, report form, HTTP transport, Flutter tests.

---

### P7 — Analytics, reporting, and global audit (8–12 days)

**Why here.** Aggregates need stable event/incident/rescue data from P2 and P5.

**Work.**

1. Read models/aggregates for events, incidents, verification latency, rescue response, completion, and source health.
2. Global audit query with filters, pagination, export, retention, and access control.
3. Report templates and runs: incident summary, event summary, rescue after-action, source health; snapshot storage and provenance.
4. CSV/PDF export with authorization and audit.
5. Analytics UI: trends, breakdowns, definitions, "no data" states; never imply prediction.
6. Scheduled report generation via P3 job infrastructure.

**Exit criteria.** An authorized user can answer "what happened, how fast did we respond, which sources were healthy" with exportable evidence, and every access is audited.

**Reuse.** `audit_events`, event/incident/rescue repositories, contracts, UI shell.

---

### P8 — Integration validation and release (6–10 days)

**Why last.** It validates the assembled system, not individual modules.

**Work.**

1. End-to-end tests for Flows A, B, and D against an isolated backend; Flow C only when P3 is real.
2. Security review: authz matrix, public precision, secret handling, rate limits, upload scanning, notification gating.
3. Contract compatibility tests across all clients.
4. Performance/load sanity for event list, map aggregation, queue, and refresh.
5. Deployment: container or documented process, HTTPS, environment config, migrations, backups, health/readiness, logs/metrics.
6. CI for backend, web, dashboard, Flutter, contracts, dependency scan.
7. Demo runbook with seeded data, offline screenshots/fallbacks, and an explicit list of capabilities not shown.
8. Signed APK and web build; artifact checksums; preservation in `artifacts/`.

**Exit criteria.** All suites green; signed artifacts built; end-to-end flows pass; no unauthenticated write path; no demo data can trigger real notifications; runbook rehearsed.

---

## 4. Priority: dependency depth vs. impact vs. demo value

| Work item | Dependency depth | User impact | Hackathon demo value | Recommendation |
|---|---|---|---|---|
| P0 truthfulness + green tests | Low | High | High (credibility) | Do first |
| P1 accounts + operational flag | Medium | High | High (live narrative) | Do first |
| P2 event review + risk/weather/incident web surfaces | Medium | High | High | Do second |
| P5 dashboard tests + dispatch/resources | Medium | High | Medium | Do second/third |
| P3 satellite/flood MVP | Very high | Very high | Very high if real | Start prerequisites early; do not fake |
| P4 hazard workspaces | Low–medium | Medium | Medium | After P2 |
| P6 mobile v2 | Medium–high | High | Medium | After P1/P5 |
| P7 analytics/reports | Medium | Medium | Low–medium | After data stabilizes |
| P8 release | High | High | High (reliability) | Last |

---

## 5. Hackathon / demo-critical slice (10–14 days)

The goal is a **truthful, coherent narrative**, not a fake satellite product.

| Day | Work | Outcome |
|---|---|---|
| 1–2 | P0 truthfulness, green tests, demo/operational badges | No misleading claims; reliable checks |
| 3–5 | P1 subset: operational flag, protected refresh, a demo account path that is clearly labeled; no full registration if time is short | Credible identity and data classification |
| 5–7 | P2 subset: public incident read surface + risk/weather cards on map/event detail, using existing APIs | Website shows the operational domain |
| 7–9 | P5 subset: dashboard tests, team/resource labels, assignment/status rehearsal | Reliable operator demo |
| 9–11 | Citizen flow: login → report → dashboard queue → verify → assign → audit, with a visible "demo" badge | End-to-end story |
| 11–12 | P3 honesty: AOI → "satellite pipeline not connected" explainer with the actual missing steps; no fabricated extent | Satellite gap is shown, not hidden |
| 12–14 | P8 rehearsal, screenshots, fallbacks, runbook | Stable demo |

**Do not** spend the hackathon building a fake flood extent from basemaps, synthetic polygons presented as satellite output, or a point heuristic presented as AI. That would fail the audit's core standard and damage credibility.

---

## 6. Reusable components by phase

| Phase | Reuse | Avoid rebuilding |
|---|---|---|
| P0 | Existing test suites, docs, middleware, audit | A second test framework or a parallel error envelope |
| P1 | `auth/`, `require_roles`, org scoping, audit | A separate identity service |
| P2 | `events/`, `ingestion/`, MapLibre engine, EventDetail, freshness | A second event model or map engine |
| P3 | `ingestion/service.py` isolation, `refresh.py` job semantics, AOI UI, MapLibre layers | A separate frontend map or a bespoke job runner |
| P4 | Hazard taxonomy, event feed, weather service, EventDetail | Hazard-specific event tables |
| P5 | Rescue repository, timeline/audit, dashboard shell | A second task/assignment model |
| P6 | Live/Demo gateway split, report form, HTTP transport | A second mobile app |
| P7 | Audit table, repositories, contracts, UI shell | A separate analytics database before scale justifies it |
| P8 | Existing tests, artifacts, runbooks | Manual-only release process |

---

## 7. Sequencing rules (hard gates)

1. **No satellite UI before a real extent API.** The map may show "not available" but must not draw a synthetic extent as if it were detected.
2. **No "live" reporting claim before server-controlled operational classification.** A client must not be able to self-declare operational data.
3. **No notification before consent, templates, and demo gating.** Simulated/demo records must be blocked server-side.
4. **No dispatch before team/resource identity and availability.** Assigning an unknown team is not coordination.
5. **No analytics claims before stable incident/rescue data.** Aggregates over demo data are demo analytics.
6. **No multi-process deployment before shared rate-limit/job coordination.** In-process single-flight is not cluster-safe.
7. **No release build before signing and HTTPS.** Debug-signed APKs are demo artifacts.
8. **No deletion of legacy code until its useful parts are ported or explicitly abandoned.** `App.tsx`, `MapPage`, and `PointRiskCard` contain patterns worth reviewing.

---

## 8. Milestones and demo script (truthful)

**M1 — Credible baseline (P0).** Green suites, capability banner, no false claims.

**M2 — Operational loop (P1 + P5 subset).** A labeled demo citizen report is verified, assigned, completed, and audited; every screen shows "demo".

**M3 — Connected website (P2).** Events with risk/weather context and a privacy-reduced public incident layer.

**M4 — Real satellite MVP (P3).** One documented AOI/event produces a stored extent with confidence and provenance; limitations shown.

**M5 — Hazard workspaces (P4).** Cyclone/earthquake/flood/wildfire pages on real provider records.

**M6 — Citizen v2 (P6).** Registration, GPS, evidence, offline, alerts, history; signed release.

**M7 — Operations intelligence (P7).** Reports, analytics, global audit.

**M8 — Release (P8).** CI, deployment, signed artifacts, rehearsed runbook.

Suggested demo narrative for M2/M3: "Official events show what the world's providers report; citizen reports show what people observe; verifiers separate the two; operators coordinate a response; every action is audited. Satellite flood detection is the next capability and is not yet connected." This is defensible with the current code.

---

## 9. Effort summary

| Phase | Low | High | Main uncertainty |
|---|---:|---:|---|
| P0 | 4 | 6 | Test harness/CI setup |
| P1 | 8 | 12 | Account/notification policy |
| P2 | 8 | 12 | Event review semantics; risk integration |
| P3 | 20 | 30 | Credentials, SAR processing, validation |
| P4 | 10 | 14 | Provider data quality for hazard specifics |
| P5 | 10 | 14 | Dispatch/resource scope |
| P6 | 12 | 18 | Offline/evidence/release complexity |
| P7 | 8 | 12 | Report/export requirements |
| P8 | 6 | 10 | Deployment/security review |
| **Total** | **86** | **128** | |

A 10–14 day hackathon slice is feasible only for P0 + subsets of P1/P2/P5/P8. A credible satellite MVP is a multi-week effort after credentials and infrastructure, not a demo-week add-on.

---

## 10. Definition of done for the platform

- Official events and citizen incidents are visibly distinct, with provenance, freshness, verification, and demo/operational labels.
- A citizen can register, report with location/evidence, submit online or offline, and see status; a verifier can review; an operator can dispatch and complete; every action is audited.
- A satellite flood extent can be requested for an AOI, processed asynchronously, stored with scene provenance and confidence, and displayed with limitations; no heuristic is labeled as satellite detection.
- Risk and weather are contextual, attributed, and never presented as guarantees.
- All clients share contracts; all critical paths have tests; CI, signing, HTTPS, backups, and observability exist.
- Demo records cannot trigger real notifications or be mistaken for operational data.
- The documented capability set matches the running system.
