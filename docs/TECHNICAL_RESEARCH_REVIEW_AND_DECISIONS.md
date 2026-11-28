# RESQNET-AI — Technical Research Report Review and Decisions

**Date:** 2026-11-17  
**Status:** Correction and decision-analysis only. No implementation, dependency, migration, configuration, environment, or deployment changes made.  
**Source Document:** `docs/TECHNICAL_RESEARCH_REPORT.md` (2026-11-17)  
**Review Standard:** Evidence-driven, technically honest, preserves existing Phase 3A work

---

## 1. Confirmed Errors

### 1.1 Event Count Discrepancy (Critical)

| Location in Report | Reported Value | Verified Value | Evidence |
|---|---|---|---|
| §1.2 Key Findings (line 36) | "920 event records (546 USGS, 204 EONET, 170 GDACS)" | **1,123** disaster_events | `docs/PHASE_3A_5D_LIVE_GDACS_VERIFICATION_REPORT.md` line 223: "`disaster_events` | 1,117 | 1,123 | +6" |
| §2.2 Backend Architecture table (line 120) | "920 official event records" | **1,123** | Same verification report, Table "Baseline counts" line 102: "`disaster_events` | 1,117" (pre-refresh), +6 after = 1,123 |
| §4.1 Capability Matrix (line 252) | "GDACS/EONET/USGS ingestion (920 records)" | **1,123** | Verified count |

**Correction:** The 920 figure appears to be from an earlier database state. The verified count as of Phase 3A.5D (2026-11-06) is **1,123** total disaster_events. Breakdown by provider is not explicitly documented in the verification report; the +6 delta came from USGS inserts only (EONET produced duplicates, GDACS failed).

**Action:** Update all references to 920 → 1,123 with note: "Verified as of Phase 3A.5D (2026-11-06). Provider breakdown not separately verified; GDACS ingestion currently failing."

---

### 1.2 API Security: Refresh Endpoints Authorization (Critical)

| Location in Report | Reported | Actual Implementation | Evidence |
|---|---|---|---|
| §2.5 API Surface table (line 180) | "Ingestion/Refresh | 4 | Public" | **Requires `rescue_operator` role** | `backend/app/api/routes/refresh.py` lines 38, 53, 68, 87, 112: `Depends(require_roles(*INGESTION_OPERATOR_ROLES))` where `INGESTION_OPERATOR_ROLES = ("rescue_operator",)` |

**Correction:** All four refresh endpoints (`GET /status`, `GET /`, `POST /`, `GET /{job_id}`) require `rescue_operator` role authentication. The report's "Public" classification is incorrect.

**Additional Finding:** The docstring at `refresh.py` lines 8-11 explicitly states: "Every route is restricted to the existing `rescue_operator` role: the narrowest registered role that represents an operator authorized to control ingestion."

**Action:** Correct the API Surface table. Refresh endpoints are **operator-authenticated**, not public.

---

### 1.3 Phase Naming Conflict (Architectural)

| Report Usage | Official Roadmap (`IMPLEMENTATION_ROADMAP.md`) | Conflict |
|---|---|---|
| "Phase 3B — Satellite & 3D Geospatial Intelligence" with sub-phases 3B.1 (4A), 3B.2 (4B), 3B.3 (4C), 3B.4 (4D) | **Phase 4 — Satellite vertical slice** with gates 4A, 4B, 4C, 4D | Report invents "Phase 3B" duplicating/conflicting with official Phase 4 |

**Evidence:** `IMPLEMENTATION_ROADMAP.md` lines 129-133, 318-396 define Phase 4 as "Satellite vertical slice (gated 4A–4D)" with explicit sequential gates. Phase 3 is "Canonical map extraction and rescue migration."

**Correction:** The report's Phase 3B should be renamed to align with official Phase 4. The sub-phase notation 3B.1/3B.2/3B.3/3B.4 should be 4A/4B/4C/4D.

**Action:** Normalize all phase references to match `IMPLEMENTATION_ROADMAP.md`:
- Phase 3A: Disaster Intelligence Core (current)
- Phase 3A-UX: UI/UX Improvement (planned)
- **Phase 3: Canonical map extraction and rescue migration** (per roadmap)
- **Phase 4: Satellite vertical slice (gated 4A–4D)** (per roadmap)
- Phase 5: 3D data foundation
- Phase 6: Field communications
- Phase 7: Hardening and scale
- Deployment Phase: Blocked

---

### 1.4 RQ + Redis Recommendation vs Existing Infrastructure (Technical)

| Report Claim | Existing Implementation | Assessment |
|---|---|---|
| §5.3: "RQ (Redis Queue) — simple, FastAPI-compatible, in-monolith" for orchestration | **Lease/fencing infrastructure exists** (`leasing.py`, `job_fencing.py`, `refresh.py`) with: atomic acquire/renew/release, fenced job writes, scheduler_epoch, instance liveness, recovery sweep | RQ/Redis adds external dependency without demonstrated need. Current manual-only design uses ThreadPoolExecutor (1 worker) with DB-level single-flight guard. Scheduler primitives are implemented but **no scheduler loop/thread exists** (by design, per `leasing.py` line 13). |

**Correction:** The report recommends RQ/Redis as if no queue infrastructure exists. In reality, the codebase implements a sophisticated **database-native lease and fencing system** (Phase 3A.7.1) that provides:
- Advisory leases (`scheduler_leases` table)
- Fenced job mutations with ownership epochs (`refresh_jobs.owner_*`, `scheduler_epoch`)
- Atomic acquire/renew/release with version fencing
- Startup recovery of interrupted jobs
- All without external queue broker

**Decision:** **Reject RQ/Redis for current phase.** The existing infrastructure supports the manual refresh design. A scheduler loop (when authorized) would compose these same primitives. Redis adds operational complexity (connection pooling, failover, persistence) without benefit until horizontal scaling is observed.

---

### 1.5 PostgreSQL/PostGIS as "Single Blocking Dependency" (Overstated)

| Report Claim | Reality |
|---|---|
| §13.7: "This is the **single blocking dependency** for all subsequent phases. No other work should proceed until this closure condition is met." | **False.** Multiple workstreams are independent of PostgreSQL/PostGIS: |
| | - Phase 3A-UX: Shared MapLibre package extraction, design system migration, rescue dashboard parity — works on SQLite |
| | - Phase 3 (Canonical map extraction): Frontend architecture, component extraction, visual regression — no DB dependency |
| | - Phase 4A: Provider catalog verification (metadata only) — works on SQLite |
| | - Documentation, contract tests, CI pipeline — independent |

**Correction:** PostgreSQL/PostGIS is required for:
- Spatial queries (PostGIS indexes, ST_* functions)
- Production deployment
- Vector tile serving at scale
- Satellite processing results storage (geometry columns)

But it is **not** a blocker for UI/UX work, frontend architecture, catalog verification, or CI setup.

**Action:** Revise dependency graph to show parallel workstreams.

---

## 2. Unresolved Facts

### 2.1 Disaster Events Provider Breakdown
- **Total verified:** 1,123 (Phase 3A.5D)
- **Provider breakdown:** Not separately verified in any phase report
- **GDACS status:** Failing to parse (invalid token at line 14, column 87) — 0 records from last refresh
- **EONET:** 200 received, all duplicates in last refresh
- **USGS:** 196 received, 6 inserted, 2 updated, 188 duplicates in last refresh
- **Historical totals by provider:** Unknown. The 546/204/170 split in the report is unverified.

**Status:** Unresolved. Requires a database query or dedicated verification phase.

### 2.2 Argos Atlas Numerical Claims
All numerical claims from Argos Atlas landing page (2026-11-17 fetch) lack independent dated verification:
- "200,000+ cameras" — **Unverified**
- "17,291 flights" — **Unverified** (real-time counter)
- "21,125 ships" — **Unverified**
- "1,774 verified war events (90 days)" — **Unverified**
- "34,936 power plants" — **Unverified**
- "4,072 data centers" — **Unverified**
- "399 geolocated news items" / "221 risk zones" — **Unverified**
- "1,594 people" / "4,123 companies" — **Unverified**

**Status:** All marked **Unverified — approximate, from landing page snapshot 2026-11-17**. No independent audit or dated public evidence found.

### 2.3 Sentinel-1/2 Commercial Usage Terms
- **Copernicus licence:** "Free, full and open access" per ESA
- **Commercial use:** ESA permits commercial use with attribution
- **CDSE Terms of Use:** Require acceptance; may restrict bulk automated download
- **ASF Earthdata Login:** Required for download; terms govern redistribution
- **MPC:** "Attribution; no bulk resale" — **Unverified** for commercial SaaS

**Status:** Unresolved. Requires legal review per provider before production download.

### 2.4 GADM License for Commercial Use
- **GADM:** "Academic/non-commercial" per audit
- **Commercial redistribution:** Not permitted without separate agreement
- **Alternative:** Natural Earth (public domain) or OSM (ODbL)

**Status:** Unresolved. GADM cannot be used in commercial product without license.

---

## 3. Proposed Corrections to Source Report

### 3.1 Text Corrections

| Section | Current Text | Corrected Text |
|---|---|---|
| §1.2 line 36 | "official-source ingestion (GDACS, EONET, USGS) with 920 event records" | "official-source ingestion (GDACS, EONET, USGS) with **1,123 verified disaster_events** (as of Phase 3A.5D, 2026-11-06). GDACS currently failing; provider breakdown not separately verified." |
| §1.2 line 46 | "16 active conflict frontlines with daily updates, 1,774 verified events with photo/video evidence" | "**Unverified (Argos landing page):** ~16 frontlines, ~1,774 events (90 days)" |
| §1.2 lines 47-48 | "AI intelligence: 399 geocoded news items, 221 risk zones..." | "**Unverified (Argos landing page):** ~399 news items, ~221 risk zones" |
| §1.2 lines 48-49 | "34,936 power plants, 47,927 airports, 4,072 data centers..." | "**Unverified (Argos landing page):** ~34,936 power plants, ~47,927 airports, ~4,072 data centers..." |
| §2.2 line 120 | "920 official event records (546 USGS, 204 EONET, 170 GDACS)" | "**1,123** disaster_events (verified 2026-11-06). Provider breakdown not verified. GDACS currently failing." |
| §2.3 line 134 | "`disaster_events` | Official provider events | 920" | "`disaster_events` | Official provider events | **1,123** (verified)" |
| §2.5 line 180 | "Ingestion/Refresh | 4 | Public" | "Ingestion/Refresh | 4 | **rescue_operator**" |
| §4.1 line 252 | "GDACS/EONET/USGS ingestion (920 records)" | "GDACS/EONET/USGS ingestion (**1,123 verified**)" |
| §11.1 line 762 | "Phase 3B — Satellite & 3D Geospatial Intelligence" | "**Phase 4 — Satellite vertical slice (gated 4A–4D)**" |
| §11.2 line 800 | "Phase 3B — Satellite & 3D Geospatial Intelligence" | "**Phase 4 — Satellite vertical slice**" |
| §11.2 lines 803-820 | 3B.1 (4A), 3B.2 (4B), 3B.3 (4C), 3B.4 (4D) | **4A, 4B, 4C, 4D** (per roadmap) |
| §13.1 line 957 | "Disaster event map layers... | 3B" | "Disaster event map layers... | **4**" |
| §13.1 lines 959-961 | "Satellite imagery... | 3B.4", "Before/after... | 3B.4", "Flood extent... | 3B.3" | "**4D**, **4D**, **4C**" |
| §13.1 line 962 | "Infrastructure... | 3B" | "Infrastructure... | **4 (parallel)**" |
| §13.1 line 964 | "Shared MapLibre package... | 3A-UX" | Correct (3A-UX is separate) |
| §13.7 | "single blocking dependency for all subsequent phases" | "**Required for spatial queries and production.** UI/UX, frontend architecture, catalog verification, CI can proceed in parallel." |

### 3.2 Table Corrections

#### API Surface Table (§2.5) — Corrected
| Category | Routes | Auth | Notes |
|---|---|---|---|
| Ingestion/Refresh | 4 | **rescue_operator** | Manual trigger, status, list, job detail — **operator only** |

#### Phase Summary Table (§11.1) — Normalized
| Phase | Name | State | Objective |
|---|---|---|---|
| **3A** | Disaster Intelligence Core | READY WITH CONDITIONS | Close SQLite verification; PostgreSQL integration test |
| **3A-UX** | UI/UX Improvement | Planned | Shared design system, map parity, accessibility |
| **3** | Canonical Map Extraction | Designed | Shared desktop React map package; rescue migration |
| **4** | Satellite Vertical Slice | Designed | **Gated 4A–4D**: auth+catalog → download → processing → UI |
| **5** | 3D Data Foundation | Designed | Terrain, buildings, flood extent, depth |
| **6** | Field Communications | Designed | Offline queue, SMS, push, SOS |
| **7** | Hardening & Scale | Designed | CI, observability, security, load test |
| **Deployment** | Production Baseline | **Blocked** | Separate written authorization required |

#### Technology Decisions Table (§5.3) — Revised
| Component | Report Recommendation | **Decision** | Rationale |
|---|---|---|---|
| Orchestration | RQ (Redis Queue) | **Reject for now** | DB-native lease/fencing exists; ThreadPoolExecutor (1 worker) sufficient for manual design |
| Cache | Redis | **Defer** | In-process LRU/TTL cache works for current scale; Redis adds ops burden |
| Queue | — | **Use existing primitives** | `leasing.py` + `job_fencing.py` provide scheduler-ready foundation |

### 3.3 Sentinel-1 Flood Detection Requirements — Expanded (§7.2 A, §5.3)

**Replace the single-row "Flood extent detection" entry with detailed requirements:**

| Requirement | Detail | Status |
|---|---|---|
| **Radiometric calibration** | Apply orbit state vectors, antenna pattern, range spreading loss, sigma-nought/gamma-nought conversion | Not implemented |
| **Speckle filtering** | Lee, Frost, or Gamma MAP filter (multi-temporal preferred); preserve edges | Not implemented |
| **Terrain correction** | Range-Doppler terrain correction (RTC) using Copernicus DEM 30m; layover/shadow masking | Not implemented |
| **Orbit/incidence-angle normalization** | Match baseline/event pairs on relative orbit, incidence angle (< 2° diff), same beam mode (IW) | Pairing validates metadata only |
| **Permanent water exclusion** | JRC Global Surface Water (GSW) permanent water mask (30m); apply before thresholding | JRC GSW referenced but not integrated |
| **Change detection method** | Log-ratio (event/baseline) for coherent change; or Coherent Change Detection (CCD) for interferometric | Log-ratio proposed |
| **Thresholding** | Otsu global; or Kittler-Illingworth; or adaptive local thresholding for heterogeneous scenes | Otsu proposed |
| **Connected components** | Minimum mapping unit (e.g., 3×3 pixels = 90m); hole filling; morphology | Not implemented |
| **Validation data** | Copernicus EMS delineation products; Dartmouth Flood Observatory; ground surveys | **Not acquired** |
| **False-positive limitations** | Urban flooding (double-bounce), wet soil, vegetation change, wind-roughened water, layover/shadow artifacts | **High risk** without validation |
| **Confidence scoring** | Per-polygon: based on SNR, incidence angle, temporal baseline, water mask overlap, texture | `confidence: "unassessed"` default |

**Decision:** Flood detection is **Phase 4C gate**. No processor exists. The above requirements define the minimum viable processor for Phase 4C exit criteria.

---

## 4. Technology Decisions

### 4.1 Adopt Now (Zero New Dependencies)

| Technology | Purpose | Evidence |
|---|---|---|
| **PostgreSQL + PostGIS** | Spatial database for production | Migration v7 exists; Alembic tested on SQLite |
| **MapLibre GL JS** | Canonical map engine | Already in main-web; mobile globe built |
| **Terra Draw** | AOI editing | Already integrated |
| **TiTiler** | COG → tile proxy | FastAPI-native; evaluate for Phase 4D |
| **Tippecanoe → PMTiles** | Static vector tiles (boundaries, infra) | No tile server needed; MapLibre native |
| **pyroSAR / Rasterio / GDAL** | SAR processing | Python; Phase 4C only |
| **Database-native leases/fencing** | Job orchestration | Already implemented (Phase 3A.7.1) |

### 4.2 Defer (Requires Demonstrated Need)

| Technology | Trigger for Adoption |
|---|---|
| **Redis / RQ** | Horizontal scaling observed; multiple workers needed |
| **CesiumJS** | Native 3D Tiles, LiDAR, clipping planes required |
| **TimescaleDB** | Time-series analytics at scale (>1M events) |
| **GeoServer** | OGC WMS/WFS compliance required |
| **Elasticsearch / Meilisearch** | Full-text search across entities at scale |

### 4.3 Reject (Not Needed / Out of Scope)

| Technology | Reason |
|---|---|
| **Conflict frontlines / war events** | Outside disaster intelligence mission |
| **VIP/company/jet/yacht tracking** | Privacy; not disaster-relevant |
| **Financial markets / crypto** | Licensing costs; out of scope |
| **Cyber threat layer** | Specialized domain |
| **ATC audio / launch tracking** | Niche; limited disaster value |
| **Full 3D Tiles / LiDAR** | No data to justify |
| **Real-time SMS/push** | Policy/provider/cost approval needed (Phase 6) |
| **Offline mesh (BLE/LoRa)** | Hardware decisions needed (Phase 6) |
| **SOS workflow** | Safety responsibility; policy + ownership required |

---

## 5. Revised Architecture

### 5.1 High-Level Component Map (Corrected)

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLIENTS                                   │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────┐  │
│  │ Citizen App  │  │   Main Website   │  │  Rescue Dashboard │  │
│  │  (Flutter)   │  │   (React/Vite)   │  │   (React/Vite)    │  │
│  └──────┬───────┘  └────────┬─────────┘  └────────┬──────────┘  │
│         │                   │                       │             │
│         └───────────────────┼───────────────────────┘             │
│                             ▼                                     │
│                    ┌─────────────────┐                             │
│                    │   HTTPS /api/v1 │                             │
│                    └────────┬────────┘                             │
└─────────────────────────────┼─────────────────────────────────────┘
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                   FASTAPI MODULAR MONOLITH                       │
│  ┌────────┐ ┌──────────┐ ┌──────────┐ ┌────────┐ ┌───────────┐  │
│  │  api   │ │incidents │ │risk_eng  │ │satellite│ │rescue_   │  │
│  │boundary│ │ reports  │ │heuristic │ │catalog  │ │coordination│ │
│  └────────┘ └──────────┘ └──────────┘ └────┬────┘ └───────────┘  │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────▼────┐ ┌───────────┐  │
│  │ingestion│ │weather │ │ events │ │  storage   │ │notif.    │  │
│  │ manual  │ │read-only│ │official│ │ F:\RESQNET │ │(planned) │  │
│  └────────┘ └────────┘ └────────┘ └────────────┘ └───────────┘  │
│                              │                                    │
│  ┌───────────────────────────┼────────────────────────────────┐  │
│  │           CORE: Config, DB, Geo, Time, Auth, Leases         │  │
│  └───────────────────────────┼────────────────────────────────┘  │
└──────────────────────────────┼──────────────────────────────────┘
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                        DATA LAYER                                 │
│  ┌────────────────┐  ┌──────────────────┐  ┌────────────────┐   │
│  │  SQLite (dev)  │  │ PostgreSQL+      │  │  F:\RESQNET-   │   │
│  │  19 tables     │  │ PostGIS (prod)   │  │  DATA storage  │   │
│  │  962 tests     │  │ (pending test)   │  │  (atomic,      │   │
│  └────────────────┘  └──────────────────┘  │  checksummed)  │   │
│                                             └────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

### 5.2 Satellite Processing Flow (Phase 4C — Corrected Gates)

```
ANALYST (verifier/rescue_operator)
    │
    ▼
POST /satellite/aois          → Validate ring, bbox, area (0.01–20,000 km²)
    │
    ▼
POST /satellite/discovery     → Search CDSE/ASF/MPC catalog (STAC)
    │                              Store metadata in satellite_products
    ▼
POST /satellite/acquisitions  → Pair baseline+event (same collection, ≤90 days)
    │                              Status: candidate (metadata-only flags)
    ▼
[PHASE 4A GATE: Provider auth + catalog verified live]
    │
    ▼
POST /satellite/jobs          → Queue processing job (algorithm: sar-change-v0.1)
    │                              processor_available: false → blocked
    ▼
[PHASE 4B GATE: Download transport configured + 1 product stored]
    │
    ▼
POST /satellite/products/{id}/download
    │                              Bounded download → verify SHA-256 → atomic store
    ▼
[PHASE 4C GATE: Processor configured + validation data acquired]
    │
    ▼
POST /satellite/jobs/{id}/start → Processor runs (pyroSAR/Rasterio):
    │       1. Calibrate (orbit, antenna, sigma-nought)
    │       2. Speckle filter (Lee/Gamma MAP multi-temporal)
    │       3. Terrain correction (RTC + Copernicus DEM 30m)
    │       4. Orbit/incidence-angle matching (validated in pairing)
    │       5. Log-ratio change detection (event/baseline)
    │       6. JRC GSW permanent water mask (pre-threshold)
    │       7. Adaptive thresholding (Otsu/Kittler) + morphology
    │       8. Connected components → vector polygons (min 90m)
    │       9. Confidence per polygon (SNR, angle, baseline, mask overlap)
    │       10. Write satellite_analysis_results + satellite_flood_extents
    ▼
GET /satellite/results        → Flood extents with:
    │       - method_version, confidence, quality, limitations
    │       - provenance (products, acquisition times, processing params)
    ▼
Frontend: Vector tile layer (MapLibre PMTiles) + provenance panel
```

---

## 6. Revised Phase Roadmap

### 6.1 Normalized Phase Sequence (Aligned with `IMPLEMENTATION_ROADMAP.md`)

| Phase | Name | State | Dependencies | Can Start Without PG/PostGIS |
|---|---|---|---|---|
| **3A** | Disaster Intelligence Core | **READY WITH CONDITIONS** | PostgreSQL access | **No** (closure condition) |
| **3A-UX** | UI/UX Improvement | Planned | Phase 3A closure; workspace decision | **Yes** (SQLite OK) |
| **3** | Canonical Map Extraction | Designed | Phase 3A-UX; workspace decision | **Yes** (frontend only) |
| **4A** | Provider Auth + Catalog Verification | Designed | Phase 3A closure; provider credentials | **Yes** (metadata only) |
| **4B** | Authorized Download + Verified Storage | Designed | 4A exit; storage capacity; download transport | **Yes** (storage on SQLite) |
| **4C** | Processing for One AOI (Flood Extent) | Designed | 4B exit; processor; validation data | **No** (needs PostGIS geometry) |
| **4D** | Satellite UI + Provenance | Designed | 4A–4C exit; TiTiler | **Partial** (tiles need PG) |
| **4-Parallel** | Admin Boundaries + Infra + Population Import | Designed | Phase 3A closure | **No** (needs PostGIS) |
| **5** | 3D Data Foundation | Designed | Phase 3 (map contract); licensed data | **No** (needs PostGIS) |
| **6** | Field Communications | Designed | Mobile architecture; policy | **Partial** |
| **7** | Hardening & Scale | Designed | Phases 3–6 | **No** (needs prod PG) |
| **Deployment** | Production Baseline | **BLOCKED** | Separate written authorization | **N/A** |

### 6.2 Parallelizable Workstreams (Post-Phase 3A)

```
Phase 3A closure (PG/PostGIS verified)
        │
        ├──────────────────────┬──────────────────────┬──────────────────────┐
        ▼                      ▼                      ▼                      ▼
   Phase 3A-UX             Phase 3                Phase 4A              CI/Contract Tests
   (design system,         (shared MapLibre      (provider auth +      (backend tests,
    shared map pkg,        package, rescue        catalog verify)       typecheck, build,
    rescue parity,         migration, legacy      metadata only,        visual regression)
    a11y, visual reg)      Leaflet removal)      SQLite OK)
        │                      │                      │
        └──────────────────────┼──────────────────────┘
                               ▼
                    Phase 4B (download + storage)
                               │
                               ▼
                    Phase 4C (processor + validation)
                               │
                               ▼
                    Phase 4D (UI + TiTiler) + Phase 4-Parallel (boundaries/infra/pop)
                               │
                               ▼
                         Phase 5 (3D data: buildings, depth)
                               │
                               ▼
                         Phase 6 (field comms) + Phase 7 (hardening)
                               │
                               ▼
                    Deployment Phase (BLOCKED — separate auth)
```

### 6.3 Realistic Effort Estimates (Corrected)

| Phase | Effort | Complexity | Key Risks |
|---|---|---|---|
| **3A closure** | 2–3 weeks | Medium | Spatial index perf; WKT→geometry migration; test flakiness |
| **3A-UX** | 4–6 weeks | Medium-High | Bundle size; mobile globe rebuild/sync; Leaflet removal regression |
| **3 (Canonical map)** | 3–4 weeks | Medium | Workspace decision; component API design; parity approval |
| **4A** | 2–3 weeks | Medium | Provider credential issues; CDSE OAuth; ASF Earthdata; MPC SAS |
| **4B** | 2–4 weeks | High | Download reliability; bandwidth; quota; checksum verification |
| **4C** | 6–10 weeks | Very High | Processor correctness; false positives; validation data gap; compute |
| **4D** | 3–4 weeks | Medium | TiTiler ops; swipe UX; provenance panel completeness |
| **4-Parallel** | 3–4 weeks | Medium | GADM license (use Natural Earth); OSM import scale; WorldPop raster→vector |
| **5** | 8–12 weeks | Very High | Building footprint license; flood extent ground truth; depth model validation |
| **6** | 6–8 weeks | High | Policy approval; provider costs; hardware decisions |
| **7** | 4–6 weeks | High | Security audit; load test scale; observability maturity |

**Total to Phase 4D exit:** ~24–38 weeks (6–9 months) from Phase 3A closure, **sequential gates respected**.

---

## 7. Dependencies and Realistic Effort

### 7.1 Genuine PostgreSQL/PostGIS Dependencies

| Workstream | Requires PG/PostGIS? | Why |
|---|---|---|
| Spatial queries (ST_DWithin, ST_Intersects, bbox) | **Yes** | PostGIS indexes/functions |
| Vector tile serving (MVT/PMTiles) | **Yes** | Geometry simplification, zoom-level generation |
| Satellite flood extent storage | **Yes** | `GEOMETRY(MULTIPOLYGON, 4326)` + GIST index |
| Admin boundaries / infrastructure / population | **Yes** | Geometry columns + spatial indexes |
| Risk zone polygons (Phase 3C) | **Yes** | Geometry + spatial join |
| Production deployment | **Yes** | Render PostgreSQL + PostGIS |

### 7.2 SQLite-Compatible Workstreams

| Workstream | Requires PG/PostGIS? | Why |
|---|---|---|
| Phase 3A-UX (design system, shared map package) | **No** | Frontend only |
| Phase 3 (Canonical map extraction) | **No** | React components, MapLibre, Terra Draw |
| Phase 4A (Provider catalog verification) | **No** | Metadata discovery only; SQLite stores catalog |
| CI / Contract tests / Typecheck | **No** | Runs against SQLite |
| Visual regression tests | **No** | Frontend only |
| Documentation / Architecture decisions | **No** | Independent |

---

## 8. Decisions Requiring Project-Owner Approval

| # | Decision | Options | Recommendation | Required By |
|---|---|---|---|---|
| 1 | **PostgreSQL production plan** | Render paid / Supabase / Self-hosted / RDS | Render paid (simplest with existing `render.yaml`) | Phase 3A closure |
| 2 | **Satellite download provider** | CDSE (OAuth, full archive) vs ASF (public search, Earthdata download) vs MPC (STAC, SAS assets) | **Test all three in 4A**; select on demonstrated download reliability | Phase 4A start |
| 3 | **Processing engine** | pyroSAR (SNAP wrapper) vs custom Rasterio/GDAL vs commercial (EO-Learn) | **pyroSAR for 4C pilot**; evaluate custom for transparency | Phase 4C start |
| 4 | **Vector tile strategy** | Tippecanoe→PMTiles (static) vs TiTiler (dynamic) vs pg_tileserv (PostGIS) | **PMTiles for static** (boundaries, infra); **TiTiler for dynamic** (satellite) | Phase 4D / 4-Parallel |
| 5 | **AI risk model approach** | Gradient boosting (tabular) vs CNN (raster) vs hybrid | **Tabular XGBoost/LightGBM first** (explainable, less data); CNN later | Phase 5 start |
| 6 | **Building footprint source** | Microsoft Building Footprints (MIT/ODbL) vs OSM (ODbL) vs licensed commercial | **Pilot with Microsoft/OSM free**; evaluate coverage for pilot AOI | Phase 5 start |
| 7 | **GADM replacement** | Natural Earth (public domain, low-res) vs OSM admin boundaries (ODbL) vs custom | **Natural Earth for global low-res**; OSM for pilot AOI detail | Phase 4-Parallel |
| 8 | **Mobile offline architecture** | SQLite + custom sync vs Realm vs ObjectBox | **SQLite + custom sync** (consistent with backend) | Phase 6 start |
| 9 | **Deployment authorization** | Render + Vercel + PostgreSQL + DNS | **Separate written authorization required** (roadmap rule) | Deployment Phase |
| 10 | **FIRMS MAP_KEY acquisition** | Register free key; server-side storage; quota budget | **Approved for Phase 4+** when fire layer prioritized | Phase 4+ |

---

## 9. Dataset Licensing and Access — Corrected Summary

| Dataset | Access | Auth | License | Free Access | Non-Commercial Restriction | Commercial Use | Attribution | Quota/Rate Limit | Redistribution |
|---|---|---|---|---|---|---|---|---|---|
| **Sentinel-1 GRD (CDSE)** | Catalog: public; Download: OAuth2 | CDSE OAuth2 | Free, full, open (ESA) | Catalog unlimited | None | Permitted with attribution | "Contains modified Copernicus Sentinel data..." | Not documented for catalog; download bandwidth | Derived products permitted |
| **Sentinel-1 GRD (ASF)** | Catalog: public; Download: Earthdata Login | None (catalog); Earthdata (download) | Open | Catalog: 200 results/req | None | Permitted | ASF/NASA | Not documented | Derived products permitted |
| **Sentinel-2 L2A (CDSE/MPC)** | Catalog: public (CDSE/MPC); Download: OAuth2/SAS | CDSE OAuth2; MPC SAS | Free, full, open | Catalog unlimited | None | Permitted with attribution | Copernicus attribution | MPC: generous public | Derived products permitted |
| **GDACS** | Public RSS/JSON | None | JRC disclaimer | Unlimited | None | Permitted | JRC/UN OCHA | Not documented | Attribution required |
| **NASA EONET** | Public REST | None | NASA open data | Unlimited | None | Permitted | NASA | Not documented | Attribution expected |
| **USGS Earthquake** | Public GeoJSON | None | Public domain | Unlimited | None | Unrestricted | USGS | Not documented | Unrestricted |
| **NASA FIRMS** | Public API | MAP_KEY (free) | NASA open data | 5,000 txn/10 min | None | Permitted | NASA | 5,000/10 min | Attribution required |
| **NOAA NHC** | Public GIS/KML | None | Public domain | Unlimited | None | Unrestricted | NOAA | None | Unrestricted |
| **WHO Outbreaks** | Public API/RSS | None | Open | Unlimited | None | Permitted | WHO | None | Attribution |
| **Open-Meteo** | Public REST | None | CC BY 4.0 | 10,000 req/day | None | Permitted | Open-Meteo.com | 10k/day | Attribution required |
| **OSM** | Public API/extracts | None | ODbL 1.0 | Unlimited | **Share-alike** | Permitted (ODbL) | © OSM contributors | Tile server policy | **Share-alike** (ODbL) |
| **Natural Earth** | Public download | None | Public domain | Unlimited | None | Unrestricted | Natural Earth | None | Unrestricted |
| **GADM** | Download (registration) | None | **Academic/non-commercial** | **Academic only** | **Yes** | **Not permitted** without license | GADM | None | Restricted |
| **WorldPop** | Public download | None | CC BY 4.0 | Unlimited | None | Permitted | WorldPop | None | Attribution required |
| **JRC GSW** | Public download/EE | None | CC BY 4.0 | Unlimited | None | Permitted | JRC | None | Attribution required |
| **Microsoft Buildings** | Download/API | None | MIT / ODbL | Unlimited | None (MIT) / Share-alike (ODbL) | Permitted | Microsoft | API limits | Per license |
| **Global Power Plant DB** | Public download | None | CC BY 4.0 | Unlimited | None | Permitted | WRI | None | Attribution required |
| **Submarine Cable Map** | Public download | None | Various | Varies | Varies | Varies | Per source | None | Per license |

**Key Corrections from Report:**
- FIRMS requires **MAP_KEY** (not zero-registration) — already documented in audit
- GADM is **non-commercial only** — cannot use in commercial product
- OSM is **ODbL share-alike** — derived products must share alike
- MPC asset access requires **SAS tokens** — not implemented in Phase 2B.2C
- CDSE download requires **OAuth2 client credentials** — not configured by default

---

## 10. Argos Atlas Claims — Verification Status

| Claim | Source | Verification Status | Notes |
|---|---|---|---|
| 200,000+ cameras | Landing page | **Unverified** | Real-time counter; no independent audit |
| 18,838 live video streams | Landing page | **Unverified** | Subset of cameras |
| 190+ countries | Landing page | **Unverified** | |
| 17,291 flights | Landing page | **Unverified** | Real-time ADS-B counter |
| 145 military aircraft | Landing page | **Unverified** | |
| 342 OFAC-sanctioned aircraft | Landing page | **Unverified** | |
| 21,125 ships | Landing page | **Unverified** | Real-time AIS counter |
| 1,539 OFAC-sanctioned vessels | Landing page | **Unverified** | |
| 16 active frontlines | Landing page | **Unverified** | |
| 1,774 verified war events (90 days) | Landing page | **Unverified** | |
| 1,330 with video (GeoConfirmed) | Landing page | **Unverified** | |
| 399 geolocated news items | Landing page | **Unverified** | |
| 221 risk zones | Landing page | **Unverified** | |
| 34,936 power plants | Landing page | **Unverified** | |
| 47,927 airports | Landing page | **Unverified** | |
| 1,081 ports | Landing page | **Unverified** | |
| 4,072 data centers | Landing page | **Unverified** | |
| 5,356 dams | Landing page | **Unverified** | |
| 1,594 people (Forbes) | Landing page | **Unverified** | |
| 4,123 companies | Landing page | **Unverified** | |
| 6 active WHO outbreaks | Landing page | **Unverified** | |

**Policy:** All Argos Atlas numerical claims in the research report must be prefixed with "**Unverified (Argos landing page, 2026-11-17):**" or moved to an appendix marked "Unverified Reference Data."

---

## 11. Cost Estimates — Revised with Clear Separation

### 11.1 Free Software / Open Data (Zero License Cost)

| Capability | Software | Data Source | Hosting/Compute Needed |
|---|---|---|---|
| Disaster event layers | MapLibre + Tippecanoe | USGS, GDACS, EONET, FIRMS | Static hosting (PMTiles) or dynamic (TiTiler) |
| Admin boundaries | Tippecanoe | Natural Earth, OSM | Static hosting |
| Infrastructure (power, ports, cables) | Tippecanoe | OSM, Global Power Plant DB, Submarine Cable Map | Static hosting |
| Population exposure | Tippecanoe + raster tools | WorldPop | Static hosting |
| Satellite catalog discovery | Existing code | CDSE, ASF, MPC | None (API calls only) |
| Weather context | Existing code | Open-Meteo | None (in-process cache) |

### 11.2 Hosting / Compute / Bandwidth / Storage (Recurring Costs)

| Item | Estimate | Basis | Verified? |
|---|---|---|---|
| **PostgreSQL production** (Render) | $50–200/mo | Managed PG 16 + PostGIS; persistent disk | **Unverified** — Render pricing varies |
| **Redis production** (if adopted) | $20–50/mo | Upstash/Render managed Redis | **Unverified** — Not yet adopted |
| **TiTiler hosting** | $50–150/mo | Container/Lambda for dynamic COG tiling | **Unverified** — Depends on traffic |
| **Satellite download bandwidth** | $50–200/mo | 1–3 GB/product; pilot AOI ~10 products/mo | **Unverified** — CDSE/ASF egress varies |
| **Satellite processing compute** | $200–500/mo | GPU instances (SAR); 1–2 jobs/day pilot | **Unverified** — GPU cloud pricing varies |
| **Custom domain + TLS** | $20–50/yr | Vercel/Render + DNS | **Verified** — Standard pricing |
| **F:\RESQNET-DATA storage** | $0 (local NVMe) | 30 GiB quota on existing disk | **Verified** — Local only |

### 11.3 Potential License Costs (If Triggered)

| Item | Estimate | Trigger |
|---|---|---|
| **GADM commercial license** | Unknown | If GADM used in commercial product (not recommended) |
| **Microsoft Building Footprints (commercial)** | Varies | If OSM coverage insufficient for pilot AOI |
| **Submarine Cable Map commercial** | Varies | If redistribution required |
| **Sentinel commercial redistribution** | None (ESA permits) | N/A |

---

## 12. Summary of Required Source Report Updates

### 12.1 Must-Fix (Factual Errors)
1. Event count: 920 → **1,123 verified** (with provider breakdown unverified)
2. Refresh endpoints auth: Public → **rescue_operator**
3. Phase naming: 3B/3B.1–3B.4 → **Phase 4 / 4A–4D** (per roadmap)
4. RQ/Redis recommendation → **Reject** (DB-native leases/fencing exist)
5. "Single blocking dependency" → **False**; parallel workstreams exist

### 12.2 Must-Expand (Incomplete Technical Detail)
6. Sentinel-1 flood detection: Add calibration, speckle, terrain correction, orbit/angle, permanent water, validation, false-positive limitations
7. Dataset licensing: Distinguish free/non-commercial/commercial/attribution/quota/redistribution per source
8. Argos Atlas numbers: Mark all as **Unverified (landing page snapshot)**

### 12.3 Must-Revise (Overstated/Incorrect)
9. Cost estimates: Separate free software/data from hosting/compute/bandwidth/storage; mark unverified
10. Phase roadmap: Normalize to `IMPLEMENTATION_ROADMAP.md`; show parallelizable workstreams

---

## 13. Next Steps (No Implementation)

1. **Apply text corrections** above to a working copy of the research report (not the published version)
2. **Resolve unverified facts** via:
   - DB query for disaster_events provider breakdown
   - Legal review of CDSE/ASF/MPC commercial terms
   - GADM license confirmation (already known: non-commercial)
3. **Phase 3A closure** remains the immediate priority: PostgreSQL + PostGIS integration test
4. **Parallel workstream planning** for 3A-UX, Phase 3, Phase 4A can begin after 3A closure decision

---

**End of Review Document**

*This document corrects and analyzes `docs/TECHNICAL_RESEARCH_REPORT.md`. The original report remains unchanged. No implementation, migration, or deployment actions have been taken. All decisions require explicit project-owner approval.*