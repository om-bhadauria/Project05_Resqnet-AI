# Phase 3.2 — Storage Hardening Report

Date: 2026-11-01
Scope: close the critical storage integrity and recovery findings from `docs/phase-3.1-readiness-audit.md` before any migration is applied or any real satellite download is enabled.

Phase 3.2 changed backend code, backend tests, and documentation only. No schema revision was added, no migration was applied, and no live provider, download, notification, or storage-root operation was enabled.

## 1. Safety constraints observed

- No `alembic upgrade` or `alembic downgrade` was run against the active database or any project database. Alembic was executed only by tests against temporary SQLite files under pytest's `tmp_path`.
- No database backup was created or restored.
- No Copernicus or other satellite provider was called, and no imagery was downloaded.
- No live external integration was enabled.
- No Windows ACL was read, changed, or reset.
- `D:` was not accessed in any way.
- Project code and documentation remain on `E:`; tests used temporary storage roots under `backend/.test-tmp`.
- The production storage root `F:\RESQNET-DATA` was not used by any Phase 3.2 test or command.
- No existing user data, storage file, or database row was deleted or rewritten.

## 2. Findings and fixes

### S-01 — File/database consistency after crashes and partial finalization

**Problem.** A crash after the final file was published but before the database commit left a permanent mismatch: the catalogue row stayed `downloading`/`interrupted` while a valid file existed at the target, and a retry could fail on the existing target. Failures after finalization (for example a manifest write error) could also delete the only recovery metadata. Unverifiable leftovers had no deterministic treatment.

**Fix.**

- Added `StorageReconciliation` and `SatelliteRetrievalService._reconcile_product()` in `backend/app/satellite/retrieval.py`. Reconciliation classifies each file-backed row as `adopted`, `verified`, `quarantined`, `missing`, or `none`.
- A non-stored row whose file exists is adopted only when the expected digest is provable from the product manifest or from a `finalized` partial sidecar, and the actual file size and SHA-256 match. The row becomes `stored` with verified size/checksum/timestamps, progress 100, and cleared error fields.
- A stored row whose file is missing becomes `interrupted` with `storage_missing`; a retry can then run.
- An orphan file whose expected digest cannot be proven is moved to `quarantine` and the row becomes `interrupted` with `storage_reconciliation_quarantined`, so a retry is not blocked. A stored row that fails verification becomes `quarantined`. No file is deleted and no existing target is overwritten.
- Added system audit events (`actor_user_id=None`) for adoption, quarantine, and missing-file transitions.
- `_check_existing()` reconciles immediately on a retry, commits the repaired state, and only reports an integrity conflict when a previously `stored` file failed verification. A non-stored leftover no longer blocks the same request.
- `recover_interrupted_downloads()` now marks stale rows `interrupted` and then runs reconciliation on startup.
- `_fail()` no longer removes recovery sidecars. Checksum/capacity rejections remove their own temporary file and metadata; interruptions and post-finalization failures keep metadata that reconciliation can verify.
- Added `stored_storage_paths(session)` so retention can obtain the locators of active `stored` records.

**Tests.** `test_reconciliation_adopts_verified_orphan_after_crash_before_commit`, `test_reconciliation_adopts_from_finalized_sidecar_without_manifest`, `test_unverifiable_orphan_is_quarantined_and_retry_succeeds`, `test_missing_stored_file_becomes_retryable`, `test_manifest_failure_after_finalization_is_reconciled_without_redownload`.

### S-02 — Database-aware retention

**Problem.** Retention could move or purge a file that an active `stored` record still referenced. It also lacked a hard dry-run default, explicit execution intent, and a durable record of planned versus completed work.

**Fix.** `backend/app/storage/retention.py` was rewritten:

- `RetentionService` now requires a `protected_paths` callable. The constructor rejects a missing or non-callable provider. For satellite retrieval the provider is `stored_storage_paths(session)`.
- `apply()` defaults to `dry_run=True`. Execution requires both `dry_run=False` and `confirm=True`; otherwise it raises `RetentionConfirmationError` (`retention_confirmation_required`).
- Before moving anything, it writes a `planned` cleanup manifest containing policy, candidate count, planned paths, skipped protected paths, and protected-record count. After the moves it rewrites the same manifest with `status=completed`, `moved`, and the final `skipped_protected`.
- The provider is consulted again immediately before each move, so a record that becomes `stored` during the run is still protected.
- `purge_trash()` is also dry-run by default, requires confirmation, skips protected paths and subtrees, removes symlinks without following them, and only touches direct children of `.trash` older than the trash policy.
- Planning now includes `.part` and `.part.json` in `incoming`.

**Tests.** `test_retention_skips_referenced_files_and_writes_audit_manifest`, `test_retention_rechecks_protection_immediately_before_moving`, `test_purge_trash_is_dry_by_default_and_protects_referenced_paths`, `test_retention_uses_database_provider_to_protect_stored_files`.

### S-03 — Partial sidecar naming and recovery metadata

**Problem.** Sidecars written during a transfer used a key-addressed name while recovery scanned by the temporary file name, so interrupted downloads could lose their recovery metadata. A finalized file could also lose its proof of checksum before the database commit.

**Fix.**

- `backend/app/storage/service.py` now writes `<temp>.part.json` beside every managed temporary file before bytes stream. The document records `key`, `partial_name`, `phase=active`, `started_at`, `expected_size`, and `expected_sha256`.
- After verified publication the same sidecar is rewritten with `phase=finalized`, `final_relative_path`, `size_bytes`, `sha256`, and `finalized_at`. It is deliberately retained until the caller commits the stored database state.
- `partial_metadata_path(key, partial_name=...)`, `write_partial_metadata(..., partial_name=...)`, `clear_partial_metadata(key)`, and `scan_partials()` now agree on adjacent naming. `scan_partials()` pairs a sidecar with its temporary file, reports a sidecar without a file as `metadata_orphaned=True`, and reports a missing sidecar as `metadata_present=False`.
- `discard_partial()` accepts either the `.part` file or its `.part.json` sidecar and moves the pair to `.trash/partials/<stamp>/`; nothing is deleted in place.
- Interrupted transport errors retain the incomplete temporary file and sidecar; definite rejections (checksum mismatch, size mismatch, quota, reserve, permission, unsafe path, configuration, integrity) clean them up through `_DISCARD_PARTIAL_CATEGORIES`.
- `recovery_metadata_for(key)` exposes finalized metadata to reconciliation.

**Tests.** `test_interrupted_managed_download_keeps_paired_sidecar`, `test_finalized_sidecar_survives_until_caller_clears_it`, `test_orphaned_sidecar_is_detected_and_safely_discarded`.

### S-08 — SQLite safety

**Problem.** SQLite connections did not enforce foreign keys and had no explicit busy timeout.

**Fix.** `backend/app/core/database.py` registers a per-connection listener for every SQLite URL:

- `PRAGMA foreign_keys=ON`.
- `PRAGMA busy_timeout=5000` by default; `Database(..., sqlite_busy_timeout_ms=...)` accepts a validated non-negative override.

These pragmas affect connection behavior only. They do not rewrite existing rows and were not applied to the active database in this phase. Enabling foreign-key enforcement exposed two test fixtures that inserted an organization, user, and incident in one flush without ORM relationships; `backend/tests/test_public_projection.py` and `backend/tests/test_verification_console.py` now flush the parent explicitly. This is a fixture correction, not a runtime data change.

**Tests.** `test_sqlite_pragmas_enable_foreign_keys_and_busy_timeout`, `test_sqlite_busy_timeout_bounds_write_contention`.

### S-04 / S-05 / S-06 — Single-process mode, capacity races, and target overwrite

**S-04 — single-process enforcement.** Added `backend/app/storage/instance.py` with `StorageInstanceLock`. It opens `<root>/.instance.lock`, writes only PID/acquisition metadata, and takes a non-blocking one-byte OS lock (`msvcrt.locking` on Windows, `fcntl.flock` on POSIX). `backend/app/main.py` acquires it during lifespan before seeding, recovery, or startup writes when storage is enabled and the root exists. A second process raises `StorageConfigurationError` and fails startup closed. The lock is released in the lifespan `finally` block.

**S-05 — capacity race.** `StorageService._guard_finalize_capacity()` re-checks free space against the reserve and application usage against the quota immediately before publication, because both can change while a long transfer streams. This remains a guard, not a cross-process reservation.

**S-06 — target overwrite race.** Non-overwrite publication now uses `_place_without_overwrite()`: `os.link(temp, target)` fails atomically if the target exists (`DuplicateDownloadError`) and otherwise links the verified file into place before removing the temporary name. A target created during the transfer can never be overwritten. Manifests and explicitly overwritten files still use `os.replace`.

**Tests.** `test_storage_instance_lock_is_exclusive`, `test_finalize_rechecks_capacity_after_streaming`, `test_target_created_during_stream_is_never_overwritten`, `test_placement_failure_cleans_temp_file_and_sidecar`, plus the existing overwrite, checksum, quota, reserve, and product-limit tests.

## 3. Files changed

Backend application:

- `backend/app/storage/service.py` — sidecar lifecycle, finalized metadata, recovery scanning/discard, finalization capacity guard, exclusive placement, partial cleanup classification.
- `backend/app/storage/retention.py` — rewritten database-aware retention, dry-run/confirm, plan/completion manifests, protected purge.
- `backend/app/storage/instance.py` — new single-process OS lock.
- `backend/app/storage/downloads.py` — partial metadata presence/orphan flags.
- `backend/app/storage/__init__.py` — exports for retention confirmation, instance lock, and purge result.
- `backend/app/storage/errors.py` — `RetentionConfirmationError` category used by the new gate.
- `backend/app/satellite/retrieval.py` — reconciliation, adoption/quarantine/missing handling, startup reconciliation, system audit, sidecar pass-through, stored-path provider.
- `backend/app/core/database.py` — SQLite foreign-key and busy-timeout pragmas.
- `backend/app/main.py` — lifespan instance lock.

Backend tests:

- `backend/tests/conftest.py` — test storage roots now live beside the temporary test database, never on the production storage drive.
- `backend/tests/test_phase3_storage.py` — extended from the Phase 3 suite to 42 tests covering S-01, S-02, S-03, S-04/S-05/S-06, and S-08.
- `backend/tests/test_public_projection.py`, `backend/tests/test_verification_console.py` — explicit parent flush under enforced foreign keys.

Documentation:

- `docs/architecture.md` — finalization/link semantics, sidecar and reconciliation lifecycle, single-process lock, database-aware retention, SQLite pragmas.
- `docs/security.md` — integrity, recovery, concurrency, retention, and database-safety controls.
- `docs/phase-3.2-storage-hardening-report.md` — this report.

## 4. Validation commands and exact results

All commands were run from `E:\project\RESQNET-AI` with the repository virtual environment.

### 4.1 Focused storage tests

```
.venv/Scripts/python.exe -m pytest backend/tests/test_phase3_storage.py -q
```

Result: **42 passed in 10.24s**.

This includes recovery, retention, checksum, failure injection, foreign-key, busy-timeout, instance-lock, and migration tests. All storage roots were temporary directories.

### 4.2 Database-relevant tests

```
.venv/Scripts/python.exe -m pytest backend/tests/test_transaction_reliability.py backend/tests/test_satellite_foundation.py -q
```

Result: **22 passed in 7.63s**.

SQLite pragma and contention coverage is also in `test_phase3_storage.py` (section 4.1).

### 4.3 Full backend suite

```
.venv/Scripts/python.exe -m pytest backend/tests -q
```

Result: **1 failed, 277 passed, 3 skipped in 83.52s**.

The single failure is unrelated to Phase 3.2 and was already present in the Phase 3.1 baseline:

- `backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` expects `freshness == "current"`, but the GDACS fixture hardcodes `datemodified` as 2026-10-30 while `EVENT_STALE_AFTER_MINUTES` is 360. On 2026-11-01 the fixture is stale. It is a time-dependent test fixture issue, not a storage regression. It was not changed in this phase.

Two initial full-suite runs also exposed six fixture failures caused by the newly enforced foreign keys. After adding explicit parent flushes, `test_public_projection.py` and `test_verification_console.py` pass (11 passed).

### 4.4 Migration chain, without touching the active database

```
cd backend
../.venv/Scripts/python.exe -m alembic heads
../.venv/Scripts/python.exe -m alembic history
```

Result: head is `20261101_0006`; the chain is:

```
<base> -> 20261027_0001 -> 20261030_0002 -> 20261030_0003
       -> 20261030_0004 -> 20261101_0005 -> 20261101_0006 (head)
```

The two migration tests inside `test_phase3_storage.py` apply the chain only to temporary SQLite files and both pass:

- `test_migration_chain_adds_storage_columns` — upgrades a temporary database to head, verifies revision `20261101_0006` and the storage columns.
- `test_storage_migration_preserves_existing_catalogue_rows` — upgrades a temporary database to `20261101_0005`, inserts catalogue rows, upgrades to head, and verifies the rows survive.

No migration was applied to `resqnet-local.db`.

## 5. Active database, `F:`, and `D:` confirmation

The active database `E:\project\RESQNET-AI\resqnet-local.db` was inspected read-only after validation:

- size: 151,552 bytes
- SHA-256: `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999`
- `alembic_version`: `20261027_0001` (unchanged; head is not applied)
- `PRAGMA integrity_check`: `ok`
- `PRAGMA foreign_key_check`: 0 violations
- file mtime: 2026-10-27 (unchanged during this phase)

No command in this phase resolved a path on `F:\RESQNET-DATA`. Tests created storage roots only under `backend/.test-tmp` (and the pytest base temp directory). `D:` was not referenced, listed, read, written, or scanned.

## 6. Is single-process enforcement effective?

Yes, for the supported configuration: **one backend process per storage root on a local filesystem**.

- The lock is an OS-level advisory file lock held for the process lifetime, not an in-memory flag. A second `StorageInstanceLock.acquire()` on the same root fails, and startup aborts before seeding, recovery, or any write.
- The lock is acquired before startup recovery and storage inspection, closing the race where two processes could recover or reconcile concurrently.
- It is released on normal shutdown. A stale lock file left on disk is harmless because the OS releases byte-range locks when the last handle closes; the next process can acquire it.
- Tests verify exclusivity and successful reacquisition after release.

Limitations, stated explicitly:

- This is not a distributed lock. NFS/SMB byte-range semantics, container overlays, and multi-host shared storage were not tested and are not claimed.
- The lock does not make multiple worker processes safe even if they use separate roots; download coordination, rate limiting, and startup recovery remain process-local.
- No multi-worker or multi-host support is claimed in Phase 3.2.

## 7. Remaining risks and boundaries

1. **Capacity is guarded, not reserved.** Free space and quota are re-checked before publication, but an external process can still consume space between the check and the hard link. Disk-full or I/O errors surface as bounded storage errors; they do not overwrite or delete existing products.
2. **Automatic reconciliation is row-driven.** Startup and retry reconciliation examine products that have a recorded `storage_locator`. A final file with no row and no locator is not adopted automatically; it remains available to operator-led retention or manual review. Sidecar/manifest metadata is used only when it can be tied to the product key and expected final path.
3. **Unprovable orphans are quarantined, not adopted.** If neither a manifest nor a finalized sidecar records the expected digest, the file is moved to `quarantine` and the product becomes retryable. This is intentional and safe, but it requires operator review and does not recover bandwidth automatically.
4. **Recovery metadata is local.** A finalized sidecar is trusted only after the actual file is re-hashed and matched. A local attacker who can rewrite both the file and its sidecar is inside the storage trust boundary; file-level integrity against that attacker is not claimed.
5. **Retention is not scheduled.** The database provider exists, but no scheduler, CLI wiring, or automatic retention run was added. Execution remains explicit, dry-run by default, and confirmation-gated.
6. **Purge scope is deliberately narrow.** Trash purge examines direct children of `.trash` by modification time and skips protected paths. Deep per-file purging below a retained directory is not implemented.
7. **SQLite remains a single-writer database.** Foreign keys and a 5-second busy timeout improve correctness and short contention behavior; longer write contention still fails rather than queueing indefinitely. WAL mode and connection-pool tuning were not changed.
8. **The known freshness test failure remains.** It is time-dependent fixture drift, listed separately above, and is not fixed in Phase 3.2.
9. **No live download or processing.** The transport is still unconfigured, downloads still fail closed with `download_unavailable`, and no raster processor exists.

## 8. Next step

Phase 3.2 code, tests, and documentation are complete. No migration has been applied and Phase 3.3 has not started. Awaiting explicit approval before applying the storage migration or enabling any later-phase provider or download capability.
