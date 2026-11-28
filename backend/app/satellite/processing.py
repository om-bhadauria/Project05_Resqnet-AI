"""Sentinel-2 L2A raster processing foundation.

This module provides validated GeoTIFF input handling and mathematically correct
spectral index calculations for Sentinel-2 Level-2A products. All processing is
deterministic, preserves geospatial metadata, and handles edge cases explicitly.

No live satellite data is accessed. All tests use SYNTHETIC_TEST_DATA fixtures.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Literal
import warnings

import numpy as np

try:
    import rasterio
    from rasterio.crs import CRS
    from rasterio.transform import Affine
    from rasterio.warp import Resampling, reproject
    RASTERIO_AVAILABLE = True
except ImportError:  # pragma: no cover - Windows may block GDAL
    rasterio = None  # type: ignore
    CRS = None  # type: ignore
    Affine = None  # type: ignore
    Resampling = None  # type: ignore
    reproject = None  # type: ignore
    RASTERIO_AVAILABLE = False


class Sentinel2Band(str, Enum):
    """Sentinel-2 L2A band identifiers (10 m, 20 m, and 60 m resolution bands)."""

    B01 = "B01"  # Coastal aerosol, 60 m
    B02 = "B02"  # Blue, 10 m
    B03 = "B03"  # Green, 10 m
    B04 = "B04"  # Red, 10 m
    B05 = "B05"  # Vegetation Red Edge 1, 20 m
    B06 = "B06"  # Vegetation Red Edge 2, 20 m
    B07 = "B07"  # Vegetation Red Edge 3, 20 m
    B08 = "B08"  # NIR, 10 m
    B8A = "B8A"  # Narrow NIR, 20 m
    B09 = "B09"  # Water vapour, 60 m
    B11 = "B11"  # SWIR 1, 20 m
    B12 = "B12"  # SWIR 2, 20 m
    SCL = "SCL"  # Scene Classification Layer, 20 m (or 60m in some products)


# Band indices for Sentinel-2 L2A GeoTIFF (1-based as stored in typical products)
# Note: SCL is typically band 13 in some products or separate file; here we map it to 13
# for synthetic test purposes. Real products may store SCL separately.
SENTINEL2_L2A_BAND_MAP: dict[Sentinel2Band, int] = {
    Sentinel2Band.B01: 1,
    Sentinel2Band.B02: 2,
    Sentinel2Band.B03: 3,
    Sentinel2Band.B04: 4,
    Sentinel2Band.B05: 5,
    Sentinel2Band.B06: 6,
    Sentinel2Band.B07: 7,
    Sentinel2Band.B08: 8,
    Sentinel2Band.B8A: 9,
    Sentinel2Band.B09: 10,
    Sentinel2Band.B11: 11,
    Sentinel2Band.B12: 12,
    Sentinel2Band.SCL: 13,
}

# Bands required for spectral indices
NDVI_BANDS = (Sentinel2Band.B08, Sentinel2Band.B04)
NDWI_BANDS = (Sentinel2Band.B03, Sentinel2Band.B08)
MNDWI_BANDS = (Sentinel2Band.B03, Sentinel2Band.B11)


class ProcessingError(Exception):
    """Base exception for raster processing failures."""

    def __init__(self, message: str, *, category: str = "processing_error") -> None:
        super().__init__(message)
        self.category = category
        self.detail = message


class InvalidRasterError(ProcessingError):
    """Raised when raster input fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, category="invalid_raster")


class MissingBandError(ProcessingError):
    """Raised when a required band is not present in the raster."""

    def __init__(self, message: str) -> None:
        super().__init__(message, category="missing_band")


class BandMismatchError(ProcessingError):
    """Raised when band dimensions or metadata are incompatible."""

    def __init__(self, message: str) -> None:
        super().__init__(message, category="band_mismatch")


class SpectralIndex(str, Enum):
    """Supported spectral indices."""

    NDVI = "ndvi"
    NDWI = "ndwi"
    MNDWI = "mndwi"


class ChangeIndex(str, Enum):
    """Supported change detection indices."""

    NDVI = "ndvi_change"
    NDWI = "ndwi_change"
    MNDWI = "mndwi_change"


class SCLClass(int, Enum):
    """Sentinel-2 Scene Classification Layer (SCL) class values.
    
    Per ESA Sentinel-2 L2A Product Specification:
    0: NO_DATA
    1: SATURATED_OR_DEFECTIVE
    2: DARK_AREA_PIXELS
    3: CLOUD_SHADOWS
    4: VEGETATION
    5: NOT_VEGETATED
    6: WATER
    7: UNCLASSIFIED
    8: CLOUD_MEDIUM_PROBABILITY
    9: CLOUD_HIGH_PROBABILITY
    10: THIN_CIRRUS
    11: SNOW_ICE
    """
    NO_DATA = 0
    SATURATED_OR_DEFECTIVE = 1
    DARK_AREA_PIXELS = 2
    CLOUD_SHADOWS = 3
    VEGETATION = 4
    NOT_VEGETATED = 5
    WATER = 6
    UNCLASSIFIED = 7
    CLOUD_MEDIUM_PROBABILITY = 8
    CLOUD_HIGH_PROBABILITY = 9
    THIN_CIRRUS = 10
    SNOW_ICE = 11


class MaskType(str, Enum):
    """Types of masks that can be generated from SCL."""
    CLOUD = "cloud"
    CLOUD_SHADOW = "cloud_shadow"
    CIRRUS = "cirrus"
    WATER = "water"
    SNOW_ICE = "snow_ice"
    VALID_SURFACE = "valid_surface"  # Clear land pixels (vegetation, not_vegetated)
    INVALID = "invalid"  # No data, saturated, dark, unclassified


@dataclass(frozen=True)
class RasterMetadata:
    """Immutable geospatial metadata preserved through processing."""

    width: int
    height: int
    crs: str  # WKT or EPSG code
    transform: tuple[float, float, float, float, float, float]  # Affine transform (a, b, c, d, e, f)
    nodata: float | None
    band_count: int
    band_descriptions: tuple[str, ...]
    dtype: str

    @classmethod
    def from_rasterio(cls, src: "rasterio.io.DatasetReader") -> RasterMetadata:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        descriptions = src.descriptions
        if descriptions is None:
            descriptions = tuple("" for _ in range(src.count))
        return cls(
            width=src.width,
            height=src.height,
            crs=src.crs.to_wkt() if src.crs else "",
            transform=(
                src.transform.a,
                src.transform.b,
                src.transform.c,
                src.transform.d,
                src.transform.e,
                src.transform.f,
            ),
            nodata=src.nodata,
            band_count=src.count,
            band_descriptions=descriptions,
            dtype=str(src.dtypes[0]) if src.dtypes else "unknown",
        )

    def to_affine(self) -> Affine:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return Affine(*self.transform)

    def to_crs(self) -> CRS:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return CRS.from_user_input(self.crs) if self.crs else CRS.from_epsg(4326)


@dataclass(frozen=True)
class SpectralIndexResult:
    """Result of a spectral index computation."""

    index: SpectralIndex
    data: np.ndarray  # float32, same dimensions as input
    metadata: RasterMetadata
    provenance: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.data.dtype != np.float32:
            raise ValueError("Spectral index data must be float32")
        if self.data.ndim != 2:
            raise ValueError("Spectral index data must be 2D")
        expected_shape = (self.metadata.height, self.metadata.width)
        if self.data.shape != expected_shape:
            raise ValueError(
                f"Data shape {self.data.shape} does not match metadata {expected_shape}"
            )


@dataclass(frozen=True)
class ChangeDetectionResult:
    """Result of a baseline vs event change detection computation."""

    index: ChangeIndex
    data: np.ndarray  # float32, change data (event - baseline)
    metadata: RasterMetadata
    provenance: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.data.dtype != np.float32:
            raise ValueError("Change detection data must be float32")
        if self.data.ndim != 2:
            raise ValueError("Change detection data must be 2D")
        expected_shape = (self.metadata.height, self.metadata.width)
        if self.data.shape != expected_shape:
            raise ValueError(
                f"Data shape {self.data.shape} does not match metadata {expected_shape}"
            )


@dataclass(frozen=True)
class MaskResult:
    """Result of a mask computation from SCL."""

    mask_type: MaskType
    data: np.ndarray  # bool, True = masked (cloud, shadow, water, etc.)
    metadata: RasterMetadata
    provenance: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.data.dtype != bool:
            raise ValueError("Mask data must be boolean")
        if self.data.ndim != 2:
            raise ValueError("Mask data must be 2D")
        expected_shape = (self.metadata.height, self.metadata.width)
        if self.data.shape != expected_shape:
            raise ValueError(
                f"Data shape {self.data.shape} does not match metadata {expected_shape}"
            )


@dataclass(frozen=True)
class BandMetadata:
    """Per-band geospatial metadata for multi-resolution support."""

    shape: tuple[int, int]  # (height, width)
    transform: tuple[float, float, float, float, float, float]  # Affine (a, b, c, d, e, f)
    crs: str  # WKT
    nodata: float | None
    dtype: str
    nodata_val: float | None = None  # Per-band NoData value from rasterio nodatavals

    def to_affine(self) -> Affine:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return Affine(*self.transform)

    def to_crs(self) -> CRS:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return CRS.from_user_input(self.crs) if self.crs else CRS.from_epsg(4326)


@dataclass(frozen=True)
class ValidatedRaster:
    """A validated Sentinel-2 L2A raster with loaded band data.

    Supports multi-resolution bands (10m, 20m, 60m) by storing per-band metadata.
    """

    bands: dict[Sentinel2Band, np.ndarray]  # uint16 or float32, shape varies per band
    band_metadata: dict[Sentinel2Band, BandMetadata]  # Per-band geospatial info
    metadata: RasterMetadata  # Reference metadata (typically 10m grid)
    source_path: str
    validation_warnings: tuple[str, ...] = ()

    def get_band(self, band: Sentinel2Band) -> np.ndarray:
        """Get band data, raising if missing."""
        if band not in self.bands:
            raise MissingBandError(f"Required band {band.value} not present in raster")
        return self.bands[band]

    def has_band(self, band: Sentinel2Band) -> bool:
        return band in self.bands

    def get_band_metadata(self, band: Sentinel2Band) -> BandMetadata:
        """Get per-band metadata, raising if missing."""
        if band not in self.band_metadata:
            raise MissingBandError(f"Band {band.value} metadata not present")
        return self.band_metadata[band]


def _require_rasterio() -> None:
    if not RASTERIO_AVAILABLE:
        raise ProcessingError(
            "Rasterio/GDAL is not available. On Windows, Application Control may block "
            "native DLL loading. Run tests in the Linux GitHub Actions workflow.",
            category="dependency_missing",
        )


def validate_sentinel2_l2a_raster(
    path: str,
    *,
    required_bands: tuple[Sentinel2Band, ...] = (),
    expected_crs: str | None = None,
    min_dimensions: tuple[int, int] = (1, 1),
) -> ValidatedRaster:
    """Open and validate a Sentinel-2 L2A GeoTIFF.

    Args:
        path: Path to the GeoTIFF file.
        required_bands: Bands that must be present (by Sentinel2Band enum).
        expected_crs: Expected CRS (EPSG code or WKT). If None, accepts any valid
            geographic or projected CRS (including UTM zones). If provided,
            validates exact match.
        min_dimensions: Minimum (width, height) in pixels.

    Returns:
        ValidatedRaster with loaded band data and metadata.

    Raises:
        InvalidRasterError: If raster fails validation (missing/invalid CRS,
            dimension mismatch, transform issues).
        MissingBandError: If a required band is not present.
        BandMismatchError: If band dimensions are inconsistent.
    """
    _require_rasterio()

    warnings_list: list[str] = []

    with rasterio.open(path) as src:
        # Validate dimensions
        if src.width < min_dimensions[0] or src.height < min_dimensions[1]:
            raise InvalidRasterError(
                f"Raster dimensions {src.width}x{src.height} below minimum {min_dimensions}"
            )

        # Validate CRS
        if src.crs is None:
            raise InvalidRasterError("Raster has no CRS defined")

        # Validate CRS is a known/valid coordinate reference system
        try:
            _ = src.crs.to_wkt()
        except Exception as e:
            raise InvalidRasterError(f"Raster has invalid CRS: {e}")

        if expected_crs is not None:
            expected = CRS.from_string(expected_crs)
            if not src.crs.equals(expected):
                raise InvalidRasterError(
                    f"CRS mismatch: expected {expected_crs}, got {src.crs}"
                )
        else:
            # Accept any valid geographic or projected CRS (including UTM).
            # Log the detected CRS for provenance.
            warnings_list.append(f"CRS accepted: {src.crs.to_epsg() or 'WKT'}")

        # Validate transform
        if src.transform.is_identity:
            warnings_list.append("Raster transform is identity; geolocation may be incorrect")

        # Validate transform
        if src.transform.is_identity:
            warnings_list.append("Raster transform is identity; geolocation may be incorrect")

        # Validate band count
        if src.count < 1:
            raise InvalidRasterError("Raster has no bands")

        # Load all bands with per-band metadata (supports multi-resolution)
        bands: dict[Sentinel2Band, np.ndarray] = {}
        band_metadata: dict[Sentinel2Band, BandMetadata] = {}

        for band_enum, band_idx in SENTINEL2_L2A_BAND_MAP.items():
            if band_idx > src.count:
                continue

            data = src.read(band_idx)
            if data.ndim != 2:
                warnings_list.append(
                    f"Band {band_enum.value} has unexpected dimensions: {data.shape}, skipping"
                )
                continue

            # Get per-band transform and CRS (may differ in multi-resolution GeoTIFFs)
            band_transform = src.transforms[band_idx - 1] if hasattr(src, 'transforms') and src.transforms else src.transform
            band_crs = src.crs

            per_band_nodata = None
            if src.nodatavals and band_idx - 1 < len(src.nodatavals):
                per_band_nodata = src.nodatavals[band_idx - 1]

            band_meta = BandMetadata(
                shape=data.shape,
                transform=(
                    band_transform.a, band_transform.b, band_transform.c,
                    band_transform.d, band_transform.e, band_transform.f
                ),
                crs=band_crs.to_wkt() if band_crs else "",
                nodata=src.nodata,
                dtype=str(src.dtypes[band_idx - 1]) if src.dtypes else "unknown",
                nodata_val=per_band_nodata,
            )

            bands[band_enum] = data
            band_metadata[band_enum] = band_meta

            # Check if required band has unexpected shape (will need alignment)
            if band_enum in required_bands and data.shape != (src.height, src.width):
                warnings_list.append(
                    f"Required band {band_enum.value} has shape {data.shape} "
                    f"different from reference {src.height}x{src.width}; alignment will be needed"
                )

        metadata = RasterMetadata.from_rasterio(src)

    # Verify all required bands are present
    for band in required_bands:
        if band not in bands:
            raise MissingBandError(f"Required band {band.value} not present in raster (band index {SENTINEL2_L2A_BAND_MAP[band]} exceeds file band count or was skipped)")

    return ValidatedRaster(
        bands=bands,
        band_metadata=band_metadata,
        metadata=metadata,
        source_path=path,
        validation_warnings=tuple(warnings_list),
    )


def _safe_divide(
    numerator: np.ndarray,
    denominator: np.ndarray,
    nodata_mask: np.ndarray,
) -> np.ndarray:
    """Compute numerator/denominator safely, handling zeros and NoData.

    Returns float32 array with:
    - Valid computation where denominator != 0 and not NoData
    - NaN where denominator == 0 (but not NoData)
    - NoData value where input was NoData
    """
    result = np.full_like(numerator, np.nan, dtype=np.float32)
    valid = ~nodata_mask & (denominator != 0)
    result[valid] = (numerator[valid] / denominator[valid]).astype(np.float32)
    # NoData locations remain NaN (will be set to output nodata on write)
    return result


def _compute_nodata_mask(
    bands: dict[Sentinel2Band, np.ndarray],
    band_nodata_vals: dict[Sentinel2Band, float | None],
) -> np.ndarray:
    """Compute combined NoData mask from all bands using per-band NoData values.

    A pixel is masked as NoData if ANY band has a NoData value at that pixel.
    Per-band NoData values are respected from rasterio.nodatavals.
    NaN/Inf in bands are always masked.
    """
    if not bands:
        return np.zeros((1, 1), dtype=bool)

    # Get shape from first band
    first_band = next(iter(bands.values()))
    nodata_mask = np.zeros(first_band.shape, dtype=bool)

    # Check each band against its own NoData value
    for band, band_data in bands.items():
        band_nodata = band_nodata_vals.get(band)
        if band_nodata is not None and np.isfinite(band_nodata):
            # Explicit per-band NoData value: mask pixels equal to it
            nodata_mask |= (band_data == band_nodata)
        # Always mask NaN/Inf regardless of NoData value
        nodata_mask |= ~np.isfinite(band_data)

    return nodata_mask


# SCL class groupings for mask generation
_SCL_CLOUD_CLASSES = {
    SCLClass.CLOUD_MEDIUM_PROBABILITY,
    SCLClass.CLOUD_HIGH_PROBABILITY,
}
_SCL_CIRRUS_CLASSES = {
    SCLClass.THIN_CIRRUS,
}
_SCL_CLOUD_SHADOW_CLASSES = {
    SCLClass.CLOUD_SHADOWS,
}
_SCL_WATER_CLASSES = {
    SCLClass.WATER,
}
_SCL_SNOW_ICE_CLASSES = {
    SCLClass.SNOW_ICE,
}
_SCL_VALID_SURFACE_CLASSES = {
    SCLClass.VEGETATION,
    SCLClass.NOT_VEGETATED,
}
_SCL_INVALID_CLASSES = {
    SCLClass.NO_DATA,
    SCLClass.SATURATED_OR_DEFECTIVE,
    SCLClass.DARK_AREA_PIXELS,
    SCLClass.UNCLASSIFIED,
}


def _compute_scl_mask(
    scl_data: np.ndarray,
    mask_type: MaskType,
) -> np.ndarray:
    """Compute a boolean mask from SCL data for the given mask type.
    
    Args:
        scl_data: SCL band data (integer class values).
        mask_type: Type of mask to compute.
        
    Returns:
        Boolean array where True = pixel matches the mask type.
    """
    if mask_type == MaskType.CLOUD:
        target_classes = _SCL_CLOUD_CLASSES
    elif mask_type == MaskType.CIRRUS:
        target_classes = _SCL_CIRRUS_CLASSES
    elif mask_type == MaskType.CLOUD_SHADOW:
        target_classes = _SCL_CLOUD_SHADOW_CLASSES
    elif mask_type == MaskType.WATER:
        target_classes = _SCL_WATER_CLASSES
    elif mask_type == MaskType.SNOW_ICE:
        target_classes = _SCL_SNOW_ICE_CLASSES
    elif mask_type == MaskType.VALID_SURFACE:
        target_classes = _SCL_VALID_SURFACE_CLASSES
    elif mask_type == MaskType.INVALID:
        target_classes = _SCL_INVALID_CLASSES
    else:
        raise ValueError(f"Unknown mask type: {mask_type}")
    
    # Create mask for pixels matching any of the target classes
    mask = np.zeros_like(scl_data, dtype=bool)
    for cls in target_classes:
        mask |= (scl_data == cls.value)
    
    return mask


def _compute_all_scl_masks(
    scl_data: np.ndarray,
) -> dict[MaskType, np.ndarray]:
    """Compute all standard masks from SCL data.
    
    Returns:
        Dictionary mapping MaskType to boolean mask arrays.
    """
    return {
        MaskType.CLOUD: _compute_scl_mask(scl_data, MaskType.CLOUD),
        MaskType.CIRRUS: _compute_scl_mask(scl_data, MaskType.CIRRUS),
        MaskType.CLOUD_SHADOW: _compute_scl_mask(scl_data, MaskType.CLOUD_SHADOW),
        MaskType.WATER: _compute_scl_mask(scl_data, MaskType.WATER),
        MaskType.SNOW_ICE: _compute_scl_mask(scl_data, MaskType.SNOW_ICE),
        MaskType.VALID_SURFACE: _compute_scl_mask(scl_data, MaskType.VALID_SURFACE),
        MaskType.INVALID: _compute_scl_mask(scl_data, MaskType.INVALID),
    }


def _align_bands_to_reference(
    bands: dict[Sentinel2Band, np.ndarray],
    band_transforms: dict[Sentinel2Band, Affine],
    band_crs: dict[Sentinel2Band, CRS],
    band_nodata_vals: dict[Sentinel2Band, float | None],
    reference_band: Sentinel2Band,
) -> tuple[dict[Sentinel2Band, np.ndarray], dict[Sentinel2Band, float | None], Affine, CRS]:
    """Align all bands to a reference band's grid using bilinear resampling.

    This handles Sentinel-2's multi-resolution bands (10m, 20m, 60m) by
    resampling all bands to the reference band's resolution, CRS, and transform.

    Args:
        bands: Dictionary of band data arrays.
        band_transforms: Affine transform for each band.
        band_crs: CRS for each band.
        band_nodata_vals: Per-band NoData values for each band.
        reference_band: Band to use as the reference grid (typically a 10m band).

    Returns:
        Tuple of (aligned_bands, aligned_nodata_vals, reference_transform, reference_crs).

    Raises:
        BandMismatchError: If CRS mismatch cannot be resolved or reprojection fails.
    """
    if not RASTERIO_AVAILABLE:
        raise ProcessingError("Rasterio is not available", category="dependency_missing")

    if reference_band not in bands:
        raise BandMismatchError(f"Reference band {reference_band.value} not in provided bands")

    ref_transform = band_transforms[reference_band]
    ref_crs = band_crs[reference_band]
    ref_shape = bands[reference_band].shape

    # Verify reference band has valid transform and CRS
    if ref_transform.is_identity:
        raise BandMismatchError(f"Reference band {reference_band.value} has identity transform")
    if ref_crs is None:
        raise BandMismatchError(f"Reference band {reference_band.value} has no CRS")

    aligned_bands = {reference_band: bands[reference_band]}
    aligned_nodata_vals = {reference_band: band_nodata_vals.get(reference_band)}

    for band, data in bands.items():
        if band == reference_band:
            continue

        band_transform = band_transforms[band]
        band_crs_obj = band_crs[band]
        band_nodata = band_nodata_vals.get(band)

        # Check if already aligned (same shape, transform, CRS)
        if (data.shape == ref_shape and
            band_transform.almost_equals(ref_transform) and
            band_crs_obj.equals(ref_crs)):
            aligned_bands[band] = data
            aligned_nodata_vals[band] = band_nodata
            continue

        # Reproject/resample to reference grid
        try:
            dst_data = np.empty(ref_shape, dtype=np.float32)
            # Use actual per-band NoData value for reprojection
            # If NoData is None, use NaN; otherwise use the actual NoData value (including 0)
            src_nodata = np.nan if band_nodata is None else band_nodata
            reproject(
                source=data.astype(np.float32),
                destination=dst_data,
                src_transform=band_transform,
                src_crs=band_crs_obj,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                resampling=Resampling.bilinear,
                src_nodata=src_nodata,
                dst_nodata=np.nan,
            )
            aligned_bands[band] = dst_data
            # After reprojection, NoData becomes NaN in the output
            aligned_nodata_vals[band] = np.nan
        except Exception as e:
            raise BandMismatchError(
                f"Failed to align band {band.value} to reference {reference_band.value}: {e}"
            )

    return aligned_bands, aligned_nodata_vals, ref_transform, ref_crs


def _validate_band_compatibility(
    bands: dict[Sentinel2Band, np.ndarray],
    band_transforms: dict[Sentinel2Band, Affine],
    band_crs: dict[Sentinel2Band, CRS],
    required_bands: tuple[Sentinel2Band, ...],
) -> Sentinel2Band:
    """Validate band compatibility and select reference band for alignment.

    For Sentinel-2 spectral indices, prefer a 10m band as reference.
    Priority: B04 (Red) > B03 (Green) > B08 (NIR) > B02 (Blue) > first available.

    Args:
        bands: Dictionary of band data arrays.
        band_transforms: Affine transform for each band.
        band_crs: CRS for each band.
        required_bands: Bands required for the spectral index.

    Returns:
        The selected reference band.

    Raises:
        BandMismatchError: If required bands have incompatible CRS.
    """
    # Verify all required bands are present
    for band in required_bands:
        if band not in bands:
            raise MissingBandError(f"Required band {band.value} not present")

    # Check CRS compatibility across required bands
    crs_set = {band_crs[b] for b in required_bands if b in band_crs and band_crs[b] is not None}
    if len(crs_set) > 1:
        # CRS mismatch among required bands is not supported
        # All required bands must share the same CRS
        raise BandMismatchError(
            f"CRS mismatch among required bands: found {len(crs_set)} different CRS. "
            f"All required bands must share the same CRS for spectral index computation."
        )
    elif len(crs_set) == 0:
        raise BandMismatchError("No valid CRS found for required bands")

    # Select reference band: prefer 10m bands used in the index
    # 10m bands: B02, B03, B04, B08
    priority_10m = [Sentinel2Band.B04, Sentinel2Band.B03, Sentinel2Band.B08, Sentinel2Band.B02]
    for band in priority_10m:
        if band in required_bands and band in bands:
            return band

    # Fallback: first required band that exists
    for band in required_bands:
        if band in bands:
            return band

    raise BandMismatchError("No valid reference band found among required bands")


def calculate_ndvi(raster: ValidatedRaster) -> SpectralIndexResult:
    """Calculate NDVI = (B08 - B04) / (B08 + B04).

    Args:
        raster: Validated Sentinel-2 L2A raster with B08 and B04 bands.
                Handles multi-resolution bands via automatic alignment to 10m grid.

    Returns:
        SpectralIndexResult with float32 NDVI data in [-1, 1] range,
        on the reference grid (typically 10m resolution).
    """
    required = NDVI_BANDS
    band_transforms = {b: raster.get_band_metadata(b).to_affine() for b in raster.bands}
    band_crs = {b: raster.get_band_metadata(b).to_crs() for b in raster.bands}
    band_nodata_vals = {b: raster.get_band_metadata(b).nodata_val for b in raster.bands}
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, aligned_nodata_vals, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, band_nodata_vals, ref_band
    )

    b08 = aligned_bands[Sentinel2Band.B08].astype(np.float32)
    b04 = aligned_bands[Sentinel2Band.B04].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B08: b08, Sentinel2Band.B04: b04},
        {Sentinel2Band.B08: aligned_nodata_vals.get(Sentinel2Band.B08),
         Sentinel2Band.B04: aligned_nodata_vals.get(Sentinel2Band.B04)},
    )

    numerator = b08 - b04
    denominator = b08 + b04

    ndvi_data = _safe_divide(numerator, denominator, nodata_mask)
    ndvi_data = np.clip(ndvi_data, -1.0, 1.0)

    ref_shape = aligned_bands[ref_band].shape
    out_metadata = RasterMetadata(
        width=ref_shape[1],
        height=ref_shape[0],
        crs=ref_crs.to_wkt(),
        transform=(ref_transform.a, ref_transform.b, ref_transform.c,
                   ref_transform.d, ref_transform.e, ref_transform.f),
        nodata=np.nan,
        band_count=1,
        band_descriptions=(f"SYNTHETIC_TEST_DATA: NDVI",),
        dtype="float32",
    )

    provenance = {
        "algorithm": "ndvi",
        "method_version": "sentinel2-l2a-ndvi-v1.0",
        "formula": "(B08 - B04) / (B08 + B04)",
        "bands_used": ["B08", "B04"],
        "reference_band": ref_band.value,
        "source_raster": raster.source_path,
        "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "validation_warnings": list(raster.validation_warnings),
        "nodata_pixels": int(np.sum(nodata_mask)),
        "zero_denominator_pixels": int(np.sum(~nodata_mask & (denominator == 0))),
    }

    return SpectralIndexResult(
        index=SpectralIndex.NDVI,
        data=ndvi_data,
        metadata=out_metadata,
        provenance=provenance,
    )


def calculate_ndwi(raster: ValidatedRaster) -> SpectralIndexResult:
    """Calculate NDWI = (B03 - B08) / (B03 + B08) (McFeeters 1996).

    Args:
        raster: Validated Sentinel-2 L2A raster with B03 and B08 bands.
                Handles multi-resolution bands via automatic alignment to 10m grid.

    Returns:
        SpectralIndexResult with float32 NDWI data in [-1, 1] range,
        on the reference grid (typically 10m resolution).
    """
    required = NDWI_BANDS
    band_transforms = {b: raster.get_band_metadata(b).to_affine() for b in raster.bands}
    band_crs = {b: raster.get_band_metadata(b).to_crs() for b in raster.bands}
    band_nodata_vals = {b: raster.get_band_metadata(b).nodata_val for b in raster.bands}
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, aligned_nodata_vals, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, band_nodata_vals, ref_band
    )

    b03 = aligned_bands[Sentinel2Band.B03].astype(np.float32)
    b08 = aligned_bands[Sentinel2Band.B08].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B03: b03, Sentinel2Band.B08: b08},
        {Sentinel2Band.B03: aligned_nodata_vals.get(Sentinel2Band.B03),
         Sentinel2Band.B08: aligned_nodata_vals.get(Sentinel2Band.B08)},
    )

    numerator = b03 - b08
    denominator = b03 + b08

    ndwi_data = _safe_divide(numerator, denominator, nodata_mask)
    ndwi_data = np.clip(ndwi_data, -1.0, 1.0)

    ref_shape = aligned_bands[ref_band].shape
    out_metadata = RasterMetadata(
        width=ref_shape[1],
        height=ref_shape[0],
        crs=ref_crs.to_wkt(),
        transform=(ref_transform.a, ref_transform.b, ref_transform.c,
                   ref_transform.d, ref_transform.e, ref_transform.f),
        nodata=np.nan,
        band_count=1,
        band_descriptions=(f"SYNTHETIC_TEST_DATA: NDWI",),
        dtype="float32",
    )

    provenance = {
        "algorithm": "ndwi",
        "method_version": "sentinel2-l2a-ndwi-v1.0",
        "formula": "(B03 - B08) / (B03 + B08)",
        "bands_used": ["B03", "B08"],
        "reference_band": ref_band.value,
        "source_raster": raster.source_path,
        "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "validation_warnings": list(raster.validation_warnings),
        "nodata_pixels": int(np.sum(nodata_mask)),
        "zero_denominator_pixels": int(np.sum(~nodata_mask & (denominator == 0))),
    }

    return SpectralIndexResult(
        index=SpectralIndex.NDWI,
        data=ndwi_data,
        metadata=out_metadata,
        provenance=provenance,
    )


def calculate_mndwi(raster: ValidatedRaster) -> SpectralIndexResult:
    """Calculate MNDWI = (B03 - B11) / (B03 + B11) (Xu 2006).

    Args:
        raster: Validated Sentinel-2 L2A raster with B03 and B11 bands.
                Handles multi-resolution bands via automatic alignment (B03=10m, B11=20m).

    Returns:
        SpectralIndexResult with float32 MNDWI data in [-1, 1] range,
        on the reference grid (typically 10m resolution from B03).
    """
    required = MNDWI_BANDS
    band_transforms = {b: raster.get_band_metadata(b).to_affine() for b in raster.bands}
    band_crs = {b: raster.get_band_metadata(b).to_crs() for b in raster.bands}
    band_nodata_vals = {b: raster.get_band_metadata(b).nodata_val for b in raster.bands}
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, aligned_nodata_vals, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, band_nodata_vals, ref_band
    )

    b03 = aligned_bands[Sentinel2Band.B03].astype(np.float32)
    b11 = aligned_bands[Sentinel2Band.B11].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B03: b03, Sentinel2Band.B11: b11},
        {Sentinel2Band.B03: aligned_nodata_vals.get(Sentinel2Band.B03),
         Sentinel2Band.B11: aligned_nodata_vals.get(Sentinel2Band.B11)},
    )

    numerator = b03 - b11
    denominator = b03 + b11

    mndwi_data = _safe_divide(numerator, denominator, nodata_mask)
    mndwi_data = np.clip(mndwi_data, -1.0, 1.0)

    ref_shape = aligned_bands[ref_band].shape
    out_metadata = RasterMetadata(
        width=ref_shape[1],
        height=ref_shape[0],
        crs=ref_crs.to_wkt(),
        transform=(ref_transform.a, ref_transform.b, ref_transform.c,
                   ref_transform.d, ref_transform.e, ref_transform.f),
        nodata=np.nan,
        band_count=1,
        band_descriptions=(f"SYNTHETIC_TEST_DATA: MNDWI",),
        dtype="float32",
    )

    provenance = {
        "algorithm": "mndwi",
        "method_version": "sentinel2-l2a-mndwi-v1.0",
        "formula": "(B03 - B11) / (B03 + B11)",
        "bands_used": ["B03", "B11"],
        "reference_band": ref_band.value,
        "source_raster": raster.source_path,
        "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "validation_warnings": list(raster.validation_warnings),
        "nodata_pixels": int(np.sum(nodata_mask)),
        "zero_denominator_pixels": int(np.sum(~nodata_mask & (denominator == 0))),
    }

    return SpectralIndexResult(
        index=SpectralIndex.MNDWI,
        data=mndwi_data,
        metadata=out_metadata,
        provenance=provenance,
    )


def calculate_spectral_index(
    raster: ValidatedRaster,
    index: SpectralIndex,
) -> SpectralIndexResult:
    """Calculate a spectral index by enum."""
    if index == SpectralIndex.NDVI:
        return calculate_ndvi(raster)
    if index == SpectralIndex.NDWI:
        return calculate_ndwi(raster)
    if index == SpectralIndex.MNDWI:
        return calculate_mndwi(raster)
    raise ValueError(f"Unknown spectral index: {index}")


def compute_scl_masks(
    raster: ValidatedRaster,
    mask_types: tuple[MaskType, ...] = (
        MaskType.CLOUD,
        MaskType.CIRRUS,
        MaskType.CLOUD_SHADOW,
        MaskType.WATER,
        MaskType.SNOW_ICE,
        MaskType.VALID_SURFACE,
        MaskType.INVALID,
    ),
) -> dict[MaskType, MaskResult]:
    """Compute cloud, shadow, water and other masks from SCL band.
    
    Args:
        raster: Validated Sentinel-2 L2A raster with SCL band.
        mask_types: Mask types to compute. Default: all standard masks.
        
    Returns:
        Dictionary mapping MaskType to MaskResult.
        
    Raises:
        MissingBandError: If SCL band is not present in the raster.
        InvalidRasterError: If SCL band has invalid data.
    """
    if Sentinel2Band.SCL not in raster.bands:
        raise MissingBandError(f"Required band SCL not present in raster")
    
    scl_data = raster.bands[Sentinel2Band.SCL]
    scl_meta = raster.get_band_metadata(Sentinel2Band.SCL)
    
    # Compute all masks
    all_masks = _compute_all_scl_masks(scl_data)
    
    results: dict[MaskType, MaskResult] = {}
    
    for mask_type in mask_types:
        if mask_type not in all_masks:
            continue
            
        mask_data = all_masks[mask_type]
        
        # Build output metadata (same as SCL band metadata)
        out_metadata = RasterMetadata(
            width=scl_meta.shape[1],
            height=scl_meta.shape[0],
            crs=scl_meta.crs,
            transform=scl_meta.transform,
            nodata=None,  # Boolean masks don't have NoData
            band_count=1,
            band_descriptions=(f"SYNTHETIC_TEST_DATA: {mask_type.value.upper()}_MASK",),
            dtype="bool",
        )
        
        provenance = {
            "algorithm": "scl_mask",
            "method_version": f"sentinel2-l2a-{mask_type.value}_mask-v1.0",
            "formula": f"SCL class-based {mask_type.value} mask",
            "scl_classes_used": [str(cls.value) for cls in _get_scl_classes_for_mask(mask_type)],
            "source_raster": raster.source_path,
            "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "validation_warnings": list(raster.validation_warnings),
            "masked_pixels": int(np.sum(mask_data)),
            "total_pixels": mask_data.size,
        }
        
        results[mask_type] = MaskResult(
            mask_type=mask_type,
            data=mask_data,
            metadata=out_metadata,
            provenance=provenance,
        )
    
    return results


def _get_scl_classes_for_mask(mask_type: MaskType) -> set[SCLClass]:
    """Get the SCL classes used for a given mask type."""
    if mask_type == MaskType.CLOUD:
        return _SCL_CLOUD_CLASSES
    elif mask_type == MaskType.CIRRUS:
        return _SCL_CIRRUS_CLASSES
    elif mask_type == MaskType.CLOUD_SHADOW:
        return _SCL_CLOUD_SHADOW_CLASSES
    elif mask_type == MaskType.WATER:
        return _SCL_WATER_CLASSES
    elif mask_type == MaskType.SNOW_ICE:
        return _SCL_SNOW_ICE_CLASSES
    elif mask_type == MaskType.VALID_SURFACE:
        return _SCL_VALID_SURFACE_CLASSES
    elif mask_type == MaskType.INVALID:
        return _SCL_INVALID_CLASSES
    else:
        return set()


def _select_common_reference_grid(
    baseline_raster: ValidatedRaster,
    event_raster: ValidatedRaster,
) -> tuple[Affine, CRS, tuple[int, int]]:
    """Select a common reference grid for two scenes.

    Uses the intersection of the two scenes' spatial extents.
    Resolution is the maximum (coarsest) of the two scenes' resolutions
    to avoid upsampling artifacts.

    Args:
        baseline_raster: Validated baseline scene.
        event_raster: Validated event scene.

    Returns:
        Tuple of (reference_transform, reference_crs, (width, height)).

    Raises:
        BandMismatchError: If scenes have no spatial overlap.
    """
    if not RASTERIO_AVAILABLE:
        raise ProcessingError("Rasterio is not available", category="dependency_missing")

    # Get bounds of both scenes
    baseline_transform = baseline_raster.metadata.to_affine()
    baseline_crs = baseline_raster.metadata.to_crs()
    baseline_bounds = rasterio.transform.array_bounds(
        baseline_raster.metadata.height,
        baseline_raster.metadata.width,
        baseline_transform,
    )

    event_transform = event_raster.metadata.to_affine()
    event_crs = event_raster.metadata.to_crs()
    event_bounds = rasterio.transform.array_bounds(
        event_raster.metadata.height,
        event_raster.metadata.width,
        event_transform,
    )

    # Reproject event bounds to baseline CRS for overlap check
    if not baseline_crs.equals(event_crs):
        from rasterio.warp import transform_bounds
        event_bounds = transform_bounds(
            event_crs, baseline_crs,
            *event_bounds,
        )

    # Compute intersection
    left = max(baseline_bounds[0], event_bounds[0])
    bottom = max(baseline_bounds[1], event_bounds[1])
    right = min(baseline_bounds[2], event_bounds[2])
    top = min(baseline_bounds[3], event_bounds[3])

    if left >= right or bottom >= top:
        raise BandMismatchError(
            f"Baseline and event scenes have no spatial overlap. "
            f"Baseline bounds: {baseline_bounds}, Event bounds: {event_bounds}"
        )

    # Use baseline CRS as output CRS (deterministic choice)
    out_crs = baseline_crs

    # Use the coarsest resolution (max pixel size) to avoid upsampling
    baseline_res_x = abs(baseline_transform.a)
    baseline_res_y = abs(baseline_transform.e)
    event_res_x = abs(event_transform.a)
    event_res_y = abs(event_transform.e)

    # If CRS differs, we need to consider the effective resolution
    # For simplicity, use the maximum resolution from both
    out_res_x = max(baseline_res_x, event_res_x)
    out_res_y = max(baseline_res_y, event_res_y)

    # Align to pixel grid
    out_transform = Affine.translation(left, top) * Affine.scale(out_res_x, -out_res_y)

    # Compute output dimensions
    out_width = int(np.ceil((right - left) / out_res_x))
    out_height = int(np.ceil((top - bottom) / out_res_y))

    if out_width < 1 or out_height < 1:
        raise BandMismatchError(
            f"Computed output dimensions too small: {out_width}x{out_height}"
        )

    return out_transform, out_crs, (out_width, out_height)


def _reproject_to_grid(
    source_data: np.ndarray,
    source_transform: Affine,
    source_crs: CRS,
    source_nodata: float | None,
    dst_transform: Affine,
    dst_crs: CRS,
    dst_shape: tuple[int, int],
    resampling: "Resampling | None" = None,
) -> np.ndarray:
    """Reproject source data to a destination grid.

    Args:
        source_data: Source array (2D).
        source_transform: Source affine transform.
        source_crs: Source CRS.
        source_nodata: Source NoData value (None for NaN).
        dst_transform: Destination affine transform.
        dst_crs: Destination CRS.
        dst_shape: Destination shape (height, width).
        resampling: Resampling method.

    Returns:
        Reprojected array matching dst_shape.
    """
    if not RASTERIO_AVAILABLE:
        raise ProcessingError("Rasterio is not available", category="dependency_missing")

    # Default to bilinear resampling if not specified
    if resampling is None:
        resampling = Resampling.bilinear

    dst_data = np.empty(dst_shape, dtype=np.float32)
    src_nodata = np.nan if source_nodata is None else source_nodata

    reproject(
        source=source_data.astype(np.float32),
        destination=dst_data,
        src_transform=source_transform,
        src_crs=source_crs,
        dst_transform=dst_transform,
        dst_crs=dst_crs,
        resampling=resampling,
        src_nodata=src_nodata,
        dst_nodata=np.nan,
    )

    return dst_data


def _compute_change_index(
    baseline_raster: ValidatedRaster,
    event_raster: ValidatedRaster,
    index: ChangeIndex,
) -> ChangeDetectionResult:
    """Compute change for a single spectral index between baseline and event.

    Args:
        baseline_raster: Validated baseline scene.
        event_raster: Validated event scene.
        index: Change index to compute.

    Returns:
        ChangeDetectionResult with change data and metadata.
    """
    # Map change index to spectral index
    spectral_index_map = {
        ChangeIndex.NDVI: SpectralIndex.NDVI,
        ChangeIndex.NDWI: SpectralIndex.NDWI,
        ChangeIndex.MNDWI: SpectralIndex.MNDWI,
    }
    spectral_index = spectral_index_map[index]

    # Calculate spectral indices for both scenes
    baseline_result = calculate_spectral_index(baseline_raster, spectral_index)
    event_result = calculate_spectral_index(event_raster, spectral_index)

    # Select common reference grid
    ref_transform, ref_crs, (out_width, out_height) = _select_common_reference_grid(
        baseline_raster, event_raster
    )

    # Reproject both results to common grid
    baseline_aligned = _reproject_to_grid(
        baseline_result.data,
        baseline_result.metadata.to_affine(),
        baseline_result.metadata.to_crs(),
        baseline_result.metadata.nodata,
        ref_transform,
        ref_crs,
        (out_height, out_width),
    )

    event_aligned = _reproject_to_grid(
        event_result.data,
        event_result.metadata.to_affine(),
        event_result.metadata.to_crs(),
        event_result.metadata.nodata,
        ref_transform,
        ref_crs,
        (out_height, out_width),
    )

    # Compute NoData masks
    baseline_nodata_mask = ~np.isfinite(baseline_aligned)
    event_nodata_mask = ~np.isfinite(event_aligned)
    combined_nodata_mask = baseline_nodata_mask | event_nodata_mask

    # Compute change (event - baseline)
    change_data = np.full_like(baseline_aligned, np.nan, dtype=np.float32)
    valid = ~combined_nodata_mask
    change_data[valid] = (event_aligned[valid] - baseline_aligned[valid]).astype(np.float32)

    # Clip to theoretical range [-2, 2] for index differences (since indices are in [-1, 1])
    change_data = np.clip(change_data, -2.0, 2.0)

    # Build output metadata
    out_metadata = RasterMetadata(
        width=out_width,
        height=out_height,
        crs=ref_crs.to_wkt(),
        transform=(
            ref_transform.a, ref_transform.b, ref_transform.c,
            ref_transform.d, ref_transform.e, ref_transform.f,
        ),
        nodata=np.nan,
        band_count=1,
        band_descriptions=(f"SYNTHETIC_TEST_DATA: {index.value.upper()}",),
        dtype="float32",
    )

    # Provenance
    provenance = {
        "algorithm": "change_detection",
        "method_version": f"sentinel2-l2a-{index.value}-v1.0",
        "formula": f"event_{spectral_index.value} - baseline_{spectral_index.value}",
        "indices_used": [spectral_index.value],
        "baseline_raster": baseline_raster.source_path,
        "event_raster": event_raster.source_path,
        "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "baseline_warnings": list(baseline_raster.validation_warnings),
        "event_warnings": list(event_raster.validation_warnings),
        "nodata_pixels": int(np.sum(combined_nodata_mask)),
        "reference_grid": "intersection_bounds_max_resolution",
    }

    return ChangeDetectionResult(
        index=index,
        data=change_data,
        metadata=out_metadata,
        provenance=provenance,
    )


def calculate_change_detection(
    baseline_raster: ValidatedRaster,
    event_raster: ValidatedRaster,
    indices: tuple[ChangeIndex, ...] = (ChangeIndex.NDVI, ChangeIndex.NDWI, ChangeIndex.MNDWI),
) -> dict[ChangeIndex, ChangeDetectionResult]:
    """Calculate change detection between baseline and event Sentinel-2 scenes.

    Args:
        baseline_raster: Validated baseline (pre-event) Sentinel-2 L2A raster.
        event_raster: Validated event (post-event) Sentinel-2 L2A raster.
        indices: Change indices to compute. Default: NDVI, NDWI, MNDWI.

    Returns:
        Dictionary mapping ChangeIndex to ChangeDetectionResult.

    Raises:
        BandMismatchError: If scenes have no spatial overlap or CRS issues.
        MissingBandError: If required bands are missing in either scene.
        InvalidRasterError: If input rasters fail validation.
    """
    results: dict[ChangeIndex, ChangeDetectionResult] = {}

    for index in indices:
        results[index] = _compute_change_index(baseline_raster, event_raster, index)

    return results


def write_change_detection_geotiff(
    result: ChangeDetectionResult,
    output_path: str,
    *,
    nodata: float = np.nan,
    compress: str = "deflate",
    tiled: bool = True,
) -> None:
    """Write a change detection result to GeoTIFF, preserving geospatial metadata.

    Args:
        result: ChangeDetectionResult to write.
        output_path: Output file path.
        nodata: NoData value for output (default NaN for float32).
        compress: Compression method.
        tiled: Whether to use tiling.
    """
    _require_rasterio()

    profile = {
        "driver": "GTiff",
        "width": result.metadata.width,
        "height": result.metadata.height,
        "count": 1,
        "dtype": "float32",
        "crs": result.metadata.to_crs(),
        "transform": result.metadata.to_affine(),
        "nodata": nodata,
        "compress": compress,
        "tiled": tiled,
    }

    # Prepare output data: replace NaN with nodata value
    output_data = result.data.copy()
    output_data[~np.isfinite(output_data)] = nodata

    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(output_data, 1)
        dst.set_band_description(
            1,
            f"SYNTHETIC_TEST_DATA: {result.index.value.upper()} "
            f"({result.provenance.get('formula', '')})"
        )
        # Store provenance as tags
        for key, value in result.provenance.items():
            dst.update_tags(1, **{key: str(value)})


def read_change_detection_geotiff(path: str) -> ChangeDetectionResult:
    """Read a change detection GeoTIFF back into a ChangeDetectionResult."""
    _require_rasterio()

    with rasterio.open(path) as src:
        data = src.read(1).astype(np.float32)
        metadata = RasterMetadata.from_rasterio(src)

        # Restore NaN from nodata
        if src.nodata is not None and np.isfinite(src.nodata):
            data[data == src.nodata] = np.nan

        # Try to reconstruct provenance from tags
        provenance = dict(src.tags(1))
        index_str = provenance.get("algorithm", "unknown")
        try:
            # Handle both old and new format
            if index_str == "change_detection":
                # Need to determine which index from formula or bands_used
                formula = provenance.get("formula", "")
                if "ndvi" in formula.lower():
                    index = ChangeIndex.NDVI
                elif "ndwi" in formula.lower() and "mndwi" not in formula.lower():
                    index = ChangeIndex.NDWI
                elif "mndwi" in formula.lower():
                    index = ChangeIndex.MNDWI
                else:
                    index = ChangeIndex.NDVI  # fallback
            else:
                index = ChangeIndex(index_str)
        except ValueError:
            index = ChangeIndex.NDVI  # fallback

    return ChangeDetectionResult(
        index=index,
        data=data,
        metadata=metadata,
        provenance=provenance,
    )


def write_spectral_index_geotiff(
    result: SpectralIndexResult,
    output_path: str,
    *,
    nodata: float = np.nan,
    compress: str = "deflate",
    tiled: bool = True,
) -> None:
    """Write a spectral index result to GeoTIFF, preserving geospatial metadata.

    Args:
        result: SpectralIndexResult to write.
        output_path: Output file path.
        nodata: NoData value for output (default NaN for float32).
        compress: Compression method.
        tiled: Whether to use tiling.
    """
    _require_rasterio()

    profile = {
        "driver": "GTiff",
        "width": result.metadata.width,
        "height": result.metadata.height,
        "count": 1,
        "dtype": "float32",
        "crs": result.metadata.to_crs(),
        "transform": result.metadata.to_affine(),
        "nodata": nodata,
        "compress": compress,
        "tiled": tiled,
    }

    # Prepare output data: replace NaN with nodata value
    output_data = result.data.copy()
    output_data[~np.isfinite(output_data)] = nodata

    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(output_data, 1)
        dst.set_band_description(
            1,
            f"SYNTHETIC_TEST_DATA: {result.index.value.upper()} "
            f"({result.provenance.get('formula', '')})"
        )
        # Store provenance as tags
        for key, value in result.provenance.items():
            dst.update_tags(1, **{key: str(value)})


def read_spectral_index_geotiff(path: str) -> SpectralIndexResult:
    """Read a spectral index GeoTIFF back into a SpectralIndexResult."""
    _require_rasterio()

    with rasterio.open(path) as src:
        data = src.read(1).astype(np.float32)
        metadata = RasterMetadata.from_rasterio(src)

        # Restore NaN from nodata
        if src.nodata is not None and np.isfinite(src.nodata):
            data[data == src.nodata] = np.nan

        # Try to reconstruct provenance from tags
        provenance = dict(src.tags(1))
        index_str = provenance.get("algorithm", "unknown")
        try:
            index = SpectralIndex(index_str)
        except ValueError:
            index = SpectralIndex.NDVI  # fallback

    return SpectralIndexResult(
        index=index,
        data=data,
        metadata=metadata,
        provenance=provenance,
    )


@dataclass(frozen=True)
class OpticalWaterResult:
    """Result of optical flood water / MNDWI classification."""

    water_mask: np.ndarray  # uint8: 1 = water, 0 = non-water, 255 = nodata
    water_pixel_count: int
    valid_pixel_count: int
    water_fraction: float
    estimated_water_area_km2: float
    mndwi_threshold: float
    metadata: RasterMetadata
    provenance: dict = field(default_factory=dict)


def discover_sentinel2_bands_from_path(source_path: str | Path) -> dict[Sentinel2Band, Path]:
    """Discover individual Sentinel-2 band files from a directory, SAFE structure, or folder."""
    path = Path(source_path)
    if not path.is_dir():
        return {}

    band_paths: dict[Sentinel2Band, Path] = {}
    for file_path in path.rglob("*"):
        if not file_path.is_file() or file_path.suffix.lower() not in {".jp2", ".tif", ".tiff"}:
            continue
        stem = file_path.stem.upper()
        for band in Sentinel2Band:
            if f"_{band.value}_" in stem or f"_{band.value}" in stem or f"-{band.value}-" in stem or stem.endswith(f"_{band.value}"):
                if band not in band_paths:
                    band_paths[band] = file_path
    return band_paths


def calculate_optical_flood_water(
    raster: ValidatedRaster,
    *,
    mndwi_threshold: float = 0.0,
    ndwi_threshold: float = 0.1,
) -> OpticalWaterResult:
    """Classify flood water pixels using MNDWI and SCL cloud masking."""
    mndwi_res = calculate_mndwi(raster)
    scl_masks = compute_scl_masks(raster)

    mndwi = mndwi_res.data
    height, width = mndwi.shape
    water_mask = np.zeros((height, width), dtype=np.uint8)

    # Exclude clouds, shadows, cirrus, snow
    invalid_mask = np.isnan(mndwi)
    if MaskType.CLOUD in scl_masks:
        invalid_mask |= scl_masks[MaskType.CLOUD].data
    if MaskType.CLOUD_SHADOW in scl_masks:
        invalid_mask |= scl_masks[MaskType.CLOUD_SHADOW].data
    if MaskType.CIRRUS in scl_masks:
        invalid_mask |= scl_masks[MaskType.CIRRUS].data
    if MaskType.SNOW_ICE in scl_masks:
        invalid_mask |= scl_masks[MaskType.SNOW_ICE].data

    valid_mask = ~invalid_mask
    is_water = valid_mask & (mndwi > mndwi_threshold)

    water_mask[valid_mask] = np.where(is_water[valid_mask], 1, 0)
    water_mask[invalid_mask] = 255

    water_count = int(np.sum(is_water))
    valid_count = int(np.sum(valid_mask))
    water_fraction = (water_count / valid_count) if valid_count > 0 else 0.0

    a, b, _, d, e, _ = raster.metadata.transform
    pixel_area_m2 = abs(a * e - b * d)
    if "4326" in raster.metadata.crs or "WGS 84" in raster.metadata.crs:
        pixel_area_km2 = pixel_area_m2 * (111.32 ** 2)
    else:
        pixel_area_km2 = (pixel_area_m2 / 1_000_000.0) if pixel_area_m2 > 0 else 0.0001
    water_area_km2 = round(water_count * pixel_area_km2, 4)

    provenance = {
        "sensor": "Sentinel-2 MSI",
        "index_used": "MNDWI",
        "threshold": mndwi_threshold,
        "scl_cloud_masked": True,
        "algorithm": "sentinel2_l2a_mndwi_water_v1.0",
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }

    return OpticalWaterResult(
        water_mask=water_mask,
        water_pixel_count=water_count,
        valid_pixel_count=valid_count,
        water_fraction=round(water_fraction, 4),
        estimated_water_area_km2=water_area_km2,
        mndwi_threshold=mndwi_threshold,
        metadata=raster.metadata,
        provenance=provenance,
    )


@dataclass
class OpticalChangeDetectionResult:
    """Multi-temporal optical water change detection result distinguishing persistent water from flood change."""

    change_mask: np.ndarray  # 0=land, 1=potential_flood_change, 2=persistent_surface_water, 3=receded_water, 255=invalid/cloud/shadow
    total_pixels: int
    valid_pixels: int
    invalid_pixels: int
    clear_land_pixels: int
    clear_land_area_km2: float
    persistent_water_pixels: int
    persistent_water_area_km2: float
    newly_observed_water_pixels: int
    newly_observed_water_area_km2: float
    receded_water_pixels: int
    receded_water_area_km2: float
    evidence_category: str
    baseline_status: str
    mndwi_threshold: float
    change_threshold: float
    metadata: RasterMetadata
    provenance: dict[str, Any]


def calculate_optical_flood_change(
    baseline_raster: ValidatedRaster,
    event_raster: ValidatedRaster,
    *,
    mndwi_threshold: float = 0.0,
    change_threshold: float = 0.15,
) -> OpticalChangeDetectionResult:
    """Multi-temporal optical flood change detection with SCL cloud/shadow filtering.

    Distinguishes:
    - Persistent surface water (water in both baseline and event).
    - Potential flood change (newly observed water over previously clear land).
    - Receded water (water in baseline, land in event).
    - Uncertain/invalid (cloud, shadow, cirrus, NoData in either observation).

    Never treats cloud-covered or invalid pixels as non-water.
    """
    if Sentinel2Band.B03 not in baseline_raster.bands or Sentinel2Band.B11 not in baseline_raster.bands:
        raise MissingBandError("Baseline raster missing required B03 or B11 bands for MNDWI.")
    if Sentinel2Band.B03 not in event_raster.bands or Sentinel2Band.B11 not in event_raster.bands:
        raise MissingBandError("Event raster missing required B03 or B11 bands for MNDWI.")

    # Calculate MNDWI on both
    base_mndwi_res = calculate_mndwi(baseline_raster)
    event_mndwi_res = calculate_mndwi(event_raster)

    # Compute SCL masks if SCL is available
    base_scl = compute_scl_masks(baseline_raster) if Sentinel2Band.SCL in baseline_raster.bands else {}
    event_scl = compute_scl_masks(event_raster) if Sentinel2Band.SCL in event_raster.bands else {}

    # Select common reference grid
    ref_transform, ref_crs, (out_width, out_height) = _select_common_reference_grid(
        baseline_raster, event_raster
    )

    # Reproject MNDWI to common grid
    base_mndwi_aligned = _reproject_to_grid(
        base_mndwi_res.data,
        base_mndwi_res.metadata.to_affine(),
        base_mndwi_res.metadata.to_crs(),
        np.nan,
        ref_transform,
        ref_crs,
        (out_height, out_width),
    )
    event_mndwi_aligned = _reproject_to_grid(
        event_mndwi_res.data,
        event_mndwi_res.metadata.to_affine(),
        event_mndwi_res.metadata.to_crs(),
        np.nan,
        ref_transform,
        ref_crs,
        (out_height, out_width),
    )

    # Build cloud/shadow/invalid masks on common grid
    def _aligned_mask(scl_dict: dict[MaskType, MaskResult]) -> np.ndarray:
        inv = np.zeros((out_height, out_width), dtype=bool)
        for m_type in (MaskType.CLOUD, MaskType.CLOUD_SHADOW, MaskType.CIRRUS, MaskType.INVALID, MaskType.SNOW_ICE):
            if m_type in scl_dict:
                m_arr = scl_dict[m_type].data
                m_aligned = _reproject_to_grid(
                    m_arr.astype(np.float32),
                    scl_dict[m_type].metadata.to_affine(),
                    scl_dict[m_type].metadata.to_crs(),
                    0.0,
                    ref_transform,
                    ref_crs,
                    (out_height, out_width),
                    resampling=Resampling.nearest if RASTERIO_AVAILABLE else None,
                )
                inv |= (m_aligned > 0.5)
        return inv

    base_invalid = _aligned_mask(base_scl) | ~np.isfinite(base_mndwi_aligned)
    event_invalid = _aligned_mask(event_scl) | ~np.isfinite(event_mndwi_aligned)

    combined_invalid = base_invalid | event_invalid
    valid_both = ~combined_invalid

    # Water classification
    water_base = valid_both & (base_mndwi_aligned > mndwi_threshold)
    water_event = valid_both & (event_mndwi_aligned > mndwi_threshold)

    # Multi-temporal change classification
    # 0 = clear land
    # 1 = potential flood change (new water, increase >= change_threshold)
    # 2 = persistent surface water (water in both)
    # 3 = receded water (water in baseline, land in event)
    # 255 = invalid / cloud / shadow / cirrus / nodata
    change_mask = np.full((out_height, out_width), 255, dtype=np.uint8)

    persistent_mask = water_base & water_event
    diff_mndwi = np.where(valid_both, event_mndwi_aligned - base_mndwi_aligned, 0.0)
    new_water_mask = water_event & ~water_base & (diff_mndwi >= change_threshold)
    receded_mask = water_base & ~water_event

    change_mask[valid_both] = 0
    change_mask[persistent_mask] = 2
    change_mask[new_water_mask] = 1
    change_mask[receded_mask] = 3
    change_mask[combined_invalid] = 255

    # Pixel counts
    total_pixels = out_height * out_width
    valid_pixels = int(np.sum(valid_both))
    invalid_pixels = int(np.sum(combined_invalid))
    persistent_pixels = int(np.sum(persistent_mask))
    new_water_pixels = int(np.sum(new_water_mask))
    receded_pixels = int(np.sum(receded_mask))
    clear_land_pixels = valid_pixels - persistent_pixels - new_water_pixels - receded_pixels

    # Area calculation in km^2
    pixel_area_m2 = abs(ref_transform.a * ref_transform.e - ref_transform.b * ref_transform.d)
    crs_str = ref_crs.to_string() if ref_crs else ""
    if "4326" in crs_str or "WGS 84" in crs_str:
        pixel_area_km2 = pixel_area_m2 * (111.32 ** 2)
    else:
        pixel_area_km2 = (pixel_area_m2 / 1_000_000.0) if pixel_area_m2 > 0 else 0.0001

    persistent_area_km2 = round(persistent_pixels * pixel_area_km2, 4)
    new_water_area_km2 = round(new_water_pixels * pixel_area_km2, 4)
    receded_area_km2 = round(receded_pixels * pixel_area_km2, 4)
    clear_land_area_km2 = round(clear_land_pixels * pixel_area_km2, 4)

    # Classify overall evidence category
    if new_water_pixels > 10:
        evidence_category = "potential_flood_change"
    elif persistent_pixels > 10:
        evidence_category = "persistent_surface_water"
    elif valid_pixels / max(1, total_pixels) < 0.20:
        evidence_category = "uncertain"
    else:
        evidence_category = "persistent_surface_water" if (persistent_pixels + new_water_pixels) > 0 else "surface_water_observation"

    out_metadata = RasterMetadata(
        width=out_width,
        height=out_height,
        crs=ref_crs.to_wkt() if ref_crs else "",
        transform=(
            ref_transform.a, ref_transform.b, ref_transform.c,
            ref_transform.d, ref_transform.e, ref_transform.f,
        ),
        nodata=255.0,
        band_count=1,
        band_descriptions=("RESQNET_OPTICAL_WATER_CHANGE",),
        dtype="uint8",
    )

    provenance = {
        "sensor": "Sentinel-2 MSI",
        "algorithm": "sentinel2_l2a_multitemporal_mndwi_change_v1.0",
        "mndwi_threshold": mndwi_threshold,
        "change_threshold": change_threshold,
        "scl_cloud_masked": True,
        "evidence_category": evidence_category,
        "baseline_status": "paired",
        "total_pixels": total_pixels,
        "valid_pixels": valid_pixels,
        "invalid_pixels": invalid_pixels,
        "clear_land_pixels": clear_land_pixels,
        "clear_land_area_km2": clear_land_area_km2,
        "persistent_water_pixels": persistent_pixels,
        "persistent_water_area_km2": persistent_area_km2,
        "newly_observed_water_pixels": new_water_pixels,
        "newly_observed_water_area_km2": new_water_area_km2,
        "receded_water_pixels": receded_pixels,
        "receded_water_area_km2": receded_area_km2,
        "computed_at": datetime.now(timezone.utc).isoformat(),
    }

    return OpticalChangeDetectionResult(
        change_mask=change_mask,
        total_pixels=total_pixels,
        valid_pixels=valid_pixels,
        invalid_pixels=invalid_pixels,
        clear_land_pixels=clear_land_pixels,
        clear_land_area_km2=clear_land_area_km2,
        persistent_water_pixels=persistent_pixels,
        persistent_water_area_km2=persistent_area_km2,
        newly_observed_water_pixels=new_water_pixels,
        newly_observed_water_area_km2=new_water_area_km2,
        receded_water_pixels=receded_pixels,
        receded_water_area_km2=receded_area_km2,
        evidence_category=evidence_category,
        baseline_status="paired",
        mndwi_threshold=mndwi_threshold,
        change_threshold=change_threshold,
        metadata=out_metadata,
        provenance=provenance,
    )


def write_optical_change_geotiff(
    result: OpticalChangeDetectionResult,
    output_path: str,
    *,
    compress: str = "deflate",
    tiled: bool = True,
) -> None:
    """Write an optical change detection mask to GeoTIFF."""
    _require_rasterio()
    import rasterio

    profile = {
        "driver": "GTiff",
        "width": result.metadata.width,
        "height": result.metadata.height,
        "count": 1,
        "dtype": "uint8",
        "crs": result.metadata.to_crs(),
        "transform": result.metadata.to_affine(),
        "nodata": 255,
        "compress": compress,
        "tiled": tiled,
    }

    with rasterio.open(output_path, "w", **profile) as dst:
        dst.write(result.change_mask, 1)
        dst.set_band_description(1, "RESQNET_OPTICAL_WATER_CHANGE")
        for k, v in result.provenance.items():
            dst.update_tags(1, **{k: str(v)})


# Re-export SAR pipeline capabilities
from app.satellite.sar import (
    Sentinel1Polarization,
    SarRasterMetadata,
    ValidatedSarRaster,
    SarWaterClassificationResult,
    SarChangeDetectionResult,
    validate_sentinel1_grd_raster,
    calibrate_sentinel1_backscatter,
    lee_speckle_filter,
    filter_sar_raster,
    classify_sar_flood_water,
    calculate_sar_change_detection,
    write_sar_geotiff,
    read_sar_geotiff,
    extract_flood_polygons_from_mask,
    parse_sentinel1_calibration_xml,
)


__all__ = [
    "RASTERIO_AVAILABLE",
    "Sentinel2Band",
    "SENTINEL2_L2A_BAND_MAP",
    "SpectralIndex",
    "ChangeIndex",
    "SCLClass",
    "MaskType",
    "ProcessingError",
    "InvalidRasterError",
    "MissingBandError",
    "BandMismatchError",
    "RasterMetadata",
    "SpectralIndexResult",
    "ChangeDetectionResult",
    "MaskResult",
    "ValidatedRaster",
    "OpticalWaterResult",
    "validate_sentinel2_l2a_raster",
    "discover_sentinel2_bands_from_path",
    "calculate_optical_flood_water",
    "calculate_ndvi",
    "calculate_ndwi",
    "calculate_mndwi",
    "calculate_spectral_index",
    "compute_scl_masks",
    "calculate_change_detection",
    "write_spectral_index_geotiff",
    "read_spectral_index_geotiff",
    "write_change_detection_geotiff",
    "read_change_detection_geotiff",
    "OpticalChangeDetectionResult",
    "calculate_optical_flood_change",
    "write_optical_change_geotiff",
    # SAR
    "Sentinel1Polarization",
    "SarRasterMetadata",
    "ValidatedSarRaster",
    "SarWaterClassificationResult",
    "SarChangeDetectionResult",
    "validate_sentinel1_grd_raster",
    "calibrate_sentinel1_backscatter",
    "lee_speckle_filter",
    "filter_sar_raster",
    "classify_sar_flood_water",
    "calculate_sar_change_detection",
    "write_sar_geotiff",
    "read_sar_geotiff",
    "extract_flood_polygons_from_mask",
    "parse_sentinel1_calibration_xml",
]