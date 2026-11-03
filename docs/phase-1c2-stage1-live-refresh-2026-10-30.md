# Phase 1C.2 Stage 1 — Manual Live Official Data Refresh

**Status:** Implemented, tested, and documented. Stage 2 was not started.

**Scope:** add a bounded, operator-triggered refresh of the already registered Phase 1B provider adapters (GDACS, NASA EONET, USGS) and expose it in the main website. No scheduler, no automatic polling, no new providers, no new hazards, no alerting or SMS path.

---

## 1. What was added, in one paragraph

A new `refresh_jobs` table records operational job metadata. `RefreshService` creates one job per explicit request, runs the requested providers sequentially on a single background worker through the existing `IngestionService`, and reports per-provider counts, per-provider failure isolation, a derived job status, and a post-run cooldown. Four public endpoints expose status, history, creation, and one job. The website's Live mode uses a global Refresh button plus per-provider buttons on Data Sources; both create a real job, poll it, show progress and a summary, and reload datasets once it finishes. Showcase mode never calls the ingestion API and states that live refresh is unavailable. Ingestion semantics, hashing, deduplication, and stored data are unchanged from Phase 1B.

---

## 2. Exact files changed

### Backend

| File | Change |
| --- | --- |
| `backend/app/core/models.py` | Adds `RefreshJobModel` (`refresh_jobs`) with JSON `providers`/`totals`, nullable unique `active_key`, `heartbeat_at`, `cooldown_until`, indexes on `requested_at` and `status`. |
| `backend/migrations/versions/20261030_0004_refresh_jobs.py` | New additive Alembic revision `20261030_0004` (down `20261030_0003`); creates the table, the unique constraint `uq_refresh_jobs_active_key`, and two indexes. |
| `backend/app/ingestion/refresh.py` | New `RefreshJobStore`, `RefreshService`, job-status derivation, cooldown arithmetic, restart recovery, and the refresh error types. |
| `backend/app/ingestion/refresh_schemas.py` | New public request/response models: `RefreshRequest`, `RefreshProviderProgress`, `RefreshTotals`, `RefreshJobResponse`, `RefreshStatusData`, and envelopes. |
| `backend/app/api/routes/refresh.py` | New router at `/ingestion/refresh`: `GET /status`, `GET ""`, `POST ""` (202), `GET /{job_id}`. |
| `backend/app/api/router.py` | Registers the refresh router. |
| `backend/app/api/middleware.py` | Adds a dedicated `refresh` rate-limit bucket for `POST /api/v1/ingestion/refresh`; normalizes the incident-create path. |
| `backend/app/core/config.py` | Adds `rate_limit_refresh_requests` (6), `refresh_cooldown_seconds` (30), `ingestion_timeout_seconds` (20), `ingestion_max_retries` (1), with environment parsing and validation. |
| `backend/app/main.py` | Builds one shared bounded `HttpxHttpClient` and one `RefreshService` on `app.state`; recovers interrupted jobs during lifespan startup; maps refresh exceptions to safe envelopes (404/409/429/503/422); `_error_response` now supports headers. |
| `backend/tests/test_refresh_phase1c2.py` | 18 new tests (service, persistence, API, cooldown, conflict, recovery, rate limit, redaction). |

### Frontend (`apps/main-web`)

| File | Change |
| --- | --- |
| `src/lib/types.ts` | `RefreshJob`, `RefreshJobStatus`, `RefreshProviderProgress`, `RefreshTotals`, `RefreshStatusData`. |
| `src/lib/refresh.ts` | New polling helpers and `RefreshController`: job runner, terminal detection, labels, counts, duration, cooldown, availability reasons, error mapping, showcase guard, repeated-click guard, adoption of a server-side active job. |
| `src/lib/api.ts` | `post` support with optional body, abort signal, and opt-in retries; parses `Retry-After` into `ApiError.retryAfterSeconds`. |
| `src/data/AppDataContext.tsx` | Adds refresh state, a single controller instance, `startRefresh`, `clearRefreshError`, cooldown countdown, status adoption after load, and a dataset reload on completion. |
| `src/components/Header.tsx` | Global Refresh button with running/cooldown/progress labels, spinner only while a job runs, disabled reason, `aria-busy`. |
| `src/components/AppShell.tsx` | Passes refresh job/active/cooldown props to the header. |
| `src/components/RefreshPanel.tsx` | New Live/Showcase panel: Refresh all, status, requested/started/finished times, duration, progress bar, totals, provider table with per-provider Refresh, errors. Showcase explains unavailability with no action. |
| `src/components/DataSourceCard.tsx` | Optional per-card refresh action, provider progress line, result counts, and provider error text. |
| `src/pages/SourcesPage.tsx` | Builds progress and allowlist maps, disables actions with a reason, renders `RefreshPanel`, wires per-provider refresh. |
| `src/RootApp.tsx` | Wires `startRefresh` to the header and surfaces refresh errors as a dismissible notice. |
| `src/styles/shell.css` | Refresh panel, table, progress, totals, and card-action styles; spinner scoped to running buttons; visually hidden helper. |
| `src/test/entry.ts` | Exports the refresh helpers and `RefreshPanel` for the SSR harness. |
| `src/render.test.mjs` | `shellProps` includes the three new refresh props. |
| `src/api.test.mjs` | 3 new tests for POST body/no-retry default, opt-in retry, and `Retry-After` parsing. |
| `src/refresh.test.mjs` | 23 new tests for helpers, controller, polling, panel, cards, and header. |
| `package.json` | Adds `src/refresh.test.mjs` to the `test` script. |

### Documentation

| File | Change |
| --- | --- |
| `docs/api-contracts.md` | Refresh endpoint contract, counters, errors, abuse limits, and no-scheduler statement. |
| `docs/architecture.md` | Manual refresh job boundary and durable-job limitation. |
| `docs/security.md` | Public unauthenticated trigger, rate limit/cooldown/single-flight, safe errors, deployment prerequisites. |
| `docs/local-development.md` | Refresh settings and manual verification steps. |
| `.env.example`, `backend/.env.example` | Document `RESQNET_RATE_LIMIT_REFRESH_REQUESTS`, `RESQNET_REFRESH_COOLDOWN_SECONDS`, `RESQNET_INGESTION_TIMEOUT_SECONDS`, `RESQNET_INGESTION_MAX_RETRIES`. |
| `docs/phase-1c2-stage1-live-refresh-2026-10-30.md` | This report. |

No existing endpoint, schema field, migration, test assertion, artifact, or configuration file was deleted or weakened.

---

## 3. Backend architecture

### 3.1 Reuse, not duplication

`RefreshService` performs no parsing, fetching, hashing, or persistence of events. For each requested provider it calls `IngestionService.run(provider_id)`, which is the Phase 1B path also used by the CLI. Therefore:

- content hashing, `source_uid` uniqueness, and event upserts are unchanged;
- cross-provider suspected-duplicate detection is unchanged;
- provider isolation and health counters are unchanged;
- stored events are never deleted by a refresh;
- a failed provider leaves previously ingested data intact.

The only new code is job bookkeeping: who asked, what ran, what each provider returned, and when it finished.

### 3.2 Components

- **`RefreshJobStore`** — persistence only. Creates, reads, lists, updates progress, finishes, fails unstarted jobs, and recovers orphaned jobs. Translates storage failures to `RefreshStorageUnavailableError` so callers never leak database details.
- **`RefreshService`** — validates the provider list, enforces single-flight and cooldown through the store, submits one worker task, and runs providers sequentially in a fixed order.
- **`ThreadPoolExecutor(max_workers=1)`** — one job at a time per process, owned by the service and shut down on lifespan exit. It is injectable; tests use a recording executor and no threads.
- **`Recover` on startup** — any row still holding `active_key` or a queued/running status is set to `interrupted`, unfinished providers are marked failed with a fixed reason, and the single-flight slot is released.

### 3.3 Timing and I/O bounds

- `RESQNET_INGESTION_TIMEOUT_SECONDS` (20 s default) and `RESQNET_INGESTION_MAX_RETRIES` (1 default, max 5) configure the shared `HttpxHttpClient`.
- A provider run is bounded by that client; there is no unbounded wait.
- `POST` returns immediately after the job row and worker submission. It never waits for provider feeds.
- The frontend stops polling after 240 s and reports that the server job may still be running.

### 3.4 What is deliberately absent

No scheduler, cron, APScheduler, background poller, startup ingestion, provider webhook, queue broker, or retry scheduler. Nothing refreshes without an explicit HTTP request, and the CLI remains usable independently.

---

## 4. Job lifecycle

```
POST /ingestion/refresh
        |
        v
   [queued]  ---- worker starts ---->  [running]
        |                                 |
        |                                 +--> provider rows: pending -> running -> succeeded | partial | failed
        |                                 |
        +---- worker could not start ----> [failed]
                                          |
                                   all providers terminal
                                          |
                     +--------------------+--------------------+
                     |                    |                    |
              all succeeded         some failed/partial     all failed
                     |                    |                    |
                [succeeded]            [partial]            [failed]
```

- **Status derivation** uses provider rows only. Any provider left pending/running yields `failed`; all failed yields `failed`; any failed or partial yields `partial`; otherwise `succeeded`.
- **Provider status** is `partial` when the adapter accepted some records and rejected others; `failed` when no usable result was produced.
- **Single-flight** is enforced twice: a pre-insert check for a placeholder `active_key = 'global'`, and a unique constraint that closes the cross-process race. The loser receives `409`.
- **Cooldown** starts when a job finishes (`finished_at + RESQNET_REFRESH_COOLDOWN_SECONDS`). During cooldown, `POST` returns `429` with `Retry-After`; `GET /status` exposes the remaining seconds. Cooldown is global, not per provider, because all providers share one worker.
- **Interruption** is not auto-resumed. After a restart the job is `interrupted`, providers that never finished are `failed` with `"provider did not finish before the server restarted"`, and the operator must trigger a new refresh.
- **Heartbeat** (`heartbeat_at`) is updated on each progress write. It is operational metadata only; Stage 1 does not kill jobs by heartbeat age.

### Counter semantics

| Field | Meaning |
| --- | --- |
| `received` | Records returned by the provider payload. |
| `accepted` | Records that passed validation (`inserted + updated + duplicates`). |
| `rejected` | Records rejected by validation. |
| `inserted` | New events written. |
| `updated` | Existing events whose content changed. |
| `duplicates` | Existing events with unchanged content (unchanged, not re-written). |
| `providers_total` / `providers_completed` / `providers_succeeded` / `providers_failed` | Job-level roll-up. |

`accepted = inserted + updated + duplicates` holds per provider and in totals. A duplicate is not an error and is not counted as new data.

---

## 5. API endpoints and example responses

All are under `/api/v1`, public, and documented as demo/development endpoints.

### `GET /api/v1/ingestion/refresh/status`

Cheap pre-flight; never creates a job.

```json
{
  "data": {
    "mode": "manual",
    "allowed_providers": ["gdacs", "eonet", "usgs"],
    "active_job": null,
    "latest_job": {
      "id": "6f0b0d0e-6a5a-4d63-9a1e-3f0f6f4f2c11",
      "status": "partial",
      "trigger": "manual",
      "requested_providers": ["gdacs", "eonet", "usgs"],
      "providers": [
        {
          "provider_id": "gdacs",
          "status": "succeeded",
          "received": 42,
          "accepted": 42,
          "rejected": 0,
          "inserted": 3,
          "updated": 1,
          "duplicates": 38,
          "error_category": null,
          "error_detail": null,
          "started_at": "2026-10-30T18:29:58Z",
          "finished_at": "2026-10-30T18:30:03Z"
        },
        {
          "provider_id": "eonet",
          "status": "failed",
          "received": 0,
          "accepted": 0,
          "rejected": 0,
          "inserted": 0,
          "updated": 0,
          "duplicates": 0,
          "error_category": "timeout",
          "error_detail": "provider request timed out",
          "started_at": "2026-10-30T18:30:03Z",
          "finished_at": "2026-10-30T18:30:12Z"
        },
        {
          "provider_id": "usgs",
          "status": "succeeded",
          "received": 18,
          "accepted": 18,
          "rejected": 0,
          "inserted": 0,
          "updated": 0,
          "duplicates": 18,
          "error_category": null,
          "error_detail": null,
          "started_at": "2026-10-30T18:30:12Z",
          "finished_at": "2026-10-30T18:30:15Z"
        }
      ],
      "totals": {
        "providers_total": 3,
        "providers_completed": 3,
        "providers_succeeded": 2,
        "providers_failed": 1,
        "received": 60,
        "accepted": 60,
        "rejected": 0,
        "inserted": 3,
        "updated": 1,
        "duplicates": 56
      },
      "requested_at": "2026-10-30T18:29:57Z",
      "started_at": "2026-10-30T18:29:58Z",
      "finished_at": "2026-10-30T18:30:15Z",
      "cooldown_until": "2026-10-30T18:30:45Z",
      "error_category": "timeout",
      "error_detail": "one or more providers failed"
    },
    "cooldown_active": true,
    "cooldown_retry_after_seconds": 12,
    "cooldown_until": "2026-10-30T18:30:45Z"
  },
  "meta": { "request_id": "uuid" }
}
```

### `GET /api/v1/ingestion/refresh`

Lists recent jobs, newest first. `limit` 1–100 (default 20), `offset` 0–10000. `meta` includes `count` and `total`.

### `POST /api/v1/ingestion/refresh`

Optional JSON body. An absent/empty body refreshes every registered provider; `{"providers": ["gdacs"]}` refreshes one. Unknown, duplicated, empty, or non-string identifiers return `422`. Extra fields are rejected. No URL, command, adapter name, or configuration is accepted.

Returns **202** with the queued job:

```json
{
  "data": {
    "id": "1c3d0a8e-9c4f-4f3e-8f0b-2b6c5f7a9d10",
    "status": "queued",
    "trigger": "manual",
    "requested_providers": ["usgs"],
    "providers": [
      {
        "provider_id": "usgs",
        "status": "pending",
        "received": 0,
        "accepted": 0,
        "rejected": 0,
        "inserted": 0,
        "updated": 0,
        "duplicates": 0,
        "error_category": null,
        "error_detail": null,
        "started_at": null,
        "finished_at": null
      }
    ],
    "totals": {
      "providers_total": 1,
      "providers_completed": 0,
      "providers_succeeded": 0,
      "providers_failed": 0,
      "received": 0,
      "accepted": 0,
      "rejected": 0,
      "inserted": 0,
      "updated": 0,
      "duplicates": 0
    },
    "requested_at": "2026-10-30T18:31:00Z",
    "started_at": null,
    "finished_at": null,
    "cooldown_until": null,
    "error_category": null,
    "error_detail": null
  },
  "meta": { "request_id": "uuid" }
}
```

### `GET /api/v1/ingestion/refresh/{job_id}`

Returns one job. A malformed UUID returns `422`; an unknown UUID returns `404`.

### Error behavior

| Status | `error.code` | When |
| --- | --- | --- |
| 202 | — | Job queued. |
| 404 | `not_found` | Unknown job ID. |
| 409 | `refresh_in_progress` | Another job is queued or running. `details` carries the active `job_id`. |
| 422 | `validation_error` | Unknown/duplicate/empty provider list or malformed job ID. |
| 429 | `refresh_cooldown` | Post-run cooldown. Includes `Retry-After` and `retry_after_seconds` detail. |
| 429 | `rate_limited` | Per-client trigger limit (6 per 60 s by default). Includes `Retry-After`. |
| 503 | `refresh_unavailable` | Refresh table missing/unreadable, or the service is not configured. |

Envelopes contain only the error code, a safe message, optional field reasons, and the request ID. They never contain stack traces, feed URLs, response bodies, headers, client addresses, credentials, or tokens. `error_detail` on a provider is a bounded (200-character), sanitized string.

---

## 6. Frontend behavior (`apps/main-web`)

### Live mode

- **Header:** the Refresh button creates one job for all providers. It is disabled while a job is queued/running, during cooldown, and before data loads; the title explains why. While running it reads `completed/total`; during cooldown it reads `12s`. The spinner appears only while a job is actually active.
- **Data Sources → Refresh panel:** Refresh all, status badge, requested/started/finished times, duration, a progress bar (`aria-valuenow` = completed providers), totals for new, updated, unchanged/duplicate, rejected, and failed providers, plus a provider table with per-row statuses, counts, sanitized error text, and a per-provider Refresh action.
- **Provider cards:** each registered provider card has its own Refresh action, a status line, and result counts. A failed provider shows its error while other providers keep their successes visible.
- **Polling:** one POST, then `GET /ingestion/refresh/{id}` every 1.5 s until a terminal status or a 240 s deadline. Repeated clicks while active are ignored before any network call. If another tab or a reload discovers an active job in `/status`, the controller adopts and polls it instead of creating a second job.
- **Completion:** after success, partial, failure, or a handled error, the page reloads events, sources, and refresh status once, so timestamps and counts come from the server. Errors are announced and dismissible.
- **Cooldown:** derived from `cooldown_until`/`Retry-After`, counted down locally, and cleared when it elapses.

### Showcase mode

No request is made to any ingestion or provider endpoint. The header button is disabled, the panel states: _"Live refresh is unavailable in offline showcase mode. This build never contacts providers or the ingestion API."_ Fixture data is never relabeled as live and no job is fabricated.

### Accessibility

Buttons expose `aria-busy`, a disabled reason via title, and a polite live region for progress. The progress bar has a numeric range. Per-provider buttons have distinct accessible names ("Refresh GDACS only"). Error text is rendered in an alert region.

---

## 7. Tests executed and results

### Backend

Command (run from `backend/`, isolated temporary base directory outside the repository):

```
"E:/project/RESQNET-AI/.venv/Scripts/python.exe" -m pytest -o addopts="" --basetemp=C:/Users/ombha/AppData/Local/Temp/resqnet-1c2-pytest -q
```

Result: **215 passed, 3 skipped, 1 failed in 100.58 s** in the full suite.

The 18 Phase 1C.2 tests all pass:

- refresh all runs every registered adapter; refresh one touches only that feed;
- repeated identical refresh is idempotent; changed payload is an update, not a new event;
- one provider failure preserves other successes and prior data; all failures report `failed`, never success;
- unknown, duplicate, and empty provider lists are rejected; extra input is refused;
- single-flight conflict and `/status`; cooldown blocks until it elapses;
- orphaned jobs recover as `interrupted`; missing table returns a safe storage error; unknown job is `404`;
- API `202` → progress → result; empty body refreshes all; conflict/cooldown/not-found envelopes;
- the trigger rate limit returns `429` with `Retry-After`;
- responses contain no feed URLs, credentials, or tokens;
- a database without the new table still boots and returns `503`.

**Pre-existing failure (not caused by this phase):** `backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` asserts `freshness == "current"` while the GDACS fixture's `modified` value is fixed at `Thu, 30 Oct 2026 11:30:00 GMT`. When the suite runs more than six hours after 11:30 UTC, the event is correctly classified `stale` and the assertion fails. The same suite passes earlier in the day. The shared fixture default is asserted in `test_ingestion_providers_phase1b.py`, so changing it would alter existing Phase 1B tests; it was left untouched rather than weakened.

### Frontend

Command (from `apps/main-web`):

```
npm test
```

Result: **165 tests, 165 passed, 0 failed** (2.34 s), including 23 new refresh tests and 3 new API-client tests:

- availability (showcase, active job, cooldown, loading);
- labels/totals derived only from the response; duration and cooldown from timestamps and a supplied clock;
- safe error mapping for 409/429/503/422 and timeout;
- refresh all posts one empty body and polls to completion; refresh one sends only that ID;
- polling stops at a terminal status and never invents success; a stalled job raises a bounded timeout; an abort stops further requests;
- showcase never posts or polls; a repeated click creates no second request;
- completion reloads datasets and applies server cooldown;
- conflict/cooldown/storage errors surface and reload;
- an active server job is adopted without a second POST; a terminal one is displayed without polling;
- panel: showcase explanation, live summary, running progress with disabled triggers, dismissible error, empty state;
- provider cards: per-provider results, errors, disabled reasons;
- header: spinner only while running, provider progress, cooldown.

All pre-existing assertions remain in place.

---

## 8. Typecheck and production build

```
cd apps/main-web
npm run build -- --outDir C:/Users/ombha/AppData/Local/Temp/resqnet-mainweb-build-1c2 --emptyOutDir
```

Result: strict TypeScript check passed; Vite production build succeeded in 2.76 s (106 modules; `index.html` 0.64 kB; CSS 79.91 kB / 17.52 kB gzip; JavaScript 504.16 kB / 152.03 kB gzip). The only output was Vite's standard chunk-size advisory for the 504 kB chunk. The build was written to a temporary directory so the repository `dist` was not overwritten.

---

## 9. Migration details

Revision `20261030_0004` (down revision `20261030_0003`) creates `refresh_jobs`:

| Column | Type | Notes |
| --- | --- | --- |
| `id` | string(36) | Primary key (UUID string). |
| `status` | string(20) | `queued`, `running`, `succeeded`, `partial`, `failed`, `interrupted`. |
| `trigger` | string(20) | `manual`. |
| `requested_providers` | JSON | Allowlisted provider IDs in request order. |
| `providers` | JSON | Per-provider progress and counters. |
| `totals` | JSON | Derived roll-up, persisted for cheap listing. |
| `active_key` | string(32), nullable, unique | `'global'` while active; `NULL` otherwise. Enforces single-flight across processes. |
| `requested_at`, `started_at`, `finished_at`, `heartbeat_at`, `cooldown_until` | timestamp with timezone | UTC. |
| `error_category`, `error_detail` | string(64) / string(200) | Sanitized summary only. |
| `created_at`, `updated_at` | timestamp with timezone | Bookkeeping. |

Indexes: `ix_refresh_jobs_requested_at`, `ix_refresh_jobs_status`; plus the unique index implied by `uq_refresh_jobs_active_key`.

The migration is additive: it creates one new table and touches no existing row. Verified on a temporary SQLite database outside the repository:

```
alembic upgrade head          # -> 20261030_0004
alembic downgrade 20261030_0003
alembic upgrade head
alembic current               # -> 20261030_0004 (head)
```

The table, its columns, and its indexes were confirmed with `sqlite3`. No repository database was migrated or modified.

Startup behavior: if the table is absent (an older database), the application still boots; recovery is skipped with a warning and refresh endpoints return `503 refresh_unavailable` until the migration is applied. No automatic migration is attempted.

---

## 10. Security limitations (honest list)

- **The trigger is unauthenticated.** Like the existing public read endpoints, `POST /ingestion/refresh` has no login. CORS is not authentication: any non-browser client can call it. The controls are the allowlist, one active job, a global cooldown, a per-client rate limit, and bounded outbound timeouts.
- **The limiter and worker are in-process.** Limits are per worker; with multiple workers the effective trigger rate multiplies, and clients behind a proxy may share the proxy's bucket. Single-flight is database-backed and does survive multiple workers sharing one database, but the worker count per process is one.
- **No distributed queue or durable job execution.** A process crash leaves the job `interrupted`; it is not resumed. A multi-instance deployment must treat the job table as the shared source of truth and must not run unscoped workers.
- **No authentication, authorization, audit actor, or approval gate** on refresh. It is an operational/demo endpoint; a production deployment needs operator authentication, authorization, audit records, and likely a separate internal surface or network restriction.
- **Provider traffic originates from the server.** Upstream rate limits, IP reputation, and provider terms of use apply; a shared cooldown is the only protection against self-inflicted load. There is no per-provider cooldown or quota.
- **Job rows retain operational metadata.** They contain no payloads, URLs, credentials, client addresses, or request headers, but they do record provider outcomes and timestamps. Retention and access policy are undefined for production.
- **Cooldown and rate limit are not the same control.** Cooldown protects providers from repeated full refreshes; the rate limit protects the API from request floods. Both can be bypassed by waiting or by distributing clients.
- **No CSRF token.** Because the endpoint takes no cookies and returns no credentials, cookie-based CSRF does not apply, but browser-origin abuse is still possible from any allowed origin.
- **No validation of provider content beyond Phase 1B.** Refresh does not add new payload validation, malware scanning, or schema versioning for feeds.
- **Frontend polling is bounded but not resumable across tabs beyond status adoption.** The status endpoint allows a newly loaded page to adopt an active job; there is no push channel.

Before any production use: add operator authentication/authorization and audit, run the endpoint behind an internal network or authenticated gateway, move rate limiting to shared infrastructure, configure proxy-aware client identity, define job retention, and decide whether a durable worker/queue is required. Stage 2 is the place for those decisions.

---

## 11. Manual verification

Prerequisites: backend environment installed at `.venv`; a disposable SQLite database; no pre-existing service stopped or restarted.

1. **Migrate a temporary database.**

   ```
   cd backend
   RESQNET_DATABASE_URL=sqlite:///C:/Users/ombha/AppData/Local/Temp/resqnet-1c2-manual.db \
     "E:/project/RESQNET-AI/.venv/Scripts/alembic.exe" upgrade head
   ```

2. **Start the API on a free port against that database** (check the port first; do not reuse a running service).

   ```
   RESQNET_DATABASE_URL=sqlite:///C:/Users/ombha/AppData/Local/Temp/resqnet-1c2-manual.db \
   RESQNET_CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173 \
     "E:/project/RESQNET-AI/.venv/Scripts/python.exe" -m uvicorn app.main:app --port 8123
   ```

3. **Inspect status without creating a job.**

   ```
   curl -s http://127.0.0.1:8123/api/v1/ingestion/refresh/status
   ```

   Expect `mode: "manual"`, the three provider IDs, `active_job: null`, and `cooldown_active: false`.

4. **Trigger one provider and poll.**

   ```
   curl -s -X POST http://127.0.0.1:8123/api/v1/ingestion/refresh \
     -H "Content-Type: application/json" -d '{"providers":["usgs"]}'
   curl -s http://127.0.0.1:8123/api/v1/ingestion/refresh/status
   ```

   Expect `202` immediately; status moves from `queued` to `running` to a terminal state. (An outbound request is made only when you run step 4. Skip it if the environment must stay offline.)

5. **Verify abuse controls.** Immediately POST again → `409 refresh_in_progress`; after completion POST again → `429 refresh_cooldown` with `Retry-After`; after cooldown, more than six POSTs within a minute → `429 rate_limited`.

6. **Verify rejection.** `{"providers":["nope"]}`, `{"providers":[]}`, `{"providers":["usgs","usgs"]}`, and `{"url":"http://example.com"}` → `422`; no outbound request is made.

7. **Verify idempotency.** Run the same provider twice; the second run reports `duplicates` equal to the accepted count and no new rows.

8. **Verify recovery.** Start a job and stop the process mid-run (only a process you started). Restart it; `GET /status` shows `interrupted`, unfinished providers `failed`, and `active_job` empty.

9. **Website (Live).** Serve `apps/main-web` with `VITE_*` API base pointing at the API; open Data Sources. The header Refresh and each provider card create exactly one job; progress, totals, times, and errors match the API; the page reloads on completion; a second click during a run does nothing.

10. **Website (Showcase build).** Open the showcase build. The header Refresh is disabled and the panel states live refresh is unavailable; the network panel shows no request to `/ingestion/refresh` or to any provider.

11. **Typecheck/build.** `npm test` and `npm run build` in `apps/main-web`; both should pass without touching the repository `dist`.

12. **Stop only the processes you started** and remove the temporary database.

---

## 12. Known limitations and things not claimed

- This is not a scheduler and not an "always fresh" system. Data is only as recent as the last successful manual refresh. The website shows the actual job timestamps; it does not claim live streaming.
- Refreshes are sequential. Three slow providers take longer than three fast ones, and a job has no global wall-clock cap beyond each provider's client timeout and the frontend's 240 s polling deadline.
- Provider success means "the adapter completed and validated its payload", not "the data is complete, timely, or authoritative".
- A `partial` job is a real partial success: some providers worked, some did not. The UI never presents a partial job as fully successful.
- No cross-provider transactional guarantee: providers commit independently, so a later provider failure does not roll back an earlier provider's successful writes. This is intentional and preserves prior data.
- The refresh job table stores operational history only; it is not an ingestion audit log and does not replace the event/source provenance records.
- No alerts, SMS, dispatch, AI inference, satellite imagery, news ingestion, hazard expansion, detailed redesign, or new auth system was added. Stage 2 was not started.

---

## 13. Next step

Await explicit authorization for Phase 1C.2 Stage 2. Do not add scheduling, automatic polling, authenticated refresh, durable queues, or provider expansion without a new approved scope.
