# Phase 2B.2B — Offline Multi-Provider Contract & ASF Search Adapter

Status: **complete; offline implementation only**.
Date: 2026-11-02.
Scope: provider registry, per-provider capabilities, ASF catalog search,
canonical acquisition identity, MPC contract preparation. No live provider
request, credentials change, download, database change, raster dependency, or
flood-detection capability was added.

This report uses the section order required by the Phase 2B.2B task. The Phase
2B.2A audit at `docs/phase-2b-2a-asf-mpc-integration-audit.md` remains
unchanged.

---

## 1. Implemented architecture

The existing single-provider path is preserved and extended additively:

    Settings.RESQNET_SATELLITE_PROVIDER
        |
        +-- disabled ----------> no adapter
        +-- copernicus_cdse ---> CopernicusCatalogProvider (unchanged OAuth flow)
        +-- asf ---------------> AsfCatalogProvider (new, public discovery only)
        |
        v
    build_satellite_provider(settings) -> CatalogProvider | None
        |
        v
    build_provider_registry(settings, active_adapter=...)
        |
        +-- registration metadata for copernicus_cdse, asf, mpc
        +-- adapter attached only to the explicitly selected provider
        |
        v
    SatelliteService(provider=..., registry=...)
        |
        +-- discovery uses the selected adapter only
        +-- GET /satellite/provider reports every provider's capabilities

New modules:

- `backend/app/satellite/registry.py` — registration, resolution, structured
  errors, capability descriptors, readiness.
- `backend/app/satellite/asf.py` — ASF Search API adapter, discovery only.
- `backend/app/satellite/identity.py` — canonical cross-provider acquisition
  identity.

Extended modules:

- `backend/app/satellite/provider.py` — ASF/MPC provider identifiers,
  `ProviderAsset`, additive `ProviderProduct` fields, search-result completeness
  metadata, ASF construction, ASF configuration status.
- `backend/app/satellite/service.py` — optional registry and per-provider status
  output; discovery path unchanged.
- `backend/app/satellite/schemas.py` — `ProviderCapabilityResponse` and an
  additive `providers` list on `ProviderStatusResponse`.
- `backend/app/api/routes/satellite.py` — passes the app-state registry to the
  service.
- `backend/app/main.py` — builds the registry after the selected adapter.
- `backend/app/core/config.py` — ASF catalog URL and timeout settings.

Documentation updated: `docs/api-contracts.md` (provider status fields),
`docs/architecture.md` (multi-provider discovery subsection), and
`docs/local-development.md` (ASF offline settings).

No public contract file, database model, migration, repository, storage
setting, or application UI was modified.

## 2. Provider registry design

`ProviderRegistry` separates three concerns that the previous single setting
conflated:

1. **Registration** — a provider identifier and its static descriptor exist.
2. **Capability** — what that provider can actually do, stated independently.
3. **Selection** — which adapter the current deployment uses.

`build_provider_registry` registers exactly three descriptors:

| Provider | ID | Discovery implemented | Discovery configured | Auth required | Adapter attached |
| --- | --- | --- | --- | --- | --- |
| Copernicus Data Space Ecosystem | `copernicus_cdse` | yes | both OAuth credentials present | yes | only when selected |
| Alaska Satellite Facility | `asf` | yes | catalog URL and positive timeout configured | no | only when selected |
| Microsoft Planetary Computer | `mpc` | no | no | no | never |

Registry behavior:

- `resolve` is case-insensitive and raises `UnknownProviderError` with
  `reason = "unknown_provider"` for any unregistered ID. The message is generic;
  the untrusted ID is not echoed.
- `register` rejects a duplicate ID with `DuplicateProviderError`
  (`reason = "duplicate_provider"`).
- `adapter` raises `ProviderAdapterUnavailable`
  (`reason = "provider_unavailable"`) when a registered provider has no adapter.
- Construction is separate from execution: the registry never builds a client,
  performs no request, and does not create an HTTP client for an unselected
  provider. `build_satellite_provider` remains the only constructor.
- There is no hard-coded "the provider" in the new multi-provider code; the
  selected ID is read from configuration and matched against registrations.

Capability honesty rules encoded in `ProviderCapabilities`:

- `readiness` is derived only from implementation/configuration facts:
  `not_implemented`, `not_configured`, or `configured_not_verified`.
- There is no `healthy` value. Phase 2B.2B performs no live request, so a
  configured provider cannot claim verification.
- `authentication_verified` defaults to false and is never inferred from
  registration or a previous CLI run.
- `asset_access_implemented`, `download_implemented`, and
  `processing_available` are false for every provider.
- MPC is registered only so callers can discover that it is unavailable; its
  `unavailable_reason` says the adapter is not implemented.

## 3. ASF adapter behavior

`AsfCatalogProvider` implements the existing `CatalogProvider.search` contract
and adds an optional provider-specific `filters` argument. It is discovery
only.

Behavior:

- One bounded `GET` to the configured ASF endpoint per search. There is no
  retry loop, no scheduler, and no background fetch.
- No `Authorization` header is sent. The client sets only a User-Agent. There is
  no credential field, Earthdata Login flow, download method, or transport.
- Inputs are validated before any request: collection must be
  `sentinel-1-grd`, start/end must be timezone-aware and increasing, the window
  must be at most 120 days, the limit must be an integer from 1 to 200, and the
  bbox must be finite and valid.
- Provider failures map to the existing structured errors:
  - timeout → `SatelliteProviderTimeout` (`reason = "timeout"`)
  - transport error → `SatelliteProviderUnavailable`
  - HTTP 401/403 → `SatelliteAuthenticationError` (`reason = "unauthorized"`)
  - HTTP 429 → `SatelliteRateLimited`, with `Retry-After` parsed only as a
    non-negative integer of seconds
  - other HTTP ≥ 400 → `SatelliteProviderUnavailable` with the status code
  - unreadable JSON or an unexpected document shape →
    `SatelliteMalformedResponse` (`reason = "invalid_response"`)
- The parser accepts a GeoJSON `FeatureCollection` with `features`, or a bare
  list of records. It reads both camelCase and snake_case aliases because the
  exact ASF JSON field set is not yet confirmed by a committed live fixture.
- A record is skipped (counted in `skipped`) when it is not an object, has no
  usable product ID, has no usable start/end pair, has end before start, or has
  no usable bbox/footprint. One malformed record does not fail the search.
- A record with a missing timezone is skipped rather than assumed to be UTC.
- `downloadUrl` is deliberately not copied into metadata. Only the boolean
  `asf_has_download_url` is retained, so no bearer URL is persisted or logged.
- No ASF identifier is altered. `provider_product_id` is the original granule
  name (or scene/product/file name fallback).

Normalized fields populated when present: platform, instrument,
`acquisition_start`, `acquisition_end`, bbox, footprint, polarisation,
orbit direction, relative orbit, absolute orbit, instrument mode, processing
level, product-type family, declared size, and ASF diagnostic metadata.

## 4. ASF search parameter mapping

| Normalized input | ASF query parameter | Notes |
| --- | --- | --- |
| collection `sentinel-1-grd` | `dataset=SENTINEL-1` | Only supported collection. |
| platform filter | `platform` | Defaults to `Sentinel-1`; caller may pass `Sentinel-1A`, etc. |
| processing level / product filter | `processingLevel` | Defaults to `GRD`. |
| beam mode | `beamMode` | Defaults to `IW`. |
| polarisation | `polarization` | Normalized to fixed order, e.g. `VV,VH`. |
| relative orbit | `relativeOrbit` | Non-negative integer. |
| absolute orbit | `absoluteOrbit` | Non-negative integer. |
| flight direction | `flightDirection` | Upper-cased, e.g. `ASCENDING`. |
| instrument | `instrument` | Optional. |
| search start | `start` | UTC, seconds precision, `Z` suffix. |
| search end | `end` | UTC, seconds precision, `Z` suffix. |
| AOI bbox | `bbox=west,south,east,north` | Derived by the caller from the AOI; clients cannot submit a provider URL. |
| result limit | `maxResults` | 1–200; bounded in code. |
| output format | `output=json` | Fixed by the adapter. |

The filter defaults match the documented ASF Sentinel-1 GRD search shape. They
are not evidence that a live ASF response uses every field; the adapter reads
optional fields defensively and the live fixture check remains a blocker.

## 5. Pagination and truncation behavior

ASF documents `maxResults` but no page, offset, cursor, or next-token keyword.
The adapter therefore does **not** invent one:

- Exactly one request is made per search; there are no follow-up pages and no
  unbounded loop.
- The accepted product count is capped at the requested limit.
- `returned_rows` is the number of features the provider returned, while
  `products` may be shorter because malformed rows were skipped.
- `truncated` is true when `returned_rows >= limit` or the accepted product
  count reaches the limit.
- `completeness` is `possibly_truncated` when truncated, otherwise `complete`.
  `complete` means only "fewer rows than the bound were returned and ASF
  supplied no continuation"; it is not a global exhaustiveness claim.
- A caller that needs a larger area or window must issue its own explicitly
  bounded searches. This phase adds no automatic time slicing.

These semantics differ from CDSE, whose result continues to report
`truncated` from STAC `next` links and leaves `completeness` at its `unknown`
default. The additive fields keep the CDSE response behavior unchanged.

## 6. Canonical acquisition identity algorithm

Algorithm ID: `sar-acquisition-v1`.

Inputs are normalized, assembled into canonical JSON with sorted keys and no
whitespace, and hashed with SHA-256. The resulting key is
`sar-acquisition-v1:<64 lowercase hex characters>`.

Normalization:

- Platform: trim, lower-case, `_` and spaces to `-`, collapse repeated `-`.
- Start/end: require a timezone; convert to UTC and format to seconds with `Z`.
  A naive timestamp is treated as missing, never assumed UTC.
- Relative orbit: non-negative integer rendered as a string.
- Mode: trim and upper-case.
- Product type: trim, upper-case, and reduce to the family before the first
  underscore. `GRD_HD`, `GRD_MD`, and `GRD_HS` all become `GRD`; `SLC` stays
  `SLC`.
- Polarisation: split on `, + ; / |` and spaces, upper-case, de-duplicate, then
  emit in the fixed order `VV,VH,HH,HV` followed by any other tokens sorted
  lexically. `VV+VH`, `vh vv`, and `["VV","VH"]` all become `VV,VH`.

Critical fields: platform, start, end, product type. If any is missing, the
identity has **no key** (`key = None`) and `complete = false`; no unsafe merge
is possible.

Optional fields: relative orbit, mode, polarisation. A missing optional field
still allows a key for diagnostics, but `complete = false` and `missing` names
the absent field. A deduplication layer must treat such a key as uncertain.

Footprint: excluded from the default key because providers describe the same
acquisition with slightly different geometry. `include_footprint=True` adds a
SHA-256 digest of the normalized Polygon/MultiPolygon geometry for callers that
need it; this is opt-in and does not change default matches.

Provider identifiers are never part of the key. Provider product IDs remain
preserved on the normalized product and are independent aliases.

Known limitations:

- CDSE catalog items expose one datetime and no stop time, so a CDSE-only
  product normally yields start only and an incomplete identity.
- MPC `datetime` is commonly an acquisition midpoint. The mapping must supply
  explicit start/end; the midpoint must not be used as start.
- Two genuinely different acquisitions with identical platform, start, end, and
  product type could collide. Optional fields reduce that risk but are not
  guaranteed present; callers must respect `complete`.
- Footprint identity is a digest of provider geometry, not a survey-grade
  spatial match.

Nothing persists a key in Phase 2B.2B.

## 7. MPC compatibility mapping

The common model can represent an MPC STAC item without implementing MPC
search or signing. No MPC adapter, STAC request, SAS request, or asset fetch
exists.

| MPC STAC item | Normalized representation | Current treatment |
| --- | --- | --- |
| `id` | `ProviderProduct.provider_product_id` | Preserved verbatim. |
| `collection` | `ProviderProduct.collection` | `sentinel-1-grd` is representable. |
| `properties.datetime` | `acquired_at` | Midpoint only; never used as acquisition start by identity. |
| Explicit start/end (item ID or properties) | `acquisition_start`, `acquisition_end` | Required for a complete identity. |
| `properties.sar:instrument_mode` | `instrument_mode` | Optional identity input. |
| `properties.sat:relative_orbit` | `relative_orbit` | Optional identity input. |
| `properties.sat:orbit_state` | `orbit_direction` | Normalized lower-case. |
| `properties.sar:polarizations` | `polarisation` | Fixed-order normalization. |
| `assets` (`vh`, `vv`, thumbnail) | `ProviderAsset` tuple | Multiple URLs are representable. |
| Asset media type | `media_type` | e.g. `image/tiff`. |
| Asset roles | `roles` | e.g. data, thumbnail. |
| Asset size | `size_bytes` | Metadata only. |
| Asset checksum | `checksum`, `checksum_algorithm` | Metadata only; no download verification. |
| SAS-signed access | `requires_signing`, `expires_at` | Describes a short-lived link; the link itself is memory-only. |

`ProviderAsset.href` is explicitly documented as potentially bearer-like. It
must not be logged, persisted, returned in an API response, or committed to a
fixture. Signed versus unsigned access and expiry are represented as metadata,
not as stored URLs. No signing interface is implemented in this phase.

## 8. CDSE backward-compatibility evidence

The CDSE path was not refactored:

- `build_satellite_provider` constructs `CopernicusCatalogProvider` with the
  same catalog URL, token URL, client ID, client secret, and timeout arguments.
- OAuth client-credentials flow, in-memory token cache, 60-second expiry margin,
  and `authenticate()` behavior are unchanged.
- `satellite_configuration_status` returns the same values for `disabled` and
  `copernicus_cdse`; ASF adds a new branch only.
- The CDSE parser gains additive `acquisition_start`/`absolute_orbit`/
  `instrument_mode`/`processing_level` fields; existing fields and the
  `truncated` behavior are unchanged.
- Discovery still uses the selected adapter through the same service path and
  the same organization-scoped AOI validation.
- `GET /api/v1/satellite/provider` keeps all legacy fields and adds a
  `providers` list. Legacy `collections`, `limitations`, `download_enabled:
  false`, and `processing_enabled: false` remain.

Evidence: the existing `test_cdse_authentication.py` (32 tests) and
`test_satellite_foundation.py` (16 tests), plus `test_satellite_preflight.py`
(22 tests), all pass unchanged. No CDSE test was edited in this phase.

## 9. Database changes deferred to a future phase

No schema, model, migration, active database, repository, or uniqueness
constraint was changed. Verified active state after the phase:

- revision `20261101_0006`
- SHA-256 `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`
- 4 incidents, 3 users, 3 rescue teams, 1 organization
- 0 `satellite_products`, 0 `satellite_aois`

Deferred additive requirements for Phase 2B.2D:

- A canonical key column (or a key table) with algorithm/version and a
  completeness/confidence marker.
- Multiple provider aliases per acquisition: provider ID, provider product ID,
  collection, first/last seen; preserve every provider ID.
- Acquisition start and end, absolute orbit, instrument mode, and processing
  level where the current product row only keeps one acquired timestamp.
- Provider asset metadata: name, roles, media type, size, checksum and
  algorithm, signing requirement, and expiry. Store metadata, never a signed
  URL.
- Revisited uniqueness rules, organization scoping, backfill, and audit for the
  new relationships.

No persistence of the new multi-provider relationships is implemented.

## 10. Security boundaries

- Offline only: no ASF, MPC, or CDSE endpoint was contacted; no OAuth token was
  requested; no Earthdata Login or SAS signing exists.
- ASF sends no credential and has no download transport. Discovery and
  authenticated download remain separate capabilities.
- Provider URLs, tokens, client secrets, signed URLs, and asset hrefs are not
  logged, persisted, or returned. The ASF metadata records only whether a
  download URL existed.
- The registry exposes no secret material; the public provider status endpoint
  reports capability and limitations only.
- All provider calls remain behind the existing authenticated, organization-
  scoped, rate-limited analyst discovery boundary. The new code does not weaken
  authorization, validation, or storage safeguards.
- No raster dependency (GDAL, Rasterio, NumPy), raster processor, flood
  threshold, or flood-extent claim was added. Processing stays unavailable.
- No storage quota, reserve, retention, backup, or lock setting was changed. No
  imagery was downloaded and no file was added under `incoming`, `raw`, or
  `quarantine`.
- No `.env` file was created or modified; `.env.example` is unchanged. No
  credential was created or changed.
- No application UI was modified.

Final read-only environment check after the full suite: active database SHA-256
`fbd9ed93…eac5b7`, revision `20261101_0006`, 4 incidents, 3 users, 3 rescue
teams; `F:` free space 42,860,634,112 bytes; `.instance.lock` still 35 bytes
with its pre-phase mtime; zero files in `incoming`, `raw`, and `quarantine`; no
`.env` file exists and `.env.example` is unchanged at 2,380 bytes.

## 11. Tests executed and actual results

New file: `backend/tests/test_satellite_multi_provider.py` (30 tests) covering:

- registry registration/resolution for ASF, CDSE, and MPC; selected-adapter
  isolation; unknown and duplicate rejection; capability honesty; ASF with no
  credentials
- ASF success, query parameters, AOI/time bounds, metadata normalization, no
  Authorization header, optional filters, empty results, malformed-row
  skipping, unreadable payload, HTTP 401/403/429/500/404, timeout, transport
  error, limit cap, truncation, exact-bound behavior, offset/variant field
  names, unsupported collection, over-long window, and zero limit
- canonical identity: same ASF/MPC acquisition yields the same key; different
  orbit, interval, or platform does not merge; deterministic polarisation;
  missing critical fields yield no key; missing optional fields are uncertain;
  repeatability; footprint opt-in; product wrapper
- asset contract representation and the public per-provider status response

Commands and results:

```text
.venv/Scripts/python.exe -m pytest \
  backend/tests/test_satellite_multi_provider.py \
  backend/tests/test_cdse_authentication.py \
  backend/tests/test_satellite_foundation.py \
  backend/tests/test_satellite_preflight.py -q
100 passed in 11.41s
```

```text
.venv/Scripts/python.exe -m pytest backend/tests -q
399 passed, 3 skipped in 145.14s (0:02:25)
```

The full-suite result was reconfirmed after the final code state; all three
skips are the same pre-existing environment-dependent skips recorded in earlier
phases. No test failed, was skipped to hide a failure, or had an assertion
weakened. All ASF tests use `httpx.MockTransport`; no test opens a live
provider connection.

## 12. Remaining blockers

1. **No live ASF response fixture.** The parser is defensive about field names,
   but a recorded, sanitized ASF response and an operator-authorized single
   discovery request are still required before trusting live normalization.
2. **No provider continuation.** ASF has no documented cursor; results at the
   bound are conservatively `possibly_truncated`. Large AOIs or long windows
   require explicit caller-side slicing, which is not implemented.
3. **No ASF rate-limit management.** HTTP 429 is mapped, but there is no
   backoff, quota accounting, or request budget.
4. **No ASF download path.** Earthdata Login, authorization, transport, size
   verification, and checksum validation are absent.
5. **No MPC adapter or signing.** STAC search, asset access, SAS signing, and
   anonymous-versus-account access rules are unimplemented and unverified.
6. **No persisted deduplication.** Canonical keys and provider aliases are
   in-memory only; no schema, migration, or repository support exists.
7. **No per-request provider selection.** The provider remains a deployment
   setting; discovery does not accept a provider field.
8. **No provider health verification.** Readiness is configuration-only; no
   provider reports `healthy`.
9. **No raster processing or flood detection.** No imagery, calibration,
   terrain correction, water mask, threshold, or extent product exists.
10. **CDSE identities are incomplete.** CDSE supplies no acquisition stop time,
    so a CDSE-only product cannot form a complete canonical identity.
11. **Storage remains validated for one pair only.** No download or capacity
    behavior changed in this phase.

## 13. Exact next recommended phase

**Phase 2B.2C — Offline MPC STAC adapter and asset metadata**, as proposed in
the Phase 2B.2A audit. It would implement a search-only MPC STAC adapter
against a recorded fixture, normalize `sentinel-1-grd` item properties and
`vh`/`vv` asset references, and model asset access behind a signing interface
with a fake signer in tests. It must not request a real SAS token, fetch an
asset, or download imagery.

This phase stops here. Phase 2B.2C is not started and requires explicit
operator approval.
