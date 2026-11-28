"""Comprehensive test suite for Sentinel-1 GRD SAR processing pipeline.

Exercises:
- SAR product validation (VV, VH polarizations)
- Radiometric calibration (DN to linear and decibel sigma0)
- Calibration with range lookup table (LUT) and nominal constant
- Enhanced Lee speckle filtering
- Dual-polarization flood water classification
- Multi-temporal SAR backscatter drop change detection
- Geospatial GeoTIFF writing and reading
- Vector flood extent polygonization
- End-to-end ProcessingEngineImpl execution for Sentinel-1 GRD
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import numpy as np
import pytest

try:
    import rasterio
    from rasterio.crs import CRS
    from rasterio.transform import from_bounds
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None  # type: ignore
    CRS = None  # type: ignore
    from_bounds = None  # type: ignore
    RASTERIO_AVAILABLE = False

pytestmark = pytest.mark.skipif(
    not RASTERIO_AVAILABLE,
    reason="Rasterio/GDAL not available in current environment",
)

from app.core.config import Settings
from app.core.models import (
    Base,
    SatelliteAcquisitionModel,
    SatelliteAnalysisResultModel,
    SatelliteFloodExtentModel,
    SatelliteProcessingJobModel,
    SatelliteProductModel,
    new_id,
)
from app.satellite.engine import ProcessingEngineImpl
from app.satellite.sar import (
    InvalidSarRasterError,
    MissingPolarizationError,
    SarChangeDetectionResult,
    SarProcessingError,
    SarRasterMetadata,
    SarWaterClassificationResult,
    Sentinel1Polarization,
    ValidatedSarRaster,
    calibrate_sentinel1_backscatter,
    calculate_sar_change_detection,
    classify_sar_flood_water,
    extract_flood_polygons_from_mask,
    filter_sar_raster,
    lee_speckle_filter,
    parse_sentinel1_calibration_xml,
    read_sar_geotiff,
    validate_sentinel1_grd_raster,
    write_sar_geotiff,
)
from app.storage.config import StorageConfig
from app.storage.downloads import DownloadManager
from app.storage.service import StorageService
from app.satellite.retrieval import SatelliteRetrievalService

from sqlalchemy import create_engine
from sqlalchemy.orm import Session


def create_synthetic_sar_raster(
    width: int = 50,
    height: int = 50,
    *,
    water_left: bool = True,
    flooded: bool = False,
) -> ValidatedSarRaster:
    """Create synthetic Sentinel-1 GRD raster with realistic backscatter.

    Physical backscatter properties:
    - Calm water: very low specular backscatter (VV: ~ -20 dB, VH: ~ -28 dB)
    - Rough land/vegetation: higher volume backscatter (VV: ~ -10 dB, VH: ~ -16 dB)
    - Flooded area: significant drop from baseline land values
    """
    metadata = SarRasterMetadata(
        width=width,
        height=height,
        crs="EPSG:4326",
        transform=(0.0001, 0, 77.5, 0, -0.0001, 13.0),
        nodata=0.0,
        polarizations=(Sentinel1Polarization.VV, Sentinel1Polarization.VH),
        dtype="float32",
    )

    # Land: ~ -10 dB (sigma0 = 0.1, DN = sqrt(0.1) * 1000 = 316.2)
    # Water: ~ -20 dB (sigma0 = 0.01, DN = sqrt(0.01) * 1000 = 100.0)
    # VH Land: ~ -16 dB (sigma0 = 0.025, DN = 158.1)
    # VH Water: ~ -28 dB (sigma0 = 0.0016, DN = 40.0)
    raw_vv = np.full((height, width), 316.0, dtype=np.float32)
    raw_vh = np.full((height, width), 158.0, dtype=np.float32)

    if water_left:
        # Permanent water body on the left quarter
        raw_vv[:, : width // 4] = 100.0
        raw_vh[:, : width // 4] = 40.0

    if flooded:
        # Inundation event in the middle half
        raw_vv[:, width // 4 : 3 * width // 4] = 100.0
        raw_vh[:, width // 4 : 3 * width // 4] = 40.0

    # Add realistic speckle variations (log-normal / gamma distribution)
    rng = np.random.default_rng(42)
    noise_vv = rng.normal(1.0, 0.05, size=(height, width)).astype(np.float32)
    noise_vh = rng.normal(1.0, 0.05, size=(height, width)).astype(np.float32)

    raw_vv = np.maximum(10.0, raw_vv * noise_vv)
    raw_vh = np.maximum(10.0, raw_vh * noise_vh)

    data = {
        Sentinel1Polarization.VV: raw_vv,
        Sentinel1Polarization.VH: raw_vh,
    }
    return ValidatedSarRaster(metadata=metadata, data=data)


def test_sar_raster_validation() -> None:
    raster = create_synthetic_sar_raster()
    assert raster.has_polarization(Sentinel1Polarization.VV)
    assert raster.has_polarization(Sentinel1Polarization.VH)
    assert not raster.has_polarization(Sentinel1Polarization.HH)
    assert raster.get_polarization("vv").shape == (50, 50)


def test_radiometric_calibration_physics() -> None:
    raster = create_synthetic_sar_raster(width=20, height=20, water_left=True, flooded=False)
    calibrate_sentinel1_backscatter(raster)

    assert Sentinel1Polarization.VV in raster.calibrated_linear
    assert Sentinel1Polarization.VV in raster.calibrated_db
    vv_db = raster.calibrated_db[Sentinel1Polarization.VV]

    # Water pixels (left 5 columns) should be ~ -20 dB
    water_db_mean = np.mean(vv_db[:, :5])
    assert -23.0 < water_db_mean < -17.0

    # Land pixels (right columns) should be ~ -10 dB
    land_db_mean = np.mean(vv_db[:, 10:])
    assert -13.0 < land_db_mean < -7.0


def test_lee_speckle_filtering_reduces_variance() -> None:
    raster = create_synthetic_sar_raster(width=40, height=40)
    calibrate_sentinel1_backscatter(raster)
    raw_linear = np.copy(raster.calibrated_linear[Sentinel1Polarization.VV])

    filter_sar_raster(raster, window_size=5, enl=4.9)
    filtered_db = raster.speckle_filtered_db[Sentinel1Polarization.VV]

    # Over a homogeneous land patch, variance should decrease after Lee filtering
    raw_land = raw_linear[15:35, 15:35]
    filt_db_land = filtered_db[15:35, 15:35]
    filt_lin_land = 10.0 ** (filt_db_land / 10.0)

    raw_var = np.var(raw_land)
    filt_var = np.var(filt_lin_land)
    assert filt_var < raw_var


def test_dual_polarization_water_classification() -> None:
    # 50x50 raster with left quarter water
    raster = create_synthetic_sar_raster(width=40, height=40, water_left=True, flooded=False)
    result = classify_sar_flood_water(raster, vv_threshold_db=-16.0, vh_threshold_db=-24.0)

    assert isinstance(result, SarWaterClassificationResult)
    assert result.water_mask.shape == (40, 40)
    # The water region is 40 * 10 = 400 pixels
    assert 350 <= result.water_pixel_count <= 420
    assert result.water_fraction > 0.20
    assert result.estimated_water_area_km2 > 0


def test_multi_temporal_change_detection() -> None:
    # Baseline: water on left only
    base = create_synthetic_sar_raster(width=40, height=40, water_left=True, flooded=False)
    # Event: flood inundation in middle
    event = create_synthetic_sar_raster(width=40, height=40, water_left=True, flooded=True)

    result = calculate_sar_change_detection(
        base,
        event,
        drop_threshold_db=-3.0,
        vv_water_threshold_db=-16.0,
    )

    assert isinstance(result, SarChangeDetectionResult)
    assert result.inundation_mask.shape == (40, 40)
    # Persistent water on left: 40 * 10 = ~400 pixels
    assert 350 <= result.persistent_water_pixels <= 420
    # Newly inundated in middle: 40 * 20 = ~800 pixels
    assert 700 <= result.newly_inundated_pixels <= 850
    assert result.newly_inundated_area_km2 > 0
    # Difference dB should show drops <= -3 dB in flooded zone
    mean_drop = np.mean(result.difference_db[:, 10:30])
    assert mean_drop < -5.0


def test_flood_polygon_extraction() -> None:
    raster = create_synthetic_sar_raster(width=30, height=30, water_left=True, flooded=False)
    class_res = classify_sar_flood_water(raster)
    polygons = extract_flood_polygons_from_mask(class_res.water_mask, raster.metadata)

    assert len(polygons) >= 1
    poly = polygons[0]
    assert poly["type"] in ("Polygon", "MultiPolygon")
    assert "coordinates" in poly
    coords = poly["coordinates"]
    assert len(coords) > 0


def test_sar_geotiff_io(tmp_path: Path) -> None:
    raster = create_synthetic_sar_raster(width=20, height=20)
    calibrate_sentinel1_backscatter(raster)
    db_arr = raster.calibrated_db[Sentinel1Polarization.VV]

    out_file = tmp_path / "test_sar.tif"
    write_sar_geotiff(db_arr, raster.metadata, out_file)

    assert out_file.exists()
    assert out_file.stat().st_size > 0

    read_arr, read_meta = read_sar_geotiff(out_file)
    assert read_arr.shape == (20, 20)
    assert read_meta.width == 20
    assert read_meta.height == 20
    np.testing.assert_allclose(read_arr, db_arr, rtol=1e-4, atol=1e-4)


def test_processing_engine_sentinel1_grd_end_to_end(tmp_path: Path) -> None:
    """Verify that ProcessingEngineImpl runs Sentinel-1 GRD SAR pipeline end-to-end."""
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(db_engine)
    session = Session(db_engine)

    storage_root = tmp_path / "storage"
    storage_root.mkdir(parents=True)
    raw_dir = storage_root / "raw" / "sentinel-1-grd" / "2026"
    raw_dir.mkdir(parents=True)

    # Create baseline and event GeoTIFFs
    baseline_path = raw_dir / "s1_baseline.tif"
    event_path = raw_dir / "s1_event.tif"

    base_sar = create_synthetic_sar_raster(width=40, height=40, water_left=False, flooded=False)
    event_sar = create_synthetic_sar_raster(width=40, height=40, water_left=False, flooded=True)

    write_sar_geotiff(base_sar.data[Sentinel1Polarization.VV], base_sar.metadata, baseline_path)
    write_sar_geotiff(event_sar.data[Sentinel1Polarization.VV], event_sar.metadata, event_path)

    settings = Settings(
        app_name="test",
        environment="test",
        database_url="sqlite:///:memory:",
        token_secret="test-only-token-secret",
        token_ttl_minutes=60,
        cors_origins=("http://testserver",),
        seed_demo_data=False,
        demo_password="test-password",
        storage_enabled=True,
        storage_root=str(storage_root),
    )
    storage = StorageService(StorageConfig.from_settings(settings))
    retrieval = SatelliteRetrievalService(
        session,
        settings=settings,
        storage=storage,
        downloads=DownloadManager(max_concurrent=1),
        transport=None,
    )
    engine = ProcessingEngineImpl(
        session=session,
        settings=settings,
        storage=storage,
        retrieval=retrieval,
    )

    # Insert test database records
    org_id = "00000000-0000-0000-0000-000000000001"
    aoi_id = "11111111-1111-1111-1111-111111111111"
    now = datetime(2026, 10, 27, 8, 0, tzinfo=timezone.utc)

    base_prod = SatelliteProductModel(
        id=new_id(),
        organization_id=org_id,
        provider="copernicus_cdse",
        provider_product_id="S1A_IW_GRDH_1SDV_20261020T080000",
        collection="sentinel-1-grd",
        mission="sentinel-1",
        product_type="GRD",
        acquired_at=now,
        bbox_west=77.5,
        bbox_south=12.9,
        bbox_east=77.6,
        bbox_north=13.0,
        storage_locator="raw/sentinel-1-grd/2026/s1_baseline.tif",
        storage_status="stored",
    )
    event_prod = SatelliteProductModel(
        id=new_id(),
        organization_id=org_id,
        provider="copernicus_cdse",
        provider_product_id="S1A_IW_GRDH_1SDV_20261027T080000",
        collection="sentinel-1-grd",
        mission="sentinel-1",
        product_type="GRD",
        acquired_at=now,
        bbox_west=77.5,
        bbox_south=12.9,
        bbox_east=77.6,
        bbox_north=13.0,
        storage_locator="raw/sentinel-1-grd/2026/s1_event.tif",
        storage_status="stored",
    )
    acq = SatelliteAcquisitionModel(
        id=new_id(),
        organization_id=org_id,
        aoi_id=aoi_id,
        baseline_product_id=base_prod.id,
        event_product_id=event_prod.id,
        time_gap_hours=168.0,
        created_by_user_id="22222222-2222-2222-2222-222222222222",
    )
    job = SatelliteProcessingJobModel(
        id=new_id(),
        organization_id=org_id,
        aoi_id=aoi_id,
        acquisition_id=acq.id,
        status="running",
        algorithm="sar-change",
        method_version="sar-change-v0.2",
        created_by_user_id="22222222-2222-2222-2222-222222222222",
    )

    session.add_all([base_prod, event_prod, acq, job])
    session.commit()

    # Execute engine run for Sentinel-1 GRD
    engine.run(job)

    # Verify that SatelliteAnalysisResultModel was created with SAR parameters
    result = session.query(SatelliteAnalysisResultModel).filter_by(job_id=job.id).first()
    assert result is not None
    assert result.status == "succeeded"
    assert result.method_version == "sar-change-v0.2"
    assert "vv_threshold_db" in result.parameters
    assert result.flood_pixel_count is not None
    assert result.flood_pixel_count > 0

    # Verify that SatelliteFloodExtentModel was created
    extent = session.query(SatelliteFloodExtentModel).filter_by(result_id=result.id).first()
    assert extent is not None
    assert extent.area_km2 > 0
    assert extent.geometry is not None
    assert extent.geometry["type"] in ("Polygon", "MultiPolygon")


def test_calibrate_sentinel1_backscatter_range_lut() -> None:
    """Verify radiometric calibration with a 1D range lookup table (LUT)."""
    raster = create_synthetic_sar_raster(width=20, height=10)
    # 1D LUT matching width
    lut = np.linspace(950.0, 1050.0, 20, dtype=np.float32)
    calibrate_sentinel1_backscatter(raster, calibration_lut=lut)

    assert raster.calibration_metadata["method"] == "range_lut"
    assert raster.calibration_metadata["lut_shape"] == [20]
    assert raster.calibrated_linear[Sentinel1Polarization.VV] is not None
    assert raster.calibrated_db[Sentinel1Polarization.VV] is not None
    assert np.all(np.isfinite(raster.calibrated_db[Sentinel1Polarization.VV]))


def test_parse_sentinel1_calibration_xml(tmp_path: Path) -> None:
    """Verify parsing ESA Sentinel-1 calibration XML."""
    xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<calibration>
  <calibrationVectorList count="2">
    <calibrationVector>
      <line>0</line>
      <pixel count="4">0 10 20 30</pixel>
      <sigmaNought count="4">1000.0 1020.0 1040.0 1060.0</sigmaNought>
    </calibrationVector>
    <calibrationVector>
      <line>100</line>
      <pixel count="4">0 10 20 30</pixel>
      <sigmaNought count="4">1005.0 1025.0 1045.0 1065.0</sigmaNought>
    </calibrationVector>
  </calibrationVectorList>
</calibration>
"""
    xml_file = tmp_path / "calibration-s1a-iw-grd.xml"
    xml_file.write_text(xml_content, encoding="utf-8")

    lut = parse_sentinel1_calibration_xml(xml_file, target_width=31)
    assert lut is not None
    assert len(lut) == 31
    assert lut[0] == pytest.approx(1000.0)
    assert lut[30] == pytest.approx(1060.0)
    assert lut[15] == pytest.approx(1030.0)

    # Missing file returns None cleanly
    assert parse_sentinel1_calibration_xml(tmp_path / "nonexistent.xml") is None


def test_calibrate_sentinel1_backscatter_non_positive_and_nodata() -> None:
    """Verify that zero, negative, and NaN raw values are masked to NoData cleanly."""
    meta = SarRasterMetadata(
        width=4,
        height=4,
        crs="EPSG:4326",
        transform=(0.001, 0, 77.0, 0, -0.001, 13.0),
        nodata=0.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="float32",
    )
    raw_vv = np.array([
        [0.0, -10.0, np.nan, 300.0],
        [316.0, 100.0, 0.0, 40.0],
        [np.nan, 300.0, 316.0, 100.0],
        [40.0, 0.0, -5.0, 300.0],
    ], dtype=np.float32)

    raster = ValidatedSarRaster(metadata=meta, data={Sentinel1Polarization.VV: raw_vv})
    calibrate_sentinel1_backscatter(raster, calibration_constant=1000.0)

    db = raster.calibrated_db[Sentinel1Polarization.VV]
    assert np.isnan(db[0, 0])  # zero (nodata)
    assert np.isnan(db[0, 1])  # negative
    assert np.isnan(db[0, 2])  # NaN
    assert np.isfinite(db[0, 3])  # valid DN 300.0


def test_classify_sar_flood_water_missing_polarization() -> None:
    """Verify MissingPolarizationError when neither VV nor VH is available."""
    meta = SarRasterMetadata(
        width=4,
        height=4,
        crs="EPSG:4326",
        transform=(0.001, 0, 77.0, 0, -0.001, 13.0),
        nodata=0.0,
        polarizations=(Sentinel1Polarization.HH,),
        dtype="float32",
    )
    raw_hh = np.full((4, 4), 300.0, dtype=np.float32)
    raster = ValidatedSarRaster(metadata=meta, data={Sentinel1Polarization.HH: raw_hh})

    with pytest.raises(MissingPolarizationError, match="Neither VV nor VH"):
        classify_sar_flood_water(raster)


def test_classify_sar_flood_water_single_polarization() -> None:
    """Verify water classification works with single polarization (VV-only or VH-only)."""
    meta_vv = SarRasterMetadata(
        width=20,
        height=20,
        crs="EPSG:4326",
        transform=(0.001, 0, 77.0, 0, -0.001, 13.0),
        nodata=0.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="float32",
    )
    # VV-only: 20x20 with water block (left 5 columns DN=50 -> ~ -26 dB) vs land (DN=316 -> -10 dB)
    raw_vv = np.full((20, 20), 316.0, dtype=np.float32)
    raw_vv[:, :5] = 50.0

    raster_vv = ValidatedSarRaster(metadata=meta_vv, data={Sentinel1Polarization.VV: raw_vv})
    res_vv = classify_sar_flood_water(raster_vv)
    assert res_vv.water_pixel_count >= 60
    assert res_vv.valid_pixel_count == 400

    # VH-only: 20x20 with water block (left 5 columns DN=40 -> ~ -28 dB) vs land (DN=158 -> -16 dB)
    meta_vh = SarRasterMetadata(
        width=20,
        height=20,
        crs="EPSG:4326",
        transform=(0.001, 0, 77.0, 0, -0.001, 13.0),
        nodata=0.0,
        polarizations=(Sentinel1Polarization.VH,),
        dtype="float32",
    )
    raw_vh = np.full((20, 20), 158.0, dtype=np.float32)
    raw_vh[:, :5] = 40.0

    raster_vh = ValidatedSarRaster(metadata=meta_vh, data={Sentinel1Polarization.VH: raw_vh})
    res_vh = classify_sar_flood_water(raster_vh)
    assert res_vh.water_pixel_count >= 60
    assert res_vh.valid_pixel_count == 400


def test_calculate_sar_change_detection_mismatched_dimensions() -> None:
    """Verify SarProcessingError when baseline and event shapes do not match."""
    raster1 = create_synthetic_sar_raster(width=20, height=20)
    raster2 = create_synthetic_sar_raster(width=25, height=25)
    with pytest.raises(SarProcessingError, match="mismatch"):
        calculate_sar_change_detection(raster1, raster2)
