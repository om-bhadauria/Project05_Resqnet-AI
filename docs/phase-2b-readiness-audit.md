# Phase 2B — Readiness Audit

**Status: audit complete; Phase 2B implementation not started.**

This audit was performed after Phase 2A was accepted. It inspects the existing satellite foundation, verifies what is actually implemented, identifies the blockers that must be resolved before Phase 2B, and defines exact acceptance criteria. It does not download imagery, install raster-processing dependencies, make live provider requests, modify production data, or begin raster processing.

| Item | Result |
| --- | --- |
| Date | 2026-11-01 |
| Repository | `E:\project\RESQNET-AI` |
| Phase 2A state | Accepted; metadata-only satellite foundation |
| Phase 2B implementation | Not started |
| Imagery downloaded during audit | No |
| Live Copernicus request made | No |
| Raster/geospatial dependencies installed | No |
| Production databases written | No |
| Files created by this audit | This document only |
| Backend test result | 235 passed, 1 failed, 3 skipped in 61.57 s |
| Free disk space on `E:` | 15 GB of 37 GB (23 GB used, 61% used) |

---

## 1. Executive summary

Phase 2A built a clean metadata foundation. It is not a satellite flood-detection capability, and Phase 2B cannot responsibly start with code. The binding constraints are operator decisions and infrastructure: credentials, a download authorization mechanism, authorized storage, and a processing execution model.

| Question | Answer | Basis |
| --- | --- | --- |
| Is catalog discovery implemented? | Yes, for a single result page. | `backend/app/satellite/provider.py`, `service.py` |
| Has live catalog discovery been verified? | No. | No credentials; no live request in this audit |
| Is product download implemented? | No. | No download code path, storage field, or configuration |
| Is raster processing implemented? | No. | No processor; no raster dependency in `backend/requirements.txt` |
| Can a job fabricate a flood result? | No. | Processor absence produces `blocked`; missing result produces `failed` |
| Is storage sufficient for a pilot? | No. | 15 GB free; a single dual-pol pair plus working space can exceed that |
| Are credentials available? | No, and none were requested or printed. | Provider defaults to `disabled` |
| Is the download credential path resolved? | No. | Catalog OAuth client credentials and download authorization are different concerns |
| Is the backend test baseline clean? | No. | 1 known time-dependent failure |
| Can Phase 2B begin without operator input? | No. | Storage, credential, transport, and processing decisions are required |

### 1.1 Minimum decisions required before any Phase 2B code

1. **Catalog credential:** operator-owned CDSE account and a Sentinel Hub OAuth client using `client_credentials`.
2. **Download transport and credential:** choose S3-compatible access (recommended) or resolve an approved OData flow. The existing catalog client credentials are not documented as sufficient for OData download.
3. **Storage authorization:** an absolute storage root outside the repository, a quota, a free-space reserve, and a retention policy.
4. **Execution and resource approval:** a worker model, concurrency limits, memory/CPU limits, and permission to add raster dependencies.
5. **Pilot scope:** one non-sensitive AOI, one baseline/event pair, one bounded catalog window, and a stop condition.

Until these are supplied, Phase 2B implementation would have to guess at security, cost, and operational behavior. This audit recommends not doing that.

---

## 2. Audit scope and method

### 2.1 What was inspected

Backend:

- `backend/app/satellite/geometry.py`, `jobs.py`, `provider.py`, `repository.py`, `schemas.py`, `service.py`
- `backend/app/api/routes/satellite.py`, `backend/app/api/router.py`, `backend/app/api/middleware.py`
- `backend/app/core/models.py`, `config.py`, `freshness.py`, `database.py`
- `backend/app/main.py`, `backend/app/events/repository.py`
- `backend/migrations/versions/20261101_0005_satellite_intelligence.py`
- `backend/requirements.txt`
- `backend/tests/test_satellite_foundation.py` (16 tests)
- `backend/tests/test_ingestion_service_phase1b.py`, `backend/tests/phase1b_support.py`
- All backend tests for freshness assertions and hard-coded dates

Contracts and documentation:

- `shared/contracts/satellite_*.v1.json`
- `docs/phase-2a-satellite-intelligence-foundation.md`
- `docs/api-contracts.md`, `docs/architecture.md`, `docs/security.md`, `README.md`
- `.env.example`

External documentation, read-only:

- Copernicus Data Space Ecosystem documentation for Sentinel Hub authentication, Catalog API, OData download, S3 access, and quotas
- Sentinel Hub dashboard for OAuth client provisioning

### 2.2 Commands used

- Read-only file inspection and targeted searches.
- `python -m pytest backend/tests -q` against isolated test databases under `backend/.test-tmp`.
- `df -h .`, `du -sh`, and file timestamp inspection for capacity and preservation evidence.
- No request was sent to any Copernicus endpoint. No token was requested.

### 2.3 Preservation statement

The repository has no tracked commit baseline in this snapshot, so preservation cannot be proven with `git diff`. It was checked another way:

- The last Phase 2A source and documentation writes occurred at 15:55 local time, before this audit began.
- Production-like databases (`resqnet-local.db`, `backend/test.db`, `test.db`, migration-check databases) retain 2026-10-27 modification times.
- The full test run updated only isolated files under `backend/.test-tmp` at 16:07 local time.
- This audit issued no write command other than creating this document.

No application source, API, migration, existing database, report, screenshot, APK, or artifact was modified.

---

## 3. Current implementation status

### 3.1 Domain boundary

`backend/app/satellite` is an isolated domain. It references only `organizations` and `users` for scoping and actor identity. It has no foreign keys to incidents, disaster events, risk assessments, weather context, rescue tasks, or alerts. Phase 2A's result and extent types are separate from `observed_incident`, `predicted_risk`, and citizen reports.

The domain owns six additive tables in migration `20261101_0005`:

| Table | Purpose | Imagery stored? |
| --- | --- | --- |
| `satellite_aois` | Organization-scoped analysis polygons, bbox, area, centroid | No |
| `satellite_products` | Catalog metadata for discovered products | No |
| `satellite_acquisitions` | Candidate baseline/event product pairs | No |
| `satellite_processing_jobs` | Job lifecycle, parameters, progress, safe errors | No |
| `satellite_analysis_results` | Result provenance, pixel counts, quality, confidence | No |
| `satellite_flood_extents` | Future extent geometry, area, method, confidence | No |

The migration is additive and has a downgrade path. It does not add imagery, raster, checksum, storage-locator, or download-manifest columns. Those gaps are Phase 2B work.

### 3.2 API surface

There are 18 satellite endpoints under `/api/v1/satellite`.

| Group | Endpoints | Authorization |
| --- | --- | --- |
| Provider status | `GET /provider` | Public, read-only; never returns credentials |
| AOIs | `POST /aois`, `GET /aois`, `GET /aois/{id}` | `verifier` or `rescue_operator`; organization-scoped |
| Discovery | `POST /discovery` | `verifier` or `rescue_operator`; stricter rate limit |
| Products | `GET /products`, `GET /products/{id}` | `verifier` or `rescue_operator`; organization-scoped |
| Acquisitions | `POST /acquisitions`, `GET /acquisitions`, `GET /acquisitions/{id}` | `verifier` or `rescue_operator`; organization-scoped |
| Jobs | `POST /jobs`, `GET /jobs`, `GET /jobs/{id}`, `POST /jobs/{id}/start`, `POST /jobs/{id}/cancel`, `GET /jobs/{id}/audit` | `verifier` or `rescue_operator`; organization-scoped |
| Results | `GET /results`, `GET /results/{id}` | `verifier` or `rescue_operator`; organization-scoped |

Cross-organization resource IDs return 404 rather than leaking existence. The public provider endpoint reports `provider`, `enabled`, `configuration`, supported collections, `download_enabled: false`, `processing_enabled: false`, and bounded limitations. It does not return the catalog URL, token URL, client ID, secret, or token.

### 3.3 Catalog provider behavior

The implemented provider is `CopernicusCatalogProvider` in `backend/app/satellite/provider.py`.

| Behavior | Status | Notes |
| --- | --- | --- |
| OAuth2 `client_credentials` token request | Implemented | Token cached in memory with a 60-second expiry margin |
| Sentinel Hub Catalog STAC search | Implemented | `POST /catalog/v1/search` with bbox, datetime, collections, limit |
| Authentication error mapping | Implemented | 401/403 -> safe authentication error |
| Rate-limit mapping | Implemented | 429 with `Retry-After` |
| Timeout mapping | Implemented | Safe timeout error |
| Malformed response handling | Implemented | Bounded provider error |
| Product metadata normalization | Implemented | IDs, time, bbox, footprint, platform, instrument, polarisation, orbit, size, online, cloud |
| Pagination | **Not implemented** | `_has_next_page` detects a next link but search never fetches it; the response only marks `truncated` |
| Download URL / asset retention | **Not implemented** | STAC `assets` and `links` are discarded; only selected properties are retained |
| Product download | **Not implemented** | No method, no transport client, no storage write |
| Live verification | **Not performed** | All tests use `httpx.MockTransport` or a stub provider |

Discovery is bbox-only. The AOI polygon is stored, but the provider search uses the AOI envelope. There is no computed coverage fraction, no footprint-intersection area, and no check that the product actually covers enough of the AOI.

### 3.4 Job lifecycle

The job state machine is:

```text
queued -> running -> succeeded | failed | cancelled
queued -> blocked | cancelled
blocked -> cancelled
succeeded, failed, cancelled -> terminal
```

Statuses: `queued`, `running`, `succeeded`, `failed`, `blocked`, `cancelled`.

Current execution behavior in `service.run_job`:

1. Only a `queued` job can start.
2. If no processing engine is injected, the job transitions to `blocked` with `processor_unavailable`.
3. Otherwise the job transitions to `running` and the engine is called **synchronously inside the HTTP request**.
4. Engine exceptions map to safe categories (`processing_failed` for unexpected errors).
5. If the engine returns without persisting a result, the job becomes `failed` with `missing_result`.
6. The route commits only after `run_job` returns.

There is no attempt counter, retry policy, lease, heartbeat, worker identity, cancellation signal, progress update during execution, or stale-running recovery. This is acceptable for a no-op processor; it is not acceptable for a raster job that takes minutes and gigabytes.

### 3.5 Acquisition pairing constraints

`create_acquisition` enforces:

- Same organization and accessible AOI.
- Both products exist in the same organization.
- Both products use the same collection.
- Event acquisition is after baseline acquisition.
- Time gap is at most 90 days.
- A unique `(organization_id, aoi_id, baseline_product_id, event_product_id)` pair.
- Bbox intersection between baseline/event products and the AOI.

The acquisition is a **candidate**, not a confirmed observation. Quality flags explicitly record `metadata_only_validation`, `no_pixel_quality_check`, and `no_terrain_or_water_mask_check`. No pixel-level suitability, orbit match, polarisation match, or actual AOI coverage is validated.

### 3.6 Result and extent semantics

The result schema already distinguishes:

- `status`: pending, succeeded, failed, blocked.
- `confidence`: default `unassessed`; allowed low/medium/high.
- `quality`: JSON quality record.
- `limitations`: list of strings.
- `is_demo`: explicit marker.
- `flood_extents`: separate geometry records.

Result provenance currently contains only provider, provider URL, attribution, license, baseline/event product IDs, algorithm, and method version. It does **not** contain:

- Product acquisition timestamps.
- Download/retrieval timestamp.
- Product checksums.
- Storage references.
- Processor name and version.
- Software/dependency versions.
- DEM and water-mask dataset/version.
- Orbit source.
- Processing parameter set beyond the job record.
- Validation reference and accuracy metrics.

That is insufficient for a defensible or reproducible flood product.

### 3.7 Security controls already in place

- Local HMAC bearer authentication with roles.
- Organization scoping and 404 for cross-organization access.
- Audit events for satellite workflow actions.
- Per-client sliding-window rate limiting, with a stricter discovery bucket (default 10 per 60 seconds).
- 1 MiB request-body cap.
- Safe error mapping; provider bodies and tokens are not returned.
- Provider disabled by default; startup fails closed when credentials are missing.
- Provider status endpoint is public but exposes no secrets.
- No frontend secrets and no download path.

These controls are process-local. The limiter is in memory, and the token cache is in memory. A multi-worker deployment needs a shared limiter and shared token handling or per-worker caches with bounded request rates.

### 3.8 Capability matrix

| Capability | Implemented | Live-verified | Safe to expose |
| --- | --- | --- | --- |
| AOI registration | Yes | Yes, via tests | Analyst-only |
| Catalog search (one page) | Yes | No | Analyst-only, disabled by default |
| Catalog pagination | No | No | Not exposed |
| Product metadata persistence | Yes | Mocked only | Analyst-only |
| Product download | No | No | Not exposed |
| Checksum / manifest | No | No | Not exposed |
| Raster preprocessing | No | No | Not exposed |
| Change detection / extent | No | No | Not exposed |
| Accuracy validation | No | No | Not exposed |
| Async worker execution | No | No | Not exposed |
| Retention / cleanup | No | No | Not exposed |
| UI integration | No | No | Not exposed |

---

## 4. Verified blockers

Severity reflects what blocks a responsible Phase 2B start, not whether existing Phase 2A code is defective.

| ID | Blocker | Severity | Evidence | Required resolution |
| --- | --- | --- | --- | --- |
| B-01 | No CDSE account or OAuth client is provisioned; live discovery is unverified. | Critical | `RESQNET_SATELLITE_PROVIDER=disabled`; no credentials; no live request | Operator provisions a Sentinel Hub OAuth client with `client_credentials`; run one bounded live discovery |
| B-02 | The download authorization path is unresolved. | Critical | Catalog uses `client_credentials`; official OData examples use a password grant with `client_id=cdse-public`; S3 uses separate keys | Operator chooses S3 (recommended) or approves a verified OData mechanism |
| B-03 | No storage authorization or capacity. | Critical | 15 GB free; no storage root, quota, reserve, or retention in config | Authorize an absolute root outside the repo, quota, reserve, retention |
| B-04 | No download subsystem. | Critical | No download client, storage write, manifest, or download state | Implement transport, streaming, atomic write, checksum, manifest |
| B-05 | No raster processor or raster dependencies. | Critical | `backend/requirements.txt` has no GDAL/rasterio/numpy/scipy; processor is `None` | Approve dependencies and implement a bounded processor |
| B-06 | Execution is synchronous inside the HTTP request and route transaction. | High | `service.run_job` calls the engine inline; route commits afterward | Add a worker/queue/lease model before real processing |
| B-07 | No retry, resume, checksum, or atomicity. | High | No attempt count, backoff, temp file, or checksum in code/models | Implement bounded retry, atomic writes, checksum verification |
| B-08 | No quota enforcement or cleanup policy. | High | No storage fields or cleanup job | Enforce quota/free-space reserve; implement retention and cleanup |
| B-09 | Provenance is incomplete for reproducible output. | High | `_result_response` exposes only provider, URL, license, attribution, product IDs, algorithm, method version | Persist full processing/download/ancillary provenance |
| B-10 | STAC assets/links are discarded; product ID to download locator is unverified. | High | `_parse_feature` keeps selected properties only; no asset/locator field | Retain a stable locator or define and test an ID-to-locator mapping |
| B-11 | Discovery is bbox-only; pagination is not followed. | Medium | `service.discover` passes AOI bbox; `_has_next_page` only sets `truncated` | Add coverage fraction and either fetch pages or surface truncation explicitly |
| B-12 | Geometry edge cases are not detected. | Medium | `geometry.py` documents no self-intersection or antimeridian checks | Add validation or explicitly constrain and test the accepted envelope |
| B-13 | No validation dataset or accuracy protocol; confidence remains `unassessed`. | High | No reference data, metrics, or calibrated thresholds | Define a labeled reference, metrics, threshold, and confidence rule |
| B-14 | One backend test is time-dependent and currently fails. | Medium | Fixture timestamps are fixed at 2026-10-30; 360-minute threshold | Make test fixtures relative to `NOW`; do not weaken the assertion |
| B-15 | Downloaded archives are not treated as untrusted. | High | No download code, no archive/path safety controls | Enforce size caps, safe extraction, no symlink traversal, no execution |
| B-16 | CDSE terms, quotas, attribution, and redistribution constraints are not recorded as accepted. | Medium | Documentation references attribution/license, but no operator acceptance | Record operator acceptance and the operational quota budget |
| B-17 | No worker operations model. | High | No heartbeat, lease, metrics, stale-job recovery, runbook | Define worker lifecycle, observability, and recovery |
| B-18 | SQLite may not support a background worker cleanly. | Medium | Local default is SQLite; no worker exists | Benchmark; use PostgreSQL for a worker if locking is unsafe |
| B-19 | Ancillary data are not selected. | High | No DEM, permanent-water mask, or precise-orbit source configured | Approve datasets, versions, licenses, and storage |
| B-20 | No download/progress/result UI or API extension. | Low | Phase 2A has read APIs only; no UI integration | Confirm scope; add only after processing is validated |

---

## 5. Required configuration

### 5.1 Existing configuration (implemented)

| Variable | Default | Required for | Notes |
| --- | --- | --- | --- |
| `RESQNET_SATELLITE_PROVIDER` | `disabled` | Enabling catalog discovery | Allowed values: `disabled`, `copernicus_cdse` |
| `RESQNET_COPERNICUS_CLIENT_ID` | empty | Catalog discovery | Server-side only; never returned by the API |
| `RESQNET_COPERNICUS_CLIENT_SECRET` | empty | Catalog discovery | Server-side only; never logged or committed |
| `RESQNET_SATELLITE_CATALOG_URL` | `https://sh.dataspace.copernicus.eu/catalog/v1/search` | Catalog discovery | Override only with an approved CDSE endpoint |
| `RESQNET_SATELLITE_TOKEN_URL` | CDSE identity realm token endpoint | OAuth token | Override only with an approved CDSE endpoint |
| `RESQNET_SATELLITE_TIMEOUT_SECONDS` | `20` | Network bound | Must be positive |
| `RESQNET_SATELLITE_MAX_RESULTS` | `100` | Discovery bound | Maximum 200 |
| `RESQNET_RATE_LIMIT_SATELLITE_REQUESTS` | `10` per window | Abuse control | Process-local limiter |

Startup validation fails closed if the provider is enabled without both client credentials. The provider is also disabled at startup if construction raises a configuration error.

### 5.2 Proposed Phase 2B configuration (not implemented)

These names are proposals for the implementation plan. They do not exist in the current code and must not be treated as live settings.

| Variable | Proposed default | Purpose |
| --- | --- | --- |
| `RESQNET_SATELLITE_DOWNLOAD_ENABLED` | `false` | Master switch; download stays off until explicitly authorized |
| `RESQNET_SATELLITE_DOWNLOAD_TRANSPORT` | `disabled` | `s3` or `odata`; no implicit fallback |
| `RESQNET_SATELLITE_STORAGE_ROOT` | empty | Absolute path outside the repository |
| `RESQNET_SATELLITE_STORAGE_QUOTA_BYTES` | empty | Hard quota for satellite data |
| `RESQNET_SATELLITE_MIN_FREE_BYTES` | e.g. 20 GB | Reserve that must remain free before and during download |
| `RESQNET_SATELLITE_MAX_DOWNLOAD_BYTES` | e.g. 2 GB | Per-product hard cap |
| `RESQNET_SATELLITE_DOWNLOAD_TIMEOUT_SECONDS` | e.g. 600 | Per-request timeout |
| `RESQNET_SATELLITE_DOWNLOAD_MAX_RETRIES` | e.g. 3 | Bounded retry count |
| `RESQNET_SATELLITE_MAX_CONCURRENT_DOWNLOADS` | e.g. 2 | Respect CDSE connection limits and local disk |
| `RESQNET_SATELLITE_RETENTION_HOURS` | operator choice | Raw/working retention |
| `RESQNET_SATELLITE_WORKER_ENABLED` | `false` | Async execution switch |
| `RESQNET_SATELLITE_WORKER_POLL_SECONDS` | e.g. 5 | Worker polling interval |
| `RESQNET_SATELLITE_WORKER_LEASE_SECONDS` | e.g. 120 | Stale-job recovery |
| `RESQNET_CDSE_S3_ENDPOINT` | empty | S3 endpoint, only if S3 chosen |
| `RESQNET_CDSE_S3_REGION` | empty | S3 region, only if S3 chosen |
| `RESQNET_CDSE_S3_BUCKET` | empty | S3 bucket, only if S3 chosen |
| `RESQNET_CDSE_S3_ACCESS_KEY_ID` | empty | S3 access key; server-side only |
| `RESQNET_CDSE_S3_SECRET_ACCESS_KEY` | empty | S3 secret key; server-side only |
| `RESQNET_CDSE_ODATA_URL` | empty | OData base URL, only if OData chosen |

### 5.3 Credential provisioning procedure (operator action)

1. Confirm ownership of the CDSE account and acceptance of the applicable terms.
2. Create a Sentinel Hub OAuth client in the Sentinel Hub dashboard (`shapps.dataspace.copernicus.eu`).
3. Use the `client_credentials` grant and no extra scopes unless CDSE documentation at the time of provisioning requires them.
4. Store the client ID and secret only in the server environment or a server-side secret store. Do not paste secrets into chat, tickets, source files, `.env.example`, logs, or screenshots.
5. For S3 download, generate a dedicated access key/secret pair from the CDSE S3 key manager. Use a separate key from any other service, and record the endpoint, region, and bucket.
6. For OData, do not store a human account password on the server without an explicit security decision. The documented password-grant flow is not suitable as a default server credential. Prefer S3 unless a verifiably machine-appropriate OAuth flow is confirmed.
7. Record only presence/absence and provisioning date in project documentation; never record the values.

### 5.4 Secret-handling rules for Phase 2B

- Secrets are read from environment or a secret manager only.
- Secrets are never included in `Settings` responses, error details, logs, audit payloads, or test fixtures.
- Tests use obvious dummy values or a local fake server, never real credentials.
- Rotation and revocation must be possible without code changes.
- Catalog credentials and download credentials should be separate and independently revocable.

---

## 6. Live catalog discovery versus product download

These are separate capabilities with different credentials, limits, and failure modes. Phase 2A implements only the first.

| Capability | Current state | What live discovery needs | What download needs |
| --- | --- | --- | --- |
| OAuth token | Implemented for catalog | Valid OAuth client + secret | A token or signature accepted by the download service |
| Catalog search | Implemented, one page | Live request against CDSE | Not used for downloading directly |
| Product locator | Not retained | Nothing further for metadata | A stable mapping from stored product ID to S3 key or OData product ID |
| Transport client | Absent | None | S3 client or OData HTTP client with streamed download |
| Storage | Absent | None | Authorized root, quota, free-space reserve, permissions |
| Integrity | Absent | None | Size, checksum, manifest, atomic rename |
| Retry/resume | Absent | Bounded retry for transient errors | Bounded retry, backoff, `Retry-After`, resume or clean restart |
| Retention | Absent | None | Cleanup policy and storage-state tracking |

### 6.1 First live discovery: bounded procedure

When credentials exist, the first live check should be narrow and reversible:

1. Start an isolated backend on a temporary database with the provider enabled.
2. Use a small, non-sensitive AOI and a short window, for example 7 days, with `limit: 5`.
3. Submit one discovery request as a verifier.
4. Record the timestamp, request shape, response status, number of features, truncation flag, and elapsed time.
5. Confirm the token was cached and that no secret appears in logs or responses.
6. Stop. Do not download a product in the same step.

This produces evidence for AC-05 without committing to storage or processing.

### 6.2 Download is not implied by catalog success

A catalog record is metadata. `online: true` is an availability hint, not a download guarantee. The catalog product ID may not be the OData product UUID or the S3 object key. The current adapter discards STAC assets and links, so it does not retain a download locator. Phase 2B must resolve and test this mapping before any storage design is finalized.

---

## 7. Sentinel-1 GRD acquisition and processing data flow

### 7.1 Target input

- Sentinel-1 IW GRD, C-band, VV and/or VH.
- Approximately 10 m pixel spacing.
- Cloud-independent, but affected by wind, soil moisture, vegetation, terrain, and specular effects.
- Baseline and event acquisitions must be compatible in collection, polarisation, orbit geometry, and processing level.

Current pairing validates collection, order, time gap, and bbox intersection only. Phase 2B must add pixel-level suitability checks.

### 7.2 Proposed end-to-end flow

```text
Operator AOI (validated, organization-scoped)
        |
        v
Catalog discovery (bounded window, collection, limit)
        |
        v
Candidate baseline/event pair (metadata checks)
        |
        v
Download authorization + storage guard
        |
        v
Stream to temp -> size/checksum -> atomic store -> manifest
        |
        v
Preprocessing: orbit, border/thermal noise, calibration,
speckle filter, terrain correction, layover/shadow mask
        |
        v
Co-registration + change detection + permanent-water exclusion
        |
        v
Connected components + minimum mapping unit + vectorization
        |
        v
Validation / confidence / quality / limitations
        |
        v
Result + extent persistence (provenance complete)
        |
        v
Read API / UI, explicitly labeled estimated and unverified
```

### 7.3 Preprocessing requirements

| Step | Purpose | Required record |
| --- | --- | --- |
| Orbit application | Improve geolocation | Orbit source and type (restituted/precise) |
| Border/thermal noise removal | Remove artificial low-backscatter strips | Algorithm and parameters |
| Radiometric calibration | Convert DN to sigma0 or gamma0 | Calibration convention, units, dB conversion |
| Speckle filtering | Reduce multiplicative noise | Filter name and window size |
| Terrain correction | Correct geometric distortion | DEM dataset, resolution, version |
| Layover/shadow masking | Remove invalid terrain areas | Mask method and coverage |
| Co-registration | Align baseline and event | Method, resampling, RMSE or quality metric |
| Change detection | Identify water increases | Log-ratio definition, threshold method and value |
| Permanent-water exclusion | Avoid flagging permanent water | Water-mask dataset, version, buffer |
| Morphology / minimum mapping unit | Remove noise and tiny polygons | Kernel, iterations, minimum area |
| Vectorization | Produce extent geometry | Simplification tolerance, CRS, area CRS |

Candidate tools include GDAL/rasterio, NumPy, SciPy, and pyproj. SNAP/pyroSAR are possible but heavy; the tool choice is an implementation decision that requires dependency approval. No dependency has been added.

### 7.4 Required provenance

Each successful result should persist at least:

- Provider, collection, mission, product type, platform, instrument, polarisation.
- Baseline/event provider product IDs, acquisition times, and retrieval times.
- Product size and checksum (provider checksum if available, otherwise SHA-256).
- Download transport and storage locator (not a public URL).
- Processor name and version, algorithm and method version.
- Full parameter set, including threshold, filter, window, minimum mapping unit.
- Dependency versions (GDAL, rasterio, NumPy, SciPy, pyproj).
- DEM and water-mask dataset names, versions, and licenses.
- Orbit source and type.
- Processing start/finish timestamps and quality flags.
- Validation reference and accuracy metrics, or an explicit `unassessed` state.

### 7.5 Failure handling matrix

| Condition | Stage | Job outcome | Cleanup / user-visible behavior |
| --- | --- | --- | --- |
| Provider not configured | Discovery | `blocked` or `503 satellite_not_configured` | No persistence beyond the request |
| Authentication rejected | Discovery/download | `503 satellite_authentication_failed` / download auth error | No token or body returned |
| Rate limited | Discovery/download | `429` with `Retry-After`; retry bounded | No partial file |
| Timeout | Discovery/download | `504 satellite_timeout` | Retry or fail safely |
| Malformed catalog response | Discovery | `502 satellite_provider_error` | No invalid product stored |
| Storage disabled or root invalid | Download | `blocked` / `storage_unavailable` | No file created |
| Insufficient free space or quota | Download | `failed storage_unavailable` | No request or no partial file |
| Truncated / oversized download | Download | `failed download_invalid` | Temp file deleted |
| Checksum mismatch | Download | `failed checksum_mismatch` | Temp file deleted; retry allowed |
| Archive path traversal / symlink | Download/extract | `failed unsafe_archive` | Reject and delete; audit |
| Corrupt or unreadable raster | Processing | `failed raster_unreadable` | No result |
| No valid overlap / all no-data | Processing | `failed` or explicit no-data result | No fabricated extent |
| Empty flood extent | Processing | Succeeded with zero extent or explicit no-flood status | Must not invent a polygon |
| Processor missing | Job start | `blocked processor_unavailable` | No result |
| Processor returns no result | Job start | `failed missing_result` | No result |
| Worker lost / lease expired | Processing | Re-queued or `failed worker_lost` | Idempotent recovery |
| Cancelled | Any stage before commit | `cancelled` | Temp files removed |
| Unexpected engine error | Processing | `failed processing_failed` | Safe message; no stack trace |

### 7.6 Output semantics

The output is an **estimated flood extent** derived from SAR change detection. It is not an observed incident, not a verification decision, not a guarantee that an area is safe, and not a substitute for field assessment. Every response must carry method, confidence, quality, limitations, and demo status. `is_demo=false` is permitted only for a real, non-fixture processing run with complete provenance.

---

## 8. Storage and resource estimates

### 8.1 Current host capacity

| Item | Size |
| --- | --- |
| `E:` total | 37 GB |
| `E:` used | 23 GB |
| `E:` free | 15 GB |
| Repository working tree | 5.1 GB |
| `artifacts/` | 332 MB |
| `backend/.test-tmp` | 50 MB |

Fifteen gigabytes is not a safe satellite processing budget. It may fit one compressed pair with little or no working space, and it leaves no reserve for the operating system, database growth, logs, or derived products.

### 8.2 Per-pair estimates

These are planning estimates, not measurements from a live download. Actual sizes must be read from catalog metadata and verified after download.

| Item | Estimate per product | Estimate per pair |
| --- | --- | --- |
| Sentinel-1 IW GRD compressed | 0.7–1.7 GB (single vs dual polarisation) | 1.4–3.4 GB |
| Working/temp space during preprocessing | 2–4× compressed size | 3–10 GB transient |
| Derived calibrated COG (optional) | 0.5–2 GB | 1–4 GB |
| Flood extent vector | under 10 MB | under 10 MB |
| Peak disk per pair | — | roughly 5–14 GB |
| Steady disk if raw + derived retained | — | roughly 3–8 GB |

A single pair can therefore consume most or all of the current free space once working data are included.

### 8.3 Pilot tiers

| Pilot size | Raw pairs | Estimated steady storage | Estimated peak storage |
| --- | --- | --- | --- |
| 1 pair (validation) | 1 | 3–8 GB | 5–14 GB |
| 5 pairs | 5 | 15–40 GB | 25–70 GB |
| 20 pairs | 20 | 60–160 GB | 100–280 GB |
| 50 pairs | 50 | 150–400 GB | 250–700 GB |

Recommendation: do not enable live download on the current `E:` volume for more than a single validation pair, and only after a storage root and reserve are authorized. For a 20-pair pilot, use a dedicated external SSD or free at least 250 GB; for 50 pairs, plan 500 GB or more. Keep at least 20% free at all times.

### 8.4 CDSE transfer quotas

At the time of this audit, CDSE documentation described quotas that include a monthly data-transfer allowance, a request allowance, concurrent-connection limits, and a per-connection bandwidth limit. The figures commonly cited are on the order of 12 TB per month, 50,000 requests, 4 concurrent connections, and 20 MB/s, with a monthly reset. These are operational limits, not contractual guarantees, and must be re-checked before a pilot.

Implications:

- A 1.5 GB product at 20 MB/s is roughly 75 seconds of pure transfer; protocol overhead and server load make real time longer.
- Four concurrent connections are a ceiling, not a target. The proposed default is two downloads.
- A 40 GB pilot is small against a 12 TB monthly allowance, but request counts, retries, and development iterations still need monitoring.
- The application must honor `Retry-After` and avoid unbounded retry storms.

### 8.5 Compute estimates

| Resource | Minimum for a pilot | Notes |
| --- | --- | --- |
| CPU | 4 cores | Terrain correction and resampling are CPU-heavy |
| RAM | 8 GB | Full-scene in-memory processing can exceed this; use windowed/tiled processing |
| Temp disk | 20 GB free | Separate from raw storage if possible |
| Runtime | 15–45 minutes per pair | Estimate; must be benchmarked on the actual host and AOI |
| Database | SQLite acceptable for metadata; PostgreSQL preferred with a worker | Imagery never goes in the database |

A full Sentinel-1 GRD scene is much larger than an AOI. A naive full-scene float32 stack can require several gigabytes per band. Phase 2B must use windowed reads or crop to the AOI early. The 20,000 km² AOI cap helps, but it does not eliminate the need for tiling and memory limits.

### 8.6 Retention recommendation

These are proposed defaults for operator approval, not current behavior:

- Delete temporary and working files immediately after a job finishes, whether it succeeds or fails.
- Retain raw products for a short window (for example 72 hours) to allow reprocessing without re-download.
- Retain derived rasters and extents according to operational need (for example 30 days), with explicit storage-state records.
- Retain database metadata and provenance longer than the files, marking storage as `deleted` rather than deleting the audit trail.
- Enforce quota and free-space reserve before every download, not only at startup.
- Never delete files outside the authorized storage root.

---

## 9. Test status and the freshness failure

### 9.1 Full backend suite

Command:

```text
.venv\Scripts\python -m pytest backend\tests -q
```

Result:

```text
1 failed, 235 passed, 3 skipped in 61.57s
```

The only failure is:

```text
backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health
AssertionError: assert 'stale' == 'current'
```

### 9.2 Satellite tests

`backend/tests/test_satellite_foundation.py` collects 16 tests. They use a stub provider and `httpx.MockTransport`; no test performs a live request. They cover:

- STAC metadata parsing and token caching.
- Provider error mapping.
- AOI boundaries and validation.
- Discovery persistence and deduplication.
- Acquisition pairing.
- Job lifecycle, including blocked and failed outcomes.
- Organization isolation and safe errors.

They do not cover download, storage, checksums, pagination, retries, async execution, raster processing, accuracy, or full provenance. Those are Phase 2B test obligations.

### 9.3 Root cause of the freshness failure

The production behavior is intentional and correct:

- Event freshness is derived only from provider-supplied timestamps (`source_updated_at`).
- Retrieval time is not used, because a just-fetched but old provider record must not look current.
- The event staleness threshold is 360 minutes in `backend/app/core/freshness.py`.

The test fixture in `backend/tests/phase1b_support.py` hard-codes:

```text
from_date: Thu, 30 Oct 2026 10:00:00 GMT
modified:  Thu, 30 Oct 2026 11:30:00 GMT
```

At the audit time (2026-11-01, approximately 10:37 UTC), the modified timestamp is about 47 hours old, far beyond 360 minutes. The read route uses the real clock, so the event is correctly reported as `stale`. The assertion expecting `current` is time-dependent and will fail permanently after 2026-10-30 17:30 UTC.

This is a test-fixture defect, not a production freshness defect.

### 9.4 Recommended fix (test-only)

Preferred: make the default GDACS fixture timestamps relative to `NOW`:

```python
from datetime import timedelta

default_modified = (NOW - timedelta(minutes=90)).strftime(
    "%a, %d %b %Y %H:%M:%S GMT"
)
default_from = (NOW - timedelta(hours=3)).strftime(
    "%a, %d %b %Y %H:%M:%S GMT"
)
```

Keep explicit timestamp arguments so tests that need a stale record can still pass one. Keep the assertion `event["freshness"] == "current"` unchanged.

Alternatives considered:

- Injecting a read clock into the events route would touch production code for a test-fixture problem and is not recommended for this fix.
- Freezing time with a new dependency adds a dependency for a problem solvable in the fixture and is not recommended.
- Increasing the staleness threshold or weakening the assertion would hide a real freshness rule and must not be done.

No other backend test asserts event freshness against a fixed wall-clock timestamp. Adapter tests assert parsed provider values, which are stable. Source freshness uses ingestion time and remains current. The failure is isolated to this test.

### 9.5 CI consequence

Until fixed, the backend suite cannot be green. That makes it harder to detect a real Phase 2B regression. Fixing the fixture should be the first small, separately reviewable change in Phase 2B, before any satellite code.

---

## 10. Proposed implementation sequence

Each stage requires explicit authorization. Completion of one stage does not authorize the next.

### Stage 0 — Operator decisions and authorization

No code.

Deliverables:

- Written confirmation of the CDSE account and terms.
- OAuth client provisioned; secret stored server-side.
- Download transport chosen (S3 recommended, or an approved OData mechanism).
- Storage root, quota, free-space reserve, and retention approved.
- Pilot AOI, date window, and maximum download count approved.
- Raster dependencies and ancillary datasets approved.
- Worker model and resource limits approved.

Exit criteria: every item in section 12 is answered, with no secret values recorded in the repository or this document.

### Stage 1 — Live catalog verification and adapter hardening

Scope:

- One bounded live discovery with operator credentials, recorded as evidence.
- Fetch additional catalog pages or return explicit truncation.
- Compute and expose AOI coverage fraction, or explicitly mark it unavailable.
- Retain a stable download locator or define and test the locator mapping.
- Add tests for pagination, coverage, and locator retention.
- Fix the freshness fixture as a separate test-only change.

Exit criteria: live discovery evidence; no secrets in logs; adapter tests pass; no download.

### Stage 2 — Storage and download infrastructure

Scope:

- Storage root, quota, free-space reserve, and permissions.
- Transport client for the approved route.
- Streamed download to a temp file with byte cap.
- Size and checksum verification; atomic rename.
- Download manifest and storage-state fields (additive migration).
- Bounded retries, backoff, `Retry-After`, and resume-or-clean-restart behavior.
- Archive safety: path traversal, symlinks, decompression bounds, no execution.
- Cleanup and quota enforcement.
- Local fake-server tests for success and every failure class.

Exit criteria: download works against a local fake, is disabled by default, refuses insufficient storage, leaves no partial files, and passes the full security test set. No live imagery yet unless separately authorized.

### Stage 3 — Async execution and resilience

Scope:

- Worker or job-runner with lease and heartbeat.
- `start` returns promptly; progress is visible.
- Stale-running recovery and cancellation at stage boundaries.
- No database transaction held during processing.
- PostgreSQL decision if SQLite locking is unsafe.
- Metrics/logging without secrets or precise sensitive locations.

Exit criteria: a synthetic long-running job completes without holding the request; a killed worker recovers without duplicate results; cancellation is honored.

### Stage 4 — Raster preprocessing and change detection

Scope:

- Approved dependencies and pinned versions.
- Orbit, border/thermal noise, calibration, speckle, terrain correction, layover/shadow masks.
- Co-registration; log-ratio or equivalent change detection.
- Permanent-water exclusion, morphology, minimum mapping unit, vectorization.
- Windowed/tiled processing with memory limits.
- Deterministic synthetic-raster tests.
- One authorized real pair, if separately approved.

Exit criteria: deterministic output on synthetic data; one real pair produces an estimated extent with full provenance; no fabricated result on failure.

### Stage 5 — Validation, confidence, and accuracy

Scope:

- Labeled reference or independent flood map for at least one event.
- Precision, recall, F1/IoU, and threshold documentation.
- Confidence rule; keep `unassessed` until calibrated.
- Limitations and quality flags tied to actual evidence.
- Comparison against permanent water and terrain masks.

Exit criteria: a documented accuracy result or an explicit inability to assess accuracy; no unsupported confidence claim.

### Stage 6 — API, UI, and documentation

Scope:

- Read-only exposure of download/job progress and result extents.
- Clear "estimated", "unverified", and limitation labels.
- Organization scoping, role checks, and audit for any new action.
- Architecture, security, API contract, runbook, and environment documentation.
- Contract fixtures for any new schema.

Exit criteria: tests, builds, and documentation are consistent; no client displays a flood extent as an observed incident or a safety guarantee.

### Stage 7 — Bounded operational pilot

Scope:

- One AOI, one pair, capped downloads, monitored egress and storage.
- Runbook for failure, retry, cleanup, and revocation.
- Stop condition and rollback.

Exit criteria: pilot evidence, resource usage, failure behavior, and a go/no-go recommendation. A pilot is not production readiness.

---

## 11. Security and operational risks

| Risk | Impact | Mitigation | Current state |
| --- | --- | --- | --- |
| Credential leakage through logs, errors, or responses | Account compromise, quota abuse | Server-only storage, redaction, secret-free errors, tests with dummies | Partially controlled in Phase 2A; download credentials not yet designed |
| Over-broad download credentials | Access beyond intended data | Dedicated S3 key, least privilege, rotation, separate catalog client | Not implemented |
| Untrusted archives | Path traversal, symlink escape, decompression bomb, disk exhaustion | Size caps, safe extraction, no symlinks, no execution, temp isolation | Not implemented |
| Disk exhaustion | Failed jobs, host instability | Free-space reserve, quota, per-product cap, cleanup | Not implemented |
| SSRF or endpoint tampering | Requests to unintended hosts | Allowlisted CDSE endpoints, no user-supplied URLs | Catalog URLs are configuration, not user input; download not implemented |
| Quota or rate-limit exhaustion | Discovery/download outages | Bounded retries, `Retry-After`, concurrency cap, request budget | Discovery partially controlled; download absent |
| Abusive AOI or job volume | Resource exhaustion | AOI area cap, rate limits, per-organization job limits, worker concurrency | AOI cap and rate limits exist; job quotas do not |
| Duplicate worker execution | Duplicate downloads/results | Lease, heartbeat, idempotency keys, unique constraints | Not implemented |
| SQLite write contention | Worker failures | PostgreSQL or single-writer design with tests | Decision pending |
| Wrong or overconfident flood result | Operational harm, loss of trust | Validation, confidence, limitations, human review, no safety claims | Not implemented |
| Mixing estimated extent with observed incidents | Misinterpretation | Separate types, labels, and workflows; no automatic verification | Phase 2A boundary preserved; must remain |
| AOI privacy | Exposure of sensitive locations | Organization scoping, restricted logs, no public geometry | Scoped; logging policy needs review |
| Licensing and redistribution | Legal exposure | Record terms, attribution, and redistribution limits | Attribution fields exist; acceptance not recorded |
| Non-reproducible results | Audit failure | Full provenance, pinned versions, checksums | Provenance incomplete |
| Provider or quota changes | Unexpected failure | Re-check docs, surface bounded errors, operational runbook | Not documented for download |
| Time-dependent tests | False confidence, CI noise | Relative fixtures; no wall-clock assumptions | One failure present |
| Public provider endpoint | Information disclosure | No credentials or URLs; bounded fields | Controlled |
| Local-only limiter/token cache | Multi-worker inconsistency | Shared limiter/token strategy or per-worker bounds | Documented limitation |

---

## 12. Exact acceptance criteria for Phase 2B

A criterion is met only with reproducible evidence. "Code exists" is not sufficient; the stated verification must pass.

### A. Authorization and configuration

- **AC-01:** Written operator authorization exists for the storage root, quota, free-space reserve, retention, download transport, maximum concurrency, and one pilot AOI/pair.
- **AC-02:** With download or processing enabled but required configuration missing, startup or the request fails closed with a bounded error. No partial enablement occurs.
- **AC-03:** Secrets are read only from server-side environment or a secret store. Repository search, logs, API responses, audit payloads, and test output contain no real secret values.
- **AC-04:** `.env.example` lists variable names with empty values; no real credential, token, key, or account password is present.
- **AC-05:** The public provider status response contains no client ID, secret, token, catalog URL, token URL, storage path, or credential-bearing URL.

### B. Catalog discovery

- **AC-06:** One bounded live CDSE catalog search succeeds with operator credentials. Evidence records timestamp, AOI, window, limit, HTTP status, feature count, and elapsed time, with no secrets.
- **AC-07:** A 401/403 maps to `503 satellite_authentication_failed`; 429 maps to `429` with `Retry-After`; timeout maps to `504`; malformed payload maps to `502`. No provider body, token, or stack trace is returned.
- **AC-08:** A token is reused until near expiry and refreshed on expiry. A forced refresh test passes without leaking the token.
- **AC-09:** If the provider signals another page, the adapter either fetches it within a configured maximum or the response explicitly reports truncation and the returned count. Silent truncation is not accepted.
- **AC-10:** Each stored product includes provider ID, collection, acquisition time, bbox, footprint, size (when available), online status, and a stable locator sufficient to resolve download without an ad hoc search.
- **AC-11:** Discovery reports an actual AOI coverage fraction, or explicitly reports `coverage_unavailable`; it must not imply full AOI coverage from bbox intersection alone.
- **AC-12:** Repeated discovery is idempotent under `(organization_id, provider, provider_product_id)` and does not duplicate rows.
- **AC-13:** Cross-organization AOI, product, acquisition, job, and result IDs return 404 and create no side effect.

### C. Storage and download

- **AC-14:** Download is disabled by default. Enabling it requires an absolute storage root outside the repository, a quota, and a free-space reserve.
- **AC-15:** Before a download request, the system verifies that free space is at least the estimated product size plus the reserve and that the quota would not be exceeded. Otherwise it fails with `storage_unavailable` and creates no file.
- **AC-16:** Downloads stream to a temporary file, enforce a per-product byte cap, verify byte count and checksum, and atomically rename only after verification.
- **AC-17:** A truncated, oversized, or checksum-mismatched download is deleted and recorded as a bounded failure; it never becomes a stored product.
- **AC-18:** Retries are bounded and use backoff. `Retry-After` is honored. A failed attempt leaves no partial blob. Attempt count and final category are persisted.
- **AC-19:** The download manifest records locator, transport, byte count, checksum, retrieval time, and storage state. No duplicate blob is created for the same product and checksum.
- **AC-20:** Storage paths are sanitized, confined to the authorized root, and protected against traversal and symlink escape. Files are not executable and are not served by the API.
- **AC-21:** Cleanup removes expired raw and working files, marks storage state, and reports reclaimed bytes. Database provenance is retained after file deletion.
- **AC-22:** A local fake S3 or OData server test passes for success, 401, 403, 404, 429, timeout, truncation, checksum mismatch, disk-full, retry, and cleanup.

### D. Execution and lifecycle

- **AC-23:** `POST /jobs/{id}/start` returns promptly with a non-terminal state and does not hold the request transaction during raster processing.
- **AC-24:** A worker claims a job with a lease, updates progress and heartbeat, and releases or renews the lease. A stale `running` job is recoverable without duplicate results.
- **AC-25:** Cancellation is honored at defined stage boundaries; temporary files are cleaned up; the job ends `cancelled` and no result is created.
- **AC-26:** No processor produces `blocked processor_unavailable`; a processor with no result produces `failed missing_result`; an unexpected exception produces `failed processing_failed`. No path fabricates a result or extent.
- **AC-27:** Job transitions remain within the existing allowed graph; any new state or field is additive, migrated, and tested.
- **AC-28:** If SQLite cannot support the worker without lock failures, PostgreSQL is required and the setup is documented and tested.

### E. Processing, validation, and provenance

- **AC-29:** One authorized Sentinel-1 GRD baseline/event pair is downloaded and processed end-to-end. The output is an estimated flood extent with area, pixel counts, quality, limitations, and correct demo status.
- **AC-30:** Preprocessing applies orbit, border/thermal noise removal, calibration, speckle filtering, terrain correction, layover/shadow masking, and permanent-water exclusion, with all parameters persisted.
- **AC-31:** Change detection is deterministic for fixed inputs and parameters; a synthetic-raster test asserts expected pixels and area within a stated tolerance.
- **AC-32:** An empty or flood-free scene produces zero extent or an explicit no-flood outcome, not a fabricated polygon.
- **AC-33:** Accuracy is reported on a labeled reference with precision, recall, F1 or IoU, threshold, and method version. If no reference is available, confidence remains `unassessed` and the limitation is explicit.
- **AC-34:** Provenance includes all fields listed in section 7.4: product IDs, acquisition/retrieval times, checksums, transport, storage locator, processor and method versions, parameters, dependency versions, DEM/water-mask/orbit sources, timestamps, and quality flags.
- **AC-35:** Satellite results remain isolated from incidents, verification, risk, weather, rescue, and alerts. No automatic verification, alert approval, SMS, or safety claim is introduced.

### F. Verification, preservation, and documentation

- **AC-36:** The full backend suite passes with 0 failures. The freshness test is fixed test-only and still asserts `current` for a fresh provider timestamp.
- **AC-37:** New tests cover discovery pagination/coverage/locator, download success and every failure class, storage guard, retry, async lifecycle, cancellation, deterministic processing, provenance, and cleanup.
- **AC-38:** If frontend code is touched, its tests, typecheck, and production build pass. No new frontend dependency is added without approval.
- **AC-39:** The Alembic migration is additive and reversible. `upgrade head` and `downgrade` are tested on temporary SQLite and, if available, PostgreSQL databases without data loss.
- **AC-40:** No existing incident, event, rescue, risk, weather, refresh, or satellite Phase 2A behavior is changed except the explicitly authorized freshness test fix.
- **AC-41:** Existing applications, APIs, databases, reports, screenshots, APKs, and artifacts are preserved; only authorized files change.
- **AC-42:** Documentation is updated together: architecture, security, API contracts, environment example, credential provisioning, quota/retention, failure matrix, and operational runbook.
- **AC-43:** A bounded pilot is executed with one AOI and one pair, monitored storage/egress, a stop condition, and a documented rollback. Pilot success is not represented as production readiness.

---

## 13. Operator inputs required

No secret value should be sent in chat, committed, or written into this document. Provide presence/absence, paths, limits, and dates only.

- [ ] Confirm the CDSE account owner and acceptance of terms.
- [ ] Provision a Sentinel Hub OAuth client with `client_credentials`; confirm client ID and secret are stored server-side.
- [ ] Choose download transport: S3-compatible (recommended) or OData.
- [ ] If S3: confirm endpoint, region, bucket, and that a dedicated access key/secret exists.
- [ ] If OData: approve a server-appropriate credential mechanism; do not approve storing a human password by default.
- [ ] Authorize an absolute storage root outside the repository.
- [ ] Authorize quota, free-space reserve, per-product cap, and retention.
- [ ] Authorize maximum concurrent downloads and monthly egress budget.
- [ ] Provide one non-sensitive pilot AOI and a bounded date window.
- [ ] Approve raster dependencies and versions.
- [ ] Approve DEM, permanent-water, and orbit data sources, versions, and licenses.
- [ ] Confirm whether any UI integration is in Phase 2B scope.
- [ ] Confirm that downloaded imagery will not be committed to the repository or stored in `artifacts/`.

---

## 14. Evidence appendix

### 14.1 Key code references

| Finding | Reference |
| --- | --- |
| Catalog-only provider; no download | `backend/app/satellite/provider.py` |
| Pagination detected but not followed | `provider.py`, `_has_next_page`; search sets `truncated` only |
| STAC assets/links discarded | `provider.py`, `_parse_feature` |
| Provider disabled by default | `backend/app/core/config.py`, `backend/app/main.py` |
| Synchronous job execution | `backend/app/satellite/service.py`, `run_job` |
| No retries/attempts/heartbeat | `backend/app/satellite/jobs.py`, `backend/app/core/models.py` |
| Result provenance is partial | `backend/app/satellite/repository.py`, `_result_response` |
| Metadata-only acquisition flags | `backend/app/satellite/repository.py`, `create_acquisition` |
| Geometry limitations | `backend/app/satellite/geometry.py` module docstring |
| Freshness threshold | `backend/app/core/freshness.py`, `EVENT_STALE_AFTER_MINUTES = 360` |
| Time-dependent fixture | `backend/tests/phase1b_support.py`, `gdacs_item` defaults |
| Failing assertion | `backend/tests/test_ingestion_service_phase1b.py:112` |
| Migration | `backend/migrations/versions/20261101_0005_satellite_intelligence.py` |
| No raster dependencies | `backend/requirements.txt` |

### 14.2 Test evidence

```text
1 failed, 235 passed, 3 skipped in 61.57s
FAILED backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health
AssertionError: assert 'stale' == 'current'
```

Satellite test collection:

```text
16 tests collected
```

### 14.3 Capacity evidence

```text
E: 37G total, 23G used, 15G available, 61% used
Repository: 5.1G
artifacts/: 332M
backend/.test-tmp: 50M
```

### 14.4 Preservation evidence

- Last Phase 2A source/documentation write: 15:55 local, before the audit.
- Production-like databases: last modified 2026-10-27.
- Isolated test databases: updated 16:07 local by the test run only.
- No write command was issued by this audit other than creating this document.

### 14.5 External references

- [Copernicus Data Space Ecosystem documentation](https://documentation.dataspace.copernicus.eu/)
- [Sentinel Hub authentication](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Overview/Authentication.html)
- [Sentinel Hub Catalog API](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Catalog.html)
- [OData API and download](https://documentation.dataspace.copernicus.eu/APIs/OData.html)
- [S3 access](https://documentation.dataspace.copernicus.eu/APIs/S3.html)
- [CDSE quotas](https://documentation.dataspace.copernicus.eu/Quotas.html)
- [Sentinel Hub dashboard](https://shapps.dataspace.copernicus.eu/)

Documentation and quota terms can change. Re-verify before provisioning credentials or starting a pilot.

### 14.6 Verified versus assumed

| Statement | Status |
| --- | --- |
| Phase 2A implements catalog discovery but not download | Verified by code inspection |
| Phase 2A cannot fabricate a result | Verified by code and tests |
| The provider is disabled by default and fails closed | Verified by config and startup wiring |
| CDSE catalog accepts OAuth2 client credentials | Verified from official documentation; not live-tested here |
| The existing client credentials are sufficient for OData download | **Not verified**; documented OData flow differs |
| S3 requires separate access/secret keys | Verified from official documentation; no keys present |
| 15 GB is insufficient for a safe multi-pair pilot | Estimate based on product and working-space ranges |
| 12 TB/month, 50k requests, 4 connections, 20 MB/s | Documented at audit time; re-verify before use |
| A full GRD pair takes 15–45 minutes to process | Planning estimate; must be benchmarked |
| The freshness failure is test-only | Verified by code path and fixture inspection |

---

## 15. Conclusion

Phase 2A is a sound metadata foundation, but Phase 2B is blocked on decisions that are not technical defaults: who owns the CDSE account, how download is authorized, where imagery may be stored, how much may be transferred, and what processing evidence is required.

The recommended next actions are:

1. Fix the time-dependent freshness fixture as a small, test-only change.
2. Obtain the operator authorizations in section 13.
3. Run one bounded live catalog discovery and record the evidence.
4. Implement storage and download behind disabled-by-default switches with local fake-server tests.
5. Add async execution before any real raster job.
6. Process one authorized pair, validate accuracy, and complete provenance before exposing any extent.

No Phase 2B implementation has begun. No imagery was downloaded, no raster dependency was installed, no live provider request was made, no production data or artifact was modified, and no credential value was requested or printed.
