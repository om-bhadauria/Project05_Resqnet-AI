# Phase 3.4 — Reliability Hardening & Satellite Storage Readiness Report

**Date:** 2026-11-01
**Workspace:** `E:\project\RESQNET-AI`
**External storage root:** `F:\RESQNET-DATA`
**Active migration revision:** `20261101_0006`
**Status:** Phase 3.4 complete. Phase 2B is **not ready**; it remains blocked on operator decisions.

| Area | Result |
| --- | --- |
| Task 1 — GDACS freshness test determinism | PASS |
| Task 2 — Database and migration safety review | PASS |
| Task 3 — F: storage reliability hardening | PASS (with capacity limitation, section 9) |
| Task 4 — Phase 2B blocker reassessment | PASS (1 resolved, 6 partially resolved, 10 still blocked, 3 require operator authorization) |
| Task 5 — Regression verification | PASS for backend, main-web, and rescue-dashboard typecheck; rescue-dashboard tests **NOT VERIFIED** (no test script) |
| Satellite imagery downloaded | No |
| Live Copernicus request made | No |
| Raster dependencies installed | No |
| Active database migrated or modified | No |
| Git stage/commit/push | No |

No satellite download transport, credentials, raster processor, worker, or notification delivery was enabled. No production freshness threshold, risk rule, incident, or verification state was changed.

---

## 1. Changes implemented

### 1.1 GDACS freshness fixture determinism (Task 1)

The failing test `test_ingestion_inserts_canonical_event_and_updates_health` used hard-coded 2026-10-30 fixture timestamps. By 2026-11-01 those timestamps exceeded `EVENT_STALE_AFTER_MINUTES = 360`, so the fixture was correctly reported as `stale` and the `current` assertion failed. The production freshness function was not defective and was not changed.

The fix makes test input clock-relative without weakening the assertion:

- `backend/tests/phase1b_support.py` now defines a controlled timeline derived from the module `NOW`: the GDACS event occurred 2 hours before `NOW`, was modified 30 minutes before `NOW`, and the EONET observation is 2 hours old. Default GDACS `from_date`/`modified` and EONET geometry `date` values are formatted from those constants with RFC 822 and ISO 8601 helpers.
- `backend/tests/test_ingestion_service_phase1b.py` overrides timestamps with `rfc822_timestamp(NOW - timedelta(...))` and `iso_timestamp(NOW - timedelta(...))` instead of date literals.
- `backend/tests/test_ingestion_providers_phase1b.py` asserts parsed timestamps against the shared constants and derives the closed-event time from `NOW`.
- A guard test proves the fixture timeline remains `current` even when the simulated clock advances by one day, one year, or to 2099-12-31. This makes the failure mode impossible to reintroduce by the passage of time.

The freshness threshold, `current` assertion, and stale-detection behavior were preserved. No test was skipped or relaxed.

### 1.2 Accidental SQLite creation guard (Task 2)

Alembic's `env.py` overrides the configured URL with `Settings.from_environment().database_url`. The default is the relative `sqlite:///./resqnet-local.db`, and SQLite resolves a relative path against the process working directory. Running Alembic from `backend/` therefore creates or targets a different database than running it from the repository root. That is how a zero-byte `/backend/resqnet-local.db` can appear when a read-only command runs without an absolute URL.

`backend/app/core/db_target.py` now applies a narrow guard after the environment override:

- Non-SQLite and in-memory URLs are ignored.
- An explicit absolute URL is always honored.
- An **implicit** relative URL is accepted only when it resolves to the supported repository-root database `<repo>/resqnet-local.db`.
- `upgrade`, `downgrade`, and `stamp` are treated as schema-writing. Any other named command (`current`, `check`, `heads`, ...) is read-only and must find an existing database file; it never creates one.
- A programmatic invocation with no recognizable command name is treated as schema-writing, preserving in-process upgrade tests.
- A missing parent directory is refused.

Failures raise `SystemExit("Alembic target check failed: ...")` before a connection is opened. `backend/migrations/env.py` invokes the guard immediately after `config.set_main_option("sqlalchemy.url", ...)`.

The guard intentionally does not forbid the supported workflows: running from the repository root with the default relative URL, or passing an explicit absolute `RESQNET_DATABASE_URL`. No production database path was added or changed.

### 1.3 Storage-root configuration hardening (Task 3)

`backend/app/core/config.py` now resolves the root through `_storage_root_from_environment()`:

- `RESQNET_STORAGE_ROOT` (preferred) and `RESQNET_DATA_ROOT` (accepted alias) are both read.
- Setting both to different directories raises `RuntimeError` instead of silently choosing one. Comparison uses normalized, case-insensitive Windows paths.
- A blank value raises `RuntimeError`.
- With neither set, the default remains `F:\RESQNET-DATA`.

The existing absolute-path, quota, reserve, per-product, workspace-cap, and concurrency validation is unchanged. Limits above the quota fail validation rather than clamping.

### 1.4 Lock diagnostics and lifecycle (Task 3)

`backend/app/storage/instance.py` now:

- Reserves byte 0 of `.instance.lock` for the operating-system lock and writes the JSON payload from offset 1. On Windows, `msvcrt.locking` makes locked bytes unreadable through other handles, so this layout lets a diagnostic reader obtain the payload after the owner releases it (and while held, `inspect()` falls back to offset 1 where permitted).
- Exposes a read-only `LockSnapshot` (`path`, `exists`, `pid`, `acquired_at`, `payload_valid`, `holder_alive`) through `inspect()`. It never deletes, truncates, or rewrites the lock file.
- Checks process liveness without `os.kill(pid, 0)`, which is unsafe on Windows (it can terminate the target). It uses `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` plus `GetExitCodeProcess == STILL_ACTIVE`; access denied means the process exists.
- Records the holder PID and UTC acquisition time in new payloads and keeps the lock file after `release()`. Ownership is decided by the OS byte lock, never by file existence.
- Keeps backward compatibility with the pre-existing payload that has a valid PID but no `acquired_at`.

`backend/app/main.py` inspects the lock before acquiring, logs a warning if the file names a different live PID while the OS lock is free, acquires before any startup write, and releases in a `finally` block. A stale file is never deleted.

### 1.5 Documentation

`docs/local-development.md` documents the root alias/conflict behavior, the never-auto-deleted lock file, and the Alembic SQLite target check. `backend/.env.example` documents `RESQNET_DATA_ROOT` as an alias.

---

## 2. Exact files modified

Created:

1. `backend/app/core/db_target.py` — SQLite target guard and command-name parsing.
2. `backend/tests/test_db_target_guard.py` — 16 unit and CLI tests.
3. `backend/tests/test_storage_env_and_lock.py` — 12 configuration and lock tests.
4. `docs/phase-3.4-reliability-storage-readiness-report.md` — this report.

Modified:

5. `backend/tests/phase1b_support.py` — clock-relative fixture timeline and timestamp helpers.
6. `backend/tests/test_ingestion_service_phase1b.py` — relative overrides and determinism guard test.
7. `backend/tests/test_ingestion_providers_phase1b.py` — assertions against shared timeline constants.
8. `backend/app/core/config.py` — storage-root alias, conflict, and blank-value handling.
9. `backend/migrations/env.py` — invoke the SQLite target guard after URL override.
10. `backend/app/storage/instance.py` — lock payload layout, snapshots, safe liveness, release semantics.
11. `backend/app/main.py` — startup inspection/warning and guaranteed release.
12. `backend/.env.example` — `RESQNET_DATA_ROOT` alias note.
13. `docs/local-development.md` — operational documentation for both changes.

No other application, contract, migration, or frontend file was changed.

---

## 3. GDACS fix and repeated evidence

Root cause: fixture literals aged past the 360-minute freshness threshold; the test clock (`NOW`) advanced with real time while the fixture did not. Production logic correctly classified the fixture as stale.

Final-state evidence:

| Check | Command | Result |
| --- | --- | --- |
| Ingestion service + provider tests, run 1 | `pytest backend/tests/test_ingestion_service_phase1b.py backend/tests/test_ingestion_providers_phase1b.py -q` | 52 passed in 6.76 s |
| Same, run 2 | same | 52 passed in 6.78 s |
| Same, run 3 | same | 52 passed in 6.68 s |
| Earlier targeted GDACS freshness selection | focused reruns | 20 passed on each of 5 consecutive runs |
| Date-independence guard | `test_gdacs_fixture_timeline_is_relative_to_the_controlled_clock` | passed; verifies `current` at `NOW+1 day`, `NOW+1 year`, and 2099-12-31 |

The assertion still requires the canonical event to be `current`; the threshold and stale behavior are unchanged.

---

## 4. Database safety findings

Read-only checks against the active database:

| Check | Value |
| --- | --- |
| Active database | `E:\project\RESQNET-AI\resqnet-local.db` |
| Size | 368,640 bytes |
| SHA-256 (before and after Phase 3.4) | `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7` |
| Alembic revision | `20261101_0006` |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA foreign_key_check` | empty |
| Organizations / users / incidents | 1 / 3 / 4 |
| Rescue teams / tasks / assignments | 3 / 0 / 0 |
| Audit events / satellite products | 0 / 0 |

The backup and manifest in `F:\RESQNET-DATA\backups` are unchanged:

| File | Size | SHA-256 |
| --- | --- | --- |
| `resqnet-local-20261101T135124Z-rev-20261027_0001.db` | 151,552 | `a8b8bae4cd57942a00f0630b6be6518099f528acfff3630721ad25eec4844867` (matches manifest) |
| `...db.manifest.json` | 1,817 | `cd85eaea05533233031410a563ccf7a867e4fb19183bdb968cd90a7b5906a7e6` |

The manifest reports `backup_verification_status: verified`, `integrity_check: ok`, `quick_check: ok`, empty foreign-key violations, and row counts matching the pre-migration source. Current operational row counts match the manifest, so the migration and this milestone did not alter operational records.

The zero-byte database mechanism is now guarded: a relative SQLite URL resolves against the Alembic process working directory, and a read-only command against a missing file could previously create it. The guard refuses that case and refuses schema-writing at an implicit path outside the supported repository root. CLI subprocess tests confirm that a failed check creates no file. During Phase 3.4 no migration was run against the active database; the only `upgrade head` was executed against an isolated temporary database for startup verification.

---

## 5. F: storage architecture and verification

### 5.1 Layout and capacity

`F:\RESQNET-DATA` contains: `.instance.lock`, `.trash`, `backups`, `derived`, `incoming`, `logs`, `manifests`, `outputs`, `quarantine`, `raw`, `work`.

| Measurement | Value |
| --- | --- |
| Volume size | 40.0 GiB |
| Free space | 39.92 GiB |
| Application `used_bytes` | 153,369 (the verified backup plus manifest) |
| Quota | 30 GiB |
| Reserve | 10 GiB |
| Per-product limit | 3 GiB |
| Processing workspace cap | 12 GiB |
| Concurrent downloads | 1 |

### 5.2 Enforcement and write path

Allocation evaluates, in order, actual volume free space, application quota, per-product limit, workspace cap, and the free-space reserve. Failures raise typed, safe storage errors. A synthetic 31 GiB allocation was rejected with `QuotaExceededError`; no file was written.

Downloads use a bounded response stream into `incoming/*.part` with a `*.part.json` sidecar. Publication requires the declared size and SHA-256 to match, then an atomic `os.link` finalization that never overwrites an existing target, followed by a manifest write. The database stores a locator, verified size, SHA-256, storage status, and timestamps — not raster binaries. No existing file is deleted to make room. Retention moves candidates to `.trash`; deletion happens only through an explicit purge call.

The storage subsystem remains single-process per root. Quota checks and finalization are guarded within that process, not cross-process reservations; the OS lock is what makes that safe.

---

## 6. Lock lifecycle verification

An isolated verification used a temporary database (migrated with `alembic upgrade head`), a temporary storage root, `RESQNET_ENV=test`, and a `TestClient` lifespan. Results:

| Step | Result |
| --- | --- |
| Health endpoint while running | HTTP 200 at `/api/v1/health` |
| Lock held during startup | `held == True` |
| Snapshot while held | payload valid, PID equals the current process, holder alive |
| Second handle acquire while held | refused with `StorageConfigurationError` |
| Lock file after shutdown | still exists, payload valid, PID matches, `acquired_at` present |
| Re-acquire after release | succeeded |
| Temporary directory cleanup | succeeded |

On the real root, `.instance.lock` contains a valid payload for PID 13660, which is not alive (`holder_alive == False`). The OS lock is free. The file was deliberately **not** deleted, demonstrating stale-file detection without touching a live owner's lock. The older payload has no `acquired_at`; it is still parsed as valid because its PID field is valid.

---

## 7. Updated Phase 2B blocker matrix

Classification rules: **Resolved** = the blocker's required resolution is implemented and verified; **Partially resolved** = material implementation exists but a required element is missing; **Requires operator authorization** = code cannot proceed without a decision, credential, or approval; **Still blocked** = required capability is absent.

| ID | Blocker | Status | Evidence and remaining gap |
| --- | --- | --- | --- |
| B-01 | No CDSE account/OAuth client; live discovery unverified | Requires operator authorization | Provider default remains `disabled`; no credentials exist; no live request was made. Operator must provision `client_credentials` and authorize one bounded discovery. |
| B-02 | Download authorization path unresolved | Requires operator authorization | No transport is injected; the download route fails closed with `download_unavailable`. Operator must choose S3-compatible access (recommended) or approve a verified OData mechanism. |
| B-03 | No storage authorization or capacity | Partially resolved | Absolute external root, quota, reserve, per-product/workspace limits, retention values, and free-space checks are implemented and verified. Quota (30 GiB) plus reserve (10 GiB) equals the 40 GiB volume, leaving no headroom; operator must size the quota/reserve or expand the volume. |
| B-04 | No download subsystem | Partially resolved | Transport protocol, bounded streaming, partial sidecars, checksum verification, atomic no-overwrite finalize, manifests, download state, and recovery exist. No network transport is implemented, so no real download is possible. |
| B-05 | No raster processor or raster dependencies | Still blocked | No GDAL/rasterio/numpy/scipy were installed and no processor exists; `run_job` returns `blocked` with `processor_unavailable`. |
| B-06 | Execution is synchronous inside the HTTP request | Still blocked | `run_job` still transitions state and calls the engine inline; no worker, queue, or lease model exists. |
| B-07 | No retry, resume, checksum, or atomicity | Partially resolved | SHA-256, size verification, atomic finalization, stale-attempt recovery, quarantine, and retryable rows exist. There is no byte-range resume and no automatic bounded retry/backoff; retries restart from the beginning. |
| B-08 | No quota enforcement or cleanup policy | Partially resolved | Quota and reserve enforcement plus explicit retention planning, trash moves, and purge are implemented and tested. There is no scheduler or API/CLI entry point that invokes retention periodically, so cleanup is not operational yet. |
| B-09 | Provenance incomplete for reproducible output | Partially resolved | Storage provenance now records locator, verified size, SHA-256, status, and download/verification timestamps. Full processing, ancillary-data, and algorithm-run provenance remains absent because no processor exists. |
| B-10 | STAC assets/links discarded; ID-to-locator unverified | Still blocked | `_parse_feature` still keeps selected properties only and discards assets/links. `storage_locator` is populated only after a file is stored; no provider ID-to-download locator mapping is defined or tested. |
| B-11 | Discovery is bbox-only; pagination not followed | Still blocked | Only one result page is read; `truncated` is surfaced but additional pages are not fetched and coverage fraction is not computed. |
| B-12 | Geometry edge cases not detected | Still blocked | Basic range, closure, distinct-point, and area checks exist, but `geometry.py` still documents that self-intersection and antimeridian crossing are not detected. |
| B-13 | No validation dataset or accuracy protocol | Still blocked | No reference labels, metrics, calibrated thresholds, or confidence rule exist; confidence remains `unassessed`. |
| B-14 | One backend test is time-dependent and fails | Resolved | Fixtures are now relative to the controlled clock; 52 ingestion tests pass repeatedly and a guard test proves date independence. Production behavior was not weakened. |
| B-15 | Downloaded archives not treated as untrusted | Still blocked | Size caps, checksums, quarantine, and no-overwrite finalization exist, but there is no extraction path, path-traversal prevention, symlink policy, or malware scan because archives are not processed. |
| B-16 | CDSE terms, quotas, attribution, redistribution not accepted | Requires operator authorization | Documentation records attribution/license intent, but no operator acceptance or quota budget exists. |
| B-17 | No worker operations model | Still blocked | No heartbeat, lease, metrics, stale-job recovery runbook, or worker lifecycle exists. |
| B-18 | SQLite may not support a background worker | Still blocked | No worker exists. SQLite pragmas and the single-process storage lock are hardened, but worker concurrency on SQLite is unproven. |
| B-19 | Ancillary data not selected | Still blocked | No DEM, permanent-water mask, or precise-orbit source is approved or configured. |
| B-20 | No download/progress/result UI or API extension | Partially resolved | Storage status, per-product status, and a download route exist and fail closed; no UI shows download progress or processing results, and no result-processing API exists. |

Summary: 1 Resolved (B-14), 6 Partially resolved (B-03, B-04, B-07, B-08, B-09, B-20), 10 Still blocked (B-05, B-06, B-10, B-11, B-12, B-13, B-15, B-17, B-18, B-19), and 3 Require operator authorization (B-01, B-02, B-16).

Phase 2B acquisition/production remains unauthorized. Storage readiness improved substantially, but live acquisition cannot start without B-01, B-02, B-03 capacity approval, and B-16.

---

## 8. Exact test counts

All tests used isolated temporary databases and directories. No test targeted `F:\RESQNET-DATA` as a writable test root, and none used the active database as a test database.

| Suite | Command | Result |
| --- | --- | --- |
| Full backend suite | `.\.venv\Scripts\python -m pytest backend\tests` | **307 passed, 3 skipped** in 134.83 s |
| GDACS/ingestion focused | `pytest backend/tests/test_ingestion_service_phase1b.py backend/tests/test_ingestion_providers_phase1b.py -q` | **52 passed** (three final-state runs; also 5 earlier runs of the 20-test freshness selection) |
| Satellite foundation | `pytest backend/tests/test_satellite_foundation.py -q` | **16 passed** |
| Phase 3 storage | `pytest backend/tests/test_phase3_storage.py -q` | **42 passed** |
| Config, lock, and DB guard | `pytest backend/tests/test_storage_env_and_lock.py backend/tests/test_db_target_guard.py -q` | **28 passed** (12 + 16) |
| Main website tests | `npm test -- --run` in `apps/main-web` | **235 passed, 0 failed** (2.40 s) |
| Main website typecheck | `npx tsc --noEmit` | passed |
| Rescue dashboard typecheck | `npx tsc --noEmit` | passed |
| Rescue dashboard tests | no `test` script in `package.json` | **NOT VERIFIED** — no test suite exists |

The full-suite run reports 3 skipped tests that were not investigated in this milestone; they were not skipped by any Phase 3.4 change. The isolated startup/lock verification was an ad hoc script, not part of the pytest count, and completed all assertions successfully.

---

## 9. Remaining limitations

1. No CDSE credentials, OAuth client, or download transport. The download route is present but always returns `download_unavailable`.
2. No live catalog discovery has been performed. Catalog behavior remains verified only with mocked responses.
3. No raster processor, no raster dependencies, and no DEM/permanent-water datasets. No flood extent or accuracy claim can be made.
4. Execution remains synchronous and in-request. There is no worker, queue, lease, heartbeat, or stale-job recovery.
5. No byte-range resume and no automatic retry with backoff; interrupted retries restart from zero.
6. `F:` quota plus reserve consumes the whole volume (30 GiB + 10 GiB = 40 GiB). The quota is logical and the volume shares a physical disk; it is not independent backup capacity. Full-quota usage would leave exactly the reserve and no additional headroom.
7. Retention is implemented but not scheduled or exposed; an operator or future milestone must invoke it.
8. Exactly one backend process per storage root is supported. A second process fails closed at startup.
9. Stale lock files are intentionally retained. Operators must interpret them using `inspect()`; deleting a lock file is never automatic.
10. Downloaded archives are not extracted, scanned, or processed, so archive traversal and malware handling are not exercised.
11. Geometry validation still omits self-intersection and antimeridian checks; discovery remains one page and bbox-only.
12. The main website has no satellite storage, download progress, or analysis UI.
13. The rescue dashboard has no automated tests; only its typecheck was verified.
14. The active database is SQLite. Worker concurrency on SQLite is unproven.
15. The 3 skipped backend tests and the reason for each skip were not re-audited in this milestone.

---

## 10. Recommended next milestone and operator decisions

### 10.1 Operator decisions required before Phase 2B

1. Provision a CDSE account and a Sentinel Hub OAuth client using `client_credentials`; authorize one bounded catalog discovery.
2. Choose the download mechanism: S3-compatible access (recommended) or an approved, verified OData flow with its own credentials.
3. Approve storage sizing: either reduce the 30 GiB quota to leave volume headroom or expand `F:`. Confirm retention windows and who invokes retention.
4. Approve the worker/execution model, concurrency, memory/CPU limits, and whether PostgreSQL will be used for worker coordination.
5. Approve raster dependencies and a bounded processor scope for one non-sensitive AOI and one baseline/event pair.
6. Approve ancillary datasets (DEM, permanent-water mask, precise orbit), including versions, licenses, and storage.
7. Approve the validation dataset, metrics, threshold, and confidence rule.
8. Record acceptance of CDSE terms, attribution, quota budget, and redistribution constraints.
9. Confirm whether the Low-severity B-20 UI/API work is in scope after processing is validated.

### 10.2 Recommended next milestone

**Do not start Phase 2B acquisition.** The next authorized milestone should be a narrowly scoped **Phase 3.5 — Download transport and retention operations readiness**, contingent on items 1–3 above:

- Add a disabled-by-default transport adapter behind the existing `DownloadTransport` protocol, with mocked-transport tests only until credentials are authorized.
- Choose and implement bounded retry with backoff; decide explicitly whether byte-range resume is in scope.
- Expose retention through an operator-invoked command or scheduled task with dry-run output and audit logging.
- Add an operator runbook for stale locks, partial downloads, quarantine, and backup restore.

Phase 2B raster processing should follow only after the operator decisions in 10.1 and a separate authorization; it requires B-05, B-13, B-17, B-19, and the worker decisions to be resolved first.

---

## Completion statement

Phase 3.4 implementation, documentation, and regression verification are complete. The GDACS freshness failure is fixed without weakening the test or changing production logic. The active database and its verified backup are unchanged. `F:` storage has verified structure, capacity accounting, guarded writes, and a tested single-process lock lifecycle. The Phase 2B blocker matrix is updated with evidence. No satellite imagery was downloaded, no live Copernicus request was made, no raster dependency was installed, no credentials were requested or printed, no SMS or dispatch was triggered, and no Git staging, commit, or push was performed. Work stops here; Phase 2B and Phase 4 were not started.
