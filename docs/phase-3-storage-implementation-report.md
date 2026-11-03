# Phase 3 — Storage Infrastructure Implementation Report

Date: 2026-11-01
Workspace: `E:\project\RESQNET-AI`
Storage root: `F:\RESQNET-DATA`
Status: implemented and validated; **no live Copernicus download and no raster processing enabled**

## 1. Outcome

Phase 3 adds a reusable, bounded storage service for satellite products and an additive storage-metadata layer on the satellite catalogue. The service validates configuration and the root, applies volume-aware capacity gates, writes through a verified temporary file, finalizes atomically, records manifests, tracks a download lifecycle, recovers interrupted downloads, and supports explicit retention.

The work stayed inside the authorized drives. No request was made to Copernicus, no imagery was downloaded, no credentials were printed or stored in new locations, no raster processor was enabled, and `D:` was not used as a source, destination, backup, or temporary location.

The Phase 2 catalogue response and `shared/contracts/satellite_product.v1.json` are unchanged. Storage metadata is exposed only through separate endpoints, so existing catalogue consumers are unaffected.

## 2. Drive and capacity evidence

Measured on 2026-11-01 with `shutil.disk_usage`:

| Volume | Total | Used | Free | Free (GiB) |
| --- | ---: | ---: | ---: | ---: |
| `E:\` | 39,728,443,392 B | 5,519,536,128 B | 34,208,907,264 B | 31.86 |
| `F:\` | 42,949,668,864 B | 88,879,104 B | 42,860,789,760 B | 39.92 |

Both volumes remain partitions of the same physical NVMe disk (Disk 0). The 10 GiB reserve protects against partition exhaustion; it is **not** protection against physical-disk failure, and it is not an independent backup.

The approved logical limits are:

| Limit | Bytes | GiB |
| --- | ---: | ---: |
| Total quota | 32,212,254,720 | 30 |
| Minimum actual free-space reserve | 10,737,418,240 | 10 |
| Maximum individual product | 3,221,225,472 | 3 |
| Processing workspace cap | 12,884,901,888 | 12 |
| Concurrent downloads | 1 | — |

`30 GiB quota + 10 GiB reserve = 40 GiB`, which equals the raw size of `F:`. The quota is therefore an upper bound that cannot be fully consumed while the reserve is enforced; effective usable space is lower after filesystem and other-volume usage. This is expected behavior, not a bug, but it should be considered before raising the quota.

## 3. Storage root and permissions

Created the approved layout:

    F:\RESQNET-DATA\
        .trash\  backups\  derived\  incoming\  logs\
        manifests\  outputs\  quarantine\  raw\  work\

Verification:

- All ten directories exist.
- The root contains zero files and zero stored bytes at the end of validation.
- `GET`-style service snapshot reports `ready = true`, `root_exists = true`, `missing_directories = []`, `used_bytes = 0`, `work_used_bytes = 0`.

Only the storage root received a restricted, non-inherited ACL:

    BUILTIN\Administrators:(OI)(CI)(F)
    NT AUTHORITY\SYSTEM:(OI)(CI)(F)
    REALME_BOOK\ombha:(OI)(CI)(F)

`icacls` on `F:\RESQNET-DATA\raw` shows the same entries with `(I)`, confirming child inheritance. The `F:\` root ACL was not modified and still contains its original inherited entries, including `Authenticated Users:(M)` and `BUILTIN\Users:(RX)`. The restriction was not applied to the whole drive.

## 4. Configuration

Server-side settings added to `backend/app/core/config.py` and documented in `backend/.env.example` and `docs/local-development.md`:

| Environment variable | Default | Validation |
| --- | --- | --- |
| `RESQNET_STORAGE_ENABLED` | `true` | Boolean |
| `RESQNET_STORAGE_ROOT` | `F:\RESQNET-DATA` | Must be absolute and exist for operations |
| `RESQNET_STORAGE_QUOTA_GIB` | `30` | Positive |
| `RESQNET_STORAGE_RESERVE_GIB` | `10` | Non-negative |
| `RESQNET_STORAGE_MAX_PRODUCT_GIB` | `3` | Must not exceed quota |
| `RESQNET_STORAGE_WORK_GIB` | `12` | Must not exceed quota |
| `RESQNET_STORAGE_MAX_CONCURRENT_DOWNLOADS` | `1` | Must be 1; higher values fail validation |
| `RESQNET_STORAGE_DOWNLOAD_STALE_AFTER_MINUTES` | `60` | Positive |
| `RESQNET_STORAGE_INCOMING_RETENTION_HOURS` | `24` | Positive |
| `RESQNET_STORAGE_RAW_RETENTION_HOURS` | `168` | Positive |
| `RESQNET_STORAGE_DERIVED_RETENTION_DAYS` | `30` | Positive |
| `RESQNET_STORAGE_OUTPUT_RETENTION_DAYS` | `90` | Positive |
| `RESQNET_STORAGE_QUARANTINE_RETENTION_DAYS` | `30` | Positive |
| `RESQNET_STORAGE_TRASH_RETENTION_DAYS` | `7` | Positive |

Misconfiguration fails closed. There is no silent clamping and no fallback to a temporary directory.

## 5. Implementation

### 5.1 Storage package

`backend/app/storage/` is framework-independent and reusable:

- `config.py` — immutable `StorageConfig`, `RetentionPolicy`, directory sets, validation. Quota accounting excludes `.trash`.
- `errors.py` — categorized errors for configuration, disabled storage, missing root, permissions, unsafe paths, volume space, quota, product size, workspace, checksum, integrity, size mismatch, duplicates, concurrency, interruption, and manifests.
- `paths.py` — server-generated keys and relative locators, collection allowlist, safe path components, Windows reserved names, and a normalized prefix guard that rejects traversal outside the root.
- `service.py` — layout checks, snapshot/usage scans, ordered capacity gates, SHA-256 helpers, atomic writes, quarantine, manifests, partial metadata, partial scanning, and safe discard to `.trash`.
- `downloads.py` — immutable tickets, lifecycle states, a single-ticket concurrency manager, interruption marking, cancellation, quarantine, and lookup.
- `retention.py` — dry-run planning, move-to-trash retention with a cleanup manifest, and age-based trash purge that only traverses `.trash`.

### 5.2 Capacity gate order

Every product or workspace allocation calls the same ordered checks:

1. Actual free space on the target volume.
2. Application quota (`used + required <= quota`).
3. Per-product maximum.
4. Processing-workspace cap.
5. Minimum actual free-space reserve (`free - required >= reserve`).

A failure raises a specific error. No code path deletes an existing file to make an allocation succeed.

### 5.3 Atomicity and integrity

- Download bytes are streamed into an exclusive temporary file under `incoming/`.
- The `downloading` state and locator are persisted before bytes move, so a crash leaves a recoverable row rather than a silently idle one.
- The write is bounded by the per-product limit while streaming.
- The file is flushed and `fsync`ed; the temporary name is never the final target.
- SHA-256 and expected size are verified before finalization.
- The final move uses `os.replace` on the same volume; the target is refused if it already exists.
- A checksum or size failure moves the evidence to `quarantine/` and leaves no target.
- A stream failure removes the temporary file and leaves no target.
- A product is marked `stored` only after verification and finalization.

### 5.4 Manifests and lifecycle

Each stored product receives a JSON manifest under `manifests/` containing provider, provider product ID, collection, relative locator, size, SHA-256, retrieval mode, and timestamps. Manifests contain no credentials and no absolute paths.

Storage states: `not_stored`, `queued`, `downloading`, `verifying`, `stored`, `failed`, `interrupted`, `quarantined`, `cancelled`.

Startup recovery marks stale `downloading`/`verifying` rows as `interrupted` with `download_interrupted`. Partial files and sidecar metadata can be scanned and moved to `.trash`; recovery restarts a download rather than appending byte ranges.

### 5.5 Retention

`RetentionService` plans expired files per directory policy, supports dry run, moves files to `.trash/retention/<timestamp>/...`, writes a cleanup manifest, and purges only `.trash` content older than the trash policy. Retention is not scheduled automatically in Phase 3.

## 6. Database changes

Migration `backend/migrations/versions/20261101_0006_satellite_storage.py` (`20261101_0006`, down revision `20261101_0005`) adds these columns to `satellite_products`:

- `storage_status` (default `not_stored`)
- `storage_locator`
- `storage_size_bytes` (`BigInteger`)
- `storage_sha256`
- `download_started_at`
- `download_completed_at`
- `storage_verified_at`
- `download_progress_percent` (default `0`)
- `download_error_category`
- `download_error_detail`

It also adds `ix_satellite_products_storage_status`. The matching downgrade drops the index and columns. No existing table is dropped, no row is updated or deleted, and no data is backfilled or fabricated.

Migration status:

- The chain was executed from scratch to head on temporary SQLite databases; the resulting revision is `20261101_0006`.
- A dedicated preservation test upgrades to `20261101_0005`, inserts an existing catalogue row, upgrades to head, and confirms the row survives with `storage_status = not_stored` and `download_progress_percent = 0`.
- The repository-level `resqnet-local.db` remains at revision `20261027_0001`. It was **not** upgraded, because doing so would also apply earlier pending migrations and modify a shared local database outside the Phase 3 migration scope. Until an operator runs `alembic upgrade head`, storage endpoints fail closed and no storage column is available. This is a deliberate, reported state, not a claim of successful production migration.

## 7. Satellite integration and API

`backend/app/satellite/retrieval.py` is the only consumer. It resolves the product from the database, restricts retrieval to `sentinel-1-grd`, rejects missing transports, prevents duplicate/in-progress downloads, validates the source digest and size, acquires the single download ticket, streams through the storage service, writes the manifest, updates the product row, and records an audit event. Failures persist bounded categories and release the ticket.

New routes:

- `GET /api/v1/satellite/storage` — capacity, readiness, limits, missing directories, and transport availability. Returns only the root's final component, never the absolute path.
- `GET /api/v1/satellite/products/{product_id}/storage` — per-product status, relative locator, sizes, SHA-256, verification flag, presence flag, progress, timestamps, and bounded error category/detail.
- `POST /api/v1/satellite/products/{product_id}/download` — analyst-only, requires a `reason`, accepts no URL/path/credential/range, and returns `503 download_unavailable` when no transport is configured.

Default behavior is closed: no live transport is registered, so no real download can occur through the API. The provider status endpoint continues to report `download_enabled: false` and `processing_enabled: false`.

Storage errors map to bounded responses: `507 insufficient_storage`, `413 product_too_large`, `409 duplicate_download` / `download_in_progress` / `download_interrupted` / `checksum_mismatch` / `storage_integrity_conflict`, `422 storage_validation_error`, `503 storage_unavailable` / `download_unavailable`, and a generic `500 storage_error`. Responses contain no root path, credential, token, raw provider body, or stack trace.

## 8. Tests and verification

### 8.1 Phase 3 suite

Command, run from the repository root:

    .venv/Scripts/python.exe -m pytest backend/tests/test_phase3_storage.py -q

Result: **24 passed, 0 failed** in 6.22 s.

All tests use temporary directories; capacity-gate tests inject a mocked disk-usage function. The HTTP tests use an in-memory fake transport; no Copernicus request, real imagery download, or write to the production storage root occurs.

Coverage mapping:

| Requirement | Test(s) |
| --- | --- |
| Configuration validation and defaults | `test_storage_defaults_and_configuration_validation` |
| Missing root fails closed | `test_missing_storage_root_is_rejected` |
| Actual volume free-space gate | `test_insufficient_volume_free_space` |
| Application quota | `test_application_quota_is_enforced` |
| Per-product maximum | `test_product_size_limit_is_enforced` |
| Processing-workspace cap | `test_processing_workspace_limit_is_enforced` |
| Minimum free-space reserve | `test_minimum_free_space_reserve_is_enforced` |
| Atomic write and SHA-256 | `test_atomic_write_and_sha256_verification` |
| Checksum mismatch quarantine | `test_checksum_mismatch_quarantines_and_never_creates_target`, `test_checksum_mismatch_is_reported_and_not_stored` |
| Never overwrite an existing target | `test_existing_target_is_never_overwritten` |
| Stream failure leaves no target/temp | `test_stream_failure_leaves_no_target_or_temp_file` |
| Path escape | `test_path_escape_is_rejected` |
| Interrupted recovery and safe discard | `test_partial_download_discovery_and_safe_discard`, `test_database_stale_download_is_recovered` |
| Duplicate/in-progress/concurrency | `test_download_manager_serializes_and_deduplicates`, `test_fresh_active_download_is_rejected`, HTTP duplicate assertion |
| Successful retrieval, metadata, manifest, audit | `test_http_download_persists_verified_metadata_and_prevents_duplicates` |
| Interrupted transport state | `test_interrupted_transport_records_interrupted_state` |
| Role and transport availability | `test_download_requires_analyst_role_and_configured_transport` |
| Retention and safe purge | `test_retention_moves_expired_files_to_trash_and_never_touches_recent` |
| Catalogue contract preservation | `test_catalogue_contract_and_provider_status_are_unchanged` |
| Migration chain and row preservation | `test_migration_chain_adds_storage_columns`, `test_storage_migration_preserves_existing_catalogue_rows` |

### 8.2 Full backend suite

Command:

    .venv/Scripts/python.exe -m pytest backend/tests -q

Result: **259 passed, 1 failed, 3 skipped** in 78.03 s.

The single failure is pre-existing and unrelated to storage:

    backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health
    assert event["freshness"] == "current"  ->  actual "stale"

The fixture uses a fixed `Thu, 30 Oct 2026 10:00:00 GMT` timestamp while the suite runs on 2026-11-01, so the freshness window has expired. No storage code touches this path. The failure is reported rather than masked or fixed as part of this phase.

### 8.3 Live storage checks

- `icacls` confirmed the restricted root, inherited child entries, and unchanged `F:\` ACL.
- `StorageService.snapshot()` against the real root reported `ready = true`, all directories present, `used = 0`, `work_used = 0`, and the configured quota/reserve values.
- The storage root contained zero files after testing, confirming tests did not write to production storage.

## 9. Security findings

- The absolute storage root is never returned by an API response.
- Storage paths are server-generated; client input cannot select a path or filename.
- Path traversal, unsupported collections, and Windows-reserved names are rejected.
- Checksum or size failure quarantines evidence instead of creating a target.
- Existing files are not overwritten by the storage service.
- Capacity rejection never deletes existing files.
- No new secret, token, client ID, or credential is logged, persisted, or returned.
- Storage failures return bounded categories without filesystem or provider details.
- The storage root ACL grants only the local account, `SYSTEM`, and Administrators; the rest of `F:` was not tightened or changed.
- `D:` was not accessed.
- No live provider request was made.
- The service and concurrency manager are in-process; multi-worker safety is not claimed.

## 10. Limitations and outstanding work

1. **No live downloader.** `POST /download` returns `503 download_unavailable` unless a transport is injected. A production transport needs provider-declared checksums, range/resume behavior, timeout/retry budgets, and a reviewed allowlist.
2. **Same physical disk.** `E:` and `F:` are partitions on Disk 0. A disk failure can affect the application and stored data together. Independent storage or verified off-device backups are required before production reliance.
3. **Logical quota.** The quota is not a separate partition and cannot guarantee 30 GiB is available when needed.
4. **In-process concurrency and recovery.** The single-ticket manager and startup recovery are per process. A multi-worker deployment needs shared locking and a single recovery owner.
5. **Restart, not range resume.** Interrupted downloads are restarted from the beginning.
6. **Retention is manual.** No scheduler runs retention or trash purge. Operator approval and monitoring are required.
7. **Migration not applied to the shared local database.** `resqnet-local.db` stays at `20261027_0001`; run `alembic upgrade head` only when applying all pending migrations is authorized.
8. **No raster processing.** Storage does not produce flood extents, confidence, or safety statements. A stored product is provider data only.
9. **No storage contract.** Storage responses are defined by server schemas; a versioned shared contract can be added when clients consume them.
10. **Disk-full and permission monitoring.** The service rejects operations safely, but there is no alerting on low free space, ACL changes, or repeated integrity failures.

## 11. Files

Created:

- `backend/app/storage/__init__.py`
- `backend/app/storage/config.py`
- `backend/app/storage/downloads.py`
- `backend/app/storage/errors.py`
- `backend/app/storage/paths.py`
- `backend/app/storage/retention.py`
- `backend/app/storage/service.py`
- `backend/app/satellite/retrieval.py`
- `backend/migrations/versions/20261101_0006_satellite_storage.py`
- `backend/tests/test_phase3_storage.py`
- `docs/phase-3-storage-implementation-report.md` (this report)
- `F:\RESQNET-DATA\` layout and restricted root ACL

Modified:

- `backend/app/core/config.py`
- `backend/app/core/models.py`
- `backend/app/satellite/schemas.py`
- `backend/app/satellite/repository.py`
- `backend/app/api/routes/satellite.py`
- `backend/app/main.py`
- `backend/.env.example`
- `docs/architecture.md`
- `docs/roadmap.md`
- `docs/api-contracts.md`
- `docs/security.md`
- `docs/local-development.md`

Not changed:

- `shared/contracts/satellite_product.v1.json`
- Existing catalogue rows
- `D:` in any form
- Existing files under the storage root (none existed)

## 12. Next authorized step

Before any real retrieval, review and approve: a transport implementation and its checksum/resume behavior, a shared concurrency and recovery design, retention scheduling and operator workflow, independent storage or backup, monitoring for capacity and integrity failures, and the exact database migration window for applying `20261101_0006` with the earlier pending revisions.
