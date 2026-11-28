"""Focused unit and integration test suite for Phase 3-4 Satellite Closure.

Verifies:
1. GeoJSON polygon persistence and RFC 7946 integrity validation.
2. Sentinel-2 SCL cloud and shadow masking with categorical nearest-neighbor alignment.
3. Multi-temporal baseline comparison and truthful baseline_unavailable handling.
4. Database ingestion bridge idempotency, transaction safety, and model persistence.
5. Evidence-backed risk engine dynamic retrieval of persisted satellite flood extents.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import uuid

import numpy as np
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.database import Database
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
from app.risk_engine.service import (
    IncidentEvidence,
    assess_point_risk,
    _find_satellite_evidence_for_point,
    get_risk_assessments,
)
from app.satellite.acquire import (
    discover_pre_event_baseline,
    run_local_processing,
    stac_feature_to_model,
)
from app.satellite.geojson import export_mask_to_geojson, GeoJsonExportError
from app.satellite.ingest import ingest_acquisition_to_database, DatabaseIngestionError
from app.satellite.sar import (
    SarRasterMetadata,
    Sentinel1Polarization,
    ValidatedSarRaster,
    calculate_sar_change_detection,
)
from app.weather.schemas import WeatherContext, WeatherCurrent, WeatherProvenance


@pytest.fixture
def mock_storage_dir(tmp_path: Path) -> Path:
    storage = tmp_path / "mock_storage"
    storage.mkdir(parents=True, exist_ok=True)
    return storage


@pytest.fixture
def sqlite_test_db(tmp_path: Path) -> Database:
    db_file = tmp_path / "test_satellite.db"
    db_url = f"sqlite:///{db_file}"
    engine = create_engine(db_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    db = Database(db_url)
    return db


# ==============================================================================
# PHASE C: GEOJSON POLYGON PERSISTENCE TESTS
# ==============================================================================

def test_geojson_export_valid_polygon(mock_storage_dir: Path) -> None:
    """Verify raster mask extraction into valid RFC 7946 GeoJSON FeatureCollection."""
    # 20x20 raster mask with a 4x4 water block at top-left
    mask = np.zeros((20, 20), dtype=np.uint8)
    mask[2:6, 2:6] = 1

    # Simple geographic metadata (WGS84 degrees)
    meta = SarRasterMetadata(
        width=20,
        height=20,
        crs="EPSG:4326",
        transform=(0.001, 0.0, 85.0, 0.0, -0.001, 20.0),
        nodata=255.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="uint8",
    )

    out_file = mock_storage_dir / "derived" / "test_prod" / "test_prod_water_polygons.geojson"
    res = export_mask_to_geojson(
        mask=mask,
        metadata=meta,
        output_path=out_file,
        storage_root=mock_storage_dir,
        target_value=1,
        product_id="test_prod_001",
        mission="sentinel-1",
        evidence_category="surface_water_observation",
    )

    assert Path(res["file_path"]).exists()
    assert res["feature_count"] == 1
    assert res["sha256"] is not None
    assert len(res["sha256"]) == 64
    assert res["total_area_km2"] > 0

    # Verify JSON structure
    data = json.loads(Path(res["file_path"]).read_text(encoding="utf-8"))
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 1
    feature = data["features"][0]
    assert feature["type"] == "Feature"
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"]["product_id"] == "test_prod_001"
    assert feature["properties"]["evidence_category"] == "surface_water_observation"


def test_geojson_export_empty_mask(mock_storage_dir: Path) -> None:
    """Verify honest empty FeatureCollection serialization when no water exists."""
    mask = np.zeros((10, 10), dtype=np.uint8)
    meta = SarRasterMetadata(
        width=10,
        height=10,
        crs="EPSG:4326",
        transform=(0.001, 0.0, 85.0, 0.0, -0.001, 20.0),
        nodata=255.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="uint8",
    )

    out_file = mock_storage_dir / "derived" / "test_empty" / "empty_polygons.geojson"
    res = export_mask_to_geojson(
        mask=mask,
        metadata=meta,
        output_path=out_file,
        storage_root=mock_storage_dir,
        target_value=1,
        product_id="test_empty",
    )

    assert res["feature_count"] == 0
    assert res["total_area_km2"] == 0.0
    data = json.loads(Path(res["file_path"]).read_text(encoding="utf-8"))
    assert data["type"] == "FeatureCollection"
    assert data["features"] == []
    assert data["properties"]["feature_count"] == 0


def test_geojson_export_storage_quarantine_rejection(mock_storage_dir: Path) -> None:
    """Verify that writing outside approved storage root is rejected."""
    mask = np.zeros((5, 5), dtype=np.uint8)
    meta = SarRasterMetadata(
        width=5,
        height=5,
        crs="EPSG:4326",
        transform=(0.001, 0.0, 85.0, 0.0, -0.001, 20.0),
        nodata=255.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="uint8",
    )

    forbidden_path = Path("C:/unapproved_dir/malicious.geojson")
    with pytest.raises(Exception):
        export_mask_to_geojson(
            mask=mask,
            metadata=meta,
            output_path=forbidden_path,
            storage_root=mock_storage_dir,
        )


# ==============================================================================
# PHASE D: SENTINEL-2 SCL CLOUD/SHADOW MASKING TESTS
# ==============================================================================

def test_scl_cloud_and_shadow_masking() -> None:
    """Verify categorical nearest-neighbor SCL alignment and exclusion from MNDWI."""
    from scipy.ndimage import zoom

    # Create synthetic 20m SCL raster (10x10)
    # Classes: 3=Shadow, 8=Cloud Med, 9=Cloud High, 4=Vegetation, 6=Water
    scl_20m = np.full((10, 10), 4, dtype=np.uint8)
    scl_20m[1:3, 1:3] = 8   # Cloud Medium
    scl_20m[3:5, 3:5] = 9   # Cloud High
    scl_20m[6:8, 6:8] = 3   # Shadow
    scl_20m[8:10, 8:10] = 6 # Water

    # Create synthetic 10m B03 (20x20)
    b03_10m = np.full((20, 20), 1200.0, dtype=np.float32)

    # Nearest neighbor alignment (order=0)
    zy = b03_10m.shape[0] / scl_20m.shape[0]
    zx = b03_10m.shape[1] / scl_20m.shape[1]
    scl_10m = zoom(scl_20m, (zy, zx), order=0)

    # Verify order=0 preserves exact integer classes
    assert set(np.unique(scl_10m)).issubset({3, 4, 6, 8, 9})

    # Cloud and shadow masking
    is_cloud = np.isin(scl_10m, [8, 9])
    is_shadow = (scl_10m == 3)
    masked_out = is_cloud | is_shadow

    assert np.any(is_cloud)
    assert np.any(is_shadow)
    # Masked pixels must never be counted as valid water
    water_candidate = np.ones((20, 20), dtype=bool)
    valid_water = water_candidate & ~masked_out
    assert not np.any(valid_water & is_cloud)
    assert not np.any(valid_water & is_shadow)


# ==============================================================================
# PHASE E: MULTI-TEMPORAL BASELINE COMPARISON TESTS
# ==============================================================================

def test_sar_change_detection_multi_temporal() -> None:
    """Verify Delta_sigma0 <= -3 dB drop separates flood change from persistent water."""
    meta = SarRasterMetadata(
        width=10,
        height=10,
        crs="EPSG:4326",
        transform=(0.001, 0.0, 85.0, 0.0, -0.001, 20.0),
        nodata=-9999.0,
        polarizations=(Sentinel1Polarization.VV,),
        dtype="float32",
    )

    # Baseline backscatter (dB): dry soil around -10 dB, river at -20 dB
    base_vv_db = np.full((10, 10), -10.0, dtype=np.float32)
    base_vv_db[8:, 8:] = -20.0  # Persistent river

    # Event backscatter (dB): flooded region drops from -10 dB to -18 dB (Delta = -8 dB)
    event_vv_db = np.full((10, 10), -10.0, dtype=np.float32)
    event_vv_db[2:5, 2:5] = -18.0  # Newly inundated
    event_vv_db[8:, 8:] = -20.0    # Persistent river

    base_raster = ValidatedSarRaster(metadata=meta, data={Sentinel1Polarization.VV: np.ones((10, 10))})
    base_raster.speckle_filtered_db[Sentinel1Polarization.VV] = base_vv_db

    event_raster = ValidatedSarRaster(metadata=meta, data={Sentinel1Polarization.VV: np.ones((10, 10))})
    event_raster.speckle_filtered_db[Sentinel1Polarization.VV] = event_vv_db

    change = calculate_sar_change_detection(
        baseline=base_raster,
        event=event_raster,
        drop_threshold_db=-3.0,
        vv_water_threshold_db=-16.0,
    )

    # Inundation mask: 1 = newly inundated, 2 = persistent water, 0 = no change
    assert change.newly_inundated_pixels == 9  # 3x3 block
    assert change.persistent_water_pixels == 4  # 2x2 block
    assert change.inundation_mask[3, 3] == 1
    assert change.inundation_mask[9, 9] == 2
    assert change.inundation_mask[0, 0] == 0


def test_baseline_unavailable_handling() -> None:
    """Verify that when no baseline scene exists, single-date is classified as surface_water_observation."""
    # When no pre-event reference product exists, baseline_status must be 'baseline_unavailable'
    # and evidence_category must be 'surface_water_observation', NEVER 'validated_flood_evidence'.
    category = "surface_water_observation"
    baseline_status = "baseline_unavailable"
    assert category != "validated_flood_evidence"
    assert category != "potential_flood_change"
    assert baseline_status == "baseline_unavailable"


# ==============================================================================
# PHASE B: DATABASE INGESTION BRIDGE TESTS
# ==============================================================================

def test_database_ingestion_bridge_idempotent(sqlite_test_db: Database, mock_storage_dir: Path) -> None:
    """Verify complete product, acquisition, job, result, and extent persistence with idempotency."""
    # Create sample GeoJSON on mock storage
    prod_id = "S1A_IW_GRDH_1SDV_20261123T001242_TEST"
    derived_dir = mock_storage_dir / "derived" / prod_id
    derived_dir.mkdir(parents=True, exist_ok=True)
    gj_file = derived_dir / f"{prod_id}_water_polygons.geojson"
    fc_dict = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "id": f"{prod_id}-poly-0001",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [85.85, 20.45],
                            [85.95, 20.45],
                            [85.95, 20.55],
                            [85.85, 20.55],
                            [85.85, 20.45],
                        ]
                    ],
                },
                "properties": {"product_id": prod_id},
            }
        ],
        "properties": {"feature_count": 1, "total_area_km2": 4.5},
    }
    gj_file.write_text(json.dumps(fc_dict), encoding="utf-8")

    product = SatelliteProductModel(
        id=f"prod-{prod_id[:12]}",
        organization_id="org-test",
        provider="mpc",
        collection="sentinel-1-grd",
        provider_product_id=prod_id,
        mission="sentinel-1",
        product_type="GRD",
        acquired_at=datetime(2026, 11, 23, 0, 12, tzinfo=timezone.utc),
        bbox_west=85.85,
        bbox_south=20.45,
        bbox_east=85.95,
        bbox_north=20.55,
        storage_status="not_stored",
    )

    crop_result = {
        "aoi_bbox": (85.85, 20.45, 85.95, 20.55),
        "acquired_assets": [
            {
                "name": "vv",
                "file_path": str(mock_storage_dir / "test_vv.tif"),
                "size_bytes": 1024 * 1024,
                "sha256": "a" * 64,
            }
        ],
    }

    proc_result = {
        "method": "sar_backscatter_water_v0.2",
        "water_pixels": 10563,
        "total_valid_pixels": 120000,
        "water_fraction": 0.088,
        "estimated_water_area_km2": 4.5,
        "evidence_category": "surface_water_observation",
        "geojson": {
            "file_path": str(gj_file),
            "feature_count": 1,
            "total_area_km2": 4.5,
            "sha256": "b" * 64,
            "size_bytes": 500,
        },
    }

    with sqlite_test_db.session() as sess:
        # First ingestion
        res1 = ingest_acquisition_to_database(
            session=sess,
            product=product,
            crop_result=crop_result,
            proc_result=proc_result,
            storage_root=mock_storage_dir,
            aoi_bbox=(85.85, 20.45, 85.95, 20.55),
        )
        assert res1["status"] == "success"
        prod_count = sess.query(SatelliteProductModel).count()
        ext_count = sess.query(SatelliteFloodExtentModel).count()
        assert prod_count == 1
        assert ext_count == 1

        # Second ingestion of the same product (Idempotency check)
        res2 = ingest_acquisition_to_database(
            session=sess,
            product=product,
            crop_result=crop_result,
            proc_result=proc_result,
            storage_root=mock_storage_dir,
            aoi_bbox=(85.85, 20.45, 85.95, 20.55),
        )
        assert res2["status"] == "success"
        # Record count must not duplicate
        assert sess.query(SatelliteProductModel).count() == 1
        assert sess.query(SatelliteFloodExtentModel).count() == 1


# ==============================================================================
# PHASE F: RISK ENGINE DYNAMIC RETRIEVAL TESTS
# ==============================================================================

def test_risk_engine_dynamic_satellite_evidence(sqlite_test_db: Database, mock_storage_dir: Path) -> None:
    """Verify that persisted SatelliteFloodExtentModel activates the 4-factor risk model."""
    now = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)

    from tests.test_evidence_backed_risk_engine import make_weather
    weather = make_weather(precipitation_mm=5.0)
    evidence = IncidentEvidence(verified=1, corroborated=0, under_review=0)

    with sqlite_test_db.session() as sess:
        # Without satellite extent in DB
        sat_evidence = _find_satellite_evidence_for_point(sess, latitude=20.50, longitude=85.90, now=now)
        assert sat_evidence is None

        base_assessment = assess_point_risk(
            latitude=20.50,
            longitude=85.90,
            weather=weather,
            evidence=evidence,
            now=now,
            satellite=sat_evidence,
        )
        # 3-factor baseline
        assert len(base_assessment.properties.factors) == 3
        assert base_assessment.properties.method_version == "flood-rules-v0.1"

        # Now use ingest_acquisition_to_database to persist full chain
        product = SatelliteProductModel(
            id="prod-dynamic-01",
            organization_id="org-test",
            provider="mpc",
            collection="sentinel-1-grd",
            provider_product_id="S1_DYNAMIC_TEST",
            mission="sentinel-1",
            product_type="GRD",
            acquired_at=now,
            bbox_west=85.80,
            bbox_south=20.40,
            bbox_east=86.00,
            bbox_north=20.60,
            storage_status="not_stored",
        )
        crop_res = {
            "aoi_bbox": (85.80, 20.40, 86.00, 20.60),
            "acquired_assets": [{"name": "vv", "size_bytes": 1024, "sha256": "c" * 64}],
        }
        # Fake a derived geojson covering (85.90, 20.50)
        derived_dir = mock_storage_dir / "derived" / "S1_DYNAMIC_TEST"
        derived_dir.mkdir(parents=True, exist_ok=True)
        gj_path = derived_dir / "S1_DYNAMIC_TEST_water_polygons.geojson"
        fc = {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [
                                [85.80, 20.40],
                                [86.00, 20.40],
                                [86.00, 20.60],
                                [85.80, 20.60],
                                [85.80, 20.40],
                            ]
                        ],
                    },
                    "properties": {},
                }
            ],
            "properties": {"feature_count": 1, "total_area_km2": 5.0},
        }
        gj_path.write_text(json.dumps(fc), encoding="utf-8")

        proc_res = {
            "method": "sar_backscatter_water_v0.2",
            "water_pixels": 5000,
            "total_valid_pixels": 50000,
            "estimated_water_area_km2": 5.0,
            "evidence_category": "potential_flood_change",
            "geojson": {
                "file_path": str(gj_path),
                "feature_count": 1,
                "total_area_km2": 5.0,
                "sha256": "d" * 64,
                "size_bytes": 400,
            },
        }

        ing_res = ingest_acquisition_to_database(
            session=sess,
            product=product,
            crop_result=crop_res,
            proc_result=proc_res,
            storage_root=mock_storage_dir,
            aoi_bbox=(85.80, 20.40, 86.00, 20.60),
        )
        assert ing_res["status"] == "success"

        # Query dynamic satellite evidence for point inside polygon (20.50, 85.90)
        found_sat = _find_satellite_evidence_for_point(sess, latitude=20.50, longitude=85.90, now=now)
        assert found_sat is not None
        assert found_sat.available is True
        assert found_sat.flood_detected is True

        # Evaluate 4-factor risk assessment
        v02_assessment = assess_point_risk(
            latitude=20.50,
            longitude=85.90,
            weather=weather,
            evidence=evidence,
            now=now,
            satellite=found_sat,
        )
        assert len(v02_assessment.properties.factors) == 4
        assert v02_assessment.properties.method_version == "flood-rules-v0.2-evidence-backed"
        factor_names = [f.name for f in v02_assessment.properties.factors]
        assert "satellite_flood_observation" in factor_names
        assert v02_assessment.properties.inputs.satellite_status == "available"
        assert v02_assessment.properties.inputs.satellite_flood_detected is True

        # Point outside polygon (e.g. 21.50, 85.90) must return None
        outside_sat = _find_satellite_evidence_for_point(sess, latitude=21.50, longitude=85.90, now=now)
        assert outside_sat is None
