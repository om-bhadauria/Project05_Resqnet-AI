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
    """Sentinel-2 L2A band identifiers (10 m and 20 m resolution bands)."""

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


# Band indices for Sentinel-2 L2A GeoTIFF (1-based as stored in typical products)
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
        return CRS.from_wkt(self.crs) if self.crs else CRS.from_epsg(4326)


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
class BandMetadata:
    """Per-band geospatial metadata for multi-resolution support."""

    shape: tuple[int, int]  # (height, width)
    transform: tuple[float, float, float, float, float, float]  # Affine (a, b, c, d, e, f)
    crs: str  # WKT
    nodata: float | None
    dtype: str

    def to_affine(self) -> Affine:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return Affine(*self.transform)

    def to_crs(self) -> CRS:
        if not RASTERIO_AVAILABLE:
            raise ProcessingError("Rasterio is not available", category="dependency_missing")
        return CRS.from_wkt(self.crs) if self.crs else CRS.from_epsg(4326)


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

            band_meta = BandMetadata(
                shape=data.shape,
                transform=(
                    band_transform.a, band_transform.b, band_transform.c,
                    band_transform.d, band_transform.e, band_transform.f
                ),
                crs=band_crs.to_wkt() if band_crs else "",
                nodata=src.nodata,
                dtype=str(src.dtypes[band_idx - 1]) if src.dtypes else "unknown",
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
    metadata: RasterMetadata,
) -> np.ndarray:
    """Compute combined NoData mask from all bands and metadata."""
    if not bands:
        return np.zeros((metadata.height, metadata.width), dtype=bool)

    # Start with metadata NoData if defined
    if metadata.nodata is not None:
        first_band = next(iter(bands.values()))
        nodata_mask = (first_band == metadata.nodata)
    else:
        nodata_mask = np.zeros((metadata.height, metadata.width), dtype=bool)

    # Add any NaN/Inf in bands
    for band_data in bands.values():
        nodata_mask |= ~np.isfinite(band_data)

    return nodata_mask


def _align_bands_to_reference(
    bands: dict[Sentinel2Band, np.ndarray],
    band_transforms: dict[Sentinel2Band, Affine],
    band_crs: dict[Sentinel2Band, CRS],
    reference_band: Sentinel2Band,
) -> tuple[dict[Sentinel2Band, np.ndarray], Affine, CRS]:
    """Align all bands to a reference band's grid using bilinear resampling.

    This handles Sentinel-2's multi-resolution bands (10m, 20m, 60m) by
    resampling all bands to the reference band's resolution, CRS, and transform.

    Args:
        bands: Dictionary of band data arrays.
        band_transforms: Affine transform for each band.
        band_crs: CRS for each band.
        reference_band: Band to use as the reference grid (typically a 10m band).

    Returns:
        Tuple of (aligned_bands, reference_transform, reference_crs).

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

    for band, data in bands.items():
        if band == reference_band:
            continue

        band_transform = band_transforms[band]
        band_crs_obj = band_crs[band]

        # Check if already aligned (same shape, transform, CRS)
        if (data.shape == ref_shape and
            band_transform.almost_equals(ref_transform) and
            band_crs_obj.equals(ref_crs)):
            aligned_bands[band] = data
            continue

        # Reproject/resample to reference grid
        try:
            dst_data = np.empty(ref_shape, dtype=np.float32)
            reproject(
                source=data.astype(np.float32),
                destination=dst_data,
                src_transform=band_transform,
                src_crs=band_crs_obj,
                dst_transform=ref_transform,
                dst_crs=ref_crs,
                resampling=Resampling.bilinear,
                src_nodata=np.nan,
                dst_nodata=np.nan,
            )
            aligned_bands[band] = dst_data
        except Exception as e:
            raise BandMismatchError(
                f"Failed to align band {band.value} to reference {reference_band.value}: {e}"
            )

    return aligned_bands, ref_transform, ref_crs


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
        # CRS mismatch - will need reprojection, but all must be valid
        for b in required_bands:
            if band_crs.get(b) is None:
                raise BandMismatchError(f"Band {b.value} has no CRS defined")
        # Allow reprojection - select reference from available bands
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
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, ref_band
    )

    b08 = aligned_bands[Sentinel2Band.B08].astype(np.float32)
    b04 = aligned_bands[Sentinel2Band.B04].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B08: b08, Sentinel2Band.B04: b04},
        raster.metadata,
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
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, ref_band
    )

    b03 = aligned_bands[Sentinel2Band.B03].astype(np.float32)
    b08 = aligned_bands[Sentinel2Band.B08].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B03: b03, Sentinel2Band.B08: b08},
        raster.metadata,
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
    ref_band = _validate_band_compatibility(raster.bands, band_transforms, band_crs, required)

    aligned_bands, ref_transform, ref_crs = _align_bands_to_reference(
        raster.bands, band_transforms, band_crs, ref_band
    )

    b03 = aligned_bands[Sentinel2Band.B03].astype(np.float32)
    b11 = aligned_bands[Sentinel2Band.B11].astype(np.float32)

    nodata_mask = _compute_nodata_mask(
        {Sentinel2Band.B03: b03, Sentinel2Band.B11: b11},
        raster.metadata,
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


__all__ = [
    "RASTERIO_AVAILABLE",
    "Sentinel2Band",
    "SENTINEL2_L2A_BAND_MAP",
    "SpectralIndex",
    "ProcessingError",
    "InvalidRasterError",
    "MissingBandError",
    "BandMismatchError",
    "RasterMetadata",
    "SpectralIndexResult",
    "ValidatedRaster",
    "validate_sentinel2_l2a_raster",
    "calculate_ndvi",
    "calculate_ndwi",
    "calculate_mndwi",
    "calculate_spectral_index",
    "write_spectral_index_geotiff",
    "read_spectral_index_geotiff",
]