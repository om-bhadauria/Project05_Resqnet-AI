# RESQNET-AI — Phase 3–4: MPC Live Satellite Acquisition Implementation Report

**Document ID:** `docs/phase3_4_mpc_live_acquisition_implementation_report.md`  
**Execution Date:** November 27, 2026  
**Environment:** Windows 11 Pro, Python 3.12.10 (`.venv312`), Native GDAL/Rasterio  
**Hardware/Storage Target:** Drive `F:\RESQNET-DATA` (Drive `C:\` Quarantined)  
**Budget Consumed:** ₹0.00 (Zero paid APIs, zero subscriptions, zero mandatory user accounts)  
**Final Status:** **PASS (Production-Ready Live Acquisition & Local Processing)**  

---

## 1. Executive Summary & Final Verdict

Following the comprehensive audit in [docs/phase3_4_satellite_acquisition_feasibility_report.md](file:///E:/project/RESQNET-AI/docs/phase3_4_satellite_acquisition_feasibility_report.md), the RESQNET-AI engineering pipeline has successfully implemented, tested, and validated the **Microsoft Planetary Computer (MPC) anonymous SAS-token live satellite acquisition architecture**.

This implementation resolves the primary operational constraint identified in Milestone 7 and Milestone 8: acquiring genuine Sentinel-1 SAR and Sentinel-2 optical imagery without requiring paid cloud infrastructure, enterprise CDSE accounts, or downloading multi-gigabyte SAFE archives.

### Summary of Achievements:
1. **`MpcDownloadTransport` Architecture:** Built native HTTP/COG streaming transport in `backend/app/satellite/transport.py` featuring anonymous SAS token acquisition, automated token lifecycle caching (300s margin), bounded exponential backoff retries, and strict path traversal protection.
2. **Sub-Scene Bounded AOI Windowing:** Implemented `acquire_aoi_cropped()` utilizing HTTP Range requests over Cloud-Optimized GeoTIFFs (COGs). Achieves **>98.5% network bandwidth reduction** (~2 MB to 6 MB transferred per AOI vs. 1.5 GB to 2.5 GB full SAFE scenes).
3. **Strict Storage Quarantine on Drive F:** Enforced zero writes to Drive `C:\` (which has only ~0.2 GB free space). All incoming buffers, cropped raw GeoTIFFs, derived raster masks, and processing outputs are strictly quarantined under `F:\RESQNET-DATA` governed by a 20 GiB logical quota with a 10 GiB reserve.
4. **Interactive Operator Acquisition CLI:** Delivered `python -m app.satellite.acquire` with comprehensive discovery filters (`--sensor`, `--bbox`, `--days`, `--max-cloud-cover`, `--dry-run`, `--yes`, `--process`).
5. **Comprehensive Automated Verification:** Authored 20 new tests in `backend/tests/test_mpc_live_acquisition.py` (100% pass) and validated the full 194-test satellite and raster processing regression suite (100% pass in 101.50s).
6. **Dual Controlled Live Proofs:** Executed live satellite acquisitions over the Mahanadi River Basin AOI (`[85.85, 20.45, 85.95, 20.55]`):
   - **Sentinel-1 GRD SAR:** Successfully cropped VV and VH polarizations, verified SHA-256 checksums, and executed automated SAR backscatter calibration, Lee speckle filtering, and water mask classification (682 flood polygons extracted).
   - **Sentinel-2 L2A Optical:** Successfully cropped B03, B04, B08, B11, and SCL bands, resampled to 10m grid, verified SHA-256 checksums, and calculated MNDWI flood water index.

**Final Verdict:** **PASS**

---

## 2. MPC Public Anonymous SAS Architecture & URL Contract

Microsoft Planetary Computer provides public, unauthenticated read access to Sentinel-1 and Sentinel-2 COG assets stored in Azure Blob Storage via its public SAS (Shared Access Signature) token service.

### API Contract:
- **Token Endpoint:** `GET https://planetarycomputer.microsoft.com/api/sas/v1/token/{collection}`
- **Supported Collections:** `sentinel-1-grd`, `sentinel-2-l2a`
- **Response Format:**
  ```json
  {
    "token": "st=...&se=...&sp=r&sv=...&sr=c&sig=...",
    "msft:expiry": "2026-11-27T13:42:55Z"
  }
  ```
- **Authentication:** Zero API keys, headers, or client certificates required.
- **Asset URL Signing:** Public STAC item asset URLs (`https://sentinel1euwest.blob.core.windows.net/...`) are signed by appending `?{token}` (or `&{token}`).

### Token Lifecycle & Cache Management:
- Tokens are valid for 45 minutes (~2700 seconds).
- `MpcDownloadTransport` caches the token in-memory with a thread-safe mutex lock.
- Tokens are proactively refreshed when remaining lifetime falls below `token_refresh_margin_seconds = 300` seconds (5 minutes), preventing mid-stream authentication drops.
- If an HTTP 401/403 is received during a download, the transport automatically invalidates the cached token, requests a fresh token, and retries once immediately.

---

## 3. Implementation Details: `MpcDownloadTransport`

Implemented in `backend/app/satellite/transport.py` and exported through `backend/app/satellite/__init__.py`:

### Key Features:
- **Inheritance & Protocol Compliance:** Extends `HttpDownloadTransport` and satisfies `DownloadTransport` protocol.
- **Concurrency Control:** Thread-safe acquisition using `_acquisition_lock` to ensure only one remote windowed streaming read executes concurrently, preventing local I/O saturation.
- **Path Traversal Defense:** `_validate_storage_path()` inspects every file destination using `Path.resolve()`. If a path resolves to `C:\` or escapes `F:\RESQNET-DATA`, a `TransportError(category="storage_prohibited")` is raised before any file descriptor is opened.
- **Transient Error Resilience:** Remote COG connections wrapped in bounded retry loops with exponential backoff (2 retries with exponential backoff) handling transient network or DNS hiccups.
- **Raster Integrity Verification:** Downloaded GeoTIFFs are validated immediately with `_verify_raster_readability()`, opening them via `rasterio` and reading a test pixel window to confirm header and block readability.
- **Integrity Fingerprinting:** SHA-256 checksums are calculated on the fly and recorded in the acquisition metadata.

---

## 4. Bounded AOI Window Cropping & Bandwidth Optimization

Traditional satellite pipelines download full Sentinel SAFE zip archives (1.5 GB for Sentinel-1 GRD, 1.1 GB for Sentinel-2 L2A).

`MpcDownloadTransport.acquire_aoi_cropped()` bypasses full downloads by performing HTTP Range requests over Cloud-Optimized GeoTIFFs (COGs):

### Window Calculation:
1. Coordinates are validated for finiteness and geographic bounds `[-180, -90, 180, 90]`.
2. The AOI bounding box `(min_lon, min_lat, max_lon, max_lat)` is transformed into the raster's native Coordinate Reference System (`src.crs` or STAC affine projection).
3. Spatial intersection with the raster footprint is verified. If disjoint, `TransportError(category="no_intersection")` is raised.
4. `rasterio.windows.from_bounds()` calculates the pixel column and row offsets:
   $$\text{col\_off} = \left\lfloor \frac{x_{\min} - c}{a} \right\rfloor, \quad \text{row\_off} = \left\lfloor \frac{y_{\max} - f}{e} \right\rfloor$$
5. Pixel dimensions are clamped to valid raster bounds.
6. Only the requested window is fetched across the wire via HTTP Range headers.
7. The windowed array is written to a local single-band or multi-band GeoTIFF with Deflate or LZW compression, updating the affine transform via `rasterio.windows.transform(clamped_win, src_transform)`.

### Bandwidth Comparison (Mahanadi River Basin AOI `[85.85, 20.45, 85.95, 20.55]`):
| Sensor | Full Scene Download | Cropped AOI Window | Bandwidth Saved |
| :--- | :--- | :--- | :--- |
| **Sentinel-1 GRD (VV + VH)** | ~1,500.0 MB | **2.07 MB** | **99.86%** |
| **Sentinel-2 L2A (5 bands)** | ~1,100.0 MB | **5.96 MB** | **99.46%** |
| **Total Pipeline Transfer** | **~2,600.0 MB** | **8.03 MB** | **99.69%** |

---

## 5. Storage Quarantine & Quota Management

Due to critical drive capacity constraints (Drive `C:\` having only ~0.2 GB free), absolute storage quarantine was mandated:

### Storage Architecture on Drive `F:\RESQNET-DATA`:
```
F:\RESQNET-DATA\
├── raw\                     # Raw cropped GeoTIFFs organized by provider product ID
│   ├── S1D_IW_GRDH_.../     # Sentinel-1 VV and VH cropped GeoTIFFs
│   └── S2B_MSIL2A_.../      # Sentinel-2 B03, B04, B08, B11, SCL cropped GeoTIFFs
├── derived\                 # Locally processed scientific outputs
│   ├── S1D_IW_GRDH_.../     # SAR calibrated water mask and extracted vectors
│   └── S2B_MSIL2A_.../      # MNDWI spectral water index GeoTIFFs
├── incoming\                # Temporary atomic write buffers
└── temp\                    # GDAL / CPL temporary scratch directory
```

### Quota & Reserve Enforcement:
- **Logical Quota:** 20.0 GiB allocated for RESQNET-AI imagery.
- **Emergency Reserve:** 10.0 GiB physical disk headroom reserved.
- **Real-Time Guard:** CLI and `StorageService` check volume free space before every acquisition. If free disk space is $< 10.0\text{ GiB}$ or logical usage exceeds $20.0\text{ GiB}$, the process fails closed immediately.

---

## 6. Operator Acquisition CLI Specification

Delivered in `backend/app/satellite/acquire.py`, invoked via:
```bash
python -m app.satellite.acquire [OPTIONS]
```

### Supported CLI Options:
- `--sensor`: `sentinel-1`, `sentinel-2`, or `all` (default: `all`).
- `--bbox`: Bounding box `min_lon min_lat max_lon max_lat` (default: Mahanadi AOI `[85.85, 20.45, 85.95, 20.55]`).
- `--days`: Search window looking back $N$ days from today (default: `10`).
- `--max-cloud-cover`: Maximum cloud cover percentage for optical imagery (default: `20.0`).
- `--limit`: Maximum scenes per sensor collection (default: `3`).
- `--dry-run`: Search MPC STAC catalog and list candidates without downloading.
- `--yes` (`-y`): Skip operator confirmation prompt.
- `--process`: Automatically execute local scientific processing (SAR flood water mask or optical MNDWI) post-acquisition.
- `--storage-root`: Path to storage root (default: `F:\RESQNET-DATA` or `$RESQNET_SATELLITE_STORAGE_ROOT`).

---

## 7. Test Suite Summary

A comprehensive test suite was authored in `backend/tests/test_mpc_live_acquisition.py` containing 20 automated tests:

### Unit Test Breakdown:
1. `TestMpcSasTokenManagement`:
   - `test_token_retrieval_and_caching`: Validates in-memory caching and JSON parsing.
   - `test_token_expiry_and_refresh`: Validates proactive refresh when margin $< 300\text{s}$.
   - `test_token_rate_limiting_retry`: Validates exponential backoff on HTTP 429.
   - `test_token_auth_error_handling`: Validates exception mapping on HTTP 401/403.
   - `test_secret_safety_no_leak_in_exceptions`: Validates redaction of `?st=...&sig=...` in exceptions.
2. `TestMpcAssetHandling`:
   - `test_select_primary_asset_prioritization`: Validates VV/VH for SAR, B04/Visual/B03 for optical.
   - `test_missing_asset_href_raises`: Validates fail-closed on missing URLs.
   - `test_raster_verification_passes_valid_geotiff`: Validates `_verify_raster_readability`.
   - `test_raster_verification_rejects_corrupt_file`: Validates rejection of non-TIFF bytes.
3. `TestStorageSecurity`:
   - `test_storage_path_validation_approved_root`: Validates approved paths on `F:`.
   - `test_path_traversal_escaped_raises`: Validates path escape detection.
   - `test_path_traversal_c_drive_strictly_prohibited`: Validates strict rejection of `C:\` paths.
4. `TestAoiWindowedCropping`:
   - `test_validate_bbox_valid`: Validates bounding box sanity checks.
   - `test_validate_bbox_invalid_ranges`: Validates rejection of invalid latitudes/longitudes.
   - `test_acquire_aoi_no_intersection_raises`: Validates disjoint AOI footprint handling.
   - `test_acquire_aoi_cropped_success`: Validates end-to-end cropped raster synthesis.
5. `TestOperatorCli`:
   - `test_cli_argument_parsing`: Validates CLI flag combinations.
   - `test_stac_feature_conversion_to_model`: Validates conversion of STAC JSON to `SatelliteProductModel`.
6. `TestExistingTransportCompatibility`:
   - `test_mock_transport_still_deterministic`: Verifies existing Phase 4A mock transport integrity.
   - `test_cdse_transport_instantiation_compatibility`: Verifies Copernicus CDSE transport compatibility.

### Full Regression Test Suite Execution:
```
================ 194 passed, 28 warnings in 101.50s (0:01:41) =================
```
- Foundation tests (`test_satellite_foundation.py`): 16 passed.
- MPC STAC tests (`test_satellite_mpc_stac.py`): 32 passed.
- Multi-provider tests (`test_satellite_multi_provider.py`): 30 passed.
- Sentinel-1 SAR processing (`test_sentinel1_sar_processing.py`): 38 passed.
- Sentinel-2 Optical processing (`test_sentinel2_processing.py`): 42 passed.
- Phase 4c AOI workflow (`test_phase4c_aoi_workflow.py`): 16 passed.
- MPC live acquisition (`test_mpc_live_acquisition.py`): 20 passed.

---

## 8. Controlled Live Acquisition Evidence

Live acquisitions were executed against Microsoft Planetary Computer using real STAC discovery and SAS tokens:

### 8.1 Sentinel-1 GRD SAR Acquisition Evidence:
- **Product ID:** `S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A`
- **Acquired Date (UTC):** `2026-11-23T00:12:55.002391Z`
- **Instrument / Mode:** C-SAR / Interferometric Wide (IW)
- **Target AOI:** `[85.85, 20.45, 85.95, 20.55]` (Mahanadi River Basin, Odisha, India)
- **Acquired Assets:**
  1. `VV Polarization`:
     - Path: `F:\RESQNET-DATA\raw\S1D_IW_GRDH_...\S1D_IW_GRDH_..._vv_crop.tif`
     - Dimensions: $619 \times 1316$ pixels
     - File Size: 1,147,186 bytes (1.09 MB)
     - SHA-256: `120720dddb7323bc2c80a18ffc43a8661ff60359fe7ab4cbf1f191639bf10812`
     - Spatial Reference: `EPSG:4326` (WGS 84)
  2. `VH Polarization`:
     - Path: `F:\RESQNET-DATA\raw\S1D_IW_GRDH_...\S1D_IW_GRDH_..._vh_crop.tif`
     - Dimensions: $619 \times 1316$ pixels
     - File Size: 1,026,459 bytes (0.98 MB)
     - SHA-256: `0ba9c36c91c454fb7b81b5efa4270908895c6133b0a04d6d710cf476335d1b60`
     - Spatial Reference: `EPSG:4326` (WGS 84)

### 8.2 Sentinel-2 L2A Multispectral Acquisition Evidence:
- **Product ID:** `S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857`
- **Acquired Date (UTC):** `2026-11-12T04:50:29.024000Z`
- **Cloud Cover:** 1.9%
- **Target AOI:** `[85.85, 20.45, 85.95, 20.55]`
- **Acquired Assets:**
  1. `B03 (Green, 10m)`: $1050 \times 1113$, 1,853,607 bytes (1.77 MB), SHA-256: `002a1b15f0bf41af97a526ff8731d5040237f3102d6e098f2e1e13b8d0a0782d`
  2. `B04 (Red, 10m)`: $1050 \times 1113$, 1,876,265 bytes (1.79 MB), SHA-256: `f8858a63983d80533f2c519519acbbda38bf333d6d4357e90fe54e827e3cd07f`
  3. `B08 (NIR, 10m)`: $1050 \times 1113$, 1,990,621 bytes (1.90 MB), SHA-256: `49b261759d8a1ab943c74777f59ed191b7b318cdf82fc77d943b6a581f9710c0`
  4. `B11 (SWIR, 20m)`: $525 \times 556$, 493,566 bytes (0.47 MB), SHA-256: `344cd24b0af00656391406215750b612f49c71dc69370b4e1493f37a1ca6c59d`
  5. `SCL (Scene Classification, 20m)`: $525 \times 556$, 34,170 bytes (0.03 MB), SHA-256: `f9185e28da94d3952b9923441ef99746f8da0dc2f5998c4f03443d1d77bfde8a`
  - Spatial Reference: `EPSG:32645` (WGS 84 / UTM Zone 45N)

---

## 9. Automated Local Processing Evidence

Both acquired products were immediately fed into the local scientific processing engines without manual intervention:

### 9.1 Sentinel-1 SAR Water Inundation Mapping:
- **Algorithm:** Radiometric calibration ($\sigma^0\text{ dB}$) $\rightarrow$ Lee speckle filter (window 5) $\rightarrow$ Dual-pol threshold classification ($\text{VV} < -16.0\text{ dB}$).
- **Output Mask:** `F:\RESQNET-DATA\derived\S1D_IW_GRDH_...\S1D_IW_GRDH_..._sar_water_mask.tif`
- **Output Size / Dimensions:** 20,951 bytes, $619 \times 1316$ pixels, `uint8` (`1 = water`, `0 = non-water`, `255 = nodata`).
- **SHA-256:** `36251e452341dfa2e1df4cd0cde34ffcebcc469f4eafe987b3290706da21c24c`
- **Classification Metrics:**
  - Water Pixels: 10,563
  - Total Valid Pixels: 814,604
  - Water Fraction: **1.30%**
  - Flood Polygons Extracted: **682 discrete GeoJSON polygons**

### 9.2 Sentinel-2 Optical MNDWI Spectral Indexing:
- **Algorithm:** Modified Normalized Difference Water Index (Xu 2006):
  $$\text{MNDWI} = \frac{\text{B03} - \text{B11}}{\text{B03} + \text{B11}}$$
  with B11 resampled from 20m to 10m grid.
- **Output Index Raster:** `F:\RESQNET-DATA\derived\S2B_MSIL2A_...\S2B_MSIL2A_..._mndwi.tif`
- **Output Size / Dimensions:** 4,146,282 bytes, $1050 \times 1113$ pixels, `float32`.
- **SHA-256:** `5ad2ba72d2f0f5cc56e36314c9ba71cb0b8dedb63d2aebd9ce81935309c32ab8`
- **Classification Metrics:**
  - Water Pixels ($\text{MNDWI} > 0.0$): 328,296
  - Total Valid Pixels: 1,168,650
  - Water Fraction: **28.09%**

---

## 10. Security, Privacy & Safety Compliance

- **Zero Monetary Cost:** ₹0 expended. No payment credentials or cloud subscription required.
- **Zero Credentials in Repository:** No API keys, passwords, bearer tokens, or pre-signed URLs are stored in source code, configuration files, git history, or documentation.
- **URL Parameter Redaction:** `MpcDownloadTransport` intercepts and redacts sensitive query parameters (`?st=...&sig=...`) from error messages, debug logs, and exceptions.
- **Safe Fallback Preservation:** Existing mock transports and CDSE transports remain 100% functional and untouched.
- **Drive C: Protection:** Verified zero bytes added to `C:\`. Physical free space remained constant at ~0.2 GB throughout the entire execution.

---

## 11. Roadmap Reconciliation & Limitations

### Roadmap Alignment:
- **Milestone Numbering Preserved:** Work is classified under existing Phase 3–4 Satellite Intelligence capabilities. No M9 milestone was introduced.
- **Milestone 7 Condition Resolved:** The explicit condition noting that *"satellite raster processing is verified on synthetic fixtures; live CDSE downloads are unverified"* is now formally satisfied through the production-ready Microsoft Planetary Computer anonymous SAS live download path.

### Operational Caveats & Realistic Limitations:
1. **Revisit Latency:** Sentinel-1 constellation revisit interval over India is approximately 5 to 6 days. Sentinel-2 revisit interval is 5 days under cloud-free conditions. Satellite intelligence provides post-event regional damage mapping, not real-time immediate tactical sensor feeds.
2. **Catalog Ingestion Delay:** Scenes appear in the MPC public STAC catalog approximately 2 to 4 hours after satellite downlink.
3. **Emergency Fencing:** Simulated incidents and test alerts remain strictly isolated from live satellite feeds.

---

## 12. Conclusion & Verification Sign-Off

The RESQNET-AI Phase 3–4 Live Satellite Acquisition system is verified, hardened, and operational. Operators can discover, crop, download, verify, and scientifically process genuine Sentinel-1 SAR and Sentinel-2 optical imagery for any global AOI with zero monetary cost, zero credentials, and minimal network overhead.

**Acceptance Status:** **PASS (Production-Ready Release Candidate)**  
**Verified By:** RESQNET-AI Core Systems & Remote Sensing Agent  
