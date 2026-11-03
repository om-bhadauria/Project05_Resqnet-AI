# RESQNET-AI Technical Gap Analysis

- **Audit date:** 2026-11-01
- **Basis:** Read-only inspection of `apps/main-web`, `apps/citizen-mobile`, `apps/rescue-dashboard`, `backend`, `shared/contracts`, migrations, tests, and preserved artifacts.
- **Companion documents:** `RESQNET-COMPREHENSIVE-FEATURE-AUDIT.md`, `RESQNET-FEATURE-COMPLETION-MATRIX.md`, `RESQNET-INTEGRATION-DEPENDENCY-MAP.md`, `RESQNET-IMPLEMENTATION-ROADMAP.md`.

Severity reflects user harm, demo credibility, and whether later work is blocked:

- **Critical** — invalidates a headline product claim or creates a security/operational exposure.
- **High** — blocks a required workflow or has a clear path to user harm once exposed.
- **Medium** — degrades reliability, maintainability, or completeness but has a workaround.
- **Low** — cleanup, ergonomics, or documentation drift.

---

## 1. Critical gaps

### G-01 — Satellite-derived flood detection does not exist

**Evidence.** `backend/app/satellite/` contains only `.gitkeep`; `backend/app/notifications/` likewise. Repository-wide search found no Sentinel, Copernicus, CDSE, SAR, flood-extent, permanent-water, NDWI, or exposure implementation. `backend/requirements.txt` has no raster/geospatial/satellite dependency. The AOI tool explicitly disclaims being a flood extent or evidence (`apps/main-web/src/lib/geospatial.ts:353`).

**Impact.** The "Satellite Intelligence" and "Flood Intelligence" claims cannot be demonstrated. Basemaps, GDACS flood records, synthetic polygons, and the point heuristic are not substitutes. Any UI that implies satellite flood detection would be misleading.

**Remediation.** Build a separate satellite/flood service: Copernicus Data Space authentication, Sentinel-1 GRD (and optional Sentinel-2) catalog search by AOI/time, pre/post pairing, calibration/speckle/terrain correction, water classification, permanent-water exclusion, DEM/urban false-positive filtering, extent vectorization, confidence, scene provenance, and exposure intersection. Store scenes/masks/extents and process asynchronously.

**Depends on.** Credentials and operational approval; durable job infrastructure (G-07); geospatial storage; contracts (G-16); analysis UI.

### G-02 — Every citizen report is hard-coded as demo data

**Evidence.** `backend/app/incidents/repository.py:139-141` sets `verification_status=unverified`, `source="citizen_report_demo"`, `is_demo=True` for every `POST /incidents`, including the Flutter "Live" build. `backend/app/incidents/public_view.py` labels these records `data_classification="demo"`.

**Impact.** The citizen app can authenticate and submit, but no operational report exists. Verification, rescue assignment, and audit all operate on demo-flagged records. This directly contradicts a "live reporting" demo narrative.

**Remediation.** Make the demo/operational distinction explicit and server-controlled: a deployment setting or organization policy, a request that cannot self-declare operational status, server-generated source, and tests for both paths. Do not allow a client to flip the flag. Keep demo seeding separate from live submission.

**Depends on.** Product decision on operational readiness, consent/privacy policy, abuse controls, and notification of receipt.

### G-03 — Manual refresh is unauthenticated and can ingest live data

**Evidence.** `backend/app/api/routes/refresh.py:66-83` defines `POST /api/v1/ingestion/refresh` with no `Depends(require_roles(...))` or bearer check. Protection is limited to rate limiting, single-flight, and a cooldown. `GET /risk/assessments/point` and `GET /weather/context` are also unauthenticated and can trigger outbound provider calls.

**Impact.** Any network client can cause server-side outbound requests and write refresh/job/event data. This is an abuse, cost, and operational-control exposure. It is not a data-confidentiality breach by itself, but it violates least privilege for operator actions.

**Remediation.** Require an authenticated operator role for refresh. Consider a dedicated service credential for automation. Apply per-identity quotas, audit who triggered each job, and make outbound provider calls opt-in per environment. Decide whether public weather/risk reads are intentional; if so, document and cache them aggressively.

**Depends on.** G-06 (account lifecycle) for operator identity issuance; audit conventions.

### G-04 — The main website is disconnected from the operational domain

**Evidence.** `apps/main-web/src/data/AppDataContext.tsx` loads health, hazards, sources, events, and refresh status only. No routed page calls incidents, rescue tasks, risk, weather, or audit. `apps/main-web/src/lib/nav.ts:68-73` enables four paths. The legacy incident/weather/risk UI in `App.tsx` is not mounted.

**Impact.** The website cannot show citizen reports, verification state, rescue status, risk, weather context, or audit history. It is a global event viewer, not the platform front door. The rescue dashboard is a separate, unlinked application.

**Remediation.** Add a read-only public incident layer (respecting the privacy projection), an authenticated operator area or a deliberate link to the dashboard, risk/weather context on map and event detail, and audit views for authorized roles. Do not mount the legacy app blindly; port the needed components.

**Depends on.** G-06, G-14 (contracts), G-02 (operational reports), G-11 (event verification if event review is exposed).

### G-05 — No notification or alert-delivery capability

**Evidence.** `backend/app/notifications/` is empty. No SMS, push, email, or webhook client appears in source or dependencies. There is no subscriptions, consent, template, delivery-attempt, or delivery-audit model.

**Impact.** A citizen submits a report and receives no receipt or status change; an operator receives no new-report alert; a rescue team receives no dispatch; a verified incident reaches no at-risk population. The platform cannot close the response loop.

**Remediation.** Add a notification domain with consent, templates, channel adapters, retries, idempotency, rate limits, delivery audit, and hard server-side blocks for demo/simulation records. Keep real SMS disabled until operational approval (see G-23).

**Depends on.** G-02, G-06, G-07, G-16; provider credentials and policy.

### G-06 — No registration or account lifecycle

**Evidence.** `backend/app/api/routes/auth.py` exposes only `POST /auth/login`. There is no register, refresh, logout, revoke, password reset, email/phone verification, MFA, or admin user management. The Flutter app and dashboard depend on seeded accounts.

**Impact.** New citizens, verifiers, operators, and organizations cannot be onboarded. Sessions cannot be refreshed or revoked; a stolen bearer token remains valid until expiry. The demo depends on pre-seeded credentials.

**Remediation.** Add registration with verification, password reset, token refresh/rotation, logout/revocation, account status, organization invitations, and role assignment with audit. Store refresh tokens hashed and revocable. Add MFA for privileged roles.

**Depends on.** Notification channel (G-05), auth contracts (G-16), security review.

### G-07 — No scheduler or durable background processing

**Evidence.** `backend/app/ingestion/refresh.py` explicitly documents no scheduler or polling. It uses a `ThreadPoolExecutor(max_workers=1)` and an `active_key` unique constraint; startup recovery marks interrupted jobs. There is no Celery/RQ/queue/lease/worker, and no scheduled ingestion.

**Impact.** Event data only refreshes when an operator clicks refresh. Satellite processing (G-01), notifications (G-05), reports, and analytics cannot be scheduled reliably. A restart interrupts work. Horizontal scaling is unsafe because rate limits and jobs are process-local.

**Remediation.** Add a durable job store and worker (start with a database-backed queue if avoiding new infrastructure), leases, retries/backoff, dead-letter handling, idempotency keys, and scheduled provider ingestion. Keep the existing single-flight semantics for manual refresh.

**Depends on.** Database migration; operations runbook; observability.

### G-08 — The rescue dashboard has no automated tests

**Evidence.** `apps/rescue-dashboard/package.json` has `dev`, `typecheck`, and `build` scripts only; no test files exist. Its workflows are covered indirectly by backend tests, but the UI's state transitions, error handling, and role gating are untested.

**Impact.** Regressions in the only operator console are likely to escape until manual rehearsal. The dashboard is the highest-risk UI because it mutates verification and assignment state.

**Remediation.** Add a test runner (the main-web app already uses `node --test` with pure helpers) and extract dashboard state/transition logic into pure modules. Add component tests for login, queue, verification, assignment, status, and error paths. Add one isolated end-to-end test against a temporary backend.

**Depends on.** Test harness conventions; no product dependency.

---

## 2. High-severity gaps

### G-09 — Official events cannot be verified or reviewed

**Evidence.** `events/repository.py` refuses to create an event as anything except `unverified`/`unknown`, preserves state on update, and exposes no mutation route. There is no event audit table. Verification exists only for incidents.

**Impact.** Official provider records remain permanently unverified, with no analyst confirmation, rejection, merge, or correction history. This weakens the "verified disaster intelligence" claim and prevents event-level trust workflows.

**Remediation.** Add event review states, reviewer assignment, reasons, audit events, and a public projection that distinguishes provider-reported from RESQNET-reviewed. Do not reuse incident verification blindly; events and incidents have different provenance.

**Depends on.** G-06, G-16, G-04 (UI).

### G-10 — Public location precision is reduced, not anonymized

**Evidence.** `backend/app/incidents/public_view.py:65-72` rounds unverified/under-review coordinates to 2 decimals (~1,100 m) and verified/corroborated to 3 decimals (~110 m). Free text is withheld for unverified/under-review, but verified reports disclose approximate coordinates and category.

**Impact.** In dense urban areas, ~110 m can identify a building or household, especially combined with time and category. Repeated reports can be correlated. This is a documented limitation, not a defect, but it must not be described as anonymization.

**Remediation.** Define a privacy budget per status, consider snapping to a grid or neighborhood polygon, add k-anonymity checks for small areas, delay publication, and document retention/deletion. Add tests for the chosen policy.

**Depends on.** Privacy/legal review; product policy.

### G-11 — No evidence/attachment pipeline

**Evidence.** `pubspec.yaml` has no camera/image picker; `AndroidManifest.xml` has no camera/storage permission; there is no upload endpoint, storage reference, attachment model, virus-scan hook, or access-control rule.

**Impact.** Citizens cannot attach photos, and verifiers cannot inspect evidence. The report is text and an optional manual coordinate only, which limits verification quality and rescue utility.

**Remediation.** Add an upload service with type/size validation, malware scanning, content-addressed storage, signed access, per-incident authorization, retention, and audit. Treat all uploads as untrusted. Do not store binaries in the relational database.

**Depends on.** Object storage; G-06; privacy policy; G-07 for scanning jobs.

### G-12 — No team, resource, or dispatch management

**Evidence.** `rescue_coordination/repository.py` lists teams and tasks and supports assignment/reassignment/status. There is no team create/edit/disable, capability management, availability scheduling, resource inventory, depot, request, allocation, or dispatch. Teams are seeded demo rows.

**Impact.** An operator can assign only the pre-seeded teams. Real coordination requires knowing who is available, what they carry, where they are, and whether they accepted the task. Completion does not feed back to the incident or public feed.

**Remediation.** Add team CRUD and capabilities, availability/shift windows, resource inventory and requests, dispatch/acceptance, location/ETA, task completion evidence, and incident status feedback. Add notifications (G-05).

**Depends on.** G-05, G-06, G-07, G-16.

### G-13 — No analytics, reports, exports, or global audit

**Evidence.** No analytics/report models, queries, templates, or routes exist. Audit events are written for incidents and rescue tasks and exposed per entity, but there is no global search, filter, export, retention policy, or audit UI. The main-web "Audit Trail" nav item is disabled.

**Impact.** Operators cannot measure response performance, produce after-action reports, or investigate cross-entity activity. Audit data exists but is not usable at platform scale.

**Remediation.** Add read models for event/incident/rescue aggregates, a report template/run/snapshot model, CSV/PDF export with authorization, and a global audit query with filters and tamper-evident retention.

**Depends on.** Stable operational data (G-02), G-06, G-16.

### G-14 — Shared contracts do not cover half the platform

**Evidence.** `shared/contracts` contains 10 schemas: data freshness, disaster event, hazard taxonomy, incident submission, incident timeline, provenance, public incident, risk assessment, source registry, and weather context. There are no contracts for rescue tasks/teams/assignments, auth, satellite scenes/extents, notifications, analytics, or reports. The rescue dashboard hand-writes its interfaces.

**Impact.** Client/server drift is likely, especially in the dashboard and future satellite/notification work. Contract validation cannot catch breaking changes in uncovered domains.

**Remediation.** Add versioned contracts for every cross-client payload, generate or validate types where practical, and include contract tests in CI. Treat the dashboard's hand-written types as a migration target.

**Depends on.** API design for G-01/G-05/G-12/G-13.

### G-15 — No CI, deployment, or operational baseline

**Evidence.** No `.github`, GitLab, CircleCI, Jenkins, Dockerfile, Compose file, or infrastructure manifest exists. There is no backup/restore, retention, or production migration runbook beyond development docs. Rate limits are in-process.

**Impact.** Regressions and security checks depend on manual runs. Deployment is undocumented and non-reproducible. Multi-process deployment breaks single-flight/rate-limit assumptions.

**Remediation.** Add CI for backend tests, frontend tests/typecheck/build, Flutter analyze/test, contract validation, and dependency scanning. Add a container or documented process deployment, health/readiness, structured logs, metrics, backups, and migration procedure. Move rate limiting/single-flight coordination to a shared store before scaling out.

**Depends on.** G-07 (shared job/rate-limit coordination).

### G-16 — Mobile release is not distributable

**Evidence.** `apps/citizen-mobile/android/app/build.gradle.kts:50-55` signs release with the debug keystore. Preserved APKs are debug builds. Live release builds do not allow cleartext HTTP, while the documented local backend is HTTP.

**Impact.** No store-ready or securely distributable build exists. A release Live build against a local HTTP server will fail unless HTTPS is configured. The debug keystore is not an acceptable production identity.

**Remediation.** Create an owner-controlled keystore and signing configuration, build a release artifact in a controlled environment, require HTTPS, document certificate handling, and verify on a physical device. Keep debug APKs labeled as demo artifacts.

**Depends on.** Owner credentials/approval (G-23), HTTPS endpoint.

### G-17 — Sessions are memory-only in both clients

**Evidence.** The rescue dashboard stores token/user in React state (`App.tsx:222-223`). The Flutter app holds the token in memory and requires re-login after restart. Neither uses secure storage.

**Impact.** Reloads and app restarts lose the session, which is poor for operators and citizens. Adding persistence without secure storage would risk token theft; the current state avoids that risk but at usability cost.

**Remediation.** Use platform secure storage (Keystore/Keychain) for refresh tokens, short-lived access tokens, rotation, revocation, and idle timeout. Do not store tokens in `localStorage` for the dashboard; prefer an httpOnly cookie or a carefully scoped in-memory + refresh pattern with CSRF protection.

**Depends on.** G-06.

---

## 3. Medium-severity gaps

### G-18 — Backend test harness path is cwd-dependent

**Evidence.** `backend/pyproject.toml` sets `addopts = "--basetemp=backend/.test-tmp -p no:cacheprovider"`. Launching pytest from `backend/` resolves the base to `backend/backend/.test-tmp`, which does not exist, and fixture setup errors before tests run. Running from the repository root or overriding `--basetemp` works.

**Impact.** A standard `cd backend && pytest` fails, which can be mistaken for a broken suite and discourages local verification.

**Remediation.** Make the base temp path absolute or relative to the configuration file; add a documented test command and a CI invocation that matches it.

### G-19 — One time-dependent backend test fails

**Evidence.** `tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` uses a fixed provider timestamp and expects freshness `current`; after 360 minutes of wall-clock time the record is `stale`. Fresh run: 215 passed, 3 skipped, 1 failed.

**Impact.** The suite is not green, which hides real regressions and weakens release confidence. The product behavior is correct; the test's clock is not controlled.

**Remediation.** Inject a fixed `now` into the service/repository path used by the test, or derive the fixture timestamp relative to a frozen clock. Do not loosen the freshness threshold.

### G-20 — No idempotency or duplicate control for citizen reports

**Evidence.** `POST /incidents` creates a new row every time; there is no idempotency key, client submission ID, or duplicate check. The event path has idempotent upserts; the incident path does not.

**Impact.** Retries, double taps, or offline replay can create duplicate reports, inflating incident counts and operator workload.

**Remediation.** Accept a client-generated idempotency key, enforce a unique constraint per reporter/key, return the original receipt on replay, and add near-duplicate detection for operator review.

### G-21 — Weather and risk are public and uncached at the edge

**Evidence.** `GET /weather/context` and `GET /risk/assessments/point` have no authentication. Weather has a 60-second in-process cache; the point-risk route combines weather and incident queries per request. There is no shared cache or CDN policy.

**Impact.** Public traffic can amplify outbound provider calls and database load. Rate limits are per process and reset on restart.

**Remediation.** Decide the public/private boundary, add a shared cache with stampede protection, cap coordinate precision, and monitor provider quotas. If public, document attribution and limits; if private, protect the routes.

### G-22 — Point-risk inputs are synthetic or indirect

**Evidence.** `risk_engine/service.py` uses synthetic Bengaluru polygons and a `flood-rules-v0.1` heuristic with fixed weights and thresholds. It explicitly states it is not validated or calibrated. It does not use satellite imagery, river gauges, drainage models, or DEM data.

**Impact.** Scores can look authoritative while being demo heuristics. Using them for rescue prioritization or public warnings would be unsafe.

**Remediation.** Keep the "demo/not a safety guarantee" labeling until a validated model exists. Add calibration/validation data, uncertainty ranges, and model versioning. Never let a low score be presented as safe.

### G-23 — Real notification/SMS delivery is blocked by policy and credentials

**Evidence.** No provider SDK or credentials exist; no consent model; no server-side simulation marker enforcement for outbound messages (because there is no sender). Project conventions require explicit authorization and server-side blocking for simulated incidents.

**Impact.** Any future alert feature could accidentally message real people during a demo. Conversely, no real alert can be sent today, so the response loop is incomplete.

**Remediation.** Keep delivery disabled by default. Add a channel abstraction with a hard `is_demo`/simulation gate, allowlisted recipients, dry-run mode, delivery audit, and explicit operational approval before enabling SMS. Never enable production recipients in a demo environment.

### G-24 — Event/incident separation has no bridge

**Evidence.** `disaster_events` and `incidents` are separate tables; incident creation does not consult event proximity; rescue tasks reference incidents only. There is no "this report relates to this official event" link or conversion workflow.

**Impact.** Operators cannot correlate a citizen report with an official flood/earthquake event, and risk cannot use event context. Deduplication is provider-to-provider only.

**Remediation.** Add an optional `related_event_id` with a review workflow, proximity/time suggestions, and audit. Keep the records separate; link, do not merge.

### G-25 — Main-web has no pagination strategy for global data growth

**Evidence.** `AppDataContext` fetches events in up to three pages of 200 for the overview. The event page paginates, but overview aggregates are bounded by that fetch. No server-side aggregation endpoint exists.

**Impact.** As provider volume grows, the overview can silently omit records or become slow. Counts may not match the full dataset.

**Remediation.** Add server-side aggregate/summary endpoints and explicit "showing N of M" indicators. Cache aggregates and document the sampling.

---

## 4. Low-severity gaps

- **G-26 — Dead legacy main-web code.** `App.tsx` (2,114 lines), `MapPage.tsx`, `MapCanvas.tsx`, and the unmounted `PointRiskCard` create confusion and maintenance risk. Port or delete deliberately; do not mount without review.
- **G-27 — Disabled nav items lack a roadmap link.** The unavailable message is honest but gives no owner, phase, or ETA. Add a roadmap reference if the product is shown to stakeholders.
- **G-28 — Dashboard types are hand-written.** Interfaces in `App.tsx` duplicate backend schemas without contract validation.
- **G-29 — Dashboard lacks queue filters/pagination.** Large organizations will be hard to operate.
- **G-30 — No global error taxonomy in clients.** Error messages are readable, but there is no shared code/category for telemetry or retry decisions.
- **G-31 — No observability for ingestion/provider health beyond stored counters.** There are no metrics, traces, or alerting on repeated provider failure.
- **G-32 — Docs and runtime can drift.** Several docs describe phases and capabilities; only the four routed pages are current for the website. Keep the new audit docs as the baseline.
- **G-33 — Seed data uses one organization for all roles.** This is convenient for a demo but does not exercise cross-organization isolation in the UI.

---

## 5. Missing infrastructure and dependencies

| Need | Missing piece | Required by |
|---|---|---|
| Satellite ingestion | Copernicus Data Space/CDSE client, OAuth credentials, catalog search, download/stream | G-01 |
| Raster processing | `rasterio`/`rioxarray`/GDAL, NumPy/SciPy, projection/terrain tooling | G-01 |
| Geospatial database | PostGIS (or a documented file/object-store strategy for extents) | G-01, G-24 |
| Object storage | S3-compatible bucket, signed URLs, lifecycle/retention | G-01, G-11 |
| Durable jobs | Database-backed queue or Redis + worker, leases, retries, DLQ | G-01, G-05, G-07, G-13 |
| Scheduler | Cron/scheduled jobs for ingestion, reports, cleanup | G-07, G-13 |
| Push/email/SMS | FCM/APNs, email provider, SMS provider, consent and templates | G-05, G-23 |
| Secure mobile storage | Keystore/Keychain plugin, token rotation | G-17 |
| Mobile capabilities | Location, camera/image picker, connectivity, local database, maps | Citizen app roadmap |
| CI/CD | Pipeline, artifacts, signing, environment promotion | G-15, G-16 |
| Observability | Metrics, traces, log aggregation, alerting, dashboards | G-07, G-15, G-31 |
| Privacy tooling | Retention/deletion jobs, k-anonymity checks, consent records | G-10 |
| Contracts | Rescue/auth/satellite/notification/analytics/report schemas | G-14 |

No new dependency should be added merely to tick a box. Each item above is tied to a gap and a roadmap phase.

---

## 6. Dependency order of gaps

```text
G-15 CI/ops ──────────────┐
G-18/G-19 test harness ───┤
G-06 accounts ────────────┼──> G-03 protected refresh
G-14 contracts ───────────┤
                          ├──> G-04 main-web operational surfaces
G-02 operational reports ─┘         │
                                    ├──> G-09 event review
                                    ├──> G-11 evidence
                                    └──> G-12 rescue/team/resources
G-07 durable jobs ─────────> G-01 satellite/flood ──> G-24 event linkage
                          └─> G-05 notifications ───> G-12 dispatch
G-13 analytics/reports <── stable incident/rescue/event data
G-10 privacy <── policy decision + G-02
G-16 release signing <── owner credentials + HTTPS
```

G-01 is the longest pole and depends on infrastructure, credentials, and a storage model. G-02, G-03, G-06, G-07, and G-14 are prerequisites for credible versions of most other features.

---

## 7. Clarifications: what is not a gap

- **Provider ingestion quality is not a gap.** GDACS/EONET/USGS adapters, per-record isolation, content hashing, idempotent upsert, provider failure isolation, provenance, and provider-timestamp freshness are implemented and tested.
- **Duplicate handling is intentionally conservative.** Cross-provider near-matches are flagged `suspected`, not merged. The absence of automatic merging is a deliberate safety choice, not a missing feature.
- **The absence of a scheduler is documented, not accidental.** Manual refresh has single-flight, cooldown, progress, and restart recovery. It is still a gap for production, but it is honest and bounded.
- **The point-risk heuristic is clearly labeled.** Its low score is not presented as a safety guarantee. The gap is model validity, not concealment.
- **The disabled nav items are honest placeholders.** They do not claim functionality. The gap is the missing modules, not deceptive UI.
- **The demo app is explicitly a simulation.** Its banner and deterministic `DEMO-` references are correct. The gap is that the Live path also produces demo-flagged backend data.

---

## 8. Risk register (top items)

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Stakeholders believe satellite flood detection exists | Medium | Critical | State the verdict explicitly; remove or relabel any implied claim; demo the absence honestly |
| Demo report treated as operational | High | Critical | Server-controlled operational flag; visible `is_demo` badge in every client; block notifications for demo |
| Unauthenticated refresh abused | Medium | High | Require operator auth; audit triggers; environment-level outbound kill switch |
| Duplicate citizen reports overwhelm operators | Medium | Medium | Idempotency keys; near-duplicate detection; rate limits |
| Approximate locations re-identify households | Medium | High | Privacy budget, grid snapping, k-anonymity, retention, legal review |
| Release APK signed with debug key | High | High | Owner keystore, release pipeline, HTTPS, physical-device verification |
| Dashboard regression during demo | Medium | High | Add dashboard tests; rehearse with seeded data; freeze changes before demo |
| Backend suite red due to time-dependent test | High | Medium | Freeze clock in test; make harness cwd-independent |
| Provider outage during demo | Medium | Medium | Show last-known data with freshness; pre-ingest a labeled snapshot; never fake liveness |
| Multi-process deployment breaks single-flight/rate limits | Medium | Medium | Shared store/queue before scaling out |
