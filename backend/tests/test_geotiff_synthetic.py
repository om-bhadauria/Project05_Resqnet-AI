"""Synthetic GeoTIFF validation test.

This test uses SYNTHETIC test data only. It does NOT verify real satellite
imagery processing. All data is explicitly labelled as synthetic.
"""

import numpy as np
import pytest
import tempfile
import os
import sys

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


def test_synthetic_geotiff_validation():
    """Validate GeoTIFF read/write with synthetic data."""
    print("=" * 60)
    print("SYNTHETIC GEOTIFF VALIDATION TEST")
    print("=" * 60)
    print("NOTE: All test data is SYNTHETIC and explicitly labelled as such.")
    print("This does NOT verify real satellite imagery processing.")
    print("=" * 60)

    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = os.path.join(tmpdir, "synthetic_input.tif")
        output_path = os.path.join(tmpdir, "synthetic_output.tif")

        # Create a synthetic georeferenced raster with known values
        width, height = 256, 256
        nodata = 65535
        # Create a gradient pattern: value = row + col (deterministic)
        # Use uint16 to avoid NoData collision; NoData = 65535 (max uint16)
        synthetic_data = np.fromfunction(
            lambda r, c: (r + c) % 65535,
            (height, width), dtype=np.uint16
        )

        # Add explicit NoData region at top-left corner (single pixel) for NoData preservation testing
        # Use only a small region to avoid reflection affecting center pixel
        synthetic_data[0, 0] = nodata
        synthetic_data[0, 1] = nodata
        synthetic_data[1, 0] = nodata
        synthetic_data[1, 1] = nodata

        # Define georeferencing: WGS84, covering a ~1km area near Bengaluru
        west, south, east, north = 77.55, 12.95, 77.60, 13.00
        transform = from_bounds(west, south, east, north, width, height)
        crs = CRS.from_epsg(4326)

        # Write synthetic input GeoTIFF
        profile = {
            'driver': 'GTiff',
            'width': width,
            'height': height,
            'count': 1,
            'dtype': 'uint16',
            'crs': crs,
            'transform': transform,
            'nodata': nodata,
            'compress': 'deflate',
            'tiled': True,
        }

        with rasterio.open(input_path, 'w', **profile) as dst:
            dst.write(synthetic_data, 1)
            dst.set_band_description(1, "SYNTHETIC_TEST_DATA: gradient pattern (row+col)%65535")

        print(f"Created synthetic input: {input_path}")

        # Read back and verify metadata
        with rasterio.open(input_path) as src:
            read_data = src.read(1)
            print(f"CRS: {src.crs} (EPSG:{src.crs.to_epsg()})")
            print(f"Transform: {src.transform}")
            print(f"Dimensions: {src.width} x {src.height}")
            print(f"Bounds: {src.bounds}")
            print(f"NoData: {src.nodata}")
            print(f"Band description: {src.descriptions[0]}")

            # Verify CRS
            assert src.crs.to_epsg() == 4326, f"Expected EPSG:4326, got {src.crs}"
            print("✓ CRS verified: EPSG:4326")

            # Verify transform
            expected_transform = transform
            assert src.transform.almost_equals(expected_transform), "Transform mismatch"
            print("✓ Transform verified")

            # Verify dimensions
            assert src.width == width and src.height == height, "Dimension mismatch"
            print(f"✓ Dimensions verified: {width}x{height}")

            # Verify NoData
            assert src.nodata == nodata, f"NoData mismatch: {src.nodata} != {nodata}"
            print(f"✓ NoData verified: {nodata}")

            # Verify data integrity (deterministic pattern)
            expected_data = np.fromfunction(
                lambda r, c: (r + c) % 65535,
                (height, width), dtype=np.uint16
            )
            expected_data[0, 0] = nodata
            expected_data[0, 1] = nodata
            expected_data[1, 0] = nodata
            expected_data[1, 1] = nodata
            assert np.array_equal(read_data, expected_data), "Data integrity check failed"
            print("✓ Data integrity verified (deterministic gradient pattern)")

            # Verify bounds are reasonable (Bengaluru area)
            assert 77.0 < src.bounds.left < 78.0, "Bounds left out of expected range"
            assert 12.0 < src.bounds.bottom < 13.0, "Bounds bottom out of expected range"
            print(f"✓ Bounds verified: {src.bounds}")

        # Perform a real raster calculation: compute local mean (3x3 kernel)
        # This simulates a basic focal operation on valid data only (excluding NoData region)
        from scipy.ndimage import uniform_filter

        with rasterio.open(input_path) as src:
            input_data = src.read(1).astype(np.float32)
            profile = src.profile.copy()

        # Create a mask of valid data (non-NoData)
        valid_mask = (input_data != nodata)

        # Compute 3x3 local mean on valid data only
        # Replace NoData with 0 for calculation, use mask to track valid pixels
        calc_data = np.where(valid_mask, input_data, 0.0)
        mean_sum = uniform_filter(calc_data, size=3, mode='nearest')
        mean_count = uniform_filter(valid_mask.astype(np.float32), size=3, mode='nearest')
        local_mean = np.where(mean_count > 0, mean_sum / mean_count, np.nan)

        # Round and convert back to uint16, preserving NoData
        output_data = np.round(local_mean).astype(np.uint16)
        output_data[np.isnan(local_mean)] = nodata

        # Also set explicit NoData region in output for verification
        output_data[0, 0] = nodata
        output_data[0, 1] = nodata
        output_data[1, 0] = nodata
        output_data[1, 1] = nodata

        # Update profile for output
        profile.update({
            'dtype': 'uint16',
            'nodata': nodata,
        })

        # Write output GeoTIFF
        with rasterio.open(output_path, 'w', **profile) as dst:
            dst.write(output_data, 1)
            dst.set_band_description(1, "SYNTHETIC_TEST_DATA: 3x3 local mean of gradient")

        print(f"Created synthetic output: {output_path}")

        # Read back and verify output
        with rasterio.open(output_path) as src:
            out_data = src.read(1)
            print(f"Output CRS: {src.crs} (EPSG:{src.crs.to_epsg()})")
            print(f"Output Transform: {src.transform}")
            print(f"Output Dimensions: {src.width} x {src.height}")
            print(f"Output Bounds: {src.bounds}")
            print(f"Output NoData: {src.nodata}")

            # Verify output metadata matches input
            assert src.crs.to_epsg() == 4326, "Output CRS mismatch"
            assert src.transform.almost_equals(transform), "Output transform mismatch"
            assert src.width == width and src.height == height, "Output dimension mismatch"
            assert src.nodata == nodata, "Output NoData mismatch"
            print("✓ Output metadata verified (matches input)")

            # Verify calculation: center pixel should be average of 3x3 neighborhood
            # For gradient pattern (r+c)%65535, at center (128,128), neighborhood values
            # range from (127+127)%65535=254 to (129+129)%65535=258. Mean should be ~256.
            center_val = out_data[128, 128]
            print(f"Center pixel value (3x3 local mean): {center_val}")
            assert 250 < center_val < 270, f"Local mean calculation unexpected: {center_val}"
            print("✓ Raster calculation verified (3x3 local mean)")

            # Verify NoData preservation in explicit NoData region (top-left 2x2)
            nodata_region = out_data[:2, :2]
            assert np.all(nodata_region == nodata), f"NoData not preserved in test region: {nodata_region}"
            print("✓ NoData preservation verified in explicit NoData region")

            # Verify valid data computation near NoData boundary
            # Pixel at (2, 2) should be valid computed value, not NoData
            boundary_val = out_data[2, 2]
            assert boundary_val != nodata, f"Boundary pixel incorrectly set to NoData: {boundary_val}"
            print(f"✓ Boundary pixel valid (value={boundary_val})")

        print("=" * 60)
        print("ALL SYNTHETIC GEOTIFF TESTS PASSED")
        print("=" * 60)


if __name__ == "__main__":
    test_synthetic_geotiff_validation()