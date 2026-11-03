# Phase 3.3 — Controlled Database Backup and Migration Report

- Date: 2026-11-01
- Workspace: `E:\project\RESQNET-AI`
- Active database: `E:\project\RESQNET-AI\resqnet-local.db`
- Approved storage root: `F:\RESQNET-DATA`
- Backup directory: `F:\RESQNET-DATA\backups`
- Result: backup created and independently verified; migrations `20261030_0002`–`20261101_0006` applied to the active `E:` database; schema, data, foreign keys, startup, and tests validated.

No satellite download, Copernicus request, provider credential, Windows ACL change, quota change, retention change, or notification path was enabled or modified.

## 1. Outcome

| Item | Before | After |
| --- | --- | --- |
| Alembic revision | `20261027_0001` | `20261101_0006` (head) |
| Table count (including `alembic_version`) | 8 | 18 |
| File size | 151,552 bytes | 368,640 bytes |
| SHA-256 | `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999` | `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7` |
| Integrity check | `ok` | `ok` |
| Foreign-key check | empty | empty |
| Business row counts | 4 incidents, 3 users, 3 teams, 1 organization | unchanged |

The verified pre-migration backup remains untouched on `F:` at revision `20261027_0001`. No migration was applied to it. The backup directory now contains exactly one database file and its manifest.

## 2. Safety constraints observed

- `E:` remained the project workspace; the only migrated database is `E:\project\RESQNET-AI\resqnet-local.db`.
- `F:` held the backup and the storage root; the only new file on the storage root is the expected `.instance.lock` created by the startup lock check.
- `D:` was not accessed, inspected, scanned, read, written, copied, or used for temporary files, backup, cache, or recovery. No command in this phase referenced `D:`.
- No live satellite download or Copernicus call was made. `RESQNET_SATELLITE_PROVIDER` stayed `disabled`, and no Copernicus credential was present.
- No Windows ACL was read, changed, or reset.
- Storage quota, reserve, product limit, workspace cap, and retention policy were not modified.
- No `alembic downgrade` was run. No migration was applied to the backup.
- No user row, incident, team, or organization was deleted or rewritten. Seeding was disabled during the startup check.
- Tests used temporary databases and temporary storage roots only.

## 3. Pre-migration inspection (read-only)

The active database was opened with `mode=ro` for inspection.

| Property | Value |
| --- | --- |
| Path | `E:\project\RESQNET-AI\resqnet-local.db` |
| Size | 151,552 bytes |
| Modification time (UTC) | 2026-10-27T17:58:02.687485Z |
| SHA-256 | `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999` |
| Revision | `20261027_0001` |
| Journal mode | `delete` |
| Page size / count | 4096 / 37 |
| `PRAGMA integrity_check` / `quick_check` | `ok` / `ok` |
| `PRAGMA foreign_key_check` | empty |
| Sidecars | none |

Row counts before migration:

| Table | Rows |
| --- | ---: |
| `organizations` | 1 |
| `users` | 3 |
| `incidents` | 4 |
| `rescue_teams` | 3 |
| `rescue_tasks` | 0 |
| `rescue_task_assignments` | 0 |
| `audit_events` | 0 |
| `alembic_version` | 1 |

Migration chain and single head:

```
<base> -> 20261027_0001 -> 20261030_0002 -> 20261030_0003
       -> 20261030_0004 -> 20261101_0005 -> 20261101_0006 (head)
```

Pending revisions were exactly `20261030_0002`, `20261030_0003`, `20261030_0004`, `20261101_0005`, and `20261101_0006`.

### 3.1 Configuration resolution and working-directory hazard

- `backend/migrations/env.py` overrides `sqlalchemy.url` with `Settings.from_environment().database_url`.
- No repository `.env` or `backend/.env` exists. The development default is `sqlite:///./resqnet-local.db`, relative to the current working directory.
- From the repository root, the default resolves to the active database. From `backend`, it would resolve to `backend\resqnet-local.db`.
- To remove this ambiguity, every migration and revision command exported an absolute URL:

```
RESQNET_DATABASE_URL="sqlite:///E:/project/RESQNET-AI/resqnet-local.db"
```

The hazard was demonstrated, not just assumed. During post-migration confirmation, one `alembic current` invocation was run from `backend` without the absolute URL. It created an empty `backend\resqnet-local.db` (0 bytes, zero schema objects) and printed no revision. The empty file was identified immediately, confirmed to contain no schema or data, and removed. The active database checksum was unchanged before and after, and no `backend\resqnet-local.db` remains. All subsequent commands used the absolute URL shown above.

## 4. Backup creation and independent verification

### 4.1 Method

A SQLite-consistent backup was created from a read-only source connection using the SQLite backup API. The destination was created exclusively and never overwritten.

- Source: `E:\project\RESQNET-AI\resqnet-local.db` opened as `file:...?mode=ro`
- Destination: `F:\RESQNET-DATA\backups\resqnet-local-20261101T135124Z-rev-20261027_0001.db`
- Method: `sqlite3 backup API from a read-only source connection`
- Original checksum re-verified unchanged after backup: `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999`

### 4.2 Backup verification

The backup was reopened read-only, independently of the source.

| Property | Value |
| --- | --- |
| Size | 151,552 bytes |
| SHA-256 | `a8b8bae4cd57942a00f0630b6be6518099f528acfff3630721ad25eec4844867` |
| Revision | `20261027_0001` |
| Tables | 8 |
| `integrity_check` / `quick_check` | `ok` / `ok` |
| `foreign_key_check` | empty |
| Journal mode | `delete` |
| Page size / count | 4096 / 37 |

Row counts in the backup: `organizations` 1, `users` 3, `incidents` 4, `rescue_teams` 3, `rescue_tasks` 0, `rescue_task_assignments` 0, `audit_events` 0, `alembic_version` 1. They match the source exactly.

### 4.3 Manifest

`F:\RESQNET-DATA\backups\resqnet-local-20261101T135124Z-rev-20261027_0001.db.manifest.json` records the original path, size, modification time, and SHA-256; the backup size and SHA-256; both revisions; table names and row counts; integrity, quick, and foreign-key results; the method; and `backup_verification_status: "verified"` with all verification booleans true.

Manifest SHA-256: `cd85eaea05533233031410a563ccf7a867e4fb19183bdb968cd90a7b5906a7e6`

The checksum of the backup was re-verified immediately before the migration command and again after all validation. It is unchanged.

## 5. Migration execution

### 5.1 Preconditions verified

- No backend process was running on the project ports; no process was killed.
- No SQLite `-wal`, `-shm`, or `-journal` sidecar existed.
- `alembic current` with the absolute URL returned `20261027_0001`.
- `alembic heads` returned a single head, `20261101_0006`.
- The resolved URL pointed at the exact active database, and the backup was verified.

### 5.2 Command

Executed with the absolute URL exported, selecting `backend/alembic.ini`:

```
cd E:\project\RESQNET-AI
RESQNET_DATABASE_URL="sqlite:///E:/project/RESQNET-AI/resqnet-local.db" \
  .venv/Scripts/python.exe -m alembic -c backend/alembic.ini upgrade head
```

The command exited `0` with no console output. `alembic current` then returned `20261101_0006 (head)`, and `alembic heads` returned the same single head.

### 5.3 Result

All five pending revisions applied in order. No migration failure occurred, so the failure-handling path (stop, preserve, no downgrade, no automatic repair) was not triggered. No migration was applied to the backup, and the backup remains at `20261027_0001`.

## 6. Post-migration validation

### 6.1 Database identity and integrity

| Property | Value |
| --- | --- |
| Path | `E:\project\RESQNET-AI\resqnet-local.db` |
| Size | 368,640 bytes |
| Modification time (UTC) | 2026-11-01T13:52:23.564521Z |
| SHA-256 | `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7` |
| Revision | `20261101_0006` |
| Tables | 18 (17 application tables plus `alembic_version`) |
| Journal mode | `delete` |
| Page size / count | 4096 / 90 |
| `PRAGMA integrity_check` / `quick_check` | `ok` / `ok` |
| `PRAGMA foreign_key_check` | empty |
| Sidecars | none |
| `backend\resqnet-local.db` | absent |

### 6.2 Schema and model comparison

`Base.metadata.tables` was compared with the migrated database:

- Model tables: 17.
- Database application tables: 17.
- Missing tables: none.
- Extra application tables: none.
- Per-table column mismatches: none.

The ten tables introduced by the pending migrations now exist: `data_sources`, `disaster_events`, `event_source_records`, `refresh_jobs`, `satellite_aois`, `satellite_products`, `satellite_acquisitions`, `satellite_processing_jobs`, `satellite_analysis_results`, and `satellite_flood_extents`.

`satellite_products` contains the Phase 3 storage columns `storage_status`, `storage_locator`, `storage_size_bytes`, `storage_sha256`, `download_started_at`, `download_completed_at`, `storage_verified_at`, `download_progress_percent`, `download_error_category`, and `download_error_detail`, plus the index `ix_satellite_products_storage_status`.

### 6.3 Data preservation

| Table | Before | After |
| --- | ---: | ---: |
| `organizations` | 1 | 1 |
| `users` | 3 | 3 |
| `incidents` | 4 | 4 |
| `rescue_teams` | 3 | 3 |
| `rescue_tasks` | 0 | 0 |
| `rescue_task_assignments` | 0 | 0 |
| `audit_events` | 0 | 0 |
| `data_sources` | — (absent) | 0 |
| `disaster_events` | — (absent) | 0 |
| `event_source_records` | — (absent) | 0 |
| `refresh_jobs` | — (absent) | 0 |
| `satellite_aois` | — (absent) | 0 |
| `satellite_products` | — (absent) | 0 |
| `satellite_acquisitions` | — (absent) | 0 |
| `satellite_processing_jobs` | — (absent) | 0 |
| `satellite_analysis_results` | — (absent) | 0 |
| `satellite_flood_extents` | — (absent) | 0 |

No existing row was modified by the migration; the only change to existing data is none.

### 6.4 Satellite storage defaults and foreign-key enforcement

Validated on a temporary copy of the migrated database under `backend\.test-tmp\phase33_validation\` (removed after validation). The active database was never written by this check.

- `PRAGMA foreign_keys` = `1`.
- `PRAGMA busy_timeout` = `5000`.
- Inserting a `users` row with a non-existent `organization_id` was rejected with `IntegrityError`; enforcement is active.
- A valid `satellite_products` insert received `storage_status = 'not_stored'`, `download_progress_percent = 0`, and `NULL` for locator, size, checksum, download timestamps, verification timestamp, and error fields.
- The temporary copy passed `integrity_check = ok`, `quick_check = ok`, empty `foreign_key_check`, 18 tables, and revision `20261101_0006`.

### 6.5 Backend startup and single-process storage lock

The real application started against the migrated active database with `RESQNET_SEED_DEMO_DATA=false` and `RESQNET_SATELLITE_PROVIDER=disabled`, on `127.0.0.1:8123`.

- `GET /api/v1/health` returned `200` with `status: ok`, `service: resqnet-ai-api`, `mode: local-persistent-demo`.
- While the server held the storage lock, a second process attempting `StorageInstanceLock` on `F:\RESQNET-DATA` was rejected with category `storage_configuration_invalid`.
- Graceful shutdown completed through the lifespan (`Application shutdown complete`), the server thread exited, and the lock was reacquired successfully afterwards.
- `F:\RESQNET-DATA\.instance.lock` exists and contains only `{"pid": 13660, "acquired_at": null}`. It holds no credential or secret. It is the only file at the storage root; no product, partial, manifest, or quarantine file was created.

The active database checksum after startup was unchanged: `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`.

### 6.6 Focused tests

```
.venv/Scripts/python.exe -m pytest backend/tests/test_transaction_reliability.py \
  backend/tests/test_phase3_storage.py backend/tests/test_satellite_foundation.py \
  backend/tests/test_public_projection.py backend/tests/test_verification_console.py -q
```

Result: **75 passed, 0 failed** in 44.34 s.

### 6.7 Full backend suite

```
.venv/Scripts/python.exe -m pytest backend/tests -q
```

Result: **1 failed, 277 passed, 3 skipped** in 110.34 s.

The single failure is pre-existing and time-dependent, not a migration or storage regression:

```
backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health
assert event["freshness"] == "current"  ->  actual "stale"
```

The GDACS fixture hardcodes `Thu, 30 Oct 2026 10:00:00 GMT` while `EVENT_STALE_AFTER_MINUTES` is 360. Running on 2026-11-01 makes the fixture stale. It was reported, not hidden, and not modified to make the suite green. This matches the Phase 3.1 and 3.2 baseline of 277 passed, 1 failed, 3 skipped.

## 7. Restore procedure (documented, not executed)

No restore was performed. If the migrated database must be reverted, use the verified backup, not `alembic downgrade` (the downgrade paths are destructive, and `0003` rebuilds a table).

1. Stop the backend and confirm no process holds `resqnet-local.db`. Do not kill an active server without operator approval.
2. Re-verify the backup read-only: SHA-256 `a8b8bae4cd57942a00f0630b6be6518099f528acfff3630721ad25eec4844867`, `integrity_check = ok`, `quick_check = ok`, empty `foreign_key_check`, revision `20261027_0001`, 8 tables, and the row counts in section 4.2. Compare them with the manifest.
3. Preserve the current migrated or failed database under a new, unique timestamped name in the same directory (for example `resqnet-local.failed-<UTC>.db`). Never delete or overwrite it.
4. Copy the verified backup to a staging file in the same directory on `E:` (same volume), then re-verify the staging file's SHA-256. Never move or overwrite the only verified backup; copy it.
5. With every connection closed, replace the active file atomically (`os.replace`) using the verified staging file.
6. Re-run `integrity_check`, `quick_check`, `foreign_key_check`, the revision check, and the row counts. Expect `20261027_0001` and 8 tables.
7. Start the backend with the absolute database URL and `RESQNET_SEED_DEMO_DATA=false`, check `/api/v1/health`, then record the failure symptom, the restore time, and the restored revision.

A restore returns the database to its pre-migration revision; it does not undo any migration logic itself. The backup on `F:` and the workspace on `E:` are partitions of the same physical NVMe disk (established in Phase 3), so this backup protects against logical mistakes and migration failure, not disk failure.

## 8. Warning: working-directory database resolution

The one operational mistake in this phase is recorded in section 3.1: a revision check run from `backend` without the absolute URL created a zero-byte `backend\resqnet-local.db`. It was detected immediately, verified to contain no schema or rows, and removed. The active database was untouched. The lesson is part of the evidence: any Alembic or inspection command for this project must set `RESQNET_DATABASE_URL` to the absolute path, because the default URL is relative to the current working directory.

## 9. Limitations and remaining risks

1. **Local demo database only.** This migration activated the local SQLite database. It is not evidence of production database readiness.
2. **SQLite single-writer behavior.** Journal mode remains `delete`, not WAL. Foreign keys and a 5-second busy timeout are enforced per connection, but long write contention still fails rather than queueing.
3. **Same physical disk.** `E:` and `F:` are partitions of the same NVMe device. The backup does not protect against device loss; independent storage or verified off-device backups are still required.
4. **Backup is quota-counted.** `F:\RESQNET-DATA\backups` is inside the storage quota. The backup is small (151 KiB), but it consumes quota.
5. **No live download or processing.** The download transport remains unconfigured, `POST /satellite/products/{id}/download` still returns `download_unavailable`, and no raster processor exists.
6. **Retention is manual.** No scheduler runs retention or trash purge.
7. **Single-process storage.** The instance lock supports one backend process per storage root on a local filesystem; multi-worker and multi-host use are not claimed.
8. **Known test failure.** The GDACS freshness test remains time-dependent and failing, as reported in section 6.7.

## 10. Confirmations

- The database that was migrated is `E:\project\RESQNET-AI\resqnet-local.db`. Its post-migration hash is `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`.
- The backup is `F:\RESQNET-DATA\backups\resqnet-local-20261101T135124Z-rev-20261027_0001.db`, hash `a8b8bae4cd57942a00f0630b6be6518099f528acfff3630721ad25eec4844867`, revision `20261027_0001`, untouched by the migration.
- No file on `D:` was accessed, read, written, copied, scanned, or used.
- No Windows ACL, storage quota, reserve, product limit, workspace cap, or retention policy was changed.
- No live provider request, credential, satellite download, notification, or raster processing was enabled.
- Phase 4 has not started.

## 11. Next authorized step

Await explicit approval before enabling any live satellite transport, scheduling retention, adding an off-device backup, or changing quota/ACL settings. Any of those requires separate review; none is part of Phase 3.3.
