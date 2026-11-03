# RESQNET AI — Website and Mobile Architecture Audit (2026-10-30)

**Phase:** 0 — design and gap analysis only. No code was written or changed.
**Target:** a global multi-hazard disaster-intelligence product with a 20-page sidebar, a response workspace, analytics, and a citizen mobile app that supports both Showcase and Live modes.
**Companions:** [master product audit](resqnet-master-product-audit-2026-10-30.md) · [feature completion matrix](resqnet-feature-completion-matrix-2026-10-30.md) · [data source audit](resqnet-official-data-source-audit-2026-10-30.md) · [phase roadmap](resqnet-phase-roadmap-2026-10-30.md)

---

## 1. Current reality

### 1.1 Main website (`apps/main-web`)

- React 19 + Vite 7 + TypeScript, Leaflet/react-leaflet, **no router**, no chart library, no component library.
- One screen, 2,114-line `App.tsx`, three columns: incident feed, Bengaluru map, detail panel.
- Data: `GET /incidents`, `/incidents/{id}`, `/risk/assessments`, `/risk/assessments/point`, `/weather/context`, `POST /auth/login`, `POST /incidents`.
- Fixed map center `12.975, 77.598`, zoom 13; OpenStreetMap raster tiles.
- Two pure-helper test files (35 tests); no component tests.
- 1,376-line hand-written CSS; 5 `aria-*` attributes; breakpoints at 1160 px and 760 px.

### 1.2 Rescue dashboard (`apps/rescue-dashboard`)

- React 19 + Vite, **no router, no map, no chart library, no tests**.
- One 1,189-line screen: login, queue, detail, verification, tasks, timeline.
- 101-line compressed CSS; zero `aria-*` attributes.
- Token in memory only; refresh loses the session.

### 1.3 Citizen mobile (`apps/citizen-mobile`)

- Flutter 3.35.7 / Dart 3.9.2; no third-party runtime packages.
- One screen: category (flood, urban waterlogging), description, location text, optional coordinates.
- Live flavor (`com.resqnet.citizen`) with INTERNET; Demo flavor (`com.resqnet.citizen.demo`) with INTERNET removed and a local simulator.
- No map, GPS, camera, history, push, offline queue, navigation, settings, or localization.
- Debug-signed only.

### 1.4 What this means

The current clients are **vertical-slice demos**. They prove the data model and safety rules, but they have no information architecture, no design system, no shared UI layer, and no capacity for 20 pages. Extending them page by page would produce an unmaintainable single file per app.

---

## 2. Target information architecture

Required sidebar: 1 overview + 9 monitoring/intelligence + 6 response + 4 analytics/system = **20 pages**.

| # | Group | Page | Primary question it answers | Primary data |
| --- | --- | --- | --- | --- |
| 1 | Overview | Overview | What is happening now and where? | Event aggregates, alerts, source health |
| 2 | Monitoring & Intelligence | Global Disaster Map | Where are active hazards? | Event geometries + layers |
| 3 | Monitoring & Intelligence | Active Disasters | What events are open, by severity? | Event list |
| 4 | Monitoring & Intelligence | Weather Intelligence | What weather is driving risk? | Forecasts, warnings, observations |
| 5 | Monitoring & Intelligence | Cyclone Monitoring | Where are cyclones going? | Tracks, cones, wind radii, advisories |
| 6 | Monitoring & Intelligence | Earthquake Monitoring | Where and how strong? | USGS feed, depth, revisions |
| 7 | Monitoring & Intelligence | Flood Monitoring | Where is flooding likely/observed? | Flood events, gauges, rainfall |
| 8 | Monitoring & Intelligence | Wildfire Monitoring | Where are fires? | FIRMS detections, clustering |
| 9 | Monitoring & Intelligence | Satellite Intelligence | What does imagery show? | Imagery catalog, before/after |
| 10 | Monitoring & Intelligence | AI Risk Analysis | What does the model say, and why? | Model outputs, factors, validation |
| 11 | Response | Incident Management | What reports need review? | Incidents, verification, evidence |
| 12 | Response | Rescue Teams | Who is available and where? | Teams, readiness, assignments |
| 13 | Response | Safe Route Planning | How do responders get there safely? | Closures, hazards, routing |
| 14 | Response | Hospitals & Medical | Where can casualties be treated? | Facilities, capability, capacity |
| 15 | Response | Shelters & Safe Zones | Where can people go? | Shelters, occupancy, accessibility |
| 16 | Response | Emergency Resources | What supplies exist and where? | Inventory, requests, allocation |
| 17 | Analytics & System | Analytics & Insights | How is response performing? | Read models, trends |
| 18 | Analytics & System | Reports & History | What happened and what was reported? | Historical events, saved reports |
| 19 | Analytics & System | Data Sources | Are feeds healthy and compliant? | Source registry, sync state |
| 20 | Analytics & System | Audit Trail | Who did what, when, and why? | Global audit events |

### 2.1 Global layout

```
┌──────────────────────────────────────────────────────────────┐
│ Top bar: product, environment badge (LIVE/SAMPLE), search,   │
│          source-health pill, user menu                       │
├───────────────┬──────────────────────────────────────────────┤
│ Sidebar       │ Page header: title, time range, filters,     │
│ (grouped,     │              freshness, export               │
│  collapsible) ├──────────────────────────────────────────────┤
│               │ Page content                                 │
│ Overview      │  - KPI row / map / list / detail split       │
│ Monitoring…   │  - consistent empty, loading, error, stale   │
│ Response…     │  - provenance footer on every data block     │
│ Analytics…    │                                              │
└───────────────┴──────────────────────────────────────────────┘
```

Rules:

- Every page is URL-addressable and preserves filters in the query string.
- Every data block shows source, retrieval time, and freshness.
- Simulation/sample state is a top-level visual state, not a small badge buried in a card.
- Disabled modules are visible in navigation with a reason panel; they are not silently hidden.

### 2.2 Visual language

- Dark operational theme by default for monitoring; light theme for public/reporting surfaces; WCAG 2.2 AA contrast in both.
- Hazard colour scale distinct from verification colour scale. Do not reuse the same red for "high risk" and "verified".
- Severity, confidence, and freshness are three separate visual encodings.
- Map layers use legends with units and timestamps.

---

## 3. Page-by-page implementation strategy

Legend: **Reuse** = existing code/data can be adapted; **Rebuild** = new page; **Blocked** = needs external access.

| Page | Backend need | Client approach | Reuse | Phase |
| --- | --- | --- | --- | --- |
| Overview | Event aggregates, source health, alert counts | New route, KPI cards + mini map | Incident counts logic | 1 |
| Global Disaster Map | `GET /events?bbox&hazard&time` | New map shell, layer control, clustering | Leaflet map code | 1 |
| Active Disasters | Event list API with filters | Table/cards + detail drawer | Feed list patterns | 1 |
| Weather Intelligence | Forecast/warning API | Charts + map + provenance | Weather card client | 2 |
| Cyclone Monitoring | Track/advisory API | Track map + timeline | — | 2 |
| Earthquake Monitoring | USGS-normalized events | Map + magnitude table | — | 2 |
| Flood Monitoring | Flood events + risk areas | Map + risk layers | Point risk card | 2 |
| Wildfire Monitoring | FIRMS clusters | Map + detection table | — | 3 |
| Satellite Intelligence | Imagery catalog + tiles | Viewer with dates | — | 3 |
| AI Risk Analysis | Model output + model card | Map + explanation panel | Risk factor UI | 2 (relabel) |
| Incident Management | Existing incident APIs + evidence | Queue + detail + actions | Rescue console | 2 |
| Rescue Teams | Team APIs + location | Roster + map | Rescue console | 2 |
| Safe Route Planning | Routing + closures | Map + route comparison | — | 4 |
| Hospitals & Medical | Facility API | Map + capacity table | — | 4 |
| Shelters & Safe Zones | Shelter API | Map + occupancy | — | 4 |
| Emergency Resources | Inventory API | Table + request flow | — | 4 |
| Analytics & Insights | Read models | Charts + tables | — | 3 |
| Reports & History | Event/incident history + export | Timeline + report builder | Audit timeline | 3 |
| Data Sources | Source registry + health | Table + detail + licence | — | 1 |
| Audit Trail | Global audit API | Filterable log + export | Per-entity audit | 2 |

Phase numbers are sequencing proposals, not commitments; see the roadmap.

### 3.1 What to keep from the current clients

Keep and extract:

- Privacy-aware public projection types and stale-response guards (`incidentState.ts`).
- Point-risk client helpers and `PointRiskCard` (relabel as "rule-based flood heuristic"; never "AI").
- Map interaction patterns (popup, selection, bbox refresh).
- Verification state machine UI and reason capture.
- Rescue task workflow UI.
- Demo/simulation labelling patterns.

Replace:

- Single-screen layout and hand-written page CSS.
- Fixed Bengaluru map configuration.
- Ad-hoc fetch code duplicated per component; introduce a typed API client and query cache.
- The name "AI Risk Analysis" until a validated model exists; Phase 1 should label it "Risk Analysis (rule-based)".

### 3.2 What must be new

- App shell: router, sidebar, top bar, environment badge, global search.
- Design tokens and primitives: buttons, fields, tables, cards, badges, drawers, charts, map controls.
- Data layer: typed client, request cancellation, caching, retry, offline/stale states.
- Event layer: global map with hazard layers and clustering.
- Provenance component: source, timestamp, licence, method, confidence.
- Empty/disabled module component with explicit reason and next step.

---

## 4. Recommended web architecture

### 4.1 Deployment shape

Keep **two deployable surfaces** with a shared package:

```
apps/
  main-web/            public + intelligence portal (all 20 pages for authorized users)
  rescue-dashboard/    optional focused operations console (can redirect into main-web routes)
shared/
  web-ui/              design tokens, primitives, map components, provenance, charts
  web-data/            typed API client, schemas, query helpers
  contracts/           JSON schemas (existing, extended)
```

Decision to confirm in Phase 1: whether the rescue console remains a separate app or becomes a role-gated route group inside the main web shell. Recommendation: **one shell, role-gated routes**, to avoid duplicating navigation, auth, and design work. The current two-app split can remain during transition.

### 4.2 Routing map

```
/                         Overview
/map                      Global Disaster Map
/disasters                Active Disasters
/weather                  Weather Intelligence
/monitoring/cyclone       Cyclone Monitoring
/monitoring/earthquake    Earthquake Monitoring
/monitoring/flood         Flood Monitoring
/monitoring/wildfire      Wildfire Monitoring
/satellite                Satellite Intelligence
/risk                     AI Risk Analysis (label per model maturity)
/incidents                Incident Management
/teams                    Rescue Teams
/routes                   Safe Route Planning
/medical                  Hospitals & Medical
/shelters                 Shelters & Safe Zones
/resources                Emergency Resources
/analytics                Analytics & Insights
/reports                  Reports & History
/sources                  Data Sources
/audit                    Audit Trail
```

### 4.3 Map technology decision

| Option | Fit | Trade-off |
| --- | --- | --- |
| Leaflet (current) | Fastest reuse for the existing screen | Raster tiles, weaker at global vector layers and very large datasets |
| MapLibre GL | Recommended target for global hazard layers, clustering, vector tiles | New dependency, style authoring, migration effort |
| Deck.gl overlay | Strong for dense FIRMS/quake points | Additional complexity; only if data volume demands it |

Recommendation: **MapLibre GL** for the target shell, with a documented migration from Leaflet. Keep Leaflet only if Phase 1 time is tight, and isolate map code behind an adapter so it can be replaced.

### 4.4 Data and state

- Typed API client generated or validated against `shared/contracts`.
- Server-state cache with explicit freshness and cancellation.
- URL as the source of truth for filters (shareable links).
- No client-side secrets; no provider keys in the browser.
- Every fetch has timeout, retry policy, and a visible failure state.

### 4.5 Accessibility and internationalization

- Semantic landmarks, keyboard navigation, focus management for drawers/modals.
- Map data available as an accessible table alternative.
- Colour never the sole carrier of severity.
- Externalized strings; locale-aware dates, numbers, units; RTL-ready layout.
- Minimum target: WCAG 2.2 AA, verified with automated and manual checks.

---

## 5. Mobile architecture

### 5.1 Current foundation

The Live/Demo split is the right idea and should be preserved:

- **Live**: explicit API base URL, sign-in, real submission, no simulated success.
- **Demo**: no INTERNET permission, local simulator, labelled reference.

Both build from one reporting UI and can coexist on a device.

### 5.2 Target mobile information architecture

```
Bottom navigation
  Report        (multi-hazard submission)
  Nearby        (hazards, shelters, alerts near me)
  My Reports    (status and history)
  Alerts        (subscriptions and received alerts)
  Settings      (language, privacy, offline, about)
```

Required additions:

- Hazard selection from the shared taxonomy with hazard-specific follow-up fields.
- Map/GPS location with consent, accuracy display, and manual correction.
- Photo/video evidence with compression, validation, and upload state.
- Durable offline queue with idempotency keys.
- Report status tracking tied to verification state.
- Push/local notifications with preferences and quiet hours.
- Secure token storage and refresh/revocation.
- Localization (English + Hindi at minimum) and accessibility.
- Release signing, versioning, and store readiness.

### 5.3 Live Mode contract

| Rule | Requirement |
| --- | --- |
| Backend | Must be reachable at the injected base URL; otherwise show offline state. |
| Identity | Real sign-in; no shared demo account in production builds. |
| Submission | Server-owned ID/time; success only on 2xx with a server reference. |
| Failure | Explicit retry and error; never a fake success. |
| Data | Real API data only; cached data labelled with its timestamp. |
| Session | Secure storage; expiry handled; logout clears state. |
| Classification | No sample/demo records unless explicitly marked. |

### 5.4 Showcase Mode specification (required by the brief)

Showcase Mode is **not** the current Demo form. It is a product tour that runs with the backend off and never fabricates live data.

Hard requirements:

1. **Backend off by construction.** Either the build has no network permission or the runtime refuses all network calls. Prove it with a network log and a stopped backend.
2. **No fabricated live data.** Bundled content is labelled `SAMPLE` with a fixed `as_of` date and a visible banner. No "updated just now" timestamps.
3. **No simulated alerts presented as real.** Alert screens show a clearly marked example, or are disabled.
4. **Disabled modules are explicit.** Each unavailable page shows why ("requires live GDACS feed", "requires responder sign-in") and what would enable it.
5. **Deterministic scenarios.** A small set of curated scenarios (cyclone landfall, earthquake, flood) using bundled sample events, with visible scenario labels.
6. **Mode is visible everywhere.** Persistent `SHOWCASE — SAMPLE DATA` badge; no path from showcase data into operational records.
7. **Exit is deliberate.** Switching to Live requires configuration and restart, not a toggle that could be mistaken for live.
8. **No write path to production.** Showcase builds cannot authenticate or submit.

Suggested showcase content:

- Overview with sample global events and a "sample" source-health panel.
- Global map with sample cyclone/flood/earthquake layers and provenance labels.
- One event detail with sources and timestamps.
- Response pages showing the workflow with sample teams/tasks, marked sample.
- Data Sources page showing real source capabilities but `not connected` status.
- Every disabled page explains its dependency.

### 5.5 Live vs Showcase comparison

| Dimension | Live Mode | Showcase Mode |
| --- | --- | --- |
| Network | Required | Forbidden/absent |
| Data | Real feeds and reports | Bundled sample, fixed timestamps |
| Auth | Required for protected actions | None; protected actions disabled |
| Alerts | Real subscription workflow (future) | Example only, clearly labelled |
| Writes | Allowed with authorization | None |
| Risk output | Current method with provenance | Bundled example, labelled |
| Failure behavior | Offline/error states | Never fails; explains disabled modules |
| Evidence | Network log, DB records | No network, unchanged DB |

---

## 6. Backend architecture additions required by the UI

| Module | Responsibility | Depends on |
| --- | --- | --- |
| `hazards` | Taxonomy, severity scales, icons, labels | Contracts |
| `events` | Disaster event CRUD/read, geometry, time window, status | Hazards, sources |
| `sources` | Registry, licence, cadence, health, attribution | — |
| `ingestion` | Adapters (GDACS/EONET/USGS/FIRMS), normalization, dedupe, scheduling | Sources, events |
| `alerts` | Draft, approve, deliver, audit, suppression | Events, notifications |
| `geo` | Admin boundaries, facilities, shelters, routes | Events |
| `analytics` | Read models for KPIs and trends | Events, incidents, tasks |
| `notifications` | Delivery adapters with simulation blocking | Alerts |

The existing `incidents`, `risk_engine`, `weather`, `rescue_coordination`, `auth`, and `core` modules remain and are linked, not replaced.

### 6.1 Contract additions

- `hazard_taxonomy.v1.json`
- `disaster_event.v1.json`
- `source_registry.v1.json`
- `source_record.v1.json`
- `alert.v1.json`
- `facility.v1.json` (hospital/shelter)
- `route.v1.json`
- `audit_event.v1.json`

Each must define provenance, timestamps (UTC), units, severity, confidence, and simulation markers.

### 6.2 Database direction

- Target PostGIS for event geometry and spatial queries; keep SQLite for local development with explicit limitations.
- New tables: `hazards`, `disaster_events`, `event_sources`, `source_records`, `alerts`, `alert_deliveries`, `facilities`, `shelters`, `resources`, `routes`, `subscriptions`.
- Keep `incidents` as the citizen evidence stream; add an optional `event_id` link.
- Add indexes for hazard + time + bbox; enforce unique source IDs.
- Migration must be additive and reversible; existing data preserved.

---

## 7. Migration path for the current clients

| Step | Action | Risk |
| --- | --- | --- |
| 1 | Extract shared UI primitives and tokens from `main-web` CSS | Low |
| 2 | Add router and app shell; move the current map screen under `/map` and `/incidents` | Medium |
| 3 | Introduce typed API client and query cache | Medium |
| 4 | Add Overview, Active Disasters, Data Sources with real event/source APIs | Medium |
| 5 | Add remaining pages as explicit disabled shells with reasons | Low |
| 6 | Retire the fixed Bengaluru map as the default view | Low |
| 7 | Fold rescue console routes into the shell or keep as a focused app | Medium |
| 8 | Extend mobile to navigation + multi-hazard + offline queue | High |

Do not attempt all 20 pages in one change. The shell and the first three real pages establish the pattern.

---

## 8. Non-goals for the near term

- No real alert delivery until approval, suppression, and audit exist.
- No machine-learning claims until a validated model and model card exist.
- No satellite imagery presented as live without timestamps, licensing, and ingestion.
- No hospital/shelter occupancy unless a verified source or field workflow exists.
- No global routing that ignores official closures and local authority instructions.
- No claim that missing data means safety.

---

## 9. Architecture risks

1. **Scope explosion:** 20 pages can absorb unlimited effort. Mitigate with real data for three pages and honest disabled states for the rest.
2. **Fake-data drift:** sample or aggregated data can leak into operational views. Mitigate with a single classification field and render-time enforcement.
3. **Map performance:** global point layers (FIRMS, USGS) can overwhelm a browser. Mitigate with clustering, server-side aggregation, and vector tiles.
4. **Provider quotas:** FIRMS and other feeds have quotas. Mitigate with server-side polling and caching.
5. **Source licensing:** attribution and redistribution must be resolved before publishing.
6. **Two-app duplication:** maintaining two React apps duplicates shell and design work. Decide the consolidation path early.
7. **SQLite/PostGIS divergence:** spatial behavior may differ. Test on PostgreSQL before claiming parity.
8. **Accessibility debt:** retrofitting after 20 pages is expensive. Bake it into primitives now.

---

## 10. Recommendation summary

- Adopt one web shell with the 20-page sidebar and route map above.
- Extract a shared design system and typed data layer before adding pages.
- Replace the fixed Bengaluru map with a global map abstraction (MapLibre preferred).
- Build the event/source backend before the monitoring pages.
- Keep the citizen reporting core and the Live/Demo split; add navigation, multi-hazard fields, offline queue, and evidence capture.
- Implement Showcase Mode as an offline, sample-labelled tour with disabled modules—not as a fake live backend.
- Keep the existing incident, verification, rescue, privacy, and audit behavior intact throughout.

No implementation is authorized by this document. Phase 1 scope and sequencing are in the [phase roadmap](resqnet-phase-roadmap-2026-10-30.md).
