# RESQNET AI Security and Safety Baseline

## Status

These are required design controls for later phases. Phase 2 implements local authentication, one optional read-only weather adapter, and a disabled-by-default read-only Copernicus catalog adapter with no imagery download or raster processing. No external storage, identity federation, emergency integration, or notification delivery is implemented.

## Secrets management

- Keep credentials, signing keys, database passwords, provider tokens, and service-account files server-side.
- Never commit .env, private keys, credential exports, or generated secret files. .env.example contains placeholders only.
- Use encrypted deployment secret storage, rotate after suspected exposure, and give every integration a least-privilege credential per environment.
- Frontends receive only explicitly public configuration. A browser SDK capability does not make a value safe to disclose.
- Fail closed when required production secrets are absent; local development uses no-credential fake/offline adapters.

## Authentication and authorization

- Establish identity at the API boundary with an approved provider in a later phase; do not create custom password storage without approval.
- Enforce authorization server-side for every resource and action; UI visibility is not authorization.
- Model role and organization/incident scope separately. Roles alone must not grant access to every agency's records.
- Proposed roles are citizen, verifier, coordinator, dispatcher, administrator, and service account; exact permissions need a decision record.
- Require stronger controls for alert approval, responder location, exports, administration, and secret handling.
- Validate token issuer, audience, expiry, and relevant claims; use short-lived credentials.

### Phase 2 local implementation

Phase 2 stores development users in the local database with per-password random-salt scrypt hashes. Login verifies the stored hash and issues a short-lived HMAC-SHA256 signed bearer token containing only the user subject and expiry. Each protected request resolves the persisted user from that token, then enforces its role and organization server-side. Unknown or inactive accounts still run a scrypt verification against a dummy hash so failed-login timing does not reveal whether an email is registered. Local demo credentials are seeded only outside production and are documented as development fixtures. They are not a production identity solution.

The current interface does not yet implement password reset, MFA, token revocation, refresh tokens, account lockout, email verification, external identity-provider federation, or production key rotation. Those remain required before operational deployment.

## Input validation and abuse prevention

- Validate shape, type, length, enum values, UTC timestamps, coordinates, media metadata, and state transitions at the API boundary.
- Use schema validation and allowlists; reject unknown sensitive fields.
- For future evidence uploads: enforce size/type, malware scanning, access control, and opaque storage references rather than user filesystem paths.
- Apply rate limits, quotas, duplicate-report controls, and abuse monitoring to public reporting.
- Use parameterized data access and output encoding. Generate IDs, authorization scope, and audit context on the server.
- Keep outbound provider calls server-side with bounded timeouts. Never place provider keys in URLs returned to clients, frontend code, or logs; validate provider payload structure and numeric ranges before use.

### Implemented local controls

- A per-client sliding-window limiter applies stricter buckets to login, incident creation, weather context, and satellite discovery than to general reads. Rejections return 429 with `Retry-After`, the request ID, and CORS headers.
- Request bodies are capped at `RESQNET_MAX_REQUEST_BYTES` (1 MiB default) before routing; oversized bodies return 413.
- CORS requires explicit `http`/`https` origins and rejects wildcard values at startup. Production must configure an explicit origin list.
- Unhandled errors return a generic 500 envelope with the request ID. Default error logs contain only the exception type, method, path, and request ID; full tracebacks are DEBUG-only. Bodies, headers, tokens, and query strings are never logged.
- Successful weather responses use a bounded TTL/LRU cache (default 60 seconds, 128 entries) keyed by coordinates rounded to about 110 m, reducing provider amplification. Failures are not cached.
- Limitations: the limiter and cache are in-process and per worker, clients behind a proxy may share the proxy address, and there is no distributed quota or single-flight de-duplication. A shared store and proxy-aware client identity are required before horizontally scaled production use.

### Manual official-source refresh

Phase 1 (Public Refresh & Provider Reliability) intentionally opens the Data Sources refresh workflow (`GET /ingestion/refresh/status`, `GET /ingestion/refresh`, `GET /ingestion/refresh/{job_id}`, `POST /ingestion/refresh`) to public Main Dashboard visitors while hardening server-side abuse controls and preserving strict authentication on all operational routes:

- Only code-registered provider identifiers (`gdacs`, `eonet`, `usgs`) are accepted (`max_length=3`, duplicate/unknown/extra fields rejected with `422`). There is no URL, command, module path, feed configuration, credential, or user-supplied code parameter, preventing SSRF or arbitrary outbound fetches.
- Request bodies on `POST /ingestion/refresh` are capped at `RESQNET_REFRESH_BODY_MAX_BYTES` (`4,096` bytes) before routing (`413`).
- Jobs run server-side with bounded timeouts (`20 s`), bounded retries (`1` retry / `5 MiB` cap), and strict HTML interstitial detection (HTML anti-bot pages returned with HTTP 200 fail cleanly as `unavailable` rather than being parsed or echoed).
- Database-enforced concurrency & global quotas: nullable unique `active_key = "global"` prevents concurrent jobs (`409 refresh_in_progress`), global post-run cooldown (`30 s` default) returns `429 refresh_cooldown` with `Retry-After`, and the database-backed global rolling window (`RESQNET_REFRESH_GLOBAL_MAX_REQUESTS = 10` per `RESQNET_REFRESH_GLOBAL_WINDOW_SECONDS = 900 s`) returns `429 rate_limited` with `Retry-After` across processes sharing PostgreSQL/SQLite.
- Process-local per-client rate limiting enforces `RESQNET_RATE_LIMIT_REFRESH_REQUESTS = 3` triggers per `60 s` and `RESQNET_RATE_LIMIT_REFRESH_READ_REQUESTS = 60` read/status calls per `60 s` per client key. The frontend disables triggers while running or in cooldown, but all enforcement is server-side.
- Envelopes expose only job status, provider counters and timestamps, a whitelisted error category, and a bounded sanitized `error_detail`. Feed URLs, response bodies, headers, client addresses, credentials, and stack traces are never returned or logged.
- Provider failures are isolated and never delete previously ingested events. A job is `succeeded` only when every requested provider succeeded; incomplete runs are `partial` or `failed`. A restart marks in-flight jobs `interrupted` and releases the slot without automatic resume.
- Optional bearer attribution: `POST /ingestion/refresh` remains usable without login; if an `Authorization` header is supplied, it must be a valid `rescue_operator` token (`401`/`403` otherwise) and records authenticated audit attribution (`access_scope: "authenticated"` vs `"public"`). Protected operational routes (`incidents` writes/review-queue/verification, `rescue-tasks`, `alerts`, `notifications`, `satellite` protected routes) remain strictly role-enforced.
- Remaining limitations: per-client middleware buckets and the in-process worker remain per-instance, and reverse proxies without trusted client-IP forwarding collapse per-IP middleware buckets onto the proxy address (partially mitigated by the DB-backed global rolling window and cooldown). Horizontally scaled multi-worker deployments should still share client-IP attribution or distribute workers via an external queue when needed.

### Satellite catalog discovery (Phase 2A)

Phase 2A adds an authenticated, organization-scoped satellite metadata workflow. It performs no download and no raster processing.

- `RESQNET_SATELLITE_PROVIDER` defaults to `disabled`. Enabling `copernicus_cdse` requires `RESQNET_COPERNICUS_CLIENT_ID` and `RESQNET_COPERNICUS_CLIENT_SECRET` server-side. Startup validation and `build_satellite_provider` both fail closed when credentials are absent.
- No credential or token is returned by an endpoint, written to the database, included in logs, or placed in a URL. OAuth access tokens are cached in memory only, expire with a safety margin, and are used solely as a bearer header to the configured catalog and identity hosts.
- Phase 2B.1B adds a one-shot authentication test (`python -m app.satellite.preflight --verify-auth`). It is gated by `RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED`, which defaults to `false` and is separate from discovery authorization. The test makes at most one `client_credentials` POST to the configured token endpoint, classifies 400/401/403/429/5xx/timeout/network failures without echoing provider bodies, and never calls the catalog, OData, S3, or a download endpoint. Verification results are process-local and are not persisted; a successful token response does not authorize discovery or downloads.
- Discovery accepts an organization-scoped AOI ID, a bounded time window, allowlisted collections, and a result limit. It does not accept a provider URL, token, arbitrary query, or download path, so it cannot be used as an open proxy.
- Only `verifier` and `rescue_operator` roles may create or read AOIs, run discovery, pair products, or read jobs/results. Reads and writes are scoped to the caller's organization; another organization's identifiers return `404`.
- Discovery has a stricter per-client rate limit (default 10 per 60 s) than general reads. Provider failures map to bounded error codes: `satellite_not_configured` (503), `satellite_authentication_failed` (503), `satellite_rate_limited` (429 with `Retry-After`), `satellite_timeout` (504), and `satellite_provider_error` (502). Provider response bodies, tokens, and stack traces are never returned.
- Catalog metadata is untrusted input. The parser validates required identifiers, supported collection names, timestamps, bbox ranges, and numeric ranges; malformed features are skipped and counted, never stored. Provider payloads are not retained.
- Audit events record AOI creation, discovery counts, acquisition pairing, and job status changes. They contain counts, identifiers, and sanitized categories, not credentials or raw provider payloads.
- Processing jobs cannot fabricate results. With no processor configured, a queued job becomes `blocked` with `processor_unavailable`. If a future processor returns without persisting a result, the job is marked `failed` with `missing_result`.
- Raw imagery, when a future processor is authorized, must be stored outside the application source tree with explicit disk/quota checks. Phase 2A performs no download; Phase 3 adds that bounded storage boundary.
- The catalog adapter, limiter, and token cache are process-local. Multi-worker deployment needs a shared token/quota strategy and proxy-aware client identity before production use.

### Satellite storage and retrieval (Phase 3)

Phase 3 adds a server-configured storage boundary. It ships no live download transport, so the default server performs no Copernicus download and no raster processing.

- Approved roots and layout. Data lives under `F:\RESQNET-DATA` with `incoming`, `raw`, `work`, `derived`, `outputs`, `manifests`, `logs`, `quarantine`, `backups`, and `.trash`. The development drive `E:` is not a storage destination, and `D:` is excluded from all reads, writes, copies, backups, and scans.
- Restricted ACL. Only the storage root has a non-inherited ACL granting full control to the local account, `SYSTEM`, and `BUILTIN\Administrators`; the rest of `F:` is not modified. Child directories inherit. Storage must not be placed inside the application source tree.
- Path confinement. Every locator is server-generated, normalized, checked against unsupported collections and Windows-reserved names, and resolved under the root with a prefix guard. Client input cannot choose a filesystem path, file name, or provider URL.
- Immediate capacity gates. Every allocation checks actual free space on the target volume, the logical quota, the per-product maximum, the processing-workspace cap, and the 10 GiB free-space reserve, in that order. A rejection is category-specific and never deletes files to make room. The quota is logical: `E:` and `F:` are partitions of the same physical NVMe disk, so it is not a hardware-failure or physical-isolation guarantee.
- Integrity before completion. Downloads stage in `incoming`, are size-capped, flushed, SHA-256 verified, and only then published without overwriting an existing target. Publication uses an exclusive hard link and returns a duplicate-download conflict if the target exists. Capacity and quota are checked again immediately before publication because both can change during a long transfer. A checksum or size mismatch quarantines the staged file and leaves the product `failed`; no target is created. A row is `stored` only after verification and publication.
- Lifecycle and recovery. Statuses are `not_stored`, `queued`, `downloading`, `verifying`, `stored`, `failed`, `interrupted`, `quarantined`, and `cancelled`. Recovery metadata is written as `<temp>.part.json` beside the staged file before bytes stream, carries the expected size and SHA-256, and moves to a `finalized` phase with the verified digest and final locator after publication. It is retained after a transport interruption and after a crash between finalization and database commit, so the file can be adopted or discarded deterministically; the caller removes it only after the stored state commits. Startup marks stale `downloading`/`verifying` rows `interrupted`, marks a stored row with no file `interrupted`, adopts a file whose expected size and checksum can be proven, and quarantines a file whose expected digest cannot be proven rather than trusting it. These transitions write a system audit event. Scan/discard moves `.part` files and sidecar metadata to `.trash`, never deleting them in place, and reports orphaned sidecars explicitly. A failed attempt does not permanently block retry.
- Bounded concurrency and single-process enforcement. One in-process ticket serializes downloads, so a second request returns `download_in_progress`. Because the manager, transport, capacity checks, and rate limiter are process-local, the server also requires an exclusive OS file lock at `<root>\.instance.lock` and fails closed at startup if another process holds it. One backend process per storage root is supported; multi-worker or multi-host use requires shared locking, a shared queue, and shared rate limiting, and is not claimed.
- Response hygiene. Errors return bounded categories; the absolute root, credentials, tokens, raw provider bodies, and stack traces are never returned. `GET /satellite/storage` exposes only the root's final component. Audit events record completion, failure, adoption, quarantine, and missing-file categories without paths or file contents.
- Retention. The retention service requires a database-derived provider of `stored` locators and re-queries it immediately before each move; matching files and subtrees are skipped. A plan manifest is written before any move and a completed manifest after, recording policy, candidates, moved paths, protected records, and confirmation. Apply and trash purge default to a dry run and require both `dry_run=False` and `confirm=True`; unconfirmed execution is rejected. Only `.trash` content older than the policy is purged, and referenced paths are skipped there too. Retention is explicit and never automatic.
- Database safety. Every SQLite connection enables foreign-key enforcement and a bounded busy timeout, so referential violations fail instead of being silently accepted and short write contention waits instead of failing immediately. Existing rows are not rewritten by these pragmas.
- No provider activation. `POST /satellite/products/{id}/download` returns `503 download_unavailable` unless a transport is explicitly injected. No credentials were added or exposed, and no real request or imagery download occurred during implementation or testing.
- Remaining production prerequisites: a reviewed resumable transport with provider-declared checksums, distributed locking and shared rate limiting for more than one process, scheduled and approved retention, independent storage or verified backups, disk-full and permission monitoring, and a separately authorized raster pipeline.

## Privacy

- Collect the minimum location, contact, evidence, and identity data needed for a defined response purpose.
- Treat precise incident location, reporter identity/contact, responder position, and operational notes as sensitive.
- Separate public summaries from restricted records; generalize or suppress location where publication creates risk.
- The implemented Phase 2 public incident feed and detail endpoints return a dedicated projection that omits reporter identity/linkage, organization, source, description, and stored geometry. Unverified and under-review reports use a generic label and two-decimal-degree coordinates (~1.1 km); corroborated and verified reports use three-decimal-degree coordinates (~110 m). Rejected reports are excluded from the feed and return 404 from public detail while remaining in the organization-scoped review queue.
- This is a precision-reduction boundary, not anonymization. Rounded coordinates remain linkable across repeated reports, and sparse areas can still make a coarse point identifying. Do not treat the public feed as a de-identified dataset or as safe for production personal-data publication.
- Define consent, retention, access, correction, deletion, disclosure, and jurisdictional obligations before production personal-data collection.
- Encrypt transit and storage, minimize production-data access, and do not send reports/media/locations to model training or third-party AI without explicit lawful basis, review, and disclosure.

## Audit logging

- Append audit events for authentication, authorization denial, sensitive reads, incident/verification changes, rescue assignments, alert approvals, delivery attempts, configuration changes, and exports.
- Include actor/service, action, target, organization scope, request ID, time, result, and reason/evidence reference.
- Do not log secrets or unnecessary raw sensitive content. Protect logs from ordinary application mutation and define retention/review.
- Correlate events with request IDs and monitor abuse, provider failures, stale data, and blocked delivery attempts.

## Safe risk communication

- Display whether information is predicted, reported, corroborated, verified, unavailable, or stale.
- A lower assessed risk is not a safety guarantee. Do not claim an area is safe from a score or absence of reports.
- Show provenance, assessment time, freshness, confidence/limitations, and uncertainty language.
- Label weather values as provider model data, never as rain-gauge observations. Rainfall context alone must not be presented as proof of flooding or as determining an official risk level.
- Label satellite catalog records as metadata only. A discovered product is not observed flooding, is not evidence, and does not change incident verification. An AOI is analysis context, not a flood extent. A downloaded or stored product is still only a provider file: it is not a flood extent, not a processed result, and not a safety statement.
- Never invent information when an input fails; surface unavailable data and follow approved operational procedure. A satellite job with no processor must remain `blocked`, not produce a placeholder result.

## Safe alerting

- Use a state machine: draft → pending_approval → approved → queued → sent/failed/cancelled.
- Require evidence references, target scope, authorization, and accountable approval before a real alert queues.
- Mark test, development, and simulation records at creation and preserve that marker through all downstream jobs.
- Enforce a server-side hard block: simulated incidents or alerts may never call real SMS delivery. A UI toggle is insufficient. In M7.4, simulations strictly record `skipped_simulation` attempts without invoking real outbound transports.
- Apply bounded retries (`MAX_DELIVERY_RETRIES = 3`) for failed delivery attempts, with permanent failure codes (`opted_out`, `invalid_recipient`, `number_unreachable_permanent`, `channel_unsupported`) isolated from infinite retry loops.
- Apply contact masking (`mask_contact`) to all recipient phone numbers (e.g., `+14****71`) and push tokens (e.g., `fcm_***56`) across delivery logs and operator-facing responses, eliminating PII leakage.
- Keep providers disabled by default and test only through sandbox recipients/channels. Production sender configuration needs separate operational approval.
- Enforce local encryption for citizen offline report drafts and sync queues via Android Keystore-backed secure storage (`FlutterSecureStorage`).
- Audit drafts, approvals, edits, delivery attempts, failure, cancellation, and escalation decisions.

## Security delivery practices

Pin/review dependencies, test and scan for secrets before merge, code-review authorization/alert/provider changes, threat-model new external data paths, and establish backups, recovery testing, vulnerability response, and incident response before production use.
