# RESQNET AI

RESQNET AI is a proposed disaster-intelligence platform. The initial scope is flood and urban-waterlogging risk assessment, citizen incident reporting, evidence-supported alerts, and rescue-team coordination.

This repository contains **Milestone 8: Production Release Candidate (v1.0.0-rc1)**. The platform features an end-to-end operational disaster management architecture comprising a hardened FastAPI backend and three client surfaces: **Main Web Dashboard** (global disaster intelligence), **Rescue Dashboard** (verifier triage and rescue operations console), and **Citizen Mobile** (Android/iOS Flutter app with Live and Demo product flavors). The platform includes automated database health checks, structured JSON logging with automated PII redaction, WAL-safe database backup tooling, Kubernetes-compliant health probes, production Nginx configurations, and release-ready Android code signing. External feeds (USGS, GDACS, NASA EONET) and heuristic risk scoring (`flood-rules-v0.1`) are explicitly labeled with data provenance and uncertainty. Live carrier SMS, push notifications, and live Copernicus CDSE satellite downloads require authorized operational credentials and remain safely fenced in development and test environments.

## Live Applications

| Surface | Role | Live URL |
| --- | --- | --- |
| Main Web Dashboard | Public situation intelligence & data source health (`apps/main-web`) | [https://resqnet-main-web.vercel.app](https://resqnet-main-web.vercel.app) |
| Rescue Operations Dashboard | Authenticated verifier triage & rescue operations console (`apps/rescue-dashboard`) | [https://resqnet-rescue-dashboard.vercel.app](https://resqnet-rescue-dashboard.vercel.app) |
| Backend API | FastAPI service & OpenAPI/health endpoints (`backend`) | [https://resqnet-api-zei6.onrender.com](https://resqnet-api-zei6.onrender.com) |

## Applications

| Application | Planned technology | Purpose | Current status |
| --- | --- | --- | --- |
| apps/citizen-mobile | Flutter / Dart | Citizen incident reporting: backend-connected Live variant and standalone Demo variant | Android debug APKs built 2026-10-30; see [mobile delivery](docs/citizen-mobile-delivery-2026-10-30.md) |
| apps/main-web | React / TypeScript / Vite | Public situation awareness and incident information | Local demo application |
| apps/rescue-dashboard | React / TypeScript / Vite | Authenticated verifier console and simulated rescue coordination | Local demo application |
| backend | Python / FastAPI | Persistent incidents, verification, task coordination, audit events, and satellite catalog foundation | Local demo application |

## Architecture

The intended architecture is a modular FastAPI monolith backed later by Supabase PostgreSQL with PostGIS. Domain modules own their use cases while sharing a deployment boundary and database. This avoids premature microservices while keeping an extraction path.

Every UI, API, and record keeps three ideas distinct:

- **Predicted risk** is a model/rules-derived estimate with provenance, confidence, and freshness.
- **Observed incident** is a report or observation, not automatic proof.
- **Verification status** is an independent evidence-review state.

A low risk score means only lower assessed risk from available inputs. It is never a guarantee that an area is safe. See [architecture.md](docs/architecture.md), [api-contracts.md](docs/api-contracts.md), and [security.md](docs/security.md).

## Repository layout

    apps/
      citizen-mobile/       Flutter Android app (Live + Demo flavors)
      main-web/             React/Vite public situation map
      rescue-dashboard/     React/Vite verifier and rescue console
    backend/
      app/
        api/                HTTP boundary
        incidents/          Reports, evidence, verification
        risk_engine/        Risk assessments and provenance
        weather/            Read-only provider context adapter
        satellite/          AOI, catalog, acquisition, job, and result foundation
        rescue_coordination/ Teams and operational workflow
        notifications/      Safe alert orchestration
        core/               Cross-cutting utilities
      tests/                Backend tests
    shared/contracts/       Versioned, technology-neutral API/data contracts
    tests/                  Cross-application and contract tests
    docs/                   Architecture, roadmap, security, and API decisions

## Setup status

The local FastAPI backend uses a small persistent SQLite repository seeded with demo flood and urban-waterlogging records. An authenticated Live citizen submission through `POST /api/v1/incidents` is stored as an **operational** record (`is_demo: false`) and starts unverified; seeded fixtures remain explicitly demo and never pass through that route. The SQLite file persists across server restarts until explicitly removed by the developer; it is ignored by Git. Alembic supplies the initial schema migration. PostgreSQL can be configured explicitly but was not connected or tested in this workspace.

Protected actions use persisted local demo accounts and short-lived HMAC-signed bearer tokens. The rescue-dashboard is a role-aware operational client: verifier accounts receive an organization-scoped review queue with audited verification transitions and a combined incident/rescue-task timeline, while rescue-operator accounts coordinate tasks that inherit their incident's operational/demo classification. The public map uses demo incident and risk data and labels all coordination as non-live with no dispatch or notification.

Public incident reads (`GET /api/v1/incidents` and `GET /api/v1/incidents/{id}`) use a dedicated projection rather than the internal record. It omits reporter identity/linkage, organization, source, description, and stored geometry. Unverified and under-review reports show an explicit unverified/under-review state, a generic area label, and two-decimal-degree coordinates (~1.1 km); corroborated and verified reports use three-decimal-degree coordinates (~110 m). Rejected reports are excluded from the public feed and return 404 from public detail, but remain visible in the organization-scoped review queue. This is precision reduction, not anonymization, and does not make the feed production-ready; see [api-contracts.md](docs/api-contracts.md) and [security.md](docs/security.md).

The public map shows an optional weather context card backed by `GET /api/v1/weather/context`. Values come from a server-side Open-Meteo adapter, are labelled as provider model data rather than rain-gauge observations, and include source attribution, units, timestamps, and freshness. Successful responses use a bounded short-TTL coordinate cache; failures are never cached. Weather context is read-only: it never appears inside incident records or synthetic risk polygons, never changes verification, and never triggers an alert or dispatch. If the provider is disabled or fails, the card shows an unavailable state while incident pins and risk polygons remain unchanged. Set `RESQNET_WEATHER_PROVIDER=disabled` for a fully offline demo.

The backend also contains an isolated satellite intelligence foundation under `backend/app/satellite`. Analysts can register organization-scoped AOIs, search the Copernicus Data Space catalog for Sentinel-1 GRD and Sentinel-2 L2A metadata, and pair baseline/event acquisitions into processing jobs. Discovery stores product metadata only. No imagery is downloaded, no raster dependency is installed, and no processing engine exists yet: starting a job returns a `blocked` status with `processor_unavailable` instead of fabricating a result. The Copernicus provider is disabled by default; enabling it requires server-side OAuth2 client credentials that are never returned by the API or written to logs. Without credentials the API fails closed. See [phase-2a-satellite-intelligence-foundation.md](docs/phase-2a-satellite-intelligence-foundation.md).

The API applies per-client sliding-window rate limits (stricter for login, report creation, weather, and satellite discovery), a 1 MiB request-body cap, explicit-origin CORS validation, and a generic structured 500 response with request correlation. These controls are in-process, so a multi-worker or proxied deployment needs a shared limiter and configured client-identity handling before production use.

No paid service, database, live map provider, notification provider, or credential is required. The Open-Meteo free endpoint needs no API key, and any future provider key must remain server-side. Exact setup, run, test, and local URL instructions are in [local-development.md](docs/local-development.md). Copy an application .env.example to a local .env only when configuring its public local API URL; never commit it or put credentials in frontend code.

## Android Mobile Application

The citizen mobile app is built as a Flutter Android project (`apps/citizen-mobile`) with two product flavors:

| Variant | Application ID | Purpose | Network |
| --- | --- | --- | --- |
| **RESQNET Citizen Live** | `com.resqnet.citizen` | Backend-connected incident reporting with citizen authentication | Requires INTERNET permission; configured at build time via `--dart-define=RESQNET_API_BASE_URL` |
| **RESQNET Citizen Demo** | `com.resqnet.citizen.demo` | Standalone simulation for demonstration; no backend required | No INTERNET permission; all submissions are local simulations labeled `SIMULATION — NOT SENT` with `DEMO-…` references |

### Current Build Status

- **Debug APKs only** — Both variants currently exist as debug-signed APKs (`~135–192 MB`) built for local development and testing.
- **No production release** — A signed, release-hardened APK (Play Store / direct distribution ready) has not been produced.
- **No public download link** — Debug APKs are not hosted publicly and are not presented as official downloads. They are available only by building from source locally.

### Building from Source

To build the APKs locally, see the [Build and Installation Guide](docs/citizen-mobile-installation.md). The guide covers:
- Prerequisites (Flutter 3.35.7, JDK 21, Android SDK 36)
- Building both Live and Demo debug variants
- Verifying manifest permissions and application IDs
- Installing on emulator or physical device via `adb`
- Networking configuration (emulator loopback `10.0.2.2`, LAN IP, or `adb reverse`)

### Key Differences

- **Live variant** requires a running backend API. The API base URL is compiled in at build time; there is no runtime configuration. Debug builds allow cleartext HTTP for local development only.
- **Demo variant** has no INTERNET permission in its merged manifest and cannot make network requests. It is fully self-contained for offline demonstrations.
- Both variants can be installed side-by-side on the same device (different application IDs).

### Documentation

- [citizen-mobile-installation.md](docs/citizen-mobile-installation.md) — Build, verify, and install runbook
- [citizen-mobile-delivery-2026-10-30.md](docs/citizen-mobile-delivery-2026-10-30.md) — Architecture, test evidence, manifest verification, limitations, and remaining blockers

> **Note:** The current debug APKs are for development and testing only. A production APK release (release signing, HTTPS enforcement, store distribution) is pending future authorization and is not available at this time.

## Planned phases

1. **Phase 0 — Foundation:** repository, architecture, contracts, security rules, and scaffold.
2. **Phase 1 — Local vertical slice:** local FastAPI health/incident/risk APIs plus offline UI shells and tests.
3. **Phase 2 — Operational workflows:** roles, verification, rescue coordination, and audit trails.
4. **Phase 3 — Controlled integrations:** Supabase/PostGIS plus approved data and notification adapters.
5. **Phase 4 — Evidence-backed intelligence:** evaluated risk models, monitoring, human review, and alert governance.
6. **Milestone 6 — Enterprise Rescue Operations:** unified incident triage, audit log enforcement, two-person rule, and visual QA.
7. **Milestone 7 — Global Disaster Intelligence & Operational Resilience:**
   - **M7.1 Backend Test Stabilization:** Alembic migration lineage and test suite stabilization across Windows environments.
   - **M7.2 Incident Lifecycle Integration:** Citizen-to-rescue operational workflow with immutable audit logging and role separation.
   - **M7.3 GeoAlert & Notification Intelligence:** Geographic targeting, two-person authorization, citizen opt-in filtering, and public alert inboxes.
   - **M7.4 Global Disaster Intelligence & Resilience:** Worldwide bounds with antimeridian/dateline crossing support, resilient provider ingestion with exponential backoff and jitter, bounded GeoAlert retries (`MAX_DELIVERY_RETRIES = 3`), permanent error isolation, and Flutter mobile offline draft/retry queueing.

See [roadmap.md](docs/roadmap.md) for acceptance criteria and milestone reports.

## Decisions and assumptions

- No project blueprint was present in the initial workspace inspection; this foundation derives only from the Phase 0 brief.
- Supabase/PostGIS and named external services are future integrations, not active dependencies.
- Real emergency communications require separate authorization and simulations must never deliver real SMS.
- Production safety claims require evidence, review, and explicitly defined operational ownership.

Read [AGENTS.md](AGENTS.md) before changing the project.
