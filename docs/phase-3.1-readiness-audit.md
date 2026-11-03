# Phase 3.1 Readiness Audit: Database Activation and Storage Hardening

- Date: 2026-11-01
- Scope: RESQNET-AI backend, Alembic history, active local database, Phase 3 storage modules, and regression baseline
- Workspace: `E:\project\RESQNET-AI`
- Approved storage: `F:\RESQNET-DATA`
- Drive policy: E: primary; F: approved storage; D: excluded and not accessed
- Mode: audit only. No migration, backup, database write, code change, ACL change, file move/delete, satellite download, Copernicus request, or dependency installation was performed.

## Verdict

The migration chain is linear, additive, and technically safe to apply to the active local database after a verified backup and with the application stopped. The current database is exactly one revision behind the Phase 1B/1C/2A/3 work: `20261027_0001`.

Phase 3 storage is sound for a single-process pilot: capacity gates are ordered, writes are checksum-verified and atomic at the file level, and the download manager is thread-safe. It is not ready for a multi-process deployment or for evidence-grade lifecycle management. The main gaps are the non-atomic boundary between file finalization and database commit, in-process-only concurrency control, retention that is unaware of database references, and a partial-download sidecar naming defect.

Readiness by activity:

| Activity | Readiness | Condition |
|---|---|---|
| Backup active DB | Ready | Create a new verified backup on E: or F:; never overwrite |
| Apply migrations 0002-0006 | Conditionally ready | Stop the app, use an absolute DB URL, run one migration process, verify immediately |
| Run Phase 3 storage in single-process local demo | Ready | Keep one application process; no real transport is configured |
| Run Phase 3 storage in multi-worker/production | Not ready | Cross-process lease and reconciliation are missing |
| Use retention for stored products | Not ready | No database awareness; unsafe default execution |
| Restore after failure | Ready in principle | Restore from backup, not from Alembic downgrade; rehearsal still required |

---

## 1. Database revision and migration chain

### 1.1 Active database identity

| Property | Observed value |
|---|---|
| Path | `E:\project\RESQNET-AI\resqnet-local.db` |
| Database type | SQLite 3 (library 3.50.4) |
| File size | 151,552 bytes |
| File modification time | 2026-10-27 23:28 local |
| SHA-256 | `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999` |
| Journal mode | `delete` (rollback journal, not WAL) |
| Page size | 4096 |
| Page count | 37 |
| Freelist pages | 0 |
| `PRAGMA integrity_check` | `ok` |
| `PRAGMA quick_check` | `ok` |
| `PRAGMA foreign_key_check` | empty |
| Alembic revision | `20261027_0001` |
| Table count | 8 (7 application tables plus `alembic_version`) |

No `-wal`, `-shm`, or `-journal` sidecar exists. The database has not been modified since the initial Phase 2 schema was created.

Existing row counts:

| Table | Rows |
|---|---:|
| `organizations` | 1 |
| `users` | 3 |
| `incidents` | 4 |
| `rescue_teams` | 3 |
| `rescue_tasks` | 0 |
| `rescue_task_assignments` | 0 |
| `audit_events` | 0 |

### 1.2 Configuration path and a critical working-directory hazard

- `backend/alembic.ini` declares `script_location = %(here)s/migrations` and a placeholder `sqlalchemy.url = sqlite:///./resqnet-local.db`.
- `backend/migrations/env.py` ignores the ini URL in practice: it calls `Settings.from_environment()` and overwrites `sqlalchemy.url`.
- Neither the repository root `.env` nor `backend/.env` exists. In development, the settings default is `sqlite:///./resqnet-local.db`.
- Therefore the effective database path is the **current working directory** plus `resqnet-local.db`.
- Running Alembic from `E:\project\RESQNET-AI` targets the active database. Running it from `E:\project\RESQNET-AI\backend` would create and migrate a different, empty `backend\resqnet-local.db` and report success while the active database remains at `20261027_0001`.
- Required mitigation: set `RESQNET_DATABASE_URL` to the absolute active path for every migration and inspection command, or run strictly from the repository root and verify `alembic current` before upgrading.

`env.py` also uses `NullPool`, a single connection, and a transaction around `run_migrations()`. SQLite supports transactional DDL, so a failed revision should roll back its DDL and leave the revision unchanged. This is a reasonable expectation, not a substitute for a backup.

### 1.3 Migration chain

`alembic history` and `alembic heads` were read without connecting to the active database. The chain has one head and no branches:

```
<base>
  -> 20261027_0001  Create Phase 2 persistent workflow tables
  -> 20261030_0002  Add hazard-neutral source registry, event, and provenance tables
  -> 20261030_0003  Add provider ingestion health counters and curated provenance attributes
  -> 20261030_0004  Add the manual live-refresh job table
  -> 20261101_0005  Add Phase 2A satellite intelligence metadata tables
  -> 20261101_0006  Add Phase 3 satellite storage metadata  (head)
```

The active database is at `20261027_0001`, so five revisions are pending: `0002`, `0003`, `0004`, `0005`, and `0006`.

### 1.4 Schema and model compatibility

Every application table currently present matches the SQLAlchemy models exactly: no missing columns, no extra columns, and no type drift was found in the read-only comparison.

Ten model tables are absent and are introduced by the pending migrations:

| Absent table | Introduced by |
|---|---|
| `data_sources` | `20261030_0002` |
| `disaster_events` | `20261030_0002` |
| `event_source_records` | `20261030_0002` |
| `refresh_jobs` | `20261030_0004` |
| `satellite_aois` | `20261101_0005` |
| `satellite_products` | `20261101_0005` |
| `satellite_acquisitions` | `20261101_0005` |
| `satellite_processing_jobs` | `20261101_0005` |
| `satellite_analysis_results` | `20261101_0005` |
| `satellite_flood_extents` | `20261101_0005` |

Expected state after `upgrade head`: 18 tables (17 application tables plus `alembic_version`) at revision `20261101_0006`.

### 1.5 Connection behavior relevant to activation

`backend/app/core/database.py` creates SQLite engines with only `check_same_thread=False`. It does not set `PRAGMA busy_timeout`, `PRAGMA journal_mode=WAL`, or `PRAGMA foreign_keys=ON`.

Consequences:

- Declared foreign keys in migrations `0002` and `0005` are not enforced at runtime by default. Referential integrity depends on application code.
- Concurrent writers can receive `database is locked`. Python's SQLite driver has a default busy timeout, but it is not explicit or tuned.
- The local demo currently runs as a single process, which keeps the practical risk low.

---

## 2. Pending migrations

All five pending upgrades are additive DDL. None reads or rewrites existing business rows, performs a network call, touches the filesystem, downloads imagery, or contacts a provider.

| Revision | DDL applied | Existing data effect | External side effect | Risk |
|---|---|---|---|---|
| `20261030_0002` | Creates `data_sources`, `disaster_events`, `event_source_records`; 5 indexes | None; new empty tables | None | Low |
| `20261030_0003` | Adds 2 nullable timestamps and 5 nullable counters to `data_sources`; 1 nullable JSON column to `event_source_records` | None; existing rows receive `NULL` | None | Low |
| `20261030_0004` | Creates `refresh_jobs`; unique constraint on `active_key`; 2 indexes | None; new empty table | None | Low |
| `20261101_0005` | Creates 6 satellite tables; FKs; unique constraints; 9 indexes | None; new empty tables | None | Low |
| `20261101_0006` | Adds 10 storage columns to `satellite_products`; index on `storage_status` | Existing satellite rows keep catalog data and receive `storage_status='not_stored'`, `download_progress_percent=0`; new columns otherwise `NULL` | None | Low |

Notes:

- `0006` uses constant server defaults (`not_stored`, `0`) and nullable columns for all other values. It does not invent a locator, size, checksum, or verification timestamp.
- On the active database, `satellite_products` does not exist yet. `0005` creates it empty and `0006` alters it, so no local satellite row exists to backfill. The preservation behavior was separately tested against a temporary database created at `20261101_0005` with a pre-existing product row; the row survived with the expected defaults.
- No migration performs a table rebuild on upgrade. The only SQLite rebuild path is in the `0003` downgrade, which uses `batch_alter_table`.
- Pending migrations do not depend on the new storage code being enabled. Backend startup tolerates a database below `0004` or `0006` and logs a warning instead of failing to boot.

---

## 3. Backup and restore strategy

No backup was created during this audit. The following is the required procedure for the authorized migration window.

### 3.1 Why an SQLite-aware backup is required

The database is SQLite in `journal_mode=delete`. A raw copy taken while a writer is active can capture a torn state. Use the SQLite online backup API, which produces a consistent snapshot even if a reader or writer is present:

```python
import sqlite3

source = sqlite3.connect(
    "file:E:/project/RESQNET-AI/resqnet-local.db?mode=ro", uri=True
)
destination = sqlite3.connect("file:F:/RESQNET-DATA/backups/<new-name>.db?mode=rwc", uri=True)
source.backup(destination)
destination.close()
source.close()
```

`VACUUM INTO '<new-path>'` is an acceptable alternative: it is consistent and refuses to overwrite an existing output file. The backup API is preferred because it does not require a full vacuum and can run against a live read connection.

A cold filesystem copy is acceptable only after the backend has stopped and no SQLite connection remains.

### 3.2 Destination and naming

- Allowed destinations: E: or F:. D: is prohibited.
- Recommended: `F:\RESQNET-DATA\backups\resqnet-local-<UTC timestamp>-rev-20261027_0001.db`.
- `F:\RESQNET-DATA\backups` currently exists and is empty.
- Create the target with exclusive semantics (`O_CREAT | O_EXCL` or an explicit pre-existence check). Abort if the path already exists; never overwrite a backup.
- Backups are inside a quota-counted directory (`backups` is in `QUOTA_DIRECTORIES`). The current 151 KiB database is negligible against the 30 GiB quota, but the accounting effect should be understood.
- A second copy on E: is useful against logical mistakes, not disk failure: E: and F: were previously verified as partitions of the same physical NVMe device. Neither copy protects against device loss.

### 3.3 Verification checklist

Open the backup read-only and verify all of the following before any migration:

1. `PRAGMA integrity_check` returns `ok`.
2. `PRAGMA quick_check` returns `ok`.
3. `PRAGMA foreign_key_check` returns no rows.
4. `SELECT version_num FROM alembic_version` returns `20261027_0001`.
5. Table count is 8, including `alembic_version`.
6. Row counts match the source: organizations 1, users 3, incidents 4, rescue_teams 3, rescue_tasks 0, rescue_task_assignments 0, audit_events 0.
7. SHA-256 of the backup file is recorded alongside the verification output.
8. The backup file size is non-zero and the backup connection closed without error.

Do not run `alembic upgrade` against the backup as a verification step.

### 3.4 Restore procedure if migration or smoke testing fails

1. Stop the backend and confirm no process holds the database file.
2. Verify the chosen backup again using the checklist above.
3. Preserve the failed database: copy or rename it to a new, timestamped name. Never delete it.
4. Copy the verified backup to a temporary file in the **same directory** as the active database on E: so the final replacement is same-volume.
5. Replace the active file atomically with `os.replace` after closing all connections.
6. Re-run integrity, revision, table-count, and row-count checks.
7. Restart the backend and repeat the smoke tests.
8. Record the failure symptom and the restored revision.

Do not use `alembic downgrade` as the rollback mechanism. The downgrade paths are destructive (Section 4), and `0003` uses a SQLite table rebuild.

---

## 4. Destructive migration assessment

### 4.1 Upgrades

- Every pending upgrade is additive. There is no `DROP TABLE`, no `DROP COLUMN`, no type change, and no rewrite of existing business rows.
- `0003` adds nullable columns only. "Never attempted" remains distinct from a real zero.
- `0006` adds a `NOT NULL` column with a constant server default and another `NOT NULL` column with default `0`. SQLite supports this without rewriting existing rows.
- No upgrade contains a data backfill that could fabricate a file path, checksum, download time, or verification time.
- No upgrade has an external side effect: no HTTP request, no Copernicus call, no file write, no directory scan.
- The only environmental side effect is the working-directory path hazard in Section 1.2: a wrong CWD can create a new empty database and migrate that instead of the active one.

### 4.2 Downgrades

Downgrades are not safe as a recovery mechanism on a populated database:

| Revision | Downgrade effect | Data loss |
|---|---|---|
| `20261101_0006` | Drops the storage index and all 10 storage columns | All download metadata, locators, checksums, verification times, and error state |
| `20261101_0005` | Drops all six satellite tables | All AOIs, products, acquisitions, jobs, results, and flood extents |
| `20261030_0004` | Drops `refresh_jobs` | All refresh-job history |
| `20261030_0003` | Batch-rebuilds `data_sources` to remove counters; drops the attributes column | Ingestion health counters and curated provenance attributes |
| `20261030_0002` | Drops source, event, and provenance tables | All ingested disasters and their provenance |
| `20261027_0001` | Drops core workflow tables | Organizations, users, incidents, teams, tasks, assignments, audit |

The `0003` downgrade is especially risky because `batch_alter_table` recreates the table. With SQLite foreign keys disabled at runtime, the rebuild can complete while leaving referential assumptions unverified. A verified file restore is simpler and safer.

### 4.3 Transaction and integrity caveats

- The migration environment wraps `run_migrations()` in a transaction. SQLite supports transactional DDL, so a failed upgrade should leave both schema and revision unchanged. Verify `alembic_version` and `PRAGMA integrity_check` immediately after any failure.
- Foreign keys declared in `0005` are not enforced by the runtime engine. The migration itself creates valid constraints, but later orphan rows are possible unless `PRAGMA foreign_keys=ON` is set per connection.
- Storage compatibility is correct: `0006` depends on `satellite_products` created by `0005`, and the revision order guarantees the table exists before the columns are added.

---

## 5. Storage hardening findings

Files reviewed in full: `backend/app/storage/service.py`, `downloads.py`, `retention.py`, `paths.py`, `config.py`, and `backend/app/satellite/retrieval.py`, plus the download route in `backend/app/api/routes/satellite.py`.

### 5.1 What passes

- Capacity gates are ordered and explicit: actual volume free space, application quota, per-product cap, workspace cap, minimum reserve. No capacity check deletes or cleans files.
- Atomic product writes use a uniquely named `.part` file in `incoming`, opened with `"xb"`, a streaming size ceiling, `fsync`, size comparison, SHA-256 comparison, quarantine on checksum mismatch, a second target-existence check, and `os.replace`. A checksum mismatch never creates the target.
- The manifest records the verified path, size, checksum, verification time, product identity, attribution, and license. It is written with the same atomic byte-write helper.
- Usage scans skip symlinked directories and count only regular files. `.trash` is excluded from quota usage; `backups` is included.
- Path components are sanitized, length-bounded, Windows-reserved-name-safe, collection-allowlisted, and checked with a resolved, case-insensitive root-prefix rule.
- The download manager serializes all state with a thread lock, enforces one active slot and one active ticket per product within a process, and bounds recent history to 100 entries.
- Retrieval rejects an absent transport before any network call, permits only `sentinel-1-grd`, validates declared size and checksum shape, commits the `downloading` state before bytes move, writes partial recovery metadata, marks `stored` only after verification, and records audit events.
- Retrying a `stored` product rehashes the existing file. A mismatch is quarantined and the row is marked `quarantined`. A missing file is marked `interrupted` rather than silently treated as available.
- Startup recovery marks stale `downloading` and `verifying` rows as `interrupted`.

### 5.2 Findings

| ID | Severity | Finding | Evidence | Consequence |
|---|---|---|---|---|
| S-01 | High | Final file and database state are not atomic. The file is renamed to its final path and the manifest is written before the route commits `stored`. A crash or commit failure in that window leaves a final file with a `downloading` or `interrupted` row. The next attempt sees the target already exists and fails closed. | `retrieval.py` 326-347; `satellite.py` 237-238; `service.py` 495-499 | Requires operator reconciliation; a successful but uncommitted download becomes unavailable |
| S-02 | High | Retention is filesystem-only and has no database cross-check. `raw` files older than 168 hours can be moved to trash while the corresponding product row still says `stored`. `apply()` also defaults to executing moves rather than a dry run. | `retention.py` 51-93, 95-125 | Silent DB/filesystem divergence; a no-argument call is destructive |
| S-03 | Medium | Partial-download sidecar naming is inconsistent. Metadata is written as `incoming/<key>.part.json`, while scanning looks for `<temp-filename>.part.json`. The actual temp file is `.<stem>-<uuid>.part`. | `service.py` 455, 571-585, 595-625, 645-647 | Sidecar metadata is not recovered; `discard_partial` leaves the keyed sidecar behind; `.part.json` is excluded from the retention filter |
| S-04 | Medium | Concurrency enforcement is in-process only. Each app instance constructs its own `DownloadManager`; there is no database lease, file lock, or unique active-download row. | `downloads.py` 1-8, 64-110; `main.py` 189-191 | Two workers can download the same product, overwrite the same target, and overrun quota |
| S-05 | Medium | Capacity checks are snapshots, not reservations. Free space and quota are checked once before streaming; the write loop enforces only the declared byte count. | `service.py` 277-337, 460-482 | A concurrent process, backup, or retention action can consume the reserve mid-download |
| S-06 | Medium | Check-then-act on the target path remains. The second existence check narrows the window, but `os.replace` can still overwrite a file created by another process between the check and the rename. | `service.py` 437-440, 495-499 | Cross-process overwrite and DB/file mismatch |
| S-07 | Medium | Retention is not atomic across candidates. `os.replace` is unguarded inside the loop, and the cleanup manifest is written only after all moves. | `retention.py` 111-146 | One locked or missing file aborts cleanup mid-set; moved files may have no manifest |
| S-08 | Medium | SQLite runtime settings are minimal. No explicit busy timeout, no WAL, and no per-connection foreign-key enforcement. | `database.py` 29-37 | Lock errors under concurrent writes; declared foreign keys unenforced |
| S-09 | Low | Stored files are not periodically rehashed. `stored` can remain reported while `file_present` is false or the file is corrupt; detection occurs on the next download attempt or response inspection. | `retrieval.py` 199-233, 473-503 | Evidence trust erosion if files change outside the service |
| S-10 | Low | Directory `fsync` is a deliberate no-op on Windows. | `service.py` 677-691 | Rename durability depends on NTFS journaling, not an explicit flush |
| S-11 | Low | `ensure_within` resolves the path and then returns it. A local actor able to swap a directory for a junction between resolution and use has a TOCTOU window. | `paths.py` 78-99 | Mitigated by the restricted storage-root ACL and single-operator model |
| S-12 | Low | Provider keys are truncated to 100 characters. Distinct long provider IDs could collapse to one path. The target-exists guard turns this into a hard error rather than an overwrite. | `paths.py` 30-52 | Download of a colliding product fails safely; no corruption |
| S-13 | Low | `purge_trash` calls `ensure_within` on each child; a symlink inside `.trash` pointing outside causes an exception and aborts the purge. | `retention.py` 155-182 | Cleanup becomes brittle; no outside data is deleted |
| S-14 | Info | Quota excludes `.trash`, so moving a file to trash "frees" quota before the file is purged. Actual free-space checks and the reserve remain authoritative. | `config.py` 31-44 | Quota display is intentionally optimistic about reclaimable space |
| S-15 | Info | Usage is recomputed by walking the tree for each check and snapshot. There is no cache. | `service.py` 246-273 | Cost grows with file count; acceptable for a pilot |
| S-16 | Low | `_release_if_active` inspects active tickets and may act on a ticket acquired by a new request for the same key in a rare interleaving. | `retrieval.py` 370-377 | Incorrect failure state for a subsequent attempt |
| S-17 | Info | No real download transport exists. End-to-end storage behavior is exercised only with injected fakes. | `main.py` 192-194; `satellite.py` 230-237 | Correct fail-closed behavior, but real transfer, redirects, and provider quirks are unverified |

### 5.3 Areas that are adequately protected

- Checksum and size verification happen before the target is created.
- A rejected stream is quarantined, not promoted.
- Failure paths clear the keyed partial metadata and persist a sanitized error category and bounded detail.
- Storage paths never interpolate raw provider text without sanitization.
- Manifests and audit events do not contain credentials.
- Capacity failure does not trigger deletion.

---

## 6. Concurrency and integrity risks

| Risk | Current behavior | Required hardening | Priority |
|---|---|---|---|
| Multi-worker duplicate download | Per-process manager; no shared lease | Database-backed lease with unique active key, or an OS file lock; alternatively enforce one worker and refuse to start otherwise | P1 for anything beyond local demo |
| File finalized, DB not committed | Startup only marks stale rows; next attempt blocks on existing target | Startup reconciler that compares final files, manifests, and DB rows; adopt a verified orphan, quarantine an unverified one, or mark it for operator review | P1 |
| Concurrent capacity consumption | Free/quota checked before stream only | Reservation or lease; re-check free space during streaming; pause backups and retention during a download | P2 |
| Cross-process target overwrite | Existence recheck, then `os.replace` | Exclusive final placement or per-product lock; no-overwrite finalize semantics | P2 |
| Retention moves DB-referenced files | No DB access; `apply()` defaults to execution | Dry-run default; exclude `storage_status='stored'`; update DB transactionally; require an operator-confirmed candidate list | P2 |
| SQLite write contention | Default driver timeout; no WAL | `PRAGMA busy_timeout`, deliberate WAL decision, retry policy at the boundary | P2 |
| Unenforced foreign keys | `PRAGMA foreign_keys` not set | Enable per connection; add an integrity check to startup or CI | P2 |
| Partial-file housekeeping | Sidecar mismatch; `.part.json` not scanned or retained | One naming scheme; scan/discard sidecars; include them in retention | P3 |
| Stored-file drift | No scheduled verification | Periodic or on-demand rehash job with explicit provenance | P3 |
| Junction/symlink swap | Resolve-then-use | Keep ACL; optionally use handle-based APIs or reparse-point checks | P3 |

The in-process manager itself is correctly synchronized. The risk is architectural, not a missing mutex: process-local state cannot coordinate two application processes.

---

## 7. Test findings

### 7.1 Full backend suite

Command:

```
cd E:\project\RESQNET-AI
.venv\Scripts\python.exe -m pytest backend/tests -q
```

Result: **259 passed, 1 failed, 3 skipped in 68.79 seconds**.

This matches the previous baseline exactly. The failure is not caused by Phase 3 storage.

### 7.2 The failing test

`backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` fails at line 112:

```
assert event["freshness"] == "current"
AssertionError: assert 'stale' == 'current'
```

Root cause:

- The GDACS fixture in `backend/tests/phase1b_support.py` hardcodes `datemodified` as `Thu, 30 Oct 2026 11:30:00 GMT`.
- Event freshness is computed at read time from provider timestamps against the current wall clock (`datetime.now(timezone.utc)`), with `EVENT_STALE_AFTER_MINUTES = 360`.
- On 2026-11-01 the fixture timestamp is more than two days old, so the event is correctly classified as `stale`. The assertion encodes the date on which the fixture was authored.
- The test's `now_factory=lambda: NOW` controls ingestion timestamps, not the read-side freshness clock.

Reproduction: the focused test fails on its own, and the same failure appears in a full-suite run. It is deterministic for the current date and is time-dependent, not flaky.

No unrelated test was modified. A correct fix is a separate authorized change: derive the fixture timestamp from the test clock, or inject the read-side clock into `list_events`/`get_event` and use a fixed instant. Loosening the assertion would hide a real freshness contract.

### 7.3 Storage and migration coverage

The Phase 3 suite covers storage configuration, capacity ordering, atomic writes, checksum mismatch, quota and reserve failures, manifests, partial recovery, retention dry-run and trash purge, HTTP storage endpoints, download failure paths, and migration preservation. The last item upgrades a temporary database to `20261101_0005`, inserts a catalogue row, upgrades to head, and asserts that the row survives with the storage defaults.

### 7.4 Isolation evidence

After the full suite:

- `F:\RESQNET-DATA` contains 0 files. Tests used temporary directories and did not write to the approved production root.
- The active database is unchanged: revision `20261027_0001`, 8 tables, integrity `ok`, same size and hash.
- Test artifacts are confined to the configured pytest temporary area.

---

## 8. Exact recommended execution sequence

This sequence is for the operator after approval. It was not executed in this audit.

### Step 0: Preconditions

1. Confirm no backend process is running and no other tool holds the database.
2. Confirm the deployment uses a single application process. Do not start multiple workers.
3. Confirm no Copernicus credentials or download transport are enabled.
4. Confirm all work remains on E: and F:.

### Step 1: Record the baseline

- Resolve the absolute database path.
- Record size, SHA-256, revision, integrity result, table count, and row counts.
- Current expected values are in Section 1.1.

### Step 2: Create and verify the backup

- Create a new file under `F:\RESQNET-DATA\backups` with an exclusive-create rule.
- Use the SQLite backup API or `VACUUM INTO`.
- Run the full verification checklist in Section 3.3.
- Keep the backup until migration and smoke tests are complete and accepted.

### Step 3: Pin the database URL

From Git Bash:

```bash
cd /e/project/RESQNET-AI
export RESQNET_DATABASE_URL="sqlite:///E:/project/RESQNET-AI/resqnet-local.db"
```

From PowerShell:

```powershell
Set-Location E:\project\RESQNET-AI
$env:RESQNET_DATABASE_URL = "sqlite:///E:/project/RESQNET-AI/resqnet-local.db"
```

Do not rely on the relative default. Verify the target with `alembic current` before upgrading.

### Step 4: Confirm current state without writing

```bash
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini current
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini heads
```

Expected: current `20261027_0001`; head `20261101_0006`.

### Step 5: Apply the chain once

```bash
.venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
```

Run one migration process only. Do not run a second upgrade concurrently.

### Step 6: Verify the migrated database

Open read-only and check:

1. `SELECT version_num FROM alembic_version` returns `20261101_0006`.
2. `PRAGMA integrity_check` returns `ok`.
3. `PRAGMA quick_check` returns `ok`.
4. `PRAGMA foreign_key_check` returns no rows.
5. Table count is 18.
6. The seven pre-existing tables have unchanged row counts.
7. `satellite_products` exists with 0 rows locally.
8. `PRAGMA table_info(satellite_products)` includes `storage_status`, `storage_locator`, `storage_size_bytes`, `storage_sha256`, `download_started_at`, `download_completed_at`, `storage_verified_at`, `download_progress_percent`, `download_error_category`, and `download_error_detail`.
9. `PRAGMA index_list(satellite_products)` includes `ix_satellite_products_storage_status`.
10. No final-file or manifest change occurred under `F:\RESQNET-DATA` during migration.

### Step 7: Smoke test the application

1. Start the backend as a single process.
2. Check `/api/v1/health`.
3. Authenticate with an existing account.
4. Read the event, source, incident, and satellite catalogue endpoints.
5. Read `GET /api/v1/satellite/storage`; the snapshot should report the configured root, quota, reserve, and zero used bytes.
6. Confirm no download is attempted and no Copernicus request is made.
7. Confirm the storage root still has no product files.

### Step 8: Accept or roll back

- Accept only if every check in Steps 6 and 7 passes.
- On failure, stop the app and restore the verified backup per Section 3.4. Do not run `alembic downgrade`.
- Retain the backup and the verification record after acceptance.

### Step 9: Schedule hardening as a separate authorized change

Do not bundle hardening into the migration window. Recommended order:

1. Startup reconciliation for final-file/DB divergence (S-01).
2. Cross-process lease or enforced single-worker startup check (S-04).
3. Retention dry-run default and database-aware exclusions (S-02, S-07).
4. Partial sidecar naming and cleanup fix (S-03).
5. SQLite pragmas and transaction retry policy (S-08).
6. Stored-file verification cadence (S-09).
7. Time-dependent freshness test fix (Section 7.2).

---

## 9. Required operator approvals

1. **Backup approval**: create a new backup file under `F:\RESQNET-DATA\backups` (or E:), with exclusive creation and no overwrite.
2. **Migration approval**: stop the backend, run `alembic upgrade head` against the absolute active database path, and restart.
3. **Single-process approval**: confirm the local deployment remains one process. If multi-worker is required, defer migration until the cross-process lease is implemented.
4. **Verification approval**: authorize the read-only post-migration checks and the health/API smoke test.
5. **Hardening approval**: authorize the code and test changes listed in Step 9 as a separate task, with tests and documentation updated together.
6. **Test-fix approval**: authorize a deterministic fix for the time-dependent GDACS freshness test without weakening its contract.
7. **Boundary confirmation**: confirm that D: remains untouched, no satellite transport is enabled, and no Copernicus request or imagery download is authorized.

---

## 10. Outstanding blockers

| ID | Blocker | Why it matters | Clear condition |
|---|---|---|---|
| B-01 | No cross-process download lease | Multiple workers can duplicate a download and overwrite a target | Database lease or file lock, or a hard single-worker startup assertion |
| B-02 | No filesystem/database reconciler | A crash or commit failure after finalization leaves an orphan file and a blocked retry | Startup reconciliation that adopts, quarantines, or flags orphans |
| B-03 | Retention is not database-aware and defaults to execution | Can make stored products unavailable and leave inconsistent metadata | Dry-run default, stored-product exclusion, transactional DB update, operator confirmation |
| B-04 | Partial sidecar naming defect | Recovery metadata is lost and orphan sidecars accumulate | Unified naming; scan, discard, and retention cover sidecars |
| B-05 | SQLite pragmas are not explicit | Lock errors and unenforced foreign keys | Explicit `busy_timeout` and `foreign_keys` policy; WAL decision documented |
| B-06 | Migration path depends on CWD | A wrong directory silently migrates an empty database | Absolute URL for every migration command; `current` check before upgrade |
| B-07 | Backup and restore are unrehearsed | The rollback path is documented but not proven on this host | One authorized backup, verification, and a restore rehearsal on a temporary copy |
| B-08 | Baseline suite is not green | The only failure is time-dependent and unrelated, but it obscures future regressions | Deterministic freshness test in a separate authorized change |
| B-09 | Stored files are not periodically verified | Silent corruption or external deletion can go unnoticed | Scheduled or on-demand rehash with explicit provenance |
| B-10 | E: and F: share one physical device | Backups and storage do not provide device-level isolation | Accepted risk for the pilot; off-device backup if continuity matters |

### Readiness conclusion

- **Migration**: ready to execute after approval of a verified backup, an explicit absolute database URL, and a stopped single-process application. The upgrade path is additive and low risk.
- **Phase 3.1 hardening implementation**: ready to begin. Findings are specific, file-level, and testable. No hardening code has been written yet.
- **Production or multi-worker operation**: not ready. B-01 through B-05 must be resolved first.
- **Evidence-grade storage**: not ready. Retention, verification cadence, and orphan reconciliation need the hardening above.

No database, application code, ACL, or storage file was modified during this audit. The only file created is this report.

---

## Appendix A: Inspected artifacts

Database and migration configuration:

- `backend/alembic.ini`
- `backend/migrations/env.py`
- `backend/migrations/versions/20261027_0001_initial_schema.py`
- `backend/migrations/versions/20261030_0002_hazard_neutral_events.py`
- `backend/migrations/versions/20261030_0003_ingestion_health_and_attributes.py`
- `backend/migrations/versions/20261030_0004_refresh_jobs.py`
- `backend/migrations/versions/20261101_0005_satellite_intelligence.py`
- `backend/migrations/versions/20261101_0006_satellite_storage.py`
- `backend/app/core/config.py`
- `backend/app/core/database.py`
- `backend/app/core/models.py`
- Active SQLite file, read-only

Storage and retrieval:

- `backend/app/storage/config.py`
- `backend/app/storage/service.py`
- `backend/app/storage/downloads.py`
- `backend/app/storage/retention.py`
- `backend/app/storage/paths.py`
- `backend/app/satellite/retrieval.py`
- `backend/app/api/routes/satellite.py`
- `backend/app/main.py`

Tests:

- `backend/tests/test_phase3_storage.py` (executed as part of the full suite)
- `backend/tests/test_ingestion_service_phase1b.py` (focused and full-suite execution)
- `backend/tests/phase1b_support.py`
- `backend/app/core/freshness.py`
- `backend/app/events/repository.py`

## Appendix B: Read-only commands used

- `alembic history`, `alembic heads`
- SQLite read-only connections with `mode=ro`
- `PRAGMA integrity_check`, `quick_check`, `foreign_key_check`
- Schema, revision, table, and row-count queries
- SHA-256 of the active database file
- `pytest` focused test and full backend suite (temporary test databases and directories only)
- `shutil.disk_usage` for E: and F:
- Directory listing of `F:\RESQNET-DATA`

No backup, migration, recorded data write, ACL change, file move, file deletion, satellite download, or Copernicus request was performed.
