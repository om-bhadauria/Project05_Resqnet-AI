# RESQNET-AI — Phase 2B.1B: CDSE OAuth Authentication Verification

Status: implementation complete and locally verified with mocked HTTP. No real CDSE authentication was attempted because no operator authorization or credentials were available in this environment. No catalog, OData, S3, or download request was made. No imagery was downloaded, no raster processing was enabled, and no database migration or operational record was changed.

## 1. Existing implementation inspected

| Area | Finding |
| --- | --- |
| `backend/app/satellite/provider.py` | `CopernicusCatalogProvider` already performed the OAuth2 `client_credentials` exchange, cached the access token in process memory with a 60-second expiry margin, reused it, and mapped timeout, 401/403, 429, and malformed responses to typed errors. It had no public authentication-only entry point and did not expose the token status code. |
| `backend/app/core/config.py` | Satellite provider, catalog/token URLs, client ID/secret (`repr=False`), timeout, result limit, and the discovery authorization flag already existed. There was no separate authorization flag for a live authentication test. |
| `backend/app/satellite/preflight.py` | Offline readiness reported credential shape, adapter availability, storage readiness, and discovery authorization. Authentication was always `verified=false`, and `READY_FOR_AUTHORIZED_DISCOVERY` could be reached from configuration flags alone. |
| `backend/app/satellite/preflight_cli.py` | JSON and human reports with exit codes 0–4; strictly offline. |
| `docs/phase-2b-readiness-audit.md`, `docs/phase-2b-1a-cdse-integration-preflight-report.md`, `docs/phase-2a-satellite-intelligence-foundation.md` | Established the token endpoint, `client_credentials` grant, no-extra-scopes guidance, memory-only token custody, and the remaining account/OAuth-client blocker. |
| `backend/.env.example`, `docs/local-development.md`, `docs/security.md` | Documented the discovery flag, fail-closed startup, and memory-only token handling. |

The token endpoint already configured and documented is:

```
https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token
```

It is used unchanged. The grant remains `client_credentials`; no scope, audience, refresh flow, or client-provisioning requirement was invented.

## 2. New changes and files modified

| File | Change |
| --- | --- |
| `backend/app/satellite/authentication.py` (new) | One-shot `verify_cdse_authentication()`; redacted `AuthenticationVerification` result; credential placeholder/shape gate; error classification for 400/401/403/429/5xx/timeout/network/malformed responses; credential-issue helper shared with preflight. Contains no token field. |
| `backend/app/satellite/provider.py` | Added `authenticate()` returning only the declared token lifetime; recorded `status_code` on provider errors (never the response body); treated 5xx as provider-unavailable rather than an authentication rejection; rejected non-positive token lifetimes; kept the existing in-memory cache and 60-second expiry margin. |
| `backend/app/core/config.py` | Added `satellite_live_auth_authorized` (`RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED`, default `false`), separate from discovery authorization. |
| `backend/app/satellite/preflight.py` | Authentication readiness now reports configured / live-test-authorized / attempted / verified / outcome / expiry / retry-after / verified-at separately. Added `AUTHENTICATED_NOT_AUTHORIZED`; `READY_FOR_AUTHORIZED_DISCOVERY` now requires in-run verification plus the discovery flag; a failed attempt adds `cdse_authentication_failed` and reports `BLOCKED`; `network_calls_made` reflects the supplied attempt. |
| `backend/app/satellite/preflight_cli.py` | Added `--verify-auth`, which performs at most one token request when the auth flag is true. Added exit code `5` for authenticated-but-not-authorized. Human output shows the auth outcome and detail. |
| `backend/tests/test_cdse_authentication.py` (new) | 32 mocked tests covering the required matrix. |
| `backend/tests/test_satellite_preflight.py` | Updated READY semantics and added verified/unverified/failed transitions; 22 tests total. |
| `backend/.env.example` | Documented the new auth flag and its separation from discovery. |
| `docs/local-development.md` | Documented `--verify-auth`, statuses including `AUTHENTICATED_NOT_AUTHORIZED`, exit code 5, and the non-persistence rule. |
| `docs/security.md` | Documented the one-shot, separately gated authentication test. |

No API route, shared contract, UI, database model, migration, or storage behavior changed. No new dependency was added.

## 3. OAuth flow and configuration requirements

1. The operator provisions a Sentinel Hub / CDSE OAuth client for `client_credentials` and stores the ID and secret only in the server environment or secret store.
2. `RESQNET_SATELLITE_PROVIDER=copernicus_cdse` enables the provider. Application startup still fails closed if either credential is absent.
3. `python -m app.satellite.preflight --verify-auth` checks, in order: authorization flag, provider, credential presence/placeholder/whitespace/shape. Any failure returns without a request.
4. When all gates pass, the command sends exactly one form-encoded `POST` to the configured HTTPS token endpoint with `grant_type=client_credentials`, `client_id`, and `client_secret`, using the configured timeout (default 20 s, no retry).
5. Success requires a JSON object with a non-empty string `access_token` and, when present, a finite positive `expires_in`. The token is stored only in the provider instance's memory with a 60-second refresh margin; the token value is not returned by any function, report, or log.
6. The verification result is process-local. A later run starts unverified unless `--verify-auth` is used again.
7. A successful token response does not authorize discovery, does not permit downloads, and does not prove account quota or catalog access.

Outcome values: `not_authorized`, `not_configured`, `invalid_configuration`, `verified`, `invalid_credentials`, `forbidden`, `authentication_rejected`, `rate_limited`, `timeout`, `network_error`, `provider_error`, `malformed_response`. Offline preflight uses `not_attempted`.

## 4. Security safeguards

- Live authentication is disabled by default and gated by a flag independent of discovery authorization. Neither flag triggers a request by itself.
- Missing, partial, whitespace-containing, placeholder, or identical credentials make no request.
- Before any credential leaves the host, the token URL must be HTTPS with a host and no embedded userinfo, and the timeout must be finite and positive. Unsafe transport configuration returns `invalid_configuration` without a request.
- Only the token endpoint is contacted. The verification path has no catalog, OData, S3, or download code.
- Provider response bodies and exception text are never echoed. Details are fixed, generic messages built locally.
- The result dataclass has no token, secret, or authorization-header field; `as_dict()`, `repr()`, CLI JSON, and human output were tested for leakage.
- The token is never written to the database or a file; a test blocks `sqlite3.connect` and asserts the working directory stays empty.
- 429 preserves only `Retry-After` seconds. 401/403/5xx are distinguished without provider detail.
- Existing storage locks, quota, reserve, retention, and database protections were untouched.

## 5. Automated test results

All HTTP behavior is mocked with `httpx.MockTransport`; every test uses dummy credentials that exist only in the test file.

| Check | Result |
| --- | --- |
| New authentication tests | **32 passed** |
| Authentication + preflight tests | **54 passed** |
| Focused satellite, auth, preflight, storage, lock, hardening | **152 passed** |
| Full backend suite | **369 passed, 3 skipped** (`pytest`, exit 0, 140.73 s) |
| main-web tests | **235 passed** (Phase 2B.1A baseline; no frontend file changed) |
| rescue-dashboard tests | **7 passed** (Phase 2B.1A baseline; no frontend file changed) |
| Frontend typechecks | **PASS** (Phase 2B.1A baseline) |

Covered cases: missing credentials, partial credentials, placeholders, default-disabled authorization, disabled provider, successful mocked exchange, request form/endpoint shape with no scope, malformed and unreadable bodies, non-positive lifetimes, timeout, connection failure, 400/401/403/429/500/503, token reuse, expiry refresh, redaction, no disk/database persistence, no catalog/OData/S3 request, CLI refusal without authorization, and CLI verified-but-not-authorized (`AUTHENTICATED_NOT_AUTHORIZED`, exit 5).

No pre-existing failure was observed. The full backend suite completed with 369 passed and 3 skipped (exit 0); the 3 skips are the pre-existing `RESQNET_P1B_LIVE_DB`-conditional module and were not introduced by this phase.

Post-run preservation checks: the operational database still has SHA-256 `fbd9ed934307915de6633033457cef1e9196fde0d3c133834663398a90eac5b7`, `integrity_check=ok`, revision `20261101_0006`, 4 incidents, and 0 satellite products. `F:\RESQNET-DATA` still has its full layout, free space remains 42,860,634,112 bytes, and `.instance.lock` was not acquired or modified (mtime unchanged at 2026-11-01T19:26:45).

## 6. Live authentication result

**NOT PERFORMED.** This is the intended outcome of the policy in Step 6:

- `RESQNET_COPERNICUS_CLIENT_ID` and `RESQNET_COPERNICUS_CLIENT_SECRET` are absent from the process environment; `backend/.env` is absent.
- `RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED` is unset, so it resolves to `false`.
- The operator has not confirmed CDSE account activation or authorized a live test.
- No credential was requested in chat or command output.

Offline command evidence, run from `backend`:

```
python -m app.satellite.preflight --verify-auth
```

```text
Status: NOT_CONFIGURED
Authentication configured: no
Live authentication test authorized: no
Authentication verification: not_authorized
Authentication detail: Live CDSE authentication testing is not authorized. ...
Network calls made: no
Storage ready for one maximum-size product above reserve: yes
```

Exit code `3`. The report contained no credential and made no request. The plain offline run (`--json`, no `--verify-auth`) also exited `3` with `network_calls_made=false` and the storage snapshot unchanged: volume total 42,949,668,864 B, free 42,860,634,112 B, quota 21,474,836,480 B, reserve 10,737,418,240 B.

## 7. Remaining blockers

1. CDSE account activation is unconfirmed.
2. No OAuth client has been provisioned, so no real credential exists in this workspace.
3. No real token request has been made; live endpoint behavior, token lifetime, and error bodies remain unconfirmed against CDSE.
4. Catalog discovery authorization remains false and untested.
5. Download authorization (S3 versus an approved OData mechanism) remains undecided and out of scope.

## 8. Exact prerequisites for Phase 2B.1C — Single Sentinel-1 Catalog Discovery

1. Operator confirms the CDSE account is active, terms and quota are accepted, and a Sentinel Hub OAuth client with `client_credentials` is provisioned.
2. Credentials are stored server-side only; no secret is placed in a file, report, URL, or command argument.
3. With `RESQNET_SATELLITE_PROVIDER=copernicus_cdse`, run the offline preflight and require `CONFIGURED_NOT_VERIFIED` with `authentication.configured=true`, adapter available, storage ready, and no secrets.
4. For one approved window, set `RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED=true` and run `--verify-auth`. Require `verified=true`, `outcome=verified`, and no token in output. Unset the flag afterwards.
5. Obtain separate written authorization for one bounded discovery. Only then set `RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true`; the preflight must report `READY_FOR_AUTHORIZED_DISCOVERY`. Do not enable this flag in the same step as authentication.
6. Run discovery against an isolated backend and temporary database/storage root: verifier role, small non-sensitive AOI, seven-day window, `limit: 5`, `sentinel-1-grd` only.
7. Record timestamp, AOI, window, status, feature count, truncation, and elapsed time. Confirm no token, credential, provider body, or stack trace appears in logs or responses.
8. Stop. Do not download a product in Phase 2B.1C.

## 9. Acceptance summary

| Criterion | Result |
| --- | --- |
| Reuses existing OAuth implementation | **PASS** — one token path shared by search and verification |
| Official endpoint, grant, no invented scope | **PASS** — existing CDSE endpoint and `client_credentials` |
| HTTPS and bounded timeout, no retry | **PASS** |
| Token response validation | **PASS** — token string and positive finite lifetime |
| 400/401/403/429/timeout/network/5xx handling | **PASS** — mocked tests |
| No token/secret/header/body exposure | **PASS** — result has no token field; redaction tests |
| No token persistence | **PASS** — memory only; disk/database test |
| Expiry handling and reuse | **PASS** — 60-second margin, refresh test |
| Authorization disabled by default | **PASS** — both flags false |
| Missing → NOT_CONFIGURED; incomplete → BLOCKED | **PASS** — preflight transitions |
| Success kept separate from discovery authorization | **PASS** — `AUTHENTICATED_NOT_AUTHORIZED`, exit 5 |
| No STAC/OData/S3/download during verification | **PASS** — single token URL assertion |
| Storage and database preserved | **PASS** — no storage write, no migration, no record change |
| Live authentication | **NOT VERIFIED** — intentionally not performed |

Phase 2B.1B stops here. Phase 2B.1C and Phase 4 were not started.
