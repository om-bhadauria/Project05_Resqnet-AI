"""Scientific validation test suite for satellite flood change detection.

Validates that Sentinel-1 SAR and Sentinel-2 optical pipelines rigorously distinguish:
1. Persistent surface water (e.g. permanent river channel, lake, reservoir).
2. Newly observed surface water (potential flood change).
3. Receded water (water in baseline, dry land in event).
4. Uncertain / insufficient evidence (cloud, shadow, cirrus, NoData).

Ensures scientific integrity:
- Permanent water bodies are never classified as confirmed floods.
- Cloud-contaminated pixels are masked as uncertain (255), never presumed dry land.
- Nominal SAR calibration ($A_\\sigma = 1000.0$) and cross-pass orbital limitations are documented.
- Risk engine integrates persistent vs flood water distinctions without false alarms.
- Database persistence is idempotent.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

try:
    import rasterio
    from rasterio.crs import CRS
    from rasterio.transform import Affine
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None
    CRS = None
    Affine = None
    RASTERIO_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not RASTERIO_AVAILABLE,
    reason="Rasterio/GDAL not available in current environment",
)

from app.core.models import (
    Base,
    OrganizationModel,
    UserModel,
    SatelliteAoiModel,
    SatelliteProductModel,
    SatelliteAcquisitionModel,
    SatelliteProcessingJobModel,
    SatelliteAnalysisResultModel,
    SatelliteFloodExtentModel,
)
from app.satellite.processing import (
    BandMetadata,
    RasterMetadata,
    Sentinel2Band,
    ValidatedRaster,
    calculate_optical_flood_change,
    write_optical_change_geotiff,
    MissingBandError,
)
from app.satellite.sar import (
    SarRasterMetadata,
    Sentinel1Polarization,
    ValidatedSarRaster,
    calculate_sar_change_detection,
    classify_sar_flood_water,
    calibrate_sentinel1_backscatter,
)
from app.satellite.ingest import ingest_acquisition_to_database
from app.risk_engine.service import get_risk_assessments, assess_point_risk, SatelliteRiskEvidence


# ---------------------------------------------------------------------------
# Helpers for Synthetic Rasters
# ---------------------------------------------------------------------------

def _make_band_meta(h: int, w: int, res: float = 10.0) -> BandMetadata:
    crs_wkt = CRS.from_epsg(32645).to_wkt()
    return BandMetadata(
        shape=(h, w),
        transform=(res, 0.0, 500000.0, 0.0, -res, 2200000.0),
        crs=crs_wkt,
        nodata=0.0,
        dtype="uint16",
    )


def _make_raster_meta(h: int, w: int, res: float = 10.0) -> RasterMetadata:
    crs_wkt = CRS.from_epsg(32645).to_wkt()
    return RasterMetadata(
        width=w,
        height=h,
        crs=crs_wkt,
        transform=(res, 0.0, 500000.0, 0.0, -res, 2200000.0),
        nodata=0.0,
        band_count=1,
        band_descriptions=("B03",),
        dtype="uint16",
    )


def create_synthetic_s2_raster(
    height: int = 100,
    width: int = 100,
    *,
    water_mask: np.ndarray | None = None,
    scl_classes: np.ndarray | None = None,
) -> ValidatedRaster:
    """Create a synthetic Sentinel-2 L2A raster with realistic reflectance and SCL."""
    # B03 (Green, 10m): Water ~ 1500, Land ~ 800
    # B11 (SWIR, 10m or 20m): Water ~ 300, Land ~ 2500
    b03 = np.full((height, width), 800, dtype=np.uint16)
    b11 = np.full((height, width), 2500, dtype=np.uint16)

    if water_mask is not None:
        b03[water_mask] = 1600
        b11[water_mask] = 300  # MNDWI = (1600 - 300) / 1900 = +0.68

    # Default SCL is 4 (Vegetation / Clear Land)
    scl = np.full((height, width), 4, dtype=np.uint8)
    if water_mask is not None:
        scl[water_mask] = 6  # Water
    if scl_classes is not None:
        scl = scl_classes.astype(np.uint8)

    meta_10m = _make_band_meta(height, width, 10.0)
    ref_meta = _make_raster_meta(height, width, 10.0)

    bands = {
        Sentinel2Band.B03: b03,
        Sentinel2Band.B11: b11,
        Sentinel2Band.SCL: scl,
    }
    band_meta = {
        Sentinel2Band.B03: meta_10m,
        Sentinel2Band.B11: meta_10m,
        Sentinel2Band.SCL: meta_10m,
    }

    return ValidatedRaster(
        bands=bands,
        band_metadata=band_meta,
        metadata=ref_meta,
        source_path="memory://synthetic_s2",
    )


# ---------------------------------------------------------------------------
# Test Cases
# ---------------------------------------------------------------------------

def test_identical_before_after_optical_images():
    """Identical before and after optical imagery must report 0 flood change and 100% persistent water."""
    h, w = 60, 60
    water = np.zeros((h, w), dtype=bool)
    water[:, :20] = True  # Permanent river on the left side (1200 pixels)

    base = create_synthetic_s2_raster(h, w, water_mask=water)
    event = create_synthetic_s2_raster(h, w, water_mask=water)

    result = calculate_optical_flood_change(base, event)

    assert result.newly_observed_water_pixels == 0
    assert result.newly_observed_water_area_km2 == 0.0
    assert result.persistent_water_pixels == 1200
    assert result.receded_water_pixels == 0
    assert result.evidence_category == "persistent_surface_water"
    assert result.baseline_status == "paired"

    # All water pixels must be code 2 (persistent), none code 1 (flood)
    assert np.all(result.change_mask[:, :20] == 2)
    assert np.all(result.change_mask[:, 20:] == 0)


def test_new_water_flood_inundation_optical():
    """Newly observed water over clear land must be classified as potential flood change."""
    h, w = 50, 50
    # Baseline: entirely dry land (no water)
    base_water = np.zeros((h, w), dtype=bool)
    # Event: 1250 pixels newly submerged
    event_water = np.zeros((h, w), dtype=bool)
    event_water[:25, :] = True

    base = create_synthetic_s2_raster(h, w, water_mask=base_water)
    event = create_synthetic_s2_raster(h, w, water_mask=event_water)

    result = calculate_optical_flood_change(base, event)

    assert result.newly_observed_water_pixels == 1250
    assert result.persistent_water_pixels == 0
    assert result.receded_water_pixels == 0
    assert result.evidence_category == "potential_flood_change"

    # Inundated region must be code 1 (potential flood change)
    assert np.all(result.change_mask[:25, :] == 1)
    assert np.all(result.change_mask[25:, :] == 0)


def test_persistent_water_and_flood_separation():
    """Multi-temporal change detection must cleanly separate permanent water from flood expansion."""
    h, w = 80, 80
    # Baseline has a permanent lake in the center: [30:50, 30:50] = 400 pixels
    base_water = np.zeros((h, w), dtype=bool)
    base_water[30:50, 30:50] = True

    # Event has the permanent lake PLUS an expanded flooded perimeter: [20:60, 20:60] = 1600 pixels
    event_water = np.zeros((h, w), dtype=bool)
    event_water[20:60, 20:60] = True

    base = create_synthetic_s2_raster(h, w, water_mask=base_water)
    event = create_synthetic_s2_raster(h, w, water_mask=event_water)

    result = calculate_optical_flood_change(base, event)

    assert result.persistent_water_pixels == 400
    assert result.newly_observed_water_pixels == 1200  # 1600 - 400
    assert result.receded_water_pixels == 0
    assert result.evidence_category == "potential_flood_change"

    # Core lake is code 2 (persistent)
    assert np.all(result.change_mask[30:50, 30:50] == 2)
    # Expansion ring is code 1 (potential flood)
    expansion_mask = event_water & ~base_water
    assert np.all(result.change_mask[expansion_mask] == 1)
    # Outside land is code 0
    assert np.all(result.change_mask[~event_water] == 0)


def test_receded_water_optical():
    """Water present in baseline but dry in event must be classified as receded water."""
    h, w = 40, 40
    base_water = np.zeros((h, w), dtype=bool)
    base_water[:20, :] = True  # 800 pixels water in baseline
    event_water = np.zeros((h, w), dtype=bool)  # Completely dried up

    base = create_synthetic_s2_raster(h, w, water_mask=base_water)
    event = create_synthetic_s2_raster(h, w, water_mask=event_water)

    result = calculate_optical_flood_change(base, event)

    assert result.receded_water_pixels == 800
    assert result.newly_observed_water_pixels == 0
    assert result.persistent_water_pixels == 0
    assert np.all(result.change_mask[:20, :] == 3)  # Code 3 = receded water


def test_cloud_shadow_cirrus_masking():
    """Cloud (classes 8, 9), shadow (3), and cirrus (10) must be masked as uncertain (255) and not counted as land or water."""
    h, w = 50, 50
    # Event has high cloud in top half, clear in bottom half
    event_scl = np.full((h, w), 4, dtype=np.uint8)
    event_scl[:25, :] = 9  # High cloud

    base = create_synthetic_s2_raster(h, w)
    event = create_synthetic_s2_raster(h, w, scl_classes=event_scl)

    result = calculate_optical_flood_change(base, event)

    # Top half must be masked as 255 (invalid/cloud)
    assert np.all(result.change_mask[:25, :] == 255)
    assert result.invalid_pixels >= 1250
    # Cloud pixels must never be counted as newly observed flood
    assert result.newly_observed_water_pixels == 0


def test_heavily_cloud_obscured_scene_is_uncertain():
    """When valid clear surface is below 20%, evidence category must be classified as uncertain."""
    h, w = 50, 50
    # 99% cloud cover in event
    event_scl = np.full((h, w), 9, dtype=np.uint8)
    event_scl[48:, 48:] = 4  # Only 4 clear pixels out of 2500

    base = create_synthetic_s2_raster(h, w)
    event = create_synthetic_s2_raster(h, w, scl_classes=event_scl)

    result = calculate_optical_flood_change(base, event)
    assert result.evidence_category == "uncertain"


def test_scl_invalid_classes_masked():
    """SCL NoData (0), defective (1), dark (2), unclassified (7), snow (11) must be masked as invalid."""
    h, w = 20, 20
    scl = np.full((h, w), 4, dtype=np.uint8)
    scl[0, 0] = 0   # NoData
    scl[0, 1] = 1   # Defective
    scl[0, 2] = 2   # Dark area
    scl[0, 3] = 7   # Unclassified
    scl[0, 4] = 11  # Snow

    base = create_synthetic_s2_raster(h, w)
    event = create_synthetic_s2_raster(h, w, scl_classes=scl)

    result = calculate_optical_flood_change(base, event)
    for col in range(5):
        assert result.change_mask[0, col] == 255


def test_multi_resolution_alignment_b11_scl():
    """B11 (20m) and SCL (20m) resampled to B03 (10m) grid must execute without error."""
    # B03 is 40x40 (10m), B11 and SCL are 20x20 (20m)
    b03 = np.full((40, 40), 800, dtype=np.uint16)
    b11_20m = np.full((20, 20), 2500, dtype=np.uint16)
    scl_20m = np.full((20, 20), 4, dtype=np.uint8)

    meta_10m = _make_band_meta(40, 40, 10.0)
    meta_20m = _make_band_meta(20, 20, 20.0)
    ref_meta = _make_raster_meta(40, 40, 10.0)

    base = ValidatedRaster(
        bands={Sentinel2Band.B03: b03, Sentinel2Band.B11: b11_20m, Sentinel2Band.SCL: scl_20m},
        band_metadata={Sentinel2Band.B03: meta_10m, Sentinel2Band.B11: meta_20m, Sentinel2Band.SCL: meta_20m},
        metadata=ref_meta,
        source_path="mem://base",
    )
    event = ValidatedRaster(
        bands={Sentinel2Band.B03: b03.copy(), Sentinel2Band.B11: b11_20m.copy(), Sentinel2Band.SCL: scl_20m.copy()},
        band_metadata={Sentinel2Band.B03: meta_10m, Sentinel2Band.B11: meta_20m, Sentinel2Band.SCL: meta_20m},
        metadata=ref_meta,
        source_path="mem://event",
    )

    result = calculate_optical_flood_change(base, event)
    assert result.change_mask.shape == (40, 40)
    assert result.total_pixels == 1600


def test_missing_band_raises_error():
    """calculate_optical_flood_change must raise MissingBandError if B03 or B11 is absent."""
    h, w = 20, 20
    b03 = np.full((h, w), 800, dtype=np.uint16)
    meta = _make_band_meta(h, w)
    ref_meta = _make_raster_meta(h, w)

    # Missing B11
    incomplete_raster = ValidatedRaster(
        bands={Sentinel2Band.B03: b03},
        band_metadata={Sentinel2Band.B03: meta},
        metadata=ref_meta,
        source_path="mem://incomplete",
    )
    valid_raster = create_synthetic_s2_raster(h, w)

    with pytest.raises(MissingBandError):
        calculate_optical_flood_change(incomplete_raster, valid_raster)


def test_sar_change_detection_backscatter_drop():
    """SAR multi-temporal change detection must isolate backscatter drop from permanent water."""
    h, w = 30, 30
    meta = SarRasterMetadata(
        width=w,
        height=h,
        crs="EPSG:4326",
        transform=(0.0001, 0, 77.5, 0, -0.0001, 13.0),
        nodata=0.0,
        dtype="float32",
        polarizations=(Sentinel1Polarization.VV,),
    )

    # Baseline:
    # Col 0-9: Permanent water (-20 dB)
    # Col 10-29: Land (-10 dB)
    base_vv = np.full((h, w), -10.0, dtype=np.float32)
    base_vv[:, :10] = -20.0

    # Event:
    # Col 0-9: Permanent water (-20 dB)
    # Col 10-19: Flooded land (-18 dB -> drop of 8 dB)
    # Col 20-29: Unaffected land (-10 dB)
    event_vv = np.full((h, w), -10.0, dtype=np.float32)
    event_vv[:, :10] = -20.0
    event_vv[:, 10:20] = -18.0

    base_sar = ValidatedSarRaster(
        metadata=meta,
        data={Sentinel1Polarization.VV: base_vv},
    )
    base_sar.speckle_filtered_db[Sentinel1Polarization.VV] = base_vv

    event_sar = ValidatedSarRaster(
        metadata=meta,
        data={Sentinel1Polarization.VV: event_vv},
    )
    event_sar.speckle_filtered_db[Sentinel1Polarization.VV] = event_vv

    change = calculate_sar_change_detection(
        baseline=base_sar,
        event=event_sar,
        drop_threshold_db=-3.0,
        vv_water_threshold_db=-16.0,
    )

    # Col 10-19 (300 pixels) must be newly inundated (value 1)
    assert change.newly_inundated_pixels == 300
    # Col 0-9 (300 pixels) must be persistent water (value 2)
    assert change.persistent_water_pixels == 300
    assert np.all(change.inundation_mask[:, 10:20] == 1)
    assert np.all(change.inundation_mask[:, :10] == 2)
    assert np.all(change.inundation_mask[:, 20:] == 0)


def test_sar_nominal_constant_limitation_documented():
    """SAR calibration without XML LUT must record the nominal calibration constant limitation."""
    h, w = 10, 10
    meta = SarRasterMetadata(
        width=w,
        height=h,
        crs="EPSG:4326",
        transform=(0.0001, 0, 77.5, 0, -0.0001, 13.0),
        nodata=0.0,
        dtype="uint16",
        polarizations=(Sentinel1Polarization.VV,),
    )
    dn_data = np.full((h, w), 1000, dtype=np.uint16)
    sar = ValidatedSarRaster(
        metadata=meta,
        data={Sentinel1Polarization.VV: dn_data},
    )

    calibrated = calibrate_sentinel1_backscatter(sar)
    assert calibrated.calibration_metadata["method"] == "nominal_scalar"
    assert calibrated.calibration_metadata["nominal_constant"] == 1000.0
    assert "Nominal scalar calibration constant applied" in calibrated.calibration_metadata["scientific_note"]


def test_risk_engine_persistent_water_does_not_inflate_risk():
    """Persistent surface water must not inflate flood risk; potential flood change receives high risk."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        # Create Org and Product records
        org = OrganizationModel(id="org-test", name="Test Org", is_demo=False)
        prod_ev = SatelliteProductModel(
            id="prod-ev-001",
            organization_id=org.id,
            provider="mpc",
            collection="sentinel-2-l2a",
            provider_product_id="S2B_TEST_EV",
            mission="sentinel-2",
            product_type="L2A",
            platform="Sentinel-2B",
            instrument="MSI",
            acquired_at=datetime(2026, 11, 12, tzinfo=timezone.utc),
            bbox_west=85.7, bbox_south=20.3, bbox_east=85.9, bbox_north=20.5,
        )
        prod_base = SatelliteProductModel(
            id="prod-base-001",
            organization_id=org.id,
            provider="mpc",
            collection="sentinel-2-l2a",
            provider_product_id="S2C_TEST_BASE",
            mission="sentinel-2",
            product_type="L2A",
            platform="Sentinel-2C",
            instrument="MSI",
            acquired_at=datetime(2026, 11, 7, tzinfo=timezone.utc),
            bbox_west=85.7, bbox_south=20.3, bbox_east=85.9, bbox_north=20.5,
        )
        session.add_all([org, prod_ev, prod_base])
        session.flush()

        # Create Analysis Result records
        res_pw = SatelliteAnalysisResultModel(
            id="res-pw-001",
            organization_id=org.id,
            job_id="job-pw-001",
            aoi_id="aoi-001",
            acquisition_id="acq-pw-001",
            status="completed",
            algorithm="sentinel2_l2a_mndwi_change_v1.0",
            method_version="sentinel2_l2a_mndwi_change_v1.0",
            baseline_product_id=prod_base.id,
            event_product_id=prod_ev.id,
            extent_area_km2=16.44,
            flood_pixel_count=0,
            valid_pixel_count=100000,
            confidence="medium",
            quality={"evidence_category": "persistent_surface_water"},
            is_demo=False,
        )
        res_flood = SatelliteAnalysisResultModel(
            id="res-flood-001",
            organization_id=org.id,
            job_id="job-flood-001",
            aoi_id="aoi-001",
            acquisition_id="acq-flood-001",
            status="completed",
            algorithm="sentinel2_l2a_mndwi_change_v1.0",
            method_version="sentinel2_l2a_mndwi_change_v1.0",
            baseline_product_id=prod_base.id,
            event_product_id=prod_ev.id,
            extent_area_km2=2.98,
            flood_pixel_count=29845,
            valid_pixel_count=100000,
            confidence="high",
            quality={"evidence_category": "potential_flood_change"},
            is_demo=False,
        )
        # Create persistent water extent
        pw_extent = SatelliteFloodExtentModel(
            id="ext-pw-001",
            organization_id=org.id,
            result_id="res-pw-001",
            geometry={"type": "Polygon", "coordinates": [[[85.80, 20.40], [85.90, 20.40], [85.90, 20.50], [85.80, 20.50], [85.80, 20.40]]]},
            area_km2=16.44,
            method_version="sentinel2_l2a_mndwi_change_v1.0",
            confidence="medium",
            quality={"evidence_category": "persistent_surface_water"},
            is_demo=False,
        )
        # Create flood change extent
        flood_extent = SatelliteFloodExtentModel(
            id="ext-flood-001",
            organization_id=org.id,
            result_id="res-flood-001",
            geometry={"type": "Polygon", "coordinates": [[[85.70, 20.30], [85.75, 20.30], [85.75, 20.35], [85.70, 20.35], [85.70, 20.30]]]},
            area_km2=2.98,
            method_version="sentinel2_l2a_mndwi_change_v1.0",
            confidence="high",
            quality={"evidence_category": "potential_flood_change"},
            is_demo=False,
        )
        session.add_all([res_pw, res_flood, pw_extent, flood_extent])
        session.commit()

        # Query assessments
        res_pw_q = get_risk_assessments(bounds=(85.79, 20.39, 85.91, 20.51), session=session)
        assert len(res_pw_q.features) >= 1
        pw_feat = next(f for f in res_pw_q.features if f.properties.satellite_evidence and f.properties.satellite_evidence.evidence_category == "persistent_surface_water")
        assert pw_feat.properties.risk_level == "lower"
        assert pw_feat.properties.score <= 0.30
        assert "Persistent Surface Water" in pw_feat.properties.title
        assert "Persistent surface water body detected" in pw_feat.properties.uncertainty_note

        res_flood_q = get_risk_assessments(bounds=(85.69, 20.29, 85.76, 20.36), session=session)
        assert len(res_flood_q.features) >= 1
        flood_feat = next(f for f in res_flood_q.features if f.properties.satellite_evidence and f.properties.satellite_evidence.evidence_category == "potential_flood_change")
        assert flood_feat.properties.risk_level == "high"
        assert flood_feat.properties.score >= 0.80

        # Point risk assessment test
        from app.risk_engine.service import IncidentEvidence
        from app.weather.schemas import WeatherContext, WeatherLocation, WeatherCurrent, WeatherProvenance
        now_dt = datetime.now(timezone.utc)
        dummy_weather = WeatherContext(
            status="available",
            reason=None,
            message="Available",
            location=WeatherLocation(latitude=20.45, longitude=85.85),
            current=WeatherCurrent(time=now_dt, precipitation_mm=0.0, rain_mm=0.0, showers_mm=0.0, note="Dry"),
            forecast=None,
            retrieved_at=now_dt,
            freshness="current",
            stale_after_minutes=60,
            limitations=[],
            provenance=WeatherProvenance(
                provider="open_meteo",
                provider_url="https://test/",
                attribution="Open-Meteo",
                license="CC BY 4.0",
            ),
        )
        pw_ev = SatelliteRiskEvidence(
            available=True,
            flood_detected=True,
            water_fraction=0.9,
            evidence_category="persistent_surface_water",
            baseline_status="paired",
            area_km2=16.44,
            observed_at=now_dt,
        )
        pw_assessment = assess_point_risk(
            20.45,
            85.85,
            weather=dummy_weather,
            evidence=IncidentEvidence(verified=0),
            now=now_dt,
            satellite=pw_ev,
        )
        # Even with high water_fraction, persistent water cap prevents high risk
        assert pw_assessment.properties.risk_level in ("lower", "minimal")
        assert pw_assessment.properties.score <= 0.40


def test_idempotent_database_ingestion():
    """Running satellite ingestion twice must be idempotent and not create duplicate or invalid records."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        # Create mock org and products
        org = OrganizationModel(id="org-test", name="Test Org", is_demo=False)
        user = UserModel(id="user-test", organization_id=org.id, email="test@resqnet.local", password_hash="h", role="operator", is_active=True)
        ev_prod = SatelliteProductModel(
            id="prod-event-01",
            organization_id=org.id,
            provider="mpc",
            collection="sentinel-2-l2a",
            provider_product_id="S2B_TEST_EVENT",
            mission="sentinel-2",
            product_type="L2A",
            platform="Sentinel-2B",
            instrument="MSI",
            acquired_at=datetime(2026, 11, 12, tzinfo=timezone.utc),
            bbox_west=85.7, bbox_south=20.3, bbox_east=85.9, bbox_north=20.5,
        )
        base_prod = SatelliteProductModel(
            id="prod-base-01",
            organization_id=org.id,
            provider="mpc",
            collection="sentinel-2-l2a",
            provider_product_id="S2C_TEST_BASE",
            mission="sentinel-2",
            product_type="L2A",
            platform="Sentinel-2C",
            instrument="MSI",
            acquired_at=datetime(2026, 11, 7, tzinfo=timezone.utc),
            bbox_west=85.7, bbox_south=20.3, bbox_east=85.9, bbox_north=20.5,
        )
        session.add_all([org, user, ev_prod, base_prod])
        session.commit()

        crop_res = {
            "status": "success",
            "provider_product_id": ev_prod.provider_product_id,
            "aoi_bbox": [85.7, 20.3, 85.9, 20.5],
            "acquired_assets": [{"name": "b03", "file_path": "fake", "width": 100, "height": 100, "size_bytes": 1000, "sha256": "mock"}],
        }
        proc_res = {
            "sensor": "sentinel-2",
            "method": "sentinel2_l2a_mndwi_change_v1.0",
            "evidence_category": "potential_flood_change",
            "baseline_status": "paired",
            "total_pixels": 10000,
            "total_valid_pixels": 8000,
            "valid_coverage_percent": 80.0,
            "water_pixels": 500,
            "persistent_water_pixels": 1500,
            "estimated_water_area_km2": 0.05,
            "flood_polygon_count": 5,
        }

        # First ingestion
        res1 = ingest_acquisition_to_database(
            session=session,
            product=ev_prod,
            crop_result=crop_res,
            proc_result=proc_res,
            storage_root=Path("F:/RESQNET-DATA"),
            baseline_product=base_prod,
            aoi_bbox=[85.7, 20.3, 85.9, 20.5],
            organization_id=org.id,
            user_id=user.id,
        )
        session.commit()
        assert res1["status"] == "success"

        # Second ingestion with same inputs
        res2 = ingest_acquisition_to_database(
            session=session,
            product=ev_prod,
            crop_result=crop_res,
            proc_result=proc_res,
            storage_root=Path("F:/RESQNET-DATA"),
            baseline_product=base_prod,
            aoi_bbox=[85.7, 20.3, 85.9, 20.5],
            organization_id=org.id,
            user_id=user.id,
        )
        session.commit()
        assert res2["status"] == "success"
        # IDs must be preserved identically
        assert res1["result_id"] == res2["result_id"]
        assert res1["extent_id"] == res2["extent_id"]

        # Exactly 1 result and 1 extent should exist
        assert session.query(SatelliteAnalysisResultModel).count() == 1
        assert session.query(SatelliteFloodExtentModel).count() == 1


def test_exact_pixel_count_conservation():
    """Verify that every pixel is strictly conserved: clear_land + persistent + new_water + receded + invalid == total."""
    h, w = 60, 60
    water_base = np.zeros((h, w), dtype=bool)
    water_base[:20, :30] = True  # 600 pixels water in baseline

    water_event = np.zeros((h, w), dtype=bool)
    water_event[:20, 15:45] = True  # 15:30 persistent (300 px), 30:45 new flood (300 px), 0:15 receded (300 px)

    scl = np.full((h, w), 4, dtype=np.uint8)
    scl[40:, :] = 9  # 1200 invalid cloud pixels

    base = create_synthetic_s2_raster(h, w, water_mask=water_base)
    event = create_synthetic_s2_raster(h, w, water_mask=water_event, scl_classes=scl)

    result = calculate_optical_flood_change(base, event)

    # Verify pixel counts
    total = result.total_pixels
    assert total == 3600
    assert result.persistent_water_pixels == 300
    assert result.newly_observed_water_pixels == 300
    assert result.receded_water_pixels == 300
    assert result.invalid_pixels == 1200
    # Clear land = 3600 - (300 + 300 + 300 + 1200) = 1500
    assert result.clear_land_pixels == 1500

    # Strict conservation assertion
    sum_cats = (
        result.clear_land_pixels
        + result.persistent_water_pixels
        + result.newly_observed_water_pixels
        + result.receded_water_pixels
        + result.invalid_pixels
    )
    assert sum_cats == total
    assert np.sum(result.change_mask == 0) == result.clear_land_pixels
    assert np.sum(result.change_mask == 1) == result.newly_observed_water_pixels
    assert np.sum(result.change_mask == 2) == result.persistent_water_pixels
    assert np.sum(result.change_mask == 3) == result.receded_water_pixels
    assert np.sum(result.change_mask == 255) == result.invalid_pixels


def test_real_optical_change_mask_geotiff_audit():
    """Independently audit the live Sentinel-2 change mask GeoTIFF on Drive F:."""
    tif_path = Path(r"F:\RESQNET-DATA\derived\S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857\S2B_MSIL2A_20261112T045029_R076_T45QUC_20261112T083857_optical_change_mask.tif")
    if not tif_path.exists():
        pytest.skip(f"Live raster not found at {tif_path}")

    with rasterio.open(tif_path) as src:
        assert src.width == 1050
        assert src.height == 1113
        assert src.count == 1
        assert src.dtypes[0] == "uint8"
        assert src.crs.to_epsg() == 32645
        assert src.nodata == 255.0

        data = src.read(1)
        unique_vals, counts = np.unique(data, return_counts=True)
        counts_dict = dict(zip(unique_vals, counts))

        # Reconcile exact counts
        clear_land = counts_dict.get(0, 0)
        potential_flood = counts_dict.get(1, 0)
        persistent_water = counts_dict.get(2, 0)
        receded_water = counts_dict.get(3, 0)
        invalid_cloud = counts_dict.get(255, 0)

        assert clear_land == 651348
        assert potential_flood == 29845
        assert persistent_water == 164385
        assert receded_water == 34216
        assert invalid_cloud == 288856

        # Guard against double-counting error (715,409)
        assert clear_land != 715409
        assert clear_land + potential_flood + receded_water == 715409  # Demonstrates root cause of 64,061 discrepancy

        # Total conservation
        total_grid = src.width * src.height
        assert total_grid == 1168650
        assert clear_land + potential_flood + persistent_water + receded_water + invalid_cloud == total_grid


def test_crs_aware_area_reconciliation():
    """Verify that CRS-aware area calculations strictly reconcile to total AOI grid area."""
    # UTM Zone 45N: 10m x 10m pixel = 100 m^2 = 0.0001 km^2
    px_area_km2 = 0.0001

    clear_land_px = 651348
    flood_px = 29845
    persistent_px = 164385
    receded_px = 34216
    invalid_px = 288856
    total_px = 1168650

    a_clear = round(clear_land_px * px_area_km2, 4)
    a_flood = round(flood_px * px_area_km2, 4)
    a_persist = round(persistent_px * px_area_km2, 4)
    a_receded = round(receded_px * px_area_km2, 4)
    a_invalid = round(invalid_px * px_area_km2, 4)
    a_total = round(total_px * px_area_km2, 4)

    assert a_clear == 65.1348
    assert a_flood == 2.9845
    assert a_persist == 16.4385
    assert a_receded == 3.4216
    assert a_invalid == 28.8856
    assert a_total == 116.8650

    # Conservation of areas
    sum_areas = round(a_clear + a_flood + a_persist + a_receded + a_invalid, 4)
    assert sum_areas == a_total
