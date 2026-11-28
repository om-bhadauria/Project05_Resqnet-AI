# RESQNET-AI — Phase 3A.0: Disaster Intelligence Core Assessment

**Date:** 2026-11-06
**Scope:** Main Website (`apps/main-web`) and Backend (`backend/`) only.
**Explicitly out of scope:** Citizen Mobile App (`apps/citizen-mobile`), Rescue Dashboard, shared contracts, deployment, migrations.
**Task type:** Read-only assessment. No application source, dependency, configuration, database, migration, contract, or deployment file was modified.
**Runtime checks:** None. No server was started, no test suite was executed, and no external provider was called in this phase. Every behavioral claim below is labelled with its evidence source.

---

## 1. Evidence convention

| Label | Meaning |
|---|---|
| **Verified** | Read directly from the source in this phase, with file path cited. |
| **Documented** | Established by an earlier phase report and not re-verified here. |
| **Unverified** | Implemented in code but has no runtime evidence in this phase. |
| **Partial** | Implemented for some paths only. |
| **Absent** | Not present in the repository. |
| **Blocked** | Cannot be verified without a credential, device, or authorization. |

A source-code read proves that a code path exists. It does not prove that a live provider returns the expected payload, that a deployment serves it, or that a browser renders it. Section 8 states exactly what is *not* claimed.

---

## 2. Documents inspected

All nine required documents exist. **None is missing.**

| Document | Status | What it establishes for this assessment |
|---|---|---|
| `docs/PHASE_1_STABILIZATION_REPORT.md` | Present, read | MapLibre is canonical, legacy Leaflet is unmounted; 55 routes across 11 backend modules; 16 shared contracts; no CI; 920 ingested events (546 USGS / 204 EONET / 170 GDACS) all `unverified`; live freshness marked Partial/unverified; deployment blocked. |
| `docs/GEOSPATIAL_3D_ARCHITECTURE.md` | Present, read | MapLibre GL JS is the canonical engine; globe is projection-only, not a 3D scene graph; terrain is 2.5D; **no** buildings, 3D Tiles, flood extent, or flood depth data exists; four synthetic `DEMO_RISK_POLYGONS` are the only flood geometry. |
| `docs/SHARED_DESIGN_SYSTEM.md` | Present, read | `apps/main-web/src/styles/tokens.css` is the canonical desktop token set; verification / hazard severity / operational state are three separate color axes; demo badges are outside all three; `apps/main-web/src/styles.css` is orphaned and has no importer. |
| `docs/IMPLEMENTATION_ROADMAP.md` | Present, read | Phase numbering used by the 3D sub-roadmap; canonical map extraction is roadmap Phase 3. |
| `docs/PHASE_2A_VALIDATION_BASELINE.md` | Present, read | Backend 459 pass / 5 fail / 3 skip; main web 291 pass, typecheck and build clean; shared contracts 16/16 parse but **0 application references**, so drift is undetectable; **no browser or device session was performed**; database hashes unchanged. |
| `docs/PHASE_2B_FAILURE_RESOLUTION.md` | Present, read | Backend restored to **466 pass / 3 skip / 0 fail**; the 3 skips are the live-connectivity tests gated on `RESQNET_P1B_LIVE_DB`; MPC and Alembic issues resolved; contract drift analysis for `data_classification`. |
| `docs/PHASE_2C_1_FLUTTER_SHADER_REPORT.md` | Present, read | Stale shader bundle regenerated; 168 Flutter tests pass. Mobile-only; no bearing on this scope. |
| `docs/PHASE_2C_2_CONTRACT_ALIGNMENT_REPORT.md` | Present, read | Flutter `PublicIncident.data_classification` fail-closed alignment; 172 Flutter tests pass. Mobile-only; no bearing on this scope. |
| `docs/PHASE_2C_3_ANDROID_TOOLCHAIN_REPORT.md` | Present, read | Android toolchain upgraded and debug APKs build. Mobile-only; no bearing on this scope. |

Cross-document consistency: the Phase 2A/2B/2C reports agree on the backend count (466 pass, 3 skip) and on the three skipped live-connectivity tests. No contradiction between the roadmap and the geospatial architecture document was found on engine choice or phase numbering.

---

## 3. Verified current-state architecture

| Layer | Component | Evidence | State |
|---|---|---|---|
| Provider transport | `HttpxHttpClient` | `backend/app/ingestion/http.py` | **Verified.** 20 s default timeout, 2 default retries, 5 MiB response cap, backoff `0.5·2^(n-1)`, retries on 408/425/429 and 5xx, classifies into `SourceErrorCategory`, records UTC `retrieved_at`, user agent marks fetches as manual operator-triggered. |
| Adapter contract | `ProviderAdapter` | `backend/app/ingestion/adapter.py` | **Verified.** `provider_id`, `metadata`, `feed_url`, `max_records=250`, default `fetch` via the shared client, abstract `parse`. |
| Adapters | GDACS / EONET / USGS | `backend/app/ingestion/providers/{gdacs,eonet,usgs}.py` | **Verified.** Three independent parsers; details in §5. |
| Registry | `PROVIDER_IDS = ("gdacs","eonet","usgs")` | `backend/app/ingestion/registry.py` | **Verified.** Only these three are ingestable today. |
| Orchestration | `IngestionService.run()` | `backend/app/ingestion/service.py` | **Verified.** Fetch → parse → per-record persist inside a nested savepoint → single commit; per-provider status `succeeded` / `partial` / `failed`; content hash for idempotency. |
| Job control | `RefreshService` / `RefreshJobStore` | `backend/app/ingestion/refresh.py` | **Verified.** Single-flight key `"global"`, 30 s cooldown, `ThreadPoolExecutor(max_workers=1)`, orphan recovery, per-provider progress fields. Providers are iterated **sequentially** in one worker (`refresh.py:688-718`). |
| Dedupe | `find_duplicate_candidates` | `backend/app/events/dedupe.py` | **Verified.** Same hazard, ≤ 50 km, ≤ 6 h, different source; flags `suspected`; never merges. |
| Event persistence | `create_event` / `upsert_event` | `backend/app/events/repository.py` | **Verified.** Exact provider identity is unique; unchanged content hash is an idempotent no-op; changed content updates the record. |
| Storage | `disaster_events`, `event_source_records`, `data_sources`, `refresh_jobs` | `backend/app/core/models.py:477-536` | **Verified.** See §6.3 for index coverage. |
| Read API | `/api/v1/events`, `/api/v1/sources` | `backend/app/api/routes/events.py`, `sources.py` | **Verified.** Public, unauthenticated, envelope `{data, meta}`. |
| Control API | `/api/v1/ingestion/refresh*` | `backend/app/api/routes/refresh.py:37-87` | **Verified.** Four routes; **no authentication dependency on any of them**. |
| Freshness | `freshness_from_timestamps` | `backend/app/core/freshness.py` | **Verified.** Event stale threshold 360 min; source window `max(60, interval×2)`; missing timestamp ⇒ `unknown`. |
| Frontend data layer | `AppDataContext` | `apps/main-web/src/data/AppDataContext.tsx` | **Verified.** Loads events in pages of 200, capped at 3 pages (≤ 600), then hazards, sources (limit 200), and refresh status. |
| Frontend HTTP | `ApiClient` | `apps/main-web/src/lib/api.ts` | **Verified.** `VITE_API_BASE_URL` (default `http://localhost:8000/api/v1`), 12 s timeout, 2 GET retries on 429/5xx, no POST retries by default, envelope validation, in-flight GET coalescing. |
| Event surfaces | `EventsPage`, `EventDetail`, `EventRow` | `apps/main-web/src/pages`, `components` | **Verified.** Listing, filters over the loaded snapshot, detail panel, provenance and freshness labelling. |
| Map surface | `MapPage` + `MapCanvas` | `apps/main-web/src/pages/MapPage.tsx` | **Verified.** Region bbox queries (`limit=200`), hazard layer toggles, supercluster markers, tile-error banner, explicit staleness notes. |
| Analytics / reports | `analytics.ts`, `AnalyticsPage`, `ReportsPage` | `apps/main-web/src/lib`, `pages` | **Verified.** Derived from the loaded snapshot only, with explicit snapshot-scope disclosure (`AnalyticsPage.tsx:223-229,297-301`). |
| Scheduler | — | grep for `scheduler`, `apscheduler`, `cron`, `periodic` across `backend/` returns only `.env.example` and `refresh.py` comments | **Absent.** Ingestion is manual-only. |
| CI | — | Phase 2A §3.5 and repo layout | **Absent.** No pipeline executes backend, web, or contract checks. |

---

## 4. Pipeline trace

### 4.1 End-to-end diagram

```
                   ┌─────────────────────── manual trigger only (no scheduler) ───────────────────────┐
                   │  POST /api/v1/ingestion/refresh   (unauthenticated, 6/min/IP, 30 s cooldown)    │
                   │  or  python -m app.ingestion.cli                                                 │
                   └───────────────────────────────────┬──────────────────────────────────────────────┘
                                                       ▼
                                   RefreshService (single-flight "global", 1 worker thread)
                                                       │  for each provider, sequentially
                                                       ▼
        ┌──────────────────────┬───────────────────────┴───────────────────────┬──────────────────────┐
        ▼                      ▼                                               ▼                      │
  GDACS adapter          EONET adapter                                   USGS adapter                 │
  RSS 2.0 24h            v3 events?status=open&limit=200                 all_day.geojson              │
        │                      │                                               │                      │
        └──────────────────────┴───────────────┬───────────────────────────────┘                      │
                                               ▼                                                      │
                       HttpxHttpClient (20 s, 2 retries, 5 MiB, category classification)              │
                                               ▼                                                      │
                          parse → normalized EventCreate + SourceRecordInput                          │
                                               ▼                                                      │
                  IngestionService._persist_record  (nested savepoint, content hash, 1 retry)          │
                                               ▼                                                      │
                     dedupe: exact (provider, external_id) idempotency                               │
                             cross-provider near-match → duplicate_status="suspected"                 │
                                               ▼                                                      │
                  SQLite: disaster_events / event_source_records / data_sources / refresh_jobs        │
                                               ▼                                                      │
             FastAPI: /events (filter+paginate) · /sources (health+freshness) · /ingestion/refresh    │
                                               ▼                                                      │
             main-web ApiClient → AppDataContext (health, hazards, sources, ≤600 events, job status)  │
                                               ▼                                                      │
        EventsPage · MapPage (region bbox → /events?bbox=…&limit=200) · EventDetail · Analytics · Reports
```

### 4.2 Stage-by-stage trace

| Stage | Behavior verified in source | Limiting condition |
|---|---|---|
| Trigger | Two manual paths: authenticated CLI and an anonymous HTTP `POST`. | **No timer, no cron, no background scheduler exists.** A deployment with no operator action ingests nothing. |
| Job admission | `active_key="global"` single-flight; 30 s cooldown; 202 + job id; status polling. | A stuck job blocks every later refresh until it finishes or is recovered; recovery runs on application start. |
| Provider fetch | Bounded timeout and retries; per-provider failure recorded without aborting the batch. | Providers run one after another, so worst-case wall time is the sum of per-provider timeouts. |
| Normalization | Each adapter emits a canonical `EventCreate` plus a `SourceRecordInput`; unsupported or malformed records are rejected individually. | Attribute keys are limited to 32 scalar snake_case entries of ≤ 500 characters; the raw payload is deliberately not stored. |
| Dedupe | Exact identity via a database unique constraint; cross-provider proximity flag only. | The near-match scan loads same-hazard candidates and filters in Python (§6.3). |
| Persistence | Content-hash comparison makes re-ingestion a no-op; changed content updates the record. | One transaction per provider; a commit failure rolls back that provider's batch and records a failure. |
| Read API | Filter by hazard, bbox, occurrence window, verification status; `limit` 1–200, `offset` ≤ 100 000. | No freshness filter, no sort parameter, offset pagination only. |
| Frontend load | Health probe, then a bounded snapshot; per-dataset error states; refresh job adoption across tabs. | Snapshot is capped at 600 events, so pages that say "total" are reporting a server total while rendering a subset. |
| Presentation | Freshness badges, provider attribution, UTC + local timestamps, unknown-not-zero semantics, demo labelling. | Map defaults to `current` freshness, so stale records are hidden until the user selects "All". |

---

## 5. Provider-by-provider findings

All three adapters are **implemented**. All three were exercised against live feeds in Phase 1B (Documented: 546 USGS / 204 EONET / 170 GDACS records ingested). **No live provider call was made in Phase 3A.0**, so current upstream availability is Unverified.

### 5.1 Matrix

| Question | GDACS | NASA EONET | USGS |
|---|---|---|---|
| **Adapter implemented?** | Yes — `backend/app/ingestion/providers/gdacs.py` | Yes — `backend/app/ingestion/providers/eonet.py` | Yes — `backend/app/ingestion/providers/usgs.py` |
| **Feed** | `https://www.gdacs.org/xml/rss_24h.xml` (RSS 2.0) | `https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=200` (JSON) | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson` (GeoJSON) |
| **Live fetching works?** | Implemented; **Documented** working at Phase 1B; Unverified now | Implemented; **Documented** working at Phase 1B; Unverified now | Implemented; **Documented** working at Phase 1B; Unverified now |
| **Behavior when unavailable** | `fetch`/`parse` error → provider marked failed, error category stored, previously ingested events retained, later providers still run | Same | Same |
| **Retries / error handling** | Shared client: 2 retries on 408/425/429/5xx with backoff; parse error ⇒ `ProviderParseError(invalid_response)`; records without an ID are rejected individually | Same, plus duplicate IDs inside one payload are rejected | Same; unit and API error categories propagate to `/sources` and the refresh job |
| **Duplicate handling** | Exact `(source, external_id)`; near-match across sources flagged `suspected` | Same | Same |
| **Source freshness representation** | `expected_update_interval_minutes=6` → source goes `stale` after `max(60, 6×2) = 60` min without success | `expected_update_interval_minutes=None` → falls back to the 1440-minute default, so EONET can read `current` for up to 24 h | `expected_update_interval_minutes=1` → `stale` after 60 min |
| **Stale distinguishable from current?** | Yes at event level from `datemodified`; items lacking that field read `unknown` (not `current`) | Yes; `source_updated_at` is taken from the newest valid geometry, and `occurrence_at` from the earliest | Yes, from the USGS `updated` property |
| **Can one failure disrupt others?** | No — isolation is per provider and asserted by tests (`test_one_provider_failure_does_not_stop_another`, `test_provider_timeout_is_isolated_and_recorded`). Caveat: execution is sequential, so a hanging provider delays later ones up to the transport timeout budget | Same | Same |
| **Scheduled or manual?** | **Manual only** | **Manual only** | **Manual only** |

### 5.2 Normalization details worth recording

| Field | GDACS | EONET | USGS |
|---|---|---|---|
| `external_event_id` | `{EVENTTYPE}{eventid}`, falling back to the RSS guid | EONET event id; duplicates in one payload rejected | `net+code`, falling back to the feature id |
| `occurrence_at` | `fromdate` | Earliest geometry date | Event `time` |
| `source_updated_at` | `datemodified` (`pubDate` retained only as an attribute) | Newest valid geometry timestamp | `properties.updated` |
| `source_status` | `iscurrent` → `current` / `not_current` | `closed` when a closed timestamp exists, else `open` | USGS review status (`reviewed` / `automatic`) |
| `source_severity` | `alertlevel` verbatim | not emitted | `PAGER <alert>` only for green/yellow/orange/red |
| Location label | provider-supplied | `None` deliberately | provider `place` retained as an attribute, not relabelled as a country |

No adapter fabricates a coordinate, timestamp, severity, or status. Missing values remain missing and surface as `unknown` / "not reported".

---

## 6. Backend reliability and security

### 6.1 API surface

| Route group | Authentication | Notes |
|---|---|---|
| `/api/v1/events`, `/events/{id}` | None (public by design) | Read-only; validates filters; returns 404 for unknown ids. |
| `/api/v1/sources`, `/sources/{id}` | None (public by design) | Exposes provider health counters, error category, and freshness; must not leak feed URLs or secrets (asserted by test). |
| `/api/v1/ingestion/refresh` (GET, POST) and `/status`, `/{job_id}` | **None** | Verified in `backend/app/api/routes/refresh.py:37-87` — no `Depends` guard on any route. |

Rate limiting is applied to the refresh bucket at 6 requests/minute per IP, with a 30 s service-level cooldown and single-flight. This bounds abuse but does not authorize it.

### 6.2 Failure isolation (Verified by source and by existing tests)

- A provider fetch or parse failure is recorded and does not abort the batch (`backend/app/ingestion/service.py`).
- A single record failure rolls back only that record's nested savepoint.
- A commit failure rolls back that provider's batch and records a failure rather than a success.
- Test evidence (existing suite, not executed in this phase): `test_one_provider_failure_does_not_stop_another`, `test_provider_timeout_is_isolated_and_recorded`, `test_commit_failure_rolls_back_batch_and_records_failure`, `test_provider_failure_does_not_hide_other_success_or_destroy_data`, `test_all_provider_failures_report_failed_not_success`, `test_provider_failure_preserves_previously_ingested_events`.

### 6.3 Database and query performance (Verified)

`disaster_events` indexes (`backend/app/core/models.py:481-485`):

- `(hazard_category, occurrence_at)`
- `(latitude, longitude)`
- `duplicate_of_event_id`

Not indexed: `verification_status`, `duplicate_status`, `last_updated_at`, and any freshness expression. Freshness is **not stored** — it is computed per row at serialization time, so it cannot be filtered or sorted in SQL.

`event_source_records` (`models.py:519-531`): unique `(source_id, external_event_id)` for exact idempotency, plus an `event_id` index and a `source_id` index.

Consequence: the cross-provider duplicate scan in `backend/app/events/dedupe.py` selects all same-hazard events that have coordinates and an occurrence time from a *different* source, then applies haversine and time-delta filtering in Python. Its cost grows linearly with the number of events of that hazard, and it has no bounding-box prefilter and no spatial index.

Pagination is offset-based (`limit` ≤ 200, `offset` ≤ 100 000) with an ordered sort (`occurrence_at` desc, `id` asc), which is stable but degrades on deep offsets. Each page issues one joined query for its source records, avoiding N+1.

### 6.4 Logging and error handling (Verified)

- Middleware: request-id assignment, CORS, structured 500 handling, request-body limit, then rate limiting. Effective order is the reverse of registration; this is documented in `backend/app/main.py`.
- The structured 500 handler logs exception type, HTTP method, path, and request id only — no body, headers, or credentials.
- The refresh worker logs job and provider identifiers on failure.
- Error responses use one envelope shape and map 404/409/422/429/503/500 consistently.
- Ingestion never logs raw payloads; the raw payload is not persisted at all (documented in the model docstring).

### 6.5 Automated tests (Verified inventory, not executed)

34 backend test modules. Coverage groups: providers (26), ingestion service (20), HTTP client (8), API (9), refresh (18), events (14), sources (5), plus contract validation helpers. Three live-connectivity tests are skipped unless `RESQNET_P1B_LIVE_DB` points at an isolated, already-ingested database (`backend/tests/test_real_connectivity_phase1b.py`). No CI runs any of them.

---

## 7. Main Website findings

### 7.1 Data provenance per surface

| Surface | Data source | Classification |
|---|---|---|
| Event list, detail, map markers | `GET /events` (server, database-backed) | **Real backend data** (provider-ingested when ingestion has run) |
| Source health page/panel | `GET /sources` | **Real backend data** |
| Refresh job status and progress | `GET /ingestion/refresh/status` | **Real backend state**; mode is explicitly `manual` |
| Hazard taxonomy and layers | `GET /hazards` | **Real backend data** (static taxonomy served by the backend) |
| Analytics, reports, hazard monitoring | Derived from the loaded event snapshot and public incidents | **Derived**, not a separate backend aggregate; scope is disclosed on screen |
| Public incident cards | `GET /incidents/public` (precision-reduced projection) | **Real backend data**; seeded demo rows are labelled via `data_classification` |
| Offline / showcase mode | `lib/showcase.ts` | **No substitute data.** The app shows connection and retry states instead of fixtures. |
| `apps/main-web/src/App.tsx` (legacy Leaflet) | Hardcoded demo incidents and simulated polygons | **Fixture demo data**; not mounted from `RootApp`, therefore unreachable through routing. Remains in the source tree. |
| `RefreshPanel` showcase copy | Text only | **Inconsistent wording** — it says the page "renders saved fixture records"/"sample values", which contradicts `showcase.ts` and the offline branch of `MapPage`. |
| Backend risk engine | `DEMO_RISK_POLYGONS` and a rule-based point score | **Synthetic demo**; labelled as such in the geospatial architecture document and surfaced with demo semantics |

No hardcoded live-looking event values were found in the event, map, analytics, or report paths. Missing values are rendered as "not reported" rather than zero (`EventDetail`, `AnalyticsPage.tsx:297-301`).

### 7.2 Listing, detail, and filtering

- `EventsPage` implements current / stale / all views plus search, hazard, provider, freshness, sort, and significance filters. Facet counts come from the loaded snapshot. The page states explicitly that search covers the loaded snapshot, not a provider archive.
- `EventDetail` separates provider-supplied status/severity from the RESQNET review state, shows provider last-update versus RESQNET ingestion time, renders a UTC + local timeline with missing entries marked, restricts source and licence links to HTTPS, and caps displayed provider attributes at 14 while stating how many were withheld.
- Empty, loading, and error states exist for the list, the detail refresh, and the map scope query. Errors carry a retry action and, where available, a request id.

### 7.3 Map

- Region shortcuts issue a fresh bbox query (`limit=200`) rather than filtering the global snapshot, so a region view and the global view can disagree when totals exceed the page limit; the UI labels this with a "loaded X of Y" warning when truncation is known.
- Markers are clustered through `buildMarkers`; a selected event outside the current filters is drawn as a context-only marker and explicitly excluded from plotted counts.
- Default freshness filter is `current`, which hides stale records until the user chooses "All"; the scope line explains the exclusion and warns that staleness is historical, not inactivity.
- A tile-error banner appears after tile failures and states that markers and detail remain available.
- Attribution for OSM, GDACS, EONET, and USGS is rendered in the map footer.

### 7.4 Configuration

| Item | Value | Evidence |
|---|---|---|
| API base URL | `VITE_API_BASE_URL`, default `http://localhost:8000/api/v1` | `apps/main-web/src/lib/api.ts` |
| Production guard | Empty base URL fails closed in production | same |
| Timeout | 12 000 ms | same |
| GET retries | 2, on 429 and 5xx, honoring `Retry-After` | same |
| Mutation retries | 0 by default | same |
| Event page size / cap | 200 per page, 3 pages maximum (≤ 600 events) | `apps/main-web/src/data/AppDataContext.tsx` |
| Source page size | 200 | same |
| Refresh polling | 1 500 ms interval, 240 000 ms maximum wait | `apps/main-web/src/lib/refresh.ts` |

No frontend secret is present; the app only holds a public API base URL.

---

## 8. What this assessment does **not** claim

1. **No runtime verification.** No backend, database, browser, or provider session was started in Phase 3A.0. The last recorded live-provider evidence is Phase 1B (Documented). Current upstream availability, current payload shape, and current freshness are **Unverified**.
2. **No claim of real-time operation.** Ingestion is manual-only; nothing in the repository refreshes data on a timer. Seeded or previously ingested rows must never be described as live.
3. **No claim of deployment readiness.** Phase 1 and Phase 2 records state deployment is blocked; nothing in this phase changes that.
4. **No browser rendering claim.** Phase 2A explicitly recorded that no browser session was performed. UI behavior here is source-read only.
5. **No test execution.** Test names and counts are quoted from the existing suite and from Phase 2A/2B reports; no test was run in this phase.

---

## 9. Gap register

Severity meaning used here:

- **P0** — blocks the Phase 3A objective (reliable, verifiable live disaster intelligence) or exposes a control gap that must be closed before public operation.
- **P1** — materially degrades reliability, correctness, or operator trust; must be scheduled inside Phase 3A.
- **P2** — correctness or maintainability debt that can follow, provided it is tracked.

### P0-1 — Ingestion has no scheduler; the pipeline is manual-only

| Field | Content |
|---|---|
| Evidence | grep for `scheduler` / `apscheduler` / `cron` / `periodic` across `backend/` returns only `.env.example` and `refresh.py`. `RefreshService` requires an explicit `POST` or CLI run. |
| Existing behavior | Data refreshes only when an operator triggers it. `/ingestion/refresh/status` honestly reports `mode: "manual"`. A deployment nobody operates serves whatever was last ingested. |
| Required behavior | A server-side scheduler starts an ingestion job at a documented per-provider cadence, reusing the existing single-flight and cooldown machinery, with jitter, startup recovery, and an explicit disable switch for tests and offline environments. |
| Dependencies | Existing `RefreshService`, `RefreshJobStore`, `data_sources.enabled`, configuration layer. No new provider. |
| Acceptance criteria | (1) With the scheduler enabled and a fake clock, each enabled provider produces one job per configured interval with no duplicate concurrent job. (2) With the scheduler disabled, zero jobs are created and the manual path still works. (3) Job rows record trigger = scheduled vs manual. (4) Application shutdown leaves no job stuck in `running` beyond the recovery window. |
| Test strategy | Deterministic unit tests over the scheduler with an injected clock and a stub job store; no network. One integration test asserting single-flight is preserved when a scheduled trigger collides with a manual one. |

### P0-2 — The ingestion trigger is unauthenticated

| Field | Content |
|---|---|
| Evidence | `backend/app/api/routes/refresh.py:37-87` — `refresh_status`, `list_refresh_jobs`, `start_refresh`, `get_refresh_job` declare no authentication dependency. Rate limit 6/min/IP in `backend/app/api/middleware.py`. |
| Existing behavior | Any anonymous client can make the server issue outbound requests to three external providers and consume worker CPU. Cooldown and single-flight bound the damage; they do not authorize the action. |
| Required behavior | The trigger and job-history routes require an authenticated operator identity with an explicit permission, and every trigger is audit-logged with actor, providers, and outcome. Public read routes stay public. |
| Dependencies | Existing auth/token infrastructure and role model; audit event model; no contract change to public read routes. |
| Acceptance criteria | (1) Anonymous `POST /ingestion/refresh` returns 401/403 and creates no job. (2) Authorized operator trigger returns 202 and writes one audit record. (3) Job and status reads are restricted to authorized roles. (4) Existing rate limiting remains in force for authorized callers. |
| Test strategy | API tests for anonymous, wrong-role, and authorized callers; assert no provider fetch is attempted on a rejected request; assert exactly one audit record per accepted trigger. |

### P0-3 — No CI gate protects ingestion, contracts, or web behavior

| Field | Content |
|---|---|
| Evidence | No CI configuration in the repository (Phase 1 and Phase 2A both record this). Contracts: 16 files, 0 application references (Phase 2A §3.5). Live-connectivity tests are skipped by default. |
| Existing behavior | Regressions in adapters, dedupe, freshness, or contracts are discovered only when a human runs the suites. Provider schema drift surfaces as a failed job, not as a build failure. |
| Required behavior | A pipeline runs, at minimum: backend tests, main-web unit tests, typecheck, build, and a contract-conformance check that compares app models or fixtures against `shared/contracts`. A separate opt-in job runs the live-connectivity suite against an isolated ingested database. |
| Dependencies | Nothing in application code; requires CI configuration and a decision on where the live job runs. |
| Acceptance criteria | (1) A pull request that breaks a backend test, a web test, or a contract fixture fails the pipeline. (2) The offline suite runs with no network and no secrets. (3) The live job is skipped by default and does not silently pass when the database variable is missing. (4) Pipeline duration is documented. |
| Test strategy | Deliberately introduce a failing fixture in a scratch branch to prove the gate blocks; verify the live job is reported as skipped, not passed. |

### P1-1 — Freshness exists only at read time and cannot be filtered or sorted server-side

| Field | Content |
|---|---|
| Evidence | `backend/app/core/freshness.py` computes freshness from `source_updated_at` at serialization; `disaster_events` stores no freshness column and has no index for it (`models.py:481-485`); `/events` exposes no freshness parameter. |
| Existing behavior | Every event row is evaluated in Python after the database returns it. The UI filters freshness client-side over a bounded snapshot. A 24-hour GDACS/EONET feed entry older than 360 minutes reads `stale` immediately after ingestion, by design of the provider-timestamp rule. |
| Required behavior | Freshness is deterministic and explainable per record, filterable server-side, and stable across pagination; the relationship between the 360-minute event threshold and each provider's feed window is documented, and `unknown` is never promoted to `current`. |
| Dependencies | Freshness rules; event query layer; possible schema/index change (out of scope for Phase 3A.0 and requiring authorization). |
| Acceptance criteria | (1) `/events?freshness=current|stale|unknown` returns only matching records and correct totals. (2) Ordering by `occurrence_at` remains stable when a freshness filter is applied. (3) Boundary tests: exactly 360 min ⇒ current, 361 min ⇒ stale, missing timestamp ⇒ unknown, future timestamp handled as documented. (4) No provider timestamp is replaced by ingestion time. |
| Test strategy | Unit tests over the freshness function at both boundaries; API tests asserting filter totals equal unfiltered counts for the same scope; a regression test proving an ingestion-time fallback is absent. |

### P1-2 — Cross-provider dedupe is an unindexed linear scan

| Field | Content |
|---|---|
| Evidence | `backend/app/events/dedupe.py` selects all same-hazard candidate events from other sources and filters by haversine and time delta in Python. No bounding-box prefilter, no spatial index; `disaster_events` indexes are `(hazard, occurrence_at)`, `(lat, lon)`, `duplicate_of_event_id`. |
| Existing behavior | Correct results at current volume; cost grows with per-hazard event count. Every new event pays this scan. |
| Required behavior | Candidate selection is bounded by an indexed prefilter (occurrence-time window and a latitude/longitude envelope derived from the 50 km radius) before precise distance filtering, with identical flagging semantics. |
| Dependencies | Dedupe rules (50 km, 6 h, same hazard, different source); event schema; requires index review. |
| Acceptance criteria | (1) Flagged pairs are identical before and after the change for a fixed corpus, including the 50 km and 6 h boundaries. (2) The candidate query returns a superset only within the allowed envelope. (3) No event is merged or deleted. (4) Query count per ingested record is constant and documented. |
| Test strategy | Property-style test comparing the new candidate filter against the previous full-scan reference on a generated corpus; explicit boundary tests at 50.0/50.1 km and 6h/6h+1s. |

### P1-3 — The main website silently operates on a bounded snapshot

| Field | Content |
|---|---|
| Evidence | `apps/main-web/src/data/AppDataContext.tsx`: page size 200, maximum 3 pages (≤ 600). `MapPage` region queries use `limit=200` (`MapPage.tsx`). Analytics discloses a bounded load when `eventsTruncated` is true (`AnalyticsPage.tsx:223-229`). |
| Existing behavior | Totals are accurate because they come from `meta.total`, but lists, facets, analytics, reports, and map markers describe at most 600 (or 200 per region) records. Analytics is explicit; other surfaces can be read as if the snapshot were the whole dataset. |
| Required behavior | Every surface that can be truncated states it, and the primary monitoring paths either page past the cap on demand or query the server with the active filters so totals and rendered rows agree. |
| Dependencies | Event query API (filters and pagination), frontend data layer. |
| Acceptance criteria | (1) With a seeded dataset larger than the cap, every affected surface displays "showing X of Y" with the correct Y. (2) Applying a filter that can be evaluated server-side reduces the server query, not just the client array. (3) No surface computes a percentage from a truncated denominator without labelling it. |
| Test strategy | Frontend unit tests over the view-model with `total > loaded`; one backend API test per new filter parameter; a shared fixture with a known truncation ratio. |

### P1-4 — Map defaults hide stale events and can disagree with the global snapshot

| Field | Content |
|---|---|
| Evidence | `MapPage.tsx` initializes `freshness` to `"current"`; region shortcuts call `/events?bbox=…&limit=200` and replace the plotted set, while the global view uses the app snapshot. |
| Existing behavior | A user opening the map sees only current records until they choose "All". A region view can show records absent from the global snapshot and vice versa. Warnings exist but are passive text. |
| Required behavior | The map states its default scope in the control itself, exposes an explicit count of stale records hidden by the default, and uses one documented mechanism for region scoping so counts cannot diverge silently. |
| Dependencies | Map data flow; `lib/regions.ts` bbox definitions; event API bbox filter. |
| Acceptance criteria | (1) On load, the map shows "N stale hidden" whenever N > 0. (2) Switching region never changes the freshness default without telling the user. (3) For a dataset fully inside a region bbox, region and global counts agree. (4) Tile and scope errors remain visible and retriable. |
| Test strategy | Pure-function tests for scope summary and hidden-stale counts; component tests for the default state and the warning; no network. |

### P1-5 — Sequential provider execution delays later providers

| Field | Content |
|---|---|
| Evidence | `backend/app/ingestion/refresh.py:715-718` iterates `provider_ids` in order inside one worker thread; each provider may consume the full transport budget (20 s timeout × 2 retries). |
| Existing behavior | Correct isolation — a failing provider does not fail the others — but a slow or hanging provider postpones every later provider and extends the single-flight lock. |
| Required behavior | Per-provider wall-clock budget and either bounded parallelism or an explicit, documented ordering policy, with the job's `running` state reflecting which provider is actually in flight. |
| Dependencies | `HttpxHttpClient` timeout/retry settings; `RefreshJobStore` progress fields. |
| Acceptance criteria | (1) A provider that exceeds its budget is marked failed at the budget boundary, not at the transport boundary. (2) Remaining providers start within a documented maximum delay. (3) Job status names the in-flight provider. (4) Total job duration is bounded by a documented formula. |
| Test strategy | Stub adapters with injected delays; assert per-provider failure attribution and that later providers still run; assert the job never reports success when one provider failed. |

### P1-6 — EONET source freshness window defaults to 24 hours

| Field | Content |
|---|---|
| Evidence | EONET metadata sets `expected_update_interval_minutes=None`; `core/freshness.py` falls back to `SOURCE_DEFAULT_STALE_AFTER_MINUTES = 1440`. GDACS uses 6 min and USGS 1 min. |
| Existing behavior | The EONET source can display `current` while no successful ingestion has occurred for most of a day. |
| Required behavior | Each provider declares a justified expected interval (or an explicit "no cadence" state that is surfaced as such rather than as current). |
| Dependencies | Provider metadata; freshness calculation; source API. |
| Acceptance criteria | (1) EONET source freshness changes state at a documented, testable boundary. (2) A provider with no declared cadence is distinguishable in the API from one that is simply current. (3) Changing the interval does not alter event-level freshness. |
| Test strategy | Unit tests over `source_stale_after_minutes` for all three providers; API test asserting the emitted freshness for a fixed clock. |

### P1-7 — Contract drift is still undetectable

| Field | Content |
|---|---|
| Evidence | Phase 2A §3.5: 16 contracts, 15 referenced by backend code/tests, **0 referenced by any application**. Phase 2B §6 and Phase 2C.2 confirm the drift that this caused for `PublicIncident`. |
| Existing behavior | Main-web TypeScript interfaces are hand-written and can silently diverge from `shared/contracts`. |
| Required behavior | A check compares consumer types or fixtures against the shared schemas, so divergence fails a build rather than a review. |
| Dependencies | Existing contracts; test tooling; CI from P0-3. |
| Acceptance criteria | (1) A deliberate field removal in a consumer fixture fails the check. (2) All public contracts consumed by main-web are covered. (3) The check runs offline. |
| Test strategy | Fixture-based validation mirroring `backend/tests/contract_validation.py`; negative test proving a mismatch is rejected. |

### P1-8 — Provider schema drift has no early-warning signal

| Field | Content |
|---|---|
| Evidence | Adapters parse a fixed upstream shape. A parse failure marks the provider failed and records an error category, but nothing notifies an operator and nothing compares a live payload to the expected shape. |
| Existing behavior | Drift is discovered when someone looks at `/sources` or the job list. Data silently ages until then. |
| Required behavior | A recorded, operator-visible signal when a provider fails repeatedly or when the successful record count drops unexpectedly, plus an explicit alerting surface. |
| Dependencies | Source health counters; refresh job history; notification module (exists but must not deliver externally without authorization). |
| Acceptance criteria | (1) N consecutive failures for one provider produce a visible degraded state on `/sources` and in the refresh job. (2) A provider returning zero parseable records is distinguished from a provider returning zero records legitimately. (3) No external delivery is enabled without explicit authorization. |
| Test strategy | Service tests with stub adapters returning empty and malformed payloads; assert distinct states and that other providers are unaffected. |

### P2-1 — Rate limiting is per process and in-memory

| Field | Content |
|---|---|
| Evidence | `backend/app/api/middleware.py` implements a sliding window in process memory. |
| Existing behavior | Correct for a single process; multiplies linearly with worker count and resets on restart. |
| Required behavior | Documented single-instance assumption, or a shared counter when more than one process is deployed. |
| Dependencies | Deployment topology decision. |
| Acceptance criteria | The limitation is stated in the API documentation and in `docs/security.md`; if a multi-process deployment is authorized, the limiter is shared. |
| Test strategy | Unit tests for the window boundary; a configuration test asserting the documented assumption. |

### P2-2 — Showcase wording contradicts actual offline behavior

| Field | Content |
|---|---|
| Evidence | `apps/main-web/src/components/RefreshPanel.tsx:90-93` says the page "renders saved fixture records"/"sample values"; `apps/main-web/src/lib/showcase.ts` substitutes no data. |
| Existing behavior | Copy implies fixtures exist where none are used, which is the opposite of the project's honesty rule. |
| Required behavior | Offline copy states that no data is substituted and that the connection must be restored. |
| Dependencies | None. |
| Acceptance criteria | No user-visible string claims fixture data is rendered in offline mode. |
| Test strategy | String assertion in an existing component test. |

### P2-3 — Legacy Leaflet application remains in the source tree

| Field | Content |
|---|---|
| Evidence | `apps/main-web/src/App.tsx` contains demo incidents and simulated polygons and is not mounted by `RootApp`. |
| Existing behavior | Unreachable through routing, but it is still a plausible accidental mount point and it contains fixture data that contradicts the live path. |
| Required behavior | Either documented as intentionally retained for one stabilization cycle with a removal criterion, or removed after an import/build audit. |
| Dependencies | Existing decision in the design-system and geospatial documents to keep it unmounted for one cycle. |
| Acceptance criteria | A recorded removal decision; no import path from `RootApp` or any route; build output unaffected if removed. |
| Test strategy | Import-graph assertion that no entry point references `App.tsx`. |

### P2-4 — No structured ingest metrics or telemetry

| Field | Content |
|---|---|
| Evidence | Health is represented by counters in `data_sources` and `refresh_jobs`; there are no metrics endpoints or traces. |
| Existing behavior | Operators can see last attempt/success and counts, but not latency distributions, per-provider duration trends, or rejection rates over time. |
| Required behavior | A minimal, documented metrics surface suitable for the deployment actually authorized. |
| Dependencies | Deployment decision; must not add an external paid dependency without authorization. |
| Acceptance criteria | Per-provider fetch duration, record counts, rejection counts, and failure category are observable without reading the database by hand. |
| Test strategy | Unit tests over the in-process counters; no external call. |

---

## 10. Proposed Phase 3A slices

Each slice is independently testable and independently reviewable. The ordering follows the priority list: ingestion reliability, normalization/dedupe, freshness, API reliability, live web integration, map visualization, then failure states and test automation. No slice bundles an unrelated capability.

### 3A.1 — Provider ingestion reliability harness

- **Includes:** deterministic adapter fixtures for all three providers, a recorded-response harness for the transport, and a documented, opt-in live smoke run against an isolated database.
- **Excludes:** scheduler, dedupe changes, UI changes.
- **Depends on:** nothing.
- **Acceptance:** (1) Each adapter's parse of a fixed fixture is byte-stable across runs. (2) A malformed payload produces a classified failure, not an exception escaping the job. (3) The live smoke run is skipped unless explicitly enabled and never writes to the active database. (4) Record counts and rejection counts are asserted per provider.
- **Tests:** adapter unit tests; transport stub tests; opt-in live test with skip semantics identical to the existing `RESQNET_P1B_LIVE_DB` gate.

### 3A.2 — Scheduled ingestion (P0-1)

- **Includes:** scheduler with per-provider cadence and jitter, reuse of single-flight and cooldown, trigger provenance on the job, startup recovery, configurable disable.
- **Excludes:** authentication of the manual trigger (3A.5), new providers.
- **Depends on:** 3A.1.
- **Acceptance:** the P0-1 criteria above; plus a test proving a scheduled trigger during an active job does not queue a duplicate.
- **Tests:** injected clock; stub job store; no network.

### 3A.3 — Normalization and dedupe hardening (P1-2)

- **Includes:** indexed candidate prefilter for near-match detection, boundary tests at 50 km and 6 h, preserved `suspected`-only semantics, documented rejection rules for over-limit attributes.
- **Excludes:** merging events, changing the confidence model, new attributes.
- **Depends on:** 3A.1.
- **Acceptance:** equivalence against the current full-scan reference on a fixed corpus; no merged records; constant query count per record.
- **Tests:** reference-comparison property test; explicit boundary cases; a regression test proving exact identity still wins over near-match.

### 3A.4 — Freshness semantics (P1-1, P1-6)

- **Includes:** server-side freshness filter and stable ordering, per-provider expected intervals (or explicit "no cadence"), documented threshold rationale, boundary tests.
- **Excludes:** schema migration if an index is required — that is a separate authorized step.
- **Depends on:** 3A.1, 3A.3.
- **Acceptance:** the P1-1 and P1-6 criteria; `unknown` never renders as `current`; ingestion time never substitutes for a provider timestamp.
- **Tests:** function-level boundary tests; API filter tests comparing filtered totals to scope totals.

### 3A.5 — API reliability and access control (P0-2, P2-1)

- **Includes:** authorization and audit for refresh triggers and job history, documented rate-limit topology, consistent error mapping.
- **Excludes:** any change to public read routes; any external notification delivery.
- **Depends on:** 3A.2 (so the scheduled path can be authorized independently of the manual path).
- **Acceptance:** the P0-2 criteria; anonymous triggers create no job and no outbound request; public reads remain unauthenticated and unchanged.
- **Tests:** role matrix API tests; audit-record assertions; a test proving the public event and source routes require no token.

### 3A.6 — Main website live event integration (P1-3)

- **Includes:** server-evaluated filters and paging past the snapshot cap on the primary monitoring surfaces, honest "X of Y" on every truncatable surface, consistent totals between list, map, and analytics.
- **Excludes:** visual redesign, new pages, mobile work.
- **Depends on:** 3A.4 (freshness filter) and 3A.5 (stable API).
- **Acceptance:** the P1-3 criteria, verified with a dataset larger than the cap.
- **Tests:** view-model tests with `total > loaded`; API tests per new parameter; typecheck and build.

### 3A.7 — Map visualization, failure states, and test automation (P1-4, P1-5, P0-3, P2-2)

- **Includes:** map scope disclosure and hidden-stale count, one documented region-scoping mechanism, per-provider timeout budget visibility, honest offline copy, and the CI gate with contract conformance.
- **Excludes:** any 3D, terrain, building, or flood-layer work — those are gated by the geospatial architecture document.
- **Depends on:** 3A.6.
- **Acceptance:** the P1-4, P1-5, P0-3, and P2-2 criteria; CI blocks on a deliberately broken test.
- **Tests:** map scope pure functions; component state tests; pipeline dry run proving both pass and fail behavior.

---

## 11. Phase 3A exit criteria (measurable)

Phase 3A is complete only when all of the following are true and evidenced:

1. **Automatic ingestion:** with the scheduler enabled, each enabled provider is ingested at its documented cadence for a continuous documented window, with no duplicate concurrent job and no stuck `running` row.
2. **Authorized control:** anonymous refresh triggers are rejected and produce no outbound request; authorized triggers are audit-logged.
3. **Provider independence:** with one provider stubbed to fail, the other two complete and the job is reported as `partial`, with the failure attributed to the failing provider.
4. **Freshness correctness:** boundary tests pass at 360/361 minutes and at each provider's source window; `unknown` is never presented as `current`.
5. **Dedupe correctness:** near-match flagging is identical to the pre-change reference on a fixed corpus, including 50 km and 6 h boundaries; nothing is merged.
6. **API completeness:** `/events` supports the freshness filter with totals that match the filtered scope; pagination is stable across pages.
7. **Web honesty:** every truncatable surface displays "showing X of Y" with a correct Y; no surface computes a share from a truncated denominator without saying so.
8. **Map disclosure:** the default scope and the number of hidden stale records are visible on load; region and global counts agree when the dataset is fully inside a region.
9. **Regression protection:** CI runs backend tests, web tests, typecheck, build, and contract conformance offline; the live job is opt-in and reported as skipped when not enabled.
10. **No honesty regression:** no fixture, seeded, or simulated record is presented as operational; no missing value is rendered as zero; no low-risk area is described as safe.

---

## 12. Checks performed and files created

### 12.1 Checks performed in Phase 3A.0

| Check | Result |
|---|---|
| Read all nine required documents | All present and read; none missing |
| Trace provider → adapter → ingestion → dedupe → DB → API → web → map in source | Complete |
| Inspect GDACS, EONET, USGS adapters independently | Complete; see §5 |
| Inspect main-web data layer, listing, detail, map, filters, states, config | Complete; see §7 |
| Inspect backend models, indexes, routes, middleware, config, tests | Complete; see §6 |
| Confirm scheduler presence | Absent — grep across `backend/` |
| Confirm refresh route authentication | Absent — no dependency guard on any refresh route |
| Confirm contract reference count | 0 application references (Phase 2A §3.5) |
| External provider calls | **None** |
| Test suites executed | **None** |
| Servers, database, migrations | **None** |
| Files modified or deleted | **None** |

### 12.2 Files created

| File | Purpose |
|---|---|
| `docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md` | This assessment |

No application source, test, dependency, configuration, contract, database, migration, or deployment file was created, modified, or removed. The Citizen Mobile App was not inspected for changes and was not modified. All pre-existing uncommitted work is untouched.

### 12.3 Next authorized step

Phase 3A.1 (provider ingestion reliability harness) is the only slice that has no prerequisites and no security or infrastructure decision attached. Phase 3A.2 (scheduling) requires a cadence decision per provider; Phase 3A.5 (authorization) requires the existing role model to be extended to the refresh action. Neither should begin without explicit authorization.
