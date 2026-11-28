# RESQNET AI Architecture

## Scope and status

This is the proposed architecture for the initial flood and urban-waterlogging focus. Phase 2 implements persistent local incident, verification, rescue-task, assignment-history, audit-event, organization, team, and user records through SQLAlchemy. SQLite is the offline mode; Alembic includes a portable initial schema migration for SQLite and PostgreSQL. The Flutter client has source scaffolding only because Flutter is unavailable in this workspace. The optional outbound paths are the read-only weather context adapter, the manually triggered official-source adapters added in Phase 1B (GDACS, NASA EONET, USGS), and the Phase 2A read-only Copernicus catalog discovery adapter. Phase 3 adds bounded satellite-file storage and a retrieval abstraction under `F:\RESQNET-DATA`; it ships no enabled live downloader, performs no real Copernicus download, and still runs no raster processing. There is no automatic or scheduled feed ingestion, no live model, dispatch path, or notification delivery.

Milestone 1 adds a read-only, explainable point risk assessment in `risk_engine`. It combines current provider rainfall, forecast, and eligible public incident evidence under a versioned rule set (`flood-rules-v0.1`), returns per-factor contributions plus input provenance, freshness, confidence, and uncertainty notes, and returns `unknown` when no usable input exists. It is a heuristic, not a machine-learning model or a validated flood model; it is not persisted, does not write incident or audit rows, and does not trigger alerts, dispatch, or notifications.

## Architectural decisions

| Decision | Rationale |
| --- | --- |
| Modular monolith first | One FastAPI deployment reduces operating complexity while retaining domain boundaries. |
| Supabase PostgreSQL with PostGIS later | Relational and geospatial storage fit incidents, areas, teams, and evidence. No connection exists in Phase 0. |
| Contracts before client code | Clients, backend, and tests can converge without framework coupling. |
| External inputs behind adapters | Weather, imagery, AI, messaging, and identity vendors remain optional and replaceable. |
| Human review for alerts | Predictions and reports require evidence and authorization before operational escalation. |

## Proposed component model

    Citizen mobile     Main web        Rescue dashboard
         |                 |                  |
         +-----------------+------------------+
                           HTTPS /api/v1
                                |
                        FastAPI modular monolith
      +-------------+-------------+-------------+-------------+
      | api         | incidents   | risk_engine | rescue_...  |
      | boundary    | reports &   | provenance  | operations  |
      |             | verification| & scoring   |             |
      +-------------+-------------+-------------+-------------+
                      | satellite | notifications | weather |
                      +-----------+---------------+---------+
                                  |
                   PostgreSQL + PostGIS (future)
                                  |
       optional adapter: weather (read-only) | satellite catalog (read-only) | future: imagery processor, FCM, Twilio, AI

Modules deploy together and use in-process domain interfaces, transactions, and an internal event/outbox boundary only when asynchronous work is needed. Modules must not call each other over HTTP inside the monolith. Service extraction later needs an observed scale, ownership, reliability, or security boundary.

## Backend boundaries

| Module | Owns | Must not do |
| --- | --- | --- |
| api | Versioning, authentication boundary, parsing, serialization | Domain decisions or vendor logic |
| incidents | Reports, evidence references, lifecycle, verification | Treat submission as verification |
| ingestion | Registered official provider adapters, payload validation, normalization, upsert/dedupe, refresh-job bookkeeping | Fetch without an explicit trigger, accept arbitrary URLs or configuration, or schedule itself |
| risk_engine | Assessments (static demo polygons and non-persisted point heuristics), inputs, provenance, confidence, freshness | Promise safety or hide missing data |
| weather | Read-only provider context, attribution, units, timestamps, freshness, failure states | Persist provider values as incidents or risk assertions, or trigger any action |
| satellite | Organization-scoped AOIs, read-only Copernicus catalog metadata, candidate baseline/event pairs, processing-job lifecycle, result and flood-extent provenance | Download imagery, run raster processing, fabricate flood extents, verify incidents, or trigger alerts |
| rescue_coordination | Teams, capabilities, assignments, task states | Expose protected responder information |
| notifications | Alert drafts, approval gates, delivery attempts | Send real SMS for simulation/test data |
| core | Settings, observability, shared error/time/ID helpers | Become a domain catch-all |

## Proposed data model

All mutable records have stable IDs, UTC timestamps, actor/source metadata, and audit history. API coordinates are WGS84 longitude/latitude; PostGIS geometry is deferred until database integration.

| Entity | Essential state |
| --- | --- |
| RiskAssessment | area/version, score/category, confidence, freshness, input provenance, method version, disclaimer |
| Incident | category, observed time/location, source, privacy scope, description, evidence, lifecycle |
| SatelliteAoi | organization, server-validated single-ring polygon, bbox/centroid/area, creator |
| SatelliteProduct | provider product ID, collection, mission, acquisition time, footprint, polarisation, orbit, cloud cover, discovery metadata, and separate storage status/locator/size/SHA-256/verification timestamps |
| SatelliteAcquisition | AOI, baseline/event product pair, time gap, metadata-only quality flags |
| SatelliteProcessingJob | algorithm/method version, parameters, status, processor availability, safe error category |
| SatelliteAnalysisResult / FloodExtent | provenance, pixel counts, confidence, quality, limitations, computed extent geometry (future processor only) |
| Verification | unverified, under_review, corroborated, verified, rejected; reviewer, evidence, time |
| Evidence | type, capture/source time, integrity metadata, retention class, access scope |
| RescueTeam / RescueTask | organization, capability, readiness, assignment, operational visibility |
| Alert | audience/area, evidence, status, approver, simulation marker, delivery state |

## Data flow and safety gates

    External source or citizen report
                 |
      validate + record source/provenance
                 |
      Incident (observed, unverified) ----> verification workflow
                 |                                  |
                 v                                  v
      Risk input / RiskAssessment              corroborated evidence
                 |                                  |
                 +----------- human/role-authorized review ----------+
                                                                   |
                                                            Alert draft
                                                                   |
                                           approval + non-simulation + delivery policy
                                                                   |
                                                    future notification adapter

- A prediction may support prioritization; it does not verify an incident.
- A citizen report is an observed claim, not proof.
- Absent data must appear as unavailable or stale, never as low risk.
- Weather context is a separate read-only input. It is not stored in incident records or risk polygons, and provider model values are never labelled as observations.
- Weather provider failure, rate limiting, malformed payloads, or stale data degrade visibly; they cannot block the incident feed or risk layer and cannot become a verification or risk assertion.
- Weather context never triggers alerts, dispatch, or incident-state changes.
- The point risk heuristic is derived state only: it is computed per request from public incident evidence and weather context, is not stored, and never feeds back into verification, incident statistics, alerts, or rescue coordination. Its threshold labels are not safety statements, and missing inputs produce `unknown`, not low risk.
- Satellite catalog metadata is a separate read-only input. A discovered product is not evidence of flooding, does not change incident verification, and is not a risk or safety statement.
- An AOI is analysis context only. It is not a flood extent, exposure estimate, incident, or evidence.
- Observed satellite inundation, official disaster events, forecasts, estimated exposure, and unverified citizen reports remain separate record types and are never merged into a single risk score.
- Phase 2A produces no analysis result or flood extent. A queued processing job with no configured processor becomes `blocked` with `processor_unavailable`; no synthetic result is written.
- Alerts require evidence, an authorized approver, and explicit delivery policy.
- Simulation markers persist downstream and block real SMS delivery server-side.
- Global disaster events from external official feeds (USGS, GDACS, NASA EONET) and operational rescue incidents remain strictly separated in storage, domain models, APIs, and client surfaces. Official disaster events can never automatically verify citizen reports, generate rescue tasks, or dispatch alerts without human-in-the-loop operational verification.

## Global Disaster Intelligence & Antimeridian Crossing (M7.4)

Global disaster intelligence queries support worldwide bounds without being constrained to local metropolitan envelopes (e.g., Bengaluru).
- **Antimeridian / Dateline Crossing:** Geospatial bounding box parsing (`backend/app/core/geo.py:parse_bbox`) natively supports Pacific dateline crossings where `min_longitude > max_longitude` (e.g., `[170.0, -45.0, -120.0, 60.0]`), whilst strictly validating `min_latitude <= max_latitude` and WGS84 coordinates.
- **SQL Execution:** Queries crossing the dateline evaluate longitude using an `OR` condition (`or_(longitude >= min_lon, longitude <= max_lon)`), ensuring events spanning the 180° meridian in the Pacific Basin are accurately selected.
- **Multi-Dimensional Event Filtering:** The events API boundary supports filtering by `hazard`, `severity`, `provider_id`, `country` (case-insensitive location match), and temporal ranges.
- **Provider Ingestion Resilience:** HTTP ingestion incorporates exponential backoff with randomized jitter (`random.uniform(0.8, 1.2)`) and bounded timeouts to avoid thundering-herd problems and handle upstream rate limiting (HTTP 429).

## GeoAlert Bounded Retries & Notification Delivery Lifecycle (M7.4)

- **Lifecycle States:** `draft -> approved -> queued -> processing -> sent / partially_delivered / failed`.
- **Bounded Retries:** The retry endpoint (`POST /api/v1/alerts/{id}/retry`) allows re-attempting failed deliveries up to `MAX_DELIVERY_RETRIES = 3`.
- **Permanent Error Isolation:** Permanent error codes (`opted_out`, `invalid_recipient`, `number_unreachable_permanent`, `channel_unsupported`) are isolated and never retried.
- **Simulation Safety Fencing:** Alerts marked `is_simulation: true` strictly produce `skipped_simulation` records; outbound provider gateways for SMS/Push are fenced at the server boundary.
- **Privacy Masking:** All recipient phone numbers and push tokens are masked on read (`mask_contact`) to prevent PII exposure in operational dashboards.

## Mobile Client Offline Queue & Draft Persistence (M7.4)

- **Draft & Queue States:** Reports transition across `draft`, `pending_sync`, `submitted`, and `failed_sync`.
- **Persistence:** Local drafts and queued reports are persisted securely across app restarts.
- **Automatic Reconnection & Manual Retry:** Queued reports retry automatically upon network restoration or via manual "Sync now".
- **Duplicate Preservation (HTTP 409):** If an identical report was submitted recently, HTTP 409 response with `duplicateIncidentId` is handled gracefully, preserving the existing server reference without error or data loss.
- **Photo Evidence Resilience:** If report submission succeeds but photo upload fails, the report status remains `submitted` while photo status transitions to `failed`, allowing independent photo upload retry.

## Manual refresh boundary (Phase 1C.2 Stage 1)

The website may trigger ingestion only through an explicit operator action. `RefreshService` writes one `refresh_jobs` row, submits one worker task, and runs the requested registered adapters sequentially through the existing `IngestionService`. It adds bookkeeping, not a second ingestion path: hashing, uniqueness constraints, deduplication, validation, provider isolation, and stored events remain Phase 1B behavior.

- No scheduler, polling loop, startup ingestion, webhook, or queue broker. Nothing is fetched until a request arrives.
- The accepted input is an optional list of registered provider IDs. There is no URL, command, module path, or credential input.
- One job at a time, enforced by a nullable unique `active_key` in the database so the guard also holds across processes sharing a database.
- A global post-run cooldown and a per-client trigger rate limit bound repeated load. Both are process-local except for the database single-flight guard.
- Provider failures are recorded per provider and never abort the remaining providers or delete prior data. Job status is derived from provider rows, so an incomplete run is reported as `failed`, not success.
- A restart leaves in-flight work unrecoverable. Startup marks such rows `interrupted`, marks unfinished providers failed, and releases the slot. Jobs are not resumed automatically.
- The job table stores operational metadata only: status, per-provider counters, timestamps, and a sanitized error summary. It stores no payloads, feed URLs, headers, client addresses, or credentials.
- The public web app polls the job, shows per-provider progress and a summary, reloads datasets once on completion, and disables triggers during a run or cooldown. Showcase builds never call the ingestion API and label live refresh unavailable.

This is deliberately a minimal durable design: the job record survives restarts, but execution does not. A production deployment that needs guaranteed completion, multi-worker execution, or scheduled freshness must add an authenticated operational boundary, a durable worker/queue, shared rate limiting, and job retention policy. Those are Stage 2 decisions and were not implemented here.

## Satellite intelligence foundation (Phase 2A)

`backend/app/satellite` is an isolated domain. It has no foreign key to `incidents`, `disaster_events`, rescue tasks, or risk assessments, and its results are not consumed by any existing workflow. The only shared tables it references are `organizations` and `users` for scoping, actor identity, and audit.

The domain owns six additive tables: `satellite_aois`, `satellite_products`, `satellite_acquisitions`, `satellite_processing_jobs`, `satellite_analysis_results`, and `satellite_flood_extents`. They store AOI geometry metadata, catalog metadata, candidate baseline/event pairs, job lifecycle records, and future result provenance. They do not store imagery, pixel data, provider payloads, credentials, or access tokens.

Data flow:

    Analyst (verifier or rescue operator)
        |
        | POST /satellite/aois  (server validates ring, bbox, area)
        v
    SatelliteAoi
        |
        | POST /satellite/discovery  (AOI bbox + bounded window + collections)
        v
    Copernicus catalog adapter  --OAuth2 client credentials-->  Sentinel Hub Catalog
        |
        | metadata only; no download
        v
    SatelliteProduct (upsert by organization/provider/product ID)
        |
        | POST /satellite/acquisitions  (same collection, event after baseline, <= 90 days)
        v
    SatelliteAcquisition (candidate; metadata-only quality flags)
        |
        | POST /satellite/jobs
        v
    SatelliteProcessingJob
        |
        +-- no processor configured --> blocked / processor_unavailable
        |
        +-- future processor --------> running --> succeeded | failed
                                             (result + extent rows only from real pixels)

Isolation rules:

- Discovery is an explicit, authenticated, rate-limited analyst action. There is no scheduler, polling loop, startup fetch, or automatic re-discovery.
- `RESQNET_SATELLITE_PROVIDER` defaults to `disabled`. Enabling `copernicus_cdse` requires server-side OAuth client credentials; the adapter fails closed without them. Tokens are cached in memory only and are never logged, persisted, or returned.
- Discovery is a `POST` with an organization-scoped AOI. The server derives the provider bbox from the AOI; clients cannot submit an arbitrary provider URL, collection, or credential.
- Pairing validates metadata only. It does not assert that either scene is usable, cloud-free, terrain-correct, or flood-bearing.
- The job state machine is `queued -> running|blocked|cancelled`, `running -> succeeded|failed|cancelled`, `blocked -> cancelled`; terminal states are immutable. A job is `succeeded` only if the processor persisted a result row; a processor that returns without a result is marked `failed` with `missing_result`.
- No raster processor, downloader, calibration, speckle filter, terrain correction, thresholding, permanent-water mask, or connected-region filter is implemented in Phase 2A. The proposed pipeline and its limitations are documented in `docs/phase-2a-satellite-intelligence-foundation.md`.

### Multi-provider discovery contract (Phase 2B.2B)

`backend/app/satellite/registry.py` describes every known provider independently from the one explicitly selected adapter. `copernicus_cdse` keeps its OAuth discovery path. `asf` adds public, credential-free Sentinel-1 GRD catalog search through `backend/app/satellite/asf.py`: one bounded `maxResults` request, no page/offset guess, and `possibly_truncated` when the bound is reached. `mpc` is registered as **not implemented** and is never reported as operational. No provider is reported authenticated or download-ready by registration.

`backend/app/satellite/identity.py` defines a deterministic canonical acquisition key over platform, acquisition start/stop, relative orbit, mode, product-type family, and ordered polarisation. Critical fields are platform, start, stop, and product type; a missing critical field yields no key and an incomplete identity. The key is not persisted in Phase 2B.2B and the database schema is unchanged. Provider product IDs remain independent aliases.

ASF discovery is not download authorization. No Earthdata Login, MPC SAS signing, asset transport, or raster processing is implemented.

## Satellite storage infrastructure (Phase 3)

`backend/app/storage` is a reusable, framework-independent storage package. It owns filesystem layout, capacity gates, atomic finalization, checksums, manifests, download concurrency, interrupted-download recovery, and retention. `backend/app/satellite/retrieval.py` is the only domain consumer: it maps a discovered `SatelliteProduct` to a bounded download and records storage metadata on that row. Catalogue metadata and downloaded-file metadata remain separate concerns; the Phase 2 product response and `shared/contracts/satellite_product.v1.json` are unchanged.

Storage root and layout:

    F:\RESQNET-DATA\
        incoming\     bounded staging for .part files and partial metadata
        raw\          verified provider products, raw\<collection>\<year>\<key>.zip
        work\         reserved processing workspace (no processor in Phase 3)
        derived\      future derived rasters or intermediates
        outputs\      future published analysis outputs
        manifests\    one JSON manifest per stored product
        logs\         storage and lifecycle logs
        quarantine\   files whose size or checksum failed verification
        backups\      reserved for operator-managed backups
        .trash\       retention and discarded-partial holding area

Only the storage root carries a restricted, non-inherited ACL; the rest of `F:` is untouched. The service refuses operations whose resolved path escapes the root, rejects unsupported collection names and Windows-reserved components, and never accepts a client-supplied path. The database stores a relative locator and integrity metadata, never absolute paths or file bytes.

Capacity is enforced on every allocation in this order: actual free space on the target volume, application quota, per-product maximum, processing-workspace cap, then the minimum actual free-space reserve. A rejected operation raises a category-specific error; nothing is deleted to make room. `.trash` is excluded from quota accounting so retention cannot both free quota and consume it. Defaults are a 30 GiB logical quota, 10 GiB reserve, 3 GiB per product, 12 GiB workspace cap, and one concurrent download; all are server-side environment settings. Free space and quota are checked again immediately before finalization because both can change while bytes stream; this is a guard, not a cross-process reservation.

A download is not complete until the bytes are written to a temporary file in `incoming`, flushed, SHA-256 verified against the provider-declared (or transport-declared) digest, size-checked, and published into `raw` without replacing an existing file. Publication uses `os.link` so a concurrent writer cannot be overwritten and an existing target yields a duplicate-download conflict; the manifest path may still be replaced atomically. A checksum or size failure quarantines the temporary file and leaves the catalogue row `failed` with `quarantined` evidence; no target file is created. A manifest records provider identity, locator, size, SHA-256, timestamps, and retrieval mode.

Download states are `not_stored`, `queued`, `downloading`, `verifying`, `stored`, `failed`, `interrupted`, `quarantined`, and `cancelled`. A successful request also writes an audit event. While a managed download is active, recovery metadata is written beside its temporary file as `<temp>.part.json` and records the key, expected size and SHA-256, phase (`active` or `finalized`), and, after publication, the final locator and verified digest. The sidecar survives a transport interruption so recovery and retention can find the incomplete file, and survives a crash between finalization and database commit so the file can be adopted without re-downloading. The caller clears it only after the stored state commits. At startup, stale `downloading`/`verifying` rows become `interrupted`, then storage and catalogue state are reconciled: a file whose expected size and checksum can be proven is adopted and verified, a stored row whose file is missing becomes `interrupted`, and a file whose expected digest cannot be proven is quarantined instead of trusted. Reconciliation and missing-file transitions write a system audit event, and a retry is not blocked by an unfinished previous attempt. Orphaned sidecars are reported with `metadata_orphaned` and may be discarded safely. Recovery restarts a download rather than appending byte ranges. Concurrency is enforced in-process by a single-ticket manager, and the server fails closed at startup unless it can take the exclusive OS file lock `<root>\.instance.lock`; one backend process per storage root is supported in Phase 3.

`GET /satellite/storage` reports capacity and readiness without exposing the absolute root. `GET /satellite/products/{id}/storage` reports one product's storage state. `POST /satellite/products/{id}/download` is analyst-only, requires a reason, and returns `503 download_unavailable` unless a transport is explicitly configured; no live transport is shipped in Phase 3. Storage metadata is deliberately absent from the catalogue product contract.

Retention is explicit and database-aware. Its constructor requires a callable that returns the storage locators of every row whose status is `stored`; the retention service re-queries it immediately before each move and skips any matching file or subtree. Expired `incoming`, `raw`, `derived`, `outputs`, and `quarantine` files move to `.trash\retention\<timestamp>\...`; a plan manifest is written before any move and rewritten with the completed result afterward, recording the policy, candidates, moved files, protected records, and whether execution was confirmed. Applying a plan or purging trash defaults to a dry run and requires both `dry_run=False` and `confirm=True`; an unconfirmed request raises `retention_confirmation_required`. Only `.trash` content older than the trash policy is purged, and referenced paths are skipped there too. Retention never runs automatically in Phase 3 and never touches files outside the storage root.

Known boundaries: the storage root and the application share one physical NVMe disk, so a volume failure affects both; the quota is logical, not a partition or physical guarantee; only Sentinel-1 GRD is eligible for retrieval; the transport, manager, and startup recovery are process-local; the instance lock prevents a second backend process from using the same root, but it is not a distributed lock for shared or network storage; and a stored product is not flood evidence, not a processed result, and not a safety statement.

## Client and deployment responsibilities

The citizen app, public web app, and rescue dashboard use one versioned API contract but role-specific visibility. Frontends never contain server credentials. They must surface provenance, confidence, freshness, verification state, and uncertainty without claiming safety. The public web app renders weather context in a separate card with source attribution and freshness; when the provider is unavailable it keeps incident pins and simulated risk polygons visible and marks weather as unavailable.

The dashboard is an authenticated operational client. Public clients must not receive responder locations, private contacts, restricted evidence, or internal operational notes.

Phase 2 uses a SQLAlchemy repository boundary. Offline development uses an explicit SQLite URL and persists data across API restarts. Every SQLite connection enables `PRAGMA foreign_keys=ON` and a 5,000 ms `PRAGMA busy_timeout`, so referential integrity is enforced and short write contention waits instead of failing immediately. A production environment must declare its PostgreSQL database URL and token secret; it does not fall back to SQLite or in-memory storage. Alembic controls schema revisions. Records store WGS84 latitude/longitude and a WKT handoff value; portable bounding-box queries work offline, while a future PostGIS geometry/index migration can replace the WKT handoff without changing public coordinates. Its web clients use local API URLs supplied through public build-time environment variables, and its citizen-mobile source uses a Dart compile-time setting. The weather adapter performs read-only outbound calls behind server-side configuration, bounded by a short-TTL coordinate cache, and can be disabled without changing clients. Phase 2A adds a disabled-by-default, read-only satellite catalog adapter and organization-scoped AOI/job metadata; it downloads no imagery and runs no raster processor. Phase 3 adds a server-configured storage root with volume-aware capacity checks, checksum-verified atomic writes, catalogue/file reconciliation, database-aware retention, and an exclusive per-root process lock, plus an additive product-storage migration; it still enables no real provider download and no raster processor. A per-client sliding-window limiter and request-size cap protect the public boundary; both are in-process and must move to shared infrastructure before horizontal scaling. Additional external adapters are enabled only after ownership, rate limits, failure behavior, retention, storage, and sandbox plans are documented.

## Phase 2 authentication and operational boundaries

Phase 2 provides a local credential interface: persisted users have scrypt password hashes, successful sign-in produces a short-lived HMAC-signed bearer token, and the API resolves the user, role, and organization from that token and the database. No endpoint accepts a requester-controlled user ID, role, or organization ID. The local seeded accounts are development fixtures, not production identities.

Citizens may create reports for their own organization. Verifiers may transition incident verification state and review incident audit entries only in their organization. The authenticated verifier console uses an organization-scoped review queue rather than the public incident feed, and its read-only timeline combines incident audit events with related rescue-task assignment and status events for those two operational roles. Rescue operators can see only their organization’s teams, tasks, task audit entries, and assignments, and can only create tasks for incidents in that organization. Assignment history and audit events persist. The public incident feed and detail routes use a dedicated server-side projection: reporter identity/linkage, organization, source, description, and stored geometry are withheld; unreviewed reports use a generic label and coarse coordinates; reviewed reports use approximate coordinates; rejected reports are hidden. This remains demo information, not an operational data-sharing or de-identification design for production.

## Open decisions

- Service-area geography and boundary datasets.
- Incident/severity taxonomy and verification service levels.
- Identity provider, roles, and agency onboarding.
- Jurisdictional privacy, retention, and disclosure requirements.
- Alert authority, multilingual accessibility, fallback channels, and approval quorum.
- Objective evaluation criteria before risk models are operational.
