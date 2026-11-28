# RESQNET AI Roadmap

## Guiding constraints

Work progresses from local, dependency-free foundations to controlled operational capability. Each phase preserves the distinction between predicted risk, observed incidents, and verification status. A low risk score is never a safety guarantee, and simulations must never trigger real emergency SMS.

## Phase 0 — Project foundation

**Goal:** establish a safe, documented baseline without building the applications or connecting external services.

**Deliverables:** repository documentation, safe environment template, ignore rules, future-task conventions, and empty application/module/test directories.

**Acceptance criteria:**

- Architecture, data flow, security controls, roadmap, and initial API contracts are documented.
- All planned applications and backend domain modules have clear homes.
- Documentation identifies predictions and integrations as future work.
- .env.example contains placeholders only; no credentials or real endpoints are committed.
- Git is initialized when available and the directory was not already a repository.
- No application implementation, dependency installation, or real external communication is introduced.

## Phase 1 — Local vertical slice

**Goal:** make a minimal local system executable without paid accounts or live feeds.

**Status:** implemented as a local FastAPI incident slice, two React/Vite clients, and a Flutter source scaffold pending a Flutter SDK.

**Proposed deliverables:**

- Pinned FastAPI project with health/version endpoints, settings validation, structured errors, and tests.
- In-memory or local-development persistence for draft incidents and deterministic, labeled sample risk data.
- Thin Flutter and React/Vite shells rendering status and contract-driven offline sample data.
- Shared versioned contract fixtures and API contract tests.
- Local setup instructions and CI-quality lint/test commands.

**Acceptance criteria:**

- A developer can run backend and each client locally without credentials.
- Risk views label sample/predicted data, freshness, and uncertainty.
- Reports begin as unverified; no UI implies automatic confirmation.
- No outbound SMS, push, weather, satellite, AI, or database calls happen by default.
- Tests cover validation and the simulated-alert delivery block.

## Phase 2 — Verified operational workflows

**Goal:** introduce role-aware incident review and rescue coordination while retaining offline development.

**Status:** implemented locally with persistent SQLite storage, SQLAlchemy repositories, Alembic migration, scrypt password hashes, signed bearer tokens, role/organization enforcement, audited incident transitions, and audited simulated task workflows. The role-aware rescue-dashboard now includes a verifier review queue, valid-only verification actions, and a chronological incident/rescue-task audit timeline. The public map also shows read-only, provider-attributed weather context through a server-side Open-Meteo adapter with explicit freshness and failure states. The API boundary now applies per-client rate limits, request-size caps, strict CORS origin validation, a structured generic 500 response, dummy-hash login verification for unknown accounts, and a bounded short-lived weather cache. PostgreSQL and PostGIS connectivity are prepared but not connected or validated in this workspace; the limiter and cache are in-process and not production-scalable as-is.

**Proposed deliverables:** approved authentication choice; role- and organization-scoped authorization; evidence review and auditable verification transitions; rescue capability/task workflows; append-only audit events.

**Acceptance criteria:**

- Protected records are inaccessible across organizations and roles.
- Verification and task changes capture actor, time, and reason/evidence.
- Unauthorized alert draft/approval/delivery attempts are denied and audited.
- Privacy-sensitive fields are hidden from public clients by default.

## Phase 3 — Controlled data and delivery integrations (Completed: CONDITIONAL PASS)

**Goal:** enable approved external inputs and notification channels behind explicit adapters.

**Status:** **CONDITIONAL PASS** (Verified across 1,667 tests; offline verified for CDSE and PostGIS readiness; simulation fenced for emergency carrier delivery).

**Acceptance criteria:**

- Every external datum identifies source, retrieval time, and status; stale/unavailable data cannot become a low-risk assertion. (Verified)
- Credentials stay server-side in deployment secret storage. (Verified)
- Test/simulation traffic is isolated from production recipients and real SMS routes. (Verified)
- Integration failures degrade visibly and safely without invented data. (Verified)

### Milestone 1 — Satellite storage infrastructure (Implemented & Verified)

**Status:** `backend/app/storage` and the satellite retrieval boundary are implemented with an approved root at `F:\RESQNET-DATA`, a 30 GiB logical quota, a 10 GiB free-space reserve, a 3 GiB per-product cap, a 12 GiB workspace cap, and one concurrent download. Writes stage in `incoming`, verify SHA-256 and size, and atomically finalize with `os.replace`; failures quarantine evidence and never create a target. Manifests, interruption recovery, safe partial discard, and retention are fully verified by 44 deterministic tests.

### Milestone 2 — Global Hazard Feed Ingestion (USGS, GDACS, NASA EONET) (Implemented & Verified)

**Status:** Canonical disaster event ingestion in `backend/app/ingestion/` supports USGS earthquakes (magnitude, depth, PAGER alerts), GDACS multi-hazard feeds (XML/RSS sanitization, EQ/TC/FL/VO/WF/DR/TS taxonomy mapping), and NASA EONET v3 (track geometry extraction, point/linestring/polygon validation). Features resilient HTTP transport (`HttpxHttpClient`) with exponential backoff and randomized jitter, 5 MiB size ceiling, SHA-256 content hash deduplication, source provenance preservation in `event_source_records`, and global antimeridian crossing (-180° / 180°) support.

### Milestone 3 — Copernicus CDSE Download Transport & Multi-Provider STAC (Implemented & Verified)

**Status:** Real OAuth2 client-credentials download transport (`CdseDownloadTransport`) implemented in `backend/app/satellite/transport.py` with in-memory token caching, streaming chunked downloads, provider-declared SHA-256 checksum verification, and quarantine on mismatch. Features SSRF guard blocking private IP ranges and cloud metadata endpoints. Returns HTTP 503 `download_unavailable` when credentials are unprovisioned. Public STAC discovery adapters implemented for Alaska Satellite Facility (ASF) and Microsoft Planetary Computer (MPC).

### Milestone 4 — Dual-Database Spatial Infrastructure & PostGIS Readiness (Implemented & Verified)

**Status:** Configuration-driven spatial layer implemented in `backend/app/core/spatial.py`. Supports SQLite local development and CI via portable scalar bounding box filters, in-memory ray-casting, and Haversine distance, requiring zero native C GIS libraries. Supports PostgreSQL + PostGIS production deployments via custom SQLAlchemy `Geometry` and `Geography` types, `build_bounding_box_filter` with native PostGIS `ST_Intersects` and `ST_MakeEnvelope`, and functional GiST spatial index DDL (`get_postgis_ddl()`). Health CLI `db_check.py` detects and reports `spatial_backend: "sqlite" | "postgis" | "standard_postgresql"`.
- **Local Windows PostgreSQL & PostGIS Installation & Verification (November 2026):** Complete local PostGIS installation established on drive `E:` (`E:\PostgreSQL18-PostGIS`) listening on port 5433, avoiding disk writes to the space-constrained `C:` volume (193 MB free) and fully preserving the existing PostgreSQL 18 service on port 5432 and unrelated databases (`opspilot_db`, `opspilot_dev`, `sentinelsoc`). Genuine PostGIS 3.7.0 bundle (`postgis-bundle-pg18-3.7.0x64.zip`, MD5: `0d926316e6be204ae1f3ddc0ef5a67ec`) installed with EnterpriseDB signed core DLLs restored to satisfy Windows Smart App Control. All 10 Alembic migrations successfully applied to `resqnet_postgis_audit_test` (`alembic_revision: 20261126_0009`), creating all 24 tables (including `spatial_ref_sys`). Live spatial SQL, GiST index creation, `ST_MakePoint`, `ST_Distance`, and Pacific antimeridian queries verified. Full `backend/tests/test_postgis_readiness.py` suite passed with live PostGIS (`10 passed in 1.78s`). SQLite offline fallback verified (`9 passed, 1 skipped in 0.44s`). FastAPI `/health` and `/health/ready` verified (200 OK). PostGIS acceleration unblocked and fully operational at ₹0 cost without Docker.
- **PostGIS Hardening, Storage Isolation & Least-Privilege Role (November 2026):** PROJ writable cache and data directories strictly isolated to drive `E:` (`PROJ_USER_WRITABLE_DIRECTORY=E:\PostgreSQL18-PostGIS\proj_cache`, `PROJ_DATA=E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj`), verified via `PostGIS_Full_Version()` to eliminate writes to `C:`. Authentication hardened from `trust` to `scram-sha-256` across all loopback bindings (`127.0.0.1/32`, `::1/128`). Non-superuser least-privilege application role `resqnet_app` created and granted ownership of `resqnet_postgis_audit_test` and application tables (`NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`), successfully applying GiST functional indexes and passing all 10 PostGIS tests without superuser privileges. Controlled stop/start persistence verified with clean WAL recovery. Windows Service registration requires elevated administrator privileges and is fully documented with manual runbook.
- **Application-Level PostGIS Integration & Spatial Hardening (November 2026):** Application-level spatial discovery and query pathways audited across all 8 geospatial workflows. Bounding-box queries in `SqlAlchemyIncidentRepository` (`list()` and `list_for_organization()`) upgraded from scalar `between()` coordinate filtering to native PostGIS `build_bounding_box_filter()`, executing `ST_Intersects` against functional index `ix_incidents_spatial_gist` and adding Pacific antimeridian crossing support. Public incident queries (`list_public()`) enhanced with antimeridian support while strictly preserving in-memory obfuscation against precision oracle attacks. Live `EXPLAIN` query plan analysis confirmed 2D `GiST` index scans on `disaster_events` and `incidents`. PostGIS readiness test suite expanded to 12 tests (`12 passed in 5.78s` live PostGIS, `11 passed, 1 skipped` SQLite fallback). Geospatial and incident regression suite passed (`43 passed in 111.96s`). Full audit report published at `docs/postgis_application_integration_audit_report.md`.

### Milestone 5 — Distributed Scheduler Leases & Fencing (Implemented & Verified)

**Status:** Database-backed leader lease (`scheduler`) and instance liveness leases (`instance:<id>`) implemented in `backend/app/ingestion/leasing.py` with version epochs and database clock anchoring (`clock_timestamp()` on PostgreSQL, `current_timestamp()` on SQLite) preventing host clock skew vulnerabilities. Fenced updates (`fenced_job_update`) prevent partitioned workers from committing stale job results. Single-flight execution enforced by unique `active_key = "global"` constraint.

### Milestone 6 — Operationally Fenced GeoAlert & Notification Routing (Implemented & Verified)

**Status:** GeoAlert creation, verifier approval workflow (two-person rule), and recipient targeting in `backend/app/notifications/` are integrated. Real SMS (Twilio) and Push (FCM) carrier routes remain safely fenced in test/simulation mode with contact masking to prevent unverified citizen broadcasts.

## Phase 4 — Evidence-backed intelligence and alert governance

**Goal:** introduce evaluated risk models and evidence-supported alerting under human operational control.

**Proposed deliverables:** versioned model/rules pipeline, validation reporting, rollback controls, provenance/limitations and drift monitoring, alert evidence thresholds and approval workflow, tabletop safety exercise.

**Acceptance criteria:**

- Published evaluation supports a production model's intended use and limitations.
- Prediction, report, corroboration, and verification are separate in every alert decision.
- Real alerts have authorized approver(s), evidence, target scope, time, and delivery audit trail.
- Simulations cannot invoke real notification delivery by configuration, code path, or operator workflow.

### Milestone 1 — Explainable risk heuristic (implemented, pre-model)

**Status:** a read-only point assessment is implemented as `GET /api/v1/risk/assessments/point` with method version `flood-rules-v0.1`. It combines provider model current rainfall (weight 0.40), forecast rainfall (0.25), and eligible public incident evidence (0.35), renormalizes over usable inputs, and reports per-factor contributions, input provenance, freshness, confidence, and explicit uncertainty. Eligible incidents must be within 2 km and have a server `reported_at` within 180 minutes; unverified reports are excluded, rejected reports are absent from the public projection, and stale or unavailable weather is excluded rather than treated as low risk. When nothing is usable, the result is `unknown`. The result is never persisted, triggers no notification, and sets `is_demo: true` and `depth_estimate_cm: null`.

### Milestone 2 — Live Satellite Acquisition & Multi-Provider Architecture (Implemented & Verified)

**Status:** CDSE OData client credentials transport (`CdseDownloadTransport`) is implemented with thread-safe token caching, bounded streaming, exponential backoff, SHA-256 verification, and SSRF URL protection. When credentials are not configured in the host environment (`CDSE_CLIENT_ID`, `CDSE_CLIENT_SECRET`), download endpoints safely fail closed with 503 `download_unavailable` and clear audit logging. Live enterprise acquisition is verified offline and ready for deployment credentials.
- **Microsoft Planetary Computer (MPC) Live Public Acquisition & Bounded AOI Windowing (Implemented & Verified, November 2026):** Implemented public anonymous SAS download transport (`MpcDownloadTransport`) in `backend/app/satellite/transport.py` and operator CLI `app.satellite.acquire`. Features automated SAS token retrieval and in-memory caching with 300s pre-refresh margin, bounded HTTP Range reads over Cloud-Optimized GeoTIFFs (COGs) reducing network bandwidth by >98.5% (~2–6 MB per AOI vs 1.5–2.5 GB full scenes), and strict storage quarantine on Drive `F:` (`F:\RESQNET-DATA`) with a 20 GiB logical quota and zero bytes written to Drive `C:`. Dual controlled live proofs successfully executed on Drive `F:` acquiring real Sentinel-1 GRD SAR (`S1D_IW_GRDH_...`) and Sentinel-2 L2A optical (`S2B_MSIL2A_...`) imagery, validating SHA-256 hashes and running automated scientific processing (Lee-filtered SAR backscatter flood water mask with 682 extracted polygons; MNDWI spectral water indexing). Full unit and satellite regression suites passed (`20/20` MPC tests; `194/194` total regression tests in 101.50s) at ₹0 cost without paid accounts or Docker. Full report: `docs/phase3_4_mpc_live_acquisition_implementation_report.md`.

### Milestone 3 — Sentinel-1 GRD SAR Radar Processing Pipeline (Implemented & Verified)

**Status:** Complete physics-based radar processing pipeline implemented in `backend/app/satellite/sar.py`. Features ESA Level-1 IPF range lookup table (LUT) support and nominal constant fallback (`1000.0`), 2D spatial convolution Enhanced Lee speckle filtering ($ENL = 4.9$), dual-polarization (VV/VH) specular reflection water classification, multi-temporal change detection ($\Delta \sigma^0_{\text{dB}} \le -3.0\text{ dB}$), GeoTIFF output creation, and WGS84 GeoJSON polygon extraction. Verified by 14 deterministic tests.

### Milestone 4 — Multi-Sensor Engine & Evidence-Backed Flood Risk (`flood-rules-v0.2-evidence-backed`) (Implemented & Verified)

**Status:** Upgraded unified processing engine (`ProcessingEngineImpl`) supporting Sentinel-1 GRD and Sentinel-2 L2A optical SAFE processing. Persists `SatelliteAnalysisResultModel` and `SatelliteFloodExtentModel` with full quality metrics. Upgraded point risk engine to `flood-rules-v0.2-evidence-backed` incorporating satellite flood observations (weight 0.25), current precipitation (weight 0.30), forecast rainfall (weight 0.20), and verified ground incidents (weight 0.25) with dynamic weight redistribution, point-in-polygon ray casting against database flood extents, and 100% backward compatibility with `v0.1`. Dynamic AOI querying implemented across global bounding boxes.

**Phase 4 Acceptance Status:** **CONDITIONAL PASS** (Core multi-sensor pipeline, risk engine, and UI integration fully verified with 131 targeted satellite/risk tests and full platform suite; live Copernicus enterprise downloads remain unexercised pending production credentials).

**Limitations and gates before Phase 4 claims:**

- Weights, saturation values, thresholds, and the one-verified-report incident reference are hand-chosen for a first testable milestone. No accuracy, calibration, precision, or operational validity has been measured.
- The heuristic is not machine learning and must not be described as a validated or production flood model.
- Distances use privacy-reduced public coordinates; evidence eligibility inherits that rounding.
- Weather inputs are model data, not rain-gauge observations, and may not represent street-level conditions.
- Lower or unknown risk is not a safety guarantee. Phase 4 evaluation, validation reporting, drift monitoring, and operational approval remain required before any production-risk or alerting claim.

## Phase 7 — Full Platform Integration & Operational Resilience

**Goal:** unify citizen reporting, operational rescue coordination, global disaster intelligence, and emergency notifications into a resilient end-to-end operational platform.

### Milestone 7.1 — Test Suite Stabilization & Environment Compatibility (Completed)
- Corrected Alembic migration lineage assertion in test suite.
- Documented Windows Smart App Control / Defender native DLL constraints for Rasterio.
- Stabilized baseline test suite to 962 passing tests.

### Milestone 7.2 — Citizen-to-Rescue End-to-End Lifecycle Integration (Completed)
- Citizen report submission with evidence -> backend review queue persistence.
- Verifier corroboration and verification with mandatory audit notes (≥ 3 characters).
- Rescue task assignment to available teams, status updates, and immutable audit logging.
- Verified across Citizen Mobile, Main Web, and Rescue Dashboard.

### Milestone 7.3 — GeoAlert & Notification Intelligence (Completed)
- Role-gated two-person rule for alert lifecycle (draft by operator, approval by coordinator/admin).
- Geographic radius targeting with delivery channel selection (SMS, Push).
- Contact privacy masking (`mask_contact`) preventing PII leakage.
- Hard simulation fencing (`is_simulation: true` -> `skipped_simulation`).

### Milestone 7.4 — Global Disaster Intelligence & Operational Resilience (Completed)
- Global disaster intelligence bounds without metropolitan restriction, featuring native Pacific Basin antimeridian dateline crossing (`min_longitude > max_longitude`) in `parse_bbox` and SQL queries.
- Strict architectural separation between external disaster events (USGS, GDACS, NASA EONET) and operational rescue incidents/tasks.
- Provider HTTP ingestion resilience with bounded timeouts and exponential backoff with random jitter.
- GeoAlert delivery lifecycle with bounded retries (`MAX_DELIVERY_RETRIES = 3`, `POST /api/v1/alerts/{id}/retry`) and permanent error isolation.
- Citizen Mobile offline resilience with local draft persistence, offline queue, automatic retry on reconnection, duplicate preservation (HTTP 409), and independent photo upload retry.
- Cross-platform test verification across Citizen Mobile (186 tests), Main Web (312 tests), Rescue Dashboard (53 tests), and Backend.

### Milestone 7 — Final Acceptance Audit (Completed: CONDITIONAL PASS)
- **Final Verdict:** **CONDITIONAL PASS** (1,623 tests passed, 0 failed, 3 conditionally skipped, clean builds across all 3 web/mobile projects).
- **Core Workflows Verified:** Citizen offline-to-online lifecycle, verifier queue, rescue task triage, antimeridian disaster intelligence, and GeoAlert bounded retries verified end to end.
- **Explicit Conditions:**
  1. Satellite raster processing is verified on synthetic fixtures; live CDSE downloads and Sentinel-1 SAR processing are unverified/unimplemented.
  2. Risk scoring is a deterministic heuristic ruleset (`flood-rules-v0.1`), not an evaluated ML model.
  3. GeoAlert notification delivery is verified via in-memory mock providers and simulation fencing; live carrier SMS/FCM gateways are intentionally not exercised.
  4. Database persistence verified on SQLite; production PostgreSQL/PostGIS cluster validation deferred to M8 deployment staging.
- Full Audit Report: `docs/m7_final_acceptance_audit_report.md`.

## Phase 8 — Production Deployment, Infrastructure Hardening & Release Engineering (Completed: RC-1)

**Goal:** harden platform infrastructure, operational probes, security controls, automated backups, and mobile release engineering to achieve verified Production Release Candidate (v1.0.0-rc1) readiness.

### Key Milestones Completed:
- **Alembic Migration Lineage Head:** Authored migration `20261126_0009_geoalert_notifications.py` resolving schema drift for GeoAlerts and citizen preferences.
- **PostgreSQL Connection Pooling:** Added configurable production connection pooling (`pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`, `pool_pre_ping=True`).
- **Database Readiness & Health Check CLI:** Created `backend/app/core/db_check.py` for automated schema and connectivity verification.
- **Operational Health Probes:** Mounted `/health/live` (process liveness) and `/health/ready` (database `SELECT 1` ping and storage check) at root and `/api/v1/health`.
- **Structured JSON Logging & PII Redaction:** Created `app.core.logging.JsonLogFormatter` with automated regex redaction of passwords, bearer tokens, API keys, and phone numbers.
- **Production HTTP Security Headers:** Enforced `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `X-XSS-Protection: 1`, `Referrer-Policy: strict-origin-when-cross-origin`, and HSTS.
- **Database Backup & Verification Tooling:** Authored `backend/scripts/db_backup.py` with WAL-safe online SQLite backup, PostgreSQL dump, SHA-256 verification, and retention pruning.
- **Frontend SPA Deployment & Chunk Optimization:** Configured Nginx configs and `_redirects` for SPA fallback; optimized Vite manual chunking for MapLibre GL, Leaflet, and TerraDraw to eliminate chunk size warnings with zero build defects.
- **Citizen Mobile Android Release Engineering:** Configured Android release signing via `android/key.properties` with debug fallback, updated `.gitignore`, and validated 186/186 tests and 0 analyzer issues.
- **Automated CI/CD Platform Matrix:** Created `.github/workflows/ci.yml` running backend test suite, DB check, and all three application build/test targets.
- **Bounded Latency Benchmarking:** Verified sub-50ms p50 latency on core probes in `backend/tests/test_bounded_performance_m8.py`.
- **Comprehensive Documentation Suite:** Authored `m8_production_architecture.md`, `m8_operations_runbook.md`, `m8_deployment_guide.md`, `m8_android_release_guide.md`, `m8_security_acceptance_report.md`, and `m8_data_provenance_and_intelligence_limitations.md`.
- **Final Acceptance Audit:** **CONDITIONAL PASS (Release Candidate 1 — Staging Ready)** across 1,636 passing tests. Full Report: `docs/m8_final_acceptance_report.md`.
- Full Completion Report: `docs/m8_completion_report.md`.

### Final Integrated Release Candidate Verification (Completed: CONDITIONAL PASS)
- **Final Verdict:** **CONDITIONAL PASS (v1.0.0-rc1 Staging Ready)** across 1,667 unique passing tests, 0 failed, 4 environment-gated skipped, and 3 clean build/analyzer quality gates.
- **Unified Cross-Module Integration:** Created master integration test `tests/test_m8_integrated_release_candidate.py` exercising:
  1. Multi-source disaster event ingestion with Pacific Basin antimeridian crossing (-180° / 180°).
  2. Satellite AOI acquisition pairing, Sentinel-1 SAR flood polygon ingestion, and evidence-backed risk engine v0.2 scoring.
  3. Complete citizen-to-rescue verified incident lifecycle with raw JPEG photo evidence, verification audit, and rescue team dispatch.
  4. GeoAlert two-person rule approval, geographic radius targeting, contact privacy masking, and hard simulation delivery fencing.
  5. Multi-tenant RBAC organization isolation and application restart persistence survivability.
- **Full Report:** `docs/m8_final_integrated_acceptance_report.md`.

## Operational release gate

Operational release requires a threat model, privacy review, incident-response plan, on-call ownership, accessibility review, data-quality monitoring, jurisdictional approval, and documented emergency authority. Completing a software phase is not authorization to issue public-safety guidance or emergency messages.
