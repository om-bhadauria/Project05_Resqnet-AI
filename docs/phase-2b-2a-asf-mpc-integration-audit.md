# Phase 2B.2A — ASF and Microsoft Planetary Computer Integration Audit

Date: 2026-11-02

Scope: evidence-based, audit-only assessment of integrating the Alaska Satellite Facility (ASF) as the primary Sentinel-1 discovery/acquisition provider, Microsoft Planetary Computer (MPC) as a secondary STAC and cloud-asset provider, and retaining Copernicus Data Space Ecosystem (CDSE) as an optional provider.

Status: audit complete. No application code, database schema, migration, API contract, credential, `.env` file, storage quota/reserve/retention value, or satellite image was changed. No ASF, MPC, or CDSE data/search/authentication/download API request was made.

Classification used throughout:

- **VERIFIED** — confirmed directly from repository code, local configuration, measured local state, or an official provider documentation page.
- **PARTIAL** — something exists, but an important capability or guarantee is missing.
- **MISSING** — not implemented in the repository.
- **REQUIRES OPERATOR ACTION** — depends on credentials, account authorization, infrastructure, licensing, or an approval this audit cannot grant.

---

## 1. Executive summary

RESQNET-AI currently has a **single-provider, metadata-only** satellite foundation built around CDSE. It can create organization-scoped AOIs, search one CDSE catalog page, persist normalized product metadata, create metadata-only baseline/event pairs, and manage processing-job lifecycle records. It cannot download imagery: the download route fails closed because no transport is configured. It cannot process rasters: no processor is installed and a queued job becomes `blocked` with `processor_unavailable`.

ASF and MPC are both technically viable additions, but they are not interchangeable and neither can be added safely by simply changing a URL:

- **ASF public search is feasible immediately.** The ASF Search API is public and supports the Sentinel-1 search dimensions this project needs. ASF download is a separate, authenticated operation that requires a NASA Earthdata Login account. Search access therefore does not imply download access.
- **MPC anonymous STAC discovery is feasible.** Sentinel-1 GRD is a public MPC collection with STAC items and per-polarization COG assets. Asset URLs are accessed through short-lived SAS tokens. The `planetary_computer` package can sign assets, and a subscription key is optional for public data, though it may reduce rate limiting. Some other collections, notably Sentinel-1 RTC, require a Planetary Computer account, so collection-specific access must be verified before enabling.
- **The existing provider abstraction is reusable but insufficient as-is.** `CatalogProvider.search()` and `ProviderProduct` can remain the common discovery contract. The current settings, factory, service, and persistence path are single-provider; they need a registry and an additive provider-selection path. The database has no canonical acquisition key, absolute orbit, acquisition start/end, processing level, instrument mode, or structured asset table, so cross-provider deduplication cannot be done correctly today.
- **The current storage can support at most a narrowly scoped one-pair validation pilot**, not a multi-pair acquisition campaign. F: has 42,860,634,112 bytes free (about 39.9 GiB), with a 20 GiB logical quota and a 10 GiB reserve. The prior planning estimate for one pair is 0.7–1.7 GB compressed per product, 5–14 GB peak, and 3–8 GB steady. That fits the quota only with careful product-size checks; the existing 3 GiB per-product cap may reject some GRD products, and two-provider duplication can consume the budget twice.
- **Raster flood detection is not ready.** GDAL, Rasterio, NumPy, GeoPandas, Shapely, pyproj, SNAP, a DEM, a permanent-water mask, terrain correction, speckle filtering, change detection, confidence estimation, and validation metrics are all absent. This is the critical blocker for the eventual scientific objective, but it does not block an offline discovery adapter.

**Readiness verdict:** ASF discovery and MPC discovery/asset-signing are technically feasible. ASF authenticated acquisition is conditionally feasible after operator credentials and a dedicated download transport exist. Multi-provider flood intelligence is not yet ready. The correct next phase is an offline, search-only provider-contract implementation, not a live download or raster phase.

---

## 2. Existing architecture findings

### 2.1 Satellite domain inventory

| Component | File | Finding | Classification |
| --- | --- | --- | --- |
| Provider protocol and CDSE adapter | `backend/app/satellite/provider.py` | One `CatalogProvider` protocol and one `CopernicusCatalogProvider`; no ASF or MPC adapter exists. | VERIFIED |
| Provider constants | `backend/app/satellite/provider.py:15-34` | `COPERNICUS_PROVIDER = "copernicus_cdse"`; `SUPPORTED_COLLECTIONS = ("sentinel-1-grd", "sentinel-2-l2a")`; CDSE attribution/license. | VERIFIED |
| Provider errors | `backend/app/satellite/provider.py:37-73` | Bounded error classes for timeout, rate limit, authentication, unavailability, malformed response, and not-configured. | VERIFIED |
| Normalized product | `backend/app/satellite/provider.py:76-93` | `ProviderProduct` carries provider ID, collection, mission, product type, platform, instrument, acquisition time, bbox, footprint, polarization, orbit direction, relative orbit, catalog size, online flag, cloud cover, and a scalar metadata map. | VERIFIED |
| Search result | `backend/app/satellite/provider.py:96-100` | `ProviderSearchResult` carries products, skipped count, and a `truncated` boolean. It has no next-page cursor. | VERIFIED |
| Search contract | `backend/app/satellite/provider.py:103-112` | `search(*, bbox, start, end, collections, limit)` only. No provider identity, asset access, or download method. | VERIFIED |
| CDSE search | `backend/app/satellite/provider.py:156-231` | POSTs STAC search with Bearer token; maps 401/403, 429, other 4xx/5xx; parses a single `features` page; sets `truncated` from `context.next` or a `next` link. | VERIFIED |
| CDSE authentication | `backend/app/satellite/provider.py:233-312` | In-memory OAuth token cache, 60-second safety margin, no persistence or logging. | VERIFIED |
| Provider factory | `backend/app/satellite/provider.py:315-335` | Accepts only `disabled` or `copernicus_cdse`; raises on unknown providers. | VERIFIED |
| Provider status | `backend/app/satellite/provider.py:338-343` | Reports `disabled`, `configured`, or `missing_credentials`. | VERIFIED |
| CDSE STAC normalization | `backend/app/satellite/provider.py:370-448` | Maps collection, platform, instrument, SAR polarization, orbit state, relative orbit, file size, cloud cover, product type, processing level, and instrument mode into `ProviderProduct` and `metadata`. | VERIFIED |
| Satellite service | `backend/app/satellite/service.py:39-60` | One injected `CatalogProvider`; no provider registry. | VERIFIED |
| Discovery orchestration | `backend/app/satellite/service.py:95-131` | Uses the single provider and persists under `settings.satellite_provider`; no provider selection per request. | VERIFIED |
| Discovery schemas | `backend/app/satellite/schemas.py:178-235` | `DiscoveryRequest` has AOI, start/end, collections, and limit; no provider field or cursor. Window is limited to 120 days (`schemas.py:202-208`). | VERIFIED |
| Product schema | `backend/app/satellite/schemas.py:141-165` | Response exposes `relative_orbit` but not absolute orbit, start/end time, instrument mode, processing level, canonical key, or assets. | VERIFIED |
| Provider status schema | `backend/app/satellite/schemas.py:415-422` | Public status explicitly hard-codes `download_enabled=False` and `processing_enabled=False`. | VERIFIED |
| Storage response schema | `backend/app/satellite/schemas.py:455-501` | Storage metadata is separated from catalog metadata; exposes quota, reserve, product cap, work cap, and transport-configured flag. | VERIFIED |
| API routes | `backend/app/api/routes/satellite.py` | 18 organization-scoped satellite endpoints. All analyst routes require `verifier` or `rescue_operator` (`:45`). Provider status is public (`:83-93`). | VERIFIED |
| Role gate | `backend/app/api/routes/satellite.py:45,119,158,228` | `ANALYST_ROLES = ("verifier", "rescue_operator")`; discovery, AOI, download, acquisition, and job routes use it. | VERIFIED |
| Organization scoping | `backend/app/satellite/repository.py:143-147,271-277,382-388` | Reads return `SatelliteNotFoundError` when a record belongs to another organization, which the API maps to `404`. | VERIFIED |
| Product persistence | `backend/app/satellite/repository.py:151-234` | Discovery upserts by `(organization_id, provider, provider_product_id)`. | VERIFIED |
| Per-provider uniqueness | `backend/app/core/models.py:254-260` | Unique constraint is `(organization_id, provider, provider_product_id)`. The same acquisition from two providers creates two rows. | VERIFIED |
| Database columns | `backend/app/core/models.py:267-314` | No absolute orbit, start/end acquisition time, instrument mode, processing level, canonical key, provider checksum, or asset table. | VERIFIED |
| Acquisition pairing | `backend/app/satellite/repository.py:281-353` | Validates same collection, bbox intersection, event after baseline, gap ≤ 90 days; flags are metadata-only. | VERIFIED |
| Pair duplicate protection | `backend/app/satellite/repository.py:313-322` | Duplicate lookup is by exact baseline/event product row IDs, so ASF and MPC aliases of one acquisition are not detected. | VERIFIED |
| Processing boundary | `backend/app/satellite/jobs.py:40-47` | `ProcessingEngine` is only a protocol; no implementation exists. | VERIFIED |
| Blocked job behavior | `backend/app/satellite/service.py:158-170` | Without an engine, a queued job becomes `blocked` with `processor_unavailable`; no synthetic result. | VERIFIED |
| Storage integration | `backend/app/satellite/retrieval.py:94-830` | Capacity checks, atomic streaming, SHA-256 verification, manifest, quarantine, stale recovery, and reconciliation exist. No transport is configured. | VERIFIED |
| Download contract | `backend/app/satellite/retrieval.py:66-80` | `DownloadSource` requires `size_bytes` and a 64-character SHA-256; `DownloadTransport.open()` returns it. | VERIFIED |
| Download route | `backend/app/api/routes/satellite.py:219-242` | Fails closed with `download_unavailable` before any network call when no transport exists. | VERIFIED |
| Storage config | `backend/app/storage/config.py:79-181` | 20 GiB quota, 10 GiB reserve, 3 GiB per-product cap, 12 GiB work cap, one concurrent download, retention policy. | VERIFIED |
| Capacity gates | `backend/app/storage/service.py:319-390` | Ordered checks: actual free space, application quota, per-product limit, workspace limit, reserve. | VERIFIED |
| Atomic storage | `backend/app/storage/service.py:439-633` | Streams to `incoming`, enforces size, SHA-256, fsync, no-overwrite placement, quarantine on mismatch, sidecar recovery. | VERIFIED |
| Download manager | `backend/app/storage/downloads.py:71-217` | In-process, one concurrent download, duplicate-key rejection, bounded recent state. | VERIFIED |
| Instance lock | `backend/app/storage/instance.py:145-394` | Exclusive OS byte-range lock; refuses live or unverifiable owners; never deletes the lock file. | VERIFIED |
| Preflight | `backend/app/satellite/preflight.py:34-528` | Offline CDSE readiness, storage readiness, redaction, blocked reasons, no network calls by default. | VERIFIED |
| CDSE auth verification | `backend/app/satellite/authentication.py:167-334` | One-shot, separately authorized, no token returned or persisted; outcome taxonomy. | VERIFIED |
| ASF implementation | Repository search | No ASF code, settings, dependency, or tests. | MISSING |
| MPC implementation | Repository search | No MPC code, settings, dependency, or tests. | MISSING |
| Raster implementation | Repository search | No GDAL, Rasterio, NumPy, GeoPandas, SNAP, DEM, water-mask, or processor code. | MISSING |

### 2.2 What the local code does not prove

Documentation mentions future acquisition, but the code does not implement it. In particular:

- `ProviderStatusResponse` hard-codes `download_enabled: Literal[False]` and `processing_enabled: Literal[False]` (`backend/app/satellite/schemas.py:415-422`).
- `SatelliteRetrievalService` has no live transport; `request_download()` raises `DownloadUnavailableError` when `self._transport is None` (`backend/app/satellite/retrieval.py:157-160`).
- `run_job()` explicitly blocks without a processor (`backend/app/satellite/service.py:158-170`).
- The current API has no provider parameter, no asset endpoint, and no SAS/EDL authentication endpoint.

These are intentional Phase 2A/3 boundaries, not accidental omissions.

---

## 3. ASF feasibility assessment

### 3.1 Capability separation

| Capability | Assessment | Evidence |
| --- | --- | --- |
| Public catalog search | **VERIFIED** | ASF/`asf_search` documentation states search requires no authentication ([ASF asf_search basics](https://docs.asf.alaska.edu/asf_search/basics/)). |
| Sentinel-1 GRD discovery | **VERIFIED** | ASF Search API documents Sentinel-1 `platform`, `processingLevel`, `beamMode`, `polarization`, `start`, `end`, `intersectsWith`, and `bbox` keywords ([ASF Search API keywords](https://docs.asf.alaska.edu/api/keywords/)). |
| Authenticated product access | **REQUIRES OPERATOR ACTION** | ASF documents that download requires a NASA EOSDIS Earthdata Login account ([ASF API basics](https://docs.asf.alaska.edu/api/basics/)); `asf_search` provides `auth_with_creds`/`auth_with_token` for downloads. |
| Actual product download | **MISSING locally; feasible with a new transport** | No download transport exists (`backend/app/satellite/retrieval.py:157-160`). ASF/`asf_search` can download through an authenticated session. |

Public search must not be treated as public download. The ASF Search API and the ASF download service are separate authorization surfaces.

### 3.2 Search API

- Base URL: `https://api.daac.asf.alaska.edu`; search endpoint: `/services/search/param` (official ASF API documentation).
- Documented query keywords include `dataset`, `platform`, `instrument`, `absoluteOrbit`, `relativeOrbit`, `beamMode`, `beamSwath`, `flightDirection`, `frame`, `polarization`, `processingLevel`, `start`, `end`, `intersectsWith`, `bbox`, `polygon`, `output`, and `maxResults`.
- Output formats documented include `geojson`, `json`, `csv`, `kml`, `metalink`, `count`, and `download`. `output=download` returns a bulk download script; `metalink` provides download information without the full metadata.
- Rate behavior: ASF troubleshooting documents a **250 requests/minute** limit and a **15-minute time limit** on a search query ([ASF Search API troubleshooting](https://docs.asf.alaska.edu/api/troubleshooting/)).
- Result bounding: `maxResults` limits the number of records. The reviewed keyword page lists **no page, offset, or next-token parameter**. The exact default and maximum cap were not stated on the reviewed pages. The adapter must therefore:
  1. set an explicit `maxResults`;
  2. split long time windows into smaller windows when truncation is possible;
  3. never infer that a returned page is complete merely because HTTP 200 was received.

**Classification: PARTIAL.** Search is available and sufficient for a bounded AOI/time query, but true pagination is not part of the current contract and must be designed as time-window slicing or another approved deterministic split.

### 3.3 Sentinel-1 GRD discovery parameters

A first ASF adapter should issue only the narrow query this project needs:

- `dataset=SENTINEL-1` (or the documented dataset value for Sentinel-1).
- `processingLevel=GRD`.
- `platform=SENTINEL-1A` and/or `SENTINEL-1B` (or omit platform to include both, then normalize).
- `beamMode=IW` for the default flood-oriented mode; other modes should be explicit, not implicit.
- `polarization=VV` and/or `VH` as requested by the analyst.
- `start`/`end` as UTC bounds, with the 120-day application window enforced before the provider call.
- `intersectsWith` using the AOI polygon WKT, or `bbox` using the AOI bbox. The existing AOI table already stores both a GeoJSON polygon and scalar bbox columns (`backend/app/core/models.py:230-237`).
- `maxResults` bounded by the project limit (`satellite_max_results`, default 100, maximum 200 at `backend/app/core/config.py:154`).

The existing `DISCOVERY` request already accepts AOI, window, collection, and limit (`backend/app/satellite/schemas.py:178-208`). No new public input is required for a minimal ASF search adapter, although provider selection will eventually be needed.

### 3.4 Product identifiers and metadata

ASF Sentinel-1 products are identified by granule/scene names, and the download artifact is typically a ZIP/SAFE package. The exact JSON key names returned by the ASF API (for example granule name, scene name, start/stop time, relative orbit, absolute orbit, flight direction, polarization, bytes, checksum, and download URL) are **not enumerated on the reviewed keyword page**. They must be captured from an approved, offline fixture before implementation.

**Classification: PARTIAL.** The provider can supply the metadata needed for pairing, but the adapter must not guess field names or silently map missing fields to defaults. A recorded ASF GeoJSON response fixture is a prerequisite for Phase 2B.2B.

### 3.5 Download authentication and independence from CDSE

- ASF download requires Earthdata Login. `asf_search` exposes an `ASFSession` with `auth_with_creds` or `auth_with_token`; the download notebook states that downloading any product in the ASF archive requires authentication ([asf_search download example](https://github.com/asfadmin/Discovery-asf_search/blob/master/examples/5-Download.ipynb)).
- ASF download is independent of CDSE. It uses ASF/NASA Earthdata identity, not CDSE OAuth. No CDSE token, endpoint, or client is required.
- The project must not ask the operator to paste a password into chat or a report. Credentials must be provisioned in server-side secret storage/environment by the operator, and the application must never log, return, or persist them.

**Classification: VERIFIED for independence; REQUIRES OPERATOR ACTION for credentials and account activation.**

### 3.6 Retry, timeout, streaming, and checksum compatibility

| Requirement | Current state | ASF implication |
| --- | --- | --- |
| Timeout | Provider search supports a configured timeout (`provider.py:130-150`); storage has no download timeout because no transport exists. | New transport must set connect/read timeouts and a maximum total duration. |
| Retry | No automatic download retry. Search maps 429 with `Retry-After`; no retry loop. | New transport should retry bounded transient failures with backoff and honor `Retry-After`. |
| Streaming | `store_stream()` consumes an iterable of bytes and enforces the declared size (`storage/service.py:439-633`). | ASF transport can stream response chunks into the existing iterable contract. |
| Checksum | `DownloadSource` requires a 64-character SHA-256 (`retrieval.py:66-80`); storage verifies SHA-256 (`storage/service.py:551-558`). | ASF may provide a different provider checksum (commonly MD5). This is not yet reconciled. The adapter must verify the provider checksum separately and compute SHA-256 while streaming, or the contract must be extended. Do not assume ASF supplies SHA-256. |
| Resume | No byte-range resume; an interrupted download keeps a partial file and restarts from the beginning (`retrieval.py:49-63`). | ASF large products may make restart costly; a one-pair pilot should avoid interruption or accept a full restart. |
| Duplicate protection | Product-level duplicate download rejection exists (`retrieval.py:200-234`). | Same acquisition discovered through ASF and MPC would still be two products and two downloads unless canonical dedup is added. |

**Classification: PARTIAL.** The storage pipeline is strong, but the SHA-256 contract and absence of resume are material integration gaps.

### 3.7 Pre/post-event pairing metadata

ASF can supply platform, acquisition time, orbit direction, relative orbit, absolute orbit, beam mode, polarization, footprint, and product size. That is sufficient for a **candidate metadata pair** using the existing pairing rules, but not sufficient to prove pixel usability, terrain correction, or flood visibility.

The existing pair validator is deliberately metadata-only and records:

- `metadata_only_validation`
- `no_pixel_quality_check`
- `no_terrain_or_water_mask_check`

(`backend/app/satellite/repository.py:329-336`)

**Classification: PARTIAL.** Pairing is feasible, but a defensible flood workflow still needs same-track/frame checks, acquisition start/end precision, and raster-level quality validation.

---

## 4. Microsoft Planetary Computer feasibility assessment

### 4.1 Capability separation

| Capability | Assessment | Evidence |
| --- | --- | --- |
| Anonymous STAC discovery | **VERIFIED** | MPC exposes a STAC API and public collections. The reading-STAC documentation shows the `api/stac/v1` endpoint and `planetary_computer.sign_inplace` ([MPC reading STAC](https://planetarycomputer.microsoft.com/docs/quickstarts/reading-stac/)). |
| Sentinel-1 GRD collection | **VERIFIED** | MPC publishes a `sentinel-1-grd` collection ([MPC Sentinel-1 GRD](https://planetarycomputer.microsoft.com/dataset/sentinel-1-grd)). |
| Asset signing | **VERIFIED for public collections; collection-specific** | MPC's SAS documentation states public datasets are anonymously accessible and do not require a subscription key for a SAS token ([MPC SAS documentation](https://planetarycomputer.microsoft.com/docs/concepts/sas/)). The Python SDK signs assets with `pc.sign()` or `sign_inplace` ([SDK repository](https://github.com/microsoft/planetary-computer-sdk-for-python)). |
| Actual asset download | **MISSING locally; feasible with a new transport** | No asset download transport exists. Signed COG URLs can be read over HTTPS. |
| Account requirement | **COLLECTION-SPECIFIC** | MPC's Sentinel-1 RTC dataset documentation states an MPC account is required to retrieve SAS tokens for RTC data. This must not be generalized to every collection; GRD access must be verified independently. |

Anonymous discovery does not imply anonymous access to every collection or asset. The integration must declare a per-collection access capability.

### 4.2 STAC API and Sentinel-1 GRD item shape

- STAC endpoint: `https://planetarycomputer.microsoft.com/api/stac/v1`.
- Collection: `sentinel-1-grd`.
- Search dimensions: bbox/intersects, datetime, collections, limit, and the standard STAC item-search pagination mechanism.
- A published MPC Sentinel-1 GRD example item has:
  - item identifier `S1A_IW_GRDH_1SDV_20240325T055038_20240325T055103_053134_066FC4`;
  - properties `datetime`, `platform`, `absolute_orbit`, `relative_orbit`, `sar:instrument_mode`, `sar:polarizations`, `sar:product_type`, and `processing:level`;
  - assets `vh` and `vv` of type `image/tiff`, plus a `thumbnail` PNG.

Evidence: [STAC Sentinel-1 extension MPC example](https://github.com/stac-extensions/sentinel-1/blob/main/examples/mspc-s1-grd.json).

A critical detail for deduplication: in that example the item **identifier encodes start `20240325T055038` and end `20240325T055103`**, while the STAC `datetime` is `2024-03-25T05:50:50Z`, the approximate acquisition midpoint. An adapter that uses `datetime` as the acquisition start will not match ASF start times. The adapter must prefer explicit start/end fields when present and fall back to parsing the Sentinel-1 identifier, not to the item-level `datetime` alone.

**Classification: PARTIAL.** MPC metadata is rich enough for normalization, but the datetime semantics and property availability must be validated against a captured fixture before implementation.

### 4.3 Assets and processing suitability

- MPC GRD assets are per-polarization GeoTIFF/COG files, not necessarily the original SAFE/ZIP package that ASF distributes. They are convenient for cloud reading but may have different packaging, calibration metadata, and preprocessing lineage.
- The project's current storage layout writes `raw/<collection>/<year>/<provider_product_id>.zip` (`backend/app/storage/paths.py:55-65`). That path assumes a ZIP. MPC COG assets need either a different locator scheme or an asset-aware storage layout.
- ASF and MPC products of the same acquisition are not guaranteed to be byte-identical or to have identical calibration/terrain-correction provenance. Deduplication can recognize the same **acquisition**, but must not treat the two **assets** as interchangeable for processing.

**Classification: PARTIAL.** Asset access is feasible; asset equivalence is not established.

### 4.4 SAS signing, expiry, and rate limits

- The `planetary_computer` SDK obtains a SAS token from its configured SAS service, optionally sending an `Ocp-Apim-Subscription-Key` header when a key is configured ([SDK `sas.py`](https://github.com/microsoft/planetary-computer-sdk-for-python/blob/main/planetary_computer/sas.py)).
- Tokens carry an `msft:expiry` timestamp. The SDK caches tokens and refreshes when the remaining lifetime is under 60 seconds (`sas.py` behavior).
- A subscription key is optional for the public service; the SDK README states it is not required, but having one allows less restricted rate limiting.
- Exact MPC rate-limit thresholds were not found in the reviewed documentation. The integration must treat HTTP 429 and SAS failures as first-class bounded errors, honor `Retry-After` when present, and avoid unbounded retries.
- Signed URLs are bearer credentials. They must be generated immediately before use, held only in memory, never written to the database, logs, audit details, or API responses, and never included in a report.

**Classification: PARTIAL.** Signing is feasible and does not require a registered user for public GRD data, but token lifecycle, asset-level access checks, and rate-limit budgets require implementation and operator confirmation.

### 4.5 Cross-provider identity differences

The same Sentinel-1 acquisition can appear as:

- an ASF granule/scene identifier, commonly including the `.SAFE` package suffix and ASF-specific naming;
- an MPC item identifier, as in the example above, without `.SAFE` and with an MPC-specific representation;
- different asset names and URLs, even when the underlying acquisition is the same.

Therefore provider identifiers must be preserved as aliases, not used as the canonical identity. See Section 7.

---

## 5. CDSE compatibility assessment

The existing CDSE adapter can remain compatible without breaking current APIs if the following are respected:

1. **Keep `CatalogProvider.search()` and `ProviderProduct` as the discovery contract.** ASF and MPC adapters can implement the same method. Do not add download methods to this protocol.
2. **Keep the existing CDSE adapter behavior unchanged.** It searches with Bearer auth, maps one result page, and reports `truncated` when a next link exists. CDSE becomes one entry in a registry rather than the only provider.
3. **Do not make the provider field mandatory in `DiscoveryRequest` yet.** Add it as an optional, additive field in a later phase; default to the configured provider so existing clients and tests remain valid.
4. **Do not alter the existing response shapes.** New provider metadata and asset information should be optional additive fields or a new endpoint, not a breaking change to `ProductResponse`, `DiscoveryResponse`, or `ProviderStatusResponse`.
5. **Do not force identical authentication.** CDSE uses OAuth client credentials; ASF uses Earthdata Login; MPC uses SAS signing (and optionally a subscription key). The common contract ends at normalized search results, not at identity.
6. **Do not force identical download mechanics.** CDSE has no download transport today; ASF and MPC have different asset packaging and authorization. Each needs its own transport.

**CDSE classification: VERIFIED as an optional provider; PARTIAL as a multi-provider participant because its adapter has no pagination and the application has a global provider setting.**

---

## 6. Proposed multi-provider architecture

This section is a design proposal only. No code was written.

### 6.1 Common discovery contract

Keep the existing `CatalogProvider` shape, but make provider identity explicit and add a cursor result for future pagination:

```python
class CatalogProvider(Protocol):
    provider_id: str
    capabilities: ProviderCapabilities

    def search(self, query: SearchQuery) -> SearchPage: ...
```

Proposed value objects (not implemented):

```python
@dataclass(frozen=True)
class ProviderCapabilities:
    search: bool
    asset_access: bool
    authenticated_download: bool
    supports_pagination: bool
    asset_kinds: tuple[str, ...]  # e.g. ("zip", "cog")

@dataclass(frozen=True)
class SearchQuery:
    aoi_geometry: dict
    bbox: tuple[float, float, float, float]
    start: datetime
    end: datetime
    collections: tuple[str, ...]
    limit: int
    cursor: str | None = None

@dataclass(frozen=True)
class SearchPage:
    products: tuple[ProviderProduct, ...]
    skipped: int
    truncated: bool
    next_cursor: str | None = None
```

`ProviderProduct` should remain backward-compatible, with additive optional fields for acquisition start/end, absolute orbit, instrument mode, processing level, and asset references. Existing fields must not change meaning.

### 6.2 Provider registry and service wiring

Proposed changes, all additive:

- Add a `ProviderRegistry` keyed by provider ID, constructed at application startup.
- Keep `build_satellite_provider()` for backward compatibility, but introduce `build_satellite_providers()` returning a mapping.
- `SatelliteService` accepts the registry plus an optional selected provider; existing construction continues to work with the CDSE provider.
- `DiscoveryRequest` gains an optional `provider` field in a later phase. Until then, discovery uses the configured provider.
- `/satellite/provider` reports all configured providers and capabilities, without credentials.
- Provider failures map to the existing bounded error taxonomy plus provider-specific categories (`asf_search_rejected`, `mpc_sas_failed`, etc.), never raw provider bodies.

### 6.3 Separate interfaces for separate concerns

Do not collapse these into one provider interface:

| Concern | Interface | ASF | MPC | CDSE |
| --- | --- | --- | --- | --- |
| Catalog search | `CatalogProvider` | Public Search API | Public STAC API | OAuth + STAC |
| Asset access/signing | `AssetAccessProvider` | Usually direct authenticated download URL; no signing layer | SAS token signing | No current asset layer |
| Download transport | `ProductDownloadTransport` | Earthdata-authenticated HTTPS stream | Signed HTTPS COG stream | Not implemented |
| Authentication status | `ProviderAuthStatus` | Earthdata account/session | SAS token/service/key | OAuth token |

This preserves the requirement not to force identical authentication or download mechanisms.

### 6.4 Recommended provider roles

- **ASF:** primary Sentinel-1 discovery and full-product acquisition provider.
- **MPC:** secondary discovery provider and cloud-asset access provider, especially for COG-based reading.
- **CDSE:** optional provider, retained for continuity and comparison; not removed.

The application must allow a provider to be enabled for search but not for download, and to expose that status honestly.

---

## 7. Metadata normalization and deduplication design

### 7.1 Current schema support

| Field | Current support | Finding |
| --- | --- | --- |
| Sentinel platform | `satellite_products.platform` (`models.py:274`) | Supported, nullable. |
| Acquisition timestamp | `satellite_products.acquired_at` (`models.py:276`) | One timestamp only; no start/end interval. MPC midpoint vs ASF start is a mismatch risk. |
| Relative orbit | `satellite_products.relative_orbit` (`models.py:284`) | Supported, nullable. |
| Absolute orbit | None | **MISSING.** |
| Product type | `satellite_products.product_type` (`models.py:273`) | Supported. |
| Acquisition mode | Only inside `provider_metadata` JSON (`models.py:288`) | **PARTIAL.** Not queryable or indexable as a first-class field. |
| Polarization | `satellite_products.polarisation` string (`models.py:282`) | Supported as one comma-joined string; no canonical set semantics. |
| Footprint | `satellite_products.footprint` JSON (`models.py:281`) | Supported. |
| Processing level | Only inside `provider_metadata` (`provider.py:427`) | **PARTIAL.** Not first-class. |
| Provider product identifier | `satellite_products.provider_product_id` (`models.py:271`) | Supported. |
| Provider name | `satellite_products.provider` (`models.py:269`) | Supported. |
| Asset availability | None | **MISSING.** No asset table or structured asset references. |
| Canonical acquisition key | None | **MISSING.** Cannot deduplicate across providers. |
| Provider checksum | None separate from verified storage SHA-256 | **PARTIAL.** Catalog checksum is not persisted independently. |
| Acquisition start/end | None | **MISSING.** Needed for correct cross-provider matching. |

The unique constraint `(organization_id, provider, provider_product_id)` (`models.py:255-260`) is correct for provider-local idempotency but cannot recognize two provider aliases of one acquisition.

### 7.2 Canonical acquisition identity

Proposed deterministic key, computed at discovery time and stored as an additive field or in an additive table:

```text
canonical_key = sha256(
  platform
  + "|" + product_type
  + "|" + instrument_mode
  + "|" + acquisition_start_utc_rounded_to_minute
  + "|" + (relative_orbit or absolute_orbit or "unknown")
  + "|" + sorted_polarizations
  + "|" + track_or_frame_if_available
)
```

Rules:

1. **Prefer explicit start time.** Use ASF `start`/`startTime` and MPC explicit start fields when available; otherwise parse the Sentinel-1 identifier. Do not use MPC item `datetime` as the start time.
2. **Round to the minute only after verifying the source precision.** If two providers disagree by more than the tolerance, do not merge automatically; record both aliases and mark the match as ambiguous.
3. **Require platform, product type, and orbit agreement.** Two scenes on different platforms, modes, or relative orbits must not merge even if the timestamps are close.
4. **Normalize polarization as a sorted set.** `VV,VH` and `VH,VV` are the same acquisition; a VV-only product is not the same asset as a dual-polarization product, though it may be the same acquisition event.
5. **Record match confidence.** Exact key match = `exact`; partial metadata match = `probable`; no match = `unmatched`. Do not silently collapse `probable` matches.
6. **Preserve provider aliases.** Store every provider's product ID, asset keys, and source URL in an additive alias/asset structure. Never overwrite an ASF ID with an MPC ID or vice versa.

### 7.3 Deduplication without losing provider data

The safest additive design is:

- Keep `satellite_products` as the provider-specific catalog record.
- Add a canonical acquisition table (or nullable `canonical_key` plus a match-confidence column) that groups provider records.
- Add an asset table keyed by product row, with `asset_kind` (`zip`, `cog`, `thumbnail`, `metadata`), stable provider asset key, media type, size, and access method. Do **not** store signed URLs; store only the stable asset identifier and sign at use time.
- Keep `provider_metadata` for raw scalar metadata that is not promoted to a column.
- Add an audit event when a probable match is created or manually confirmed.

This requires an additive migration in a later authorized phase. No migration is created or applied here.

### 7.4 Pairing implications

The current acquisition validator checks same collection, bbox intersection, chronological order, and ≤90-day gap (`repository.py:281-353`). For ASF/MPC this should be strengthened with:

- same platform and same relative orbit (or explicit cross-track exception);
- start/end interval overlap semantics;
- instrument mode and polarization compatibility;
- footprint intersection area, not just bbox intersection;
- a quality flag when only a probable cross-provider match exists.

Do not claim pixel-level comparability from metadata alone.

---

## 8. Storage capacity assessment

### 8.1 Measured local state

Read-only measurements on 2026-11-02:

| Measurement | Value |
| --- | ---: |
| Volume total | 42,949,668,864 bytes (40.0 GiB) |
| Volume free | 42,860,634,112 bytes (39.9171 GiB) |
| Volume used (all files) | 89,034,752 bytes |
| Application quota | 20 GiB = 21,474,836,480 bytes |
| Reserve | 10 GiB = 10,737,418,240 bytes |
| Quota + reserve | 32,212,254,720 bytes |
| Headroom outside quota | about 10 GiB |
| Current storage root | `F:\RESQNET-DATA`, layout present |
| Instance lock | 35 bytes, mtime 2026-11-01T19:26:45, not acquired or modified |
| Database | SHA-256 `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`, revision `20261101_0006`, 4 incidents, 0 satellite products |

These values match the Phase 3.3/3.4/3.5 baseline; no satellite imagery has been stored.

### 8.2 Expected Sentinel-1 product footprint

No live product was downloaded, so no measured product size is asserted. The Phase 2B readiness audit provides planning estimates only (`docs/phase-2b-readiness-audit.md:504-528`):

| Item | Estimate |
| --- | --- |
| Sentinel-1 IW GRD compressed | 0.7–1.7 GB per product (single vs dual polarization) |
| Raw pair | 1.4–3.4 GB |
| Working/temp space during preprocessing | 2–4× compressed size; 3–10 GB transient per pair |
| Derived calibrated COG | 0.5–2 GB per product |
| Peak disk per pair | roughly 5–14 GB |
| Steady disk per pair | roughly 3–8 GB |

These are **planning estimates, not measurements**. ASF catalog `bytes` and MPC asset size metadata must be captured before a pilot and checked against the 3 GiB per-product cap.

### 8.3 Capacity conclusion

**Conditional.** The current storage can support **one tightly scoped validation pair**, one download at a time, only if:

- each product's actual declared size is ≤3 GiB and passes `check_download`;
- the raw pair plus transient work plus outputs remain under the 20 GiB quota;
- no second provider copy of the same acquisition is downloaded;
- retention is invoked deliberately or the operator accepts the steady-state footprint;
- the 10 GiB reserve remains untouched.

It is **not sufficient** for:

- a five-pair or larger campaign (estimated 15–40 GB steady, 25–70 GB peak, which exceeds the 20 GiB quota);
- dual-provider acquisition of the same scenes without canonical dedup;
- full-scene processing that expands a GRD package into multiple intermediate rasters beyond the 12 GiB work cap;
- concurrent downloads (the design permits one).

The 3 GiB per-product cap is a hard rejection boundary. Some Sentinel-1 GRD products may exceed it; the pilot must surface that as a size rejection, not attempt to bypass the cap. No quota, reserve, retention, or `.env` value was changed in this audit.

### 8.4 Existing safeguards and gaps

Implemented and verified:

- atomic write through `incoming`, fsync, no-overwrite placement (`storage/service.py:475-633`);
- SHA-256 verification and quarantine on mismatch (`storage/service.py:551-558,650-664`);
- manifest and sidecar recovery (`storage/service.py:664-895`);
- file/database reconciliation and adoption/quarantine (`satellite/retrieval.py:236-450`);
- capacity recheck before finalization (`storage/service.py:635-648`);
- one-process OS lock and one-download manager (`storage/instance.py:145-394`, `storage/downloads.py:71-217`).

Gaps:

- no byte-range resume; interrupted downloads restart from zero;
- no automatic download retry/backoff;
- no scheduled retention; cleanup is operator-invoked;
- no cross-process quota reservation; safety depends on the single-instance lock;
- no per-provider asset-size model;
- no storage accounting for MPC COG assets versus ASF ZIP packages. The current relative path is ZIP-specific (`storage/paths.py:55-65`).

---

## 9. Raster processing readiness

### 9.1 Installed capability

A read-only import check of the repository virtual environment found:

| Component | Present? | Finding |
| --- | --- | --- |
| GDAL / `osgeo` | No | MISSING |
| Rasterio | No | MISSING |
| NumPy | No | MISSING |
| GeoPandas | No | MISSING |
| Shapely | No | MISSING |
| pyproj | No | MISSING |
| pandas | No | MISSING |
| SNAP | No repository dependency or installation found | MISSING |
| `planetary_computer` | No | MISSING |
| `asf_search` | No | MISSING |
| `pystac` / `pystac_client` | No | MISSING |
| `requests` | No | MISSING |
| `httpx` | Yes | Present for existing provider calls |

`backend/requirements.txt` contains only FastAPI, Uvicorn, pytest, httpx, SQLAlchemy, Alembic, and `psycopg[binary]`; it pins no geospatial or raster package. The Phase 2A/2B/3 reports already record this absence; the local check confirms it still holds.

### 9.2 Processing components

| Component | Status | Evidence |
| --- | --- | --- |
| Raster reading/GDAL | MISSING | No dependency or code. |
| Reprojection/alignment | MISSING | No dependency or code. |
| Radiometric calibration | MISSING | No processor. |
| Speckle filtering | MISSING | No processor. |
| Terrain correction / DEM | MISSING | No DEM dependency or data. |
| Layover/shadow masking | MISSING | No processor. |
| Permanent water mask | MISSING | No dataset or code. |
| Backscatter comparison | MISSING | No processor. |
| Flood extent generation | MISSING | Result/extent tables exist, but no producer. |
| Confidence estimation | PARTIAL | Schema supports `confidence`, `quality`, and `limitations`; no estimator. |
| Validation metrics | MISSING | No reference dataset, confusion matrix, IoU/F1, or validation code. |
| Processor boundary | PARTIAL | `ProcessingEngine` protocol exists; `run_job` blocks with `processor_unavailable`. |

The presence of result and extent tables is not evidence of processing capability. No row exists and no processor is configured.

### 9.3 Recommended future pipeline

A scientifically defensible Sentinel-1 flood-extent pipeline should be designed as a separate, dependency-approved phase:

1. Acquire and verify the baseline/event products (ASF ZIP or MPC COG); record acquisition start/end, orbit, mode, polarization, checksum, and provider.
2. Read the raster with GDAL/Rasterio; inspect calibration metadata and convert to sigma0 or gamma0 in dB using a documented convention.
3. Apply orbit/border-noise/thermal-noise handling and a documented speckle filter (for example refined Lee) with explicit window size.
4. Terrain-correct with a named DEM and version; mask layover/shadow; record the DEM source and resolution. Alternatively use a terrain-corrected product such as MPC RTC only after confirming its account/asset terms.
5. Reproject and co-register baseline/event to a common equal-area or UTM grid; document resampling and alignment error.
6. Exclude permanent water using a named, versioned mask (for example JRC Global Surface Water or Dynamic World) and a documented buffer.
7. Compute a log-ratio or equivalent change index; choose a threshold method (fixed, Otsu, or validated adaptive) and record it; apply morphological cleanup and a minimum mapping unit.
8. Vectorize the extent, compute area in an equal-area CRS, and attach quality flags for valid/no-data pixels, terrain masking, threshold separation, and acquisition gap.
9. Estimate confidence from valid-pixel coverage, threshold stability, water-mask agreement, and scene quality; do not collapse uncertainty into a single misleading "safe" label.
10. Validate against an independent reference (Copernicus EMS, field data, or a labeled benchmark) with commission/omission, IoU, F1, and area error; store the reference identity and metrics.
11. Persist full provenance: provider IDs, method version, parameters, dependency versions, DEM/water-mask versions, processing timestamps, and `is_demo=false` only for a real run.

Full-scene processing is likely to exceed the current 12 GiB work cap. The future processor should support windowed/tiled processing and explicit cleanup, or the pilot should be limited to a small AOI subset with operator approval.

---

## 10. Security and authorization assessment

### 10.1 Existing controls

| Control | Status | Evidence |
| --- | --- | --- |
| Organization scoping | VERIFIED | Repository filters by `organization_id` and returns `404` for foreign IDs (`repository.py:143-147,271-277,382-388`). |
| Analyst role gate | VERIFIED | `verifier` / `rescue_operator` only (`routes/satellite.py:45`). |
| Audit events | VERIFIED | AOI, discovery, acquisition, job, storage, and download events are written with bounded details (`repository.py:791-810`, `retrieval.py:720-769`). |
| CDSE secret redaction | VERIFIED | `redact_text()` handles literal credentials, URL userinfo, Bearer tokens, and named secrets (`preflight.py:59`). |
| CDSE credential repr | VERIFIED | `satellite_client_id` and `satellite_client_secret` use `repr=False` (`config.py:151-152`). |
| Token persistence | VERIFIED ABSENT | CDSE tokens are memory-only; authentication verification returns no token (`authentication.py:78-165`). |
| HTTPS validation for CDSE verification | VERIFIED | `_transport_configuration_issue` rejects non-HTTPS, hostless, userinfo-bearing, or invalid-timeout targets before a request (`authentication.py`). |
| Public provider status | VERIFIED | Returns only provider name, enabled/configuration state, collections, and limitations; no credentials (`routes/satellite.py:83-93`). |
| Provider error hygiene | VERIFIED | Error classes carry bounded messages; bodies and tokens are not returned (`provider.py:37-73`). |

### 10.2 Required provider-specific controls

| Secret/control | Required handling |
| --- | --- |
| ASF Earthdata username/password or token | Server-side secret storage only; never in source, `.env` committed to Git, API responses, logs, audit details, screenshots, or this report. Use an approved secret store or environment injection. Prefer a token/session over storing a password where supported. |
| ASF session cookie/token | Treat as a bearer credential; redact; never persist; scope the HTTP client to ASF hosts; require HTTPS. |
| MPC SAS token | Generate immediately before use; keep in memory; never persist or log; never return to a client; redact query strings; refresh on `msft:expiry` with a safety margin. |
| MPC subscription key (optional) | Server-side secret only; not required for public GRD data; never expose. |
| CDSE OAuth client secret | Existing handling remains; do not broaden the live-auth flag. |
| Provider URLs | Allowlist hosts; require HTTPS; reject userinfo; do not accept a client-supplied provider URL. |
| Download authorization | Keep the analyst role gate and require an explicit reason; add a separate operator authorization for live acquisition unless a later phase defines a narrower policy. |
| Audit logging | Record provider, action, counts, product IDs, and sanitized outcomes; never record tokens, signed URLs, headers, or response bodies. |
| Redaction | Extend `redact_text` to cover Earthdata tokens/session cookies, SAS query parameters, MPC subscription keys, and ASF signed URLs. Current helper is CDSE-oriented. |

### 10.3 Security gaps

- No ASF or MPC credential settings exist (`config.py:143-160` covers only CDSE).
- No provider-agnostic secret redaction for SAS query strings.
- No asset-signing service or token cache.
- No separate live-acquisition authorization flag; the existing `satellite_live_auth_authorized` and `satellite_live_discovery_authorized` flags are CDSE-specific.
- No per-provider rate-limit budget beyond the application request limit (`rate_limit_satellite_requests`).
- No test yet proves that an ASF/MPC credential cannot appear in logs or audit details.

No credential was created, read, printed, or changed in this audit.

---

## 11. Risks and blockers

| ID | Risk/blocker | Severity | Classification | Mitigation / owner |
| --- | --- | --- | --- | --- |
| R-01 | No ASF Earthdata account, credentials, or live-download authorization. | High | REQUIRES OPERATOR ACTION | Operator registers/activates Earthdata Login, provisions server-side credentials, approves a bounded pilot. |
| R-02 | No download transport exists; the route fails closed. | High | MISSING | Implement a provider-specific transport behind the existing `DownloadTransport` boundary in a later authorized phase. |
| R-03 | Storage requires SHA-256; ASF's provider checksum may be MD5 or another algorithm. | High | PARTIAL | Capture the provider checksum field from a fixture; verify it separately and compute SHA-256 while streaming, or extend `DownloadSource` with an approved algorithm contract. |
| R-04 | 3 GiB per-product cap and 20 GiB quota may reject or exhaust a real GRD pair. | High | PARTIAL | Capture actual `bytes`; run a one-pair pilot; do not raise limits without operator approval and capacity evidence. |
| R-05 | No canonical acquisition key or cross-provider dedup. | High | MISSING | Additive canonical/alias schema and normalization in a later phase; preserve provider IDs. |
| R-06 | No asset model or SAS-signing layer; MPC asset URLs are not represented. | High | MISSING | Add an asset reference model and an asset-access interface; sign on demand; never store signed URLs. |
| R-07 | No raster stack, DEM, water mask, processor, or validation. | Critical | MISSING | Separate dependency-approved raster phase; do not claim flood detection before it exists. |
| R-08 | Current provider contract has no cursor; CDSE returns only the first page and sets `truncated`. | Medium | PARTIAL | Add an additive cursor/page result; use time slicing for ASF; STAC `next` for MPC/CDSE. |
| R-09 | One global provider setting and no provider selector in discovery. | Medium | PARTIAL | Add a registry and optional additive provider field; keep current default behavior. |
| R-10 | No resume, automatic retry, or scheduled retention. | Medium | PARTIAL | Add bounded retry/backoff and an operator-invoked cleanup run; document restart cost. |
| R-11 | ASF/MPC secret handling and redaction are not implemented. | Medium | MISSING | Add provider-agnostic redaction and secret-backed client configuration before any live call. |
| R-12 | MPC collection access is not uniform (GRD public; RTC account-specific). | Medium | PARTIAL | Declare access capability per collection; verify before enabling; never assume all assets are anonymous. |
| R-13 | MPC `datetime` is a midpoint; ASF start/end differs. | Medium | PARTIAL | Parse explicit start/end or the Sentinel-1 identifier; never use item `datetime` as start. |
| R-14 | Cross-provider assets may not be processing-equivalent. | Medium | PARTIAL | Track asset kind and provenance; validate calibration/terrain correction before mixing. |
| R-15 | No independent flood validation dataset or acceptance metrics. | High | REQUIRES OPERATOR ACTION | Select a reference dataset and define IoU/F1/commission/omission acceptance before claiming operational output. |
| R-16 | Licensing, attribution, and redistribution terms for ASF/MPC/CDSE products need acceptance. | Medium | REQUIRES OPERATOR ACTION | Record terms and attribution in the data-source registry and UI. |
| R-17 | Multi-process deployment would break the single-instance storage assumption. | Medium | PARTIAL | Keep one backend process per storage root or introduce a shared lease before scaling. |

---

## 12. Proposed implementation phases

No phase below is started.

### Phase 2B.2B — Offline multi-provider contract and ASF search adapter (recommended next)

- Introduce the additive provider registry and capability model.
- Implement an ASF **search-only** adapter behind the existing discovery boundary.
- Capture and commit a synthetic or approved offline ASF GeoJSON fixture; no live ASF request.
- Normalize ASF metadata into `ProviderProduct` without schema changes.
- Add offline contract, pagination/truncation, normalization, and error-mapping tests.
- Keep provider disabled by default; no credentials, no downloads, no raster dependencies.
- Acceptance: existing satellite APIs remain unchanged; all existing tests pass; no network calls without an explicit test transport.

### Phase 2B.2C — Offline MPC STAC adapter and asset metadata

- Implement a search-only MPC STAC adapter using a recorded fixture.
- Normalize `sentinel-1-grd` item properties and `vh`/`vv` asset references.
- Model asset access behind a signing interface; use a fake signer in tests.
- Do not request a real SAS token or download an asset.

### Phase 2B.2D — Canonical identity and additive schema

- Add canonical acquisition key, start/end time, absolute orbit, instrument mode, processing level, and asset aliases through an additive Alembic migration.
- Add cross-provider dedup and match-confidence tests.
- Preserve all provider IDs and existing rows; no destructive migration.

### Phase 2B.2E — ASF authenticated acquisition pilot

- Only after operator credentials, account activation, storage approval, and explicit authorization.
- Implement the ASF Earthdata transport; download exactly one approved product or one pair.
- Verify declared size, provider checksum, SHA-256, atomic placement, manifest, and quota behavior.
- Run on the approved storage root; do not expand quota/reserve/retention in this phase.

### Phase 2B.2F — Storage expansion/retention decision

- Decide whether the one-pair pilot is sufficient or whether a larger volume/quota is required.
- Operationalize retention scheduling and audit if multi-pair acquisition is approved.

### Phase 2B.2G — Raster processing foundation

- Approve and install GDAL/Rasterio/NumPy/pyproj (and SciPy or equivalent if needed) behind an optional extra.
- Add DEM and permanent-water-mask sources with versions and licenses.
- Implement the pipeline described in Section 9.3 with windowed processing.

### Phase 2B.2H — Scientific validation and presentation

- Validate against an independent reference; publish confidence, quality, limitations, and provenance.
- Keep flood extent separate from `observed_incident`, `predicted_risk`, and verification status.
- Do not auto-trigger alerts from an unvalidated extent.

---

## 13. Test and acceptance criteria

### 13.1 Tests actually executed in this audit

Command:

```text
.venv/Scripts/python.exe -m pytest -q \
  backend/tests/test_satellite_foundation.py \
  backend/tests/test_satellite_preflight.py \
  backend/tests/test_cdse_authentication.py \
  backend/tests/test_phase3_storage.py \
  backend/tests/test_storage_env_and_lock.py
```

Result: **132 passed in 32.35s.**

These tests use temporary databases and temporary storage roots (`backend/tests/conftest.py:13-38`). They do not touch the active database or `F:\RESQNET-DATA`. No live provider request was made.

The prior Phase 2B.1B full-backend baseline was 369 passed, 3 skipped. It was not rerun in this audit because no application code changed; the focused suite is the relevant offline evidence.

### 13.2 Future offline test matrix

| Area | Required offline tests |
| --- | --- |
| Provider contract | Every adapter implements `search`; unsupported collection rejected; provider ID/capabilities exposed. |
| ASF search | Fixture parsing; AOI/date parameters; `maxResults`; truncation detection; missing/malformed fields skipped and counted. |
| MPC STAC | Fixture parsing; bbox/datetime/collections; `next` links; asset keys `vh`/`vv`; absent assets handled. |
| Pagination | ASF time-slicing; MPC/CDSE next-link cursor; duplicate items across pages. |
| Normalization | Platform, start/end, relative/absolute orbit, mode, polarization set, product type, processing level, footprint. |
| Deduplication | Same acquisition with different IDs; same acquisition with different asset kinds; near-miss timestamps; different orbit/mode must not merge. |
| Authentication failure | ASF 401/403; MPC 401/403/SAS failure; CDSE 401/403/429; safe error categories; no token/body leakage. |
| Asset signing | Fake signer; expiry boundary; refresh before use; signed URL never persisted or returned. |
| Download interruption | Partial file retained; retry restarts; quarantine; no target overwrite; manifest reconciliation. |
| Storage quota | Free-space, quota, per-product, work-cap, and reserve rejections before bytes move. |
| Organization isolation | Cross-organization AOI/product/acquisition/job/result reads return 404; downloads cannot cross organizations. |
| Secret redaction | ASF session/token, MPC SAS/subscription key, CDSE token never appear in logs, audit rows, API responses, or error details. |

### 13.3 Live tests that require operator authorization

These must not run in ordinary CI or during audit:

- ASF search against the live Search API.
- ASF authenticated product download with Earthdata Login.
- MPC STAC live search.
- MPC SAS token request and signed asset read.
- CDSE live OAuth/catalog discovery.
- Any end-to-end raster processing or flood-extent validation.

Each live test requires an explicit authorization flag, a named operator, bounded scope, and a cleanup plan.

### 13.4 Acceptance criteria for Phase 2B.2B

- AC-01: Existing satellite API response shapes are unchanged.
- AC-02: Provider disabled by default; no network call without an explicit test/client injection.
- AC-03: ASF adapter performs search only; no download method exists.
- AC-04: Unsupported collections and invalid windows fail before a provider call.
- AC-05: ASF fixtures are recorded offline and contain no credentials or signed URLs.
- AC-06: Malformed features are skipped and counted, never persisted.
- AC-07: Truncation is surfaced explicitly; no silent partial success.
- AC-08: Provider errors map to bounded codes; no body/token leakage.
- AC-09: Organization scoping and role gates are unchanged.
- AC-10: Existing 132 focused tests still pass, plus new ASF contract tests.
- AC-11: No database migration, no credential change, no storage write, no live provider request.

Future phases add canonical-dedup, asset-signing, download, and processing acceptance criteria.

---

## 14. Explicit operator decisions and prerequisites

1. **Approve ASF as the primary Sentinel-1 discovery provider.** Confirm that ASF search results may be persisted as metadata in the existing satellite tables.
2. **Create/activate a NASA Earthdata Login account.** Decide whether the account is an organizational service account and who owns it. Do not share the password in chat, source, or reports.
3. **Authorize live ASF access separately.** Search and download must have distinct flags/scopes. A search authorization must never authorize a download.
4. **Decide MPC's role and access tier.** Confirm anonymous public GRD discovery/signing is acceptable; decide whether a subscription key or account is needed for rate limits or for RTC. Confirm each collection's access terms before enabling.
5. **Decide whether CDSE remains enabled** as an optional comparison provider, and whether its current credentials remain provisioned.
6. **Approve a one-pair storage pilot and sample actual product sizes.** Confirm that the 3 GiB cap and 20 GiB quota are acceptable for the chosen scene; approve or defer any quota/volume change. Do not change values during implementation without a separate approval.
7. **Approve retention and cleanup policy.** Decide who invokes retention, how often, and what is retained (raw, work, derived, outputs, manifests).
8. **Approve the raster dependency set and environment.** Approve GDAL/Rasterio/NumPy/pyproj and any SciPy/SNAP/PyRoSAR choice, plus DEM and water-mask licenses and storage.
9. **Approve the validation reference and scientific acceptance metrics.** Define IoU/F1/commission/omission or equivalent before claiming a defensible flood product.
10. **Approve secret management and redaction requirements** for Earthdata, MPC SAS/subscription keys, and CDSE.
11. **Record licensing, attribution, and redistribution terms** for ASF, MPC, and CDSE in the data-source registry and UI.
12. **Approve the exact Phase 2B.2B scope** before any code is written.

No credential was created or requested during this audit, and no operator decision is assumed.

---

## 15. Final readiness verdict

| Question | Verdict |
| --- | --- |
| Is ASF integration technically feasible? | **Yes for public search now.** Authenticated acquisition is feasible after Earthdata credentials, account activation, a dedicated download transport, and operator authorization. |
| Is MPC integration technically feasible? | **Yes for public STAC discovery and public GRD asset signing.** Collection-specific access (for example RTC) and rate limits require verification. |
| Can CDSE remain optional? | **Yes.** The existing adapter can remain a registry entry without breaking current APIs, subject to additive provider selection. |
| Is multi-provider architecture compatible? | **Yes with additive work.** The discovery protocol is reusable; settings, registry, persistence, canonical identity, and asset modeling are not yet multi-provider. |
| Is the current storage sufficient for a safe acquisition pilot? | **Only for one tightly scoped validation pair**, one download at a time, after actual size checks. It is not sufficient for a multi-pair campaign or dual-provider duplication. |
| Is raster flood detection ready? | **No.** Critical components are missing; no processor, raster stack, DEM, water mask, or validation exists. |
| What is the biggest blocker? | **Scientific processing readiness**, followed by ASF credentials/download transport and storage/canonical-dedup design. |
| What is the next phase? | **Phase 2B.2B — Offline multi-provider contract and ASF search adapter**, with no credentials, no downloads, no schema changes, and no live provider calls. |

No implementation was started. No live ASF, MPC, or CDSE data/search/authentication/download request was made. Public documentation pages were consulted for provider capabilities. No database, storage, credential, `.env`, quota, reserve, retention, or migration state was changed. The only project file created by this audit is this report.
