# RESQNET AI — Phase Roadmap (2026-10-30)

**Status:** proposal only. **No Phase 1 implementation is authorized or started.**
**Basis:** the Phase 0 audits dated 2026-10-30.
**Companions:** [master product audit](resqnet-master-product-audit-2026-10-30.md) · [feature completion matrix](resqnet-feature-completion-matrix-2026-10-30.md) · [official data source audit](resqnet-official-data-source-audit-2026-10-30.md) · [website/mobile architecture](resqnet-website-mobile-architecture-2026-10-30.md)

---

## 1. Planning constraints

1. **Preserve the working demo.** The incident, verification, privacy, weather, risk, and rescue flows are verified and must not regress.
2. **No fake live data.** Every external record carries source, retrieval time, licence, and a simulation/sample marker where applicable.
3. **No unapproved delivery.** Alert sending, SMS, push, and dispatch require governance and explicit authorization.
4. **No undocumented government access.** IMD, CWC, and Bhuvan stay disabled until access is confirmed in writing.
5. **Modular monolith first.** New domains are modules in the existing FastAPI service; no microservices or queues until a measured need exists.
6. **Evidence-based completion.** A phase is complete only with automated tests and runtime evidence, not source existence.
7. **Small, reversible changes.** Additive migrations, feature flags for new surfaces, and no destructive data operations.

---

## 2. Where Phase 0 leaves the product

| Area | State |
| --- | --- |
| Verified local demo | Incident reporting, verification, privacy projection, rescue workflow, rule-based risk, weather context, three clients |
| Multi-hazard model | Missing |
| Official ingestion | Missing |
| 20-page web product | Missing (two single-page apps) |
| Showcase Mode | Not implemented (offline Demo form only) |
| Alerting, satellite, ML | Missing |
| Release baseline | Zero commits, no CI, no container, debug-signed mobile |

Phase 1 must therefore build the **smallest real multi-hazard spine**, not a broad facade.

---

## 3. Phase 1 — Multi-hazard event foundation and real global feeds

### 3.1 Objective

Make RESQNET genuinely global and multi-hazard for **event awareness**, with real public feeds, visible provenance, and a web shell that can grow to 20 pages—without touching alert delivery, ML, or government-only sources.

### 3.2 In scope

| # | Workstream | Deliverable |
| --- | --- | --- |
| 1 | Repository baseline | Initial commit; APK/binaries excluded from normal history; documented branch/PR workflow; CI skeleton for backend/web/Flutter tests |
| 2 | Contracts | `hazard_taxonomy.v1`, `disaster_event.v1`, `source_registry.v1`, `source_record.v1`; schema validation tests |
| 3 | Data model | Additive migration: `hazards`, `disaster_events`, `event_sources`, `source_records`; indexes for hazard/time/bbox; optional `incidents.event_id` |
| 4 | Source registry | Metadata, licence, cadence, auth, attribution, health state, enable/disable |
| 5 | Ingestion adapters | GDACS, NASA EONET, USGS (no keys); normalized events; idempotent source records; dedupe by source ID and geometry/time proximity |
| 6 | Freshness & failure | Last success/attempt, staleness thresholds, retry/backoff, quarantine of malformed payloads, per-source kill switch |
| 7 | Read API | `GET /hazards`, `GET /sources`, `GET /sources/{id}`, `GET /events` (hazard, bbox, time, status, severity, limit, cursor), `GET /events/{id}`, `GET /events/{id}/sources` |
| 8 | Web shell | Router, sidebar with all 20 entries, top bar, environment badge, design tokens, provenance component, disabled-module panel |
| 9 | Real pages | Overview, Global Disaster Map, Active Disasters, Data Sources; event detail drawer |
| 10 | Disabled pages | All remaining 16 pages present as explicit "not yet available" routes with reason and dependency |
| 11 | Showcase skeleton | Bundled sample dataset, offline-by-construction tour of the four real pages, every sample labelled with fixed dates; unbuilt modules disabled |
| 12 | Tests | Adapter fixtures, normalization, dedupe, filter/authorization tests, web page tests, E2E for the four pages, offline showcase test |
| 13 | Docs | Event model, source operations runbook, showcase mode guide, updated architecture and API contracts |

### 3.3 Explicitly out of scope for Phase 1

- Alert drafting, approval, delivery, SMS, push, dispatch.
- Machine learning, depth models, calibration, "AI" claims.
- Satellite imagery ingestion or catalog.
- IMD, CWC, Bhuvan integration (registry entries only, disabled).
- FIRMS ingestion (deferred until key storage and quota budget are approved).
- Hospitals, shelters, safe routes, resources, analytics, reports.
- Mobile feature expansion beyond preserving current Live/Demo builds.
- Production hosting, TLS, public launch, real users.
- PostGIS migration if SQLite can meet Phase 1 read needs; the decision is a gate, not an assumption.

### 3.4 Acceptance criteria

A phase is accepted only when all of the following have evidence:

1. **Contracts validate.** New schemas pass validation tests and are used by both API and web types.
2. **Migration is additive and reversible.** Existing incidents/audit data survive; downgrade tested on a copy.
3. **Three feeds ingest.** GDACS, EONET, and USGS produce normalized events from recorded and live sandbox runs; failures are isolated per source.
4. **Provenance is complete.** Every event exposes at least one source record with URL, fetched time, and licence.
5. **Dedupe is explainable.** Duplicate candidates are linked, not silently discarded; original records remain queryable.
6. **Freshness is visible.** Source health and staleness appear in the API and the Data Sources page.
7. **Filters work.** Hazard, bbox, time, status, and severity filters return correct results, including empty states.
8. **No regression.** Existing backend tests (96), web tests (35), and Flutter tests (20) still pass; existing routes and privacy projection unchanged.
9. **Web shell navigates.** All 20 sidebar entries resolve; 4 are real, 16 explain why they are disabled.
10. **Showcase is offline.** With the backend stopped and network blocked, the showcase tour runs, shows sample labels, and makes no network request.
11. **No fake data.** No page displays a live-looking timestamp or provider name for sample or aggregated data without its true provenance.
12. **Accessibility baseline.** New shell and four pages pass keyboard navigation and automated accessibility checks for the agreed ruleset.
13. **Documentation updated.** Architecture, API contracts, runbook, and this roadmap reflect the delivered state.

### 3.5 Suggested work breakdown and rough effort

Estimates assume one experienced full-stack engineer familiar with the codebase. They are planning ranges, not commitments.

| Workstream | Est. |
| --- | --- |
| Repository baseline + CI skeleton | 2–3 days |
| Contracts + schema tests | 2–3 days |
| Data model + migration + repository layer | 4–6 days |
| Source registry + health | 2–3 days |
| GDACS adapter + fixtures | 3–4 days |
| EONET adapter + fixtures | 2–3 days |
| USGS adapter + fixtures | 2–3 days |
| Dedupe/clustering + tests | 3–4 days |
| Read API + authorization + tests | 3–4 days |
| Web shell + design tokens + routing | 5–7 days |
| Four real pages + event detail | 6–9 days |
| Disabled-page framework + 16 shells | 1–2 days |
| Showcase dataset + offline proof | 3–4 days |
| Tests, accessibility pass, docs | 4–6 days |
| **Total** | **~6–8 weeks** |

If the team is part-time or unfamiliar with the stack, plan for the upper bound or reduce scope to two feeds (GDACS + USGS) and three pages.

### 3.6 Phase 1 risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Feed schema differs from documentation | Adapter rework | Capture real responses early behind fixtures; validate before building UI |
| Dedupe produces false merges | Misleading event counts | Link with confidence; keep originals; add review flag |
| Global map performance | Unusable UI | Server-side aggregation, clustering, pagination; load test with synthetic volume |
| 20-page shell becomes cosmetic | Perceived dishonesty | Disabled pages must state the missing dependency and evidence, not imply availability |
| Scope creep into alerts/ML | Safety and schedule risk | Enforce the out-of-scope list; require written approval for any addition |
| Existing demo regression | Loss of verified work | Run the full regression suite on every change; no destructive migration |
| Provider terms unclear | Legal/reputational risk | Registry records licence review date; disable source if unclear |
| SQLite spatial limits | Slow or incorrect filters | Use bounding columns and indexes; gate PostGIS decision on measured need |

### 3.7 Decisions required before Phase 1 starts

| # | Decision | Recommendation |
| --- | --- | --- |
| 1 | Consolidate rescue console into the main web shell? | Yes, as role-gated routes, retaining a redirect during transition |
| 2 | Map library | MapLibre GL, behind an adapter; Leaflet only for a time-boxed fallback |
| 3 | PostGIS now or later | Later; design bbox/time indexes now, migrate when volume or spatial queries demand it |
| 4 | Public visibility of global events | Public read for event awareness; operational details role-gated |
| 5 | Include FIRMS in Phase 1? | No; Phase 2 after key storage and quota budget |
| 6 | Polling cadence | GDACS/USGS 5–10 min, EONET 15–30 min, with backoff and jitter; confirm against provider guidance |
| 7 | Where CI runs | Any hosted or self-hosted runner that can execute backend, Node, and Flutter checks |
| 8 | "AI" naming | Remove "AI" from risk labels until a validated model exists; use "Rule-based risk" |
| 9 | Sample data ownership | A named owner and review date for every bundled showcase scenario |
| 10 | Commit policy | Small commits with tests; no direct pushes to the release branch once CI exists |

---

## 4. Phase 2 — Hazard monitoring and operational integration

**Objective:** turn event awareness into usable monitoring and connect the existing incident workflow.

Scope:

- Cyclone, earthquake, flood, and wildfire monitoring pages with hazard-specific layers.
- Weather Intelligence page with forecasts, warnings where licensed, and provenance.
- Risk page relabelled honestly; model card documenting method, inputs, limits, and validation status.
- Incident Management and Rescue Teams integrated into the shell; global Audit Trail read view.
- FIRMS ingestion with server-side key storage and quota accounting.
- Mobile: navigation shell, multi-hazard submission, report history, secure session storage.
- Analytics foundations: event counts, source health, response timestamps.

Exit evidence: hazard pages backed by real feeds; incident and rescue flows unchanged in behavior; mobile live submission and history verified on a device/emulator; no alert delivery.

---

## 5. Phase 3 — Evidence, analytics, and public reporting

**Objective:** add imagery and analysis without overstating capability.

Scope:

- Satellite Intelligence: catalog, before/after comparison, timestamps, licensing, cloud/quality metadata.
- Analytics & Insights: trends, hazard mix, verification throughput, response times, data quality.
- Reports & History: saved reports, exports, historical event browser.
- Hospitals, shelters, and resource inventory read models with verified sources or explicit "no verified source" states.
- Subscription preferences and notification drafts (no delivery).
- Accessibility and localization completion for web and mobile.

Exit evidence: every chart has a data table and provenance; every facility record has a source and freshness; exports are authorized and audited.

---

## 6. Phase 4 — Safe routing and governed alerts

**Objective:** operational response support with strict governance.

Scope:

- Safe Route Planning with hazard-aware routing, closures, and authority instructions.
- Alert lifecycle: draft, evidence, approval, suppression, delivery, receipts, audit.
- Simulation blocking proven server-side for test/demo records.
- Responder identity hardening: MFA, revocation, admin lifecycle.
- Production deployment: TLS, managed database, backups, observability, on-call.
- Mobile push and offline maps; release signing and store readiness.

Exit evidence: a tabletop exercise with approvals and delivery receipts in a sandbox; no real recipient without explicit authorization; rollback drill passed.

---

## 7. Phase 5 — Validated intelligence

**Objective:** earn the word "AI" through evaluation.

Scope:

- Validated hazard models with documented datasets, baselines, skill scores, and failure modes.
- Model monitoring, drift detection, and human override.
- Multi-source fusion and uncertainty communication.
- Independent review and public model cards.
- Scale and cost optimization.

Exit evidence: reproducible evaluation, external review, and operational limits published.

---

## 8. Traceability to the feature matrix

| Phase | Primary matrix IDs |
| --- | --- |
| 1 | A01–A03, F01–F09, F13–F18, G01–G03, G19, H01–H03, J01–J02, K05, K09 |
| 2 | G04–G07, G10–G12, G18, G20, I03–I08, I12, F10–F12 (only if access confirmed) |
| 3 | G08–G09, G14–G17, I09–I10, K06–K07 |
| 4 | G13, K01–K04, B06–B09, I11, I13, A04–A06 |
| 5 | E04–E06, E12, K10 |

(IDs refer to the [feature completion matrix](resqnet-feature-completion-matrix-2026-10-30.md).)

---

## 9. Verification and reporting standard for every phase

Each phase report must state:

1. What changed (files and behaviors).
2. Exact commands run and their results.
3. Runtime evidence (not just source existence).
4. What is simulated, sample, or aggregated.
5. What is blocked and why.
6. Regressions checked.
7. Remaining risks and the next authorized step.

Never claim a feed is connected, an alert delivered, or a model operational without environment evidence.

---

## 10. Approval gate

Phase 1 may begin only after the user explicitly approves:

- the Phase 1 scope and exclusions in §3.2–§3.3,
- the decisions in §3.7 (or revised choices),
- the source set (GDACS + EONET + USGS),
- the web-shell approach and map library,
- the repository baseline actions (first commit and CI).

Until then, this roadmap is a proposal. No implementation, migration, dependency installation, or source change is authorized.
