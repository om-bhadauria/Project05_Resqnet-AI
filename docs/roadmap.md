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

## Phase 3 — Controlled data and delivery integrations

**Goal:** enable approved external inputs and notification channels behind explicit adapters.

**Proposed deliverables:** Supabase PostgreSQL/PostGIS migration; additional weather providers and satellite adapters with provenance/freshness/failure states; sandboxed push/SMS interfaces; monitoring for source freshness and worker status.

**Acceptance criteria:**

- Every external datum identifies source, retrieval time, and status; stale/unavailable data cannot become a low-risk assertion.
- Credentials stay server-side in deployment secret storage.
- Test/simulation traffic is isolated from production recipients and real SMS routes.
- Integration failures degrade visibly and safely without invented data.

### Milestone 1 — Satellite storage infrastructure (implemented, no live downloader)

**Status:** `backend/app/storage` and the satellite retrieval boundary are implemented with an approved root at `F:\RESQNET-DATA`, a 30 GiB logical quota, a 10 GiB free-space reserve, a 3 GiB per-product cap, a 12 GiB workspace cap, and one concurrent download. Every allocation checks actual volume free space, quota, product size, workspace, and reserve in that order; no operation silently deletes files. Writes stage in `incoming`, verify SHA-256 and size, and atomically finalize with `os.replace`; failures quarantine evidence and never create a target. Manifests, a bounded lifecycle, startup interruption recovery, safe partial-file discard, and dry-run-capable retention are included. `satellite_products` gains additive storage metadata via migration `20261101_0006`; the Phase 2 catalogue contract is unchanged. Tests cover capacity gates, atomicity, checksums, quarantine, path escape, concurrency, recovery, retention, API authorization, and migration preservation. No live Copernicus transport, real imagery download, or raster processor is enabled, and `POST /download` returns `503 download_unavailable` without an injected transport.

**Remaining before production use:** a reviewed, resumable transport with provider-declared checksums; shared cross-process locking; retention scheduling and operator approval; independent storage hardware or backup; and a separately authorized raster pipeline.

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

**Limitations and gates before Phase 4 claims:**

- Weights, saturation values, thresholds, and the one-verified-report incident reference are hand-chosen for a first testable milestone. No accuracy, calibration, precision, or operational validity has been measured.
- The heuristic is not machine learning and must not be described as a validated or production flood model.
- Distances use privacy-reduced public coordinates; evidence eligibility inherits that rounding.
- Weather inputs are model data, not rain-gauge observations, and may not represent street-level conditions.
- Lower or unknown risk is not a safety guarantee. Phase 4 evaluation, validation reporting, drift monitoring, and operational approval remain required before any production-risk or alerting claim.

## Operational release gate

Operational release requires a threat model, privacy review, incident-response plan, on-call ownership, accessibility review, data-quality monitoring, jurisdictional approval, and documented emergency authority. Completing a software phase is not authorization to issue public-safety guidance or emergency messages.
