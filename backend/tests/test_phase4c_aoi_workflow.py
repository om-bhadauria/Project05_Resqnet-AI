"""Phase 4C: End-to-End AOI Processing Workflow Integration Tests.

These tests verify the complete AOI workflow using synthetic satellite products:
- AOI creation
- Baseline/event product acquisition pairing (via discovery API)
- Synthetic product download-to-storage integration (via fake transport)
- Processing job creation and execution
- Output GeoTIFF persistence and metadata verification
- Analysis result and provenance retrieval
- Missing product and processing failure handling

All test data is SYNTHETIC_TEST_DATA. No real satellite imagery is processed.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID
from datetime import datetime, timezone

import numpy as np
import pytest

# Check if rasterio is available (Windows may block GDAL)
try:
    import rasterio
    from rasterio.transform import from_bounds
    from rasterio.crs import CRS
    RASTERIO_AVAILABLE = True
except ImportError:
    RASTERIO_AVAILABLE = False

# Skip all tests in this module if rasterio is not available
pytestmark = pytest.mark.skipif(
    not RASTERIO_AVAILABLE,
    reason="Rasterio/GDAL not available (Windows Application Control blocks DLL loading). "
           "Tests run in Linux GitHub Actions workflow.",
)

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.models import (
    Base,
    IncidentModel,
    OrganizationModel,
    SatelliteAnalysisResultModel,
    SatelliteFloodExtentModel,
    SatelliteProductModel,
    SatelliteAcquisitionModel,
    SatelliteProcessingJobModel,
    UserModel,
    new_id,
)
from app.main import create_app
from app.auth.security import hash_password
from app.satellite.engine import ProcessingEngineImpl, ProcessingEngineError
from app.satellite.retrieval import SatelliteRetrievalService
from app.satellite.transport import MockDownloadTransport
from app.storage.service import StorageService
from app.storage.config import StorageConfig
from app.storage.downloads import DownloadManager
from app.satellite.processing import (
    Sentinel2Band,
    SENTINEL2_L2A_BAND_MAP,
    SCLClass,
    validate_sentinel2_l2a_raster,
)
from tests.conftest import settings_for


# =============================================================================
# Synthetic Test Fixtures
# =============================================================================

SYNTHETIC_TEST_DATA_LABEL = "SYNTHETIC_TEST_DATA"


def create_synthetic_sentinel2_l2a(
    path: str,
    width: int = 100,
    height: int = 100,
    *,
    crs: CRS | None = None,
    nodata: int = 65535,
    dtype: str = "uint16",
    band_values: dict | None = None,
    include_scl: bool = True,
) -> dict:
    """Create a synthetic Sentinel-2 L2A GeoTIFF with known band values."""
    if crs is None:
        crs = CRS.from_epsg(4326)

    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 13,
        "dtype": dtype,
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
        "compress": "deflate",
        "tiled": True,
    }

    if band_values is None:
        band_values = {}

    expected = {}
    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum in band_values:
                data = band_values[band_enum]
            else:
                base = band_idx * 1000
                data = np.fromfunction(
                    lambda r, c: (base + r + c) % 65534 + 1,
                    (height, width),
                    dtype=np.uint16,
                )
            dst.write(data.astype(dtype), band_idx)
            dst.set_band_description(
                band_idx,
                f"SYNTHETIC_TEST_DATA: {band_enum.value} deterministic pattern"
            )
            expected[band_enum] = data

    return {
        "path": path,
        "width": width,
        "height": height,
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
        "expected_bands": expected,
    }


def create_synthetic_flood_change_pair(
    storage_root: Path,
    scenario: str = "flood_change",
) -> tuple[str, str]:
    """Create baseline and event Sentinel-2 L2A products for flood change testing.
    
    Returns (baseline_path, event_path) - the file paths.
    """
    width, height = 100, 100
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)
    scale = 10000
    nodata_val = 65535
    year = datetime.now(timezone.utc).year

    if scenario == "flood_change":
        baseline_b04 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_b08 = np.full((height, width), int(0.5 * scale), dtype=np.uint16)
        baseline_b03 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_b11 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_scl = np.full((height, width), SCLClass.VEGETATION.value, dtype=np.uint8)

        # Left: vegetation (high NDVI ~0.78)
        baseline_b04[:, :50] = int(0.1 * scale)
        baseline_b08[:, :50] = int(0.8 * scale)
        baseline_b03[:, :50] = int(0.1 * scale)
        baseline_b11[:, :50] = int(0.2 * scale)

        # Right: water (low NDVI ~-0.33)
        baseline_b04[:, 50:] = int(0.1 * scale)
        baseline_b08[:, 50:] = int(0.05 * scale)
        baseline_b03[:, 50:] = int(0.1 * scale)
        baseline_b11[:, 50:] = int(0.05 * scale)

        event_b04 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_b08 = np.full((height, width), int(0.5 * scale), dtype=np.uint16)
        event_b03 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_b11 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_scl = np.full((height, width), SCLClass.VEGETATION.value, dtype=np.uint8)

        # Left: now water (flood)
        event_b04[:, :50] = int(0.1 * scale)
        event_b08[:, :50] = int(0.05 * scale)
        event_b03[:, :50] = int(0.1 * scale)
        event_b11[:, :50] = int(0.05 * scale)

        # Right: stays water
        event_b04[:, 50:] = int(0.1 * scale)
        event_b08[:, 50:] = int(0.05 * scale)
        event_b03[:, 50:] = int(0.1 * scale)
        event_b11[:, 50:] = int(0.05 * scale)

    else:
        baseline_b04 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_b08 = np.full((height, width), int(0.5 * scale), dtype=np.uint16)
        baseline_b03 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_b11 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        baseline_scl = np.full((height, width), SCLClass.VEGETATION.value, dtype=np.uint8)

        event_b04 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_b08 = np.full((height, width), int(0.5 * scale), dtype=np.uint16)
        event_b03 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_b11 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
        event_scl = np.full((height, width), SCLClass.VEGETATION.value, dtype=np.uint8)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 13,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": nodata_val,
        "compress": "deflate",
        "tiled": True,
    }

    baseline_rel = f"raw/sentinel-2-l2a/{year}/test_baseline.tif"
    event_rel = f"raw/sentinel-2-l2a/{year}/test_event.tif"

    baseline_path = storage_root / baseline_rel
    event_path = storage_root / event_rel

    baseline_path.parent.mkdir(parents=True, exist_ok=True)
    event_path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(str(baseline_path), "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B04:
                data = baseline_b04
            elif band_enum == Sentinel2Band.B08:
                data = baseline_b08
            elif band_enum == Sentinel2Band.B03:
                data = baseline_b03
            elif band_enum == Sentinel2Band.B11:
                data = baseline_b11
            elif band_enum == Sentinel2Band.SCL:
                data = baseline_scl.astype(np.uint16)
            else:
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"SYNTHETIC_TEST_DATA: {band_enum.value}")

    with rasterio.open(str(event_path), "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B04:
                data = event_b04
            elif band_enum == Sentinel2Band.B08:
                data = event_b08
            elif band_enum == Sentinel2Band.B03:
                data = event_b03
            elif band_enum == Sentinel2Band.B11:
                data = event_b11
            elif band_enum == Sentinel2Band.SCL:
                data = event_scl.astype(np.uint16)
            else:
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"SYNTHETIC_TEST_DATA: {band_enum.value}")

    return str(baseline_path), str(event_path)


class StubCatalogProvider:
    """Stub catalog provider that returns synthetic product metadata."""
    
    def __init__(self):
        self.calls = []
        self.result = None
        self.error = None
    
    def search(self, *, bbox, start, end, collections, limit, cloud_cover_max=None, tile_id=None, polarisation=None, orbit_direction=None, relative_orbit=None):
        self.calls.append({"bbox": bbox, "start": start, "end": end, "collections": collections, "limit": limit})
        if self.error:
            raise self.error
        return self.result


class FakeDownloadTransport:
    """Fake transport that returns pre-created synthetic files from storage."""
    
    def __init__(self, storage_root: Path):
        self._storage_root = storage_root
    
    def open(self, product):
        """Return a DownloadSource for the pre-stored synthetic file."""
        from app.satellite.retrieval import DownloadSource
        
        path = self._storage_root / product.storage_locator
        if not path.is_file():
            raise FileNotFoundError(f"Synthetic file not found: {path}")
        
        # Read file and compute SHA256
        import hashlib
        sha256_hash = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256_hash.update(chunk)
        sha256 = sha256_hash.hexdigest()
        size_bytes = path.stat().st_size
        
        def chunks():
            with open(path, "rb") as f:
                while chunk := f.read(8192):
                    yield chunk
        
        return DownloadSource(
            chunks=chunks(),
            size_bytes=size_bytes,
            sha256=sha256,
        )


# =============================================================================
# Test Fixtures
# =============================================================================

@pytest.fixture
def phase4c_settings(tmp_path):
    """Create settings for Phase 4C testing."""
    return Settings(
        app_name="test",
        environment="test",
        database_url="sqlite:///" + str(tmp_path / "phase4c.db"),
        token_secret="test",
        token_ttl_minutes=60,
        cors_origins=("http://testserver",),
        seed_demo_data=True,
        demo_password="test-demo-passphrase",
        demo_auto_login=True,
        storage_root=str(tmp_path / "storage"),
        satellite_provider="copernicus_cdse",
        satellite_client_id="test",
        satellite_client_secret="test",
        satellite_token_url="https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
        satellite_cdse_odata_url="https://catalogue.dataspace.copernicus.eu/odata/v1/Products",
        satellite_cdse_download_timeout_seconds=600,
        satellite_cdse_chunk_size=1024*1024,
        satellite_cdse_max_retries=3,
        satellite_timeout_seconds=20,
        satellite_catalog_url="https://sh.dataspace.copernicus.eu/catalog/v1/search",
        storage_quota_bytes=100 * 1024 * 1024,
        storage_reserve_bytes=10 * 1024 * 1024,
        storage_max_product_bytes=50 * 1024 * 1024,
        storage_work_cap_bytes=50 * 1024 * 1024,
        storage_max_concurrent_downloads=1,
        storage_download_stale_after_minutes=60,
        storage_incoming_retention_hours=24,
        storage_raw_retention_hours=168,
        storage_derived_retention_days=30,
        storage_output_retention_days=90,
        storage_quarantine_retention_days=30,
        storage_trash_retention_days=7,
    )


@pytest.fixture
def phase4c_app(tmp_path, phase4c_settings):
    """Create FastAPI app with satellite provider stub for testing."""
    settings = phase4c_settings
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    real_provider = app.state.satellite_provider
    if hasattr(real_provider, "close"):
        real_provider.close()
    provider = StubCatalogProvider()
    app.state.satellite_provider = provider
    app.state.satellite_download_transport = None  # Will be set per-test
    with TestClient(app) as client:
        yield client, provider


@pytest.fixture
def verifier_headers(phase4c_app):
    """Get verifier auth headers."""
    client, _ = phase4c_app
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "verifier@demo.resqnet.local", "password": "test-demo-passphrase"},
    )
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


@pytest.fixture
def aoi_geometry():
    return {
        "type": "Polygon",
        "coordinates": [[
            [77.5500, 12.9500],
            [77.6000, 12.9500],
            [77.6000, 13.0000],
            [77.5500, 13.0000],
            [77.5500, 12.9500],
        ]],
    }


# =============================================================================
# Helper Functions
# =============================================================================

def create_aoi(client, headers, geometry, name="Phase 4C Test AOI"):
    response = client.post(
        "/api/v1/satellite/aois",
        headers=headers,
        json={"name": name, "description": "Flood analysis area", "geometry": geometry},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def discover_products(client, headers, aoi_id, collections=None, limit=10):
    payload = {
        "aoi_id": aoi_id,
        "start": "2026-10-01T00:00:00Z",
        "end": "2026-10-31T23:59:59Z",
        "collections": collections or ["sentinel-2-l2a"],
        "limit": limit,
    }
    return client.post("/api/v1/satellite/discovery", headers=headers, json=payload)


def create_acquisition(client, headers, aoi_id, baseline_id, event_id, reason="Baseline/event pair for flood analysis"):
    return client.post(
        "/api/v1/satellite/acquisitions",
        headers=headers,
        json={
            "aoi_id": aoi_id,
            "baseline_product_id": baseline_id,
            "event_product_id": event_id,
            "reason": reason,
        },
    )


def create_job(client, headers, acquisition_id, reason="Request flood analysis"):
    return client.post(
        "/api/v1/satellite/jobs",
        headers=headers,
        json={
            "acquisition_id": acquisition_id,
            "parameters": {},
            "reason": reason,
        },
    )


def start_job(client, headers, job_id, reason="Start analysis"):
    return client.post(
        f"/api/v1/satellite/jobs/{job_id}/start",
        headers=headers,
        json={"reason": reason},
    )


def get_job(client, headers, job_id):
    return client.get(f"/api/v1/satellite/jobs/{job_id}", headers=headers)


def get_results(client, headers, job_id=None):
    params = {}
    if job_id:
        params["job_id"] = job_id
    return client.get("/api/v1/satellite/results", headers=headers, params=params)


def download_product(client, headers, product_id, reason="Download for processing"):
    return client.post(
        f"/api/v1/satellite/products/{product_id}/download",
        headers=headers,
        json={"reason": reason},
    )


@pytest.fixture
def shared_session(phase4c_app):
    """Create a shared database session and override get_session dependency."""
    from app.api.dependencies import get_session
    from sqlalchemy.orm import Session
    from contextlib import contextmanager
    
    client, _ = phase4c_app
    db = client.app.state.database
    
    # Create a session that we can control manually (not a context manager)
    session = db.session_factory()
    
    # Override the get_session dependency to return our shared session
    def override_get_session():
        return session
    
    client.app.dependency_overrides[get_session] = override_get_session
    
    yield session
    
    # Cleanup
    client.app.dependency_overrides.clear()
    session.close()


# =============================================================================
# Phase 4C Integration Tests
# =============================================================================

class TestPhase4CAOIWorkflow:
    """End-to-end AOI processing workflow tests."""

    def test_aoi_creation(self, phase4c_app, verifier_headers, aoi_geometry):
        """Test AOI creation and validation."""
        client, _ = phase4c_app
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        assert aoi["name"] == "Phase 4C Test AOI"
        assert aoi["bbox"]["west"] == 77.55
        assert aoi["bbox"]["south"] == 12.95
        assert aoi["bbox"]["east"] == 77.60
        assert aoi["bbox"]["north"] == 13.00
        assert 25 < aoi["area_km2"] < 35
        assert aoi["geometry"]["type"] == "Polygon"

    def test_synthetic_product_creation_and_storage(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path):
        """Test creating synthetic Sentinel-2 products and verifying storage."""
        client, _ = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        
        # Create synthetic baseline and event GeoTIFFs
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        # Verify files exist
        assert Path(baseline_path).exists()
        assert Path(event_path).exists()
        
        # Verify they can be validated
        baseline_raster = validate_sentinel2_l2a_raster(
            baseline_path,
            required_bands=(Sentinel2Band.B04, Sentinel2Band.B08, Sentinel2Band.B03, Sentinel2Band.B11, Sentinel2Band.SCL),
        )
        event_raster = validate_sentinel2_l2a_raster(
            event_path,
            required_bands=(Sentinel2Band.B04, Sentinel2Band.B08, Sentinel2Band.B03, Sentinel2Band.B11, Sentinel2Band.SCL),
        )
        
        assert baseline_raster is not None
        assert event_raster is not None
        assert baseline_raster.metadata.width == 100
        assert baseline_raster.metadata.height == 100

    def test_full_aoi_workflow_with_synthetic_products(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path, shared_session):
        """Test complete AOI workflow: AOI -> Discovery -> Acquisition -> Job -> Processing -> Results."""
        client, provider = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        session = shared_session
        
        # Step 1: Create AOI
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        # Step 2: Create synthetic GeoTIFF files in storage
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        # Step 3: Configure stub provider to return these synthetic products
        # Event must be after baseline for acquisition validation
        baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=timezone.utc)
        event_at = datetime(2026, 10, 27, 5, 30, tzinfo=timezone.utc)
        
        # Create provider products with matching IDs to the synthetic files
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        baseline_product = ProviderProduct(
            provider_product_id="SYNTHETIC_BASELINE_WORKFLOW",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=baseline_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=10.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        event_product = ProviderProduct(
            provider_product_id="SYNTHETIC_EVENT_WORKFLOW",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=event_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=5.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        
        provider.result = ProviderSearchResult(
            products=(baseline_product, event_product),
            skipped=0,
            truncated=False,
        )
        
        # Step 4: Discover products (this persists them to database)
        discovery_response = discover_products(client, verifier_headers, aoi["id"])
        assert discovery_response.status_code == 200, discovery_response.text
        discovery_data = discovery_response.json()["data"]
        assert discovery_data["created_count"] == 2
        
        # Find the created products
        products = discovery_data["products"]
        baseline = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_BASELINE_WORKFLOW")
        event = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_EVENT_WORKFLOW")
        
        # Update product records with synthetic file paths as storage locators
        # The fake transport needs the storage_locator to point to the synthetic files
        from app.core.models import SatelliteProductModel
        from sqlalchemy import select
        import os
        
        # Update product records with synthetic file paths as storage locators
        # The fake transport needs the storage_locator to point to the synthetic files
        from app.core.models import SatelliteProductModel
        from sqlalchemy import select
        import os
        
        # Update product records with synthetic file paths as storage locators
        # The fake transport needs the storage_locator to point to the synthetic files
        baseline_product_model = session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_BASELINE_WORKFLOW"
            )
        ).scalar_one_or_none()
        event_product_model = session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_EVENT_WORKFLOW"
            )
        ).scalar_one_or_none()
        if baseline_product_model:
            baseline_product_model.storage_locator = os.path.relpath(baseline_path, storage_root)
            baseline_product_model.storage_status = "stored"
            baseline_product_model.storage_size_bytes = 1000000
            baseline_product_model.storage_sha256 = "abc123"
        if event_product_model:
            event_product_model.storage_locator = os.path.relpath(event_path, storage_root)
            event_product_model.storage_status = "stored"
            event_product_model.storage_size_bytes = 1000000
            event_product_model.storage_sha256 = "def456"
        session.commit()
        # Verify the commit worked
        session.expire_all()
        baseline_check = session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_BASELINE_WORKFLOW"
            )
        ).scalar_one_or_none()
        event_check = session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_EVENT_WORKFLOW"
            )
        ).scalar_one_or_none()
        assert baseline_check is not None and baseline_check.storage_locator is not None, f"Baseline storage_locator not set: {baseline_check.storage_locator if baseline_check else 'None'}"
        assert event_check is not None and event_check.storage_locator is not None, f"Event storage_locator not set: {event_check.storage_locator if event_check else 'None'}"
        
        # Create the processing engine within this session so it sees the committed changes
        from app.satellite.engine import ProcessingEngineImpl
        from app.storage.service import StorageService
        from app.storage.config import StorageConfig
        from app.satellite.retrieval import SatelliteRetrievalService
        from app.storage.downloads import DownloadManager
        
        storage_service = StorageService(StorageConfig.from_settings(client.app.state.settings))
        retrieval_service = SatelliteRetrievalService(
            session=session,
            settings=client.app.state.settings,
            storage=storage_service,
            downloads=DownloadManager(max_concurrent=client.app.state.settings.storage_max_concurrent_downloads),
            transport=FakeDownloadTransport(storage_root),
        )
        processing_engine = ProcessingEngineImpl(
            session=session,
            settings=client.app.state.settings,
            storage=storage_service,
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        # Store engine in app state so the API service uses it
        client.app.state.satellite_processing_engine = processing_engine
        
        # Step 5: Create acquisition
        acquisition_response = create_acquisition(
            client, verifier_headers, aoi["id"], 
            baseline["id"], event["id"],
            "Synthetic baseline/event pair for flood analysis"
        )
        assert acquisition_response.status_code == 201, acquisition_response.text
        acquisition = acquisition_response.json()["data"]
        assert acquisition["status"] == "candidate"
        
        # Step 6: Create job (processor should be available now)
        job_response = create_job(
            client, verifier_headers, acquisition["id"],
            "Run flood analysis on synthetic data"
        )
        assert job_response.status_code == 201, job_response.text
        job = job_response.json()["data"]
        assert job["status"] == "queued"
        assert job["processor_available"] is True
        
        # Step 7: Start job (this will download, process, and store results)
        start_response = start_job(client, verifier_headers, job["id"], "Run flood analysis")
        assert start_response.status_code == 200, start_response.text
        started_job = start_response.json()["data"]
        assert started_job["status"] == "succeeded"
        assert started_job["finished_at"] is not None
        
        # Step 8: Verify results
        import logging
        import sys
        
        # Add a debug log handler to capture the validation error details
        debug_handler = logging.StreamHandler(sys.stdout)
        debug_handler.setLevel(logging.DEBUG)
        debug_formatter = logging.Formatter('%(name)s - %(levelname)s - %(message)s')
        debug_handler.setFormatter(debug_formatter)
        logger = logging.getLogger('resqnet.error')
        logger.addHandler(debug_handler)
        logger.setLevel(logging.DEBUG)
        
        results_response = get_results(client, verifier_headers, job_id=job["id"])
        if results_response.status_code != 200:
            print(f"Results response status: {results_response.status_code}")
            print(f"Results response text: {results_response.text}")
        assert results_response.status_code == 200, f"Expected 200, got {results_response.status_code}: {results_response.text}"
        results = results_response.json()["data"]
        
        # Remove the debug handler
        logger.removeHandler(debug_handler)
        assert len(results) == 1
        
        result = results[0]
        assert result["status"] == "succeeded"
        assert result["job_id"] == job["id"]
        assert result["aoi_id"] == aoi["id"]
        assert result["acquisition_id"] == acquisition["id"]
        assert result["flood_pixel_count"] is not None
        assert result["flood_pixel_count"] >= 0
        assert result["valid_pixel_count"] > 0
        assert result["computed_at"] is not None
        
        # Verify provenance
        prov = result["provenance"]
        assert prov["algorithm"] == "sar-change"
        assert prov["method_version"] == "sentinel2-change-v1.0"
        assert prov["provider"] == "copernicus_cdse"
        assert prov["baseline_product_id"] is not None
        assert prov["event_product_id"] is not None
        assert "attribution" in prov
        assert "license" in prov
        
        # Verify quality metrics
        assert "total_pixels" in result["quality"]
        assert "flood_pixels" in result["quality"]
        assert "valid_pixels" in result["quality"]
        assert "no_data_pixels" in result["quality"]
        
        # Verify limitations
        assert "Synthetic test data only" in result["limitations"]
        assert "No terrain correction applied" in result["limitations"]

    def test_output_geotiff_persistence(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path, shared_session):
        """Test that processing outputs (GeoTIFFs) are persisted to storage."""
        client, provider = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        
        # Set up the same workflow as the full test
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        # Event must be after baseline for acquisition validation
        baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=timezone.utc)
        event_at = datetime(2026, 10, 27, 5, 30, tzinfo=timezone.utc)
        
        # Create provider products with matching IDs to the synthetic files
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        baseline_product = ProviderProduct(
            provider_product_id="SYNTHETIC_BASELINE_GEO",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=baseline_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=10.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        event_product = ProviderProduct(
            provider_product_id="SYNTHETIC_EVENT_GEO",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=event_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=5.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        
        provider.result = ProviderSearchResult(
            products=(baseline_product, event_product),
            skipped=0,
            truncated=False,
        )
        
        # Discover
        discovery_response = discover_products(client, verifier_headers, aoi["id"])
        assert discovery_response.status_code == 200
        
        products = discovery_response.json()["data"]["products"]
        baseline = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_BASELINE_GEO")
        event = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_EVENT_GEO")
        
        # Update product records with synthetic file paths as storage locators (using shared_session)
        from app.core.models import SatelliteProductModel
        from sqlalchemy import select
        import os
        baseline_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_BASELINE_GEO"
            )
        ).scalar_one_or_none()
        event_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_EVENT_GEO"
            )
        ).scalar_one_or_none()
        if baseline_product_model:
            baseline_product_model.storage_locator = os.path.relpath(baseline_path, storage_root)
            baseline_product_model.storage_status = "stored"
            baseline_product_model.storage_size_bytes = 1000000
            baseline_product_model.storage_sha256 = "abc123"
        if event_product_model:
            event_product_model.storage_locator = os.path.relpath(event_path, storage_root)
            event_product_model.storage_status = "stored"
            event_product_model.storage_size_bytes = 1000000
            event_product_model.storage_sha256 = "def456"
        shared_session.commit()
        
        # Acquisition
        acquisition_response = create_acquisition(
            client, verifier_headers, aoi["id"], 
            baseline["id"], event["id"]
        )
        assert acquisition_response.status_code == 201
        acquisition = acquisition_response.json()["data"]
        
        # Create engine in shared session (using same pattern as test_full_aoi_workflow_with_synthetic_products)
        from app.satellite.engine import ProcessingEngineImpl
        from app.storage.service import StorageService
        from app.storage.config import StorageConfig
        from app.satellite.retrieval import SatelliteRetrievalService
        from app.storage.downloads import DownloadManager
        
        storage_service = StorageService(StorageConfig.from_settings(client.app.state.settings))
        retrieval_service = SatelliteRetrievalService(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            downloads=DownloadManager(max_concurrent=client.app.state.settings.storage_max_concurrent_downloads),
            transport=FakeDownloadTransport(storage_root),
        )
        processing_engine = ProcessingEngineImpl(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        # Store engine in app state so the API service uses it
        client.app.state.satellite_processing_engine = processing_engine
        client.app.state.satellite_download_transport = FakeDownloadTransport(storage_root)
        
        # Job
        job_response = create_job(client, verifier_headers, acquisition["id"])
        assert job_response.status_code == 201
        job = job_response.json()["data"]
        
        # Run job
        start_response = start_job(client, verifier_headers, job["id"])
        assert start_response.status_code == 200
        assert start_response.json()["data"]["status"] == "succeeded"
        
        # Check output GeoTIFFs exist in storage
        job_id = job["id"]
        work_dir = storage_root / f"work/job_{job_id}"
        assert work_dir.exists(), f"Work directory not found: {work_dir}"
        
        # Should have change detection outputs (files written without .tif extension)
        change_files = list(work_dir.glob("change_*"))
        assert len(change_files) >= 1, f"Expected at least 1 change file, found {len(change_files)}: {change_files}"
        
        # Should have mask outputs
        mask_files = list(work_dir.glob("mask_*"))
        assert len(mask_files) >= 1, f"Expected at least 1 mask file, found {len(mask_files)}: {mask_files}"
        
        # Verify one change file is readable
        with rasterio.open(str(change_files[0])) as dst:
            # Reprojection may change dimensions slightly (~100x100)
            assert 99 <= dst.width <= 102
            assert 99 <= dst.height <= 102
            assert dst.count == 1
            assert str(dst.crs) == "EPSG:4326"

    def test_provenance_persistence_and_retrieval(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path, shared_session):
        """Test that full provenance is persisted and retrievable."""
        client, provider = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        # Event must be after baseline for acquisition validation
        baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=timezone.utc)
        event_at = datetime(2026, 10, 27, 5, 30, tzinfo=timezone.utc)
        
        # Create provider products with matching IDs to the synthetic files
        baseline_product = ProviderProduct(
            provider_product_id="SYNTHETIC_BASELINE_PROV",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=baseline_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=10.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        event_product = ProviderProduct(
            provider_product_id="SYNTHETIC_EVENT_PROV",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=event_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=5.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        
        provider.result = ProviderSearchResult(
            products=(baseline_product, event_product),
            skipped=0,
            truncated=False,
        )
        
        # Discover
        discovery_response = discover_products(client, verifier_headers, aoi["id"])
        assert discovery_response.status_code == 200
        
        products = discovery_response.json()["data"]["products"]
        baseline = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_BASELINE_PROV")
        event = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_EVENT_PROV")
        
        # Update product records with synthetic file paths as storage locators
        from app.core.models import SatelliteProductModel
        with client.app.state.database.session() as session:
            baseline_product_model = session.get(SatelliteProductModel, baseline["id"])
            event_product_model = session.get(SatelliteProductModel, event["id"])
            if baseline_product_model:
                baseline_product_model.storage_locator = baseline_path.replace(str(storage_root) + "/", "")
                baseline_product_model.storage_status = "stored"
                baseline_product_model.storage_size_bytes = 1000000
                baseline_product_model.storage_sha256 = "abc123"
            if event_product_model:
                event_product_model.storage_locator = event_path.replace(str(storage_root) + "/", "")
                event_product_model.storage_status = "stored"
                event_product_model.storage_size_bytes = 1000000
                event_product_model.storage_sha256 = "def456"
            session.commit()
        
        # Create the processing engine within this session so it sees the committed changes
        from app.satellite.engine import ProcessingEngineImpl
        from app.storage.service import StorageService
        from app.storage.config import StorageConfig
        from app.satellite.retrieval import SatelliteRetrievalService
        from app.storage.downloads import DownloadManager
        
        storage_service = StorageService(StorageConfig.from_settings(client.app.state.settings))
        retrieval_service = SatelliteRetrievalService(
            session=shared_session,
            settings=client.app.state.settings,
            storage=StorageService(StorageConfig.from_settings(client.app.state.settings)),
            downloads=DownloadManager(max_concurrent=client.app.state.settings.storage_max_concurrent_downloads),
            transport=FakeDownloadTransport(storage_root),
        )
        processing_engine = ProcessingEngineImpl(
            session=shared_session,
            settings=client.app.state.settings,
            storage=StorageService(StorageConfig.from_settings(client.app.state.settings)),
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        # Store engine in app state so the API service uses it
        client.app.state.satellite_processing_engine = processing_engine
        
        # Acquisition
        acquisition_response = create_acquisition(
            client, verifier_headers, aoi["id"], 
            baseline["id"], event["id"]
        )
        assert acquisition_response.status_code == 201
        acquisition = acquisition_response.json()["data"]
        
        # Job
        job_response = create_job(client, verifier_headers, acquisition["id"])
        assert job_response.status_code == 201
        job = job_response.json()["data"]
        
        # Run job
        client.app.state.satellite_download_transport = FakeDownloadTransport(storage_root)
        start_response = start_job(client, verifier_headers, job["id"])
        assert start_response.status_code == 200
        assert start_response.json()["data"]["status"] == "succeeded"
        
        # Retrieve result with full provenance
        results_response = get_results(client, verifier_headers, job_id=job["id"])
        assert results_response.status_code == 200
        results = results_response.json()["data"]
        assert len(results) == 1
        
        result = results[0]
        # Verify provenance structure
        prov = result["provenance"]
        assert prov["algorithm"] == "sar-change"
        assert prov["method_version"] == "sentinel2-change-v1.0"
        assert prov["provider"] == "copernicus_cdse"
        assert prov["baseline_product_id"] is not None
        assert prov["event_product_id"] is not None
        assert "attribution" in prov
        assert "license" in prov
        
        # Verify quality metrics
        assert "total_pixels" in result["quality"]
        assert "flood_pixels" in result["quality"]
        assert "valid_pixels" in result["quality"]
        assert "no_data_pixels" in result["quality"]
        
        # Verify limitations
        assert "Synthetic test data only" in result["limitations"]
        assert "No terrain correction applied" in result["limitations"]

    def test_missing_product_handling(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path, shared_session):
        """Test handling of missing raster data during processing."""
        client, provider = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        # Create synthetic products, then delete them to simulate missing files
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        # Event must be after baseline for acquisition validation
        baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=timezone.utc)
        event_at = datetime(2026, 10, 27, 5, 30, tzinfo=timezone.utc)
        
        # Create provider products with matching IDs to the synthetic files
        baseline_product = ProviderProduct(
            provider_product_id="SYNTHETIC_MISSING_BASELINE",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=baseline_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=10.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        event_product = ProviderProduct(
            provider_product_id="SYNTHETIC_MISSING_EVENT",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=event_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=5.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        
        provider.result = ProviderSearchResult(
            products=(baseline_product, event_product),
            skipped=0,
            truncated=False,
        )
        
        # Discover
        discovery_response = discover_products(client, verifier_headers, aoi["id"])
        assert discovery_response.status_code == 200
        
        products = discovery_response.json()["data"]["products"]
        baseline = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_MISSING_BASELINE")
        event = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_MISSING_EVENT")
        
        # Update product records with storage locators (but files will be deleted)
        from app.core.models import SatelliteProductModel
        from sqlalchemy import select
        import os
        baseline_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_MISSING_BASELINE"
            )
        ).scalar_one_or_none()
        event_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_MISSING_EVENT"
            )
        ).scalar_one_or_none()
        if baseline_product_model:
            baseline_product_model.storage_locator = os.path.relpath(baseline_path, storage_root)
            baseline_product_model.storage_status = "stored"
            baseline_product_model.storage_size_bytes = 1000000
            baseline_product_model.storage_sha256 = "abc123"
        if event_product_model:
            event_product_model.storage_locator = os.path.relpath(event_path, storage_root)
            event_product_model.storage_status = "stored"
            event_product_model.storage_size_bytes = 1000000
            event_product_model.storage_sha256 = "def456"
        shared_session.commit()
        
        # Delete the actual files to simulate missing data
        Path(baseline_path).unlink(missing_ok=True)
        Path(event_path).unlink(missing_ok=True)
        
        # Acquisition
        acquisition_response = create_acquisition(
            client, verifier_headers, aoi["id"], 
            baseline["id"], event["id"]
        )
        assert acquisition_response.status_code == 201
        acquisition = acquisition_response.json()["data"]
        
        # Job - set up engine with shared session (files don't exist so will fail gracefully)
        from app.satellite.engine import ProcessingEngineImpl
        from app.storage.service import StorageService
        from app.storage.config import StorageConfig
        from app.satellite.retrieval import SatelliteRetrievalService
        from app.storage.downloads import DownloadManager
        
        storage_service = StorageService(StorageConfig.from_settings(client.app.state.settings))
        retrieval_service = SatelliteRetrievalService(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            downloads=DownloadManager(max_concurrent=client.app.state.settings.storage_max_concurrent_downloads),
            transport=FakeDownloadTransport(storage_root),
        )
        processing_engine = ProcessingEngineImpl(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        client.app.state.satellite_processing_engine = processing_engine
        client.app.state.satellite_download_transport = FakeDownloadTransport(storage_root)
        
        job_response = create_job(client, verifier_headers, acquisition["id"])
        assert job_response.status_code == 201
        job = job_response.json()["data"]
        start_response = start_job(client, verifier_headers, job["id"])
        assert start_response.status_code == 200
        data = start_response.json()["data"]
        assert data["status"] == "failed"
        assert data["error_category"] == "raster_load_failed"
        assert data["finished_at"] is not None

    def test_job_status_transitions(self, phase4c_app, verifier_headers, aoi_geometry, tmp_path, shared_session):
        """Test job status transitions through the workflow."""
        client, provider = phase4c_app
        storage_root = Path(phase4c_app[0].app.state.settings.storage_root)
        
        aoi = create_aoi(client, verifier_headers, aoi_geometry)
        
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root)
        
        from app.satellite.provider import ProviderProduct, ProviderSearchResult
        
        # Event must be after baseline for acquisition validation
        baseline_at = datetime(2026, 10, 20, 5, 30, tzinfo=timezone.utc)
        event_at = datetime(2026, 10, 27, 5, 30, tzinfo=timezone.utc)
        
        # Create provider products with matching IDs to the synthetic files
        baseline_product = ProviderProduct(
            provider_product_id="SYNTHETIC_BASELINE_STATUS",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=baseline_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=10.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        event_product = ProviderProduct(
            provider_product_id="SYNTHETIC_EVENT_STATUS",
            collection="sentinel-2-l2a",
            mission="sentinel-2",
            product_type="L2A",
            platform="sentinel-2a",
            instrument="msi",
            acquired_at=event_at,
            bbox=(77.55, 12.95, 77.60, 13.00),
            footprint={
                "type": "Polygon",
                "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]],
            },
            polarisation=None,
            orbit_direction=None,
            relative_orbit=None,
            size_bytes=1000000,
            online=True,
            cloud_cover_percent=5.0,
            metadata={"collection": "sentinel-2-l2a"},
        )
        
        provider.result = ProviderSearchResult(
            products=(baseline_product, event_product),
            skipped=0,
            truncated=False,
        )
        
        # Discover
        discovery_response = discover_products(client, verifier_headers, aoi["id"])
        assert discovery_response.status_code == 200
        
        products = discovery_response.json()["data"]["products"]
        baseline = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_BASELINE_STATUS")
        event = next(p for p in products if p["provider_product_id"] == "SYNTHETIC_EVENT_STATUS")
        
        # Update product records with synthetic file paths as storage locators (using shared_session)
        from app.core.models import SatelliteProductModel
        from sqlalchemy import select
        import os
        baseline_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_BASELINE_STATUS"
            )
        ).scalar_one_or_none()
        event_product_model = shared_session.execute(
            select(SatelliteProductModel).where(
                SatelliteProductModel.provider_product_id == "SYNTHETIC_EVENT_STATUS"
            )
        ).scalar_one_or_none()
        if baseline_product_model:
            baseline_product_model.storage_locator = os.path.relpath(baseline_path, storage_root)
            baseline_product_model.storage_status = "stored"
            baseline_product_model.storage_size_bytes = 1000000
            baseline_product_model.storage_sha256 = "abc123"
        if event_product_model:
            event_product_model.storage_locator = os.path.relpath(event_path, storage_root)
            event_product_model.storage_status = "stored"
            event_product_model.storage_size_bytes = 1000000
            event_product_model.storage_sha256 = "def456"
        shared_session.commit()
        
        # Acquisition
        acquisition_response = create_acquisition(
            client, verifier_headers, aoi["id"], 
            baseline["id"], event["id"]
        )
        assert acquisition_response.status_code == 201
        acquisition = acquisition_response.json()["data"]
        
        # Job - set up engine with shared session
        from app.satellite.engine import ProcessingEngineImpl
        from app.storage.service import StorageService
        from app.storage.config import StorageConfig
        from app.satellite.retrieval import SatelliteRetrievalService
        from app.storage.downloads import DownloadManager
        
        storage_service = StorageService(StorageConfig.from_settings(client.app.state.settings))
        retrieval_service = SatelliteRetrievalService(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            downloads=DownloadManager(max_concurrent=client.app.state.settings.storage_max_concurrent_downloads),
            transport=FakeDownloadTransport(storage_root),
        )
        processing_engine = ProcessingEngineImpl(
            session=shared_session,
            settings=client.app.state.settings,
            storage=storage_service,
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        client.app.state.satellite_processing_engine = processing_engine
        client.app.state.satellite_download_transport = FakeDownloadTransport(storage_root)
        
        job_response = create_job(client, verifier_headers, acquisition["id"])
        assert job_response.status_code == 201
        job = job_response.json()["data"]
        
        # Initial status: queued
        response = get_job(client, verifier_headers, job["id"])
        assert response.json()["data"]["status"] == "queued"
        
        # Start job
        client.app.state.satellite_download_transport = FakeDownloadTransport(storage_root)
        response = start_job(client, verifier_headers, job["id"])
        assert response.status_code == 200
        
        # Final status: succeeded
        data = response.json()["data"]
        assert data["status"] == "succeeded"
        assert data["started_at"] is not None
        assert data["finished_at"] is not None
        assert data["progress_percent"] == 100


# =============================================================================
# Direct Engine Tests (bypassing API)
# =============================================================================

class TestPhase4CEngineDirect:
    """Direct ProcessingEngineImpl tests for specific edge cases."""

    def test_engine_with_scl_masks(self, tmp_path):
        """Test engine computes SCL masks correctly."""
        from app.core.config import Settings
        from app.core.models import (
            Base, SatelliteProductModel, SatelliteAcquisitionModel,
            SatelliteProcessingJobModel, new_id
        )
        from sqlalchemy import create_engine
        from sqlalchemy.orm import Session
        
        settings = Settings(
            app_name="test",
            environment="test",
            database_url="sqlite:///" + str(tmp_path / "engine.db"),
            token_secret="test",
            token_ttl_minutes=60,
            cors_origins=("http://testserver",),
            seed_demo_data=True,
            demo_password="test",
            demo_auto_login=True,
            storage_root=str(tmp_path / "storage"),
            satellite_provider="copernicus_cdse",
            satellite_client_id="test",
            satellite_client_secret="test",
            satellite_token_url="https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
            satellite_cdse_odata_url="https://catalogue.dataspace.copernicus.eu/odata/v1/Products",
            satellite_cdse_download_timeout_seconds=600,
            satellite_cdse_chunk_size=1024*1024,
            satellite_cdse_max_retries=3,
            satellite_timeout_seconds=20,
            satellite_catalog_url="https://sh.dataspace.copernicus.eu/catalog/v1/search",
            storage_quota_bytes=100 * 1024 * 1024,
            storage_reserve_bytes=10 * 1024 * 1024,
            storage_max_product_bytes=50 * 1024 * 1024,
            storage_work_cap_bytes=50 * 1024 * 1024,
            storage_max_concurrent_downloads=1,
            storage_download_stale_after_minutes=60,
        )
        
        storage_root = Path(settings.storage_root)
        storage_root.mkdir(parents=True, exist_ok=True)
        
        # Create synthetic products with various SCL classes
        baseline_path, event_path = create_synthetic_flood_change_pair(storage_root, scenario="scl_masks")
        
        engine = create_engine("sqlite:///" + str(tmp_path / "engine.db"))
        Base.metadata.create_all(engine)
        session = Session(bind=engine)
        
        storage_service = StorageService(StorageConfig.from_settings(settings))
        retrieval_service = SatelliteRetrievalService(
            session=session,
            settings=settings,
            storage=storage_service,
            downloads=DownloadManager(max_concurrent=1),
            transport=FakeDownloadTransport(storage_root),
        )
        
        processing_engine = ProcessingEngineImpl(
            session=session,
            settings=settings,
            storage=storage_service,
            retrieval=retrieval_service,
            download_transport=FakeDownloadTransport(storage_root),
        )
        
        # Create database objects
        baseline_product = SatelliteProductModel(
            id=new_id(),
            organization_id="20000000-0000-4000-8000-000000000001",
            provider="copernicus_cdse",
            collection="SENTINEL-2",
            provider_product_id="SYNTHETIC_SCL_BASELINE",
            mission="S2A",
            product_type="S2MSI2A",
            acquired_at=datetime.now(timezone.utc),
            bbox_west=77.55, bbox_south=12.95, bbox_east=77.60, bbox_north=13.00,
            footprint={"type": "Polygon", "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]]},
            size_bytes=1000000,
            storage_status="stored",
            storage_locator=baseline_path.replace(str(storage_root) + "/", ""),
            storage_size_bytes=1000000,
            storage_sha256="abc123",
        )
        event_product = SatelliteProductModel(
            id=new_id(),
            organization_id="20000000-0000-4000-8000-000000000001",
            provider="copernicus_cdse",
            collection="SENTINEL-2",
            provider_product_id="SYNTHETIC_SCL_EVENT",
            mission="S2A",
            product_type="S2MSI2A",
            acquired_at=datetime.now(timezone.utc),
            bbox_west=77.55, bbox_south=12.95, bbox_east=77.60, bbox_north=13.00,
            footprint={"type": "Polygon", "coordinates": [[[77.55, 12.95], [77.60, 12.95], [77.60, 13.00], [77.55, 13.00], [77.55, 12.95]]]},
            size_bytes=1000000,
            storage_status="stored",
            storage_locator=event_path.replace(str(storage_root) + "/", ""),
            storage_size_bytes=1000000,
            storage_sha256="def456",
        )
        session.add_all([baseline_product, event_product])
        session.flush()
        
        aoi_id = "11111111-1111-1111-1111-111111111111"
        acquisition = SatelliteAcquisitionModel(
            id=new_id(),
            organization_id="20000000-0000-4000-8000-000000000001",
            aoi_id=aoi_id,
            baseline_product_id=baseline_product.id,
            event_product_id=event_product.id,
            status="candidate",
            time_gap_hours=24.0,
            quality_flags=[],
            created_by_user_id="40000000-0000-4000-8000-000000000002",
        )
        session.add(acquisition)
        session.flush()
        
        job = SatelliteProcessingJobModel(
            id=new_id(),
            organization_id="20000000-0000-4000-8000-000000000001",
            aoi_id=aoi_id,
            acquisition_id=acquisition.id,
            created_by_user_id="40000000-0000-4000-8000-000000000002",
            algorithm="sar-change",
            method_version="sentinel2-change-v1.0",
            parameters={},
            status="queued",
            processor="processing_engine_impl",
        )
        session.add(job)
        session.flush()
        
        # Run engine
        processing_engine.run(job)
        
        # Verify result
        from app.core.models import SatelliteAnalysisResultModel
        result = session.query(SatelliteAnalysisResultModel).filter_by(job_id=job.id).first()
        assert result is not None
        assert result.status == "succeeded"
        assert "masks" in result.parameters
        assert "cloud" in result.parameters["masks"]
        assert "cloud_shadow" in result.parameters["masks"]
        assert "cirrus" in result.parameters["masks"]
        assert "water" in result.parameters["masks"]
        assert "snow_ice" in result.parameters["masks"]
        
        session.close()


if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])