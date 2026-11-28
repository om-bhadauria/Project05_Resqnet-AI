"""Focused automated tests for MPC live acquisition, SAS token management,
AOI bounded windowed cropping, and the operator acquisition CLI.
"""

from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, patch

import httpx
import numpy as np
import pytest

try:
    import rasterio
    from rasterio.transform import Affine
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None
    Affine = None
    RASTERIO_AVAILABLE = False

from app.core.models import SatelliteProductModel
from app.satellite.acquire import (
    discover_products,
    parse_args,
    stac_feature_to_model,
    validate_bbox,
)
from app.satellite.provider import ProviderAsset
from app.satellite.transport import (
    AssetSelectionError,
    AssetUnavailableError,
    CdseDownloadTransport,
    MockDownloadTransport,
    MpcDownloadTransport,
    TransportAuthenticationError,
    TransportError,
    TransportRateLimitedError,
    TransportTimeoutError,
    TransportUnavailableError,
    _validate_storage_path,
)


@pytest.fixture
def mock_storage_root(tmp_path: Path) -> Path:
    root = tmp_path / "mock_resqnet_data"
    (root / "incoming").mkdir(parents=True, exist_ok=True)
    (root / "raw").mkdir(parents=True, exist_ok=True)
    (root / "derived").mkdir(parents=True, exist_ok=True)
    return root


@pytest.fixture
def sample_s1_product() -> SatelliteProductModel:
    assets = [
        {
            "name": "vv",
            "href": "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/sample_vv.tiff",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 1024,
            "checksum": None,
        },
        {
            "name": "vh",
            "href": "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/sample_vh.tiff",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 1024,
            "checksum": None,
        },
        {
            "name": "thumbnail",
            "href": "https://sentinel1euwest.blob.core.windows.net/s1-grd/GRD/thumb.png",
            "roles": ["thumbnail"],
            "media_type": "image/png",
            "size_bytes": 512,
            "checksum": None,
        },
    ]
    return SatelliteProductModel(
        id="prod-test-s1",
        organization_id="org-test",
        provider="mpc",
        collection="sentinel-1-grd",
        provider_product_id="S1_TEST_PRODUCT_001",
        mission="sentinel-1",
        product_type="GRD",
        platform="sentinel-1a",
        acquired_at=datetime(2026, 11, 23, 0, 0, 0, tzinfo=timezone.utc),
        bbox_west=85.0,
        bbox_south=20.0,
        bbox_east=86.5,
        bbox_north=21.0,
        asset_metadata={"assets": assets},
        storage_status="not_stored",
    )


@pytest.fixture
def sample_s2_product() -> SatelliteProductModel:
    assets = [
        {
            "name": "B04",
            "href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/sample_b04.tif",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 2048,
            "checksum": None,
        },
        {
            "name": "B03",
            "href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/sample_b03.tif",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 2048,
            "checksum": None,
        },
        {
            "name": "B11",
            "href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/sample_b11.tif",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 2048,
            "checksum": None,
        },
        {
            "name": "SCL",
            "href": "https://sentinel2l2a01.blob.core.windows.net/sentinel2-l2/sample_scl.tif",
            "roles": ["data"],
            "media_type": "image/tiff",
            "size_bytes": 1024,
            "checksum": None,
        },
    ]
    return SatelliteProductModel(
        id="prod-test-s2",
        organization_id="org-test",
        provider="mpc",
        collection="sentinel-2-l2a",
        provider_product_id="S2_TEST_PRODUCT_002",
        mission="sentinel-2",
        product_type="L2A",
        platform="sentinel-2b",
        acquired_at=datetime(2026, 11, 22, 0, 0, 0, tzinfo=timezone.utc),
        bbox_west=85.0,
        bbox_south=20.0,
        bbox_east=86.5,
        bbox_north=21.0,
        cloud_cover_percent=15.0,
        asset_metadata={"assets": assets},
        storage_status="not_stored",
    )


# -----------------------------------------------------------------------------
# 1. Anonymous SAS Token Lifecycle & Caching Tests
# -----------------------------------------------------------------------------

class TestMpcSasTokenManagement:
    def test_token_retrieval_and_caching(self, mock_storage_root: Path) -> None:
        call_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            assert "/token/sentinel-1-grd" in str(request.url)
            return httpx.Response(
                200,
                json={
                    "token": "sig=mock_token_12345",
                    "msft:expiry": (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(),
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        # First retrieval fetches from network
        token1 = transport.get_sas_token("sentinel-1-grd")
        assert token1 == "sig=mock_token_12345"
        assert call_count == 1

        # Second retrieval uses in-memory cache (no network call)
        token2 = transport.get_sas_token("sentinel-1-grd")
        assert token2 == "sig=mock_token_12345"
        assert call_count == 1

    def test_token_expiry_and_refresh(self, mock_storage_root: Path) -> None:
        call_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal call_count
            call_count += 1
            return httpx.Response(
                200,
                json={
                    "token": f"sig=mock_token_{call_count}",
                    # Short expiry (less than refresh margin)
                    "msft:expiry": (datetime.now(timezone.utc) + timedelta(seconds=10)).isoformat(),
                },
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = MpcDownloadTransport(
            client=client,
            token_refresh_margin_seconds=300.0,
            storage_root=mock_storage_root,
        )

        token1 = transport.get_sas_token("sentinel-1-grd")
        assert "sig=mock_token_1" in token1

        # Force refresh or expired cache triggers re-fetch
        token2 = transport.get_sas_token("sentinel-1-grd", force_refresh=True)
        assert "sig=mock_token_2" in token2
        assert call_count == 2

    def test_token_rate_limiting_retry(self, mock_storage_root: Path) -> None:
        attempts = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                return httpx.Response(429, headers={"Retry-After": "0"})
            return httpx.Response(
                200,
                json={"token": "sig=retry_success", "msft:expiry": "2030-01-01T00:00:00Z"},
            )

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = MpcDownloadTransport(
            client=client,
            max_retries=2,
            base_retry_delay=0.01,
            storage_root=mock_storage_root,
        )
        token = transport.get_sas_token("sentinel-2-l2a")
        assert token == "sig=retry_success"
        assert attempts == 2

    def test_token_auth_error_handling(self, mock_storage_root: Path) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="Unauthorized")

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)
        with pytest.raises(TransportAuthenticationError):
            transport.get_sas_token("sentinel-1-grd")

    def test_secret_safety_no_leak_in_exceptions(self, mock_storage_root: Path) -> None:
        secret_sig = "super_secret_sig_xyz789"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"token": secret_sig, "msft:expiry": "2030-01-01T00:00:00Z"})

        client = httpx.Client(transport=httpx.MockTransport(handler))
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        asset = ProviderAsset(
            name="vv",
            href="https://sentinel1.blob.core.windows.net/s1/iw.tif",
            roles=("data",),
        )
        signed_url = transport.resolve_asset_url(asset)
        assert secret_sig in signed_url

        # Check that error categories or stringified exceptions do not echo full signed URL
        with patch.object(transport, "_client") as mock_client:
            mock_client.stream.side_effect = httpx.ConnectError("Connection failed")
            # Ensure error detail doesn't include secrets
            try:
                prod = SatelliteProductModel(
                    id="p1", organization_id="o1", provider="mpc", collection="sentinel-1-grd",
                    provider_product_id="P1", mission="sentinel-1", product_type="GRD",
                    acquired_at=datetime.now(timezone.utc), bbox_west=0, bbox_south=0, bbox_east=1, bbox_north=1,
                    asset_metadata={"assets": [{"name": "vv", "href": "https://sentinel1.blob.core.windows.net/s1/iw.tif", "roles": ["data"]}]},
                )
                transport.open(prod)
            except TransportTimeoutError as exc:
                assert secret_sig not in str(exc)


# -----------------------------------------------------------------------------
# 2. Asset Selection & Validation Tests
# -----------------------------------------------------------------------------

class TestMpcAssetHandling:
    def test_select_primary_asset_prioritization(
        self,
        mock_storage_root: Path,
        sample_s1_product: SatelliteProductModel,
        sample_s2_product: SatelliteProductModel,
    ) -> None:
        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        # S1 prefers VV
        s1_selection = transport._select_primary_asset(
            [ProviderAsset(name="vh", href="http://x"), ProviderAsset(name="vv", href="http://x")],
            "sentinel-1-grd",
        )
        assert s1_selection.name == "vv"

        # S2 prefers B04
        s2_selection = transport._select_primary_asset(
            [ProviderAsset(name="b03", href="http://x"), ProviderAsset(name="b04", href="http://x")],
            "sentinel-2-l2a",
        )
        assert s2_selection.name == "b04"

    def test_missing_asset_href_raises(self, mock_storage_root: Path) -> None:
        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)
        bad_asset = ProviderAsset(name="vv", href=None)
        with pytest.raises(AssetUnavailableError):
            transport.resolve_asset_url(bad_asset)

    def test_raster_verification_passes_valid_geotiff(
        self, mock_storage_root: Path, tmp_path: Path
    ) -> None:
        if not RASTERIO_AVAILABLE:
            pytest.skip("Rasterio not installed")

        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        valid_tif = tmp_path / "valid.tif"
        data = np.ones((1, 50, 50), dtype=np.uint16)
        transform = Affine.translation(10, 20) @ Affine.scale(1, -1)
        with rasterio.open(
            valid_tif, "w", driver="GTiff", height=50, width=50, count=1,
            dtype="uint16", crs="EPSG:4326", transform=transform
        ) as dst:
            dst.write(data)

        # Should verify cleanly without exception
        transport._verify_raster_readability(valid_tif)

    def test_raster_verification_rejects_corrupt_file(
        self, mock_storage_root: Path, tmp_path: Path
    ) -> None:
        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        corrupt_tif = tmp_path / "corrupt.tif"
        corrupt_tif.write_bytes(b"NOT_A_TIFF_FILE_CORRUPT_BYTES_12345")

        with pytest.raises(TransportError) as exc_info:
            transport._verify_raster_readability(corrupt_tif)
        assert exc_info.value.category == "invalid_raster"


# -----------------------------------------------------------------------------
# 3. Path Security & Storage Root Quarantine Tests
# -----------------------------------------------------------------------------

class TestStorageSecurity:
    def test_storage_path_validation_approved_root(self, mock_storage_root: Path) -> None:
        valid_path = mock_storage_root / "incoming" / "sample.tif"
        res = _validate_storage_path(valid_path, approved_root=mock_storage_root)
        assert res == valid_path.resolve()

    def test_path_traversal_escaped_raises(self, mock_storage_root: Path) -> None:
        outside_path = mock_storage_root.parent / "sneaky_outside.tif"
        with pytest.raises(TransportError) as exc_info:
            _validate_storage_path(outside_path, approved_root=mock_storage_root)
        assert exc_info.value.category == "path_traversal"

    def test_path_traversal_c_drive_strictly_prohibited(self) -> None:
        c_path = Path("C:/Windows/temp/satellite.tif")
        with pytest.raises(TransportError) as exc_info:
            _validate_storage_path(c_path, approved_root=Path("F:/RESQNET-DATA"))
        assert exc_info.value.category == "storage_prohibited"


# -----------------------------------------------------------------------------
# 4. AOI Bounded Cropping Tests
# -----------------------------------------------------------------------------

class TestAoiWindowedCropping:
    def test_validate_bbox_valid(self) -> None:
        bbox = validate_bbox([85.0, 20.0, 86.0, 21.0])
        assert bbox == (85.0, 20.0, 86.0, 21.0)

    def test_validate_bbox_invalid_ranges(self) -> None:
        with pytest.raises(ValueError, match="Invalid longitude"):
            validate_bbox([86.0, 20.0, 85.0, 21.0])  # min > max
        with pytest.raises(ValueError, match="Invalid latitude"):
            validate_bbox([85.0, 21.0, 86.0, 20.0])  # min > max
        with pytest.raises(ValueError, match="finite"):
            validate_bbox([float("nan"), 20.0, 86.0, 21.0])

    def test_acquire_aoi_no_intersection_raises(
        self,
        mock_storage_root: Path,
        sample_s1_product: SatelliteProductModel,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if not RASTERIO_AVAILABLE:
            pytest.skip("Rasterio not installed")

        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        # Mock SAS token
        transport._tokens["sentinel-1-grd"] = ("sig=mock_token", 9999999999.0)

        # Create a mock raster covering [0, 0, 1, 1]
        dummy_cog = tmp_path / "dummy_cog.tif"
        transform = Affine.translation(0, 1) @ Affine.scale(0.01, -0.01)
        with rasterio.open(
            dummy_cog, "w", driver="GTiff", height=100, width=100, count=1,
            dtype="uint16", crs="EPSG:4326", transform=transform
        ) as dst:
            dst.write(np.zeros((1, 100, 100), dtype=np.uint16))

        # Update product asset href and patch resolve_asset_url to return local dummy_cog
        sample_s1_product.asset_metadata = {
            "assets": [{"name": "vv", "href": "https://planetarycomputer.microsoft.com/dummy.tif", "roles": ["data"]}]
        }
        monkeypatch.setattr(transport, "resolve_asset_url", lambda asset, product=None, collection=None: str(dummy_cog))

        # Query AOI completely outside [0, 0, 1, 1] (e.g. [80, 20, 81, 21])
        with pytest.raises(TransportError) as exc:
            transport.acquire_aoi_cropped(
                product=sample_s1_product,
                aoi_bbox=(80.0, 20.0, 81.0, 21.0),
                output_dir=mock_storage_root / "raw",
            )
        assert exc.value.category == "no_intersection"

    def test_acquire_aoi_cropped_success(
        self,
        mock_storage_root: Path,
        sample_s1_product: SatelliteProductModel,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        if not RASTERIO_AVAILABLE:
            pytest.skip("Rasterio not installed")

        client = httpx.Client()
        transport = MpcDownloadTransport(client=client, storage_root=mock_storage_root)

        # Create a mock raster covering [0, 0, 1, 1]
        dummy_cog = tmp_path / "dummy_cog2.tif"
        transform = Affine.translation(0, 1) @ Affine.scale(0.01, -0.01)
        with rasterio.open(
            dummy_cog, "w", driver="GTiff", height=100, width=100, count=1,
            dtype="uint16", crs="EPSG:4326", transform=transform
        ) as dst:
            dst.write(np.ones((1, 100, 100), dtype=np.uint16) * 42)

        sample_s1_product.asset_metadata = {
            "assets": [{"name": "vv", "href": "https://planetarycomputer.microsoft.com/dummy2.tif", "roles": ["data"]}]
        }
        monkeypatch.setattr(transport, "resolve_asset_url", lambda asset, product=None, collection=None: str(dummy_cog))

        # Query AOI intersecting [0, 0, 1, 1]: [0.2, 0.2, 0.5, 0.5]
        result = transport.acquire_aoi_cropped(
            product=sample_s1_product,
            aoi_bbox=(0.2, 0.2, 0.5, 0.5),
            output_dir=mock_storage_root / "raw",
        )
        assert result["product_id"] == sample_s1_product.provider_product_id
        assert len(result["acquired_assets"]) == 1
        asset_info = result["acquired_assets"][0]
        assert asset_info["name"] == "vv"
        assert Path(asset_info["file_path"]).exists()
        assert asset_info["size_bytes"] > 0
        assert len(asset_info["sha256"]) == 64
        assert asset_info["width"] > 0
        assert asset_info["height"] > 0


# -----------------------------------------------------------------------------
# 5. Operator CLI Argument & Dry-Run Tests
# -----------------------------------------------------------------------------

class TestOperatorCli:
    def test_cli_argument_parsing(self) -> None:
        args = parse_args(["--sensor", "sentinel-2", "--bbox", "85.0", "20.0", "86.0", "21.0", "--days", "15", "--dry-run"])
        assert args.sensor == "sentinel-2"
        assert args.bbox == [85.0, 20.0, 86.0, 21.0]
        assert args.days == 15
        assert args.dry_run is True

    def test_stac_feature_conversion_to_model(self) -> None:
        feature = {
            "id": "S1_TEST_ITEM_999",
            "collection": "sentinel-1-grd",
            "bbox": [85.1, 20.1, 85.9, 20.9],
            "properties": {
                "datetime": "2026-11-23T05:00:00Z",
                "platform": "sentinel-1a",
                "instrument": "c-sar",
            },
            "assets": {
                "vv": {
                    "href": "https://example.com/vv.tif",
                    "type": "image/tiff; application=geotiff",
                    "roles": ["data"],
                }
            },
        }
        model = stac_feature_to_model(feature)
        assert model.provider_product_id == "S1_TEST_ITEM_999"
        assert model.mission == "sentinel-1"
        assert model.collection == "sentinel-1-grd"
        assert model.bbox_west == 85.1


# -----------------------------------------------------------------------------
# 6. Existing Transport & Service Compatibility Tests
# -----------------------------------------------------------------------------

class TestExistingTransportCompatibility:
    def test_mock_transport_still_deterministic(
        self, sample_s1_product: SatelliteProductModel
    ) -> None:
        mock_transport = MockDownloadTransport()
        source = mock_transport.open(sample_s1_product)
        assert source.size_bytes == 1024
        assert len(source.sha256) == 64
        chunks = list(source.chunks)
        total_streamed = sum(len(c) for c in chunks)
        assert total_streamed == 1024
        assert hashlib.sha256(b"".join(chunks)).hexdigest() == source.sha256

    def test_cdse_transport_instantiation_compatibility(self) -> None:
        client = httpx.Client()
        cdse = CdseDownloadTransport(
            client=client,
            token_url="https://identity.dataspace.copernicus.eu/token",
            client_id="test_id",
            client_secret="test_secret",
            odata_url="https://catalogue.dataspace.copernicus.eu/odata/v1/Products",
        )
        assert cdse._client_id == "test_id"
        assert cdse._odata_url == "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
