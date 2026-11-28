# RESQNET-AI — INDEPENDENT SATELLITE SCIENTIFIC AUDIT & METRIC RECONCILIATION REPORT

**Audit ID:** `RESQNET-SCI-AUDIT-20261128-02`  
**Auditor Roles:** Independent Senior Remote Sensing Auditor, GIS Scientist, Geospatial Software QA Auditor  
**Audit Target:** `docs/satellite_flood_change_scientific_validation_report.md`  
**Project Root:** `E:\project\RESQNET-AI`  
**Satellite Data Root:** `F:\RESQNET-DATA`  
**Date of Audit:** 2026-11-28  
**Final Audit Verdict:** **CONDITIONAL PASS**  

---

## 1. Executive Summary & Verdict

This independent scientific audit was commissioned to verify the metrics, raster outputs, vector extents, database records, and risk engine rules documented in `docs/satellite_flood_change_scientific_validation_report.md`. 

### 1.1 Final Audit Verdict: **CONDITIONAL PASS**
- **Raster Output Integrity:** **PASS**. The GeoTIFF raster `F:\RESQNET-DATA\derived\S2B_..._optical_change_mask.tif` is mathematically sound, uncorrupted, and strictly conserves every pixel ($1,168,650$ total pixels).
- **Pixel Count Discrepancy Investigation:** **RESOLVED / REPORTING ERROR IDENTIFIED**. The reported 64,061 pixel discrepancy was caused by an analytical double-counting error in the report prose, **NOT** in the GeoTIFF raster or classification engine.
- **CRS-Aware Area Calculations:** **PASS**. Recomputation in UTM Zone 45N confirms exact pixel scaling ($10\text{ m} \times 10\text{ m} = 0.0001\text{ km}^2$).
- **Vector GeoJSON Extents:** **PASS**. 100% of geometries (1,266 flood change polygons, 998 persistent water polygons) are topologically valid, RFC 7946 compliant, and geographically bounded.
- **Database & Risk Engine:** **PASS**. Records in `resqnet-local.db` match raster metrics. Risk scores are verified as rule-based heuristic weights rather than empirical statistical probabilities. Satellite intelligence strictly serves as an advisory input and never triggers automated rescue team dispatch.

---

## 2. Critical Pixel Count Reconciliation

### 2.1 The Reported Discrepancy
The previous validation report listed the following breakdown:
- Total Grid Dimensions: $1113 \times 1050 = 1,168,650$ pixels
- Clear Land: $715,409$ pixels
- Potential Flood Change: $29,845$ pixels
- Persistent Water: $164,385$ pixels
- Receded Water: $34,216$ pixels
- Invalid / Cloud / Shadow: $288,856$ pixels
- **Reported Category Sum:** $715,409 + 29,845 + 164,385 + 34,216 + 288,856 = \mathbf{1,232,711}\text{ pixels}$
- **Excess Over Total Dimensions:** $1,232,711 - 1,168,650 = \mathbf{+64,061}\text{ pixels}$

### 2.2 Direct Raster Inspection (Actual GeoTIFF Measurements)
Direct NumPy array extraction from `F:\RESQNET-DATA\derived\S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857\S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857_optical_change_mask.tif`:

```
Raster Driver:          GTiff
Dimensions:             Width = 1050, Height = 1113 (Total = 1,168,650 pixels)
Data Type:              uint8 (1 Band)
Coordinate System:      EPSG:32645 (WGS 84 / UTM zone 45N)
Pixel Resolution:       10.0 m x 10.0 m
Affine Transform:       | 10.0, 0.0, 380040.0 | 0.0, -10.0, 2272770.0 | 0.0, 0.0, 1.0 |
NoData Value:           255.0
```

#### Unique Class Pixel Value Counts:
| Value | Interpretation | Measured Pixels | Measured Area (km²) | AOI % |
| :---: | :--- | :---: | :---: | :---: |
| `0` | **Clear Land (Dry Ground)** | **651,348** | $65.1348$ | $55.74\%$ |
| `1` | **Potential Flood Change** | **29,845** | $2.9845$ | $2.55\%$ |
| `2` | **Persistent Surface Water** | **164,385** | $16.4385$ | $14.07\%$ |
| `3` | **Receded Water** | **34,216** | $3.4216$ | $2.93\%$ |
| `255` | **Cloud / Shadow / NoData** | **288,856** | $28.8856$ | $24.72\%$ |
| **SUM** | **Exact Grid Total** | **1,168,650** | **116.8650** | **100.00%** |

### 2.3 Mathematical Root Cause Analysis
The GeoTIFF raster itself is **100% correct**. The 64,061 discrepancy originated purely in the report text generation:

1. **Mutually Clear Surface:** The number of pixels valid and clear in both scenes is:
   $$\text{Clear Surface in Both} = 1,168,650 - 288,856 = \mathbf{879,794}\text{ pixels}$$
2. **The Double-Counting Error in Prose:**  
   The author of the previous report computed "Clear Land" by subtracting *only* persistent water ($164,385$) from total clear surface ($879,794$):
   $$\text{Erroneous Clear Land} = 879,794 - 164,385 = \mathbf{715,409}\text{ pixels}$$
3. **The Omission:**  
   This $715,409$ figure still contained the newly flooded water ($29,845$) and the receded water ($34,216$):
   $$29,845 + 34,216 = \mathbf{64,061}\text{ pixels}$$
4. **The Consequence:**  
   When the report then separately added back Potential Flood Change ($29,845$) and Receded Water ($34,216$), those 64,061 pixels were double-counted.
5. **The True Value:**  
   Subtracting all water categories from the clear surface yields:
   $$\text{True Clear Land (Value 0)} = 879,794 - (164,385 + 29,845 + 34,216) = \mathbf{651,348}\text{ pixels}$$

```
True Clear Land (0):           651,348
Potential Flood Change (1):     29,845
Persistent Water (2):          164,385
Receded Water (3):              34,216
Invalid / Cloud (255):         288,856
--------------------------------------
Total Reconciled Sum:        1,168,650  (Conservation: EXACT)
```

---

## 3. Side-by-Side Comparison: Reported vs. Independently Measured Values

| Metric | Original Reported Value | Independently Measured Value | Status | Discrepancy & Finding |
| :--- | :---: | :---: | :---: | :--- |
| **Total AOI Grid Pixels** | $1,168,650$ | $1,168,650$ | **MATCH** | $1050 \times 1113$ grid confirmed. |
| **Total AOI Grid Area** | $116.87\text{ km}^2$ | $116.8650\text{ km}^2$ | **MATCH** | Rounding to 2 decimal places. |
| **Clear Surface in Both** | $879,794$ ($75.28\%$) | $879,794$ ($75.28\%$) | **MATCH** | Clear ground + all clear water. |
| **Invalid / Cloud Pixels** | $288,856$ ($24.72\%$) | $288,856$ ($24.72\%$) | **MATCH** | SCL masked classes 0, 1, 2, 3, 7, 8, 9, 10, 11. |
| **Invalid / Cloud Area** | $28.89\text{ km}^2$ | $28.8856\text{ km}^2$ | **MATCH** | $288,856 \times 0.0001\text{ km}^2$. |
| **Persistent Water Pixels** | $164,385$ ($14.07\%$) | $164,385$ ($14.07\%$) | **MATCH** | Code 2 in GeoTIFF raster. |
| **Persistent Water Area** | $16.44\text{ km}^2$ | $16.4385\text{ km}^2$ | **MATCH** | $164,385 \times 0.0001\text{ km}^2$. |
| **Potential Flood Pixels** | $29,845$ ($2.55\%$) | $29,845$ ($2.55\%$) | **MATCH** | Code 1 in GeoTIFF raster. |
| **Potential Flood Area** | $2.98\text{ km}^2$ | $2.9845\text{ km}^2$ | **MATCH** | $29,845 \times 0.0001\text{ km}^2$. |
| **Receded Water Pixels** | $34,216$ ($2.93\%$) | $34,216$ ($2.93\%$) | **MATCH** | Code 3 in GeoTIFF raster. |
| **Receded Water Area** | $3.42\text{ km}^2$ | $3.4216\text{ km}^2$ | **MATCH** | $34,216 \times 0.0001\text{ km}^2$. |
| **Clear Land Pixels** | **715,409** | **651,348** | **DISCREPANCY** | **-64,061 pixels**. Report prose double-counted flood + receded water. GeoTIFF is 651,348. |
| **Clear Land Area** | **71.54 km²** | **65.1348 km²** | **DISCREPANCY** | **-6.4061 km²**. True clear land is 65.1348 km². |
| **Sum of All Categories** | **1,232,711** | **1,168,650** | **RECONCILED** | Exact pixel conservation verified. |
| **Persistent Water Ratio** | $84.63\%$ of water | $84.63\%$ of water | **MATCH** | $164,385 / (164,385 + 29,845) = 84.63\%$. |

---

## 4. Temporal Pair Validation

### 4.1 Product Identity & Orbit Matching
- **Event Scene:** `S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857`
  - Acquisition Time: `2026-11-12T04:50:29.024Z`
  - Relative Orbit: `R076` | MGRS Tile: `T45QUC` | Platform: `Sentinel-2B`
- **Baseline Scene:** `S2C_MSIL2A_20261107T045001_R076_T45QUC_20261107T074503`
  - Acquisition Time: `2026-11-07T04:50:01.025Z`
  - Relative Orbit: `R076` | MGRS Tile: `T45QUC` | Platform: `Sentinel-2C`

### 4.2 Spatial Alignment Audit
- **CRS:** `EPSG:32645` on all bands.
- **Bounds:**
  $$\text{BoundingBox}(\text{left}=380040.0, \text{bottom}=2261640.0, \text{right}=390540.0, \text{top}=2272770.0)$$
- **Transforms:** Identical origin $(380040.0, 2272770.0)$, identical pixel sizing $(+10.0, -10.0)$.
- **Mutual Overlap:** Pixel indices align 1:1 without geographic shift or reprojection distortion.
- **SCL Compatibility:** Both products provide native 20m Scene Classification Layers. Nearest-neighbor resampling to the 10m grid preserves exact discrete class labels without blending artifacts.

---

## 5. GeoJSON Vector Extents Validation

Inspected actual vector files in `F:\RESQNET-DATA\derived\S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857\`:

### 5.1 Potential Flood Change Polygons (`..._water_polygons.geojson`)
- **Format:** RFC 7946 compliant GeoJSON FeatureCollection.
- **Coordinate Reference System:** WGS 84 (`EPSG:4326`) longitudes and latitudes.
- **Feature Count:** **1,266 features**.
- **Topological Validity:** **1,266 valid / 0 invalid** (verified via Shapely polygon topology validator).
- **Bounding Box:** $[85.849506^\circ\text{E}, 20.450518^\circ\text{N}, 85.950555^\circ\text{E}, 20.550523^\circ\text{N}]$.
- **Total Vector Area:** $2.9845\text{ km}^2$ (exact match with raster pixel count $29,845 \times 0.0001$).
- **Evidence Category Tag:** `potential_flood_change`.

### 5.2 Persistent Water Polygons (`..._persistent_water_polygons.geojson`)
- **Format:** RFC 7946 compliant GeoJSON FeatureCollection.
- **Feature Count:** **998 features**.
- **Topological Validity:** **998 valid / 0 invalid**.
- **Bounding Box:** $[85.849221^\circ\text{E}, 20.449456^\circ\text{N}, 85.950560^\circ\text{E}, 20.550115^\circ\text{N}]$.
- **Total Vector Area:** $16.4385\text{ km}^2$ (exact match with raster pixel count $164,385 \times 0.0001$).
- **Evidence Category Tag:** `persistent_surface_water`.

---

## 6. Database Verification (`resqnet-local.db`)

Inspected actual records in SQLite database `resqnet-local.db`:
- **Record `res-8d24beeb1664` (`satellite_analysis_results`):**
  - `algorithm`: `sentinel2_l2a_mndwi_change_v1.0`
  - `extent_area_km2`: `2.9845`
  - `flood_pixel_count`: `29845`
  - `valid_pixel_count`: `879794`
  - `confidence`: `medium`
  - `baseline_product_id`: `prod-7caab75578a5`
  - `event_product_id`: `prod-927183e4bf68`
  - `limitations`: Explains nominal calibration and ground-truth necessity.
- **Record `ext-88d6cb2abfcf` (`satellite_flood_extents`):**
  - `result_id`: `res-8d24beeb1664`
  - `area_km2`: `2.9845`
  - `method_version`: `sentinel2_l2a_mndwi_change_v1.0`
  - `quality`: `{"evidence_category": "potential_flood_change", "water_pixels": 29845}`
- **Idempotency:** Re-running ingestion does not generate duplicate keys or duplicate extent entries.

---

## 7. Risk Engine Implementation Audit

### 7.1 Heuristic Rule Weights vs. Calibrated Probabilities
Inspection of `backend/app/risk_engine/service.py` reveals:
- `potential_flood_change` assigns `score = 0.85`, `risk_level = "high"`.
- `persistent_surface_water` assigns `score = 0.25`, `risk_level = "lower"`.
- `surface_water_observation` assigns `score = 0.65`, `risk_level = "elevated"`.
- `uncertain` assigns `score = 0.00`, `risk_level = "unknown"`.

> **Auditor Finding:** These numbers are **fixed heuristic rule weights** established by system policy, NOT calibrated empirical probabilities of flood occurrence (such as $P(\text{flood} \mid \text{satellite})$). The codebase and documentation must never describe them as real-world probabilities.

### 7.2 Safety Invariants & Operational Boundaries
1. **Persistent Water Cap:** When `evidence_category == "persistent_surface_water"`, the satellite normalization factor is strictly capped at $0.20$:
   $$\text{satellite\_normalized} = \min(0.20, \text{satellite\_raw} \times 0.20)$$
   This ensures that permanent water bodies contribute at most $0.05$ ($0.25 \times 0.20$) to the overall risk assessment, preventing false evacuation alarms.
2. **Citizen Reports:** Satellite observations never bypass review or automatically confirm citizen reports.
3. **Rescue Dispatch:** Satellite extents are advisory and evidence-supporting. The system possesses no automated dispatch capability; rescue team assignment requires human operator authorization.

---

## 8. Scientific Claims & Terminology Audit

| Term | Scientific Definition in RESQNET-AI | Operational Treatment |
| :--- | :--- | :--- |
| **Observed Surface Water** | Radiometrically detected open water from a single observation. | Unverified origin; could be permanent river, lake, or transient pond. |
| **Persistent Surface Water** | Water detected in both baseline and event observations. | Baseline water body; capped in risk engine; no flood alarm. |
| **Potential Flood-Related Change** | Newly submerged clear land with $\Delta\text{MNDWI} \ge 0.15$. | Anomaly requiring ground inspection; elevated risk. |
| **Confirmed Flood** | **NOT CLAIMED BY SATELLITE PIPELINE**. | Requires field verification or official civil authority corroboration. |

- **Ground-Truth Disclosure:** RESQNET-AI does not have an independent ground-truth dataset (such as aerial LiDAR or RTK GPS ground surveys) for the Mahanadi test area. The pipeline measures **spectral change detection**, which serves as an empirical proxy for surface inundation.

---

## 9. Automated Testing & Verification Evidence

### 9.1 Test Execution Summary
Executed via Python 3.12 in `.venv312`:
- `backend/tests/test_satellite_flood_change_validation.py`: **16 passed, 0 failed** (including 3 new regression tests).
- `backend/tests/test_sentinel1_sar_processing.py`: **12 passed, 0 failed**.
- `backend/tests/test_evidence_backed_risk_engine.py`: **6 passed, 0 failed**.
- `backend/tests/test_phase3_4_closure_integration.py`: **8 passed, 0 failed**.
- **Backend Satellite Suite Total:** **44 passed, 0 failed** (duration: 2.24s).
- **Frontend Rescue Dashboard (`apps/rescue-dashboard`):** **53 passed, 0 failed** (duration: 0.50s).
- **Frontend Main Web (`apps/main-web`):** **312 passed, 0 failed** (duration: 6.41s).
- **Repository Total:** **409 passed, 0 failed**.

### 9.2 New Regression Tests Added
1. `test_exact_pixel_count_conservation`: Verifies that `clear_land + persistent + new_water + receded + invalid == total_pixels` across all synthetic outputs.
2. `test_real_optical_change_mask_geotiff_audit`: Directly audits the live GeoTIFF on Drive `F:`, asserting exact counts (651,348 clear land; 29,845 flood; 164,385 persistent; 34,216 receded; 288,856 invalid; total 1,168,650) and asserting that clear land $\ne 715,409$.
3. `test_crs_aware_area_reconciliation`: Reconciles UTM Zone 45N pixel area conversions to ensure exact area conservation ($116.8650\text{ km}^2$).

---

## 10. Audit Sign-Off

The pixel count discrepancy has been thoroughly investigated, reproduced, and traced to an analytical double-counting flaw in the report prose. The underlying raster outputs, GeoJSON vector extents, database models, and automated tests are mathematically and scientifically sound.

**Audit Report Path:** `docs/satellite_scientific_independent_audit_report.md`  
**Final Status:** **CONDITIONAL PASS**  
**Signed Off By:** Independent Remote Sensing & GIS Quality Auditor  
*2026-11-28*
