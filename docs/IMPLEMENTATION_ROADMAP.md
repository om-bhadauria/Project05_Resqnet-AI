# RESQNET-AI — Implementation Roadmap

**Date:** 2026-11-06  
**Status:** Planning only. Phase 1.2 documentation corrections applied. No implementation, dependency, migration, environment, or deployment change was made.  
**Scope:** Main Website, Rescue Dashboard, Citizen Flutter App, FastAPI Backend.

---

## 1. Planning rules

1. **No completion percentages.** Progress is expressed as verified capability, partial capability, or blocked capability.
2. **Dependency order is mandatory.** A phase starts only when its prerequisites are met and its exit evidence exists.
3. **Data honesty.** Demo incidents, provider catalogue records, satellite metadata, and downloaded imagery are different classes and must never be conflated.
4. **Fail closed.** Missing credentials, storage, or processing must produce an explicit unavailable state, not a fabricated success.
5. **One canonical map.** Do not deepen the legacy/duplicate map paths while the canonical path is being stabilized.
6. **Security before exposure.** No public deployment of sensitive operations without roles, CORS, secrets, and audit verified.
7. **Mobile stays mobile-first.** The Flutter app does not inherit the desktop dashboard layout.
8. **Deployment hold.** No Render/Vercel provisioning, database migration, DNS change, secret creation, or public exposure without separate written authorization. Deployment is a blocked phase, not a default next step.

### 1.1 Phase status

| Phase | Name | State |
|---|---|---|
| Phase 1 | Stabilization and design foundation | Complete |
| Phase 1.1 | Documentation consistency review | Complete |
| Phase 1.2 | Critical documentation corrections | Complete (this document) |
| Phase 2 | Validation baseline and CI | Next |
| Deployment Phase | Production baseline deployment | Blocked; requires separate written authorization |
| Phase 3 | Canonical map extraction and rescue migration | Requires Phase 2 and an approved workspace/package strategy |
| Phase 4 | Satellite vertical slice | Gated sub-phases 4A–4D |
| Phase 5 | 3D data foundation | Requires Phase 3 and licensed data |
| Phase 6 | Field communications and offline resilience | Requires policy, mobile architecture, and hardware decisions |
| Phase 7 | Hardening and scale | Continuous, with a dedicated pass before release |

Deployment is deliberately unnumbered so it cannot be mistaken for the next implementation step. It is a separate, blocked authorization gate.

---

## 2. Capability and dependency ledger

### 2.1 Core platform

| Capability | State | Verified evidence | Dependency / blocker |
|---|---|---|---|
| FastAPI modular monolith | Existing, verified | 55 routes across 11 modules; 19 tables; migration 0007 | Production PostgreSQL and a separately authorized deployment. |
| Authentication | Existing, verified | scrypt hashing, HMAC tokens, expiry, role guards | Token revocation/MFA are future hardening. |
| Organization scoping | Existing, verified | Repository queries and route guards | Production account provisioning. |
| Public incident projection | Existing, verified | Precision reduction; withheld description/reporter/source | None. |
| Citizen incident submission | Existing, verified | Routes, mobile flow, tests | Production API URL and operator process. |
| Evidence upload/retrieval | Existing, verified in code/tests; no runtime rows | Evidence model, SHA-256, private locators | Production storage, malware scanning, retention policy. |
| Verifier workflow | Existing, verified | Review queue, transitions, timeline, audit | Production roles and accounts. |
| Rescue coordination | Existing, verified with demo data | 7 guarded routes; 3 demo teams/tasks | Real organizational data; dispatch explicitly absent. |
| Cross-app contract tests | Absent | `tests/` contains only `.gitkeep` | Test harness and ownership. |
| CI | Absent | No `.github` or GitLab CI | Repository policy and runner selection. |

### 2.2 Data and intelligence

| Capability | State | Verified evidence | Dependency / blocker |
|---|---|---|---|
| GDACS/EONET/USGS ingestion | Existing, verified by DB records | 920 event records (546 USGS, 204 EONET, 170 GDACS), all unverified | Freshness monitoring, production refresh schedule. |
| Live feed freshness | Partial/unverified | Refresh jobs exist; current live call not re-verified | Network policy and production monitoring. |
| Weather context | Existing code, live unverified | Open-Meteo adapter, cache, stale threshold, limitations | Production network policy and live verification. |
| Point risk heuristic | Partial | `flood-rules-v0.1`; weights 0.40/0.25/0.35; 2 km / 180 min | Calibration/validation data; hydrology review. |
| Synthetic risk polygons | Demo only | Four `DEMO_RISK_POLYGONS` | Authoritative flood extent data. |
| Satellite discovery | Partial | CDSE/ASF/MPC registry and adapters; readiness `configured_not_verified` | Gate 4A: provider credentials, live catalog verification, MPC phase completion. Discovery is metadata-only. |
| Satellite download | Absent/blocked | `satellite_download_transport = None` | Gate 4B: provider auth, download implementation, storage capacity, licence/policy. |
| Satellite processing | Absent/blocked | `satellite_processing_engine = None` | Gate 4C: processing pipeline and validated flood method for one AOI. |
| Satellite catalog/storage | Existing schema, empty | 6 satellite tables, 0 rows; no imagery on `F:` | Gate 4B: real products, verified checksums, quota, and retention. |
| Satellite UI | Planned | Nav entry disabled | Gate 4D: real backend product path and provenance panel. |
| AI/ML risk model | Absent | No model or service; risk is rule-based | Validated data, model governance, explainability. |

### 2.3 Geospatial and 3D

| Capability | State | Verified evidence | Dependency / blocker |
|---|---|---|---|
| MapLibre globe projection (not full 3D) / Mercator | Existing, verified | `GeospatialMap.tsx`, MapLibre 6.16; projection mode, not a geocentric scene graph | None for current behavior. |
| Terrain | Existing as 2.5D | Terrarium `raster-dem`, hillshade | Higher-resolution DEM if analysis is required. |
| Basemaps | Existing | OSM, NASA GIBS, background | Contracted production tile provider; attribution review. |
| Event/incident layers | Existing | GeoJSON sources, clusters, icon layers | None. |
| AOI drawing | Existing | Terra Draw, validation, backend AOI tables | Real satellite analysis pipeline. |
| Rescue map reuse | Partial | Rescue uses a custom tile renderer | Shared desktop React map package and adapters; mobile uses a separate renderer bundle. |
| Legacy Leaflet path | Existing but unmounted | `App.tsx` imports Leaflet; `main.tsx` renders `RootApp`; `src/styles.css` is orphaned and has no importer | Parity decision, then removal approval. |
| 3D buildings | Planned/blocked | No building data or extrusion layer | Licensed footprints/heights. |
| Flood extent | Planned/blocked | No flood product; synthetic polygons only | Authoritative extent data and contract. |
| Flood depth | Planned/blocked | No depth data/model | Validated depth product and uncertainty. |
| 3D Tiles/LiDAR | Absent | No Cesium/3D Tiles dependency | Funded requirement and Tier 2 decision. |

### 2.4 Communications, notifications, deployment

| Capability | State | Verified evidence | Dependency / blocker |
|---|---|---|---|
| Offline report queue | Absent | No local DB/queue/sync in Flutter | Mobile architecture and product decision. |
| SMS fallback | Absent | No SMS permission/provider | Provider, policy, cost approval. |
| Push notifications | Absent | No FCM/APNs integration; UI says unavailable | Delivery policy, credentials, consent. |
| SOS | Absent | Profile says not in phase | Safety/operational ownership and policy. |
| BLE/Wi-Fi Direct/LoRa/mesh | Absent | Not in dependencies or manifest | Hardware/protocol decisions and field testing. |
| Backend notification delivery | Absent | `notifications/` only `.gitkeep` | Policy, provider, authorization, audit. |
| Deployment authorization | Absent | No written deployment authorization; deployment hold in §1 rule 8 | Separate written approval before any provisioning, migration, DNS, secret, or public exposure. |
| Production backend | Blocked | `render.yaml` exists; not provisioned | Deployment authorization, Render account/API, PostgreSQL, secrets. |
| Production web | Blocked | Vercel projects linked; no deployments | Deployment authorization, backend URL, `VITE_API_BASE_URL`, verification. |
| Production database | Blocked | No production DB; free tier expiry documented | Deployment authorization and a persistent PostgreSQL plan. |
| Public URL verification | Absent | No deployment | Deployment authorization and all of the above. |
| Observability/backups | Absent | No production monitoring/backup drill | Deployment authorization and operations ownership. |

**Data honesty note:** the 4 incidents are seeded demos; the 920 events are unverified official-provider catalogue records; satellite metadata discovery is not downloaded imagery; satellite tables contain zero rows.

**Deployment note:** no public deployment exists. The Deployment Phase is blocked by the hold in §1 rule 8 and requires separate written authorization. Nothing in this roadmap authorizes provisioning, migration, DNS, secrets, or public exposure.

---

## 3. Dependency graph

```text
Phase 1 / 1.1 / 1.2 (documentation complete)
        │
        ▼
Phase 2. Validation baseline and CI
   ├─ backend/web/Flutter suites recorded
   ├─ CI and cross-app contract checks
   └─ breakpoint screenshot baseline
        │
        ├──────────────► Phase 3. Canonical map extraction
        │                   ├─ workspace/package decision
        │                   ├─ shared desktop React map package
        │                   ├─ rescue dashboard migration
        │                   ├─ legacy Leaflet quarantine/removal approval
        │                   └─ mobile globe build/sync verification
        │
        ├──────────────► Phase 4. Satellite vertical slice
        │                   4A authentication + catalog verification (metadata only)
        │                   4B authorized download + verified storage
        │                   4C processing for one AOI
        │                   4D UI + provenance
        │
        ├──────────────► Phase 5. 3D data foundation
        │                   ├─ terrain policy
        │                   ├─ licensed buildings
        │                   ├─ flood extent contract/data
        │                   └─ depth model (only if validated)
        │
        ├──────────────► Phase 6. Field communications
        │                   ├─ offline local store + queue
        │                   ├─ sync/conflict handling
        │                   ├─ SMS fallback
        │                   ├─ push notifications
        │                   └─ SOS workflow + audit
        │
        └──────────────► Phase 7. Hardening and scale

Deployment Phase (blocked)
   └─ separate written authorization required before any work
      ├─ Render PostgreSQL + FastAPI
      ├─ secrets/CORS/roles
      ├─ Vercel main-web + rescue-dashboard
      └─ public URL verification
```

Phase 3 and Phase 4 can run in parallel after Phase 2; they do not depend on each other. Phase 4 is sequential internally: 4A before 4B, 4B before 4C, and 4A–4C before 4D. Phase 5 depends on Phase 3 for the shared map contract and on licensed data. Phase 6 is independent of Phase 5 but production delivery depends on the Deployment Phase being separately authorized. The Deployment Phase is not a prerequisite for Phase 2 validation, Phase 3 map extraction, or Phase 4A catalog verification; it is required only for public URL verification and authenticated production delivery.

---

## 4. Phases

### Phase 1 — Stabilization and design foundation (complete)

**Purpose:** establish factual baseline and design decisions without changing behavior.

**Deliverables:**

- `docs/PHASE_1_STABILIZATION_REPORT.md`
- `docs/GEOSPATIAL_3D_ARCHITECTURE.md`
- `docs/SHARED_DESIGN_SYSTEM.md`
- `docs/IMPLEMENTATION_ROADMAP.md`

**Exit criteria:**

- Repository structure, entry points, APIs, contracts, auth, and data flows documented.
- Canonical map recommendation recorded.
- 3D technology recommendation and limitations recorded.
- Capability ledger and dependency order recorded.
- No source/database/dependency/deployment change.

**Blockers:** none for documentation.

---

### Phase 1.1 — Documentation consistency review (complete)

**Purpose:** verify the Phase 1 documents are internally consistent, technically realistic, evidence-based, and suitable to guide implementation.

**Deliverable:** `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md`.

**Exit criteria:**

- All four Phase 1 documents cross-checked against source.
- Critical inconsistencies, technical inaccuracies, and missing dependencies recorded.
- A readiness verdict and next-phase recommendation recorded.
- No source/database/dependency/deployment change.

**Blockers:** none for documentation.

---

### Phase 1.2 — Critical documentation corrections (current task; complete for this document set)

**Purpose:** apply P0-1 through P0-8 from the Phase 1.1 review without changing application behavior.

**Deliverables:**

- Corrected `docs/PHASE_1_STABILIZATION_REPORT.md`
- Corrected `docs/GEOSPATIAL_3D_ARCHITECTURE.md`
- Corrected `docs/SHARED_DESIGN_SYSTEM.md`
- Corrected `docs/IMPLEMENTATION_ROADMAP.md`
- `docs/PHASE_1_2_CORRECTION_REPORT.md`

**Exit criteria:**

- Phase numbering is consistent across the four documents.
- Deployment hold is explicit and the Deployment Phase is blocked.
- Middleware order, orphaned stylesheet attribution, and globe terminology are corrected.
- Satellite work is split into gates 4A–4D.
- Verification, hazard, and operational tokens are separated.
- Shared desktop package and mobile renderer-bundle boundaries are explicit, including worker and build/sync acceptance criteria.
- No application source, database, migration, configuration, environment, dependency, or deployment change.

**Blockers:** none for documentation.

---

### Phase 2 — Validation baseline and CI

**Purpose:** make the existing behavior measurable before refactoring.

**Prerequisites:** Phase 1.2.

**Work:**

- Run current backend, main-web, rescue, and Flutter suites in an isolated environment.
- Record exact pass/fail status and known time-dependent/nondeterministic tests.
- Add CI to run backend tests, both web typechecks/tests/builds, and Flutter analyze/test.
- Add cross-app contract validation against `shared/contracts`.
- Establish a baseline screenshot set at the canonical breakpoints.

**Exit criteria:**

- CI is required for merges.
- Current failures are documented, not hidden.
- Contract drift is detectable.
- Baseline screenshots exist for both web apps.

**Blockers:** repository/CI policy, runner availability, Flutter toolchain.

---

### Deployment Phase — Production baseline deployment (blocked; separate written authorization)

**Purpose:** make the existing product reachable and verifiable after the implementation work that does not require public exposure.

**Prerequisites:** Phase 2; explicit written deployment authorization; Render and Vercel access; PostgreSQL plan decision.

**Authorization requirement:** No Render/Vercel provisioning, database migration, DNS change, secret creation, or public exposure may begin without separate written authorization. This phase is blocked by default and is not a prerequisite for Phase 2, Phase 3, or Phase 4A.

**Work (only after authorization):**

- Provision persistent PostgreSQL (not the 30-day free tier) and FastAPI on Render.
- Apply migrations in a controlled release step; no local SQLite upload.
- Configure production secrets, explicit CORS origins, roles, and operator accounts.
- Deploy main-web and rescue-dashboard to separate Vercel projects with `VITE_API_BASE_URL`.
- Disable demo auto-login in production builds.
- Verify health, login, public reads, role boundaries, CORS, and error handling from public URLs.
- Add uptime monitoring, structured logs, and a backup/restore drill.

**Exit criteria:**

- A written deployment authorization exists and predates the work.
- Public URLs resolve over HTTPS.
- Health and auth checks pass from outside the network.
- Role restrictions are verified.
- No secrets, demo auto-login, or localhost URLs in production.
- Backup restore is tested.

**Blockers:** written deployment authorization (absent), account access, credentials, paid/persistent database approval, domain/TLS decision.

---

### Phase 3 — Canonical map extraction and rescue migration

**Purpose:** one map engine, one AOI implementation, one camera model for the two desktop apps.

**Prerequisites:** Phase 2; approved workspace/package strategy; deployment is not a prerequisite for local extraction.

**Work:**

- Create the approved workspace/package strategy as a named deliverable; do not assume a root workspace exists.
- Create `shared/web-geospatial` as a desktop React package for Main Website and Rescue Dashboard.
- Extract style, marker adapters, camera, AOI, and React wrapper into the package.
- Preserve the Vite worker `?url` import and `setWorkerUrl` call used by `GeospatialMap.tsx`; verify the production build resolves the worker.
- Add adapter functions from rescue `Incident`/`DisasterEvent` models to generic markers.
- Replace `RescueMap` with the shared MapLibre view.
- Add globe/terrain/vector layers to the rescue dashboard only where operationally useful.
- Keep the mobile globe path separate: build `dist-globe`, sync it with `apps/citizen-mobile/tool/sync_globe_assets.sh`, run Flutter analysis/tests, and rebuild the APK whenever the renderer changes.
- Keep the legacy Leaflet `App.tsx` unmounted and document parity checks.
- Remove Leaflet only after explicit approval and a clean parity review.

**Exit criteria:**

- Both desktop apps use the same map engine and style builder from the shared desktop package.
- Rescue marker/cluster behavior matches or improves current behavior.
- No duplicate projection/tile math remains in the rescue dashboard.
- The Vite worker resolves in the production build.
- The mobile globe bundle is rebuilt, synchronized, analyzed, tested, and packaged into a rebuilt APK after the renderer change.
- Legacy Leaflet is either quarantined with a removal ticket or removed with approval; `src/styles.css` is handled by a separate orphaned-CSS audit, not assumed to be Leaflet-owned.

**Blockers:** workspace decision, bundle/performance acceptance, parity review, mobile build/sync verification.

---

### Phase 4 — Satellite vertical slice (gated 4A–4D)

**Purpose:** prove one real satellite path incrementally, not a demo shell. Discovery, download, storage, processing, and visualization are separate capabilities with separate evidence.

**Prerequisites:** Phase 2; provider authorization; storage capacity; processing decision; data-use/licence review.

**Provider selection rule:** select a provider based on demonstrated download capability, not catalog coverage alone. Do not prefer CDSE or any other provider until download transport is demonstrated. Discovery remains metadata-only.

#### 4A — Provider authentication and catalog verification

**Work:**

- Close the MPC Phase 2B.2C work or select one provider for a pilot.
- Authenticate server-side and verify the provider at runtime.
- Query the catalog for one AOI and record provider, collection, acquisition time, cloud cover (if available), and readiness.
- Keep credentials and signed URLs off the client.
- Do not download imagery in 4A.

**Exit evidence:**

- Authenticated catalog query succeeds for one AOI, or the provider is explicitly rejected with evidence.
- Provider readiness is recorded honestly, including `configured_not_verified` where applicable.
- No credentials or signed URLs reach the client.

**Blockers:** provider credentials and data-use terms.

#### 4B — Authorized download and verified storage

**Work:**

- Implement or enable the download transport; keep it fail-closed when unconfigured.
- Download one authorized product for one AOI.
- Persist product metadata and file under the storage quota; verify checksum.
- Verify retention and cleanup behavior.
- Keep download fail-closed for unconfigured environments.

**Exit evidence:**

- One product is downloaded, stored, and checksum-verified.
- Storage quota and retention behavior are verified.
- No credentials or signed URLs reach the client.
- Unconfigured environments fail closed with an explicit unavailable state.

**Blockers:** download transport, storage capacity/quota, provider authorization, licence/policy.

#### 4C — Processing for one AOI

**Work:**

- Run one processing job that produces a flood extent or change result with a method version.
- Record inputs, acquisition time, confidence/uncertainty, and limitations.
- Keep processing fail-closed when the engine is unconfigured.

**Exit evidence:**

- One job produces a result for one AOI with method version and provenance.
- The result is not presented as a validated flood model beyond the produced evidence.
- Demo polygons remain separate.

**Blockers:** processing engine, validated method, processing compute/storage.

#### 4D — Satellite UI and provenance

**Work:**

- Build a Satellite Intelligence UI with acquisition metadata, provenance, freshness, and explicit limitations.
- Display only products that passed 4A–4C.
- Keep reference imagery and event imagery visually and textually distinct.
- Do not claim flood detection beyond the produced result.

**Exit evidence:**

- One real product is visible from catalog metadata through result, with 4A–4C evidence recorded.
- No credentials or signed URLs reach the client.
- Demo polygons remain separate.
- The UI states limitations and method version.

**Blockers:** 4A–4C completion, UI review, provenance acceptance.

---

### Phase 5 — 3D data foundation

**Purpose:** add 3D content only where data supports it.

**Prerequisites:** Phase 3 (shared map), data licensing.

**Work:**

- Finalize terrain source/attribution and performance budgets.
- Acquire licensed building footprints/heights for a pilot area; ingest with license/update metadata.
- Render `fill-extrusion` buildings at city zooms.
- Define and ingest an authoritative flood extent for a pilot AOI.
- Display extent with confidence and provenance; do not show depth without a validated depth product.
- Evaluate CesiumJS only if 3D Tiles/LiDAR/clipping become funded requirements.

**Exit criteria:**

- Buildings appear only where data exists; no invented heights.
- Flood extent is observed/modeled with provenance, never demo.
- 2.5D and 3D are labeled accurately.
- Performance budgets are measured on desktop and mobile.
- A Cesium decision is documented (adopt or defer) with evidence.

**Blockers:** licensed building data, flood extent product, DEM policy, performance testing.

---

### Phase 6 — Field communications and offline resilience

**Purpose:** make the citizen app useful when connectivity is poor or absent.

**Prerequisites:** Phase 2; mobile architecture approval; notification/SMS policy. Production notification delivery additionally requires the Deployment Phase to be separately authorized.

**Work:**

- Add a local encrypted store for drafts and queued reports.
- Add an outbox with retry, deduplication, conflict handling, and visible sync state.
- Cache essential event/incident data and map tiles within a bounded policy.
- Add SMS fallback with explicit consent and cost controls.
- Add push notifications with consent, topic scoping, and delivery audit.
- Add an SOS workflow with confirmation, location policy, escalation ownership, and audit.
- Evaluate BLE/Wi-Fi Direct/LoRa only after a field requirement and hardware decision.

**Exit criteria:**

- A report can be composed offline and synced later without duplication.
- Sync failures are visible and recoverable.
- No notification is sent without authorization and audit.
- SOS behavior is documented, tested, and owned.
- Demo mode remains network-blocked.

**Blockers:** product/safety policy, provider credentials, hardware, field testing.

---

### Phase 7 — Hardening and scale

**Purpose:** close production gaps after the core feature set is real.

**Prerequisites:** Phases 2–6 as applicable. Controls that operate on public infrastructure additionally require the Deployment Phase to be separately authorized.

**Work:**

- Token revocation, MFA, session management, CSP, dependency/secret scanning.
- Evidence malware scanning and retention automation.
- PostgreSQL backup/restore drills and disaster recovery.
- Rate-limit consistency across instances; observability and alerting.
- Accessibility and performance audits at canonical breakpoints.
- Load testing for event feeds, map layers, and satellite jobs.

**Exit criteria:**

- Security controls are verified, not just configured.
- Restore and incident-response drills are documented.
- Accessibility and performance budgets pass.
- Operational ownership is explicit.

**Blockers:** security policy, operations staffing, budget.

---

## 5. Recommended immediate sequence

For the next implementation cycle, the dependency-safe order is:

1. **Phase 2 — validation baseline and CI** (prevents invisible regressions).
2. **Phase 3 — canonical map extraction** (removes the largest architectural duplication; requires the workspace/package decision).
3. **Phase 4A — provider authentication and catalog verification** (metadata only; no download).
4. **Phase 4B–4D — download, processing, and UI** (only after their individual gates pass).
5. **Phase 5 — 3D data foundation** (after the shared map and licensed data exist).
6. **Phase 6 — field communications** (independent but policy-heavy; production delivery requires deployment authorization).
7. **Phase 7 — hardening** (continuous, with a dedicated pass before release).

The **Deployment Phase is not in this sequence by default.** It is blocked and may begin only after separate written authorization. This order is validation-first and deployment-gated. A 3D redesign on an unverified baseline with no real data would produce a more impressive demo but a weaker product.

The correct default after Phase 2 is Phase 3 local extraction, not public deployment. If deployment authorization is granted later, it can run in parallel with Phase 4A and Phase 5 data preparation, but it must not be inferred from this roadmap.

---

## 6. Blockers requiring explicit approval

| Decision | Why it needs approval |
|---|---|
| Deployment authorization | No Render/Vercel provisioning, migration, DNS, secret, or public exposure is allowed without separate written authorization. |
| Persistent PostgreSQL plan | Free Render PostgreSQL expires; operational data needs durability. Required only after deployment authorization. |
| Provider credentials (CDSE/ASF/MPC) | External auth and data-use terms; required for gate 4A. |
| Satellite download/storage policy | Bandwidth, disk quota, retention, and licensing; required for gate 4B. |
| Satellite processing method | Requires a validated processing approach for one AOI; required for gate 4C. |
| Licensed building/flood datasets | Cost, attribution, and accuracy claims; required for Phase 5. |
| CesiumJS adoption | New engine, bundle, credentials, and maintenance. |
| Notification/SMS providers | Cost, consent, delivery policy, and audit; production delivery also requires deployment authorization. |
| SOS operating model | Real-world safety responsibility and escalation ownership. |
| Legacy Leaflet removal | Could remove a fallback path; requires parity evidence. |
| Orphaned `src/styles.css` cleanup | Requires an import/build audit; it is not part of the Leaflet removal by default. |
| Production demo auto-login policy | Must be disabled outside controlled demos; verified only after deployment authorization. |

---

## 7. What must not be claimed during this roadmap

- Satellite imagery or flood detection exists before Phase 4A–4D produce and display a real product.
- 3D buildings or depth exist before Phase 5 data is licensed and ingested.
- Notifications, SOS, or offline mesh exist before Phase 6.
- The deployment is live before the separately authorized Deployment Phase completes public URL verification.
- Deployment has been authorized or started without a written authorization record.
- Demo incidents or provider catalogue records are operational truth.
- The rule-based point score is a validated flood model.
- The MapLibre globe projection is a full 3D scene or a geocentric 3D engine. It is a projection mode with 2.5D terrain.

---

## 8. Exit definitions

**Phase 1** is complete when the four documents exist, the baseline is evidence-based, and no application source, database, dependency, environment variable, credential, or deployment was changed.

**Phase 1.1** is complete when the consistency review exists and records a verdict and next-phase recommendation.

**Phase 1.2** is complete when P0-1 through P0-8 are applied to the four documents, the correction report exists, and no application source, database, migration, configuration, environment variable, credential, dependency, or deployment was changed.

**Phase 2** begins only with explicit approval. **The Deployment Phase does not begin at all without separate written authorization**, regardless of Phase 2 status.
