# RESQNET-AI Historical Data Archive

This directory contains a verified, non-sensitive historical archive of RESQNET-AI project data sourced from local storage (E: and F: drives). It is **not** a substitute for the operational data directory `F:\RESQNET-DATA` until backup verification is complete.

## Contents

| Subdirectory | Files | Size | Source |
|--------------|-------|------|--------|
| `satellite-raw/` | 14 | 15.87 MB | `F:\RESQNET-DATA\raw\` |
| `satellite-derived/` | 6 | 8.34 MB | `F:\RESQNET-DATA\derived\` |
| `incoming/` | 2 | 2.79 MB | `F:\RESQNET-DATA\incoming\feasibility_test\` |
| `visual-qa/` | 263 | 62.3 MB | E:\project\RESQNET-AI\artifacts\ & docs\ |
| `docs/` | 0 | 0 MB | (reserved; D: PDFs excluded) |

**Total: 285 files, 89.3 MB**

## Source Locations

### satellite-raw/
Sentinel-1 GRD (VV/VH) and Sentinel-2 L2A (B03, B04, B08, B11, SCL) cropped GeoTIFFs from four acquisition IDs:
- S1D_IW_GRDH_1SDV_20261120T121932_20261120T122001_005551_00AA00
- S1D_IW_GRDH_1SDV_20261123T001242_20261123T001307_005587_00AB4A
- S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857
- S2C_MSIL2A_20261107T045001_R076_T45QUC_20261107T074503

### satellite-derived/
Processed products from the same acquisitions:
- SAR water mask (GeoTIFF)
- Water polygons (GeoJSON)
- MNDWI index (GeoTIFF)
- Optical change mask (GeoTIFF)
- Persistent water polygons (GeoJSON)
- Water polygons (GeoJSON)

### incoming/
Feasibility test previews (PNG):
- S1 thumbnail
- S2 preview

### visual-qa/
Visual quality assurance screenshots and metadata from development phases (16 source folders):

| Subfolder | Files | Size | Description |
|-----------|-------|------|-------------|
| `artifacts/phase-b1/` | 30 | 9.94 MB | Geospatial map screenshots (desktop, tablet, mobile) |
| `artifacts/phase-b1-preview/` | 10 PNG + 2 JSON | 3.81 MB | Preview screenshots with metadata |
| `artifacts/citizen-mobile-direct-dashboard-20261103/` | 8 | 2.75 MB | Dashboard guest view screenshots |
| `artifacts/immersive-overview-20261101/` | 18 PNG + 1 JSON + 1 MD + 16 refine | 14.36 MB | Globe/app screenshots + refine variants |
| `artifacts/phase-1c1/` | 40 PNG + 39 JSON | 12.46 MB | Responsive design tests across viewports |
| `artifacts/phase-1c2-stage2/` | 10 | 1.04 MB | Disaster detail screens |
| `artifacts/phase-1c2-stage3/` | 6 | 1.47 MB | Global map screens |
| `artifacts/phase-1c2-stage3-polish/` | 20 | 4.06 MB | Polish screens (before/after, desktop/mobile) |
| `artifacts/phase-1-operational-foundation/` | 2 PNG + 2 JSON | 1.84 MB | E2E test screenshots + results |
| `docs/m5_citizen_mobile_visual_qa/` | 18 | 2.94 MB | Mobile UI screens (tablet, mobile, compact) |
| `docs/m5_visual_review/` | 9 | 2.76 MB | Critical screen review |
| `docs/m6_final_visual_qa/` | 6 | 1.07 MB | Final QA screens |
| `docs/m6_phase6a_visual_qa/` | 4 | 0.69 MB | Phase 6a QA |
| `docs/m6_phase6b_visual_qa/` | 6 | 1.15 MB | Phase 6b QA |
| `docs/m6_phase6c_visual_qa/` | 10 | 1.28 MB | Phase 6c QA |
| `docs/m6_phase6d_visual_qa/` | 5 | 0.68 MB | Phase 6d QA |

**Visual QA Total: 263 files (195 PNG + 45 JSON + 1 MD), 62.3 MB**

## Verification Method

Every file was copied using `robocopy /E /COPY:DAT` preserving timestamps and attributes. SHA-256 hashes were computed for each source file and each archive file. All 285 files show **exact byte-for-byte matches** between source and archive.

Verification command:
```powershell
Get-FileHash <source> -Algorithm SHA256
Get-FileHash <archive> -Algorithm SHA256
```

See `ARCHIVE_MANIFEST.sha256` for the complete manifest.

## Exclusions (Intentional)

The following were **not** included in this public archive:

| Category | Reason |
|----------|--------|
| SQLite databases (`*.db`) and manifests | Demo/test data only; reproducible from seeds/migrations; excluded by `.gitignore` |
| Evidence photo (`F:\RESQNET-DATA\evidence\`) | Pending visual privacy review; UUID-named, no EXIF |
| D: PDF reports (`D:\e\*.pdf`) | Outside E:/F: scope for this consolidation |
| `login.json`, credentials, tokens | Excluded by `.gitignore` |
| APKs, AABs, heap dumps, build caches | Build artifacts; excluded by `.gitignore` |
| Test fixtures (`resqnet-test-tmp/`, `resqnet-phase2b-full/`, etc.) | Reproducible test artifacts |
| `F:\mongodb.zip` | Not RESQNET-AI; invalid zip format |
| `F:\OPSPILOT-AI/` | Separate project |

## Repository Status

- This archive is committed to the public GitHub repository: `om-bhadauria/Project05_Resqnet-AI`
- All files are under 100 MB — **no Git LFS used**
- Repository is **public** — only non-sensitive, demo/test data included

## Recovery

To verify integrity after cloning:
```bash
cd archive
sha256sum -c ARCHIVE_MANIFEST.sha256
```

All checks should pass with `OK`.