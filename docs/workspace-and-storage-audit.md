# RESQNET-AI — Workspace and F: Storage Configuration Audit

**Status: audit complete; no project copy, database, migration, partition, or satellite data was modified.**

This audit verifies the primary workspace, compares it with the secondary copy, inspects the existing satellite storage configuration, assesses `F:\RESQNET-DATA` as the external data root, and defines the storage design and next implementation steps.

| Item | Result |
| --- | --- |
| Date | 2026-11-01 |
| Primary workspace | `E:\project\RESQNET-AI` (confirmed) |
| Secondary copy | `D:\project\RESQNET-AI` (exists) |
| Satellite data root | `F:\RESQNET-DATA` (**does not exist yet**) |
| E: capacity | 39,728,443,392 bytes total; 34,160,570,368 bytes free (about 31.8 GiB) |
| D: capacity | 43,334,496,256 bytes total; 11,203,465,216 bytes free (about 10.4 GiB) |
| F: capacity | 42,949,668,864 bytes total; 42,858,897,408 bytes free (about 39.9 GiB) |
| Physical disk | All three letters are partitions on Disk 0, a 256 GB Samsung NVMe SSD |
| E vs D source comparison | 1,845 project files; no E-only or D-only files; 499 content hashes identical |
| Existing satellite storage code | None; catalog metadata only |
| Live Copernicus request | No |
| Satellite imagery downloaded | No |
| Dependencies installed | No |
| Database or migration run | No |
| Files created by this audit | This document only |

---

## 1. Executive summary

The workspace and storage decisions are clear, but two infrastructure facts change the risk picture:

1. **`E:`, `D:`, and `F:` are partitions on the same physical SSD.** `D:` is a secondary copy of the project, not an independent backup. `F:` is a separate data partition, not separate hardware. A disk failure or filesystem corruption can affect all three at once.
2. **`F:\RESQNET-DATA` does not exist yet.** `F:` itself is a healthy, fixed NTFS volume with about 39.9 GiB free and is writable. It is suitable for a **single-pair** pilot under a bounded quota, but not for a multi-pair dataset.

The existing code has no satellite storage abstraction. Phase 2A stores catalog metadata only. There is no storage root setting, download client, checksum, manifest, atomic write path, quota guard, or cleanup job. That is consistent with the accepted Phase 2A scope and is exactly what Phase 2B must add.

The E: and D: copies matched exactly at the time of comparison:

- 1,845 non-cache project files in each tree.
- No files present only in E: or only in D:.
- No size differences.
- 499 source/config/documentation/artifact files content-hashed; all identical.
- All 189 `.git` metadata files identical.

However, D: has no independent value as a backup while it sits on the same SSD. The copies also have **no Git commits**: branch `main` has no history, no remote, and all project files are untracked. The D: copy is a file copy, not a versioned backup.

### 1.1 Recommended storage decision

Use `F:\RESQNET-DATA` as the external satellite data root, with a **20 GiB pilot quota**, a **10 GiB minimum free reserve**, a **3 GiB per-product cap**, a **12 GiB per-job work cap**, **one concurrent download**, and short retention. This fits a single baseline/event pair with a safe margin.

Do not use D: for imagery. Do not treat D: or F: as disaster recovery. A true backup requires separate physical media or an approved remote target, which is outside this audit's authorization.

---

## 2. Workspace verification

### 2.1 Path

The opened workspace is exactly the required path:

```text
POSIX:   /e/project/RESQNET-AI
Windows: E:/project/RESQNET-AI
Git top: E:/project/RESQNET-AI
```

No other workspace path is active.

### 2.2 Git state

| Item | State |
| --- | --- |
| Branch | `main` |
| Commits | None; `git log` reports no commits |
| Remote | None configured |
| Tracked files | None |
| `git status` | All project content shown as untracked (`??`) |
| `.git` size | 460 KB |
| `.git` file count | 189 |

This means there is no version history to reconstruct changes, no remote backup, and no commit-based comparison between E: and D:. Backup integrity currently depends on file-level copies and manifests, not Git.

No Git write, reset, clean, checkout, stage, commit, or push was performed.

### 2.3 Project structure

Top-level structure:

```text
E:\project\RESQNET-AI\
├─ .env.example
├─ .gitignore
├─ AGENTS.md
├─ README.md
├─ apps\
│  ├─ citizen-mobile\
│  ├─ main-web\
│  └─ rescue-dashboard\
├─ artifacts\              (332 MB of previous phase evidence)
├─ backend\
│  ├─ app\                 (FastAPI domains)
│  ├─ migrations\          (Alembic revisions)
│  └─ tests\
├─ docs\                   (45 documents)
├─ shared\contracts\
├─ tests\
├─ resqnet-local.db
└─ test.db
```

`apps/citizen-mobile` is the largest application directory at about 4.3 GB, primarily build output. `apps/main-web` is about 225 MB and `apps/rescue-dashboard` about 73 MB, including `node_modules`.

### 2.4 Latest Phase 2A and Phase 2B documentation

| Document | Size | SHA-256 |
| --- | --- | --- |
| `docs/phase-2a-satellite-intelligence-foundation.md` | 40,395 bytes | `4a88c427a669860051256bfc831d93d3b2f23b83f445e279e0627f708d7e5301` |
| `docs/phase-2b-readiness-audit.md` | 60,558 bytes | `073026a6838f4202879f20c9d0c3a329f1b92b916b7fe12f282deb7e732ae1b3` |

Both documents exist in E: and in D: with identical hashes.

Phase 2A records:

- 18 satellite endpoints and six satellite tables.
- Catalog metadata discovery only.
- No imagery download, raster processing, or flood extent.
- Jobs block safely without a processor.

Phase 2B records:

- Audit complete; implementation not started.
- Critical blockers: credentials, download authorization, storage authorization, download subsystem, raster processor, synchronous execution, provenance, validation, pagination and coverage.
- Exact acceptance criteria AC-01 through AC-43.
- A seven-stage implementation sequence starting with operator decisions and one bounded live catalog discovery.

One capacity figure in the Phase 2B audit is now stale: it recorded E: as 23 GB used and 15 GB free. The current check shows 5.6 GB used and 34.2 GB free. The difference occurred outside this audit; no files were deleted here. The new storage policy routes satellite data to F:, so the E: figure does not change the data-root decision, but the Phase 2B document should be corrected when documentation updates are next authorized.

---

## 3. E: versus D: comparison

### 3.1 Method

The comparison was read-only and did not write to either tree.

- Walked both trees and compared relative paths and file sizes.
- Excluded `.git`, `.venv`, `.test-tmp`, `node_modules`, `__pycache__`, and `.pytest_cache` from the general project comparison; `.git` was compared separately.
- Content-hashed 499 files under `docs/`, `shared/`, `tests/`, `backend/app/`, `backend/tests/`, `backend/migrations/`, `artifacts/`, application source/manifests, and top-level project files.
- Compared `.git` file paths, sizes, and hashes separately because Git metadata is part of the project state.

### 3.2 Results

| Comparison | Result |
| --- | --- |
| Project files in E: | 1,845 |
| Project files in D: | 1,845 |
| Files only in E: | 0 |
| Files only in D: | 0 |
| Files with different size | 0 |
| Files content-hashed | 499 |
| Files with different hash | 0 |
| `.git` files in each | 189 |
| `.git` path/size/hash differences | 0 |
| Phase 2A document | Identical hash |
| Phase 2B document | Identical hash |

D: was created at approximately 16:45–16:46 local time, after the latest Phase 2A/Phase 2B documentation write at 16:12. The comparison therefore covers the latest satellite documentation.

### 3.3 Exclusions and transient differences

| Area | Observation | Interpretation |
| --- | --- | --- |
| `.venv` | 4,849 files, 95 MB in both | Copied environment; contents were not hashed and it should not be treated as an independently validated toolchain |
| `backend/.test-tmp` | About 50 MB in both | Test scratch databases; ephemeral |
| Root `.test-tmp` | E: not readable due to permissions; D: contains about 1.5 MB of test databases | Test cache only; not project source |
| `node_modules`, build/dist, `__pycache__` | Excluded from path comparison | Regenerable dependencies/build output; not authoritative source |

No source, configuration, contract, migration, documentation, artifact, APK, report, or database file was found missing from D:.

### 3.4 What the comparison does not guarantee

- D: is a **point-in-time copy**. Changes made in E: after 16:46 are not synchronized.
- This new audit document is being created in E: after that copy. It will therefore be the first E-only file unless a separately authorized backup is made.
- Both copies have the same empty Git history. D: cannot be used to recover an earlier version through Git.
- D: is on the same physical disk as E:. It does not protect against SSD failure, controller failure, filesystem corruption, ransomware affecting the volume, or theft of the machine.
- D: has only about 10.4 GiB free. It has no capacity for satellite imagery and should not be used for it.

### 3.5 Physical disk mapping

`Get-Partition` reports:

| Drive | Disk | Partition | Size |
| --- | --- | --- | --- |
| D: | 0 | 4 | 43,334,500,352 bytes |
| F: | 0 | 7 | 42,949,672,960 bytes |
| E: | 0 | 5 | 39,728,447,488 bytes |

`Get-PhysicalDisk` reports one device:

```text
DeviceId 0
FriendlyName SAMSUNG MZVLQ256HBJD-00B00
MediaType SSD
BusType NVMe
Size 256,060,514,304 bytes
HealthStatus Healthy
```

Consequences:

- The primary, secondary copy, and satellite data root share one failure domain.
- Partition separation provides logical isolation and quota control, not redundancy.
- F: capacity cannot grow without changing partitions, which this audit is explicitly forbidden to do.
- A bounded single-pair pilot fits. A multi-pair dataset or a real backup strategy needs external storage.

---

## 4. Existing satellite storage configuration

### 4.1 Environment variables present

`.env.example` contains only catalog discovery settings:

| Variable | Current default | Purpose |
| --- | --- | --- |
| `RESQNET_SATELLITE_PROVIDER` | `disabled` | Enables the Copernicus catalog adapter |
| `RESQNET_COPERNICUS_CLIENT_ID` | empty | OAuth client ID |
| `RESQNET_COPERNICUS_CLIENT_SECRET` | empty | OAuth client secret |
| `RESQNET_SATELLITE_MAX_RESULTS` | `100` | Discovery result bound |
| `RESQNET_RATE_LIMIT_SATELLITE_REQUESTS` | `10` | Discovery rate limit |

Additional settings exist in `backend/app/core/config.py` with defaults:

- `RESQNET_SATELLITE_CATALOG_URL`
- `RESQNET_SATELLITE_TOKEN_URL`
- `RESQNET_SATELLITE_TIMEOUT_SECONDS`

There is **no** storage root, quota, free-space reserve, download directory, retention, cleanup, checksum, manifest, S3, or OData setting in the current configuration.

`SATELLITE_DATA_API_KEY` appears in `.env.example` as a future placeholder but is not read by any backend, frontend, or shared code. It is not a storage setting and must not be mistaken for a CDSE credential.

### 4.2 Backend storage abstractions

No storage abstraction exists.

- `backend/app/satellite/` contains `geometry.py`, `jobs.py`, `provider.py`, `repository.py`, `schemas.py`, `service.py`, and `__init__.py`.
- There is no `storage.py`, `download.py`, `manifest.py`, `cleanup.py`, or S3/OData client.
- There are no uses of `shutil.disk_usage`, `os.replace`, `tempfile`, or atomic-file helpers in backend application code.
- No satellite model has a storage locator, checksum, byte count, retrieval time, or storage state.
- No migration exists for imagery, blob, download, or storage-state fields.
- `SatelliteProductModel` stores catalog metadata only, with no download locator.
- `SatelliteProcessingJobModel` has status, progress, error category, and timestamps, but no attempt count, lease, heartbeat, worker identity, or download state.
- `SatelliteAnalysisResultModel` has quality and confidence but no complete download/processing provenance.

The current service writes catalog rows only. No code can write imagery to disk, which matches the Phase 2A safety boundary.

### 4.3 Documentation state

`docs/security.md` already states the correct future rule:

> Raw imagery, when a future processor is authorized, must be stored outside the application source tree with explicit disk/quota checks.

`docs/architecture.md` and `docs/api-contracts.md` describe the satellite domain as metadata-only and explicitly exclude download and raster processing. `docs/phase-2b-readiness-audit.md` proposes a storage root, quota, reserve, atomic writes, and cleanup, but none of it is implemented or configured.

The new decision adds a concrete path that did not exist in those documents: `F:\RESQNET-DATA`.

---

## 5. F: integration assessment

### 5.1 Volume facts

| Property | Value |
| --- | --- |
| Path | `F:\` |
| Label | `New Volume` |
| Filesystem | NTFS |
| Drive type | Fixed |
| Health | Healthy |
| Owner | `NT AUTHORITY\SYSTEM` |
| Total size | 42,949,668,864 bytes (about 40 GiB) |
| Free space | 42,858,897,408 bytes (about 39.9 GiB) |
| Used space | 90,771,456 bytes (about 86.5 MiB) |
| Writable by current session | Yes |
| Existing root contents | `System Volume Information` only |
| `F:\RESQNET-DATA` | **Does not exist** |

No directory was created, no ACL was changed, and no file was written to F: during this audit.

### 5.2 Integration model

`F:\RESQNET-DATA` should be an **external, operator-managed storage root**, not a repository directory and not a web-served directory.

Integration rules:

- The application receives the root by configuration, never by user input.
- The root is absolute and outside `E:\project\RESQNET-AI`.
- The application does not create the root automatically. It fails closed if the configured root is missing or not writable.
- Imagery is never stored in the repository, in `artifacts/`, in the SQLite database, or in D:.
- The API never returns an absolute filesystem path or a direct file URL. It may return storage state and byte counts.
- The backend process is the only reader/writer. No SMB share, static file mapping, or browser access.
- Relative locators are stored in the database; the absolute root stays in server configuration.
- Paths use opaque IDs and sanitized provider product IDs, not location names or AOI descriptions.

### 5.3 Security observations

The current `F:\` root ACL is broad:

```text
BUILTIN\Administrators:(F)
NT AUTHORITY\SYSTEM:(F)
NT AUTHORITY\Authenticated Users:(M)
BUILTIN\Users:(RX)
```

`Authenticated Users` has Modify permission on the volume root, and `Users` has Read/Execute. That is not an appropriate ACL for an application data root containing derived analysis outputs.

Before storing data, the operator should create `F:\RESQNET-DATA` with inheritance disabled and a restrictive ACL:

- `SYSTEM`: Full control.
- `Administrators`: Full control.
- The dedicated RESQNET service account (or the current interactive account if that is the documented service identity): Modify.
- Remove `Authenticated Users` and general `Users` access.
- Do not share the directory over SMB.
- Do not map it to a web server.

Encryption at rest was not verified in this audit. Raw Copernicus imagery is public, but derived outputs and AOI-linked results may reveal sensitive locations. The operator should confirm BitLocker or another approved encryption control before storing derived outputs beyond a short pilot.

### 5.4 Is F: suitable for a bounded single-pair pilot?

**Yes, with limits.**

- One Sentinel-1 GRD baseline/event pair is estimated at 1.4–3.4 GB compressed, with a peak working footprint of roughly 5–14 GiB.
- F: has about 39.9 GiB free.
- A 20 GiB quota with a 10 GiB reserve leaves enough headroom for one pair and its working data.
- F: is NTFS, fixed, healthy, and writable.
- F: is not suitable for 5 or more pairs: the Phase 2B estimate for 5 pairs is 25–70 GiB peak, which exceeds or nearly exhausts the volume.
- F: is not independent storage. A disk failure affects E:, D:, and F: together.

### 5.5 Physical disk capacity caveat

All three letters are partitions on the same 256 GB NVMe device. F: has 40 GiB allocated. The remaining capacity is consumed by other partitions, including E: and D:. Do not attempt to grow F: by shrinking another partition during Phase 2B. If the pilot needs more space, use an external drive or an approved network target, with explicit authorization.

---

## 6. Proposed directory structure

The following tree is a design proposal. It was not created.

```text
F:\RESQNET-DATA\
├─ .resqnet-storage.json
├─ incoming\
│  └─ <job_id>\
│     └─ <safe_product_id>.part
├─ raw\
│  └─ copernicus\
│     └─ sentinel-1-grd\
│        └─ <yyyy>\
│           └─ <mm>\
│              └─ <safe_product_id>\
│                 ├─ product.zip
│                 ├─ product.sha256
│                 └─ product.json
├─ work\
│  └─ <job_id>\
├─ derived\
│  └─ <org_id>\
│     └─ <acquisition_id>\
│        ├─ baseline\
│        │  └─ sigma0.tif
│        └─ event\
│           └─ sigma0.tif
├─ outputs\
│  └─ <org_id>\
│     └─ <acquisition_id>\
│        └─ <result_id>\
│           ├─ flood_extent.geojson
│           ├─ result.json
│           └─ preview.png
├─ manifests\
│  ├─ downloads\
│  │  └─ <yyyy>\<mm>\<safe_product_id>.json
│  └─ jobs\
│     └─ <yyyy>\<mm>\<job_id>.json
├─ logs\
│  ├─ app\
│  │  └─ <yyyy>\<mm>\<dd>.log
│  └─ worker\
│     └─ <yyyy>\<mm>\<dd>.log
├─ quarantine\
│  └─ <yyyy>\<mm>\<dd>\<id>\
├─ backups\
│  └─ metadata\
│     └─ <yyyy>\<mm>\<dd>\
└─ .trash\
   └─ <yyyy>\<mm>\<dd>\
```

### 6.1 Purpose of each directory

| Directory | Purpose | Retention |
| --- | --- | --- |
| `.resqnet-storage.json` | Root marker: schema version, created time, owner label, configured quota/reserve. No secrets. | Permanent |
| `incoming\` | In-progress `.part` files only; same volume as raw for atomic rename | Deleted on success or failure |
| `raw\` | Immutable provider archives and checksum sidecars | 7 days after successful processing, or pilot-defined |
| `work\` | Job scratch: crops, reprojected bands, intermediate masks | Deleted at job completion |
| `derived\` | Reusable calibrated/terrain-corrected rasters, organization-scoped | 30 days, operator-configurable |
| `outputs\` | Final extent vectors, result JSON, previews | 90 days, operator-configurable |
| `manifests\` | Immutable download and job manifests | At least 1 year; metadata, not imagery |
| `logs\` | Application/worker logs with no secrets or precise coordinates | 30 days, rotated |
| `quarantine\` | Failed checksum, unsafe archive, or corrupt files; never executed | 7 days, then operator-reviewed deletion |
| `backups\` | Reserved for separately authorized metadata/derived backups | Manual only; never automatic |
| `.trash\` | Staged deletions before final removal | Emptied by cleanup after review |

### 6.2 Raw versus derived versus outputs

- **Raw** is provider data. It is public Copernicus imagery, not tenant-private. It may be deduplicated globally by provider, product ID, and checksum. The database still scopes each organization's product record.
- **Derived** and **outputs** are organization-scoped because they encode analysis choices and AOI-linked results. Use opaque organization and acquisition UUIDs in paths.
- Do not put organization names, AOI names, coordinates, or user identities in filenames.
- Keep raw immutable. A reprocessing run reads raw and writes a new derived/output version; it never overwrites the provider archive.
- A manifest is the authority for what a file is, where it came from, and whether it was verified. The filesystem alone is not provenance.

### 6.3 Path and filename rules

- Sanitize provider product IDs to `[A-Za-z0-9._-]`, maximum 128 characters.
- Reject Windows reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`).
- Reject trailing dots/spaces and path separators.
- If a sanitized ID would collide, append a short SHA-256 prefix.
- Resolve every final path and verify it remains under the configured root.
- Reject symlinks, junctions, and reparse points at every path component.
- Store relative locators in the database, never absolute drive paths.
- Open files with exclusive create semantics where available; never follow an existing link.
- Do not serve the root through FastAPI static files, nginx, IIS, or SMB.

---

## 7. Quotas, free-space reserve, atomic writes, and failure handling

### 7.1 Recommended pilot values

These are proposals for operator approval. They are not current configuration.

| Setting | Proposed value | Rationale |
| --- | --- | --- |
| Storage backend | `filesystem` | Local pilot; no cloud storage dependency |
| Download enabled | `false` by default | Explicit authorization required |
| Download transport | `disabled` until chosen | S3 or OData decision still open |
| Storage root | `F:\RESQNET-DATA` | External to the repository |
| Logical quota | 20 GiB (21,474,836,480 bytes) | Fits one pair with headroom; far below 40 GiB |
| Minimum free reserve | 10 GiB (10,737,418,240 bytes) | Protects the volume and OS |
| Per-product hard cap | 3 GiB (3,221,225,472 bytes) | Covers dual-pol GRD variability |
| Per-job work cap | 12 GiB (12,884,901,888 bytes) | Bounds temporary rasters |
| Max concurrent downloads | 1 | Predictable disk and quota use |
| Download timeout | 600 seconds | Large-file tolerance |
| Max retries | 3 | Bounded retry, honors `Retry-After` |
| Raw retention | 168 hours | Allows reprocessing without re-download |
| Derived retention | 30 days | Reuse across jobs |
| Output retention | 90 days | Operational review window |
| Log retention | 30 days | Diagnostics without unbounded growth |
| Quarantine retention | 7 days | Investigation window |
| Cleanup enabled | `false` initially | Run dry-run first |
| Cleanup dry-run | `true` initially | Verify candidate deletions before enabling |

### 7.2 Fit calculation

- F: total: about 39.9 GiB free.
- Quota: 20 GiB.
- Reserve: 10 GiB.
- Worst-case single-pair peak: about 14 GiB.
- After a 14 GiB peak, free space remains about 25.9 GiB, well above the 10 GiB reserve.
- Even at the full 20 GiB quota, free space remains about 19.9 GiB, still above reserve.
- Five pairs at 25–70 GiB peak do not fit. Do not attempt a multi-pair pilot on this volume.

The quota is a logical cap on RESQNET data. The free-space reserve is a physical-volume guard. Both must pass before a download begins.

### 7.3 Preflight algorithm

Before any provider request or file creation:

```text
root = resolve(configured_storage_root)

if root is missing, not a directory, or not writable:
    fail storage_root_unavailable

free = filesystem_free_bytes(root)
used = logical_usage_bytes(root)          # index or reconciled scan
expected = product.size_bytes or configured_estimate

if expected > max_product_bytes:
    fail download_too_large

if used + expected > quota_bytes:
    fail storage_quota_exceeded

if free - expected < min_free_bytes:
    fail storage_insufficient_space

acquire storage lock
repeat free-space check immediately before streaming
stream to incoming/<job_id>/<product>.part
```

During streaming:

- Count bytes and enforce the per-product cap.
- Re-check free space every 64 MiB.
- Abort immediately if free space would fall below the reserve.
- On abort, close and delete the `.part` file.
- Do not leave a partial file for a later process to mistake for a product.

### 7.4 Atomic write sequence

1. Acquire an exclusive storage lock. A lock file with PID, timestamp, and stale timeout is sufficient for a single-worker pilot; a database advisory lock is preferred if a worker pool is added.
2. Run the preflight checks.
3. Create `incoming\<job_id>` with restrictive permissions.
4. Open `<safe_product_id>.part` with exclusive-create semantics.
5. Stream the response, compute SHA-256 while writing, count bytes, and enforce caps.
6. Flush and `fsync` the file; close it before rename.
7. Verify byte count and checksum. Use the provider checksum if available, and always record our own SHA-256.
8. Ensure the destination directory exists and is under the root.
9. Use `os.replace` to move the verified file into `raw\...`. The temporary and final paths must be on the same volume; cross-volume moves are not atomic.
10. Write the manifest to a temporary file in the destination directory, flush/fsync, then `os.replace` it.
11. Update the database storage state to `stored` or `verified`.
12. Release the lock.

If the database update fails after the file commit, leave the blob and manifest in place, mark the database row `orphaned` or `unverified`, and reconcile later. Do not delete a committed blob blindly.

### 7.5 Windows-specific requirements

- NTFS `os.replace` is atomic only within the same volume. Keep `incoming`, `work`, `raw`, `derived`, and `outputs` on F:.
- Close file handles before rename; antivirus or indexing can hold handles briefly. Retry a bounded number of times with a short delay.
- Reject junctions and reparse points; `Path.resolve()` alone is not enough for a security boundary.
- Do not use reserved device names or trailing dots/spaces.
- Do not assume POSIX mode bits; use NTFS ACLs.
- Do not rely on directory `fsync` on Windows; flush the file and use atomic rename, then update the manifest and database.
- Keep the storage root out of any Windows library, sync client, or web root.

### 7.6 Insufficient-space and quota failure behavior

| Condition | Detection | Result | Cleanup |
| --- | --- | --- | --- |
| Storage disabled | Configuration | `storage_disabled`; no request | None |
| Root missing or not a directory | Startup or preflight | `storage_root_unavailable`; 503 | None |
| Root not writable | Preflight | `storage_permission_denied`; 503 | None |
| Logical quota exceeded | Preflight | `storage_quota_exceeded`; 507 or 409 | None |
| Free space below reserve | Preflight or mid-stream | `storage_insufficient_space`; 507 or 409 | Delete `.part`; no final file |
| Product larger than cap | Preflight or mid-stream | `download_too_large`; 422 | Delete `.part` |
| Network timeout or reset | Stream | bounded retry; then `download_failed` | Delete `.part` |
| `401`/`403` | Transport | `download_authentication_failed`; no retry storm | Delete `.part` |
| `429` | Transport | honor `Retry-After`; bounded retry | Delete `.part` on final failure |
| Checksum mismatch | After stream | `checksum_mismatch`; optional one retry | Delete `.part`; quarantine if investigating |
| Disk I/O or permission error | Write | `storage_io_error` or `storage_permission_denied` | Delete `.part`; no retry if permission |
| Manifest write failure after blob commit | Commit | `manifest_failed`; mark blob orphaned | Reconciliation, not immediate deletion |
| Unsafe archive or path | Extraction | `archive_unsafe` or `path_unsafe` | Move to quarantine; never execute |
| Cleanup failure | Maintenance | `cleanup_failed`; keep files | Retry with dry-run and operator visibility |

The job must end `failed` with a bounded category and no analysis result. Partial files must never be visible as stored products. Storage errors must not become a generic 500 with a stack trace.

### 7.7 Reconciliation and cleanup

- On startup, compare database storage states with filesystem manifests.
- Mark rows whose files are missing as `missing`; do not fabricate a product.
- Mark files with no database row as `orphaned`; do not delete automatically until a dry-run review.
- Recompute logical usage from the manifest index at startup and after cleanup.
- Cleanup order: `.trash`, `work`, expired `raw`, expired `derived`, expired `outputs`, expired `logs`, reviewed `quarantine`. Never delete outside the root.
- Run cleanup in dry-run mode first and record the candidate list.
- Use a `.trash` staging directory and delayed deletion so an operator can recover a mistaken cleanup.
- Keep manifests longer than the blobs they describe; provenance survives file deletion.

---

## 8. Application and documentation changes eventually needed

No change is made by this audit. The following are the expected implementation changes after authorization.

### 8.1 Configuration

Add to `backend/app/core/config.py` and `.env.example`:

| Variable | Purpose | Proposed pilot value |
| --- | --- | --- |
| `RESQNET_SATELLITE_STORAGE_BACKEND` | Storage implementation | `filesystem` |
| `RESQNET_SATELLITE_DOWNLOAD_ENABLED` | Master download switch | `false` |
| `RESQNET_SATELLITE_DOWNLOAD_TRANSPORT` | Transport selector | `disabled` until chosen |
| `RESQNET_SATELLITE_STORAGE_ROOT` | Absolute external root | `F:\RESQNET-DATA` |
| `RESQNET_SATELLITE_STORAGE_QUOTA_BYTES` | Logical quota | `21474836480` (20 GiB) |
| `RESQNET_SATELLITE_MIN_FREE_BYTES` | Physical reserve | `10737418240` (10 GiB) |
| `RESQNET_SATELLITE_MAX_DOWNLOAD_BYTES` | Per-product cap | `3221225472` (3 GiB) |
| `RESQNET_SATELLITE_MAX_JOB_WORK_BYTES` | Per-job scratch cap | `12884901888` (12 GiB) |
| `RESQNET_SATELLITE_MAX_CONCURRENT_DOWNLOADS` | Concurrency | `1` |
| `RESQNET_SATELLITE_DOWNLOAD_TIMEOUT_SECONDS` | Stream timeout | `600` |
| `RESQNET_SATELLITE_DOWNLOAD_MAX_RETRIES` | Bounded retry | `3` |
| `RESQNET_SATELLITE_RETENTION_RAW_HOURS` | Raw retention | `168` |
| `RESQNET_SATELLITE_RETENTION_DERIVED_DAYS` | Derived retention | `30` |
| `RESQNET_SATELLITE_RETENTION_OUTPUT_DAYS` | Output retention | `90` |
| `RESQNET_SATELLITE_CLEANUP_ENABLED` | Cleanup switch | `false` initially |
| `RESQNET_SATELLITE_CLEANUP_DRY_RUN` | Safe first run | `true` |

Transport-specific settings, only after the transport decision:

- `RESQNET_CDSE_S3_ENDPOINT`
- `RESQNET_CDSE_S3_REGION`
- `RESQNET_CDSE_S3_BUCKET`
- `RESQNET_CDSE_S3_ACCESS_KEY_ID`
- `RESQNET_CDSE_S3_SECRET_ACCESS_KEY`
- `RESQNET_CDSE_ODATA_URL` (only if OData is approved)

Validation rules:

- Root must be absolute, exist, be a directory, and be writable.
- Root must not be inside `E:\project\RESQNET-AI` or any configured project root.
- Quota must be positive.
- Reserve must be non-negative and less than quota.
- Per-product cap must be positive and less than quota.
- Per-job work cap must be positive and less than quota.
- Retention values must be positive.
- Configured but missing root fails closed; the application must not create it automatically.
- No secret may be included in a validation error, log line, or API response.

### 8.2 Database models and migration

Recommended additive migration `20261101_0006_satellite_storage.py`:

- New `satellite_storage_blobs` table:
  - `id`
  - `provider`
  - `provider_product_id`
  - `collection`
  - `checksum_sha256`
  - `byte_count`
  - `relative_locator`
  - `storage_state`
  - `retrieved_at`
  - `verified_at`
  - `last_accessed_at`
  - `manifest_relative_path`
  - `created_at`
  - unique `(provider, provider_product_id, checksum_sha256)`
  - index on `storage_state`
- `satellite_products`: add `blob_id` reference (or equivalent storage reference) and keep catalog metadata separate from file state.
- `satellite_processing_jobs`: add `attempt_count`, `lease_owner`, `lease_expires_at`, `heartbeat_at`, and a download state if download is a job stage.
- `satellite_analysis_results`: add a `provenance` JSON field, or explicit software/ancillary/checksum fields, so the result is reproducible.
- No backfill is needed because no blobs exist.
- The migration must be tested on temporary SQLite and, if available, PostgreSQL databases. Do not run it on a production-like database without authorization.

### 8.3 New backend modules

| Module | Responsibility |
| --- | --- |
| `backend/app/satellite/storage.py` | Storage protocol, filesystem backend, quota/free-space guard, atomic writer, path safety |
| `backend/app/satellite/downloads.py` | Transport protocol, S3/OData clients, streamed download, retry policy |
| `backend/app/satellite/manifests.py` | Manifest schema and atomic JSON writer |
| `backend/app/satellite/cleanup.py` | Retention, reconciliation, `.trash`, dry-run reporting |
| `backend/app/satellite/worker.py` (or equivalent) | Job claim, lease, heartbeat, stage execution |
| `backend/tests/test_satellite_storage.py` | Quota, reserve, atomicity, path safety, checksum, disk-full |
| `backend/tests/test_satellite_download.py` | Fake-server success and every failure class |
| `backend/tests/test_satellite_cleanup.py` | Retention and orphan reconciliation |

### 8.4 Service, jobs, routes, and contracts

- `service.py`: preflight storage checks; enqueue instead of synchronous processing; map storage failures to bounded categories.
- `jobs.py`: add download/processing stages or stage fields without breaking the existing transition graph; add lease/attempt semantics.
- `routes/satellite.py`: add `GET /satellite/storage` for analyst-only capacity/state; add product/job storage state to read responses; no absolute paths.
- `schemas.py` and `shared/contracts`: add storage status, download state, checksum, manifest, and provenance fields as additive changes; version the contracts.
- `main.py`: construct the storage backend at startup, disabled by default; fail closed if configured incorrectly; do not create the root.
- `middleware.py`/error handling: add bounded storage error mappings.

### 8.5 Documentation

Eventually update:

- `docs/architecture.md`: external storage boundary, blob/product separation, job stages, no imagery in the database.
- `docs/security.md`: ACLs, path containment, archive safety, encryption, no web serving, retention.
- `docs/api-contracts.md`: storage status, download state, new error codes, provenance fields.
- `docs/local-development.md`: F: root setup, environment variables, permissions, capacity checks.
- `README.md`: storage architecture and pilot limits.
- `.env.example`: variable names with empty or proposed non-secret values; no credentials.
- New `docs/satellite-storage-operations.md`: provisioning, quota, cleanup, reconciliation, incident response, backup limits.
- `docs/phase-2b-readiness-audit.md`: correct the stale E: capacity snapshot and record the F: decision after authorization.
- `AGENTS.md`: optionally add the data-root rule so future work does not place imagery in the repository.

### 8.6 Dependencies

- The current `backend/requirements.txt` contains FastAPI, Uvicorn, pytest, httpx, SQLAlchemy, Alembic, and psycopg.
- No S3 client is installed. If S3 is chosen, a pinned, minimal client is a new dependency requiring explicit approval.
- OData can use the existing `httpx` client.
- Raster dependencies remain out of scope for this storage audit and require separate approval.
- No dependency was installed.

---

## 9. Exact next implementation steps

These steps are sequenced so storage safety is proven before any live imagery is requested. None is authorized by this audit.

### Step 0 — Operator provisioning and written limits

Operator actions:

1. Create `F:\RESQNET-DATA`.
2. Disable inheritance and set a restrictive ACL: SYSTEM and Administrators full control; the documented RESQNET service identity modify; remove `Authenticated Users` and general `Users`.
3. Confirm the pilot limits: 20 GiB quota, 10 GiB reserve, 3 GiB per product, 12 GiB work cap, one concurrent download, retention values.
4. Confirm the storage root is not shared over SMB and not mapped into a web server.
5. Confirm encryption-at-rest status for derived outputs.
6. Confirm a separate backup target is out of scope or identify one.

Gate: a written approval exists; the root exists and is writable; no credentials or imagery are involved yet.

### Step 1 — Fix the time-dependent freshness test

Files:

- `backend/tests/phase1b_support.py`
- No production code change.

Change:

- Make default GDACS `from_date` and `modified` relative to `NOW`.
- Keep explicit timestamp arguments for stale-case tests.
- Keep the assertion in `test_ingestion_service_phase1b.py` unchanged.

Verification:

```text
python -m pytest backend/tests/test_ingestion_service_phase1b.py -q
```

Gate: the previously failing test passes; no other behavior changes.

### Step 2 — Add storage configuration and a filesystem storage backend

Files:

- `backend/app/core/config.py`
- `.env.example`
- New `backend/app/satellite/storage.py`
- New `backend/tests/test_satellite_storage.py`

Scope:

- Add the settings and validation rules from section 8.1.
- Implement `StorageBackend` protocol and `FilesystemStorage`.
- Implement root resolution, path containment, free-space checks, quota checks, lock file, atomic write helper, and checksum.
- Keep download disabled by default.
- Do not create `F:\RESQNET-DATA` automatically.

Verification:

- Tests use `tmp_path` and injected disk-usage values.
- Tests cover missing root, not-writable root, path traversal, symlink/junction rejection, quota exceeded, free-space reserve, atomic replace, and mid-stream abort.
- No live provider request.
- No production database or migration.

Gate: storage module tests pass; a manual read-only preflight against `F:\RESQNET-DATA` reports the expected free space and quota state once the root exists.

### Step 3 — Add additive storage schema on a temporary database

Files:

- New `backend/migrations/versions/20261101_0006_satellite_storage.py`
- `backend/app/core/models.py`
- Model/contract tests.

Scope:

- Add `satellite_storage_blobs`.
- Add product `blob_id`, job lease/attempt fields, and result provenance fields.
- Keep the migration additive and reversible.

Verification:

- Create a temporary SQLite database, run `alembic upgrade head`, inspect tables, run `alembic downgrade`, and re-upgrade.
- Do not run against `resqnet-local.db`, `test.db`, or any existing project database.
- If PostgreSQL is unavailable, record that the PostgreSQL path is unverified.

Gate: temp-database upgrade/downgrade succeeds; existing Phase 2A tables remain intact.

### Step 4 — Implement download transport against a local fake server

Files:

- New `backend/app/satellite/downloads.py`
- New `backend/app/satellite/manifests.py`
- New `backend/tests/test_satellite_download.py`

Scope:

- Implement the selected transport only after the operator chooses S3 or OData.
- Stream to `incoming`, enforce caps, hash, verify, atomically commit, and write a manifest.
- Implement bounded retry, `Retry-After`, and cleanup.
- Support a local fake S3/OData server for tests.
- Keep live download disabled.

Verification:

- Success, 401, 403, 404, 429, timeout, reset, truncation, oversized response, checksum mismatch, disk-full, permission error, and unsafe path cases.
- No partial file remains after failure.
- Manifest and database state are consistent or marked orphaned.
- No live Copernicus request.

Gate: all fake-server tests pass; storage usage returns to the pre-test baseline after cleanup.

### Step 5 — Add cleanup, reconciliation, and worker lifecycle

Files:

- New `backend/app/satellite/cleanup.py`
- New worker module.
- New tests for cleanup and lease recovery.

Scope:

- Startup reconciliation of database states and files.
- Dry-run cleanup report.
- Retention enforcement.
- Job lease, heartbeat, stale recovery, and cancellation.
- Progress visibility.
- No raster processor yet.

Verification:

- Dry-run deletes nothing.
- Expired files move to `.trash` and are removed only in a later pass.
- Missing/orphaned files are reported, not silently accepted.
- A killed worker is recovered without duplicate results.
- No live download or processing.

Gate: cleanup and lease tests pass; the full backend suite is green after the freshness fix.

### Step 6 — Bounded live single-pair pilot

This step requires a separate authorization that names:

- The CDSE credential presence.
- The chosen download transport.
- The pilot AOI.
- The baseline/event pair or discovery window.
- The maximum download count.
- The stop condition.

Sequence:

1. Run one bounded live catalog discovery; record evidence.
2. Download one pair into `F:\RESQNET-DATA` under the quota guard.
3. Verify manifest, checksum, and storage state.
4. Stop before raster processing unless processing is separately authorized.
5. Record actual bytes, free space before/after, elapsed time, and any failures.
6. Do not proceed to a second pair without reviewing the result.

Gate: one pair stored and verified; free space remains above reserve; no secret in logs; no partial files; no unverified result.

### Step 7 — Processing and validation

Only after Steps 0–6 and a separate processing authorization:

- Add approved raster dependencies.
- Implement preprocessing and change detection.
- Produce one estimated extent with full provenance.
- Validate against a labeled reference or explicitly leave confidence `unassessed`.
- Keep satellite output separate from incidents, verification, risk, and alerts.

Gate: deterministic synthetic test; one real result; accuracy or explicit inability to assess; no fabricated extent.

---

## 10. Risks and open decisions

| Risk or decision | Current state | Required action |
| --- | --- | --- |
| E:, D:, F: share one physical SSD | Confirmed | Treat D: as a copy, not backup; use external media for real backup |
| D: has no independent failure protection | Confirmed | Do not claim disaster recovery; document the limitation |
| `F:\RESQNET-DATA` missing | Confirmed | Operator creates it after approval |
| F: ACL is broad | `Authenticated Users` has Modify on `F:\` | Restrict the new root's ACL before storing data |
| Encryption at rest | Not verified | Confirm BitLocker or approved equivalent for derived outputs |
| No Git history or remote | Confirmed; no commits | Do not rely on Git for backup; consider a first commit later, with authorization |
| D: copy becomes stale | Point-in-time copy | Define an authorized sync/backup procedure; do not auto-copy now |
| No CDSE credentials | Confirmed | Operator provisions; never expose values |
| Download transport unresolved | S3 recommended; OData flow differs | Operator decision before transport code |
| F: capacity for multi-pair | 39.9 GiB free; 5 pairs need 25–70 GiB peak | Limit pilot to one pair; use external storage for more |
| No storage abstraction | Confirmed | Implement `storage.py` and tests first |
| No downloader/checksum/manifest | Confirmed | Implement behind disabled switches |
| Synchronous job execution | Confirmed | Add worker/lease before real raster jobs |
| No raster dependencies | Confirmed | Separate approval; do not install now |
| Time-dependent test failure | Confirmed | Fix fixture test-only before baseline |
| Stale E: capacity in Phase 2B doc | 15 GB recorded vs 31.8 GiB now | Correct when documentation changes are authorized |
| New audit document E-only | Created after D copy | Do not copy to D without authorization |

---

## 11. Evidence appendix

### 11.1 Workspace

```text
POSIX:   /e/project/RESQNET-AI
Windows: E:/project/RESQNET-AI
Git top: E:/project/RESQNET-AI
Branch: main
Commits: none
Remote: none
Git status: all project content untracked
```

### 11.2 Capacity

```text
E: total 39,728,443,392; used 5,567,873,024; free 34,160,570,368
D: total 43,334,496,256; used 32,131,031,040; free 11,203,465,216
F: total 42,949,668,864; used 90,771,456; free 42,858,897,408
```

F: volume:

```text
Filesystem: NTFS
DriveType: Fixed
HealthStatus: Healthy
Owner: NT AUTHORITY\SYSTEM
F:\RESQNET-DATA: missing
F: writable: yes
```

Physical disk:

```text
Disk 0
SAMSUNG MZVLQ256HBJD-00B00
SSD, NVMe
256,060,514,304 bytes
Healthy
E:, D:, F: all on Disk 0
```

### 11.3 E vs D comparison

```text
Project files: 1,845 in E; 1,845 in D
Only in E: 0
Only in D: 0
Size differences: 0
Content-hashed: 499
Hash differences: 0
.git files: 189 in each
.git differences: 0
```

Excluded from the general comparison: `.git` (compared separately), `.venv`, `.test-tmp`, `node_modules`, `__pycache__`, `.pytest_cache`.

### 11.4 Satellite documentation hashes

```text
phase-2a-satellite-intelligence-foundation.md
4a88c427a669860051256bfc831d93d3b2f23b83f445e279e0627f708d7e5301

phase-2b-readiness-audit.md
073026a6838f4202879f20c9d0c3a329f1b92b916b7fe12f282deb7e732ae1b3
```

### 11.5 Existing storage code search

- No `storage.py`, `download.py`, `manifest.py`, or `cleanup.py` in `backend/app`.
- No storage root, quota, reserve, retention, checksum, or manifest fields in satellite models.
- No filesystem atomic-write or disk-usage helpers in backend application code.
- `.env.example` contains catalog settings only; `SATELLITE_DATA_API_KEY` is an unused placeholder.

### 11.6 Preservation

- No file was written to D:.
- No file was written to F:.
- No directory was created on F:.
- No partition was resized.
- No database was opened for writing.
- No migration was run.
- No dependency was installed.
- No live Copernicus request was made.
- No satellite imagery was downloaded.
- No destructive Git command was run.
- This document is the only file created by the audit.

---

## 12. Conclusion

The primary workspace is correct: `E:\project\RESQNET-AI`. The D: copy matched it exactly at the time of comparison, including the latest Phase 2A and Phase 2B documentation and all Git metadata, but D: is a point-in-time copy on the same physical SSD and is not a real backup.

`F:` is a healthy, writable, 40 GiB NTFS partition with about 39.9 GiB free. `F:\RESQNET-DATA` does not exist yet and must be created by the operator with a restrictive ACL. A 20 GiB quota, 10 GiB reserve, 3 GiB product cap, 12 GiB work cap, one concurrent download, and short retention make F: suitable for a **single-pair** pilot. F: is not suitable for a multi-pair dataset and is not independent storage.

The application currently has no storage abstraction. The next implementation work must add configuration, a filesystem storage backend, atomic writes, quota and reserve checks, manifests, a downloader behind disabled switches, cleanup, and worker leases — in that order, with tests and no live imagery until a separately authorized pilot.

No Phase 2B implementation, storage provisioning, backup, or data download was started by this audit.
