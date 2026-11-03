# Phase 3.5 — Storage Capacity and Lock Recovery Hardening

Date: 2026-11-01
Scope: storage capacity correctness, stale-lock recovery, a minimal rescue-dashboard test foundation, and an updated Phase 2B blocker matrix.
Status: implementation and automated verification complete. No live satellite acquisition, no raster dependency, no provider credential, and no Git history change was made.

Authoritative environment:

- Primary workspace: `E:\project\RESQNET-AI`
- External storage root: `F:\RESQNET-DATA`
- Secondary project copy: `D:\project\RESQNET-AI` (untouched)
- Active database: `E:\project\RESQNET-AI\resqnet-local.db`, revision `20261101_0006`
- Backend runtime: `E:\project\RESQNET-AI\.venv\Scripts\python.exe` (Python 3.14.7)

---

## 1. Actual storage capacity and usage

Capacity was measured programmatically with `shutil.disk_usage` and recursive file sizes. No previously reported number was trusted.

| Measurement | Bytes | Human-readable |
| --- | ---: | --- |
| Volume total | 42,949,668,864 | 40.0 GiB (4,096 bytes below 40 GiB) |
| Actual free space | 42,860,634,112 | 39.9171 GiB |
| Volume used (all files) | 89,034,752 | 84.91 MiB |
| Existing RESQNET data under the root | 153,404 | 149.81 KiB |
| Backup directory | 153,369 (2 files) | 149.77 KiB |
| `.trash` | 0 | 0 |
| `incoming`, `raw`, `work`, `derived`, `outputs`, `manifests`, `logs`, `quarantine` | 0 each | 0 |

The only files under the storage root at measurement time were:

- `.instance.lock` — 35 bytes
- `backups/resqnet-local-20261101T135124Z-rev-20261027_0001.db` — 151,552 bytes
- `backups/...db.manifest.json` — 1,817 bytes

The volume is therefore effectively empty for satellite products, and the existing backup was preserved unchanged.

## 2. Final quota and reserve

The previous setting was a 30 GiB logical quota plus a 10 GiB reserve:

```
30 GiB + 10 GiB = 42,949,672,960 bytes
volume total    = 42,949,668,864 bytes
difference      =          4,096 bytes over capacity
```

That allocation could never fit the volume, regardless of current free space. The implemented setting is:

```
quota  = 20 GiB = 21,474,836,480 bytes
reserve = 10 GiB = 10,737,418,240 bytes
sum     =        32,212,254,720 bytes
headroom =       10,737,414,144 bytes (10 GiB minus 4,096 bytes)
```

Rationale:

- It preserves the operator's 10 GiB reserve, which is the safety margin for the volume, not the application.
- It leaves roughly 10 GiB of headroom for the operating system, metadata, and normal volume growth outside the quota.
- It remains well above the 3 GiB per-product cap and 12 GiB workspace cap, so a single authorized product and its working files can still fit.
- It is a bounded pilot value, not a claim that 20 GiB is sufficient for production acquisition.

Defaults were changed in `backend/app/core/config.py` to `20` GiB and `10` GiB. Both remain configurable through `RESQNET_STORAGE_QUOTA_GIB` and `RESQNET_STORAGE_RESERVE_GIB`.

## 3. Storage safety verification

The new capacity rule is enforced at four boundaries:

1. **Configuration validation** — `StorageConfig.validate_capacity(volume_total_bytes)` rejects a non-positive volume total and rejects `quota + reserve > volume total`. The error names the quota, reserve, sum, actual volume bytes, and the setting to lower, and states that no existing file was changed.
2. **Service validation** — `StorageService.validate()` reads the actual volume total and fails with `StorageConfigurationError` before any write.
3. **Layout creation** — `StorageService.ensure_layout()` checks the parent volume total before creating the root or any directory, so an unsafe configuration cannot create a partial layout.
4. **Status reporting** — `StorageService.snapshot()` reports `ready: false` and a bounded `configuration_error` instead of claiming readiness when the split is unsafe.

Startup in `backend/app/main.py` validates capacity when the configured root already exists, before the lifespan takes the instance lock. A missing root is still tolerated so catalogue-only operation can boot without storage; an existing but unsafe root fails closed.

Safety properties verified:

| Property | Result |
| --- | --- |
| 20 GiB + 10 GiB accepted on the measured F: volume | PASS |
| 30 GiB + 10 GiB rejected with an insufficient-capacity error | PASS |
| Zero/negative/non-integer volume total rejected | PASS |
| Service refuses quota above the volume and reports not ready | PASS |
| Unsafe configuration cannot create the layout | PASS (checked before `mkdir`) |
| Existing files are never deleted or moved to make room | PASS (no deletion path added) |
| Values remain environment-configurable | PASS (`test_storage_quota_and_reserve_are_configurable`) |
| Current quota/reserve/retention values unchanged in kind | PASS (only defaults and capacity validation changed) |

Documentation was updated in `docs/local-development.md`, `backend/.env.example`, and `docs/api-contracts.md` to state the 20 GiB default, the capacity rule, the failure behavior, and the approximately 10 GiB headroom.

## 4. Lock recovery implementation and test evidence

The lock file is `<root>/.instance.lock`. It is never deleted automatically. Byte zero carries the operating-system byte-range lock; the JSON payload begins at byte one so diagnostics can read it while the lock is held. Legacy payloads at byte zero are still readable.

Payload format v2:

```json
{
  "lock_format": 2,
  "pid": 12345,
  "acquired_at": "2026-11-01T12:00:00+00:00",
  "process_start_token": "134380181178459429"
}
```

Acquisition sequence:

1. Open or create the file with `O_CREAT | O_RDWR`.
2. Take a non-blocking exclusive OS lock on byte zero.
3. Only after holding the OS lock, read the previous payload through the same handle.
4. Verify the previous recorded owner.
5. If recovery is allowed, write the new payload at byte one, truncate, and `fsync`.
6. On any failure, unlock and close; no invalid ownership is retained.

Recovery policy is deliberately strict:

| Previous owner state | Decision |
| --- | --- |
| No payload, malformed payload, or no valid PID | Recover under the OS lock |
| Valid PID verified not running | Recover; return `recovered=True` |
| Same PID re-acquiring after graceful release, identity verified | Recover without treating it as foreign |
| Live PID with a matching start token | Refuse; the live process still owns the root |
| Live PID with a different start token | Refuse; PID reuse detected |
| Live PID with no recorded or readable token | Refuse; ownership is ambiguous |
| Another process holds the OS byte lock | Refuse; acquisition fails before any payload write |

The current F: lock is the legacy 35-byte payload `{"pid": 13660, "acquired_at": null}`. Read-only inspection reports `payload_valid=True`, `holder_alive=False`, `owner_verified=False`, `pid_reused=False`, `process_start_token=None`. PID 13660 is dead, so the next authorized startup would recover it under the OS lock. The file was not deleted, rewritten, or acquired in this phase.

Test evidence (`backend/tests/test_storage_env_and_lock.py`, 18 tests, all passing):

- `test_missing_lock_file_is_reported_without_creating_it`
- `test_acquire_records_pid_and_time_and_release_keeps_the_file`
- `test_stale_lock_from_a_dead_process_is_detected_not_deleted`
- `test_malformed_lock_payload_is_reported_without_failing`
- `test_live_holder_blocks_a_second_acquire_without_deleting_the_file`
- `test_process_liveness_probe_does_not_signal_the_process`
- `test_live_pid_reuse_is_detected_and_refused`
- `test_live_pid_without_start_identity_is_ambiguous_and_refused`
- `test_graceful_release_allows_same_process_reacquisition`
- `test_concurrent_acquisition_attempts_have_exactly_one_winner`
- `test_recovery_after_simulated_process_failure`
- Plus the seven configuration/alias tests in the same file.

The concurrency test starts two subprocesses against one temporary root; exactly one acquires and the other is blocked. The process-failure test has a worker acquire the lock and then call `os._exit(7)`; the parent verifies the recorded owner is dead, recovers the lock, and verifies ownership. All processes and storage roots were temporary test artifacts.

## 5. PID ownership and race safeguards

- **No timestamp-based stealing.** `acquired_at` is diagnostic only and is never used to decide ownership.
- **OS lock is authoritative.** A second process cannot enter the verification path while the first holds byte zero.
- **Process identity, not just PID.** Windows uses `GetProcessTimes` creation `FILETIME` in 100-nanosecond units; POSIX uses field 22 of `/proc/<pid>/stat`. A reused PID has a different token.
- **No signalling.** Windows liveness uses `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` and `GetExitCodeProcess`, never `os.kill`.
- **Fail closed on ambiguity.** Missing tokens, unreadable identities, and live holders are refused with a clear error rather than overwritten.
- **No deletion.** Recovery rewrites the payload under the lock; the file and its diagnostic history remain.
- **No startup residue.** If acquisition fails, the handle is unlocked and closed. A partial payload can only be reported as malformed and is recovered only after the OS lock is free.
- **Graceful shutdown.** The FastAPI lifespan releases the OS lock and closes the handle; the file remains with the last owner's payload.

Residual limitation: a process that is alive but permanently unqueryable (for example, a different user with restricted access) is treated as ambiguous and requires operator verification. This is intentional.

## 6. Rescue Dashboard test coverage assessment

The dashboard is a Vite + React + TypeScript application. Before this phase it had `typecheck` and `build` scripts but **no test framework**, no Vitest/Jest, no jsdom, and no Testing Library. There were no tests outside `scripts/`.

The smallest safe foundation was added without new npm dependencies:

- `src/rescueState.ts` — pure helpers for eligibility (`isRescueEligible`, only `corroborated`/`verified`), record labels, short IDs, and bounded API error text with 401 sign-in guidance.
- `src/rescueState.test.mjs` — seven `node --test` tests importing the `.ts` module directly, using Node 24 native type stripping.
- `package.json` — `"test": "node --test src/rescueState.test.mjs"`.
- `src/App.tsx` — imports the helpers instead of defining them locally; no UI behavior was intentionally changed.

Coverage status:

| Critical workflow | Status |
| --- | --- |
| Eligibility guard (unverified reports cannot be dispatched) | PASS at the helper level |
| Record labels and identifiers | PASS at the helper level |
| API failure handling, including 401 guidance and safe fallback | PASS at the helper level |
| Authentication/session flow in components | NOT VERIFIED — no component harness |
| Incident queue loading, filtering, and empty/error states | NOT VERIFIED |
| Task assignment/reassignment | NOT VERIFIED |
| Status transitions and server rejection handling | NOT VERIFIED |
| Organization isolation in the UI | NOT VERIFIED — primarily a server authorization property |
| End-to-end verifier workflow | NOT VERIFIED |

Recommendation: when dependency changes are authorized, add Vitest with jsdom and Testing Library plus a `vite.config` test block, then cover the queue, assignment, status, and authentication components with mocked fetch handlers. This phase intentionally did not install those dependencies or change UI structure.

## 7. Updated Phase 2B blocker matrix

Reassessed against the current implementation as of 2026-11-01.

| ID | Blocker | Classification | Evidence |
| --- | --- | --- | --- |
| B-01 | No CDSE account/OAuth client; live discovery unverified | Requires operator authorization | Provider default remains `disabled`; no credentials exist; no live request was made. |
| B-02 | Download authorization path unresolved | Requires operator authorization | No transport is injected; download returns `503 download_unavailable`. Operator must choose S3-compatible access or approve a verified OData mechanism. |
| B-03 | No storage authorization or capacity | Resolved | External root exists with restricted ACL; 20 GiB quota + 10 GiB reserve now fit the measured 42,949,668,864-byte volume; capacity is validated at config, service, layout, snapshot, and startup boundaries; retention values are configured. This is bounded pilot sizing; expansion remains an operator decision. |
| B-04 | No download subsystem | Partially resolved | Streaming, partial sidecars, SHA-256, size verification, atomic no-overwrite finalize, manifests, state, and recovery exist. No network transport is implemented. |
| B-05 | No raster processor or raster dependencies | Still blocked | No GDAL/rasterio/numpy/scipy installed; `run_job` returns `blocked` with `processor_unavailable`. |
| B-06 | Execution synchronous inside the HTTP request | Still blocked | `run_job` still calls the engine inline; no worker, queue, or lease. |
| B-07 | No retry, resume, checksum, or atomicity | Partially resolved | Checksum, size verification, atomic finalize, stale-attempt recovery, quarantine, and retryable rows exist. No byte-range resume and no automatic bounded retry/backoff; retries restart from the beginning. |
| B-08 | No quota enforcement or cleanup policy | Partially resolved | Quota, reserve, capacity validation, retention planning, trash moves, and purge exist and are tested. No scheduler, API, or CLI invokes retention periodically, so cleanup is not operational. Capacity is now correctly bounded (Phase 3.5). |
| B-09 | Provenance incomplete for reproducible output | Partially resolved | Storage records locator, verified size, SHA-256, status, and download/verification timestamps. Processing, ancillary-data, and algorithm-run provenance remain absent. |
| B-10 | STAC assets/links discarded; ID-to-locator unverified | Still blocked | `_parse_feature` keeps selected properties only. `storage_locator` exists only after storage; no provider ID-to-download locator mapping is defined or tested. |
| B-11 | Discovery bbox-only; pagination not followed | Still blocked | One page is read; truncation is surfaced but later pages and coverage fraction are absent. |
| B-12 | Geometry edge cases not detected | Still blocked | Basic range/closure/area checks exist; self-intersection and antimeridian crossing are not detected. |
| B-13 | No validation dataset or accuracy protocol | Still blocked | No reference labels, metrics, calibrated thresholds, or confidence rule; confidence remains `unassessed`. |
| B-14 | One backend test time-dependent and failing | Resolved | Fixtures are relative to the controlled clock; ingestion tests pass repeatedly and a guard proves date independence. |
| B-15 | Downloaded archives not treated as untrusted | Still blocked | Size caps, checksums, quarantine, and no-overwrite finalization exist, but there is no extraction path, traversal prevention, symlink policy, or malware scan. |
| B-16 | CDSE terms, quotas, attribution, redistribution not accepted | Requires operator authorization | Documentation records intent, but no operator acceptance or quota budget exists. |
| B-17 | No worker operations model | Still blocked | No heartbeat, lease, metrics, stale-job recovery runbook, or worker lifecycle. |
| B-18 | SQLite may not support a background worker | Still blocked | No worker exists; SQLite pragmas and the single-process lock are hardened, but worker concurrency is unproven. |
| B-19 | Ancillary data not selected | Still blocked | No DEM, permanent-water mask, or precise-orbit source is approved or configured. |
| B-20 | No download/progress/result UI or API extension | Partially resolved | Storage status, per-product status, and a fail-closed download route exist; no UI shows download progress or processing results. |

Summary: **2 Resolved** (B-03, B-14), **5 Partially resolved** (B-04, B-07, B-08, B-09, B-20), **10 Still blocked** (B-05, B-06, B-10, B-11, B-12, B-13, B-15, B-17, B-18, B-19), and **3 Require operator authorization** (B-01, B-02, B-16).

Phase 2B acquisition and production processing remain unauthorized. Storage can now be considered capacity-safe for a bounded pilot, but live acquisition still requires B-01, B-02, and B-16 decisions.

## 8. Files modified

Application and tests:

- `backend/app/storage/config.py` — `validate_capacity`.
- `backend/app/storage/service.py` — capacity checks in `validate`, `ensure_layout`, and `snapshot`.
- `backend/app/storage/instance.py` — lock format v2, process-start identity, strict stale recovery.
- `backend/app/main.py` — startup capacity check and stale-recovery logging.
- `backend/app/core/config.py` — 20 GiB quota / 10 GiB reserve defaults.
- `backend/tests/test_phase3_storage.py` — capacity tests and fixture volume-total correction.
- `backend/tests/test_storage_env_and_lock.py` — six new tests (five lock-ownership cases plus configurable quota) for 18 total.

Rescue dashboard:

- `apps/rescue-dashboard/src/rescueState.ts` (new).
- `apps/rescue-dashboard/src/rescueState.test.mjs` (new).
- `apps/rescue-dashboard/src/App.tsx` — imports shared helpers.
- `apps/rescue-dashboard/package.json` — `test` script.
- `apps/rescue-dashboard/dist/` — regenerated by the production build.

Documentation:

- `docs/local-development.md`
- `backend/.env.example`
- `docs/api-contracts.md`
- `docs/phase-3.5-storage-capacity-lock-hardening-report.md` (this report)

No migration was added. The active database, backup files, retained reports, APKs, and the `D:` copy were not modified. No Git staging, commit, or push was performed.

## 9. Full regression results

Commands run from `E:\project\RESQNET-AI`:

| Check | Command | Result |
| --- | --- | --- |
| Focused storage, lock, DB guard | `pytest backend/tests/test_phase3_storage.py backend/tests/test_storage_env_and_lock.py backend/tests/test_db_target_guard.py -q` | **78 passed** (44 + 18 + 16) |
| Full backend | `pytest backend/tests -q` | **315 passed, 3 skipped** in 87.65 s |
| Satellite domain tests | included in `backend/tests` (`test_satellite_foundation.py`, retrieval/storage/API suites) | PASS |
| main-web tests | `npm test` | **235 passed, 0 failed** |
| main-web typecheck | `npm run typecheck` | PASS |
| main-web build | `npm run build` | PASS (existing chunk-size warning only) |
| rescue-dashboard tests | `npm test` | **7 passed, 0 failed** |
| rescue-dashboard typecheck | `npm run typecheck` | PASS |
| rescue-dashboard build | `npm run build` | PASS |

Integrity checks:

- `resqnet-local.db` SHA-256 remains `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`.
- Alembic revision remains `20261101_0006`; `PRAGMA integrity_check` returned `ok`.
- Incident count remains 4.
- F: backup hashes remain `a8b8bae4…44867` (database) and `cd85eaea…06a7e6` (manifest).
- F: usage after regression is unchanged at 153,404 bytes total.
- The legacy F: lock remains 35 bytes with PID 13660, verified dead; it was not touched.

Not run or not verified in this phase:

- No live Copernicus/CDSE request or credential exchange.
- No satellite imagery download.
- No raster processing dependency installed.
- No Flutter test or build was required by this phase's regression list.
- No browser or end-to-end acquisition workflow was exercised, because no transport exists.

## 10. Remaining risks and operator decisions

1. **Single physical device.** `E:` and `F:` are partitions on the same NVMe disk. The reserve cannot protect against device failure; backups remain on the same physical device. Off-device backup remains an operator decision.
2. **Bounded capacity.** 20 GiB quota + 10 GiB reserve consumes 32.2 GiB of a 40 GiB volume, leaving about 10 GiB. This is safe for the current empty pilot volume but not a production sizing commitment. Expanding the quota requires a larger volume, not just a configuration change.
3. **Manual retention.** Nothing invokes retention periodically. Disk usage can grow until an operator runs planning and confirmed purge.
4. **Single-process model.** One backend process per root is enforced. There is no cross-process capacity reservation, worker lease, or queue; B-06, B-17, and B-18 remain blocked.
5. **Ambiguous lock owners.** A live but unverifiable process is refused by design. An operator must verify such a process before any manual lock removal. The current F: lock is stale and needs no manual action; the next authorized startup will recover it.
6. **Legacy lock payload.** Existing files have no `process_start_token`; recovery is allowed only because the recorded PID is verified dead. Future payloads carry the token.
7. **Rescue dashboard component coverage.** Only pure helpers are tested. Authentication, queue, assignment, status, and organization-scoped UI flows need a component test stack and remain NOT VERIFIED.
8. **Phase 2B authorization.** B-01, B-02, and B-16 require explicit operator decisions. B-05, B-10, B-13, B-15, B-19 and the worker blockers require separate implementation authorization and, for raster work, dependency approval.

Phase 3.5 stops here. Phase 2B acquisition and Phase 4 were not started.
