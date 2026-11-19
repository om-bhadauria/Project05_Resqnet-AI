"""Sentinel-2 L2A raster processing tests.

All test data is SYNTHETIC_TEST_DATA. These tests do NOT verify real satellite
imagery processing. They validate the mathematical correctness of spectral index
calculations, edge case handling, and metadata preservation using deterministic
synthetic rasters.
"""

from __future__ import annotations

import tempfile
import os
import sys
from pathlib import Path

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

from app.satellite.processing import (
    Sentinel2Band,
    SENTINEL2_L2A_BAND_MAP,
    SpectralIndex,
    RasterMetadata,
    ValidatedRaster,
    SpectralIndexResult,
    ProcessingError,
    InvalidRasterError,
    MissingBandError,
    BandMismatchError,
    validate_sentinel2_l2a_raster,
    calculate_ndvi,
    calculate_ndwi,
    calculate_mndwi,
    calculate_spectral_index,
    write_spectral_index_geotiff,
    read_spectral_index_geotiff,
    _compute_nodata_mask,
    _safe_divide,
)


# =============================================================================
# Synthetic Test Fixtures
# =============================================================================

SYNTHETIC_TEST_DATA_LABEL = "SYNTHETIC_TEST_DATA"

def create_synthetic_sentinel2_l2a(
    path: str,
    width: int = 256,
    height: int = 256,
    *,
    crs: CRS | None = None,
    nodata: int = 0,
    dtype: str = "uint16",
    band_values: dict[Sentinel2Band, np.ndarray] | None = None,
) -> dict:
    """Create a synthetic Sentinel-2 L2A GeoTIFF with known band values.

    Returns a dict with the expected values for validation.
    """
    if crs is None:
        crs = CRS.from_epsg(4326)

    # Bengaluru area bounds (~1 km)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,  # Full Sentinel-2 L2A band set
        "dtype": dtype,
        "crs": crs,
        "transform": transform,
        "nodata": nodata,
        "compress": "deflate",
        "tiled": True,
    }

    # Default band data: deterministic patterns per band
    if band_values is None:
        band_values = {}

    expected = {}
    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum in band_values:
                data = band_values[band_enum]
            else:
                # Deterministic pattern: band_index * 1000 + row + col
                base = band_idx * 1000
                data = np.fromfunction(
                    lambda r, c: (base + r + c) % 65535,
                    (height, width),
                    dtype=np.uint16,
                )
            dst.write(data.astype(dtype), band_idx)
            dst.set_band_description(
                band_idx,
                f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value} deterministic pattern"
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


def create_synthetic_ndvi_test_raster(path: str) -> dict:
    """Create a synthetic raster with known NDVI values for verification.

    Uses B04 (Red) and B08 (NIR) with controlled values:
    - Vegetation: B08=0.8, B04=0.1 -> NDVI ≈ 0.78
    - Water: B08=0.05, B04=0.1 -> NDVI ≈ -0.33
    - Soil: B08=0.3, B04=0.25 -> NDVI ≈ 0.09
    """
    width, height = 100, 100
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    # Create bands as float32 scaled to uint16 (typical S2 L2A range 0-10000)
    # Scale factor 10000 for reflectance
    scale = 10000

    b04 = np.zeros((height, width), dtype=np.uint16)
    b08 = np.zeros((height, width), dtype=np.uint16)

    # Left third: vegetation
    b04[:, :33] = int(0.1 * scale)
    b08[:, :33] = int(0.8 * scale)

    # Middle third: water
    b04[:, 33:66] = int(0.1 * scale)
    b08[:, 33:66] = int(0.05 * scale)

    # Right third: soil
    b04[:, 66:] = int(0.25 * scale)
    b08[:, 66:] = int(0.3 * scale)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B04:
                data = b04
            elif band_enum == Sentinel2Band.B08:
                data = b08
            else:
                # Fill other bands with nominal values
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(
                band_idx,
                f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}"
            )

    # Expected NDVI values (unscaled)
    expected_ndvi = np.zeros((height, width), dtype=np.float32)
    expected_ndvi[:, :33] = (0.8 - 0.1) / (0.8 + 0.1)  # ~0.777...
    expected_ndvi[:, 33:66] = (0.05 - 0.1) / (0.05 + 0.1)  # ~-0.333...
    expected_ndvi[:, 66:] = (0.3 - 0.25) / (0.3 + 0.25)  # ~0.0909...

    return {
        "path": path,
        "expected_ndvi": expected_ndvi,
        "width": width,
        "height": height,
        "transform": transform,
        "crs": crs,
    }


def create_synthetic_ndwi_test_raster(path: str) -> dict:
    """Create a synthetic raster with known NDWI values."""
    width, height = 100, 100
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    scale = 10000
    b03 = np.zeros((height, width), dtype=np.uint16)
    b08 = np.zeros((height, width), dtype=np.uint16)

    # Water: high green, low NIR
    b03[:, :50] = int(0.3 * scale)
    b08[:, :50] = int(0.05 * scale)

    # Land: lower green, higher NIR
    b03[:, 50:] = int(0.15 * scale)
    b08[:, 50:] = int(0.4 * scale)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B03:
                data = b03
            elif band_enum == Sentinel2Band.B08:
                data = b08
            else:
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}")

    expected_ndwi = np.zeros((height, width), dtype=np.float32)
    expected_ndwi[:, :50] = (0.3 - 0.05) / (0.3 + 0.05)  # ~0.714...
    expected_ndwi[:, 50:] = (0.15 - 0.4) / (0.15 + 0.4)  # ~-0.454...

    return {
        "path": path,
        "expected_ndwi": expected_ndwi,
        "width": width,
        "height": height,
        "transform": transform,
        "crs": crs,
    }


def create_synthetic_mndwi_test_raster(path: str) -> dict:
    """Create a synthetic raster with known MNDWI values."""
    width, height = 100, 100
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    scale = 10000
    b03 = np.zeros((height, width), dtype=np.uint16)
    b11 = np.zeros((height, width), dtype=np.uint16)

    # Water: high green, low SWIR
    b03[:, :50] = int(0.3 * scale)
    b11[:, :50] = int(0.02 * scale)

    # Built-up: lower green, higher SWIR
    b03[:, 50:] = int(0.15 * scale)
    b11[:, 50:] = int(0.3 * scale)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B03:
                data = b03
            elif band_enum == Sentinel2Band.B11:
                data = b11
            else:
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}")

    expected_mndwi = np.zeros((height, width), dtype=np.float32)
    expected_mndwi[:, :50] = (0.3 - 0.02) / (0.3 + 0.02)  # ~0.875
    expected_mndwi[:, 50:] = (0.15 - 0.3) / (0.15 + 0.3)  # ~-0.333...

    return {
        "path": path,
        "expected_mndwi": expected_mndwi,
        "width": width,
        "height": height,
        "transform": transform,
        "crs": crs,
    }


def create_synthetic_zerodiv_raster(path: str) -> dict:
    """Create a raster with zero denominator cases for testing."""
    width, height = 50, 50
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    scale = 10000
    b08 = np.zeros((height, width), dtype=np.uint16)
    b04 = np.zeros((height, width), dtype=np.uint16)

    # Top half: B08 = B04 = 1000 -> denominator = 2000 (valid)
    b08[:25, :] = 1000
    b04[:25, :] = 1000

    # Bottom half: B08 = B04 = 0 -> denominator = 0 (zero division)
    b08[25:, :] = 0
    b04[25:, :] = 0

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B08:
                data = b08
            elif band_enum == Sentinel2Band.B04:
                data = b04
            else:
                data = np.full((height, width), 1000, dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}")

    return {"path": path, "width": width, "height": height}


def create_synthetic_nodata_raster(path: str) -> dict:
    """Create a raster with NoData pixels."""
    width, height = 50, 50
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    nodata_val = 0
    scale = 10000

    b08 = np.full((height, width), int(0.5 * scale), dtype=np.uint16)
    b04 = np.full((height, width), int(0.2 * scale), dtype=np.uint16)

    # Set NoData in a region
    b08[10:20, 10:20] = nodata_val
    b04[10:20, 10:20] = nodata_val

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": nodata_val,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_enum == Sentinel2Band.B08:
                data = b08
            elif band_enum == Sentinel2Band.B04:
                data = b04
            else:
                data = np.full((height, width), int(0.2 * scale), dtype=np.uint16)
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}")

    return {"path": path, "width": width, "height": height, "nodata": nodata_val}


def create_invalid_crs_raster(path: str) -> str:
    """Create a raster with no CRS."""
    width, height = 50, 50
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 1,
        "dtype": "uint16",
        "crs": None,  # No CRS
        "transform": transform,
        "nodata": 0,
    }

    with rasterio.open(path, "w", **profile) as dst:
        dst.write(np.ones((height, width), dtype=np.uint16), 1)

    return path


def create_mismatched_band_raster(path: str) -> str:
    """Create a raster where bands have different dimensions (corrupt)."""
    width, height = 50, 50
    crs = CRS.from_epsg(4326)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00
    transform = from_bounds(west, south, east, north, width, height)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 2,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
    }

    with rasterio.open(path, "w", **profile) as dst:
        dst.write(np.ones((height, width), dtype=np.uint16), 1)
        # Write band 2 with wrong dimensions - this will fail at write time
        # So we create a valid file and the test will validate differently

    return path


def create_sentinel2_multires_raster(
    path: str,
    *,
    crs: CRS | None = None,
    width_10m: int = 256,
    height_10m: int = 256,
) -> dict:
    """Create a synthetic Sentinel-2 L2A GeoTIFF with multi-resolution bands.

    10m bands: B02, B03, B04, B08 (width_10m x height_10m)
    20m bands: B05, B06, B07, B8A, B11, B12 (width_10m/2 x height_10m/2)
    60m bands: B01, B09 (width_10m/6 x height_10m/6)

    All bands share the same geographic extent but different pixel sizes.
    """
    if crs is None:
        crs = CRS.from_epsg(4326)

    # Geographic bounds (same for all resolutions)
    west, south, east, north = 77.55, 12.95, 77.60, 13.00

    # 10m transform
    transform_10m = from_bounds(west, south, east, north, width_10m, height_10m)
    # 20m transform (half resolution)
    width_20m, height_20m = width_10m // 2, height_10m // 2
    transform_20m = from_bounds(west, south, east, north, width_20m, height_20m)
    # 60m transform (1/6 resolution)
    width_60m, height_60m = width_10m // 6, height_10m // 6
    transform_60m = from_bounds(west, south, east, north, width_60m, height_60m)

    # Create a multi-band GeoTIFF with per-band transforms
    # Note: Standard GeoTIFF doesn't support per-band transforms natively.
    # This simulates the case by writing bands at different resolutions
    # but we store them in a single file with the 10m grid as reference.
    # For true multi-resolution, separate files are used.
    # Here we create a 10m reference grid and store all bands resampled to it.
    # The alignment logic will be tested separately with synthetic arrays.

    profile = {
        "driver": "GTiff",
        "width": width_10m,
        "height": height_10m,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform_10m,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    scale = 10000
    expected = {}
    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            # All bands written at 10m for this synthetic fixture
            # Real multi-resolution test uses synthetic arrays directly
            base = band_idx * 1000
            data = np.fromfunction(
                lambda r, c: (base + r + c) % 65535,
                (height_10m, width_10m),
                dtype=np.uint16,
            )
            dst.write(data.astype("uint16"), band_idx)
            dst.set_band_description(
                band_idx,
                f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value} deterministic pattern"
            )
            expected[band_enum] = data

    return {
        "path": path,
        "width_10m": width_10m,
        "height_10m": height_10m,
        "width_20m": width_20m,
        "height_20m": height_20m,
        "width_60m": width_60m,
        "height_60m": height_60m,
        "transform_10m": transform_10m,
        "transform_20m": transform_20m,
        "transform_60m": transform_60m,
        "crs": crs,
        "expected_bands": expected,
    }


def create_utm_raster(path: str, epsg: int, width: int = 100, height: int = 100) -> dict:
    """Create a synthetic raster with a specific UTM CRS."""
    crs = CRS.from_epsg(epsg)
    # UTM bounds - approximate for zone 43 (India)
    if epsg == 32643:  # UTM 43N
        west, south, east, north = 500000, 1400000, 510000, 1410000
    elif epsg == 32743:  # UTM 43S
        west, south, east, north = 500000, 8900000, 510000, 9000000
    else:
        west, south, east, north = 500000, 1400000, 510000, 1410000

    transform = from_bounds(west, south, east, north, width, height)

    profile = {
        "driver": "GTiff",
        "width": width,
        "height": height,
        "count": 12,
        "dtype": "uint16",
        "crs": crs,
        "transform": transform,
        "nodata": 0,
        "compress": "deflate",
        "tiled": True,
    }

    with rasterio.open(path, "w", **profile) as dst:
        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            base = band_idx * 1000
            data = np.fromfunction(
                lambda r, c: (base + r + c) % 65535,
                (height, width),
                dtype=np.uint16,
            )
            dst.write(data, band_idx)
            dst.set_band_description(band_idx, f"{SYNTHETIC_TEST_DATA_LABEL}: {band_enum.value}")

    return {"path": path, "crs": crs, "transform": transform, "width": width, "height": height}


# =============================================================================
# Unit Tests for Helper Functions
# =============================================================================

class TestSafeDivide:
    """Tests for _safe_divide helper."""

    def test_normal_division(self):
        num = np.array([[10.0, 20.0], [30.0, 40.0]], dtype=np.float32)
        den = np.array([[2.0, 4.0], [5.0, 8.0]], dtype=np.float32)
        mask = np.zeros((2, 2), dtype=bool)
        result = _safe_divide(num, den, mask)
        expected = np.array([[5.0, 5.0], [6.0, 5.0]], dtype=np.float32)
        np.testing.assert_array_almost_equal(result, expected)

    def test_zero_denominator(self):
        num = np.array([[10.0, 20.0]], dtype=np.float32)
        den = np.array([[0.0, 5.0]], dtype=np.float32)
        mask = np.zeros((1, 2), dtype=bool)
        result = _safe_divide(num, den, mask)
        assert np.isnan(result[0, 0])
        assert result[0, 1] == 4.0

    def test_nodata_mask(self):
        num = np.array([[10.0, 20.0]], dtype=np.float32)
        den = np.array([[2.0, 4.0]], dtype=np.float32)
        mask = np.array([[True, False]], dtype=bool)
        result = _safe_divide(num, den, mask)
        assert np.isnan(result[0, 0])
        assert result[0, 1] == 5.0

    def test_combined_zero_and_nodata(self):
        num = np.array([[10.0, 20.0, 30.0]], dtype=np.float32)
        den = np.array([[0.0, 4.0, 0.0]], dtype=np.float32)
        mask = np.array([[False, True, False]], dtype=bool)
        result = _safe_divide(num, den, mask)
        assert np.isnan(result[0, 0])  # zero denom
        assert np.isnan(result[0, 1])  # nodata
        assert np.isnan(result[0, 2])  # zero denom


class TestComputeNodataMask:
    """Tests for _compute_nodata_mask helper."""

    def test_with_metadata_nodata(self):
        bands = {
            Sentinel2Band.B08: np.array([[1000, 0], [2000, 3000]], dtype=np.uint16),
            Sentinel2Band.B04: np.array([[500, 0], [1000, 1500]], dtype=np.uint16),
        }
        metadata = RasterMetadata(
            width=2, height=2, crs="", transform=(1,0,0,0,1,0),
            nodata=0, band_count=2, band_descriptions=("", ""), dtype="uint16"
        )
        mask = _compute_nodata_mask(bands, metadata)
        expected = np.array([[False, True], [False, False]], dtype=bool)
        np.testing.assert_array_equal(mask, expected)

    def test_with_nan_in_bands(self):
        bands = {
            Sentinel2Band.B08: np.array([[1000, np.nan], [2000, 3000]], dtype=np.float32),
            Sentinel2Band.B04: np.array([[500, 1000], [1000, 1500]], dtype=np.float32),
        }
        metadata = RasterMetadata(
            width=2, height=2, crs="", transform=(1,0,0,0,1,0),
            nodata=None, band_count=2, band_descriptions=("", ""), dtype="float32"
        )
        mask = _compute_nodata_mask(bands, metadata)
        expected = np.array([[False, True], [False, False]], dtype=bool)
        np.testing.assert_array_equal(mask, expected)

    def test_with_inf_in_bands(self):
        bands = {
            Sentinel2Band.B08: np.array([[1000, np.inf], [2000, 3000]], dtype=np.float32),
            Sentinel2Band.B04: np.array([[500, 1000], [1000, 1500]], dtype=np.float32),
        }
        metadata = RasterMetadata(
            width=2, height=2, crs="", transform=(1,0,0,0,1,0),
            nodata=None, band_count=2, band_descriptions=("", ""), dtype="float32"
        )
        mask = _compute_nodata_mask(bands, metadata)
        expected = np.array([[False, True], [False, False]], dtype=bool)
        np.testing.assert_array_equal(mask, expected)


# =============================================================================
# Raster Validation Tests
# =============================================================================

class TestRasterValidation:
    """Tests for validate_sentinel2_l2a_raster."""

    def test_valid_raster_loads_all_bands(self, tmp_path):
        path = tmp_path / "valid.tif"
        fixture = create_synthetic_sentinel2_l2a(str(path))
        raster = validate_sentinel2_l2a_raster(
            str(path),
            required_bands=(Sentinel2Band.B04, Sentinel2Band.B08, Sentinel2Band.B03, Sentinel2Band.B11),
        )
        assert isinstance(raster, ValidatedRaster)
        assert raster.metadata.width == fixture["width"]
        assert raster.metadata.height == fixture["height"]
        assert raster.metadata.crs != ""
        assert Sentinel2Band.B04 in raster.bands
        assert Sentinel2Band.B08 in raster.bands
        assert Sentinel2Band.B03 in raster.bands
        assert Sentinel2Band.B11 in raster.bands

    def test_missing_required_band_raises(self, tmp_path):
        path = tmp_path / "missing_band.tif"
        # Create a raster with only 3 bands (B01, B02, B03) - missing B04, B08, etc.
        width, height = 50, 50
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)
        profile = {
            "driver": "GTiff",
            "width": width,
            "height": height,
            "count": 3,  # Only 3 bands
            "dtype": "uint16",
            "crs": crs,
            "transform": transform,
            "nodata": 0,
            "compress": "deflate",
            "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for i in range(1, 4):
                dst.write(np.ones((height, width), dtype=np.uint16), i)

        # Request B04 (band 4) which doesn't exist in this 3-band file
        with pytest.raises(MissingBandError, match="B04"):
            validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))

    def test_invalid_crs_raises(self, tmp_path):
        path = tmp_path / "no_crs.tif"
        create_invalid_crs_raster(str(path))
        with pytest.raises(InvalidRasterError, match="CRS"):
            validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))

    def test_crs_mismatch_raises(self, tmp_path):
        path = tmp_path / "valid.tif"
        create_synthetic_sentinel2_l2a(str(path))
        with pytest.raises(InvalidRasterError, match="CRS mismatch"):
            validate_sentinel2_l2a_raster(
                str(path),
                required_bands=(Sentinel2Band.B04,),
                expected_crs="EPSG:3857",  # Wrong CRS
            )

    def test_dimension_mismatch_raises(self, tmp_path):
        path = tmp_path / "small.tif"
        create_synthetic_sentinel2_l2a(str(path), width=10, height=10)
        with pytest.raises(InvalidRasterError, match="below minimum"):
            validate_sentinel2_l2a_raster(
                str(path),
                required_bands=(Sentinel2Band.B04,),
                min_dimensions=(20, 20),
            )

    def test_band_data_matches_expected(self, tmp_path):
        path = tmp_path / "valid.tif"
        fixture = create_synthetic_sentinel2_l2a(str(path))
        raster = validate_sentinel2_l2a_raster(
            str(path),
            required_bands=(Sentinel2Band.B04, Sentinel2Band.B08),
        )
        for band, expected in fixture["expected_bands"].items():
            if band in raster.bands:
                np.testing.assert_array_equal(raster.bands[band], expected)


# =============================================================================
# CRS Validation Tests
# =============================================================================

class TestCRSValidation:
    """Tests for CRS validation in validate_sentinel2_l2a_raster."""

    def test_epsg4326_accepted(self, tmp_path):
        """EPSG:4326 (WGS84 geographic) should be accepted."""
        path = tmp_path / "epsg4326.tif"
        create_synthetic_sentinel2_l2a(str(path), crs=CRS.from_epsg(4326))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))
        assert raster.metadata.crs != ""
        assert "EPSG:4326" in raster.metadata.crs or "4326" in raster.metadata.crs

    def test_northern_utm_accepted(self, tmp_path):
        """Northern UTM zone (e.g., EPSG:32643) should be accepted."""
        path = tmp_path / "utm_north.tif"
        create_utm_raster(str(path), epsg=32643)
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))
        assert raster.metadata.crs != ""
        assert "32643" in raster.metadata.crs or "UTM zone 43N" in raster.metadata.crs

    def test_southern_utm_accepted(self, tmp_path):
        """Southern UTM zone (e.g., EPSG:32743) should be accepted."""
        path = tmp_path / "utm_south.tif"
        create_utm_raster(str(path), epsg=32743)
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))
        assert raster.metadata.crs != ""
        assert "32743" in raster.metadata.crs or "UTM zone 43S" in raster.metadata.crs

    def test_missing_crs_raises(self, tmp_path):
        """Raster with no CRS should raise InvalidRasterError."""
        path = tmp_path / "no_crs.tif"
        create_invalid_crs_raster(str(path))
        with pytest.raises(InvalidRasterError, match="no CRS defined"):
            validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))

    def test_expected_crs_match_passes(self, tmp_path):
        """Exact CRS match with expected_crs should pass."""
        path = tmp_path / "match.tif"
        create_synthetic_sentinel2_l2a(str(path), crs=CRS.from_epsg(4326))
        raster = validate_sentinel2_l2a_raster(
            str(path),
            required_bands=(Sentinel2Band.B04,),
            expected_crs="EPSG:4326",
        )
        assert raster is not None

    def test_expected_crs_mismatch_raises(self, tmp_path):
        """CRS mismatch with expected_crs should raise InvalidRasterError."""
        path = tmp_path / "mismatch.tif"
        create_synthetic_sentinel2_l2a(str(path), crs=CRS.from_epsg(4326))
        with pytest.raises(InvalidRasterError, match="CRS mismatch"):
            validate_sentinel2_l2a_raster(
                str(path),
                required_bands=(Sentinel2Band.B04,),
                expected_crs="EPSG:32643",
            )

    def test_other_projected_crs_accepted(self, tmp_path):
        """Other projected CRS (e.g., Web Mercator EPSG:3857) should be accepted."""
        path = tmp_path / "webmerc.tif"
        create_synthetic_sentinel2_l2a(str(path), crs=CRS.from_epsg(3857))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))
        assert raster.metadata.crs != ""


# =============================================================================
# Band Alignment Tests (10m/20m resolution handling)
# =============================================================================

class TestBandAlignment:
    """Tests for multi-resolution band alignment in spectral index calculations."""

    def test_ndvi_aligned_10m_bands(self, tmp_path):
        """NDVI with B08 and B04 both at 10m should work without resampling."""
        path = tmp_path / "ndvi_aligned.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        assert result.index == SpectralIndex.NDVI
        assert result.data.shape == (fixture["height"], fixture["width"])
        assert result.metadata.width == fixture["width"]
        assert result.metadata.height == fixture["height"]
        # Provenance should record reference band
        assert "reference_band" in result.provenance
        assert result.provenance["reference_band"] in ("B04", "B08", "B03", "B02")

    def test_ndwi_aligned_10m_bands(self, tmp_path):
        """NDWI with B03 and B08 both at 10m should work without resampling."""
        path = tmp_path / "ndwi_aligned.tif"
        fixture = create_synthetic_ndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_ndwi(raster)

        assert result.index == SpectralIndex.NDWI
        assert result.data.shape == (fixture["height"], fixture["width"])
        assert "reference_band" in result.provenance

    def test_mndwi_b03_10m_b11_20m_alignment(self, tmp_path):
        """MNDWI with B03 (10m) and B11 (20m) should align to 10m grid via bilinear resampling."""
        # Create synthetic data with known values at different resolutions
        width_10m, height_10m = 100, 100
        width_20m, height_20m = 50, 50

        # B03 (10m): water on left, land on right
        b03_10m = np.zeros((height_10m, width_10m), dtype=np.uint16)
        scale = 10000
        b03_10m[:, :50] = int(0.3 * scale)  # water: high green
        b03_10m[:, 50:] = int(0.15 * scale)  # land: lower green

        # B11 (20m): water on left, built-up on right
        b11_20m = np.zeros((height_20m, width_20m), dtype=np.uint16)
        b11_20m[:, :25] = int(0.02 * scale)  # water: low SWIR
        b11_20m[:, 25:] = int(0.3 * scale)  # built-up: high SWIR

        # Create a ValidatedRaster manually with multi-resolution bands
        from app.satellite.processing import (
            RasterMetadata, BandMetadata, ValidatedRaster, Sentinel2Band,
            Affine, CRS
        )
        from rasterio.transform import from_bounds

        crs = CRS.from_epsg(4326)
        west, south, east, north = 77.55, 12.95, 77.60, 13.00
        transform_10m = from_bounds(west, south, east, north, width_10m, height_10m)
        transform_20m = from_bounds(west, south, east, north, width_20m, height_20m)

        bands = {
            Sentinel2Band.B03: b03_10m,
            Sentinel2Band.B11: b11_20m,
        }
        band_metadata = {
            Sentinel2Band.B03: BandMetadata(
                shape=b03_10m.shape,
                transform=(transform_10m.a, transform_10m.b, transform_10m.c,
                           transform_10m.d, transform_10m.e, transform_10m.f),
                crs=crs.to_wkt(),
                nodata=0,
                dtype="uint16",
            ),
            Sentinel2Band.B11: BandMetadata(
                shape=b11_20m.shape,
                transform=(transform_20m.a, transform_20m.b, transform_20m.c,
                           transform_20m.d, transform_20m.e, transform_20m.f),
                crs=crs.to_wkt(),
                nodata=0,
                dtype="uint16",
            ),
        }
        ref_metadata = RasterMetadata(
            width=width_10m, height=height_10m,
            crs=crs.to_wkt(),
            transform=(transform_10m.a, transform_10m.b, transform_10m.c,
                       transform_10m.d, transform_10m.e, transform_10m.f),
            nodata=0, band_count=12,
            band_descriptions=tuple("" for _ in range(12)),
            dtype="uint16",
        )

        raster = ValidatedRaster(
            bands=bands,
            band_metadata=band_metadata,
            metadata=ref_metadata,
            source_path="synthetic_multires",
            validation_warnings=(),
        )

        result = calculate_mndwi(raster)

        # Output should be on 10m grid (reference band B03)
        assert result.data.shape == (height_10m, width_10m)
        assert result.metadata.width == width_10m
        assert result.metadata.height == height_10m
        assert result.provenance["reference_band"] == "B03"

        # Verify water region (left half) has high MNDWI
        water_mndwi = result.data[:, :50]
        assert np.all(np.isfinite(water_mndwi))
        # After bilinear upsampling of B11, water region should have MNDWI ~ 0.875
        np.testing.assert_allclose(water_mndwi.mean(), 0.875, rtol=0.1)

        # Verify built-up region (right half) has negative MNDWI
        builtup_mndwi = result.data[:, 50:]
        assert np.all(np.isfinite(builtup_mndwi))
        assert builtup_mndwi.mean() < 0

    def test_mndwi_b03_20m_b11_10m_alignment(self, tmp_path):
        """MNDWI with B03 (20m) and B11 (10m) should align to 10m grid (B11 as reference)."""
        width_10m, height_10m = 100, 100
        width_20m, height_20m = 50, 50

        # B03 at 20m
        b03_20m = np.zeros((height_20m, width_20m), dtype=np.uint16)
        scale = 10000
        b03_20m[:, :25] = int(0.3 * scale)
        b03_20m[:, 25:] = int(0.15 * scale)

        # B11 at 10m (reference)
        b11_10m = np.zeros((height_10m, width_10m), dtype=np.uint16)
        b11_10m[:, :50] = int(0.02 * scale)
        b11_10m[:, 50:] = int(0.3 * scale)

        from app.satellite.processing import (
            RasterMetadata, BandMetadata, ValidatedRaster, Sentinel2Band,
        )
        from rasterio.transform import from_bounds
        from rasterio.crs import CRS

        crs = CRS.from_epsg(4326)
        west, south, east, north = 77.55, 12.95, 77.60, 13.00
        transform_10m = from_bounds(west, south, east, north, width_10m, height_10m)
        transform_20m = from_bounds(west, south, east, north, width_20m, height_20m)

        bands = {
            Sentinel2Band.B03: b03_20m,
            Sentinel2Band.B11: b11_10m,
        }
        band_metadata = {
            Sentinel2Band.B03: BandMetadata(
                shape=b03_20m.shape,
                transform=(transform_20m.a, transform_20m.b, transform_20m.c,
                           transform_20m.d, transform_20m.e, transform_20m.f),
                crs=crs.to_wkt(), nodata=0, dtype="uint16",
            ),
            Sentinel2Band.B11: BandMetadata(
                shape=b11_10m.shape,
                transform=(transform_10m.a, transform_10m.b, transform_10m.c,
                           transform_10m.d, transform_10m.e, transform_10m.f),
                crs=crs.to_wkt(), nodata=0, dtype="uint16",
            ),
        }
        ref_metadata = RasterMetadata(
            width=width_10m, height=height_10m,
            crs=crs.to_wkt(),
            transform=(transform_10m.a, transform_10m.b, transform_10m.c,
                       transform_10m.d, transform_10m.e, transform_10m.f),
            nodata=0, band_count=12,
            band_descriptions=tuple("" for _ in range(12)),
            dtype="uint16",
        )

        raster = ValidatedRaster(
            bands=bands,
            band_metadata=band_metadata,
            metadata=ref_metadata,
            source_path="synthetic_multires",
            validation_warnings=(),
        )

        result = calculate_mndwi(raster)

        # Reference should be B11 (10m) since it's higher priority 10m band
        assert result.data.shape == (height_10m, width_10m)
        assert result.provenance["reference_band"] == "B11"

    def test_crs_mismatch_bands_raises(self, tmp_path):
        """Bands with different CRS should raise BandMismatchError."""
        from app.satellite.processing import (
            RasterMetadata, BandMetadata, ValidatedRaster, Sentinel2Band,
            BandMismatchError,
        )
        from rasterio.transform import from_bounds
        from rasterio.crs import CRS

        width, height = 100, 100
        crs1 = CRS.from_epsg(4326)
        crs2 = CRS.from_epsg(32643)
        west, south, east, north = 77.55, 12.95, 77.60, 13.00
        transform = from_bounds(west, south, east, north, width, height)

        bands = {
            Sentinel2Band.B03: np.ones((height, width), dtype=np.uint16) * 3000,
            Sentinel2Band.B11: np.ones((height, width), dtype=np.uint16) * 200,
        }
        band_metadata = {
            Sentinel2Band.B03: BandMetadata(
                shape=(height, width),
                transform=(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f),
                crs=crs1.to_wkt(), nodata=0, dtype="uint16",
            ),
            Sentinel2Band.B11: BandMetadata(
                shape=(height, width),
                transform=(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f),
                crs=crs2.to_wkt(), nodata=0, dtype="uint16",
            ),
        }
        ref_metadata = RasterMetadata(
            width=width, height=height, crs=crs1.to_wkt(),
            transform=(transform.a, transform.b, transform.c, transform.d, transform.e, transform.f),
            nodata=0, band_count=12, band_descriptions=tuple("" for _ in range(12)), dtype="uint16",
        )

        raster = ValidatedRaster(
            bands=bands, band_metadata=band_metadata, metadata=ref_metadata,
            source_path="synthetic_crs_mismatch", validation_warnings=(),
        )

        with pytest.raises(BandMismatchError):
            calculate_mndwi(raster)

    def test_identity_transform_raises(self, tmp_path):
        """Band with identity transform should raise BandMismatchError."""
        from app.satellite.processing import (
            RasterMetadata, BandMetadata, ValidatedRaster, Sentinel2Band,
            BandMismatchError, Affine,
        )
        from rasterio.crs import CRS

        width, height = 100, 100
        crs = CRS.from_epsg(4326)
        identity_transform = Affine.identity()
        valid_transform = Affine.translation(77.55, 12.95) * Affine.scale(0.0001, -0.0001)

        bands = {
            Sentinel2Band.B03: np.ones((height, width), dtype=np.uint16) * 3000,
            Sentinel2Band.B11: np.ones((height, width), dtype=np.uint16) * 200,
        }
        band_metadata = {
            Sentinel2Band.B03: BandMetadata(
                shape=(height, width),
                transform=(identity_transform.a, identity_transform.b, identity_transform.c,
                           identity_transform.d, identity_transform.e, identity_transform.f),
                crs=crs.to_wkt(), nodata=0, dtype="uint16",
            ),
            Sentinel2Band.B11: BandMetadata(
                shape=(height, width),
                transform=(valid_transform.a, valid_transform.b, valid_transform.c,
                           valid_transform.d, valid_transform.e, valid_transform.f),
                crs=crs.to_wkt(), nodata=0, dtype="uint16",
            ),
        }
        ref_metadata = RasterMetadata(
            width=width, height=height, crs=crs.to_wkt(),
            transform=(valid_transform.a, valid_transform.b, valid_transform.c,
                       valid_transform.d, valid_transform.e, valid_transform.f),
            nodata=0, band_count=12, band_descriptions=tuple("" for _ in range(12)), dtype="uint16",
        )

        raster = ValidatedRaster(
            bands=bands, band_metadata=band_metadata, metadata=ref_metadata,
            source_path="synthetic_identity", validation_warnings=(),
        )

        with pytest.raises(BandMismatchError, match="identity transform"):
            calculate_mndwi(raster)


# =============================================================================
# NDVI Calculation Tests
# =============================================================================

class TestNDVI:
    """Tests for NDVI calculation."""

    def test_ndvi_mathematical_correctness(self, tmp_path):
        path = tmp_path / "ndvi_test.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(
            str(path), required_bands=NDVI_BANDS
        )
        result = calculate_ndvi(raster)

        assert result.index == SpectralIndex.NDVI
        assert result.data.dtype == np.float32
        assert result.data.shape == (fixture["height"], fixture["width"])

        # Verify vegetation region (left third)
        veg_ndvi = result.data[:, :33]
        assert np.all(np.isfinite(veg_ndvi))
        np.testing.assert_allclose(veg_ndvi, fixture["expected_ndvi"][:, :33], rtol=1e-4)

        # Verify water region (middle third)
        water_ndvi = result.data[:, 33:66]
        assert np.all(np.isfinite(water_ndvi))
        np.testing.assert_allclose(water_ndvi, fixture["expected_ndvi"][:, 33:66], rtol=1e-4)

        # Verify soil region (right third)
        soil_ndvi = result.data[:, 66:]
        assert np.all(np.isfinite(soil_ndvi))
        np.testing.assert_allclose(soil_ndvi, fixture["expected_ndvi"][:, 66:], rtol=1e-4)

    def test_ndvi_range_clamped(self, tmp_path):
        """NDVI should be clamped to [-1, 1]."""
        path = tmp_path / "clamp_test.tif"
        # Create extreme values: B08=10000, B04=0 -> NDVI = 1.0
        # B08=0, B04=10000 -> NDVI = -1.0
        width, height = 20, 20
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)

        b08 = np.zeros((height, width), dtype=np.uint16)
        b04 = np.zeros((height, width), dtype=np.uint16)
        b08[:, :10] = 10000  # Max
        b04[:, 10:] = 10000  # Max

        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 12,
            "dtype": "uint16", "crs": crs, "transform": transform, "nodata": 0,
            "compress": "deflate", "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
                if band_enum == Sentinel2Band.B08:
                    data = b08
                elif band_enum == Sentinel2Band.B04:
                    data = b04
                else:
                    data = np.full((height, width), 5000, dtype=np.uint16)
                dst.write(data, band_idx)

        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        # Left half: NDVI = (10000 - 0) / (10000 + 0) = 1.0
        assert np.allclose(result.data[:, :10], 1.0, atol=1e-5)
        # Right half: NDVI = (0 - 10000) / (0 + 10000) = -1.0
        assert np.allclose(result.data[:, 10:], -1.0, atol=1e-5)

    def test_ndvi_zero_denominator_handling(self, tmp_path):
        """Zero denominator (B08 + B04 == 0) should produce NaN, not Inf."""
        path = tmp_path / "zerodiv_test.tif"
        create_synthetic_zerodiv_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        # Top half: valid denominator
        assert np.all(np.isfinite(result.data[:25, :]))
        # Bottom half: zero denominator -> NaN
        assert np.all(np.isnan(result.data[25:, :]))

        # Provenance should report zero denominator pixels
        assert result.provenance["zero_denominator_pixels"] > 0

    def test_ndvi_nodata_propagation(self, tmp_path):
        """NoData pixels should propagate to output as NaN."""
        path = tmp_path / "nodata_test.tif"
        create_synthetic_nodata_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        # NoData region (10:20, 10:20) should be NaN
        assert np.all(np.isnan(result.data[10:20, 10:20]))
        # Valid region should be finite
        assert np.all(np.isfinite(result.data[:10, :10]))
        assert np.all(np.isfinite(result.data[20:, 20:]))

        assert result.provenance["nodata_pixels"] > 0

    def test_ndvi_metadata_preservation(self, tmp_path):
        """Output metadata should match input."""
        path = tmp_path / "meta_test.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        assert result.metadata.width == fixture["width"]
        assert result.metadata.height == fixture["height"]
        assert result.metadata.crs != ""
        assert result.metadata.transform == (
            fixture["transform"].a, fixture["transform"].b, fixture["transform"].c,
            fixture["transform"].d, fixture["transform"].e, fixture["transform"].f,
        )

    def test_ndvi_provenance_completeness(self, tmp_path):
        """Provenance should contain all required fields."""
        path = tmp_path / "prov_test.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        prov = result.provenance
        assert prov["algorithm"] == "ndvi"
        assert prov["method_version"] == "sentinel2-l2a-ndvi-v1.0"
        assert prov["formula"] == "(B08 - B04) / (B08 + B04)"
        assert prov["bands_used"] == ["B08", "B04"]
        assert "computed_at" in prov
        assert "source_raster" in prov
        assert "nodata_pixels" in prov
        assert "zero_denominator_pixels" in prov


# =============================================================================
# NDWI Calculation Tests
# =============================================================================

class TestNDWI:
    """Tests for NDWI calculation (McFeeters 1996)."""

    def test_ndwi_mathematical_correctness(self, tmp_path):
        path = tmp_path / "ndwi_test.tif"
        fixture = create_synthetic_ndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_ndwi(raster)

        assert result.index == SpectralIndex.NDWI
        assert result.data.dtype == np.float32
        assert result.data.shape == (fixture["height"], fixture["width"])

        # Water region (left half): high NDWI
        water_ndwi = result.data[:, :50]
        assert np.all(np.isfinite(water_ndwi))
        np.testing.assert_allclose(water_ndwi, fixture["expected_ndwi"][:, :50], rtol=1e-4)

        # Land region (right half): negative NDWI
        land_ndwi = result.data[:, 50:]
        assert np.all(np.isfinite(land_ndwi))
        np.testing.assert_allclose(land_ndwi, fixture["expected_ndwi"][:, 50:], rtol=1e-4)

    def test_ndwi_zero_denominator(self, tmp_path):
        """Zero denominator (B03 + B08 == 0) should produce NaN."""
        width, height = 20, 20
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)

        b03 = np.zeros((height, width), dtype=np.uint16)
        b08 = np.zeros((height, width), dtype=np.uint16)
        b03[:10, :] = 1000
        b08[:10, :] = 1000
        # Bottom half: both zero

        path = tmp_path / "ndwi_zerodiv.tif"
        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 12,
            "dtype": "uint16", "crs": crs, "transform": transform, "nodata": 0,
            "compress": "deflate", "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
                if band_enum == Sentinel2Band.B03:
                    data = b03
                elif band_enum == Sentinel2Band.B08:
                    data = b08
                else:
                    data = np.full((height, width), 1000, dtype=np.uint16)
                dst.write(data, band_idx)

        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_ndwi(raster)

        assert np.all(np.isfinite(result.data[:10, :]))
        assert np.all(np.isnan(result.data[10:, :]))

    def test_ndwi_provenance(self, tmp_path):
        path = tmp_path / "ndwi_prov.tif"
        fixture = create_synthetic_ndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_ndwi(raster)

        prov = result.provenance
        assert prov["algorithm"] == "ndwi"
        assert prov["formula"] == "(B03 - B08) / (B03 + B08)"
        assert prov["bands_used"] == ["B03", "B08"]


# =============================================================================
# MNDWI Calculation Tests
# =============================================================================

class TestMNDWI:
    """Tests for MNDWI calculation (Xu 2006)."""

    def test_mndwi_mathematical_correctness(self, tmp_path):
        path = tmp_path / "mndwi_test.tif"
        fixture = create_synthetic_mndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=MNDWI_BANDS)
        result = calculate_mndwi(raster)

        assert result.index == SpectralIndex.MNDWI
        assert result.data.dtype == np.float32
        assert result.data.shape == (fixture["height"], fixture["width"])

        # Water region (left half): high MNDWI
        water_mndwi = result.data[:, :50]
        assert np.all(np.isfinite(water_mndwi))
        np.testing.assert_allclose(water_mndwi, fixture["expected_mndwi"][:, :50], rtol=1e-4)

        # Built-up region (right half): negative MNDWI
        builtup_mndwi = result.data[:, 50:]
        assert np.all(np.isfinite(builtup_mndwi))
        np.testing.assert_allclose(builtup_mndwi, fixture["expected_mndwi"][:, 50:], rtol=1e-4)

    def test_mndwi_zero_denominator(self, tmp_path):
        width, height = 20, 20
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)

        b03 = np.zeros((height, width), dtype=np.uint16)
        b11 = np.zeros((height, width), dtype=np.uint16)
        b03[:10, :] = 1000
        b11[:10, :] = 1000

        path = tmp_path / "mndwi_zerodiv.tif"
        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 12,
            "dtype": "uint16", "crs": crs, "transform": transform, "nodata": 0,
            "compress": "deflate", "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
                if band_enum == Sentinel2Band.B03:
                    data = b03
                elif band_enum == Sentinel2Band.B11:
                    data = b11
                else:
                    data = np.full((height, width), 1000, dtype=np.uint16)
                dst.write(data, band_idx)

        raster = validate_sentinel2_l2a_raster(str(path), required_bands=MNDWI_BANDS)
        result = calculate_mndwi(raster)

        assert np.all(np.isfinite(result.data[:10, :]))
        assert np.all(np.isnan(result.data[10:, :]))

    def test_mndwi_provenance(self, tmp_path):
        path = tmp_path / "mndwi_prov.tif"
        fixture = create_synthetic_mndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=MNDWI_BANDS)
        result = calculate_mndwi(raster)

        prov = result.provenance
        assert prov["algorithm"] == "mndwi"
        assert prov["formula"] == "(B03 - B11) / (B03 + B11)"
        assert prov["bands_used"] == ["B03", "B11"]


# =============================================================================
# Generic Spectral Index Dispatch Tests
# =============================================================================

class TestCalculateSpectralIndex:
    """Tests for the generic calculate_spectral_index dispatcher."""

    def test_dispatch_ndvi(self, tmp_path):
        path = tmp_path / "dispatch_ndvi.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_spectral_index(raster, SpectralIndex.NDVI)
        assert result.index == SpectralIndex.NDVI

    def test_dispatch_ndwi(self, tmp_path):
        path = tmp_path / "dispatch_ndwi.tif"
        fixture = create_synthetic_ndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_spectral_index(raster, SpectralIndex.NDWI)
        assert result.index == SpectralIndex.NDWI

    def test_dispatch_mndwi(self, tmp_path):
        path = tmp_path / "dispatch_mndwi.tif"
        fixture = create_synthetic_mndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=MNDWI_BANDS)
        result = calculate_spectral_index(raster, SpectralIndex.MNDWI)
        assert result.index == SpectralIndex.MNDWI

    def test_invalid_index_raises(self, tmp_path):
        path = tmp_path / "dispatch_err.tif"
        create_synthetic_sentinel2_l2a(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))
        with pytest.raises(ValueError, match="Unknown spectral index"):
            calculate_spectral_index(raster, "invalid_index")  # type: ignore


# =============================================================================
# GeoTIFF Read/Write Round-trip Tests
# =============================================================================

class TestGeoTIFFRoundTrip:
    """Tests for write_spectral_index_geotiff and read_spectral_index_geotiff."""

    def test_write_read_ndvi_preserves_data(self, tmp_path):
        path = tmp_path / "roundtrip_ndvi.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        output_path = tmp_path / "output_ndvi.tif"
        write_spectral_index_geotiff(result, str(output_path))

        # Read back
        read_result = read_spectral_index_geotiff(str(output_path))

        assert read_result.index == SpectralIndex.NDVI
        assert read_result.data.shape == result.data.shape
        # Compare finite values
        finite_mask = np.isfinite(result.data) & np.isfinite(read_result.data)
        np.testing.assert_allclose(
            result.data[finite_mask], read_result.data[finite_mask], rtol=1e-5
        )
        # Compare NaN locations
        np.testing.assert_array_equal(
            np.isnan(result.data), np.isnan(read_result.data)
        )

    def test_write_read_ndwi_preserves_data(self, tmp_path):
        path = tmp_path / "roundtrip_ndwi.tif"
        fixture = create_synthetic_ndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDWI_BANDS)
        result = calculate_ndwi(raster)

        output_path = tmp_path / "output_ndwi.tif"
        write_spectral_index_geotiff(result, str(output_path))
        read_result = read_spectral_index_geotiff(str(output_path))

        assert read_result.index == SpectralIndex.NDWI
        finite_mask = np.isfinite(result.data) & np.isfinite(read_result.data)
        np.testing.assert_allclose(
            result.data[finite_mask], read_result.data[finite_mask], rtol=1e-5
        )

    def test_write_read_mndwi_preserves_data(self, tmp_path):
        path = tmp_path / "roundtrip_mndwi.tif"
        fixture = create_synthetic_mndwi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=MNDWI_BANDS)
        result = calculate_mndwi(raster)

        output_path = tmp_path / "output_mndwi.tif"
        write_spectral_index_geotiff(result, str(output_path))
        read_result = read_spectral_index_geotiff(str(output_path))

        assert read_result.index == SpectralIndex.MNDWI
        finite_mask = np.isfinite(result.data) & np.isfinite(read_result.data)
        np.testing.assert_allclose(
            result.data[finite_mask], read_result.data[finite_mask], rtol=1e-5
        )

    def test_output_geotiff_has_correct_metadata(self, tmp_path):
        path = tmp_path / "meta_out.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        output_path = tmp_path / "output_meta.tif"
        write_spectral_index_geotiff(result, str(output_path))

        with rasterio.open(str(output_path)) as src:
            assert src.width == fixture["width"]
            assert src.height == fixture["height"]
            assert src.crs.to_epsg() == 4326
            assert src.transform.almost_equals(fixture["transform"])
            assert src.count == 1
            assert src.dtypes[0] == "float32"
            assert np.isnan(src.nodata) or src.nodata is None
            desc = src.descriptions[0]
            assert SYNTHETIC_TEST_DATA_LABEL in desc
            assert "NDVI" in desc

    def test_output_provenance_in_tags(self, tmp_path):
        path = tmp_path / "tag_test.tif"
        fixture = create_synthetic_ndvi_test_raster(str(path))
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=NDVI_BANDS)
        result = calculate_ndvi(raster)

        output_path = tmp_path / "output_tags.tif"
        write_spectral_index_geotiff(result, str(output_path))

        with rasterio.open(str(output_path)) as src:
            tags = src.tags(1)
            assert tags.get("algorithm") == "ndvi"
            assert tags.get("method_version") == "sentinel2-l2a-ndvi-v1.0"
            assert "computed_at" in tags


# =============================================================================
# Invalid Input Tests
# =============================================================================

class TestInvalidInputs:
    """Tests for proper error handling on invalid inputs."""

    def test_missing_b04_raises_missing_band(self, tmp_path):
        path = tmp_path / "no_b04.tif"
        # Create raster with only 3 bands
        width, height = 50, 50
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)
        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 3,
            "dtype": "uint16", "crs": crs, "transform": transform, "nodata": 0,
            "compress": "deflate", "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for i in range(1, 4):
                dst.write(np.ones((height, width), dtype=np.uint16), i)

        with pytest.raises(MissingBandError, match="B04"):
            validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B04,))

    def test_missing_b08_raises_missing_band(self, tmp_path):
        path = tmp_path / "no_b08.tif"
        width, height = 50, 50
        crs = CRS.from_epsg(4326)
        transform = from_bounds(77.55, 12.95, 77.60, 13.00, width, height)
        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 7,
            "dtype": "uint16", "crs": crs, "transform": transform, "nodata": 0,
            "compress": "deflate", "tiled": True,
        }
        with rasterio.open(str(path), "w", **profile) as dst:
            for i in range(1, 8):
                dst.write(np.ones((height, width), dtype=np.uint16), i)

        with pytest.raises(MissingBandError, match="B08"):
            validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B08,))

    def test_ndvi_missing_b04_raises(self, tmp_path):
        path = tmp_path / "ndvi_no_b04.tif"
        create_synthetic_sentinel2_l2a(str(path), band_values={
            Sentinel2Band.B08: np.ones((100, 100), dtype=np.uint16) * 5000,
        })
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B08,))
        with pytest.raises(MissingBandError, match="B04"):
            calculate_ndvi(raster)

    def test_ndwi_missing_b03_raises(self, tmp_path):
        path = tmp_path / "ndwi_no_b03.tif"
        create_synthetic_sentinel2_l2a(str(path), band_values={
            Sentinel2Band.B08: np.ones((100, 100), dtype=np.uint16) * 5000,
        })
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B08,))
        with pytest.raises(MissingBandError, match="B03"):
            calculate_ndwi(raster)

    def test_mndwi_missing_b11_raises(self, tmp_path):
        path = tmp_path / "mndwi_no_b11.tif"
        create_synthetic_sentinel2_l2a(str(path), band_values={
            Sentinel2Band.B03: np.ones((100, 100), dtype=np.uint16) * 5000,
        })
        raster = validate_sentinel2_l2a_raster(str(path), required_bands=(Sentinel2Band.B03,))
        with pytest.raises(MissingBandError, match="B11"):
            calculate_mndwi(raster)


# =============================================================================
# Deterministic Fixture Validation Tests
# =============================================================================

class TestSyntheticFixtureValidation:
    """Validate that synthetic fixtures produce expected independent calculations."""

    def test_ndvi_independent_calculation(self):
        """Verify NDVI calculation against independent numpy computation."""
        # Simple 3x3 test case
        b08 = np.array([
            [8000, 8000, 8000],
            [8000, 0, 8000],
            [8000, 8000, 8000],
        ], dtype=np.float32) / 10000.0
        b04 = np.array([
            [1000, 1000, 1000],
            [1000, 0, 1000],
            [1000, 1000, 1000],
        ], dtype=np.float32) / 10000.0

        # Independent calculation
        expected = (b08 - b04) / (b08 + b04)
        expected[1, 1] = np.nan  # zero denominator

        # Our function
        num = b08 * 10000
        den = b04 * 10000
        nodata_mask = np.zeros_like(b08, dtype=bool)
        result = _safe_divide(num - den, num + den, nodata_mask)
        result = np.clip(result, -1.0, 1.0)

        np.testing.assert_allclose(result, expected, equal_nan=True)

    def test_ndwi_independent_calculation(self):
        b03 = np.array([[3000, 1500], [3000, 1500]], dtype=np.float32) / 10000.0
        b08 = np.array([[500, 4000], [500, 4000]], dtype=np.float32) / 10000.0
        expected = (b03 - b08) / (b03 + b08)

        num = b03 * 10000
        den = b08 * 10000
        nodata_mask = np.zeros_like(b03, dtype=bool)
        result = _safe_divide(num - den, num + den, nodata_mask)
        result = np.clip(result, -1.0, 1.0)

        np.testing.assert_allclose(result, expected)

    def test_mndwi_independent_calculation(self):
        b03 = np.array([[3000, 1500], [3000, 1500]], dtype=np.float32) / 10000.0
        b11 = np.array([[200, 3000], [200, 3000]], dtype=np.float32) / 10000.0
        expected = (b03 - b11) / (b03 + b11)

        num = b03 * 10000
        den = b11 * 10000
        nodata_mask = np.zeros_like(b03, dtype=bool)
        result = _safe_divide(num - den, num + den, nodata_mask)
        result = np.clip(result, -1.0, 1.0)

        np.testing.assert_allclose(result, expected)


# =============================================================================
# Band Mapping Tests
# =============================================================================

class TestBandMapping:
    """Tests for Sentinel-2 L2A band mapping correctness."""

    def test_band_map_completeness(self):
        """All Sentinel2Band values should have a mapping."""
        for band in Sentinel2Band:
            assert band in SENTINEL2_L2A_BAND_MAP
            idx = SENTINEL2_L2A_BAND_MAP[band]
            assert 1 <= idx <= 12

    def test_band_map_uniqueness(self):
        """Band indices should be unique."""
        indices = list(SENTINEL2_L2A_BAND_MAP.values())
        assert len(indices) == len(set(indices))

    def test_required_band_indices(self):
        """Key bands should have correct standard indices."""
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B02] == 2  # Blue
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B03] == 3  # Green
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B04] == 4  # Red
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B08] == 8  # NIR
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B11] == 11  # SWIR1
        assert SENTINEL2_L2A_BAND_MAP[Sentinel2Band.B12] == 12  # SWIR2

    def test_index_band_lists(self):
        """Spectral index band lists should reference valid bands."""
        for band in NDVI_BANDS:
            assert band in SENTINEL2_L2A_BAND_MAP
        for band in NDWI_BANDS:
            assert band in SENTINEL2_L2A_BAND_MAP
        for band in MNDWI_BANDS:
            assert band in SENTINEL2_L2A_BAND_MAP


# =============================================================================
# Main entry point for manual testing
# =============================================================================

if __name__ == "__main__":
    # Allow running as a script for quick validation
    import sys
    sys.exit(pytest.main([__file__, "-v", "--tb=short"]))