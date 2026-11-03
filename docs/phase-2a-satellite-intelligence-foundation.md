# Phase 2A — Satellite Intelligence Foundation

**Status: foundation implemented; satellite flood detection is not complete.**

Phase 2A adds an isolated, metadata-only satellite domain to the RESQNET backend. It establishes the contracts, persistence, provider abstraction, product discovery, acquisition pairing, and processing-job lifecycle needed before any raster pipeline is authorized. It does **not** download imagery, install raster dependencies, compute flood extents, or produce analysis results. A queued processing job stops at `blocked / processor_unavailable` by design.

This document records what was inspected, what was implemented, what was verified, what remains blocked, and the Sentinel-1 methodology that the next milestone must implement and validate.

---

## 1. Executive summary

| Question | Answer |
| --- | --- |
| Is satellite flood detection implemented? | No. No raster processor exists. |
| Is Copernicus catalog discovery implemented? | Yes, behind a disabled-by-default provider with mocked-provider tests. |
| Was live Copernicus access verified? | No. No account credentials were available, and no live call was made. |
| Was imagery downloaded? | No. |
| Were raster/geospatial dependencies added? | No. `backend/requirements.txt` is unchanged. |
| Can the API fabricate a flood result? | No. A job without a processor becomes `blocked`; a processor that writes no result causes `failed`. |
| Does this change Phase 1 incident workflows? | No. Satellite tables have no foreign keys to incidents, events, rescue tasks, or risk assessments. |
| Is this production-ready? | No. Auth is local demo auth; the limiter and token cache are process-local; accuracy is unmeasured. |

The only runtime network behavior added is an outbound OAuth2 token request and a Sentinel Hub Catalog (STAC) search when an operator explicitly enables Copernicus and submits a discovery request. Both are read-only; there is no download code path.

---

## 2. Existing infrastructure findings (before Phase 2A)

### 2.1 Applications and boundaries

- Three clients: `apps/main-web` (React/Vite public site), `apps/citizen-mobile` (Flutter Live/Demo), `apps/rescue-dashboard` (React/Vite verifier and rescue console).
- The Overview page retains its dashboard-style layout; the Global Disaster Map retains the immersive 3D globe. Phase 2A made no client or visual changes.
- `apps/main-web/src/lib/geospatial.ts` documents that the browser AOI is local-only: it is not persisted, not sent to the API, and is not an analysis result or flood extent. Phase 2A adds a separate server-side AOI concept and does not reinterpret the browser AOI.
- The backend is a modular monolith. Existing domains: incidents, ingestion, events, sources, risk_engine, weather, rescue_coordination, auth, notifications placeholder, and a previously empty `satellite` package.

### 2.2 Backend capabilities reused

- FastAPI 0.162.0, SQLAlchemy 2.0.48, Alembic 1.18.4, Pydantic v2, Python 3.14.7.
- SQLite for local development; PostgreSQL supported through Alembic and `psycopg[binary]`.
- Response envelope `{data, meta:{request_id}}` and structured errors `{error:{code,message,details}, meta}`.
- Local HMAC bearer auth with roles `citizen`, `verifier`, `rescue_operator`, and server-derived organization scope.
- Generic `AuditEventModel` with a string dictionary payload.
- UTC timestamps serialized with explicit `Z`; WGS84 `[longitude, latitude]`.
- Per-client sliding-window rate limiting and a 1 MiB request-body cap.

### 2.3 Gaps confirmed by inspection

- No satellite, raster, imagery, tile, or Earth-observation backend existed. The `satellite/` package was empty.
- `backend/requirements.txt` contained no `rasterio`, GDAL, numpy, scipy, or image-processing dependency.
- No imagery storage, download queue, checksum store, band reader, DEM, water mask, or geospatial database extension existed.
- Shared contracts covered incidents, events, sources, weather, risk, and rescue workflows, but not satellite artifacts.
- No migration existed for satellite entities.
- Existing frontend map imagery is basemap/raster tiles from public providers, not satellite analysis products.

### 2.4 Phase 1 baseline preserved

The Phase 1 baseline (from `docs/phase-1-operational-data-foundation.md`) was:

- 219 passed, 3 skipped, 1 known time-dependent failure.
- The known failure is `tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` (freshness expected `current`, received `stale`), caused by wall-clock drift, not Phase 2A.

Phase 2A leaves incident creation, verification transitions, rescue eligibility, audit trails, and Live/Demo classification untouched.

---

## 3. Copernicus Data Space Ecosystem investigation

### 3.1 Access model

- **Programme:** Copernicus Data Space Ecosystem (CDSE), operated by ESA and partners.
- **Registration:** a CDSE account is required. Catalog and download APIs use an OAuth2 access token; an OAuth client (client ID + client secret) must be provisioned for machine access.
- **Token endpoint:** `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token` (OAuth2 `client_credentials`).
- **Catalog (implemented):** Sentinel Hub Catalog API, STAC-compatible: `POST https://sh.dataspace.copernicus.eu/catalog/v1/search` with `Authorization: Bearer <token>`.
- **OData alternative (documented, not implemented):** `https://catalogue.dataspace.copernicus.eu/odata/v1/Products` with filters such as `Collection/Name eq 'SENTINEL-1'` and `OData.CSC.Intersects(...)`.
- **Download access (not implemented):** product retrieval uses CDSE S3-compatible or OData download endpoints, which are separate from catalog search. Phase 2A implements neither and has no download code path.
- **Credentials at implementation time:** none. No account, client ID, or secret was assumed to exist. The provider defaults to `disabled`.
- **Live verification:** not performed. All provider behavior is tested through injected `httpx.MockTransport`; no outbound Copernicus request was made in Phase 2A.

STAC search body used by the adapter:

```json
{
  "bbox": [west, south, east, north],
  "datetime": "2026-09-01T00:00:00Z/2026-10-01T23:59:59Z",
  "collections": ["sentinel-1-grd"],
  "limit": 25
}
```

The adapter reads `features[]`, normalizes identifiers, acquisition time, footprint, bbox, platform, instrument, polarisation, orbit direction, relative orbit, size, online status, and cloud cover where present. It marks `truncated` from a `next` link and counts malformed features as `skipped` rather than storing them.

### 3.2 Sentinel-1 (primary flood sensor)

- C-band synthetic aperture radar; observes day/night and through cloud.
- Sentinel-1A launched 2014; Sentinel-1B failed in December 2021; Sentinel-1C launched December 2024. Actual availability and revisit interval must be read from the catalog, not assumed.
- Relevant products: GRD (ground-range detected, convenient amplitude imagery) and SLC (complex, required for interferometry). Phase 2A's proposed flood pipeline uses **IW GRD** at 10 × 10 m.
- Polarisation: VV is the common flood-detection choice; VH adds contrast for vegetation and open water. HH/HV exist for other modes.
- Revisit: with a reduced constellation, coverage is not daily everywhere. A 6–12 day repeat is a planning assumption only; the catalog is authoritative.
- Metadata relevant to pairing: acquisition time, platform, instrument, product type, polarisation, orbit direction, relative orbit, footprint, and size.

### 3.3 Sentinel-2 (complementary validation)

- Optical, 10–20 m for visible/NIR/SWIR bands; L2A provides surface reflectance and a Scene Classification Layer (SCL) including cloud, shadow, water, and snow classes.
- Useful for cloud-free visual validation and water indices (e.g. NDWI/MNDWI), but cannot see through cloud and is unavailable at night.
- Useful as an independent cross-check when a cloud-free scene is close in time; not a replacement for SAR under flood conditions.

### 3.4 Licensing, attribution, and quotas

- Copernicus Sentinel data is free, full, and open. Attribution is required; the adapter carries the standard CDSE attribution string and license label in result provenance.
- Research-time plan limits for the free CDSE tier included a monthly transfer allowance (on the order of 12 TB), a small number of concurrent downloads (on the order of 4), and per-minute catalog/object-store request limits (on the order of 2,000). These are planning figures only; quotas can change and must be rechecked against the account plan before any bulk work.
- No paid account is required for the foundation, but a registered OAuth client is required for live use.

### 3.5 AOI filtering, coverage, and metadata limits

- Discovery sends the AOI's **bounding box**, not the exact polygon. A returned product may intersect only part of the AOI or may cover it only partially. Exact footprint/coverage checks must happen before a product is accepted for processing.
- Acquisition timestamps come from provider feature properties and are normalized to UTC. A product's nominal sensing time is not the same as the time of maximum flood extent.
- `size_bytes` and `online` are provider hints. They must be rechecked at download time, and a product may need to be requested from the archive before it is retrievable.
- Product type and processing level are taken from the collection mapping (`GRD` for `sentinel-1-grd`, `L2A` for `sentinel-2-l2a`). Detailed calibration, orbit, and processing-baseline metadata remains in the provider record and is not fully persisted in Phase 2A.
- A catalog result proves only that a product exists and intersects the search box. It does not prove coverage, usability, or flooding.

### 3.6 Operational limitations

- Catalog availability does not imply scene usability: cloud, orbit geometry, terrain layover/shadow, wind roughening, and acquisition timing can invalidate a scene.
- Scenes near a flood peak may be missing; the nearest acquisition can be hours or days off.
- Download size and processing cost are non-trivial; raw products must never enter the repository source tree.
- Rate limiting and token expiry are real operational concerns; the token cache is in-memory and process-local.
- Provider metadata is untrusted input and must be parsed defensively.

### 3.7 Access blocker

No Copernicus credentials exist in this workspace. The implementation therefore provides the abstraction, fail-closed configuration, and mocked tests. Live discovery remains an explicit next-step prerequisite. Synthesized imagery is **not** substituted for real Copernicus data anywhere in this milestone.

---

## 4. Architecture and data flow

### 4.1 Domain isolation

`backend/app/satellite` owns the satellite workflow. Its only cross-domain foreign keys are to `organizations` and `users` for scoping, actor identity, and audit; all other keys stay inside the satellite tables. There are **no foreign keys** to `incidents`, `disaster_events`, rescue tasks, or risk assessments, and no existing workflow consumes satellite rows.

This preserves the required separation:

- observed satellite inundation (future `satellite_flood_extents`);
- official disaster events (`disaster_events`);
- model/predicted risk (`risk_assessments`);
- estimated exposure (future work);
- unverified citizen reports (`incidents`).

No combined risk score is computed or stored.

### 4.2 Data flow

```text
Analyst (verifier or rescue_operator)
    |
    | POST /api/v1/satellite/aois
    |   server validates ring, computes bbox/centroid/area, org-scopes it
    v
satellite_aois
    |
    | POST /api/v1/satellite/discovery {aoi_id, start, end, collections, limit}
    |   window <= 120 days; collections allowlisted; limit capped by config
    v
SatelliteService ---> CatalogProvider protocol
    |                       |
    |                       +--> CopernicusCatalogProvider
    |                              OAuth2 token (memory only)
    |                              POST Sentinel Hub Catalog /catalog/v1/search
    |                              metadata only; no download
    v
satellite_products (upsert by organization + provider + provider_product_id)
    |
    | POST /api/v1/satellite/acquisitions
    |   same AOI, same collection, event after baseline, <= 90 days
    v
satellite_acquisitions (status = candidate; quality flags = metadata-only)
    |
    | POST /api/v1/satellite/jobs
    v
satellite_processing_jobs
    |
    +-- processor not configured --> blocked / processor_unavailable
    |                               no result, no extent
    |
    +-- future processor --> running --> result or explicit failure
                                      |
                                      v
                         satellite_analysis_results
                                      |
                                      v
                         satellite_flood_extents
                                      |
                                      v
                         read-only analyst API
                         (no incident/event mutation)
```

### 4.3 Interfaces between satellite and incident systems

Phase 2A intentionally defines **no** write interface from satellite analysis into incidents or events. Future integration must be additive and explicit, for example:

- a read-only reference from an incident to a satellite result as supporting context, never as automatic verification;
- an analyst action that links a result to an incident, recorded in audit;
- display of satellite extents as a separate map layer labelled `estimated satellite-observed inundation` with date, source, and quality.

Any such link must preserve `verification_status`, must not change risk scores automatically, and must keep demo/simulation markers intact.

---

## 5. Implemented components

### 5.1 Backend modules

| File | Responsibility |
| --- | --- |
| `backend/app/satellite/__init__.py` | Package marker. |
| `backend/app/satellite/geometry.py` | Single-ring GeoJSON Polygon validation; bbox, centroid, and equirectangular area envelope. Explicitly does not detect self-intersection or antimeridian crossing. |
| `backend/app/satellite/provider.py` | Provider error taxonomy, `ProviderProduct`, `ProviderSearchResult`, `CatalogProvider` protocol, `CopernicusCatalogProvider`, in-memory OAuth token cache, STAC parsing, fail-closed factory, configuration status. No download method. |
| `backend/app/satellite/schemas.py` | Pydantic v2 request/response models, enums, envelopes, job audit entries, UTC serialization, timezone and parameter validation. |
| `backend/app/satellite/jobs.py` | Job status vocabulary, allowed transitions, `ProcessingEngine` protocol, `ProcessingEngineError`, transition validator. |
| `backend/app/satellite/repository.py` | AOI create/list/get; product upsert/dedupe; acquisition validation/pairing; job create/list/get/transition; result list/get; audit writes; response serializers; algorithm constants `sar-change` / `sar-change-v0.1`. |
| `backend/app/satellite/service.py` | Use cases: provider status, AOI management, discovery, acquisition creation, job creation/start/cancel, result listing. Enforces provider-configuration and job-state rules. |
| `backend/app/api/routes/satellite.py` | 18 HTTP endpoints under `/api/v1/satellite`, analyst-role dependencies, explicit commits via `commit_or_raise`. |

### 5.2 Configuration and wiring

- `backend/app/core/config.py`: `satellite_provider` (default `disabled`), catalog URL, token URL, client ID/secret, timeout, max results, discovery rate limit. Startup rejects unknown providers and rejects `copernicus_cdse` without credentials.
- `backend/app/main.py`: builds the provider at startup, warns and disables on failure, injects no processing engine, closes the HTTP client on shutdown, and maps satellite exceptions to safe error envelopes.
- `backend/app/api/router.py`: includes the satellite router.
- `backend/app/api/middleware.py`: adds `POST /api/v1/satellite/discovery` to the stricter rate-limit bucket.
- `backend/.env.example` and root `.env.example`: documented disabled defaults with blank credentials.

### 5.3 Security properties

- Credentials are read only from server-side environment settings. They are never accepted from clients, returned, persisted, logged, or placed in URLs.
- The OAuth token is cached in process memory only, expires with a 60-second safety margin, and is sent only in the bearer header to the configured hosts.
- The catalog adapter has no download method and accepts no client-supplied URL.
- Every analyst route requires `verifier` or `rescue_operator`; reads and writes are organization-scoped, and cross-organization identifiers return 404.
- Provider errors are bounded and sanitized; response bodies, headers, tokens, and stack traces are not returned.
- Catalog metadata is validated and normalized; malformed features are skipped and counted.
- Audit entries record AOI creation, discovery counts, acquisition pairing, and job transitions with bounded details.
- Discovery is additive-only and cannot mutate incident, event, rescue, risk, weather, or alert state.

---

## 6. Database models and migration

### 6.1 Additive migration

- File: `backend/migrations/versions/20261101_0005_satellite_intelligence.py`
- Revision: `20261101_0005`
- Down revision: `20261030_0004`
- Additive only: six new tables, their indexes, and unique constraints. No existing table is altered or dropped.
- Downgrade drops only the six satellite tables and their indexes.

### 6.2 Tables

| Table | Purpose | Key constraints |
| --- | --- | --- |
| `satellite_aois` | Organization AOI geometry, bbox, centroid, area, creator, timestamps | Unique `(organization_id, name)`; index on organization |
| `satellite_products` | Normalized catalog metadata, deduplicated per organization | Unique `(organization_id, provider, provider_product_id)`; indexes on organization, acquired_at, collection |
| `satellite_acquisitions` | Candidate baseline/event product pair with time gap and quality flags | Unique `(organization_id, aoi_id, baseline_product_id, event_product_id)`; indexes on organization and AOI |
| `satellite_processing_jobs` | Job parameters, algorithm/method version, status, progress, error fields, timestamps | Indexes on organization, status, acquisition |
| `satellite_analysis_results` | Future result provenance, pixel counts, confidence, quality, limitations | Unique `job_id`; indexes on organization and AOI |
| `satellite_flood_extents` | Future flood-extent polygons with area, method version, confidence, quality | Indexes on result and organization |

No table stores imagery, band data, provider payloads, credentials, or access tokens. `provider_metadata` is a bounded scalar dictionary extracted from catalog properties.

### 6.3 Migration verification

The migration was applied to isolated temporary SQLite files, never the development database:

1. `alembic upgrade head` on a fresh temp file reached version `20261101_0005` and created all six tables and indexes.
2. `alembic downgrade 20261030_0004` removed the six satellite tables.
3. A second `alembic upgrade head` succeeded.

Observed temp paths (throwaway): `C:/Users/ombha/AppData/Local/Temp/resqnet-phase2a-migration-a.db` and `...-b.db`. These files are not part of the repository. The original development SQLite file was not opened or modified by these checks.

---

## 7. API contracts

All routes are under `/api/v1/satellite`. Except for `GET /provider`, they require an analyst token and are organization-scoped.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/provider` | Public capability status; no credentials, URLs, or tokens. |
| POST | `/aois` | Create an AOI; 201. |
| GET | `/aois` | List AOIs (`limit`, `offset`). |
| GET | `/aois/{aoi_id}` | Read one AOI. |
| POST | `/discovery` | Catalog search and metadata persistence. |
| GET | `/products` | List products (`collection`, `start`, `end`, `limit`, `offset`). |
| GET | `/products/{product_id}` | Read one product. |
| POST | `/acquisitions` | Pair baseline/event products; 201; metadata-only. |
| GET | `/acquisitions` | List acquisitions (`aoi_id`, `limit`, `offset`). |
| GET | `/acquisitions/{acquisition_id}` | Read one acquisition. |
| POST | `/jobs` | Queue a job; 201. |
| GET | `/jobs` | List jobs (`acquisition_id`, `status`, `limit`, `offset`). |
| GET | `/jobs/{job_id}` | Read one job. |
| POST | `/jobs/{job_id}/start` | Start a queued job; blocks without a processor. |
| POST | `/jobs/{job_id}/cancel` | Cancel a queued/running/blocked job. |
| GET | `/jobs/{job_id}/audit` | Organization-scoped job audit history. |
| GET | `/results` | List results (`aoi_id`, `job_id`, `limit`, `offset`). |
| GET | `/results/{result_id}` | Read a result and its extents. |

Machine-readable schemas: `shared/contracts/satellite_aoi.v1.json`, `satellite_product.v1.json`, `satellite_discovery.v1.json`, `satellite_acquisition.v1.json`, `satellite_job.v1.json`, and `satellite_result.v1.json`. They are validated in tests by the repository's dependency-free JSON Schema subset validator.

### 7.1 Error mapping

| Status | Code | Trigger |
| --- | --- | --- |
| 404 | `not_found` | Unknown or cross-organization AOI/product/acquisition/job/result. |
| 409 | `workflow_conflict` | Illegal transition, duplicate active job, duplicate AOI or acquisition pair. |
| 422 | `validation_error` | Invalid geometry, time window, collections, parameters, or ID. |
| 429 | `rate_limited` | Discovery bucket exceeded (local limiter); `Retry-After`. |
| 503 | `satellite_not_configured` | Provider disabled or credentials absent. |
| 503 | `satellite_authentication_failed` | Copernicus rejected credentials. |
| 429 | `satellite_rate_limited` | Copernicus rate limit; `Retry-After` when supplied. |
| 504 | `satellite_timeout` | Token or catalog timeout. |
| 502 | `satellite_provider_error` | Unreachable or unparseable catalog response. |

---

## 8. Product discovery behavior

1. The route validates the request body: AOI ID, positive window ≤ 120 days, 1–2 unique allowlisted collections, limit 1–100, and analyst role.
2. The service loads the AOI for the caller's organization; cross-organization AOIs return 404.
3. The requested limit is checked against `RESQNET_SATELLITE_MAX_RESULTS` (default 100, maximum 200). An over-limit request is rejected with 422 rather than silently reduced.
4. The provider obtains or reuses an OAuth token, then posts the bbox/window/collections/limit to the configured STAC catalog. The search uses the AOI bounding box, so results can intersect only part of the AOI; exact coverage is not evaluated in Phase 2A.
5. Features are normalized. A feature without a usable ID, timestamp, or valid bbox is counted as `skipped`. A `next` link sets `truncated: true`.
6. Products are upserted by `(organization, provider, provider_product_id)`. Repeated discovery updates metadata rather than duplicating rows.
7. Counts (`created`, `updated`, `unchanged`, `skipped`) and a bounded limitation list are returned. Audit records the counts.
8. Only metadata is persisted. Product `size_bytes`, `online`, and cloud cover are advisory provider fields, not a download decision.

The response never includes provider request headers, response bodies, token values, or client credentials.

---

## 9. Processing job lifecycle

```text
queued --start--> running --result persisted--> succeeded
  |                  |
  |                  +--engine error--> failed
  |                  +--no result------> failed (missing_result)
  |                  +--cancel---------> cancelled
  |
  +--start (no processor)--> blocked (processor_unavailable)
  +--cancel---------------> cancelled

blocked --cancel--> cancelled
succeeded / failed / cancelled are terminal
```

- A job is created only for an acquisition in the caller's organization, with free-form scalar parameters, a required reason, and server-fixed algorithm/method version.
- Duplicate active jobs (`queued` or `running`) for the same acquisition are rejected.
- With no processor configured, `/start` records `blocked` and writes no result or extent.
- A processor is injected through the `ProcessingEngine` protocol. If it raises `ProcessingEngineError`, the job becomes `failed` with that category. Any unexpected exception becomes `failed / processing_failed`.
- If the processor returns without persisting a result for the job, the job becomes `failed / missing_result`.
- Only a result row for the job allows `succeeded`.
- Every transition writes an audit entry with actor, reason, and bounded details.

No background worker or queue exists. Starting a job is synchronous within the request; Phase 2A never runs a raster pipeline, so this is bounded and safe.

---

## 10. Proposed Sentinel-1 flood methodology (not implemented)

The following pipeline is the design target for the next milestone. **No step below is implemented or validated in Phase 2A.**

### 10.1 Product selection and pairing

- Prefer Sentinel-1 IW GRD, 10 × 10 m, VV (with VH when available).
- Pair a baseline scene before the flood with an event scene after the flood.
- Prefer the same orbit direction (ascending/descending), same relative orbit, and same polarisation to reduce geometric and radiometric differences.
- Keep the time gap short relative to expected land-cover change; record the gap in hours.
- Reject scenes with insufficient AOI coverage, excessive no-data, or incompatible geometry.
- Do not assume revisit frequency; read actual acquisition metadata.

### 10.2 Preprocessing

1. Apply the precise orbit file.
2. Remove thermal noise and GRD border noise.
3. Calibrate to sigma0 (or gamma0) and convert to dB.
4. Speckle-filter both scenes with the same operator and window (e.g. Refined Lee); record the filter and window in parameters.
5. Terrain-correct using a DEM with range-Doppler terrain correction.
6. Compute local incidence angle and derive layover/shadow masks.
7. Optionally apply radiometric terrain flattening; if used, disclose it because it changes backscatter distributions.
8. Co-register baseline and event scenes to a common grid; record the resampling method and RMSE where measurable.

### 10.3 Change detection

- Compute a log-ratio or normalized difference between event and baseline dB backscatter.
- Use a data-driven threshold (e.g. Otsu or a mixture-model split) with a minimum class-separability check, optionally with hysteresis.
- A fixed global dB threshold is **not** treated as universally reliable; thresholds vary with incidence angle, surface type, moisture, and sensor calibration.
- Preserve intermediate layers (log-ratio, threshold, mask decisions) so results are explainable.

### 10.4 Permanent-water and terrain exclusions

- Exclude permanent water using an independent reference (e.g. JRC Global Surface Water occurrence/seasonality) or a multi-date baseline water mask.
- Report permanent-water exclusion separately; in wetlands and floodplains, excluding all historical water can remove genuine flood expansion.
- Mask radar layover, shadow, and steep slopes using DEM-derived geometry, not slope alone.
- Mask low-backscatter false positives from dry sand, smooth paved surfaces, and grazing-angle effects where detectable.
- Mask snow/ice and known no-data areas.

### 10.5 Spatial cleanup

- Apply connected-component filtering with a documented minimum mapping unit.
- Apply modest morphological opening/closing, recording kernel size.
- Report raw and filtered pixel counts and area so filtering is auditable.
- Remove isolated speckle clusters that do not form flood-like regions.

### 10.6 Validation and quality

- Compare against cloud-free Sentinel-2 L2A water indices where available, using SCL to exclude cloud/shadow.
- Compare against official flood maps or emergency reports where available; citizen reports are corroboration only, never ground truth.
- Where reference labels exist, compute precision, recall, F1, and intersection-over-union; publish the reference source and dates.
- Perform visual QA on a sample and record reviewer, date, and findings.
- Check temporal consistency across adjacent acquisitions and flag implausible rapid changes.
- Report no-data percentage, valid-pixel count, incidence-angle range, threshold value, class separability, and connected-region statistics.

### 10.7 Confidence

Confidence must be **explainable and method-specific**, not a single opaque score. Proposed inputs:

- AOI coverage and valid-pixel fraction;
- baseline/event time gap and acquisition timing relative to the flood;
- orbit/polarisation consistency;
- layover/shadow/no-data fraction;
- threshold separability and sensitivity to nearby thresholds;
- agreement with independent reference data;
- connected-region size distribution and fragmentation;
- known limitation flags (urban, vegetation, terrain, snow, wind).

Until a validated processor computes this, `confidence` remains `unassessed`.

### 10.8 Known limitations to disclose

- Vegetation and emerging vegetation can hide or mimic water.
- Urban areas produce double-bounce and shadow effects; flood mapping is unreliable without building-aware processing.
- Radar geometry causes layover and shadow in steep terrain; low backscatter there is not water.
- Dry sand, smooth surfaces, and wind-roughened water cause false positives or false negatives.
- Acquisition timing may miss the flood peak; a later scene can show receded water.
- Single-polarisation thresholds transfer poorly across regions and seasons.
- Small water bodies below the resolution or minimum mapping unit are omitted.
- No accuracy claim can be made without independent validation.

---

## 11. Provenance, quality, and information-kind separation

Every future result row must persist:

- AOI ID, acquisition ID, job ID;
- provider, provider URL, attribution, license, retrieval mode;
- baseline and event product IDs and acquisition times;
- algorithm name and method version;
- processing parameters;
- computed time;
- flood, valid, and no-data pixel counts;
- extent area (only when actually computed);
- confidence and quality dictionary;
- limitations and error fields;
- demo/simulation marker.

Result and extent payloads are labelled as **estimated satellite-observed inundation**. They are distinct from:

- official disaster events (authoritative external records);
- predicted risk (model estimate);
- estimated exposure (derived analysis, not implemented);
- citizen reports (unverified observations).

No API in Phase 2A aggregates these into one score, and no satellite record can change incident verification or rescue eligibility.

---

## 12. Test and verification evidence

### 12.1 New satellite tests

Command (from repository root):

```powershell
.\.venv\Scripts\python -m pytest backend\tests\test_satellite_foundation.py -q
```

Result: **16 passed** (14 test functions; one is parametrized with three cases). Coverage includes:

- STAC metadata parsing, token caching, skipped features, truncation.
- 401/403 → authentication error, 429 → rate limit with `Retry-After`.
- Timeout, unreachable provider, and malformed payload handling.
- Disabled provider and missing-credential fail-closed behavior.
- No secret or token leakage in error text.
- Public provider status reports `download_enabled: false` and `processing_enabled: false`.
- AOI server validation, duplicate conflict, invalid/tiny polygon rejection, citizen 403.
- Discovery 503 when disabled; persistence, deduplication, skipped/truncated counts; contract validation.
- Product listing and filtering.
- Duplicate collection and overlong-window rejection.
- Acquisition metadata-only status, duplicate conflict, reversed/same-product rejection.
- Job lifecycle `queued → blocked / processor_unavailable` with no results or extents, and unchanged incidents.
- Failing engine → `failed / engine_failure`; silent engine → `failed / missing_result`.
- Cross-organization 404 and empty lists.
- Provider errors mapped to 503/429/504/502 with safe messages.

All provider I/O is mocked with `httpx.MockTransport`. No real Copernicus request is made.

### 12.2 Backend regression suite

Command:

```powershell
.\.venv\Scripts\python -m pytest backend\tests -q
```

Result: **235 passed, 3 skipped, 1 failed**. The single failure is the known pre-existing time-dependent ingestion freshness test described in section 2.4. Phase 1 incident, verification, rescue, weather, risk, and ingestion tests otherwise pass unchanged.

### 12.3 Compile and migration checks

- Python compilation of the backend and migration succeeded.
- Alembic upgrade/downgrade/re-upgrade succeeded against isolated temporary SQLite files (section 6.3).
- No original development database was modified.
- No imagery was downloaded; disk usage is unchanged by Phase 2A.

### 12.4 Resource checks

- Disk at verification time: `E:` 37 GB total, 15 GB free (61% used).
- Phase 2A adds no large files: code, tests, contracts, and docs only.
- No raster dependency was installed.

---

## 13. Resource requirements for the next milestone

These are planning estimates, not measurements from this milestone.

| Resource | Estimate / requirement |
| --- | --- |
| Copernicus account | Registered CDSE account plus an OAuth client ID/secret stored server-side. |
| Network | Outbound HTTPS to `identity.dataspace.copernicus.eu` and `sh.dataspace.copernicus.eu`, plus the chosen download endpoint (S3 or OData). |
| Sentinel-1 IW GRD scene | Roughly 1–2 GB compressed per scene; read `size_bytes` from the catalog before download. |
| Sentinel-1 SLC scene | Several GB; not needed for the first GRD pipeline. |
| Sentinel-2 L2A tile | Roughly 0.5–1 GB; confirm from metadata. |
| Working disk | At least 10× the largest planned scene plus DEM and intermediate layers; a dedicated data volume outside the repository. |
| RAM | 8 GB minimum for a single-scene GRD workflow; more for mosaics or large AOIs. |
| CPU | 2+ cores; terrain correction and speckle filtering are the main costs. |
| Software | Raster I/O (rasterio/GDAL or equivalent), numeric arrays (numpy), filtering/connected components (scipy/scikit-image), and a DEM source. Installation requires explicit authorization. |
| Raw data location | Outside the application source tree, e.g. `E:/resqnet-satellite-data/raw/`, with a quota, checksums, and a retention policy. |
| Quotas | Respect the account's concurrent-download and monthly transfer limits; add a download queue and backoff. |

Before any bulk download, the next milestone must recheck free disk, record the planned scene list and total size, and require explicit authorization.

---

## 14. Access limitations and open blockers

1. **No Copernicus credentials.** Live catalog discovery is unverified. The provider is disabled by default and fails closed.
2. **No live network test.** All provider behavior is validated against mocks; endpoint paths, response shapes, and rate-limit headers must be confirmed with a real request once credentials exist.
3. **No raster dependencies.** The environment intentionally lacks GDAL/rasterio/numpy/scipy; installing them is a separate authorized step.
4. **No imagery storage or quota system.** Raw data location, retention, checksums, and cleanup are undefined.
5. **No processor.** The `ProcessingEngine` protocol is the seam; no implementation exists.
6. **No validation data.** Reference flood maps, cloud-free Sentinel-2 scenes, and ground truth are not available yet.
7. **Geometry limits.** AOI validation does not detect self-intersection or antimeridian crossing; this must be added or reviewed before operational use.
8. **Process-local controls.** Rate limits and token cache do not coordinate across workers. Production needs shared infrastructure and proxy-aware client identity.
9. **Local demo auth.** Analyst roles use the local HMAC token system, not an external identity provider.

---

## 15. Phase 1 operational workflow preservation

- No incident model, schema, route, service, repository, or test was modified.
- No event, source, weather, risk, rescue, or alert code was modified except the router include, middleware bucket, and startup wiring in `main.py`.
- Satellite queries cannot read or write incident rows.
- The satellite migration adds tables only; it does not alter existing columns or constraints.
- Full-suite results show all Phase 1 tests passing except the previously known time-dependent failure.
- No APK, screenshot, report, or artifact was deleted or rewritten.

---

## 16. Changed files

**New backend code**

- `backend/app/satellite/__init__.py`
- `backend/app/satellite/geometry.py`
- `backend/app/satellite/provider.py`
- `backend/app/satellite/schemas.py`
- `backend/app/satellite/jobs.py`
- `backend/app/satellite/repository.py`
- `backend/app/satellite/service.py`
- `backend/app/api/routes/satellite.py`

**Modified backend**

- `backend/app/core/config.py`
- `backend/app/core/models.py`
- `backend/app/api/router.py`
- `backend/app/api/middleware.py`
- `backend/app/main.py`
- `backend/.env.example`
- `.env.example`

**New migration**

- `backend/migrations/versions/20261101_0005_satellite_intelligence.py`

**New tests**

- `backend/tests/test_satellite_foundation.py`

**New shared contracts**

- `shared/contracts/satellite_aoi.v1.json`
- `shared/contracts/satellite_product.v1.json`
- `shared/contracts/satellite_discovery.v1.json`
- `shared/contracts/satellite_acquisition.v1.json`
- `shared/contracts/satellite_job.v1.json`
- `shared/contracts/satellite_result.v1.json`

**Documentation**

- `docs/phase-2a-satellite-intelligence-foundation.md` (this file)
- `docs/architecture.md`
- `docs/security.md`
- `docs/api-contracts.md`
- `README.md`

No files were staged, committed, or pushed.

---

## 17. Next milestone (proposed Phase 2B)

Phase 2B should be a separately authorized and verified milestone:

1. **Provision access.** Create a CDSE OAuth client, store credentials server-side, and perform a metadata-only live discovery during an approved connectivity window.
2. **Confirm provider behavior.** Verify STAC search, pagination/`next` handling, rate-limit headers, token expiry, and error mappings against the live service. Fix the adapter if documented assumptions differ.
3. **Add a download subsystem.** Explicitly authorized, resumable, checksummed downloads to a data volume outside the repository, with disk/quota preflight, per-job size limits, concurrency caps, and cleanup. No download may occur in routine tests.
4. **Add the raster toolchain.** Pin rasterio/GDAL, numpy, scipy/scikit-image, and a DEM source behind an optional extra so the base backend stays lightweight.
5. **Implement the pipeline stage by stage.** Orbit/calibration, speckle filtering, terrain correction, layover/shadow masks, co-registration, change detection, permanent-water exclusion, connected components, and QA. Each stage needs code and tests before it is described as implemented.
6. **Use approved small fixtures.** Real imagery only from a small, explicitly approved subset; label every test artifact. Unit tests may use synthetic arrays for algorithm mechanics, but no synthetic result may be presented as real detection.
7. **Validate.** Compare against independent reference data, publish precision/recall/IoU where labels exist, and document limitations. Do not claim accuracy without evidence.
8. **Expose results read-only.** Add map/console layers labelled as estimated satellite-observed inundation, with provenance, date, quality, and uncertainty. Keep them separate from incidents and risk.
9. **Add governance.** Analyst approval, retention, audit review, and explicit rules for any link between a satellite result and an incident.

Phase 2B must not mark flood detection complete until acquisition, processing, and validation are verified end to end.

---

## 18. Explicit non-claims

- Satellite flood detection is **not implemented**.
- No Copernicus account or live access was verified.
- No imagery was downloaded.
- No raster processing, flood extent, confidence score, or exposure estimate was produced.
- No accuracy or operational reliability is claimed.
- Discovery metadata is not evidence of flooding and is not verification.
- Phase 2A is not production-ready.
