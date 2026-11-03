# Phase 2B.1A — CDSE Integration Preflight and Secure Configuration

Date: 2026-11-01
Scope: offline Copernicus Data Space Ecosystem (CDSE) configuration validation, redacted readiness diagnostics, and storage-safety checks.
Status: implementation complete and locally verified. No CDSE login, OAuth token request, STAC/OData/S3 request, imagery download, raster processing, migration, or database change was made.

Environment:

- Primary project: `E:\project\RESQNET-AI`
- Satellite storage root: `F:\RESQNET-DATA`
- Secondary copy: `D:\project\RESQNET-AI` (untouched)
- Active database: `resqnet-local.db`, revision `20261101_0006`
- Backend runtime: `.venv\Scripts\python.exe` (Python 3.14.7)

## 1. Existing capabilities discovered

The Phase 2A satellite domain already provided most of the CDSE adapter. Phase 2B.1A did not duplicate it.

| Capability | Existing state before this phase | Gap addressed |
| --- | --- | --- |
| Provider selection | `RESQNET_SATELLITE_PROVIDER` accepts `disabled` or `copernicus_cdse`, defaults to `disabled`. Unknown values fail startup. | None. |
| Credential loading | `RESQNET_COPERNICUS_CLIENT_ID` and `RESQNET_COPERNICUS_CLIENT_SECRET` are read server-side; enabling Copernicus without both raises at startup. | A diagnostic path was needed to report incomplete configuration instead of failing before diagnosis. |
| Catalog adapter | `CopernicusCatalogProvider` performs OAuth `client_credentials` and one STAC search page; tokens are memory-only; no download method exists. | Availability and configuration shape were not reported. |
| Configuration status | `satellite_configuration_status` returns `disabled`, `configured`, or `missing_credentials`. | It does not distinguish validated shape, authorization, storage readiness, or blockers. |
| Provider API | `GET /api/v1/satellite/provider` reports provider, enabled, configuration, collections, and that download/processing are disabled. | It never claims authentication success but has no readiness detail. |
| Storage safeguards | Phase 3.5 enforces a 20 GiB quota, 10 GiB reserve, capacity fit, single-process lock, and no automatic deletion. | The preflight needed to consume these checks without changing them. |
| Tests | Phase 2A uses `httpx.MockTransport`; no live request exists. Storage and lock suites are deterministic. | No offline readiness report or redaction tests existed. |

The existing `CopernicusCatalogProvider` was not modified. Its first real token request remains the point at which authentication can actually be tested.

## 2. New implementation

### 2.1 Readiness statuses

`backend/app/satellite/preflight.py` adds a dependency-light, offline preflight with four statuses:

| Status | Trigger |
| --- | --- |
| `NOT_CONFIGURED` | Provider disabled, unsupported provider with no usable configuration, or both CDSE credentials absent. |
| `CONFIGURED_NOT_VERIFIED` | Provider enabled, both credentials present with a valid shape, URLs/settings valid, storage ready, and live discovery not explicitly authorized. Authentication remains untested. |
| `READY_FOR_AUTHORIZED_DISCOVERY` | The preceding conditions plus `RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true`. This still does **not** mean authentication was verified. |
| `BLOCKED` | Any hard blocker: partial/invalid credentials, invalid URL shape, invalid timeout/result limits, missing/unwritable storage root, incomplete layout, capacity failure, free space below reserve, insufficient product or quota headroom, disabled storage, or invalid storage configuration. |

Precedence is deliberate: `NOT_CONFIGURED` when there is no usable provider configuration; otherwise any blocker yields `BLOCKED`; authorization only upgrades an otherwise-valid configuration to `READY_FOR_AUTHORIZED_DISCOVERY`.

### 2.2 Credential and configuration validation

The preflight checks, without contacting CDSE:

- Client ID and secret presence.
- No internal whitespace.
- No obvious placeholder values or `<...>` markers.
- Secret differs from client ID.
- HTTPS catalog and token URLs with a host and no embedded userinfo.
- Positive timeout and `satellite_max_results` between 1 and 200.
- Storage configuration validity through the existing `StorageConfig`/`StorageService`.

These are configuration-shape checks only. They cannot prove that credentials are valid, that the account is verified, or that CDSE will accept the request.

### 2.3 Secret redaction

`redact_text()` removes:

- The configured client ID and secret by literal replacement.
- URL-embedded credentials (`https://user:password@host`).
- `Authorization: Bearer ...` values.
- Token- and secret-like `name=value` or `name: value` patterns.

The client ID and secret fields were also marked `repr=False` in `Settings`, so a logged or printed settings object cannot expose them. The readiness report contains only presence/shape booleans and never includes the client ID, secret, token, or absolute storage path.

### 2.4 Storage readiness

The report shows:

- Storage enabled state.
- Root configured, root basename only, existence, writability, and layout completeness.
- Volume total and free bytes.
- Quota, reserve, used bytes, remaining quota, and per-product limit.
- Whether quota plus reserve fit the volume.
- Whether free space covers the reserve.
- Whether free space above the reserve can fit one maximum-size product.
- Whether remaining logical quota can fit one maximum-size product.
- A bounded detail string and machine-readable blocker codes.

No file is created, changed, moved, or deleted. The report reads the existing root only. The 20 GiB quota, 10 GiB reserve, retention values, and lock behavior are unchanged.

### 2.5 Explicit authorization flag

A new server-side setting, `RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED`, defaults to `false`. It records operator authorization separately from configuration completeness. It makes no request by itself and does not alter the discovery endpoint's existing behavior. Actual discovery still requires an authenticated analyst request and valid credentials.

### 2.6 CLI

From the `backend` directory:

```
python -m app.satellite.preflight
python -m app.satellite.preflight --json
```

Exit codes:

| Code | Meaning |
| ---: | --- |
| 0 | `READY_FOR_AUTHORIZED_DISCOVERY` |
| 1 | `BLOCKED` |
| 2 | `CONFIGURED_NOT_VERIFIED` |
| 3 | `NOT_CONFIGURED` |
| 4 | Configuration could not be loaded |

Only the preflight loader relaxes the startup requirement for complete CDSE credentials (`Settings.from_environment(require_complete_satellite_credentials=False)`). Normal application startup remains fail-closed.

## 3. Files changed

Added:

- `backend/app/satellite/preflight.py` — statuses, validation, storage checks, redaction, report.
- `backend/app/satellite/preflight_cli.py` — text/JSON command and exit codes.
- `backend/tests/test_satellite_preflight.py` — 19 offline tests.
- `docs/phase-2b-1a-cdse-integration-preflight-report.md` — this report.

Modified:

- `backend/app/core/config.py` — live-discovery authorization flag, hidden credential repr, optional preflight loading mode.
- `backend/.env.example` — documented the authorization flag (default `false`).
- `docs/local-development.md` — documented the preflight command, statuses, exit codes, and flag.

No API schema, shared contract, migration, UI, database, backup, or storage file was changed.

## 4. Tests executed and results

New suite: `backend/tests/test_satellite_preflight.py`

Coverage:

- Disabled provider → `NOT_CONFIGURED`.
- Both credentials missing → `NOT_CONFIGURED` with both blockers.
- Partial credentials → `BLOCKED`.
- Complete valid shape → `CONFIGURED_NOT_VERIFIED`, `authentication.verified=false`.
- Explicit authorization with ready storage → `READY_FOR_AUTHORIZED_DISCOVERY`.
- Authorized configuration with missing root → `BLOCKED`.
- Incomplete layout → `BLOCKED`.
- Free space below reserve → `BLOCKED`.
- Reserve enforcement and product headroom transition.
- Impossible per-product/quota relationship → `BLOCKED`.
- Disabled storage → `BLOCKED`.
- Invalid URL shape → `BLOCKED`.
- Placeholder credentials → `BLOCKED`.
- Redaction of known credentials, bearer tokens, and URL userinfo.
- Report/settings `repr` contain no secret values or absolute root.
- No socket or `httpx.Client.send` call during preflight.
- CLI JSON output, exit code, and redaction.
- Fail-closed startup still raises; relaxed preflight loader diagnoses instead.
- Authorization flag defaults to `false`.

Results:

| Check | Result |
| --- | --- |
| New preflight tests | **19 passed** |
| Focused satellite, preflight, storage, lock, hardening | **117 passed** |
| Full backend suite | **334 passed, 3 skipped** (`pytest`, exit 0, 141.77 s) |
| main-web tests | **235 passed** |
| main-web typecheck | **PASS** |
| rescue-dashboard tests | **7 passed** |
| rescue-dashboard typecheck | **PASS** |

No pre-existing test failure was observed: the full backend suite, focused suites, and both web checks all passed. The 3 skips are the pre-existing environment-conditional skips and were not introduced by this phase.

## 5. Local preflight evidence

Command run from `backend` with the current default configuration:

```
python -m app.satellite.preflight --json
```

Observed, abridged:

```json
{
  "status": "NOT_CONFIGURED",
  "network_calls_made": false,
  "provider": "disabled",
  "authentication": {"configured": false, "verified": false},
  "catalog_adapter": {"available": false},
  "live_discovery": {"authorized": false},
  "storage": {
    "root_exists": true,
    "root_writable": true,
    "layout_complete": true,
    "volume_total_bytes": 42949668864,
    "volume_free_bytes": 42860634112,
    "quota_bytes": 21474836480,
    "reserve_bytes": 10737418240,
    "capacity_fits_volume": true,
    "reserve_satisfied": true,
    "product_headroom_satisfied": true,
    "ready": true
  }
}
```

Exit code was `3` (`NOT_CONFIGURED`). The report made no external request and contained no credential. The storage section confirms the Phase 3.5 safeguards still describe the actual volume.

## 6. Remaining CDSE account and authentication dependencies

- The CDSE account registration is still pending verification.
- No OAuth client has been provisioned, so no real client ID or secret exists in this workspace.
- No authentication test has been performed. The report deliberately leaves `authentication.verified=false` in every status.
- No live STAC catalog search has been made; endpoint paths, response shapes, token lifetime, pagination, and rate-limit headers remain unconfirmed against the live service.
- The download authorization path (S3 versus an approved OData mechanism) is still an operator decision. This phase does not implement or test it.
- CDSE terms, quota budget, attribution, and redistribution acceptance remain unrecorded.
- The catalog adapter still reads one page and does not compute AOI coverage or retain a download locator.

## 7. Exact next steps for Phase 2B.1 live catalog discovery

1. Operator confirms the CDSE account is verified and accepts the applicable terms and quota budget.
2. Operator provisions a Sentinel Hub OAuth client using `client_credentials` and stores the ID and secret only in the server environment or secret store.
3. Set `RESQNET_SATELLITE_PROVIDER=copernicus_cdse` and run `python -m app.satellite.preflight --json`. Require `CONFIGURED_NOT_VERIFIED` first; the report must show valid credential shape, adapter available, storage ready, and no secrets.
4. Obtain explicit written authorization for one bounded live discovery. Only then set `RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true` for that window; the preflight should then report `READY_FOR_AUTHORIZED_DISCOVERY`.
5. Start an isolated backend on a temporary database and temporary, test-owned storage root. Do not use the operational database.
6. Submit one discovery request as a verifier with a small non-sensitive AOI, a short window (for example seven days), `limit: 5`, and `sentinel-1-grd` only.
7. Record the timestamp, AOI, window, limit, HTTP status, feature count, truncation flag, and elapsed time. Confirm no token, client ID, secret, provider body, or stack trace appears in logs or responses.
8. Stop. Do not download a product in the same phase. Authentication evidence belongs to Phase 2B.1; storage/download work needs separate authorization.

## 8. Acceptance summary

| Criterion | Result |
| --- | --- |
| Preflight runs locally | **PASS** |
| Truthful status without claiming authentication | **PASS** |
| Redacted diagnostics and errors | **PASS** |
| Missing/partial credential detection | **PASS** |
| Storage root, capacity, reserve, and quota checks | **PASS** |
| No external network calls | **PASS** (test guard and `network_calls_made=false`) |
| Existing database unchanged | **PASS** — SHA-256 unchanged, integrity `ok`, revision `20261101_0006`, 4 incidents, 0 satellite products |
| Existing storage/lock protections unchanged | **PASS** — preflight is read-only; layout intact, free space identical, lock file not acquired or modified |
| Full backend suite | **PASS** — 334 passed, 3 skipped |
| Live CDSE authentication | **NOT VERIFIED** — intentionally out of scope |
| Live catalog discovery | **NOT VERIFIED** — intentionally out of scope |
| Download authorization | **NOT VERIFIED** — still an operator decision |

Phase 2B.1A stops here. Phase 2B.1 and Phase 4 were not started.
