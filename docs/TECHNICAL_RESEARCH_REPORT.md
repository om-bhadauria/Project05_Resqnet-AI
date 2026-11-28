# RESQNET-AI — Argos Atlas-Inspired GEOINT Architecture Research & Technical Audit

**Date:** 2026-11-17  
**Status:** Research and analysis only. No implementation, dependency, migration, environment, or deployment changes made.  
**Classification:** Internal architecture document

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Existing RESQNET-AI Architecture Audit](#2-existing-resqnet-ai-architecture-audit)
3. [ARGOS ATLAS Public Feature Inventory](#3-argos-atlas-public-feature-inventory)
4. [RESQNET vs ARGOS Feature Comparison](#4-resqnet-vs-argos-feature-comparison)
5. [Technology Comparison and Recommendations](#5-technology-comparison-and-recommendations)
6. [Free/Open Data Source Inventory](#6-freeopen-data-source-inventory)
7. [Proposed GEOINT Engine Architecture](#7-proposed-geoint-engine-architecture)
8. [Architecture and Data Flow Diagrams](#8-architecture-and-data-flow-diagrams)
9. [Database and API Change Recommendations](#9-database-and-api-change-recommendations)
10. [Integration Risks and Mitigation](#10-integration-risks-and-mitigation)
11. [Phased Implementation Roadmap](#11-phased-implementation-roadmap)
12. [Testing and Validation Strategy](#12-testing-and-validation-strategy)
13. [Final Technical Recommendations](#13-final-technical-recommendations)

---

## 1. Executive Summary

### 1.1 Purpose

This report conducts a deep technical and architectural assessment of the existing RESQNET-AI disaster-intelligence platform, using **ARGOS ATLAS** (https://argosatlas.com/) as a functional reference. The objective is to identify which capabilities and architectural ideas could make RESQNET-AI a powerful, practical disaster-intelligence and GEOINT platform—without cloning proprietary software, copying protected source code, or bypassing paid features.

### 1.2 Key Findings

**RESQNET-AI Current State (Phase 3A - READY WITH CONDITIONS):**
- **Fully implemented and working:** Modular FastAPI monolith with 55 routes across 11 modules; SQLite persistence with 19 tables; authentication with scrypt/HMAC tokens; role-based access (citizen/verifier/rescue_operator); incident lifecycle with verification workflow; official-source ingestion (GDACS, EONET, USGS) with 920 event records; weather context via Open-Meteo; rule-based point risk heuristic (flood-rules-v0.1); satellite catalog discovery foundation (CDSE, ASF, MPC) with AOI registration and metadata persistence; storage infrastructure at `F:\RESQNET-DATA` with capacity gates and checksums; MapLibre GL JS globe projection with terrain; Terra Draw AOI editing.
- **Partially implemented:** Satellite download (transport=None, returns 503); satellite processing (engine=None, jobs block at `processor_unavailable`); live weather/freshness verification pending; PostgreSQL integration testing pending.
- **Designed but not implemented:** Satellite imagery visualization; flood extent/depth rendering; 3D buildings; AI/ML risk models; notification delivery (SMS/push); offline citizen app queue; SOS workflow.
- **Placeholder/demo-only:** 4 synthetic risk polygons; demo incident fixtures; weather context marked as model data not observations.
- **Completely missing:** Real satellite imagery acquisition/processing; validated flood detection; 3D Tiles/LiDAR; production deployment; cross-app contract tests; CI pipeline.

**ARGOS ATLAS Observable Capabilities:**
- 200,000+ public traffic/web cameras from official portals (190+ countries)
- 17,000+ live flights via ADS-B with 3D models, military tagging, OFAC sanctions matching
- 21,000+ ships via AIS with dark-ship detection, OFAC sanctions, port congestion
- 16 active conflict frontlines with daily updates, 1,774 verified events with photo/video evidence
- AI intelligence: 399 geocoded news items, 221 risk zones, GDELT feed every 15 min, country instability indices
- 34,936 power plants, 47,927 airports, 4,072 data centers, 5,356 dams, submarine cables
- 1,594 VIPs, 4,123 companies with net worth, jets/yachts linked
- Live events: USGS earthquakes, NASA FIRMS fire hotspots, volcanoes, storms, WHO outbreaks
- Dual 2D/3D globe (CesiumJS-based) with real relief, 3D aircraft/ships/satellites
- Rich detail cards for every entity with cross-linking

### 1.3 Strategic Assessment

RESQNET-AI has a **solid, safety-critical foundation** with proper separation of predicted_risk, observed_incident, and verification_status. Its modular monolith, explicit data-honesty rules, and fail-closed design are superior to many "impressive demo" platforms. However, it lacks the **live situational awareness layers** that make Argos Atlas operationally useful: real-time camera feeds, ADS-B/AIS tracking, conflict frontlines, AI-driven news intelligence, and infrastructure mapping.

The highest-value opportunities for RESQNET-AI are:
1. **Satellite imagery visualization** (COG/tiles) — builds on existing catalog/discovery foundation
2. **Before/after flood extent comparison** — core disaster intelligence mission
3. **Live disaster event overlays** (FIRMS, USGS, GDACS) — already ingesting, need map visualization
4. **Administrative boundaries + population exposure** — for risk context
5. **Terrain-enhanced 2.5D visualization** — MapLibre already supports this

### 1.4 Critical Architectural Decisions Requiring Approval

| Decision | Impact | Recommendation |
|----------|--------|----------------|
| PostgreSQL/PostGIS migration | Enables spatial queries, required for production | **Approve** — Phase 3A closure condition |
| Satellite download transport selection | Determines which provider (CDSE/ASF/MPC) gets real imagery | **Defer to Phase 4A** — test each provider's download capability first |
| MapLibre vs CesiumJS for 3D | MapLibre is canonical; Cesium only if 3D Tiles/LiDAR needed | **Keep MapLibre canonical**; Cesium as optional Tier 2 analysis view |
| Building footprint data source | Requires licensed data; not free globally | **Pilot with open data first** (OSM, Microsoft Building Footprints) |
| Flood extent data contract | Must be defined before visualization | **Define in Phase 3B** with authoritative source |
| AI risk model governance | Requires validated data, explainability, human review | **Phase 3C only after Phase 3B data foundation** |

---

## 2. Existing RESQNET-AI Architecture Audit

### 2.1 Repository Structure

```
RESQNET-AI/
├── apps/
│   ├── citizen-mobile/          # Flutter Android (Live + Demo variants) — DEFERRED
│   ├── main-web/                # React/Vite public situation map (MapLibre)
│   └── rescue-dashboard/        # React/Vite verifier/rescue console (custom tile renderer)
├── backend/
│   ├── app/
│   │   ├── api/                 # HTTP boundary, 11 route modules
│   │   ├── incidents/           # Reports, evidence, verification, lifecycle
│   │   ├── risk_engine/         # Rule-based point assessment + synthetic polygons
│   │   ├── weather/             # Open-Meteo read-only adapter with cache
│   │   ├── satellite/           # AOI, catalog discovery, acquisition pairing, jobs
│   │   ├── rescue_coordination/ # Teams, tasks, assignments, audit
│   │   ├── notifications/       # .gitkeep only (planned)
│   │   ├── ingestion/           # Manual refresh: GDACS, EONET, USGS adapters
│   │   ├── events/              # Official disaster event repository
│   │   ├── hazards/             # Taxonomy and schemas
│   │   ├── sources/             # Source registry and metadata
│   │   ├── core/                # Config, DB, geo, time, freshness utilities
│   │   └── storage/             # File storage at F:\RESQNET-DATA with capacity gates
│   └── tests/                   # Backend tests (962 passed, 3 skipped)
├── shared/contracts/            # Versioned API/data contracts (JSON Schema)
├── tests/                       # Cross-app contract tests (.gitkeep only)
└── docs/                        # Architecture, roadmap, API contracts, phase reports
```

### 2.2 Backend Architecture — Module Capability Classification

| Module | Capability | Implementation Status | Evidence |
|--------|------------|----------------------|----------|
| **api** | HTTP boundary, auth, rate limiting, CORS, request ID | **Fully implemented** | `main.py`, `middleware.py`, `router.py` |
| **auth** | scrypt passwords, HMAC tokens, role guards, demo session | **Fully implemented** | `service.py`, `security.py`, 4 seeded demo accounts |
| **incidents** | CRUD, evidence upload (1 photo), verification workflow, audit, public projection with precision reduction | **Fully implemented** | `repository.py`, `schemas.py`, `evidence.py`, `public_view.py`, `timeline.py` |
| **risk_engine** | 4 synthetic polygons (demo), point heuristic (flood-rules-v0.1) with weather + incident evidence, provenance/freshness/confidence | **Partially implemented** — heuristic only, no ML, no validated model | `service.py` (570 lines), `schemas.py` |
| **weather** | Open-Meteo adapter, 60s TTL cache keyed to 3-decimal coords, stale/unavailable handling, attribution | **Fully implemented** (read-only) | `service.py`, `provider.py`, `cache.py` |
| **satellite** | AOI registration (validated), catalog discovery (CDSE/ASF/MPC), acquisition pairing, job lifecycle, storage metadata | **Partially implemented** — metadata only, no download, no processing | `service.py`, `provider.py`, `asf.py`, `registry.py`, `retrieval.py`, `jobs.py` |
| **ingestion** | Manual refresh only (POST /refresh), GDACS/EONET/USGS adapters, deduplication, single-flight guard, cooldown | **Fully implemented** | `service.py`, `refresh.py`, `registry.py`, provider adapters |
| **events** | 920 official event records (546 USGS, 204 EONET, 170 GDACS), all unverified, GeoJSON geometry | **Fully implemented** (ingestion + storage) | `repository.py`, `schemas.py`, DB verification |
| **rescue_coordination** | Teams, tasks, assignments, status transitions, audit, org-scoped | **Fully implemented** (demo data) | `repository.py`, `schemas.py` |
| **notifications** | Alert draft/approve endpoints only | **Placeholder** | `.gitkeep` only |
| **storage** | F:\RESQNET-DATA layout, capacity gates, atomic writes, SHA-256, manifests, recovery, retention | **Fully implemented** (infrastructure only) | `service.py`, `downloads.py`, `retention.py`, `config.py` |

### 2.3 Database Schema (SQLite — 19 Tables)

| Table | Purpose | Records (Demo) |
|-------|---------|----------------|
| `users` | Auth, roles, orgs | 4 seeded |
| `organizations` | Multi-tenant scoping | 1 demo |
| `incidents` | Citizen reports, verification, evidence ref | 4 demo |
| `incident_evidence` | Photo metadata (SHA-256, locator) | 0 |
| `incident_audit` | Lifecycle/verification transitions | 4+ |
| `disaster_events` | Official provider events (GDACS/EONET/USGS) | 920 |
| `event_sources` | Provider registry | 3 |
| `refresh_jobs` | Manual ingestion job tracking | 0 |
| `satellite_aois` | Analyst AOIs (org-scoped) | 0 |
| `satellite_products` | Catalog metadata (provider_product_id, footprint, etc.) | 0 |
| `satellite_acquisitions` | Baseline/event pairs (candidate status) | 0 |
| `satellite_processing_jobs` | Job lifecycle (queued/running/blocked/failed/succeeded) | 0 |
| `satellite_analysis_results` | Future processor results | 0 |
| `satellite_flood_extents` | Future flood extent polygons | 0 |
| `rescue_teams` | Org-scoped teams with capabilities | 3 demo |
| `rescue_tasks` | Incident-linked tasks | 3 demo |
| `rescue_assignments` | Team-task assignment history | 3 demo |
| `rescue_task_audit` | Task status transitions | 3+ |
| `alerts` | Draft/approve/delivery (simulation only) | 0 |

**Migration Status:** Alembic at revision 7 (0007_satellite_storage.py). PostgreSQL schema exists but **not connected or tested** — mandatory before production.

### 2.4 Frontend Architecture

#### Main Website (`apps/main-web`)
- **Map:** MapLibre GL JS v6.16 with globe projection (`setProjection({type: "globe"})`), sky atmosphere, Terrarium raster DEM + hillshade
- **Basemaps:** OSM raster, NASA GIBS Blue Marble, background color
- **Layers:** Event clusters, incident markers (privacy-reduced), AOI drawing (Terra Draw), selection halos
- **State:** React Context (`AppDataContext`, `OperatorSessionContext`), custom clustering (`lib/clusters.ts`)
- **Pages:** Overview (globe), Geospatial (Mercator workspace), Incidents, Events, Risk Analysis, Weather, Sources, Analytics, Operator
- **Mobile Globe:** Separate Vite build (`globe-module/`) → Flutter WebView via message protocol (500 event/incident cap)

#### Rescue Dashboard (`apps/rescue-dashboard`)
- **Map:** Custom Canvas 2D tile renderer (OSM tiles), Mercator projection, manual clustering
- **Layers:** Incidents + official events (separate toggle), cluster modals, severity bands
- **State:** Custom React hooks (`rescueState.ts`), disaster event utilities (`disasterEvents.ts`)
- **Views:** Operations (map + queue), Intelligence (event feed), Official Event Detail

**Duplication:** Two different map engines (MapLibre vs Canvas 2D), two clustering implementations, two marker systems. **Phase 3** plans shared desktop React map package extraction.

### 2.5 API Surface (55 Routes)

| Category | Routes | Auth | Notes |
|----------|--------|------|-------|
| Health/Version | 2 | Public | `/health`, `/version` |
| Auth | 2 | Public | `/auth/login`, `/auth/demo-session` |
| Incidents (public) | 2 | Public | Privacy-reduced projection |
| Incidents (citizen) | 4 | Citizen | Submit, evidence, mine |
| Incidents (verifier/operator) | 5 | Verifier/Operator | Review queue, timeline, verification, observed-status, audit |
| Risk | 2 | Public | Demo polygons + point heuristic |
| Weather | 1 | Public | Read-only context |
| Ingestion/Refresh | 4 | Public | Manual trigger, status, list, job detail |
| Satellite (public) | 1 | Public | `/satellite/provider` capability |
| Satellite (analyst) | 15 | Verifier/Operator | AOI, discovery, products, acquisitions, jobs, results, storage, download |
| Rescue | 7 | Operator | Teams, tasks, assignments, audit |
| Alerts | 3 | Coordinator/Approver | Draft, approve, list (stubs) |

### 2.6 Safety-Critical Design Rules (Enforced)

1. **Three-way separation:** `predicted_risk` ≠ `observed_incident` ≠ `verification_status` — distinct in storage, APIs, labels, UI
2. **Citizen report = unverified:** Submission starts at `unverified`; never auto-verifies
3. **No safety guarantees:** Low risk / missing data → "unknown" not "safe"
4. **Weather = model data:** Explicitly labeled `model_current`/`model_forecast`; never stored in incidents or risk
5. **Satellite metadata ≠ evidence:** Discovered product not evidence of flooding
6. **Simulation markers persist:** Demo data blocks real SMS downstream
7. **Server-side authorization + audit:** Required for verification, rescue, alerts, sensitive reads
8. **No frontend secrets:** All credentials server-side only

### 2.7 Identified Technical Debt / Gaps

| Area | Gap | Severity |
|------|-----|----------|
| PostgreSQL/PostGIS | Not connected/tested; required for spatial queries and production | **Critical** (Phase 3A closure) |
| Cross-app contract tests | `tests/` only has `.gitkeep` | **High** |
| CI pipeline | No `.github` or GitLab CI | **High** |
| Map engine duplication | Main-web (MapLibre) vs Rescue (Canvas 2D) | **Medium** (Phase 3) |
| Legacy Leaflet path | Unmounted but present in `App.tsx` | **Low** (remove after parity) |
| Orphaned `styles.css` | Separate cyan palette, no importer | **Low** (audit separately) |
| Satellite processor | `satellite_processing_engine = None` | **By design** (Phase 4C gate) |
| Satellite download | `satellite_download_transport = None` | **By design** (Phase 4B gate) |
| Notification delivery | No SMS/push/FCM implementation | **Planned** (Phase 6) |
| Flutter toolchain | Unavailable in workspace; APKs built 2026-10-30 | **Deferred** |

---

## 3. ARGOS ATLAS Public Feature Inventory

Based on observable functionality at https://argosatlas.com/ and https://argosatlas.com/map/ (publicly accessible).

| # | Feature | Observed Behavior | Evidence | Evidence Status | RESQNET Relevance | Independent Implementation Approach |
|---|---------|-------------------|----------|-----------------|-------------------|-------------------------------------|
| 1 | **Public Camera Layer** | 200,000+ traffic/web cameras from official portals (DOTs, city govts); 18,838 live video streams; searchable by city/highway/beach; favorites grid | Landing page, map layer toggle | Observed | **High** — situational awareness for floods, traffic, infrastructure | Aggregate public camera APIs (511NY, Caltrans, etc.); use HLS/MJPEG streams; cache thumbnails; respect ToS |
| 2 | **ADS-B Flight Tracking** | 17,000+ live flights; position/altitude/speed/heading; military tagging (145); OFAC-sanctioned matching (342); emergency squawk codes (7500/7600/7700); estimated course over oceans marked as estimated; airport arrivals/departures + live ATC audio | Landing page, map layer, flight cards | Observed | **Medium** — air evacuation, damage assessment, VIP tracking | OpenSky Network API (free tier), ADS-B Exchange; store positions; render as GeoJSON on map |
| 3 | **AIS Ship Tracking** | 21,000+ ships; dark-ship detection (AIS-off flagged); OFAC vessels (1,539); strait congestion (Gibraltar, Hormuz, Suez, Malacca, Panama); port arrivals/congestion; ship details (length, draught, cargo, destination) | Landing page, map layer, ship cards | Observed | **Medium** — maritime evacuation, port flooding, supply routes | AISHub, MarineTraffic API (free tier), or self-hosted AIS receiver; filter by region |
| 4 | **Conflict Frontlines** | 16 active frontlines with line of contact, pressure teeth, initiative; daily updates; 1,774 verified events (90 days) with photo/video; GeoConfirmed attribution; military HQs, strategic resources, posture | Landing page, map layer, event cards | Observed | **Low** — not RESQNET mission (disaster intelligence) | UCDP data, GeoConfirmed API; but outside scope |
| 5 | **AI Intelligence / News Geocoding** | 399 geolocated news items (0-10 severity); 221 risk zones; GDELT feed every 15 min; country instability index (0-100); World Bank indicators; AI chat (DISTRICT) drives map | Landing page, intelligence panel, country cards | Observed | **High** — disaster news intelligence, risk zones | GDELT API (free), custom geocoder, rule-based risk zones; LLM for summarization (local or API) |
| 6 | **Critical Infrastructure** | 34,936 power plants (nuclear/wind/solar/hydro/gas); 47,927 airports; 1,081 ports; 4,072 data centers; 5,356 dams; submarine cables with dependency mapping; nuclear facilities + radiation stations | Landing page, infrastructure layer, cable cards | Observed | **High** — infrastructure vulnerability, cascade effects | OpenStreetMap (power plants, airports, ports), Global Power Plant Database, Submarine Cable Map; import to PostGIS |
| 7 | **VIP/Company Tracking** | 1,594 people (Forbes net worth); 4,123 companies at HQ; jets/yachts linked (gold on map); company cards with charts, news, material events | Landing page, VIP layer, company/yacht cards | Observed | **None** — outside disaster intelligence scope | Not recommended |
| 8 | **Live Events Layer** | USGS earthquakes, NASA FIRMS fire hotspots, volcanoes, storms; hurricane cone + 5-day forecast; WHO outbreaks (6 active); nearby cameras/flights/ships context; satellite before/after for some disasters; ISS/satellite passes | Landing page, events layer, event cards | Observed | **Critical** — core disaster intelligence | Already ingesting USGS/GDACS/EONET; add FIRMS, NOAA hurricane, WHO; visualize on map with provenance |
| 9 | **2D/3D Globe Toggle** | Same data on 2D map (performant) and 3D globe (CesiumJS: real relief, 3D models, first-person); 3D ships, aircraft, satellites, ISS | Landing page comparison images, map toggle | Observed | **Medium** — 3D terrain helps flood visualization | MapLibre globe + terrain (current); CesiumJS only if 3D Tiles/LiDAR needed (Tier 2) |
| 10 | **Rich Detail Cards** | Every entity (country, camera, flight, ship, event, frontline, cable, person, company) has card with live data, cross-links to related entities | Landing page, map interaction | Observed | **High** — provenance, context, drill-down | Build reusable card components with tabs: Overview, Provenance, Related, Actions |
| 11 | **Universal Search** | Type city, ship, registration, person → jump to entity on map | Landing page, map | Observed | **Medium** — fast navigation | Elasticsearch/Meilisearch or PostGIS text search; debounced API |
| 12 | **Case Files / Before-After** | Major events told on map with evidence and before/after imagery (e.g., Bhote Koshi outburst flood) | Landing page, blog references | Documented | **High** — flood extent comparison | Sentinel-1/2 before/after pairs → change detection → flood extent polygons |
| 13 | **Convergences** | Areas where 3+ event types coincide in 24h → signal of major situation | Landing page | Documented | **Medium** — multi-hazard correlation | Spatial-temporal join in PostGIS; alert on convergence |
| 14 | **Cyber Threat Layer** | Active attack servers, intrusion groups by country, internet outages | Landing page | Documented | **Low** — not disaster intelligence | Not recommended for Phase 3 |
| 15 | **Weather/Satellite/Relief Views** | Cloud overlay, full weather on cards (feels like, rain, gusts, visibility), satellite or relief basemap | Landing page, FAQ | Observed | **High** — context for disaster ops | Open-Meteo (current), NASA GIBS/GOES for satellite, Terrarium/Mapzen for relief |
| 16 | **"What's Here?" Click Query** | Click anywhere → shows entities at that location; cards show nearby | Landing page | Observed | **Medium** — exploration | MapLibre `queryRenderedFeatures` + reverse geocode |
| 17 | **Favorites Grid** | Saved cameras opened together in grid view | Landing page | Observed | **Low** — citizen convenience | LocalStorage + grid component |
| 18 | **Control Tower Audio** | Live ATC audio for major airports while watching planes | Landing page | Observed | **Low** — aviation niche | LiveATC.net API (if permitted) |
| 19 | **Satellite/Launch Tracking** | ISS passes, satellite tracking, launch milestones/replay | Landing page | Observed | **Low** — niche | Celestrak TLE data, SpaceX/NASA launch APIs |
| 20 | **Financial Markets** | 15,583 stocks/ETFs/commodities/crypto live; linked to companies; exchanges with central banks | Landing page | Observed | **None** — outside scope | Not recommended |

---

## 4. RESQNET vs ARGOS Feature Comparison

### 4.1 Capability Matrix

| Capability Category | RESQNET-AI Status | ARGOS ATLAS | Gap | Priority for RESQNET |
|---------------------|-------------------|-------------|-----|---------------------|
| **Incident Reporting** | ✅ Citizen submission, evidence, verification workflow | ❌ Not a feature | RESQNET leads | — |
| **Verification Workflow** | ✅ Org-scoped review queue, transitions, audit | ❌ Not a feature | RESQNET leads | — |
| **Rescue Coordination** | ✅ Teams, tasks, assignments, audit | ❌ Not a feature | RESQNET leads | — |
| **Official Disaster Events** | ✅ GDACS/EONET/USGS ingestion (920 records) | ✅ USGS, FIRMS, volcanoes, storms, WHO | Visualization only | **High** — map layers |
| **Weather Context** | ✅ Open-Meteo read-only, cache, attribution | ✅ Weather cards, cloud overlay, satellite view | Basemap integration | **Medium** |
| **Risk Assessment** | ⚠️ Rule-based point heuristic + 4 synthetic polygons | ✅ AI risk zones (221), country instability index | Validated model, spatial risk | **High** — Phase 3C |
| **Satellite Intelligence** | ⚠️ Catalog discovery only (AOI, metadata, jobs) | ✅ Before/after imagery, case files | Imagery download, processing, visualization | **Critical** — Phase 3B/4 |
| **Live Camera Feeds** | ❌ None | ✅ 200,000+ cameras | Entire capability | **Medium** — Phase 4+ |
| **Flight Tracking (ADS-B)** | ❌ None | ✅ 17,000+ flights, 3D models, military | Entire capability | **Low** — niche |
| **Ship Tracking (AIS)** | ❌ None | ✅ 21,000+ ships, dark detection | Entire capability | **Low** — niche |
| **Conflict Frontlines** | ❌ None | ✅ 16 frontlines, verified events | Entire capability | **None** — out of scope |
| **AI News Intelligence** | ❌ None | ✅ GDELT geocoding, risk zones, AI chat | Entire capability | **High** — Phase 3C+ |
| **Infrastructure Mapping** | ❌ None | ✅ Power plants, ports, cables, dams | Entire capability | **High** — Phase 3B |
| **2D/3D Visualization** | ⚠️ MapLibre globe + 2.5D terrain | ✅ Dual 2D (performant) / 3D (Cesium, real 3D) | 3D buildings, 3D Tiles, true 3D | **Medium** — MapLibre first |
| **Rich Entity Cards** | ⚠️ Basic popups only | ✅ Full cards with cross-links, tabs | Component library | **High** — shared design system |
| **Universal Search** | ❌ None | ✅ City, ship, registration, person | Search backend + UI | **Medium** |
| **Before/After Comparison** | ❌ None | ✅ Case files, satellite before/after | Processing pipeline | **Critical** — Phase 3B |
| **Multi-hazard Convergence** | ❌ None | ✅ 3+ event types in 24h | Spatial-temporal analysis | **Medium** — PostGIS |
| **Provenance/Attribution** | ✅ Explicit on all data | ✅ Per-source on cards | UI presentation | **High** — design system |
| **Simulation/Demo Markers** | ✅ Persistent `is_demo`/`is_simulated` | ❌ Not visible | RESQNET leads | — |

### 4.2 Classification Summary

| Classification | RESQNET Capabilities | Action |
|----------------|---------------------|--------|
| **Fully implemented & working** | Auth, incidents, verification, rescue, ingestion, weather, satellite catalog, storage infra, MapLibre globe | **Preserve & extend** |
| **Partially implemented** | Risk engine (heuristic only), satellite (metadata only), map (dual engines) | **Complete in Phase 3** |
| **Designed but not implemented** | Satellite download, processing, flood extents, notifications, AI risk | **Phase 3B/3C/3D gates** |
| **Placeholder/demo-only** | 4 synthetic risk polygons, demo incidents, weather=model data | **Replace with real data** |
| **Completely missing** | Camera feeds, ADS-B, AIS, conflict, VIP, infrastructure, news AI, before/after, convergence, search | **Evaluate & prioritize** |
| **Unnecessary for RESQNET** | Conflict frontlines, VIP/company tracking, financial markets, cyber threats, ATC audio, launch tracking | **Do not implement** |

### 4.3 Prioritized High-Value Features for RESQNET

| Rank | Feature | Disaster Response Value | Technical Feasibility | Free Data Available | Implementation Complexity |
|------|---------|------------------------|----------------------|---------------------|--------------------------|
| 1 | **Satellite imagery visualization (COG/tiles)** | Before/after flood comparison | High (MapLibre supports COG) | Sentinel-2 L2A via CDSE/MPC | Medium |
| 2 | **Flood extent polygons (vector tiles)** | Observed inundation mapping | High (PostGIS + vector tiles) | Derived from Sentinel-1 processing | High (needs processor) |
| 3 | **Live disaster event map layers** | Real-time situational awareness | High (already ingesting) | USGS, GDACS, EONET, FIRMS | Low |
| 4 | **Administrative boundaries + population** | Exposure estimation, evacuation planning | High (PostGIS) | OSM, GADM, WorldPop | Medium |
| 5 | **Infrastructure vulnerability layer** | Cascade failure analysis | Medium (data licensing) | OpenStreetMap, Global Power Plant DB | Medium |
| 6 | **AI news geocoding + risk zones** | Early warning, context | Medium (GDELT free) | GDELT, GDACS | High (NLP pipeline) |
| 7 | **Terrain-enhanced 2.5D (exaggeration, slope)** | Flood depth context | High (MapLibre + Terrarium) | Terrarium, AWS Terrain Tiles | Low |
| 8 | **Before/after swipe comparison** | Damage assessment | High (MapLibre dual layers) | Sentinel-2 pairs | Medium |
| 9 | **Universal entity search** | Fast navigation | Medium (PostGIS/Meilisearch) | OSM names, provider IDs | Medium |
| 10 | **Rich detail cards with provenance** | Evidence-based decisions | High (React components) | Existing metadata | Medium |

---

## 5. Technology Comparison and Recommendations

### 5.1 Mapping and Visualization

| Criterion | MapLibre GL JS | CesiumJS | deck.gl | Three.js |
|-----------|----------------|----------|---------|----------|
| **Globe/Earth** | Globe projection mode | True 3D geocentric globe | Overlay on base map | Custom |
| **Terrain** | Raster DEM + hillshade | Quantized-mesh, sampling | Via base map | Custom mesh |
| **3D Buildings** | `fill-extrusion` from footprints | 3D Tiles / batched models | Extruded polygons | Custom |
| **3D Tiles / LiDAR** | No native (custom layer possible) | **Native** | Some loaders | Custom |
| **Flood Extent** | GeoJSON fill/line, raster overlay | GeoJSON/imagery/clipping | Polygon/raster | Custom |
| **Flood Volume** | No | Possible (custom) | Possible (custom) | Possible (high effort) |
| **AOI Editing** | Terra Draw (existing) | Custom | Custom | Custom |
| **Existing Integration** | **High** (main-web + mobile) | None | None | None |
| **Bundle/GPU Cost** | Moderate | High | Moderate-High | Depends |
| **Mobile WebView** | Workable | Heavy | Workable | Heavy |
| **Credentials** | Current sources keyless | Some assets need ion token | Depends | None |
| **License** | BSD-2-Clause | Apache-2.0 | MIT | MIT |
| **Best Role** | **Operational map + near-term 3D** | Dedicated 3D analysis | Data-dense overlays | Bespoke 3D |

**Recommendation:** **Keep MapLibre GL JS as canonical** (per `GEOSPATIAL_3D_ARCHITECTURE.md`). Add CesiumJS **only** if native 3D Tiles, LiDAR, clipping planes, or true geocentric analysis become funded requirements. Isolate Cesium in separate analysis route.

### 5.2 Spatial Database and Geospatial Infrastructure

| Technology | Purpose | RESQNET Need? | Advantages | Disadvantages | Infrastructure | Cost/License |
|------------|---------|---------------|------------|---------------|----------------|--------------|
| **PostGIS** | Spatial SQL, indexes, geometry ops | **YES** — mandatory for production | Mature, SQL-native, raster + vector, topology | Requires PostgreSQL | Add to Render PostgreSQL | Free (PostgreSQL) |
| **GeoServer** | WMS/WFS/WMTS publishing | **NO** — overkill for monolith | Standards-compliant, styling (SLD) | Java servlet, complex config | Separate service | Free (GPL) |
| **TiTiler** | Dynamic COG tiling, STAC API | **YES** — for satellite imagery | FastAPI-native, COG/STAC first, serverless-friendly | Younger, less battle-tested | Container or Lambda | Free (BSD) |
| **GDAL** | Raster/vector translation, processing | **YES** — for satellite processing | Comprehensive format support, CLI + Python | Complex API, large | Library in processor | Free (MIT/X11) |
| **Rasterio** | Pythonic raster I/O | **YES** — for processing scripts | NumPy integration, windowed reading | Less format support than GDAL | Library in processor | Free (BSD) |
| **STAC** | Spatiotemporal catalog standard | **YES** — for satellite metadata | Interoperable, growing ecosystem | Spec evolving | JSON API | Free (Apache-2) |
| **COG (Cloud Optimized GeoTIFF)** | Cloud-native raster format | **YES** — for satellite imagery | HTTP range requests, partial reads | Requires COG conversion | Object storage + HTTP | Free (GeoTIFF) |
| **PMTiles** | Archived vector tiles (single file) | **MAYBE** — for static layers | Single file, HTTP range, no server | Write-once, no dynamic updates | Static hosting | Free (BSD) |

**Recommendation:**
- **PostGIS** — **Required**. Enable in PostgreSQL migration (Phase 3A closure condition).
- **TiTiler** — **Adopt for satellite imagery serving**. FastAPI-native, handles COG → tiles on demand. Deploy as internal service or library.
- **GDAL + Rasterio** — **Use in satellite processor** (Phase 4C). Python scripts for SAR processing, change detection, flood extent extraction.
- **STAC** — **Adopt for satellite metadata**. Already using STAC-like structures; formalize for interoperability.
- **COG** — **Required format** for satellite imagery storage and serving.
- **PMTiles** — **Evaluate for static layers** (admin boundaries, infrastructure) to avoid tile server.
- **GeoServer** — **Do not adopt**. TiTiler + PostGIS + MapLibre vector tiles covers publishing needs with less complexity.

### 5.3 Satellite Processing Stack (Phase 4C)

| Component | Options | Recommendation |
|-----------|---------|----------------|
| **SAR Processing** | SNAP/GPT, pyroSAR, custom GDAL/Rasterio | **pyroSAR** (Python, Sentinel-1 GRD focused, SNAP wrapper) or **custom Rasterio** for transparency |
| **Change Detection** | Log-ratio, CVA, deep learning (Sen1Floods11) | **Log-ratio + thresholding** first (interpretable); evaluate ML later |
| **Flood Extent Extraction** | Thresholding, Otsu, permanent water mask (JRC GSW) | **Otsu + JRC GSW mask** → vectorize → PostGIS |
| **Orchestration** | Celery, RQ, Argo, Temporal | **RQ (Redis Queue)** — simple, FastAPI-compatible, in-monolith |
| **Compute** | Local GPU, cloud batch, serverless | **Local GPU** for Phase 4C pilot; evaluate cloud batch for scale |

---

## 6. Free/Open Data Source Inventory

### 6.1 Satellite and Earth Observation

| Provider | Data Type | Coverage | Resolution | Update Frequency | Access | Auth | License | Free Limits | Commercial Restrictions | Reliability | RESQNET Use |
|----------|-----------|----------|------------|------------------|--------|------|---------|-------------|------------------------|-------------|-------------|
| **Copernicus Sentinel-1 (GRD)** | SAR (C-band) | Global | 10-20m | 6-12 days (dual satellite) | CDSE Catalog API (STAC), ASF | CDSE: OAuth2; ASF: None | Free, full, open | Unlimited catalog search; download requires Earthdata Login for ASF | None for non-commercial; commercial use allowed with attribution | High (ESA operated) | Flood detection (SAR penetrates clouds), change detection |
| **Copernicus Sentinel-2 (L2A)** | Optical (13 bands) | Global | 10-60m | 5 days (dual satellite) | CDSE Catalog API, MPC STAC | CDSE: OAuth2; MPC: None | Free, full, open | Unlimited catalog search | Same as S-1 | High | Flood extent (water indices), burn area, vegetation change |
| **NASA Earthdata (Harmony, CMR)** | Multi-mission | Global | Various | Near-real-time | CMR API, Harmony | Earthdata Login | Open (varies by dataset) | Rate limits apply | Attribution required | High | Supplementary data (MODIS, VIIRS, SMAP) |
| **ASF DAAC** | Sentinel-1 GRD, ALOS, RADARSAT | Global (focus Arctic) | 10-100m | As acquired | ASF Search API (param) | None for search; Earthdata for download | Open | 200 results/request max | Earthdata Login for download | High | Sentinel-1 discovery (already integrated) |
| **Microsoft Planetary Computer (MPC)** | Sentinel-1/2, Landsat, NAIP, etc. | Global | Various | As ingested | STAC API | None (public); SAS for assets | Open (varies) | Generous public access | Attribution; no bulk resale | High (Azure-backed) | Sentinel-1/2 discovery, COG access (Phase 2B.2C) |

**Critical Distinction:** Metadata discovery (catalog search) ≠ Imagery download ≠ Image processing ≠ Visualization. RESQNET has **discovery only** (Phase 2A/2B). Download requires Phase 4B gate; processing requires Phase 4C gate.

### 6.2 Disaster and Event Data

| Provider | Data Type | Coverage | Resolution | Update Frequency | Access | Auth | License | Free Limits | RESQNET Use |
|----------|-----------|----------|------------|------------------|--------|------|---------|-------------|-------------|
| **GDACS** | Multi-hazard events (EQ, TC, FL, VO, WF, DR, TS) | Global | Point + bbox | ~6 min (RSS) | RSS 2.0 XML | None | Attribution + JRC disclaimer | Unlimited | Already ingesting (170 records) |
| **NASA EONET** | Natural events (floods, fires, quakes, storms, volcanoes) | Global | Point + geometry | Not documented | REST API (v3) | None | Not documented | 200 events/request | Already ingesting (204 records) |
| **USGS Earthquake** | Earthquakes (real-time) | Global | Point + magnitude | ~1 min | GeoJSON feeds | None | Public domain | Unlimited | Already ingesting (546 records) |
| **NASA FIRMS** | Fire hotspots (MODIS/VIIRS) | Global | 375m-1km | Near-real-time (hourly) | WMS, CSV, API | MAP_KEY (free) | Open | 10,000 req/day (API) | **Add for live fire layer** |
| **NOAA NHC** | Hurricanes, tropical cyclones | Global tropics | Track + cone | 6-hourly + advisories | GIS/KML/GeoJSON | None | Public domain | Unlimited | **Add for cyclone tracking** |
| **WHO** | Disease outbreaks | Global | Point + metadata | As reported | API / RSS | None | Open | Unlimited | **Add for health events** (6 active) |

### 6.3 Weather

| Provider | Data Type | Coverage | Resolution | Update Frequency | Access | Auth | License | Free Limits | RESQNET Use |
|----------|-----------|----------|------------|------------------|--------|------|---------|-------------|-------------|
| **Open-Meteo** | Current, forecast, historical | Global | 1-11km | 15 min - 1 hour | REST API | None | CC BY 4.0 | 10,000 req/day | **Already integrated** (read-only context) |
| **OpenWeatherMap** | Current, forecast, alerts | Global | 1-3km | 10 min | REST API | API Key | CC BY 4.0 (free tier) | 1,000 req/day (free) | Alternative if Open-Meteo insufficient |
| **NOAA NWS** | Alerts, radar, forecast | US | Various | Real-time | API, CAP | None | Public domain | Unlimited | US-specific alerts |

### 6.4 Geographic Data

| Provider | Data Type | Coverage | Resolution | Access | License | RESQNET Use |
|----------|-----------|----------|------------|--------|---------|-------------|
| **OpenStreetMap** | Roads, buildings, boundaries, POIs, waterways | Global | Vector (node/way/relation) | Overpass API, planet extracts, tile servers | ODbL 1.0 | Basemap, building footprints, admin boundaries, infrastructure |
| **Natural Earth** | Admin boundaries (country, state, province), rivers, lakes | Global | 1:10m, 1:50m, 1:110m | Direct download | Public domain | Admin boundaries for mapping, low-res fallback |
| **GADM** | Admin boundaries (levels 0-5) | Global | High-res vector | Download (registration) | Academic/non-commercial | Detailed admin boundaries |
| **WorldPop** | Population density, demographics | Global | 100m - 1km | Download | CC BY 4.0 | Exposure estimation, evacuation planning |
| **JRC Global Surface Water** | Permanent/seasonal water, transitions | Global | 30m (Landsat) | Download, Earth Engine | CC BY 4.0 | Permanent water mask for flood detection |
| **Microsoft Building Footprints** | Building polygons | 50+ countries | Vector | Download, API | MIT / ODbL | 3D buildings (fill-extrusion) |
| **Global Power Plant Database** | Power plants (type, capacity, fuel) | Global | Point | Download | CC BY 4.0 | Infrastructure vulnerability |
| **Submarine Cable Map** | Cable routes, landing points | Global | Vector | Download | Various | Internet infrastructure dependency |

---

## 7. Proposed GEOINT Engine Architecture

### 7.1 Core Design Principles

1. **Reusable across workflows** — Satellite intelligence, disaster intelligence, geospatial analysis, operational intelligence
2. **Data honesty** — Predicted/observed/verified separation at every layer
3. **Fail closed** — Missing credentials/data → explicit unavailable state
4. **Provenance first** — Every output carries source, method, freshness, confidence, limitations
5. **Modular monolith** — Domain boundaries in-process; extract only when observed need justifies
6. **Open standards** — STAC, COG, OGC APIs, GeoJSON, PostGIS

### 7.2 Engine Capabilities

#### A. Satellite Intelligence

| Capability | Data Required | Processing | Backend | Frontend | Database | API | Dependencies | Complexity |
|------------|---------------|------------|---------|----------|----------|-----|--------------|------------|
| **Satellite imagery visualization** | Sentinel-2 L2A COGs | COG → tiles (TiTiler) | Tile endpoint, auth proxy | MapLibre raster layer + acquisition metadata panel | `satellite_products` (storage locator) | `GET /satellite/tiles/{z}/{x}/{y}` | CDSE/MPC download, TiTiler | Medium |
| **Before/after comparison** | Paired Sentinel-2 acquisitions | Swipe/split view | Acquisition pairing API | Dual-layer MapLibre with swipe control | `satellite_acquisitions` + products | `POST /satellite/compare` | Sentinel-2 download | Medium |
| **Flood extent detection** | Sentinel-1 GRD (pre/post) | SAR change detection → vector polygons | Processing job (async), result storage | Vector tile layer + confidence styling | `satellite_analysis_results`, `satellite_flood_extents` | `GET /satellite/extents` | pyroSAR/GDAL, JRC GSW mask | High |
| **Burn area identification** | Sentinel-2 L2A (pre/post) | dNBR → vector polygons | Processing job | Vector tile layer | Same as flood | Same | GDAL/Rasterio | Medium |
| **Vegetation/land-cover change** | Sentinel-2 time series | NDVI/EVI trends | Batch analysis | Time-series chart + map | New table | New endpoint | Time-series DB (TimescaleDB?) | High |
| **Terrain analysis** | DEM (Copernicus DEM 30m) | Slope, aspect, flow accumulation | Pre-computed rasters | Hillshade, slope overlay | Raster in PostGIS or COG | Tile endpoint | Copernicus DEM download | Medium |
| **Historical imagery comparison** | Multi-temporal Sentinel-2 | Time-series stack | Archive query + visualization | Timeline slider + map | `satellite_products` (time range) | `GET /satellite/timeline` | MPC STAC time filtering | Medium |
| **Acquisition metadata** | Catalog search results | Already implemented | `SatelliteService.discover()` | Product list + detail cards | `satellite_products` | Existing endpoints | **Done** (Phase 2A/2B) | — |

#### B. Disaster Intelligence

| Capability | Data Required | Processing | Backend | Frontend | Database | API | Dependencies | Complexity |
|------------|---------------|------------|---------|----------|----------|-----|--------------|------------|
| **Earthquake overlays** | USGS GeoJSON (ingested) | Real-time filter, clustering | `EventRepository` + MapLibre source | Event layer + cluster + detail card | `disaster_events` | Existing `/events` + GeoJSON | **Already ingesting** | Low |
| **Flood event visualization** | GDACS flood events + satellite extents | Correlation | Spatial join (PostGIS) | Combined layer | `disaster_events` + `satellite_flood_extents` | New endpoint | PostGIS + satellite results | Medium |
| **Cyclone tracking** | NOAA NHC best track + forecast cone | Cone geometry generation | Scheduled fetch (Phase 6) | Track line + cone + advisory cards | New table | New endpoint | NOAA NHC API | Medium |
| **Wildfire monitoring** | NASA FIRMS hotspots + perimeter | Hotspot clustering, perimeter growth | FIRMS ingestion + processing | Hotspot clusters + perimeter | New tables | New endpoint | FIRMS API + processing | Medium |
| **Weather overlays** | Open-Meteo + radar (optional) | Interpolation to tiles | Weather service + tile cache | Raster overlay (clouds, precip) | Cache only | Tile endpoint | Open-Meteo + optional radar | Medium |
| **Disaster event timelines** | All event sources | Temporal aggregation | Timeline API | Timeline component | `disaster_events` | Existing `/events` + timeline | **Partial** | Low |
| **Geographic risk visualization** | Hazard layers + exposure | Multi-criteria overlay | Risk engine (Phase 3C) | Risk zones + confidence | New tables | `/risk/zones` | Validated model | High |

#### C. Geospatial Analysis

| Capability | Data Required | Processing | Backend | Frontend | Database | API | Dependencies | Complexity |
|------------|---------------|------------|---------|----------|----------|-----|--------------|------------|
| **Administrative boundaries** | GADM / OSM boundaries | Import → PostGIS | Ingestion script | Boundary overlay + labels | New table (PostGIS geometry) | `/geo/boundaries` | PostGIS | Low |
| **Spatial queries** | PostGIS | ST_Intersects, ST_DWithin, etc. | Repository methods | Map-driven queries | PostGIS | `/geo/query` | PostGIS | Low |
| **Geographic filtering** | Any geometry | Bbox, polygon, radius | API params + PostGIS | Map filters | Any | Existing bbox filter | PostGIS | Low |
| **Distance calculations** | Points + PostGIS | ST_Distance, haversine | Service methods | Distance tool | Any | New endpoint | PostGIS | Low |
| **Incident-to-event association** | Incidents + events | Spatiotemporal join (2km, 180min) | `RiskEngine.build_incident_evidence` | Already in point risk | `incidents` + `disaster_events` | Existing point risk | **Already implemented** | — |
| **Time-series analysis** | Temporal event data | Windowed aggregation | Analytics service | Charts + map animation | `disaster_events` (time) | New endpoint | TimescaleDB or native | Medium |
| **Raster/vector processing** | COG + vector | GDAL/Rasterio + PostGIS | Processing jobs | Result layers | Processing results | Job endpoints | Phase 4C processor | High |

#### D. Operational Intelligence

| Capability | Data Required | Processing | Backend | Frontend | Database | API | Dependencies | Complexity |
|------------|---------------|------------|---------|----------|----------|-----|--------------|------------|
| **Incident visualization** | Incidents (privacy-reduced) | Already implemented | `IncidentRepository.list_public()` | MapLibre incident layer | `incidents` | `/incidents` (public) | **Done** | — |
| **Verified/unverified distinction** | Verification status | Already implemented | Verification workflow | Color-coded chips + badges | `incidents.verification_status` | Review queue | **Done** | — |
| **Affected-area mapping** | Flood extents + admin boundaries | Intersection | Spatial query | Affected area panel | `satellite_flood_extents` + boundaries | New endpoint | PostGIS + flood extents | Medium |
| **Risk-zone visualization** | Risk assessments | Rule-based (v0.1) → ML (v1.0) | Risk engine | Risk polygons + confidence | `risk_assessments` (future) | `/risk/assessments` | Phase 3C model | High |
| **Evidence provenance** | All data sources | Metadata tracking | Audit fields on every table | Provenance panel | `*_provenance` fields | All detail endpoints | **Partial** | Low |
| **Rescue-operation geographic context** | Tasks + incidents + events + infrastructure | Spatial joins | Rescue coordination + geo | Operations map | `rescue_tasks` + geo | `/rescue/map` | PostGIS | Medium |

### 7.3 Implementation Phasing: Immediate vs Future

| Capability | Can Implement Now (with existing data/infra) | Requires Future Data/Infra |
|------------|-----------------------------------------------|----------------------------|
| Disaster event map layers (USGS, GDACS, EONET) | ✅ Yes — already ingested | — |
| Weather overlay (clouds, precip) | ⚠️ Partial — need tile service | Open-Meteo raster tiles or radar |
| Admin boundaries | ✅ Yes — import OSM/GADM | — |
| Satellite imagery visualization | ❌ No — need download (Phase 4B) + TiTiler | Sentinel-2 COGs, TiTiler deployment |
| Flood extent detection | ❌ No — need processor (Phase 4C) | Sentinel-1 GRD, pyroSAR, JRC GSW |
| Before/after comparison | ❌ No — need paired imagery | Sentinel-2 pairs, download |
| Infrastructure layers | ✅ Yes — import OSM/Global Power Plant DB | — |
| AI news geocoding | ❌ No — need NLP pipeline | GDELT feed, geocoder, LLM |
| 3D buildings | ❌ No — need licensed footprints | Microsoft Building Footprints / OSM |
| Convergence detection | ⚠️ Partial — need PostGIS | PostGIS migration |

---

## 8. Architecture and Data Flow Diagrams

### 8.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                            CLIENTS                                           │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────────────────┐  │
│  │ Citizen App  │  │   Main Website   │  │      Rescue Dashboard        │  │
│  │  (Flutter)   │  │   (React/Vite)   │  │      (React/Vite)            │  │
│  │  - Report    │  │  - Public Map    │  │  - Verifier Queue            │  │
│  │  - Demo      │  │  - Risk/Weather  │  │  - Rescue Ops Map            │  │
│  └──────┬───────┘  └────────┬─────────┘  └──────────────┬───────────────┘  │
│         │                   │                          │                    │
│         └───────────────────┼──────────────────────────┘                    │
│                             ▼                                               │
│                    ┌─────────────────┐                                     │
│                    │   HTTPS /api/v1 │                                     │
│                    └────────┬────────┘                                     │
└─────────────────────────────│─────────────────────────────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        FASTAPI MODULAR MONOLITH                              │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────┐  │
│  │   api    │ │incidents │ │risk_eng  │ │ satellite│ │ rescue_coord     │  │
│  │ boundary │ │  reports │ │ heuristic│ │ catalog  │ │ teams/tasks      │  │
│  └──────────┘ └──────────┘ └──────────┘ └────┬─────┘ └──────────────────┘  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌─────▼──────┐ ┌────────────────┐  │
│  │ ingestion│ │ weather  │ │  events  │ │  storage   │ │ notifications  │  │
│  │  manual  │ │ read-only│ │ official │ │ F:\RESQNET │ │  (planned)     │  │
│  └──────────┘ └──────────┘ └──────────┘ └────────────┘ └────────────────┘  │
│                                                                             │
│  ┌──────────────────────────────────────────────────────────────────────┐  │
│  │                      CORE: Config, DB, Geo, Time, Auth               │  │
│  └──────────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────┬─────────────────────────────────────┘
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                        DATA LAYER                                            │
│  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────────────────┐  │
│  │  SQLite (dev)   │  │ PostgreSQL+     │  │  F:\RESQNET-DATA            │  │
│  │  (Phase 3A)     │  │ PostGIS (prod)  │  │  /incoming, /raw, /work,    │  │
│  │  19 tables      │  │ (pending)       │  │  /derived, /outputs,        │  │
│  │  962 tests pass │  │  Alembic v7     │  │  /manifests, /logs,         │  │
│  └─────────────────┘  └─────────────────┘  │  /quarantine, /backups,     │  │
│                                             │  /.trash, /.instance.lock   │  │
│                                             └─────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────────┘
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                      EXTERNAL PROVIDERS (Read-Only Adapters)                │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐          │
│  │  GDACS   │ │  EONET   │ │  USGS    │ │Open-Meteo│ │ CDSE/ASF │          │
│  │   RSS    │ │  REST    │ │ GeoJSON  │ │  REST    │ │  STAC    │          │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └────┬─────┘          │
│                                                          ┌────▼─────┐       │
│                                                          │  MPC     │       │
│                                                          │  STAC    │       │
│                                                          └──────────┘       │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 8.2 Satellite Processing Workflow (Phase 4C)

```
ANALYST (Verifier/Operator)
    │
    ▼
POST /satellite/aois  ───▶  Validate ring, bbox, area (0.01-20,000 km²)
    │
    ▼
POST /satellite/discovery  ───▶  Search CDSE/ASF/MPC catalog (STAC)
    │                              Store metadata in satellite_products
    ▼
POST /satellite/acquisitions  ───▶  Pair baseline + event (same collection, ≤90 days)
    │                              Status: candidate (metadata-only flags)
    ▼
POST /satellite/jobs  ───▶  Queue processing job (algorithm: sar-change-v0.1)
    │                              processor_available: false → blocked
    ▼
[PHASE 4B GATE: Download transport configured]
    │
    ▼
POST /satellite/products/{id}/download  ───▶  Bounded download → verify SHA-256 → atomic store
    │                              Storage: raw/<collection>/<year>/<key>.zip
    ▼
[PHASE 4C GATE: Processing engine configured]
    │
    ▼
POST /satellite/jobs/{id}/start  ───▶  Processor runs (pyroSAR/Rasterio):
    │       1. Calibrate + speckle filter + terrain correct
    │       2. Log-ratio change detection (event/baseline)
    │       3. Threshold (Otsu) + JRC GSW permanent water mask
    │       4. Connected components → vector polygons
    │       5. Write satellite_analysis_results + satellite_flood_extents
    ▼
GET /satellite/results  ───▶  Flood extent polygons with:
    │       - method_version, confidence, quality, limitations
    │       - provenance (products, acquisition times, processing params)
    ▼
Frontend: Vector tile layer (MapLibre) + provenance panel
```

### 8.3 Disaster Event Ingestion Workflow (Existing)

```
OPERATOR (or public demo)
    │
    ▼
POST /ingestion/refresh  { "providers": ["gdacs", "usgs", "eonet"] }
    │
    ▼
RefreshService (single-flight guard via DB unique active_key)
    │
    ▼
IngestionService (sequential, per-provider isolation)
    │
    ├─▶ GDACS Adapter: RSS → parse XML → NormalizedEvent
    ├─▶ USGS Adapter: GeoJSON → parse → NormalizedEvent
    └─▶ EONET Adapter: REST → parse JSON → NormalizedEvent
    │
    ▼
Deduplication: content hash (SHA-256) + external_event_id
    │
    ▼
Upsert to disaster_events (inserted/updated/duplicates/rejected counters)
    │
    ▼
RefreshJob status: succeeded | partial | failed | interrupted
    │
    ▼
Frontend polls /ingestion/refresh/{job_id} → reloads event layers on completion
```

### 8.4 Frontend-Backend Interaction (Map Layers)

```
MAIN WEB (MapLibre)                          RESCUE DASHBOARD (Canvas 2D → Phase 3: MapLibre)
┌─────────────────────────┐                  ┌─────────────────────────┐
│ GeospatialMap.tsx       │                  │ RescueMap.tsx           │
│ - Globe/Mercator toggle │                  │ - Custom tile renderer  │
│ - Terra Draw AOI        │                  │ - Manual clustering     │
│ - Event/Incident layers │                  │ - Cluster modals        │
│ - Provenance popups     │                  │ - Layer toggles         │
└───────────┬─────────────┘                  └───────────┬─────────────┘
            │                                              │
            ▼                                              ▼
    GET /events (GeoJSON)                        GET /events (JSON)
    GET /incidents (public projection)           GET /incidents (org-scoped)
    GET /risk/assessments (polygons)             GET /risk/assessments
    GET /weather/context (point)                 GET /weather/context
    POST /satellite/discovery                    POST /satellite/discovery
            │                                              │
            └──────────────────────┬─────────────────────┘
                                   ▼
                    ┌─────────────────────────────┐
                    │   Shared Contracts          │
                    │   shared/contracts/*.json   │
                    └─────────────────────────────┘
```

### 8.5 Proposed Storage Architecture (Phase 3+)

```
F:\RESQNET-DATA\
├── incoming\           # Staging (.part files + .part.json recovery metadata)
├── raw\                # Verified provider products (raw/<collection>/<year>/<key>.zip)
│   ├── sentinel-1-grd\
│   └── sentinel-2-l2a\
├── work\               # Processing workspace (reserved, 12 GiB cap)
├── derived\            # Future derived rasters (indices, change maps)
├── outputs\            # Published analysis outputs (flood extents, maps)
├── manifests\          # One JSON per stored product (provider, locator, SHA-256, timestamps)
├── logs\               # Storage and lifecycle logs
├── quarantine\         # Failed checksum/size files
├── backups\            # Operator-managed backups
└── .trash\             # Retention holding area (.trash/retention/<timestamp>/...)
    └── .instance.lock  # Exclusive OS file lock (one backend process per root)

Database (PostGIS):
- satellite_products.storage_status (not_stored → stored)
- satellite_products.storage_locator (relative path)
- satellite_products.storage_size_bytes, sha256, verified_at
- satellite_analysis_results.extent_geometry (PostGIS geometry)
- satellite_flood_extents.geometry (PostGIS geometry, indexed)
```

### 8.6 Proposed API Boundaries (Phase 3B+)

| Domain | New Endpoints | Purpose |
|--------|---------------|---------|
| **Satellite Imagery** | `GET /satellite/tiles/{collection}/{z}/{x}/{y}` | COG → tile proxy (TiTiler) |
| | `GET /satellite/products/{id}/assets` | List asset metadata (hrefs not exposed) |
| | `POST /satellite/compare` | Before/after swipe parameters |
| **Flood Extents** | `GET /satellite/extents` | Vector tiles (MVT) or simplified GeoJSON |
| | `GET /satellite/extents/{id}/provenance` | Full processing provenance |
| **Disaster Events** | `GET /events/geojson` | GeoJSON FeatureCollection for map layers |
| | `GET /events/timeline` | Time-bucketed event counts |
| **Infrastructure** | `GET /geo/infrastructure` | Power plants, ports, cables as vector tiles |
| | `GET /geo/boundaries` | Admin boundaries (simplified by zoom) |
| **Risk Zones** | `GET /risk/zones` | Model-derived risk polygons (Phase 3C) |
| | `GET /risk/zones/{id}/exposure` | Population/infrastructure exposure |
| **Search** | `GET /search?q=` | Universal entity search |
| **Provenance** | `GET /provenance/{entity_type}/{id}` | Standardized provenance panel data |

---

## 9. Database and API Change Recommendations

### 9.1 Database Changes (PostGIS Migration + Extensions)

| Change | Table/Object | Type | Phase | Migration |
|--------|--------------|------|-------|-----------|
| Enable PostGIS | Database | Extension | 3A (closure) | `CREATE EXTENSION postgis;` |
| Enable PostGIS Raster | Database | Extension | 3A | `CREATE EXTENSION postgis_raster;` |
| Geometry columns | `disaster_events.geometry` | `GEOMETRY(POINT, 4326)` | 3A | ALTER + index |
| Geometry columns | `incidents.location_wkt` → `location_geom` | `GEOMETRY(POINT, 4326)` | 3A | ALTER + index |
| Geometry columns | `satellite_aois.footprint` → `geom` | `GEOMETRY(POLYGON, 4326)` | 3A | ALTER + index |
| Geometry columns | `satellite_products.footprint` → `geom` | `GEOMETRY(POLYGON, 4326)` | 3A | ALTER + index |
| Geometry columns | `satellite_flood_extents.geometry` | `GEOMETRY(MULTIPOLYGON, 4326)` | 4C | New table + GIST index |
| Geometry columns | `risk_assessments.geometry` | `GEOMETRY(POLYGON, 4326)` | 3C | New table + GIST index |
| Vector tile cache | `map_vector_tiles` | Table (z, x, y, mvt_bytes) | 3B | New table |
| Admin boundaries | `admin_boundaries` | `GEOMETRY(MULTIPOLYGON, 4326)` + props | 3B | New table + GIST index |
| Infrastructure | `infrastructure_assets` | `GEOMETRY(POINT/POLYGON, 4326)` + type | 3B | New table + GIST index |
| Population grid | `population_grid` | `GEOMETRY(POLYGON, 4326)` + count | 3B | New table (raster or vector) |
| Event clustering | `event_clusters` | Materialized view (zoom-level) | 3B | Refresh on ingestion |

### 9.2 API Contract Updates

| Contract | File | Changes Required |
|----------|------|------------------|
| `public_incident.v1.json` | `shared/contracts/` | Add `provenance` object; ensure `precision_meters` documented |
| `risk_assessment.v1.json` | `shared/contracts/` | Add `factors[]`, `inputs{}`, `method_version`; deprecate static polygons |
| `satellite_product.v1.json` | `shared/contracts/` | Add `assets[]` (metadata only), `storage_status`, `download_url` (server-proxied) |
| `satellite_extent.v1.json` | `shared/contracts/` (new) | Full extent schema: geometry, method, confidence, provenance, limitations |
| `disaster_event.v1.json` | `shared/contracts/` | Add `source_severity`, `geometry` (GeoJSON), `freshness`, `provenance` |
| `weather_context.v1.json` | `shared/contracts/` | Add `radar_tile_url` (future), `alert_polygons` (future) |
| `provenance.v1.json` | `shared/contracts/` (new) | Standard provenance: source, retrieved_at, method_version, confidence, limitations, license |

### 9.3 Backend Module Extensions

| Module | New Files | Responsibility |
|--------|-----------|----------------|
| `satellite` | `tiles.py`, `processing.py`, `extents.py` | TiTiler integration, processor orchestration, extent publishing |
| `events` | `geojson.py`, `timeline.py` | GeoJSON export, temporal aggregation |
| `risk_engine` | `model.py`, `exposure.py` | ML model wrapper (Phase 3C), exposure calculation |
| `geo` (new) | `boundaries.py`, `infrastructure.py`, `search.py` | Admin boundaries, infrastructure, universal search |
| `storage` | `tiles.py` | Vector tile cache management |

---

## 10. Integration Risks and Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| **API quotas / rate limits** (Open-Meteo, FIRMS, CDSE, MPC) | High | Medium | Server-side caching (TTL), exponential backoff, circuit breaker, quota monitoring |
| **Provider downtime** (CDSE, ASF, MPC, USGS, GDACS) | Medium | High | Graceful degradation: show stale data with `freshness: "stale"`, never block incident feed; multi-provider redundancy |
| **Authentication failures** (CDSE OAuth, Earthdata Login) | Medium | High | Fail closed at startup; never expose tokens; health check endpoint for provider status |
| **Satellite data volume** (Sentinel-1 GRD ~1-3 GB/product) | High | High | Capacity gates (30 GiB quota, 3 GiB/product), per-product max, workspace cap, retention policies |
| **Raster processing resource consumption** (CPU/GPU/RAM) | High | High | Single concurrent job (Phase 4C), resource limits, queue with priority, GPU if available |
| **Browser memory/GPU usage** (MapLibre + large GeoJSON) | Medium | Medium | Vector tiles (MVT) for large layers; simplify geometries; cluster at low zoom; 500/500 mobile caps |
| **Map rendering performance** (globe + terrain + layers) | Medium | Medium | Cap DPR; disable atmosphere on low-power; `prefers-reduced-motion`; lazy-load Cesium |
| **Storage growth** (raw + derived + outputs) | High | High | Quota enforcement, retention policies, `.trash` exclusion from quota, operator-managed backups |
| **Licensing restrictions** (OSM ODbL, GADM non-commercial, provider ToS) | Medium | High | Legal review per dataset; attribute correctly; no commercial redistribution of restricted data |
| **Data freshness** (satellite revisit 5-12 days, weather 15 min) | High | Medium | Explicit `freshness` on every layer; `stale_after_minutes`; never hide stale — label it |
| **Geographic accuracy** (WGS84, coordinate rounding, projection) | Low | High | Use PostGIS for all spatial ops; store exact coords; round only in public projection |
| **False-positive disaster detection** (SAR change ≠ flood) | High | High | JRC GSW permanent water mask; terrain correction; confidence scoring; human verification required |
| **PostgreSQL/PostGIS migration complexity** | Medium | High | Test locally with Alembic; validate spatial indexes; run 962 tests against PG; plan rollback |
| **Background job concurrency** (refresh + satellite download + processing) | Medium | Medium | Single-flight guards (DB unique keys); RQ queue with worker limits; priority lanes |
| **Security: evidence upload** (malware, EXIF, size) | Medium | Critical | Sanitize metadata (done), validate JPEG/PNG structure, 5 MiB cap, virus scan (Phase 7) |
| **Security: signed URL leakage** (satellite asset URLs) | Low | Critical | Never return signed URLs to client; proxy through backend; short TTL; audit logs |

---

## 11. Phased Implementation Roadmap

### 11.1 Phase Summary (Aligned with Existing Roadmap)

| Phase | Name | State | Objective |
|-------|------|-------|-----------|
| **3A** | Disaster Intelligence Core | **READY WITH CONDITIONS** | Close SQLite verification; PostgreSQL integration test |
| **3A-UX** | UI/UX Improvement | Planned | Shared design system, map parity, accessibility |
| **3B** | Satellite & 3D Geospatial Intelligence | Designed | Imagery visualization, flood extents, terrain, infrastructure |
| **3C** | AI Risk Engine | Designed | Validated flood model, exposure, risk zones |
| **3D** | Rescue Operations Dashboard | Designed | Map parity, operational layers, mobile sync |
| **3E** | System Integration & Reliability | Designed | CI, contract tests, observability, hardening |
| **4** | Citizen Mobile App | **DEFERRED** | Flutter Live/Demo variants, offline queue |

### 11.2 Detailed Phase Plans

#### Phase 3A — Closure (Current)
- **Objective:** Verify PostgreSQL/PostGIS integration; close SQLite baseline
- **Tasks:**
  - Provision local PostgreSQL + PostGIS
  - Run Alembic migrations (v1-v7)
  - Execute 962 backend tests against PostgreSQL
  - Validate spatial queries (bbox, ST_DWithin)
  - Fix any SQLite-specific query issues
  - SHA-256 database verification
- **Dependencies:** PostgreSQL access
- **Complexity:** Medium
- **Risks:** Spatial index performance, WKT→geometry migration
- **Effort:** 2-3 weeks

#### Phase 3A-UX — UI/UX Improvement
- **Objective:** Unify design system; extract shared map package; rescue dashboard parity
- **Tasks:**
  - Freeze `tokens.css` as canonical
  - Map rescue dashboard variables to canonical tokens
  - Create `shared/web-geospatial` package (MapLibre wrapper, markers, clustering, AOI)
  - Migrate rescue dashboard to shared package
  - Remove legacy Leaflet path (after parity approval)
  - Audit orphaned `styles.css`
  - Visual regression tests at canonical breakpoints
  - Accessibility audit (focus, contrast, keyboard)
- **Dependencies:** Phase 3A closure; workspace/package decision
- **Complexity:** Medium-High
- **Risks:** Bundle size, mobile globe rebuild/sync, Leaflet removal regression
- **Effort:** 3-4 weeks

#### Phase 3B — Satellite & 3D Geospatial Intelligence
- **Objective:** End-to-end satellite imagery visualization + flood extent foundation
- **Sub-phases (gated):**
  - **3B.1 (4A):** Provider authentication + catalog verification (live)
    - Test CDSE, ASF, MPC download capability
    - Select pilot provider based on demonstrated download
    - **Exit:** Authenticated catalog query succeeds for one AOI
  - **3B.2 (4B):** Authorized download + verified storage
    - Implement download transport (CDSE or ASF)
    - Download one product → verify checksum → store in `F:\RESQNET-DATA\raw`
    - **Exit:** One product downloaded, stored, checksum-verified
  - **3B.3 (4C):** Processing for one AOI (flood extent)
    - Deploy pyroSAR/Rasterio processor
    - Run change detection on baseline/event pair
    - Produce flood extent polygons with provenance
    - **Exit:** One job produces result for one AOI with method version
  - **3B.4 (4D):** Satellite UI + provenance
    - MapLibre COG tile layer (TiTiler)
    - Before/after swipe comparison
    - Provenance panel (acquisition time, cloud cover, processing params)
    - **Exit:** Real product visible end-to-end; demo polygons separate
- **Parallel 3B Tasks:**
  - Import admin boundaries (GADM/OSM) → PostGIS
  - Import infrastructure (OSM power plants, ports, cables) → PostGIS
  - Import population grid (WorldPop) → PostGIS
  - Build vector tile pipeline (Tippecanoe → PMTiles or MBTiles)
  - MapLibre terrain exaggeration control + attribution
- **Dependencies:** Phase 3A closure; provider credentials; storage capacity; TiTiler deployment
- **Complexity:** Very High
- **Major Risks:** Provider download reliability, processing compute, data licensing, TiTiler ops
- **Effort:** 8-12 weeks (sequential gates)

#### Phase 3C — AI Risk Engine
- **Objective:** Validated, explainable flood risk model replacing heuristic
- **Tasks:**
  - Define evaluation criteria (AUC, precision/recall, calibration)
  - Curate training data: historical floods (Dartmouth Flood Observatory), satellite extents, weather, terrain, exposure
  - Build baseline model (gradient boosting on tabular features) + explainability (SHAP)
  - Human review workflow: model prediction → verifier confirmation → alert draft
  - Governance: model versioning, drift monitoring, retraining triggers
  - API: `/risk/zones` (polygons), `/risk/exposure` (population/infra), `/risk/assessments/point` (enhanced)
- **Dependencies:** Phase 3B flood extent data (ground truth); validated data
- **Complexity:** Very High
- **Major Risks:** Insufficient training data, model overconfidence, governance overhead
- **Effort:** 12-16 weeks

#### Phase 3D — Rescue Operations Dashboard
- **Objective:** Operational map parity + rescue-specific layers
- **Tasks:**
  - Complete shared map package migration (from 3A-UX)
  - Add rescue layers: team locations, task assignments, evacuation routes
  - Offline-capable map tiles (PMTiles in Flutter assets)
  - Real-time sync: task updates → map markers
  - Provenance panels for all operational layers
- **Dependencies:** Phase 3A-UX; mobile architecture approval
- **Complexity:** High
- **Effort:** 4-6 weeks

#### Phase 3E — System Integration & Reliability
- **Objective:** Production readiness
- **Tasks:**
  - CI pipeline: backend tests, web typecheck/build, Flutter analyze/test
  - Cross-app contract tests against `shared/contracts`
  - Observability: structured logs, metrics, tracing (OpenTelemetry)
  - Load testing: event feeds, map layers, satellite jobs
  - Security: token revocation, MFA, CSP, dependency scanning
  - Evidence malware scanning + retention automation
  - PostgreSQL backup/restore drills
  - Accessibility + performance audits
- **Dependencies:** Phases 3A-3D
- **Complexity:** High
- **Effort:** 4-6 weeks

#### Phase 4 — Citizen Mobile App (Deferred)
- **Status:** Deferred per roadmap
- **Prerequisites:** Phase 3E + deployment authorization + notification/SMS policy

### 11.3 Recommended Immediate Sequence

1. **Phase 3A closure** — PostgreSQL/PostGIS verification (blocks everything)
2. **Phase 3A-UX** — Shared map package + design system (removes largest duplication)
3. **Phase 3B.1 (4A)** — Provider catalog verification (metadata only, no download)
4. **Phase 3B.2-3B.4 (4B-4D)** — Download → processing → UI (sequential gates)
5. **Phase 3B parallel** — Admin boundaries, infrastructure, population import
6. **Phase 3C** — AI risk model (after 3B flood extent ground truth)
7. **Phase 3D** — Rescue dashboard parity
8. **Phase 3E** — Hardening + CI
9. **Deployment Phase** — Only after separate written authorization

---

## 12. Testing and Validation Strategy

### 12.1 Backend Testing

| Test Type | Scope | Tools | Evidence Required |
|-----------|-------|-------|-------------------|
| **Unit** | Individual functions (geo, risk, parsing) | pytest | 962+ tests pass on SQLite + PostgreSQL |
| **Integration** | API endpoints → DB → external adapters | pytest + testcontainers | Contract compliance; error handling |
| **Geospatial** | PostGIS queries, ST_* functions, projections | pytest + PostGIS | Bbox filter = GeoJSON filter; distance accuracy |
| **Raster Processing** | pyroSAR/GDAL pipeline outputs | pytest + synthetic SAR data | Flood extent matches known event (validation set) |
| **API Contract** | Request/response schemas | schemathesis / pytest | All endpoints conform to `shared/contracts/*.json` |
| **Data Provenance** | Every stored record has source, time, method | Custom validators | `provenance` fields populated; no missing attribution |
| **Security** | Auth, rate limits, CORS, body caps, SQL injection | bandit, safety, custom | No secrets in logs; 429 on abuse; 413 on oversize |
| **Concurrency** | Single-flight guards, DB locks | pytest + threading | No duplicate refresh jobs; storage instance lock |

### 12.2 Frontend Testing

| Test Type | Scope | Tools | Evidence Required |
|-----------|-------|-------|-------------------|
| **TypeCheck** | TypeScript strict mode | `tsc --noEmit` | Zero errors |
| **Unit** | Components (markers, clustering, AOI) | Vitest + React Testing Library | Coverage > 80% on critical paths |
| **Visual Regression** | Map rendering at breakpoints | Playwright + pixelmatch | Baseline screenshots at 1280/1024/768/390/360 |
| **Map Interaction** | Zoom, pan, click, draw, cluster expand | Playwright | E2E flows: select event → detail panel; draw AOI → validation |
| **Performance** | Bundle size, frame rate, memory | Lighthouse, Chrome DevTools | < 200KB JS gzipped; 60fps map; < 100MB heap |
| **Accessibility** | WCAG 2.1 AA | axe-core, manual | No critical violations; keyboard map nav |

### 12.3 Geospatial Validation (Critical)

| Validation | Method | Success Criteria |
|------------|--------|------------------|
| **Flood extent accuracy** | Compare processor output vs. authoritative flood maps (DFO, Copernicus EMS) | IoU > 0.7 on validation set; false positive rate < 20% |
| **Coordinate precision** | Round-trip: DB (PostGIS) → API → MapLibre → click → DB | < 1m discrepancy for verified incidents |
| **Projection consistency** | Mercator ↔ Globe ↔ WebGL coordinates | Identical lat/lon for same feature across projections |
| **Terrain exaggeration** | Visual + quantitative (slope) | Exaggeration slider matches documented multiplier |
| **Vector tile fidelity** | Compare MVT decode vs. source GeoJSON | Geometry simplification < 2px at target zoom |
| **Mobile globe parity** | Flutter WebView ↔ Desktop MapLibre | Same layers, markers, clustering at 500/500 cap |

### 12.4 Data Honesty Validation

| Check | Automated Test |
|-------|----------------|
| No `predicted_risk` labeled as `observed_incident` | Schema validation on all API responses |
| No `unverified` incident shown without badge | UI test: verification status chip present |
| Weather context never stored in incident/risk | DB constraint + API test |
| Demo/simulation markers persist downstream | Integration test: demo incident → rescue task → alert = simulation |
| Missing data → `unavailable` not `low risk` | Risk engine test: no inputs → `risk_level: "unknown"` |
| Satellite metadata not presented as flood evidence | UI test: product card shows "metadata only" badge |

### 12.5 PostgreSQL Integration Testing

- **Mandatory before production deployment**
- Run full 962 test suite against PostgreSQL + PostGIS
- Validate spatial indexes: `EXPLAIN ANALYZE` on bbox/ST_DWithin queries
- Test migration rollback (Alembic downgrade)
- Verify connection pooling (PgBouncer) compatibility
- Load test: 100 concurrent clients, 10k events, 1k incidents

---

## 13. Final Technical Recommendations

### 13.1 Top 10 Highest-Value Features to Implement

| Rank | Feature | Phase | Reason |
|------|---------|-------|--------|
| 1 | **PostgreSQL/PostGIS migration + spatial indexes** | 3A | Foundation for all geospatial capabilities; Phase 3A closure condition |
| 2 | **Disaster event map layers (USGS, GDACS, EONET, FIRMS)** | 3B | Already ingested; immediate situational awareness value |
| 3 | **Admin boundaries + population exposure** | 3B | Enables risk context, evacuation planning; free data |
| 4 | **Satellite imagery visualization (Sentinel-2 COG tiles)** | 3B.4 | Core GEOINT capability; builds on existing catalog foundation |
| 5 | **Before/after flood extent comparison (swipe)** | 3B.4 | Primary disaster intelligence use case |
| 6 | **Flood extent detection from Sentinel-1 (processor)** | 3B.3 | Validated observed inundation; replaces synthetic polygons |
| 7 | **Infrastructure vulnerability layer (power, ports, cables)** | 3B | Cascade failure analysis; free OSM data |
| 8 | **Shared MapLibre package (main-web + rescue)** | 3A-UX | Removes duplication; single engine; mobile sync |
| 9 | **Unified design system + provenance panels** | 3A-UX | Operational clarity; trust; accessibility |
| 10 | **AI news geocoding + risk zones (GDELT)** | 3C | Early warning; context; leverages free feed |

### 13.2 Recommended Primary Technology Stack

| Layer | Technology | Version | Rationale |
|-------|------------|---------|-----------|
| **API Framework** | FastAPI | 0.115+ | Async, OpenAPI, Pydantic, existing investment |
| **Database** | PostgreSQL + PostGIS | 16 / 3.5 | Spatial SQL, maturity, Render support |
| **ORM** | SQLAlchemy | 2.0+ | Async, existing, Alembic migrations |
| **Map Engine** | MapLibre GL JS | 5.6+ | Canonical; globe + terrain + vector tiles; mobile WebView |
| **Vector Tiles** | Tippecanoe → PMTiles / MBTiles | 2.17+ | Static hosting, no tile server, MapLibre native |
| **COG Tiling** | TiTiler | 0.12+ | FastAPI-native, STAC/C-OG first, serverless-ready |
| **Satellite Processing** | pyroSAR + Rasterio + GDAL | Latest | Sentinel-1 GRD focused; Python; SNAP wrapper |
| **Queue** | RQ (Redis Queue) | 1.19+ | Simple, FastAPI-compatible, in-monolith |
| **Cache** | Redis | 7+ | Rate limiting, tile cache, session store |
| **Frontend** | React 19 + TypeScript + Vite | Latest | Existing; React 19 transitions; strict TS |
| **State** | React Context + TanStack Query | 5+ | Server state; existing patterns |
| **Drawing** | Terra Draw + MapLibre adapter | 2.4+ | Existing; polygon/rectangle/select |
| **Mobile** | Flutter 3.24+ / Dart 3.5+ | Latest | Existing Live/Demo variants |
| **Contracts** | JSON Schema (draft-2020-12) | — | Versioned, tech-neutral, shared |

### 13.3 Features to Avoid for Now

| Feature | Reason |
|---------|--------|
| **Conflict frontlines / war events** | Outside disaster intelligence mission; legal/ethical complexity |
| **VIP/company/jet/yacht tracking** | Privacy concerns; not disaster-relevant |
| **Financial markets / crypto** | Outside scope; licensing costs |
| **Cyber threat layer** | Different domain; specialized data |
| **ATC audio / launch tracking** | Niche; limited disaster value |
| **Full 3D Tiles / LiDAR / CesiumJS** | No data to justify; MapLibre sufficient for 2.5D |
| **Real-time SMS / push notifications** | Requires policy, provider, cost approval; Phase 6 |
| **Offline mesh (BLE/LoRa/Wi-Fi Direct)** | Hardware decisions needed; Phase 6 |
| **SOS workflow** | Real-world safety responsibility; policy + ownership required |

### 13.4 Zero-Cost / Open-Source Implementable Now

| Capability | Data Source | Tools | Effort |
|------------|-------------|-------|--------|
| Disaster event map layers | USGS, GDACS, EONET, FIRMS | MapLibre GeoJSON source | 1-2 weeks |
| Admin boundaries | OSM, Natural Earth, GADM | ogr2ogr → PostGIS | 1 week |
| Population exposure | WorldPop | Raster → vector grid → PostGIS | 2 weeks |
| Infrastructure (power, ports, cables) | OSM, Global Power Plant DB, Submarine Cable Map | Overpass API / downloads | 2-3 weeks |
| Terrain exaggeration + hillshade | Terrarium DEM (existing) | MapLibre paint properties | 1 week |
| Shared MapLibre package | Existing code | Workspace extraction | 3-4 weeks |
| Design system migration | tokens.css | Variable mapping | 2-3 weeks |
| Provenance panels | Existing metadata | React components | 2 weeks |

### 13.5 Requires Paid Infrastructure / Significant Resources

| Capability | Cost Driver | Estimate |
|------------|-------------|----------|
| **Satellite imagery download** | Bandwidth (1-3 GB/product), CDSE/ASF egress | ~$50-200/month for pilot AOI |
| **Satellite processing compute** | GPU instances (SAR processing), RAM | ~$200-500/month for pilot |
| **TiTiler hosting** | Container/Lambda for dynamic tiling | ~$50-150/month |
| **PostgreSQL production** | Render paid tier (persistent) | ~$50-200/month |
| **Redis production** | Render/Upstash paid tier | ~$20-50/month |
| **Building footprints (licensed)** | Microsoft/OSM commercial use | Varies; pilot with free data first |
| **FIRMS API key** | Free but rate-limited | Free (10k/day) |
| **Custom domain / TLS** | Vercel/Render + DNS | ~$20-50/year |

### 13.6 Critical Architectural Decisions Requiring Approval

| Decision | Options | Recommendation | Decision Authority |
|----------|---------|----------------|-------------------|
| **PostgreSQL production plan** | Render paid / Supabase / Self-hosted / RDS | Render paid (simplest with existing render.yaml) | Project lead |
| **Satellite download provider** | CDSE (OAuth, full archive) vs ASF (public search, Earthdata download) vs MPC (STAC, SAS assets) | **Test all three in 4A**; select based on demonstrated download reliability | Technical lead |
| **Processing engine** | pyroSAR (SNAP wrapper) vs custom Rasterio/GDAL vs commercial (e.g., EO-Learn) | **pyroSAR for Phase 4C pilot**; evaluate custom for transparency | Technical lead |
| **Vector tile strategy** | Tippecanoe → PMTiles (static) vs TiTiler (dynamic) vs pg_tileserv (PostGIS) | **PMTiles for static layers** (boundaries, infra); **TiTiler for dynamic** (satellite) | Technical lead |
| **AI risk model approach** | Gradient boosting (tabular) vs CNN (raster) vs hybrid | **Tabular XGBoost/LightGBM first** (explainable, less data); CNN later | Technical lead + domain expert |
| **Mobile offline architecture** | SQLite + sync vs Realm vs ObjectBox | **SQLite + custom sync** (consistent with backend) | Mobile lead |
| **Deployment authorization** | Render + Vercel + PostgreSQL + DNS | **Separate written authorization required** (roadmap rule) | Project sponsor |

### 13.7 Recommended Immediate Next Step

> **Execute Phase 3A PostgreSQL/PostGIS integration testing.**

This is the **single blocking dependency** for all subsequent phases. The 962 SQLite tests must pass against PostgreSQL + PostGIS with spatial indexes validated. No other work should proceed until this closure condition is met.

**Concrete actions:**
1. Provision local PostgreSQL 16 + PostGIS 3.5
2. Configure `DATABASE_URL` for PostgreSQL
3. Run `alembic upgrade head` (migrations v1-v7)
4. Execute `pytest backend/tests -v` targeting 962 passed
5. Validate spatial queries: `EXPLAIN ANALYZE` on bbox/ST_DWithin
6. SHA-256 database verification against baseline
7. Document any SQLite-specific query fixes needed

**Only after Phase 3A closure:** Begin Phase 3A-UX (shared map package) and Phase 3B.1 (provider catalog verification) in parallel.

---

## Appendices

### Appendix A: Glossary

| Term | Definition |
|------|------------|
| **AOI** | Area of Interest — analyst-defined polygon for satellite analysis |
| **COG** | Cloud Optimized GeoTIFF — HTTP-range-readable raster format |
| **CQL** | Common Query Language — OGC filter encoding |
| **DEM** | Digital Elevation Model — terrain height data |
| **EO** | Earth Observation — satellite remote sensing |
| **FIRMS** | Fire Information for Resource Management System (NASA) |
| **GDACS** | Global Disaster Alert and Coordination System |
| **GEOINT** | Geospatial Intelligence |
| **GRD** | Ground Range Detected — Sentinel-1 SAR product level |
| **GIST** | Generalized Search Tree — PostGIS spatial index |
| **IoU** | Intersection over Union — segmentation accuracy metric |
| **JRC GSW** | Joint Research Centre Global Surface Water — permanent water mask |
| **L2A** | Level-2A — Sentinel-2 atmospherically corrected surface reflectance |
| **MVT** | Mapbox Vector Tile — binary vector tile format |
| **PMTiles** | Archived vector tiles in single SQLite file |
| **SAR** | Synthetic Aperture Radar — active microwave sensing |
| **STAC** | Spatiotemporal Asset Catalog — metadata standard |
| **TiTiler** | Dynamic tile server for COGs/STAC (FastAPI) |
| **WMS/WFS/WMTS** | OGC Web Map/Feature/Tile Service standards |

### Appendix B: Key File References

| File | Purpose |
|------|---------|
| `docs/architecture.md` | System architecture, module boundaries, data model |
| `docs/api-contracts.md` | All 55 endpoints, schemas, privacy rules |
| `docs/GEOSPATIAL_3D_ARCHITECTURE.md` | MapLibre vs Cesium decision, layer stack, 3D roadmap |
| `docs/IMPLEMENTATION_ROADMAP.md` | Phased plan with gates, blockers, dependencies |
| `docs/SHARED_DESIGN_SYSTEM.md` | Canonical tokens, components, adoption plan |
| `backend/app/main.py` | App factory, lifespan, middleware, exception handlers |
| `backend/app/satellite/service.py` | Satellite orchestration (AOI, discovery, jobs) |
| `backend/app/risk_engine/service.py` | Point heuristic + synthetic polygons |
| `backend/app/ingestion/providers/*.py` | GDACS, EONET, USGS adapters |
| `apps/main-web/src/components/GeospatialMap.tsx` | MapLibre globe + Terra Draw + clustering |
| `apps/rescue-dashboard/src/components/RescueMap.tsx` | Canvas 2D renderer (to be migrated) |
| `shared/contracts/*.json` | Versioned API/data contracts |

---

**End of Report**

*This document is a technical research assessment only. No implementation, dependency, migration, environment, or deployment changes have been made. All recommendations require explicit approval before execution.*