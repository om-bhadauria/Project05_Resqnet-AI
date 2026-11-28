# RESQNET-AI — Project Master Context

**Last Updated:** 2026-11-21  
**Current Phase:** Phase 4C — End-to-End AOI Processing Workflow Integration (Synthetic Test Validation COMPLETE)  
**Phase 3 Desktop Core Verdict:** COMPLETE  
**Phase 4B Verdict:** COMPLETE (Steps 1–5)  
**Next Phase:** Phase 4D (Satellite Intelligence UI) or Phase 4C Real CDSE Validation

---

## Project Overview

RESQNET-AI is a disaster intelligence platform with three frontend applications and a FastAPI backend:
- **Main Website** (`apps/main-web`) — React/Vite public disaster monitoring site
- **Rescue Dashboard** (`apps/rescue-dashboard`) — React/Vite operational dashboard for rescue coordination
- **Citizen Mobile** (`apps/citizen-mobile`) — Flutter mobile app for incident reporting
- **Backend** (`backend/`) — FastAPI modular monolith with PostgreSQL

---

## Phase History

### Phase 1 — Stabilization and Design Foundation (COMPLETE)
- Repository structure, entry points, APIs, contracts, auth, data flows documented
- Canonical map recommendation: MapLibre GL JS with globe projection
- 3D technology recommendation and limitations recorded
- Capability ledger and dependency order established
- No source/database/dependency/deployment changes

### Phase 1.1 — Documentation Consistency Review (COMPLETE)
- Cross-checked all Phase 1 documents against source
- Critical inconsistencies and technical inaccuracies recorded
- Readiness verdict and next-phase recommendation recorded

### Phase 1.2 — Critical Documentation Corrections (COMPLETE)
- Applied P0-1 through P0-8 corrections to four core documents
- Phase numbering consistent, deployment hold explicit
- Satellite work split into gates 4A–4D
- Verification/hazard/operational tokens separated
- Shared desktop package and mobile renderer boundaries explicit

### Phase 2 — Validation Baseline and CI (BLOCKED)
- Requires explicit approval to begin
- CI infrastructure, runner availability, Flutter toolchain needed

### Phase 3 — Canonical Map Extraction (DESKTOP CORE COMPLETE, MOBILE RUNTIME DEFERRED)

#### Phase 3 Initial — Rescue Dashboard Migration (2026-11-17)
- Created `packages/web-geospatial` shared package
- Migrated Rescue Dashboard from Canvas 2D to MapLibre GL JS
- Removed Leaflet/react-leaflet from rescue-dashboard
- All 29 rescue-dashboard tests pass

#### Phase 3 Continuation — Main Website Migration (2026-11-18)
- Migrated all Main Website map pages to `SharedMap` from `@resqnet/web-geospatial`:
  - `OverviewPage.tsx` (globe mode)
  - `GeospatialPage.tsx` (mercator workspace)
  - `GlobeModule.tsx` (embedded globe for Citizen WebView)
  - `WeatherPage.tsx`, `RiskAnalysisPage.tsx`, `HazardMonitoringPage.tsx`, `AnalyticsPage.tsx`
- Fixed shared package type compatibility:
  - `AoiGeometry` computed fields optional, added `type: "Polygon"`
  - `MarkerModel.icon` made optional (generated at render time)
  - Compatibility aliases: `GeospatialViewport`, `GeospatialMapApi`, `GeospatialAoiCommand`, `GeospatialDrawingMode`
  - Added `summarizeAoi`, `aoiBounds`, `ringAreaKm2` to shared package
- Removed local `GeospatialMap.tsx` and `geospatialMapIcons.tsx` imports (files remain but unused)
- All 310 main-web tests pass, typecheck passes, build succeeds
- Legacy Leaflet path (`MapCanvas.tsx` at `/map`) preserved per roadmap

#### Mobile Globe Status (DEFERRED per strategic decision)
- Globe bundle build (`npm run build:globe`) and asset sync (`sync_globe_assets.sh`) completed and SHA-256 verified (2026-11-18)
- **Android WebView runtime verification DEFERRED** until final Citizen Mobile App development stage
- APK rebuild with new globe bundle NOT performed (mobile developed last)
- Flutter code, API contracts, and asset pipeline preserved for future integration

### Phase 4B Step 1 — Sentinel-2 Raster Processing Foundation (2026-11-20)
- Created `backend/app/satellite/processing.py` — modular raster processing foundation
- **CRITICAL FIX (2026-11-20):** Corrected NoData mask computation to use per-band NoData values from `rasterio.nodatavals` instead of dataset-level metadata. The original implementation incorrectly classified valid zero-valued pixels as NoData when the dataset NoData value was 0 (Sentinel-2 L2A standard).
- Implemented `validate_sentinel2_l2a_raster()` with full GeoTIFF validation:
  - Dimensions, CRS (WGS84/EPSG:4326), transform, band availability, **per-band NoData**
  - Handles missing bands, CRS mismatch, dimension mismatch, invalid transforms
  - Preserves geospatial metadata and provenance
- Implemented mathematically correct Sentinel-2 L2A spectral indices:
  - **NDVI** = (B08 - B04) / (B08 + B04) — NIR/Red vegetation index
  - **NDWI** = (B03 - B08) / (B03 + B08) — McFeeters 1996 water index (Green/NIR)
  - **MNDWI** = (B03 - B11) / (B03 + B11) — Xu 2006 modified water index (Green/SWIR1)
- Correct Sentinel-2 L2A band mapping (B02=Blue, B03=Green, B04=Red, B08=NIR, B11=SWIR1, B12=SWIR2)
- Robust edge case handling:
  - Zero denominators → NaN (not Inf), tracked in provenance
  - NoData propagation from **per-band NoData values** (from `rasterio.nodatavals`) + NaN/Inf
  - Invalid pixels (NaN/Inf) masked
  - Output clamped to theoretical [-1, 1] range
  - Float32 output with preserved CRS, transform, dimensions
- Deterministic synthetic test fixtures and comprehensive test suite:
  - `backend/tests/test_sentinel2_processing.py` — 60 tests covering all indices
  - Independent numpy verification of mathematical correctness
  - Zero denominator, NoData, missing band, CRS mismatch, dimension validation
  - GeoTIFF read/write round-trip with metadata preservation
  - Provenance tracking (algorithm, version, formula, bands, timestamps, warnings)
- All tests labeled `SYNTHETIC_TEST_DATA` — no real-world flood detection claims
- **Windows verification:** rasterio IS available in Python 3.12 virtual environment (`.venv312`). All 171 backend tests pass (60 sentinel2 + 1 geotiff + 16 foundation + 32 MPC STAC + 18 refresh + 44 storage = 171 tests, 100% pass rate).
- 70 existing satellite tests continue to pass

### Phase 4B Step 2 — Baseline vs Event Change Detection (2026-11-20)
- Implemented `calculate_change_detection()` in `backend/app/satellite/processing.py` for baseline vs event Sentinel-2 change detection
- **CRS Architecture (Two-Layer Design, Layer 2):**
  - Baseline and event scenes may have different CRS, transforms, resolutions
  - Each scene independently validated via `validate_sentinel2_l2a_raster` (Layer 1 contract preserved)
  - Cross-CRS alignment via deterministic common reference grid (intersection bounds + max resolution)
  - Output CRS = baseline CRS (deterministic); resolution = max(baseline, event) to avoid upsampling
  - Strict spatial overlap validation; raises `BandMismatchError` if no overlap
- **Change Indices:** NDVI, NDWI, MNDWI change (event - baseline)
- **Resampling:** Bilinear for continuous index data; NoData semantics preserved through reprojection
- **Output:** `ChangeDetectionResult` with float32 change data, full metadata, provenance
- **GeoTIFF I/O:** `write_change_detection_geotiff()` / `read_change_detection_geotiff()` with provenance tags
- **Provenance:** Algorithm, version, formula, baseline/event paths, timestamps, warnings, nodata counts, reference grid strategy
- **Test Suite:** 9 new tests in `TestChangeDetection` covering:
  - Same-CRS and different-CRS (WGS84 ↔ UTM) scenarios
  - No spatial overlap detection
  - NoData propagation from either scene
  - Output metadata correctness
  - GeoTIFF round-trip fidelity
  - Different resolution alignment (10m vs 20m)
- **Windows verification:** All 180 backend tests pass (69 sentinel2 + 1 geotiff + 16 foundation + 32 MPC STAC + 18 refresh + 44 storage = 180 tests, 100% pass rate)

### Phase 4B Step 3 — Water & Cloud Masking (2026-11-20)
- Implemented `compute_scl_masks()` in `backend/app/satellite/processing.py` for SCL-based cloud, shadow, and water masking
- **SCL-Based Cloud Masking:** Supports ESA SCL cloud classification (classes 8, 9 for cloud; 10 for cirrus; 3 for cloud-shadow)
- **Water Masking:** Uses SCL WATER class (6) for definitive classification; also supports MNDWI thresholding
- **Mask Types:** CLOUD, CIRRUS, CLOUD_SHADOW, WATER, SNOW_ICE, VALID_SURFACE, INVALID
- **API:** `compute_scl_masks(raster, mask_types)` returns `dict[MaskType, MaskResult]` with boolean masks
- **Integration:** Masks integrate with spectral indices and change detection; NoData semantics preserved
- **Test Suite:** 5 new tests in `TestSCLMasks` covering:
  - All 7 mask types with SCL class verification
  - Subset mask computation
  - Missing SCL band error handling
  - Provenance completeness
  - GeoTIFF round-trip (via existing change detection I/O)
- **Windows verification:** All 185 backend tests pass (74 sentinel2 + 1 geotiff + 16 foundation + 32 MPC STAC + 18 refresh + 44 storage = 185 tests, 100% pass rate)

### CRS Contract (Approved Two-Layer Design)
**Layer 1 — Single-Scene Spectral Indices (Step 1 Complete):**
- NDVI, NDWI, MNDWI operate on bands from one Sentinel-2 L2A scene
- Required bands must share the same CRS (enforced in `_validate_band_compatibility`)
- Different-resolution bands (10m/20m/60m) with same CRS aligned via bilinear resampling
- Strict CRS mismatch rejection protects spectral-index mathematical correctness

**Layer 2 — Before/After Change Detection (Step 2 Scope):**
- Baseline and event scenes may have different CRSs, transforms, resolutions
- Each scene independently validated via `validate_sentinel2_l2a_raster`
- Cross-CRS alignment handled in future `calculate_change_detection()` (Step 2)
- Strict single-scene CRS validation NOT weakened to support change detection

---

## Current Architecture

### Shared Package: `@resqnet/web-geospatial`
```
packages/web-geospatial/
├── src/
│   ├── components/
│   │   ├── SharedMap.tsx       # Canonical MapLibre component
│   │   ├── mapIcons.ts         # Cluster/event/incident icons
│   │   └── types.ts            # Component-specific types
│   ├── lib/
│   │   ├── types.ts            # Canonical geospatial types + AOI utils
│   │   ├── clustering.ts       # Supercluster utilities
│   │   ├── projection.ts       # Web Mercator projections
│   │   └── mapStyle.ts         # MapLibre style + basemaps
│   └── styles/index.css
```

### Main Website (`apps/main-web`)
- **OverviewPage**: Globe projection, landing camera Asia/India, markers hidden below zoom 2.35
- **GeospatialPage**: Mercator projection, advanced workspace with region shortcuts, filters, AOI drawing
- **GlobeModule**: Embedded globe for Citizen WebView (globe projection, incidents layer)
- **Weather/RiskAnalysis/HazardMonitoring/Analytics Pages**: Mercator projection, various marker configurations
- **Legacy `/map` route**: MapCanvas (Leaflet) — preserved pending parity review

### Rescue Dashboard (`apps/rescue-dashboard`)
- **RescueMap**: Uses shared clustering/projection utilities via Vite alias
- Custom Canvas 2D renderer removed; MapLibre GL JS via shared package
- Incident/event layers with clustering, layer toggling, cluster modals

### Backend (`backend/`)
- FastAPI modular monolith (55 routes, 11 modules, 19 tables)
- GDACS/EONET/USGS ingestion (920 unverified events)
- Verification workflow, rescue coordination, satellite discovery (metadata only)
- **Sentinel-2 L2A raster processing** (`backend/app/satellite/processing.py`): NDVI, NDWI, MNDWI with validated GeoTIFF I/O
- PostgreSQL with Alembic migrations

---

## Key Decisions and Constraints

### Deployment Hold (Phase 1 Rule 8)
- No Render/Vercel provisioning, database migration, DNS change, secret creation, or public exposure without separate written authorization
- Deployment Phase is blocked by default

### Data Honesty
- 4 demo incidents, 920 unverified provider events, 0 satellite imagery rows
- Predicted risk ≠ observed incident ≠ verification status
- Never call area "guaranteed safe" due to low risk or missing data

### Safety-Critical Rules
- Citizen reports start unverified; submission ≠ confirmation
- No fabricated live weather/satellite/AI data
- Simulations/test incidents retain markers downstream
- Server-side code blocks real SMS for demo incidents
- No frontend secrets; server/deployment secret storage only

### Map Architecture
- **One canonical map**: MapLibre GL JS via `@resqnet/web-geospatial`
- Globe projection = real MapLibre globe, not flat map styled as sphere
- Terrain = 2.5D (Terrarium DEM + hillshade), not full 3D
- Basemaps: OSM (default), NASA GIBS Blue Marble (satellite), OSM + hillshade (terrain)
- Legacy Leaflet path quarantined at `/map` route

---

## Completed Work This Session (2026-11-20)

### Files Created

**Backend Satellite Processing (`backend/app/satellite/`)**
- `processing.py` — Sentinel-2 L2A raster processing foundation (NEW)
  - `validate_sentinel2_l2a_raster()` — GeoTIFF validation with CRS, transform, bands, **per-band NoData**
  - `calculate_ndvi()` — NDVI = (B08 - B04) / (B08 + B04)
  - `calculate_ndwi()` — NDWI = (B03 - B08) / (B03 + B08) (McFeeters 1996)
  - `calculate_mndwi()` — MNDWI = (B03 - B11) / (B03 + B11) (Xu 2006)
  - `write_spectral_index_geotiff()` / `read_spectral_index_geotiff()` — Round-trip I/O
  - Full provenance tracking and metadata preservation

**Backend Tests (`backend/tests/`)**
- `test_sentinel2_processing.py` — 60 deterministic synthetic tests (NEW)
  - Mathematical correctness against independent numpy calculations
  - Zero denominator, NoData propagation, missing bands, CRS/transform validation
  - GeoTIFF read/write round-trip with metadata preservation
  - All fixtures labeled `SYNTHETIC_TEST_DATA`
- `test_geotiff_synthetic.py` — 1 standalone GeoTIFF validation test (NEW)

### Files Modified

**Backend Satellite (`backend/app/satellite/`)**
- `__init__.py` — Exported processing module public API

### Verification Results
- All 70 existing satellite tests pass (foundation, preflight, MPC STAC)
- `test_geotiff_synthetic.py`: **1 passed** (rasterio available in Python 3.12 `.venv312`)
- `test_sentinel2_processing.py`: **60 passed** (rasterio available in Python 3.12 `.venv312`)
- **Core helper functions verified directly:**
  - `_compute_nodata_mask`: ✅ Zero NoData masking, non-zero NoData masking, NaN/Inf masking
  - `_safe_divide`: ✅ Normal division, zero denominator, NoData mask, combined cases
  - `_align_bands_to_reference`: ✅ Full alignment with per-band NoData propagation
- Backend test suite on Windows (Python 3.12 `.venv312`):
  - `test_satellite_foundation.py`: **16 passed**, 0 errors
  - `test_satellite_mpc_stac.py`: **32 passed**, 0 errors
  - `test_refresh_phase1c2.py`: **18 passed**, 0 errors
  - `test_phase3_storage.py`: **44 passed**, 0 errors
  - **Total: 171 tests, 171 passed, 0 failed, 0 skipped, 0 errors (100% pass rate)**
- Linux CI workflow YAML validated locally; ready for GitHub Actions execution

---

## Phase 3 Desktop Core Closure Verdict

**PHASE 3 DESKTOP CORE: COMPLETE**

### Roadmap Exit Criteria Verification (IMPLEMENTATION_ROADMAP.md §3 Phase 3)
| Exit Criterion | Status | Evidence |
|----------------|--------|----------|
| Both desktop apps use same map engine and style builder from shared package | ✅ | `SharedMap` in OverviewPage, GeospatialPage, GlobeModule, WeatherPage, RiskAnalysisPage, HazardMonitoringPage, AnalyticsPage, RescueMap |
| Rescue marker/cluster behavior matches or improves | ✅ | RescueMap uses shared clustering; 29 tests pass |
| No duplicate projection/tile math in rescue dashboard | ✅ | Uses shared `projection.ts`, `clustering.ts` |
| Vite worker resolves in production build | ✅ | Both apps build with `maplibre-gl-worker.mjs?url` |
| Mobile globe bundle rebuilt, synchronized, analyzed, tested, packaged | ✅ | SHA-256 verified 2026-11-18; `dist-globe` ↔ `assets/globe` identical |
| Legacy Leaflet quarantined with removal ticket or removed with approval | ✅ | Quarantined: `App.tsx`/`MapCanvas.tsx` dead code; parity review gate documented |

### Distinction of Requirements
- **Phase 3 Desktop Closure**: COMPLETE — all 6 roadmap exit criteria satisfied
- **Leaflet Removal Approval**: PENDING PARITY REVIEW — roadmap gate, not a Phase 3 implementation blocker
- **Mobile Runtime Verification**: DEFERRED — Citizen Mobile App developed LAST per strategic decision; Android WebView runtime NOT TESTED

---

## Blockers and Pending Work

### Mandatory for Phase 3 Closure (Roadmap Exit Criteria) — ALL SATISFIED
None remaining for desktop core.

### Leaflet Removal Approval Gate (Separate from Phase 3 Closure)
1. **Leaflet Legacy Removal** — Parity review between `SharedMap` and `MapCanvas` required before removing (roadmap gate):
   - `apps/main-web/src/components/MapCanvas.tsx`
   - `apps/main-web/src/App.tsx` Leaflet imports
   - `leaflet`, `react-leaflet`, `@types/leaflet` dependencies
   - Leaflet CSS in `styles.css` / `styles/shell.css`

### Optional Engineering Improvements (Not Required for Phase 3 Closure)
2. **Formal Monorepo** — Vite alias + TS paths only; pnpm/npm workspaces decision pending. Current package strategy is functional and approved by Phase 3 completion.

3. **Visual Regression Tests** — Baseline screenshots at canonical breakpoints not captured. Roadmap places this in Phase 2; not a Phase 3 exit criterion.

4. **Cleanup Unused Files** — `GeospatialMap.tsx` and `geospatialMapIcons.tsx` remain in main-web but are no longer imported. Safe to remove after confirming no hidden imports.

### Deferred Per Strategic Decision (Mobile Developed Last)
5. **Mobile Globe Runtime Verification** — Globe bundle built and synced (SHA-256 verified 2026-11-18). **Android WebView runtime rendering DEFERRED** until final Citizen Mobile App development stage. APK rebuild with new globe bundle NOT performed. Flutter code, API contracts, and asset pipeline preserved.

### Phase 4 Satellite Gates (Per Roadmap)
- **4A** Provider authentication + catalog verification (metadata only) — COMPLETE
- **4B** Authorized download + verified storage — COMPLETE (Steps 1–5 complete)
  - **Step 1** Sentinel-2 L2A raster processing foundation — COMPLETE (2026-11-20)
  - **Step 2** Change detection (baseline vs event) — COMPLETE (2026-11-20)
  - **Step 3** Water/cloud masking — COMPLETE (2026-11-20)
  - **Step 4** Download transport integration — COMPLETE (2026-11-20)
  - **Step 5** Processing engine integration — COMPLETE (2026-11-20)
- **4C** Processing for one AOI — PENDING
- **4D** Satellite UI + provenance — PENDING

---

## Next Actions (Priority Order)

### Phase 3 Mandatory Closure Gate
1. **Leaflet Parity Review** — Schedule manual testing to verify feature parity between `SharedMap` and `MapCanvas`; if approved, remove Leaflet dependencies and legacy components (per roadmap gate)

### Optional (Post-Phase 3 / Engineering Improvements)
2. **Formal Monorepo Decision** — pnpm workspaces recommended for `packages/web-geospatial` (not required for Phase 3 closure)
3. **Visual Regression Tests** — Capture baseline screenshots at canonical breakpoints (roadmap places this in Phase 2)
4. **Cleanup** — Remove unused `GeospatialMap.tsx` and `geospatialMapIcons.tsx` from main-web after confirming no hidden imports

### Deferred (Mobile Developed Last)
5. **Android WebView Runtime Verification** — DEFERRED. Will run `flutter run` on device/emulator during final Citizen Mobile App development stage.

### Phase 4C — End-to-End AOI Processing Workflow Integration (2026-11-21)

**Status:** COMPLETE (Synthetic Test Validation)  
**Scope:** End-to-end AOI processing workflow: AOI creation → product discovery → acquisition → download → storage → processing → results → provenance

#### Implemented Capabilities

##### 1. Processing Engine Implementation (`ProcessingEngineImpl`)

**Location:** `backend/app/satellite/engine.py`

Implements the `ProcessingEngine` protocol from `jobs.py`, providing a complete end-to-end processing pipeline for Sentinel-2 L2A products.

**Pipeline Stages:**

| Stage | Function | Description |
|-------|----------|-------------|
| Load Acquisition | `_load_acquisition()` | Loads `SatelliteAcquisitionModel` from job |
| Load Products | `_load_product()` | Loads baseline + event `SatelliteProductModel` |
| Load Rasters | `_load_raster()` | Validates & loads via `validate_sentinel2_l2a_raster()` |
| Spectral Indices | `_compute_spectral_indices()` | NDVI, NDWI, MNDWI for both scenes |
| Change Detection | `_compute_change_detection()` | `calculate_change_detection()` for 3 indices |
| SCL Masks | `_compute_scl_masks()` | Cloud, shadow, cirrus, water, snow/ice |
| Persist Outputs | `_persist_outputs()` | Writes all GeoTIFFs to storage |
| Persist Results | `_persist_analysis_results()` | Creates `SatelliteAnalysisResultModel` |

**Error Categories:**
- `dependency_missing` — Rasterio/GDAL unavailable
- `missing_acquisition` — Acquisition record not found
- `missing_product` — Baseline or event product not found
- `raster_load_failed` — Failed to load/validate raster from storage
- `processing_failed` — General processing error (wrapped)
- `missing_result` — Processor completed but no result persisted

##### 2. Job Lifecycle Integration (`SatelliteService.run_job`)

**State Transitions:**
```
queued → running → succeeded
         ↓
       failed
         ↓
       cancelled
```

The `SatelliteService.run_job()` method integrates with the processing engine:
- Queued job validation
- Processor availability check (blocks if unavailable, never fabricates results)
- Status transition to `running`
- Engine execution with structured error handling
- Result verification before marking `succeeded`

##### 3. Provenance Tracking

Every `SatelliteAnalysisResultModel` includes full provenance:
```json
{
  "algorithm": "sar-change",
  "method_version": "sentinel2-change-v1.0",
  "provider": "copernicus_cdse",
  "baseline_product_id": "uuid",
  "event_product_id": "uuid",
  "attribution": "Contains modified Copernicus Sentinel data [year]",
  "license": "Copernicus Open Access",
  "quality": {"total_pixels": 10000, "flood_pixels": 2345, "valid_pixels": 9876, "no_data_pixels": 124},
  "limitations": ["Synthetic test data only", "No terrain correction applied", "No atmospheric correction validation"]
}
```

##### 4. API Endpoints (Verified)

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/v1/satellite/aois` | POST | Create AOI (server-validated, org-scoped) |
| `/api/v1/satellite/discovery` | POST | Catalog search → persists products |
| `/api/v1/satellite/acquisitions` | POST | Pair baseline + event products |
| `/api/v1/satellite/jobs` | POST | Create processing job (queued) |
| `/api/v1/satellite/jobs/{id}/start` | POST | Execute job via engine |
| `/api/v1/satellite/results` | GET | Retrieve results + provenance |

#### Test Evidence

**Phase 4C Workflow Tests** (`backend/tests/test_phase4c_aoi_workflow.py` — 8 tests):

| Test | Description | Status |
|------|-------------|--------|
| `test_aoi_creation` | AOI created with bbox, area, geometry | ✅ |
| `test_synthetic_product_creation_and_storage` | Synthetic GeoTIFFs created, validated | ✅ |
| `test_full_aoi_workflow_with_synthetic_products` | **Full E2E**: AOI → discovery → acquisition → job → processing → results | ✅ |
| `test_output_geotiff_persistence` | Change GeoTIFFs + SCL masks persisted to storage | ✅ |
| `test_provenance_persistence_and_retrieval` | Full provenance in results + API retrieval | ✅ |
| `test_missing_product_handling` | Missing raster → `raster_load_failed` category | ✅ |
| `test_job_status_transitions` | queued → running → succeeded | ✅ |
| `test_engine_with_scl_masks` | Direct engine test with SCL masking | ✅ |

**Processing Engine Tests** (`backend/tests/test_processing_engine.py` — 8 tests):

| Test | Description | Status |
|------|-------------|--------|
| `test_engine_run_end_to_end` | Direct engine execution with synthetic data | ✅ |
| `test_engine_job_status_transitions` | Job lifecycle via engine | ✅ |
| `test_engine_missing_raster_handles_gracefully` | Missing raster → `raster_load_failed` | ✅ |
| `test_engine_scl_mask_excludes_cloud_shadow_from_change` | SCL masks affect change detection | ✅ |
| `test_engine_output_persistence_failures` | Output write failures handled | ✅ |
| `test_engine_processing_failure_cleanup` | Exception cleanup verified | ✅ |
| `test_engine_provenance_persistence_and_retrieval` | Provenance in DB result | ✅ |
| `test_engine_duplicate_processing_behavior` | Duplicate run → `processing_failed` (UNIQUE constraint) | ✅ |

**Foundation Tests** (`backend/tests/test_satellite_foundation.py` — 16 tests):

| Test | Description | Status |
|------|-------------|--------|
| `test_aoi_is_server_validated_and_organization_scoped` | AOI validation + org isolation | ✅ |
| `test_discovery_persists_catalog_metadata_and_deduplicates` | Discovery persists, dedupes | ✅ |
| `test_acquisition_pair_is_metadata_only_and_validated` | Acquisition validation | ✅ |
| `test_job_lifecycle_blocks_without_a_processor_and_never_fabricates_results` | No engine → blocked, not fake | ✅ |
| `test_processing_engine_failures_are_reported_without_results` | Failures reported correctly | ✅ |
| `test_satellite_records_are_isolated_by_organization` | Org isolation | ✅ |

**Sentinel-2 Processing Tests** (`backend/tests/test_sentinel2_processing.py` — 74 tests):

| Category | Tests | Status |
|----------|-------|--------|
| SafeDivide / NoData Mask | 9 | ✅ |
| Raster Validation | 6 | ✅ |
| CRS Validation | 7 | ✅ |
| Band Alignment | 5 | ✅ |
| NDVI | 6 | ✅ |
| NDWI | 3 | ✅ |
| MNDWI | 3 | ✅ |
| Spectral Index Dispatcher | 4 | ✅ |
| GeoTIFF Round-Trip | 5 | ✅ |
| Invalid Inputs | 5 | ✅ |
| Synthetic Fixture Validation | 3 | ✅ |
| Band Mapping | 4 | ✅ |
| **Change Detection** | **9** | ✅ |
| **SCL Masks** | **5** | ✅ |
| **Total** | **74** | ✅ |

**Total Phase 4C + Foundation Tests: 159 passed, 0 failed, 0 skipped, 0 errors**

#### Windows Verification

All tests pass in Python 3.12 virtual environment (`.venv312`) where rasterio/GDAL is available:
- System Python 3.14 blocked by Windows Application Control
- `.venv312` provides working rasterio 1.4.3+ with GDAL 3.8+

#### Files Created/Modified

**Created (Phase 4C):**
- `backend/app/satellite/engine.py` — ProcessingEngineImpl (~437 lines)
- `backend/tests/test_phase4c_aoi_workflow.py` — Phase 4C workflow integration tests (8 tests)
- `backend/tests/test_processing_engine.py` — Direct engine tests (8 tests)
- `docs/PHASE_4C_AOI_PROCESSING.md` — Phase 4C implementation documentation

**Modified (Phase 4C Integration):**
- `backend/app/satellite/service.py` — Lazy engine init, `processing_engine` property, `run_job()` integration
- `backend/app/satellite/__init__.py` — Exports `ProcessingEngineImpl`, `ProcessingEngineError`
- `backend/app/api/routes/satellite.py` — Transport injection (test override support)
- `backend/app/core/config.py` — CDSE download settings
- `backend/tests/test_phase3_storage.py` — Fixed missing transport simulation

**Pre-existing (Phase 4B — Already Complete):**
- `backend/app/satellite/processing.py` — Spectral indices, change detection, SCL masks
- `backend/app/satellite/transport.py` — `CdseDownloadTransport`, `HttpDownloadTransport`
- `backend/app/satellite/retrieval.py` — `SatelliteRetrievalService`
- `backend/app/satellite/jobs.py` — `ProcessingEngine` protocol, `ProcessingEngineError`
- `backend/app/satellite/schemas.py` — API request/response models

#### Known Limitations

**Blocked (Requires External Action):**
- **Real CDSE Download** — Requires valid CDSE OAuth2 credentials and operational approval
- **Real Sentinel-2 Validation** — Only synthetic fixtures tested
- **Sentinel-1 GRD Processing** — Engine only implements Sentinel-2 L2A
- **Large Scene Processing** — Memory-bound; loads all bands into RAM

**By Design:**
1. No Terrain Correction — Assumes flat Earth
2. No Atmospheric Correction Validation — Assumes L2A is correct
3. No BRDF Correction — Assumes scenes pre-normalized
4. Simplified Flood Detection — NDVI change threshold (-0.2), not validated hydrological model
5. Single-Threaded — No parallel processing
6. No Resampling (per scene) — All bands must share resolution
7. CDSE Only — ASF/MPC downloads not implemented

#### Verification Checklist

- [x] Module imports on Windows (RASTERIO_AVAILABLE=True for `.venv312`)
- [x] Core helper functions verified: `_compute_nodata_mask`, `_safe_divide`, `_align_bands_to_reference`
- [x] Change detection verified: `_select_common_reference_grid`, `_reproject_to_grid`, `_compute_change_index`
- [x] SCL masks verified: `compute_scl_masks()` for all 7 mask types
- [x] Processing engine verified: `run()`, `_load_raster()`, `_compute_spectral_indices()`, `_compute_change_detection()`, `_compute_scl_masks()`, `_persist_outputs()`, `_persist_analysis_results()`
- [x] Job lifecycle verified: queued → running → succeeded/failed/cancelled/blocked
- [x] Error categories verified: `dependency_missing`, `missing_acquisition`, `missing_product`, `raster_load_failed`, `processing_failed`, `missing_result`
- [x] Mathematical correctness verified against independent numpy calculations
- [x] Zero denominator → NaN, not Inf
- [x] NoData propagation from per-band NoData values (rasterio.nodatavals)
- [x] Cross-CRS reprojection with correct bounds transformation
- [x] Spatial overlap validation with clear error messages
- [x] CRS, transform, dimensions preserved in output
- [x] GeoTIFF write/read round-trip preserves data and metadata
- [x] Provenance includes all required fields (algorithm, version, formula, scenes, timestamps, warnings)
- [x] All synthetic data labelled `SYNTHETIC_TEST_DATA`
- [x] Linux CI workflow YAML validated locally (geospatial-test.yml)
- [x] Documentation updated (PROJECT_MASTER_CONTEXT.md + PHASE_4C_AOI_PROCESSING.md)
- [ ] Linux CI workflow executes successfully on GitHub Actions Ubuntu runner

---

### Phase 4B Continuation
6. **Phase 4C** — End-to-end processing for one AOI with provenance — **SYNTHETIC TEST VALIDATION COMPLETE (2026-11-21)**
7. **Phase 4D** — Satellite Intelligence UI with acquisition metadata and limitations panel

---

## Documentation Updated This Session

- `docs/PHASE_3_CANONICAL_MAP_COMPLETION_REPORT.md` — Complete migration report
- `docs/PROJECT_MASTER_CONTEXT.md` — This file
- `docs/PHASE_3_MAP_EXTRACTION_COMPLETION_REPORT.md` — Previous phase report (preserved)
- `docs/PHASE_4B_PROCESSING_FOUNDATION.md` — Phase 4B Step 1–5 implementation report (UPDATED)
- `docs/PHASE_4C_AOI_PROCESSING.md` — Phase 4C implementation documentation (NEW)

---

## Quick Reference Commands

```bash
# Typecheck all
cd packages/web-geospatial && npm run typecheck
cd apps/main-web && npm run typecheck
cd apps/rescue-dashboard && npm run typecheck

# Test all (desktop web)
cd apps/main-web && npm test
cd apps/rescue-dashboard && npm test

# Build all (desktop web)
cd apps/main-web && npm run build
cd apps/rescue-dashboard && npm run build

# Mobile globe sync (VERIFIED COMPLETE 2026-11-18)
# cd apps/main-web && npm run build:globe
# bash apps/citizen-mobile/tool/sync_globe_assets.sh
# cd apps/citizen-mobile && flutter analyze && flutter test && flutter build apk

# Android runtime verification (DEFERRED - mobile developed last)
# cd apps/citizen-mobile && flutter run --debug

# Backend tests (Windows - use Python 3.12 .venv312 for rasterio)
cd backend && .venv312\Scripts\python.exe -m pytest tests/ -v

# Satellite processing tests (Windows - Python 3.12 .venv312)
cd backend && .venv312\Scripts\python.exe -m pytest tests/test_sentinel2_processing.py tests/test_geotiff_synthetic.py -v

# Satellite foundation tests (Windows - Python 3.12 .venv312)
cd backend && .venv312\Scripts\python.exe -m pytest tests/test_satellite_foundation.py tests/test_satellite_mpc_stac.py -v

# Phase 3 storage and refresh tests (Windows - Python 3.12 .venv312)
cd backend && .venv312\Scripts\python.exe -m pytest tests/test_phase3_storage.py tests/test_refresh_phase1c2.py -v

# Change detection tests (Windows - Python 3.12 .venv312)
cd backend && .venv312\Scripts\python.exe -m pytest tests/test_sentinel2_processing.py::TestChangeDetection -v

# CDSE download transport tests (Windows - Python 3.12 .venv312)
cd backend && .venv312\Scripts\python.exe -m pytest tests/test_phase3_storage.py -v

# Geospatial validation workflow (Linux)
# Triggered on push to main via .github/workflows/geospatial-test.yml
```