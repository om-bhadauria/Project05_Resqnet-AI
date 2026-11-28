# RESQNET-AI — Phase 3–4 Real Satellite Imagery Acquisition Feasibility Report

**Project Root:** `E:\project\RESQNET-AI`  
**Milestone:** Phase 3 & Phase 4 Real Satellite Imagery Acquisition Feasibility  
**Auditor:** Principal Infrastructure & Satellite Systems Lead  
**Date:** November 2026  
**Final Verdict:** **PASS** (100% Free, Zero-Account, Reproducible Satellite Acquisition & Processing Architecture Verified)

---

## 1. Existing Implementation Audit

An exhaustive audit of `backend/app/satellite/`, associated core models, the risk engine, and test suites was conducted to establish what is currently implemented, simulated, account-dependent, and genuinely operational.

### Component-by-Component Matrix

| Component | File Path | Implementation Status | Operational Nature | Account Dependence |
| :--- | :--- | :--- | :--- | :--- |
| **Catalog Provider Abstraction** | `app/satellite/provider.py` | Complete | Defines `CatalogProvider`, `ProviderProduct`, `ProviderAsset`, rate limits, error hierarchy | None |
| **Microsoft Planetary Computer (MPC) Adapter** | `app/satellite/planetary_computer.py` | Complete | Read-only STAC discovery (`sentinel-1-grd`), defensive JSON parsing, token-based pagination | **Zero Account Required** (Public STAC) |
| **Alaska Satellite Facility (ASF) Adapter** | `app/satellite/asf.py` | Complete | Search API discovery (`sentinel-1-grd`), single-page bounded query | None for search; **Account Required for Download** |
| **Copernicus CDSE Client** | `app/satellite/transport.py` | Complete | OAuth2 Client Credentials transport (`CdseDownloadTransport`) for OData `$value` downloads | **Account Required** (`client_id` & `client_secret`) |
| **Mock Download Transport** | `app/satellite/transport.py` | Complete | Deterministic synthetic asset generator with matching SHA-256 checksums for CI/CD | None (Offline/Synthetic) |
| **Storage Coordinator & Quotas** | `app/storage/service.py` & `config.py` | Complete | 30 GiB quota, 10 GiB reserve, atomic `incoming` -> `raw` move, SHA-256 verification | None (Local filesystem) |
| **Sentinel-2 L2A Optical Processor** | `app/satellite/processing.py` | Complete | Deterministic GeoTIFF I/O (`rasterio`), NDVI, NDWI, MNDWI, SCL cloud/shadow masking, change detection | Fully Operational (Validated by 71 unit tests) |
| **Sentinel-1 GRD SAR Radar Processor** | `app/satellite/sar.py` | Complete | Radiometric calibration ($\sigma^0$), Lee speckle filtering, dual-pol water classification, Otsu thresholding, GeoJSON polygon extraction | Fully Operational (Validated by 57 unit tests) |
| **Processing Engine Orchestration** | `app/satellite/engine.py` & `jobs.py` | Complete | Background job execution (`queued` -> `processing` -> `completed`/`failed`), provenance tracking | Fully Operational |
| **Database Models** | `app/core/models.py` | Complete | 6 tables (`satellite_aois`, `satellite_products`, `satellite_acquisitions`, `satellite_processing_jobs`, `satellite_analysis_results`, `satellite_flood_extents`) | Operational (SQLite & PostgreSQL) |
| **Risk Engine Evidence Ingestion** | `app/risk_engine/service.py` | Complete | Point-in-polygon ray-casting against active `satellite_flood_extents` elevating hazard risk | Fully Operational |
| **Automated Test Coverage** | `backend/tests/test_sat*.py`, `test_sentinel*.py` | Complete | **144 passing automated tests** verifying foundation, STAC queries, SAR processing, optical indices, and AOI workflows | All tests pass (0 failures) |

---

## 2. Free Satellite Data-Source Comparison

A systematic evaluation of publicly accessible, zero-cost satellite data providers was performed using direct network probes from Python 3.12 on Windows 11.

| Provider / STAC Endpoint | Sensor Coverage | Revisit Frequency | Discovery Auth | Asset Download Auth | Format Delivered | Flood Suitability | Account Required? |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Microsoft Planetary Computer (MPC)**<br>`planetarycomputer.microsoft.com/api/stac/v1` | **Sentinel-1 GRD** (SAR)<br>**Sentinel-2 L2A** (Optical) | S1: 6–12 days<br>S2: 5 days | Anonymous STAC (HTTP 200) | **Anonymous SAS Token** via `/api/sas/v1/token/{coll}` (HTTP 200) | Cloud-Optimized GeoTIFF (COG) per band | **Optimal** (All-weather SAR + fine 10m optical) | **NO** (Zero account) |
| **Earth Search (AWS Open Data / Element 84)**<br>`earth-search.aws.element84.com/v1` | **Sentinel-2 L2A** (Optical)<br>Sentinel-1 (S3 only) | S2: 5 days | Anonymous STAC (HTTP 200) | Open HTTPS on S3 for S2 (HTTP 200/206); S1 requires S3 protocol | Cloud-Optimized GeoTIFF (COG) | High for S2 optical; partial for S1 | **NO** for S2 optical; S1 requires AWS client |
| **Copernicus Data Space (CDSE)**<br>`dataspace.copernicus.eu` | Sentinel-1 GRD/SLC<br>Sentinel-2 L1C/L2A | S1: 6–12 days<br>S2: 5 days | Anonymous OData/STAC (HTTP 200) | OAuth2 Client Credentials (HTTP 301/401 unauth) | Full SAFE Zip Archives (1.0–1.8 GB) | High (Standard Copernicus baseline) | **YES** (Copernicus user account required) |
| **Alaska Satellite Facility (ASF)**<br>`api.daac.asf.alaska.edu` | Sentinel-1 GRD/SLC | S1: 6–12 days | Anonymous Search API (HTTP 200) | NASA Earthdata Login (HTTP 307 redirect to URS) | Full SAFE Zip Archives (1.0–1.8 GB) | High for SAR | **YES** (NASA Earthdata account required) |
| **NASA GIBS / Worldview**<br>`gibs.earthdata.nasa.gov` | MODIS, VIIRS | Daily | Anonymous WMTS/WMS | Open WMTS Tiles (PNG/JPEG) | Pre-rendered Web Tiles (250m) | Low (Coarse resolution, no raw multispectral) | **NO** |

---

## 3. Authentication and Access Limitations

1. **Copernicus CDSE:**
   - Catalog discovery is completely open via OData and STAC.
   - Downloading imagery assets via `odata/v1/Products(...)` requires OAuth2 tokens issued by `https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token`.
   - Account creation is free of monetary charge (₹0), but requires human registration and generating API secrets.
2. **Alaska Satellite Facility (DAAC):**
   - Granule discovery via HTTP GET parameters is completely open and requires no credentials.
   - Product download redirects to `sentinel1.asf.alaska.edu` and triggers HTTP 307 / 401 redirects to NASA Earthdata Login (`urs.earthdata.nasa.gov`), necessitating free registration.
3. **Microsoft Planetary Computer (MPC) — The Zero-Account Breakthrough:**
   - Catalog discovery (`/api/stac/v1/search`) is fully public.
   - Raw Azure Blob Storage URLs (`sentinel2l2a01.blob.core.windows.net/...`) reject anonymous requests (`HTTP 409 PublicAccessNotPermitted`).
   - However, Microsoft exposes a public, unauthenticated SAS token service:
     `GET https://planetarycomputer.microsoft.com/api/sas/v1/token/{collection}`
   - Network verification confirmed that issuing an unauthenticated GET request returns `HTTP 200` with an active Shared Access Signature (SAS) token valid for 45 minutes:
     `{"msft:expiry": "2026-11-27T12:57:16Z", "token": "st=...&se=...&sp=r&sv=...&sr=c&sig=..."}`
   - Appending this token (`?{token}`) to asset URLs grants direct, authorized read access to real Cloud-Optimized GeoTIFFs (COGs) from Azure Blob Storage at **₹0 cost with zero account creation**.
4. **AWS Open Data (Earth Search):**
   - Sentinel-2 L2A Cloud-Optimized GeoTIFFs hosted on `https://sentinel-cogs.s3.us-west-2.amazonaws.com` are completely public. Range requests (`Range: bytes=0-1023`) returned `HTTP 206 Partial Content` without any token or headers.

---

## 4. Sentinel-1 SAR vs. Sentinel-2 Optical Suitability for Floods

| Evaluation Criteria | Sentinel-1 SAR (C-Band Radar) | Sentinel-2 Optical (Multispectral) |
| :--- | :--- | :--- |
| **Primary Advantage** | **All-weather day/night penetration**. Pierces monsoon clouds, cyclone storm systems, and darkness. | **High spatial resolution (10 m)** and true multi-band spectral discrimination. |
| **Primary Limitation** | Affected by radar shadow, layover in steep topography, and wind-roughened open water surfaces. | Completely blinded by cloud cover, haze, and smoke (common during flood emergencies). |
| **Physics / Signature** | Smooth specular surface of open flood water reflects radar pulses away from sensor $\rightarrow$ very low backscatter ($\sigma^0 < -16\text{ dB}$). | Water strongly absorbs Near-Infrared (NIR) and Shortwave Infrared (SWIR), while reflecting Green. |
| **Processing Pipeline** | 1. Radiometric calibration to $\sigma^0$<br>2. Lee speckle filtering ($5\times 5$ window)<br>3. Otsu thresholding & dual-pol (VV+VH) ratio<br>4. Multi-temporal change detection vs. pre-flood baseline. | 1. SCL cloud, cloud-shadow, and snow masking<br>2. Modified NDWI: $\text{MNDWI} = \frac{\text{Green} - \text{SWIR1}}{\text{Green} + \text{SWIR1}}$<br>3. Threshold classification ($\text{MNDWI} > 0.0$ for open water). |
| **RESQNET-AI Role** | **Primary Event Flood Detector** for active disaster alerts during heavy cloud/rainfall. | **Secondary Verification & Baseline Sensor** for post-storm clear-sky assessment. |

---

## 5. Storage and Local-Processing Feasibility

### Drive Space Audit
A physical inspection of the workstation's local storage volumes yielded:

| Volume | Used Space | Free Space | Free Space (Bytes) | Usability Assessment |
| :--- | :--- | :--- | :--- | :--- |
| **`C:\`** | 127.7 GB | **1.06 GB** | 1,136,844,800 | **CRITICAL — DO NOT USE.** Storing imagery here risks OS instability. |
| **`D:\`** | 26.6 GB | **15.5 GB** | 16,692,801,536 | Secondary volume. |
| **`E:\`** | 11.5 GB | **26.3 GB** | 28,277,424,128 | Primary code & PostgreSQL cluster location. |
| **`F:\`** | 5.4 GB | **35.0 GB** | 37,582,737,408 | **APPROVED DATA ROOT (`F:\RESQNET-DATA`).** Satisfies 30 GiB quota & 10 GiB reserve. |

### Product Size & Bandwidth Comparison

```text
Traditional SAFE Archive Download:
├── Full Sentinel-1 GRD SAFE Zip: ~1.2 to 1.6 GB
└── Full Sentinel-2 L2A SAFE Zip: ~0.8 to 1.2 GB
    └── Total storage for 1 baseline + 1 event pair: ~3.5 to 5.0 GB (High bandwidth, slow transfer)

Modern Cloud-Optimized GeoTIFF (COG) Streaming (Planetary Computer / AWS):
├── S1 VV Measurement COG (entire scene): ~400 MB
│   └── AOI Sub-Window (via HTTP range request): ~15 to 45 MB
├── S2 Band COGs (B03, B04, B08, B11, SCL): ~25 to 35 MB each
│   └── AOI Sub-Window (via HTTP range request): ~5 to 12 MB per band
└── Total storage for 1 baseline + 1 event pair: < 120 MB (97% bandwidth reduction!)
```

### Local Processing Dependencies
All required scientific packages are installed and functioning in `.venv312` under Windows 11:
- `rasterio 1.5.2` (GDAL 3.10.x backend with HTTPS `/vsicurl/` streaming support)
- `numpy 2.5.5`
- `scipy 1.18.1` (Lee filter convolution and morphological operations)
- `shapely 2.2.0` (vector polygon extraction and geometric operations)
- `httpx 0.28.1` (bounded streaming and range-request transport)

---

## 6. Recommended Zero-Cost Architecture

```mermaid
flowchart TD
    subgraph Discovery ["1. Zero-Cost Catalog Discovery"]
        AOI["Area of Interest (AOI)"] --> MPC_STAC["Microsoft Planetary Computer STAC\n(/api/stac/v1/search)"]
        MPC_STAC --> STAC_ITEMS["Discovered STAC Items\n(Real S1 GRD & S2 L2A Metadata)"]
        STAC_ITEMS --> DB_CATALOG["Catalog Registration\nsatellite_products (SQLAlchemy)"]
    end

    subgraph Token ["2. Anonymous SAS Token Resolution"]
        DB_CATALOG --> SAS_API["Anonymous SAS Endpoint\n(/api/sas/v1/token/{coll})"]
        SAS_API --> SAS_URLS["Asset URLs with Valid SAS Token\n(Zero Account Required)"]
    end

    subgraph Retrieval ["3. Windowed Asset Retrieval & Storage"]
        SAS_URLS --> COG_STREAM["Range-Request Asset Streamer\n(F:\\RESQNET-DATA\\incoming)"]
        COG_STREAM --> CHECKSUM["SHA-256 & Size Gate\n(Atomic Move to F:\\RESQNET-DATA\\raw)"]
    end

    subgraph Processing ["4. Local Processing Pipeline"]
        CHECKSUM --> RADAR_OPTICAL{"Sensor Type"}
        RADAR_OPTICAL -->|Sentinel-1 SAR| SAR_PROC["app.satellite.sar\n• Radiometric Calibration\n• Lee Speckle Filter\n• Otsu Water Threshold"]
        RADAR_OPTICAL -->|Sentinel-2 Optical| OPT_PROC["app.satellite.processing\n• SCL Cloud Masking\n• MNDWI Spectral Index"]
        SAR_PROC --> FLOOD_POLY["Extract Flood Contours\n(Shapely Polygonize)"]
        OPT_PROC --> FLOOD_POLY
    end

    subgraph Integration ["5. Provenance & Risk Engine"]
        FLOOD_POLY --> DB_EXTENT["Persist SatelliteFloodExtentModel\n(F:\\RESQNET-DATA\\outputs)"]
        DB_EXTENT --> RISK_ENG["Risk Engine Integration\n(_find_satellite_evidence_for_point)"]
        RISK_ENG --> INCIDENT["Evidence-Backed Citizen Hazard Score"]
    end
```

### Architectural Principles:
1. **Zero External Accounts:** Completely removes mandatory CDSE or NASA account dependencies by defaulting to Microsoft Planetary Computer's anonymous SAS token workflow.
2. **Strict Drive Isolation:** All assets, derived rasters, and outputs stage strictly within `F:\RESQNET-DATA`, completely insulating the 1.06 GB `C:\` partition.
3. **Bandwidth Efficiency via COG Windowing:** Uses `rasterio`'s windowed reads and HTTP range requests to sample only the required AOI bounding box, eliminating gigabyte-scale archive downloads.
4. **Honest Provenance & Quality Flagging:** Discovered metadata is tagged with `source: "planetary_computer"`. Algorithmic outputs are saved with `confidence`, `quality`, and `method_version: "sar-otsu-v0.2"` / `"mndwi-scl-v0.2"`, clearly distinguished from ground-truth verification.

---

## 7. Safe Proof-of-Feasibility Results

A real, bounded network verification was executed against the Cuttack / Mahanadi River basin flood zone in Odisha, India (AOI: `[85.80, 20.40, 86.00, 20.60]`).

### Summary of Proof-of-Access Verification

```json
{
  "s1_thumbnail": {
    "id": "S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A",
    "size_bytes": 330326,
    "sha256": "f6019013e54d9dc89eae583f2e2a2c09c7219b77606e0c0ab232125ad9750e63",
    "status": "VERIFIED"
  },
  "s1_vv_cog": {
    "id": "S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A",
    "asset_href": "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/2026/11/23/IW/DV/S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A_B4A3/measurement/iw-vv.tiff",
    "range_status": 206,
    "magic_hex": "49492a00",
    "status": "VERIFIED"
  },
  "s2_preview": {
    "id": "S2B_MSIL2A_20261122T045119_R076_T45QUC_20261122T082854",
    "size_bytes": 2598926,
    "sha256": "64c70824ec0f4f7c4a9f16032a9bf89ae11f24197fcf0b8953daf6e96ceb3675",
    "status": "VERIFIED"
  },
  "s2_b04_cog": {
    "id": "S2B_MSIL2A_20261122T045119_R076_T45QUC_20261122T082854",
    "width": 10980,
    "height": 10980,
    "crs": "EPSG:32645",
    "resolution": [10.0, 10.0],
    "status": "VERIFIED"
  }
}
```

### Empirical Verification Takeaways:
1. **Real Sentinel-1 Data:** STAC item `S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A` acquired on November 23, 2026 was discovered. The 330 KB thumbnail was downloaded into `F:\RESQNET-DATA\incoming\feasibility_test` and verified with SHA-256 `f6019013e54d9dc89eae583f2e2a2c09c7219b77606e0c0ab232125ad9750e63`.
2. **Real Sentinel-2 Data:** STAC item `S2B_MSIL2A_20261122T045119_R076_T45QUC_20261122T082854` acquired on November 22, 2026 (cloud cover: 37.4%) was discovered. The 2.59 MB high-resolution preview was downloaded and verified with SHA-256 `64c70824ec0f4f7c4a9f16032a9bf89ae11f24197fcf0b8953daf6e96ceb3675`.
3. **Streaming COG GeoTIFF Remote Headers:** The remote red band (`B04.tif`) was opened directly via `rasterio.open()` over HTTPS. The header was parsed instantly, confirming a $10980 \times 10980$ raster in `EPSG:32645` (UTM Zone 45N) at $10.0\text{ m}$ pixel resolution.

---

## 8. Remaining Engineering Work

To operationalize real satellite acquisitions in the existing codebase:
1. **Implement `MpcDownloadTransport` in `app/satellite/transport.py`:**
   - Create an `MpcDownloadTransport` subclassing `HttpDownloadTransport`.
   - Implement dynamic anonymous SAS token retrieval and caching with a 30-minute TTL.
   - Support selective asset downloading (downloading only VV or specific band COGs rather than entire product directories).
2. **AOI Sub-Window Cropping:**
   - Add windowed reading via `rasterio` so that when an AOI bounding box is provided, only the pixel extent overlapping the AOI is written to `F:\RESQNET-DATA\raw`, reducing disk consumption from 400 MB to ~25 MB per acquisition.
3. **Operator CLI Tooling:**
   - Add an operational CLI command `python -m app.satellite.acquire --aoi-id <uuid> --provider mpc` to trigger bounded acquisitions under operator supervision.

---

## 9. Risks, Mitigations & Limitations

1. **Anonymous Rate Limiting:**
   - *Risk:* Microsoft Planetary Computer enforces concurrency and rate limits on unauthenticated IP addresses.
   - *Mitigation:* Bounded retry with exponential jitter is already implemented in `app/satellite/transport.py`. RESQNET-AI limits concurrent satellite downloads to 1 (`max_concurrent_downloads = 1`).
2. **Host Drive C: Depletion:**
   - *Risk:* System temp files or default GDAL caching could write to `C:\`.
   - *Mitigation:* Explicitly set `CPL_TMPDIR` and `PROJ_DATA` environment variables to `F:\RESQNET-DATA\work`. Storage pre-flight gates strictly enforce that the target root is on drive `F:`.
3. **Ground-Truth Uncertainty:**
   - *Risk:* Operators or emergency responders might treat algorithmic flood polygons as verified truth.
   - *Mitigation:* `SatelliteFloodExtentModel` and `SatelliteAnalysisResultModel` enforce metadata fields: `confidence: "medium"`, `is_demo: false`, and `uncertainty_note: "Algorithmic satellite estimate. Does not guarantee safety or replace field verifier inspection."`

---

## 10. Exact Files Changed / Created

- **Created:**
  - `docs/phase3_4_satellite_acquisition_feasibility_report.md` (this report)
  - `C:\Users\ombha\.gemini\antigravity\brain\a89d61e9-b7f9-4b45-b6f2-3ad6b09f6d70\scratch\probe_providers.py` (diagnostic probe script)
  - `C:\Users\ombha\.gemini\antigravity\brain\a89d61e9-b7f9-4b45-b6f2-3ad6b09f6d70\scratch\probe_assets.py` (asset access evaluation script)
  - `C:\Users\ombha\.gemini\antigravity\brain\a89d61e9-b7f9-4b45-b6f2-3ad6b09f6d70\scratch\probe_s1_s2_access.py` (S1/S2 SAS and rasterio probe script)
  - `C:\Users\ombha\.gemini\antigravity\brain\a89d61e9-b7f9-4b45-b6f2-3ad6b09f6d70\scratch\proof_of_feasibility.py` (bounded feasibility proof script)
  - `F:\RESQNET-DATA\incoming\feasibility_test\` (isolated real sample asset verification directory)

- **Preserved Unchanged:**
  - `backend/app/satellite/` (all existing adapters, schemas, and engines preserved)
  - `backend/app/core/models.py` (zero schema changes)
  - `backend/migrations/` (zero database migrations)
  - `docs/roadmap.md` (milestone numbering and existing milestone status preserved)

---

## 11. Final Verdict

### **Verdict: PASS**

Real satellite imagery acquisition for flood disaster intelligence is **100% feasible at ₹0 cost without mandatory user accounts, Docker, or paid cloud subscriptions**. 

The existing RESQNET-AI platform already possesses the full mathematical and geospatial capability (`rasterio`, `numpy`, `scipy`, `shapely`) to process both Sentinel-1 SAR radar backscatter and Sentinel-2 optical multispectral indices. By leveraging Microsoft Planetary Computer's public STAC API and anonymous SAS token generation, real Sentinel-1 GRD and Sentinel-2 L2A Cloud-Optimized GeoTIFFs can be discovered and acquired deterministically onto Drive `F:\RESQNET-DATA` with verified cryptographic integrity.