"""Sentinel-1 GRD SAR radar processing foundation.

This module provides validated radiometric calibration, Lee speckle filtering,
dual-polarization (VV/VH) flood water extraction, multi-temporal SAR change detection,
and geospatial GeoTIFF output generation for Sentinel-1 Ground Range Detected (GRD) products.

All processing operates deterministically on real or synthetic SAR data, preserves
geospatial metadata (CRS, Affine geotransform), and handles invalid/NoData pixels explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
import math
from pathlib import Path
from typing import Any, Iterable, Literal, Sequence
import warnings
import xml.etree.ElementTree as ET

import numpy as np

try:
    from scipy.ndimage import uniform_filter
    SCIPY_AVAILABLE = True
except ImportError:  # pragma: no cover
    uniform_filter = None  # type: ignore
    SCIPY_AVAILABLE = False

try:
    import rasterio
    from rasterio.crs import CRS
    from rasterio.features import shapes
    from rasterio.transform import Affine
    from rasterio.warp import Resampling, reproject
    RASTERIO_AVAILABLE = True
except ImportError:  # pragma: no cover
    rasterio = None  # type: ignore
    CRS = None  # type: ignore
    Affine = None  # type: ignore
    Resampling = None  # type: ignore
    reproject = None  # type: ignore
    shapes = None  # type: ignore
    RASTERIO_AVAILABLE = False


class Sentinel1Polarization(str, Enum):
    """Sentinel-1 polarizations for SAR products."""

    VV = "VV"
    VH = "VH"
    HH = "HH"
    HV = "HV"


class SarProcessingError(Exception):
    """Base exception for SAR processing failures."""

    def __init__(self, message: str, *, category: str = "sar_processing_error") -> None:
        super().__init__(message)
        self.category = category
        self.detail = message


class InvalidSarRasterError(SarProcessingError):
    """Raised when SAR raster input fails validation."""

    def __init__(self, message: str) -> None:
        super().__init__(message, category="invalid_sar_raster")


class MissingPolarizationError(SarProcessingError):
    """Raised when a required polarization channel is missing."""

    def __init__(self, message: str) -> None:
        super().__init__(message, category="missing_polarization")


@dataclass(frozen=True)
class SarRasterMetadata:
    """Immutable geospatial and radar metadata for Sentinel-1 GRD products."""

    width: int
    height: int
    crs: str  # WKT or EPSG string
    transform: tuple[float, float, float, float, float, float]  # Affine (a, b, c, d, e, f)
    nodata: float | None
    polarizations: tuple[Sentinel1Polarization, ...]
    dtype: str
    resolution_meters: float = 10.0
    instrument_mode: str = "IW"  # Interferometric Wide swath
    product_type: str = "GRD"
    acquired_at: datetime | None = None

    def to_affine(self) -> Affine:
        if not RASTERIO_AVAILABLE:
            raise SarProcessingError("Rasterio is not available", category="dependency_missing")
        return Affine(*self.transform)

    def to_crs(self) -> CRS:
        if not RASTERIO_AVAILABLE:
            raise SarProcessingError("Rasterio is not available", category="dependency_missing")
        if not self.crs:
            return CRS.from_epsg(4326)
        if self.crs.startswith("EPSG:") or self.crs.isdigit():
            return CRS.from_string(self.crs)
        try:
            return CRS.from_wkt(self.crs)
        except Exception:
            return CRS.from_string(self.crs)


@dataclass
class ValidatedSarRaster:
    """Validated in-memory Sentinel-1 GRD raster with polarimetric channels."""

    metadata: SarRasterMetadata
    # Raw Digital Numbers (DN) or amplitudes per polarization
    data: dict[Sentinel1Polarization, np.ndarray]
    # Linear sigma nought (sigma0) backscatter
    calibrated_linear: dict[Sentinel1Polarization, np.ndarray] = field(default_factory=dict)
    # Decibels sigma nought (sigma0_dB = 10 * log10(sigma0))
    calibrated_db: dict[Sentinel1Polarization, np.ndarray] = field(default_factory=dict)
    # Speckle-filtered decibel backscatter
    speckle_filtered_db: dict[Sentinel1Polarization, np.ndarray] = field(default_factory=dict)
    # Calibration provenance metadata (e.g. range LUT vs nominal scalar)
    calibration_metadata: dict[str, Any] = field(default_factory=dict)

    def has_polarization(self, pol: Sentinel1Polarization | str) -> bool:
        if isinstance(pol, str):
            try:
                pol = Sentinel1Polarization(pol.upper())
            except ValueError:
                return False
        return pol in self.data

    def get_polarization(self, pol: Sentinel1Polarization | str) -> np.ndarray:
        if isinstance(pol, str):
            pol = Sentinel1Polarization(pol.upper())
        if pol not in self.data:
            raise MissingPolarizationError(f"Polarization {pol.value} is not present in raster.")
        return self.data[pol]


@dataclass(frozen=True)
class SarWaterClassificationResult:
    """Results of SAR-based surface water / flood classification."""

    # Binary mask: 1 = water, 0 = non-water, 255 = nodata/invalid
    water_mask: np.ndarray
    water_pixel_count: int
    valid_pixel_count: int
    water_fraction: float
    estimated_water_area_km2: float
    threshold_vv_db: float | None
    threshold_vh_db: float | None
    method: str
    metadata: SarRasterMetadata
    provenance: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SarChangeDetectionResult:
    """Results of multi-temporal SAR backscatter change detection (event vs baseline)."""

    # Backscatter difference in dB (event_dB - baseline_dB)
    difference_db: np.ndarray
    # Inundation mask: 1 = newly inundated (significant drop), 2 = persistent water, 0 = no change, 255 = invalid
    inundation_mask: np.ndarray
    newly_inundated_pixels: int
    persistent_water_pixels: int
    total_valid_pixels: int
    newly_inundated_area_km2: float
    drop_threshold_db: float
    metadata: SarRasterMetadata
    provenance: dict[str, Any] = field(default_factory=dict)


def _require_rasterio() -> None:
    if not RASTERIO_AVAILABLE:
        raise SarProcessingError(
            "Rasterio/GDAL is not available in the current environment.",
            category="dependency_missing",
        )


def _require_scipy() -> None:
    if not SCIPY_AVAILABLE:
        raise SarProcessingError(
            "SciPy is not available for SAR speckle filtering.",
            category="dependency_missing",
        )


def validate_sentinel1_grd_raster(
    source: str | Path | dict[str, Any],
    *,
    required_polarizations: Sequence[Sentinel1Polarization | str] = (Sentinel1Polarization.VV,),
) -> ValidatedSarRaster:
    """Validate and load Sentinel-1 GRD raster data.

    Accepts:
    - Path to a single multi-band GeoTIFF file with polarizations.
    - Path to a directory (or SAFE structure) containing polarization files (*vv*.tif*, *vh*.tif*).
    - In-memory dict with keys 'metadata' and 'data' (for synthetic testing).
    """
    normalized_required = [
        Sentinel1Polarization(p.upper()) if isinstance(p, str) else p
        for p in required_polarizations
    ]

    # Handle in-memory dict (test fixture)
    if isinstance(source, dict):
        metadata = source.get("metadata")
        data = source.get("data")
        if not isinstance(metadata, SarRasterMetadata) or not isinstance(data, dict):
            raise InvalidSarRasterError("Invalid in-memory SAR fixture dictionary.")
        for req in normalized_required:
            if req not in data:
                raise MissingPolarizationError(f"Required polarization {req.value} is missing.")
        return ValidatedSarRaster(metadata=metadata, data=data)

    _require_rasterio()
    src_path = Path(source)
    if not src_path.exists():
        raise InvalidSarRasterError(f"SAR source path does not exist: {src_path}")

    # Case A: Directory (e.g. unpacked SAFE archive or folder of TIFFs)
    if src_path.is_dir():
        return _load_sar_from_directory(src_path, normalized_required)

    # Case B: Single GeoTIFF file
    return _load_sar_from_file(src_path, normalized_required)


def _load_sar_from_file(
    path: Path,
    required: list[Sentinel1Polarization],
) -> ValidatedSarRaster:
    _require_rasterio()
    try:
        with rasterio.open(path) as src:
            if src.count < 1:
                raise InvalidSarRasterError(f"File {path.name} contains no raster bands.")

            descriptions = src.descriptions or ()
            # Map bands by description or default order (Band 1: VV, Band 2: VH)
            pol_map: dict[Sentinel1Polarization, int] = {}
            for idx, desc in enumerate(descriptions, start=1):
                if desc:
                    desc_upper = desc.upper().strip()
                    for pol in Sentinel1Polarization:
                        if pol.value in desc_upper:
                            pol_map[pol] = idx

            # Fallback if no descriptions: Band 1=VV, Band 2=VH (standard S1 dual-pol order)
            if not pol_map:
                if src.count >= 1:
                    pol_map[Sentinel1Polarization.VV] = 1
                if src.count >= 2:
                    pol_map[Sentinel1Polarization.VH] = 2

            for req in required:
                if req not in pol_map:
                    raise MissingPolarizationError(
                        f"Required polarization {req.value} not found in {path.name}."
                    )

            data: dict[Sentinel1Polarization, np.ndarray] = {}
            for pol, band_idx in pol_map.items():
                band_data = src.read(band_idx).astype(np.float32)
                data[pol] = band_data

            metadata = SarRasterMetadata(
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
                nodata=src.nodata if src.nodata is not None else 0.0,
                polarizations=tuple(data.keys()),
                dtype=str(src.dtypes[0]),
            )
            return ValidatedSarRaster(metadata=metadata, data=data)
    except Exception as exc:
        if isinstance(exc, SarProcessingError):
            raise
        raise InvalidSarRasterError(f"Failed to open SAR raster {path.name}: {exc}") from exc


def _load_sar_from_directory(
    directory: Path,
    required: list[Sentinel1Polarization],
) -> ValidatedSarRaster:
    _require_rasterio()
    # Search for files with polarization in name (e.g. s1a-iw-grd-vv-*.tiff or *vv*.tif)
    pol_files: dict[Sentinel1Polarization, Path] = {}
    for file_path in directory.rglob("*"):
        if not file_path.is_file() or file_path.suffix.lower() not in {".tif", ".tiff"}:
            continue
        name_lower = file_path.stem.lower()
        for pol in Sentinel1Polarization:
            pol_str = pol.value.lower()
            if f"-{pol_str}-" in name_lower or f"_{pol_str}_" in name_lower or name_lower.endswith(f"_{pol_str}") or name_lower.endswith(f"-{pol_str}"):
                if pol not in pol_files:
                    pol_files[pol] = file_path

    for req in required:
        if req not in pol_files:
            raise MissingPolarizationError(
                f"Required polarization {req.value} file not found in {directory}."
            )

    data: dict[Sentinel1Polarization, np.ndarray] = {}
    ref_meta: SarRasterMetadata | None = None

    for pol, file_path in pol_files.items():
        with rasterio.open(file_path) as src:
            arr = src.read(1).astype(np.float32)
            if ref_meta is None:
                ref_meta = SarRasterMetadata(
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
                    nodata=src.nodata if src.nodata is not None else 0.0,
                    polarizations=tuple(pol_files.keys()),
                    dtype=str(src.dtypes[0]),
                )
            else:
                if (src.width, src.height) != (ref_meta.width, ref_meta.height):
                    raise InvalidSarRasterError(
                        f"Polarization {pol.value} dimensions ({src.width}x{src.height}) "
                        f"mismatch reference ({ref_meta.width}x{ref_meta.height})."
                    )
            data[pol] = arr

    if ref_meta is None:
        raise InvalidSarRasterError(f"No valid SAR polarization rasters found in {directory}.")

    return ValidatedSarRaster(metadata=ref_meta, data=data)


def parse_sentinel1_calibration_xml(
    xml_path: str | Path,
    target_width: int | None = None,
) -> np.ndarray | None:
    """Parse ESA Sentinel-1 calibration XML (annotation/calibration/calibration-s1*.xml).

    Extracts sigmaNought calibration vectors across range pixels in accordance with
    the Sentinel-1 Level-1 Product Definition (ESA-EOPG-CSCOP-TN-0002).
    If target_width is provided, interpolates the calibration vector to the target image width.
    """
    path = Path(xml_path)
    if not path.is_file():
        return None
    try:
        tree = ET.parse(path)
        root = tree.getroot()
        # Find calibration vectors: <calibrationVectorList><calibrationVector>
        vectors = root.findall(".//calibrationVector")
        if not vectors:
            return None

        # Extract first vector or average across vectors
        all_luts: list[tuple[np.ndarray, np.ndarray]] = []
        for vec in vectors:
            pix_elem = vec.find("pixel")
            sig_elem = vec.find("sigmaNought")
            if pix_elem is not None and sig_elem is not None and pix_elem.text and sig_elem.text:
                pixels = np.fromstring(pix_elem.text, sep=" ", dtype=np.float64)
                sigma = np.fromstring(sig_elem.text, sep=" ", dtype=np.float64)
                if len(pixels) > 1 and len(pixels) == len(sigma):
                    all_luts.append((pixels, sigma))

        if not all_luts:
            return None

        # Use the first representative calibration vector across range
        pixels, sigma = all_luts[0]
        if target_width is not None and target_width > 0:
            grid = np.arange(target_width, dtype=np.float64)
            interpolated = np.interp(grid, pixels, sigma)
            return interpolated.astype(np.float32)

        return sigma.astype(np.float32)
    except Exception:
        return None


def calibrate_sentinel1_backscatter(
    raster: ValidatedSarRaster,
    *,
    calibration_constant: float = 1000.0,
    calibration_lut: np.ndarray | None = None,
    noise_floor_db: float = -35.0,
) -> ValidatedSarRaster:
    """Calibrate raw digital numbers (DN) to backscatter sigma nought (linear and dB).

    Physical Formula for Sentinel-1 GRD (ESA S-1 IPF Radiometric Calibration):
    sigma0_linear = (DN^2) / (A_sigma^2)
    where A_sigma is the calibration factor from the product calibration LUT,
    or a nominal calibration_constant when processing isolated rasters without SAFE metadata.

    sigma0_dB = 10 * log10(max(sigma0_linear, 10^(noise_floor_db / 10)))

    Pixels with NoData or non-positive values are masked cleanly.
    """
    nodata = raster.metadata.nodata
    min_linear = 10.0 ** (noise_floor_db / 10.0)

    # Determine calibration factor array or scalar
    is_lut = False
    cal_factor: float | np.ndarray = float(calibration_constant)
    if calibration_lut is not None:
        if calibration_lut.ndim == 1 and len(calibration_lut) == raster.metadata.width:
            cal_factor = calibration_lut[np.newaxis, :]
            is_lut = True
        elif calibration_lut.ndim == 2 and calibration_lut.shape == (raster.metadata.height, raster.metadata.width):
            cal_factor = calibration_lut
            is_lut = True

    raster.calibration_metadata = {
        "method": "range_lut" if is_lut else "nominal_scalar",
        "nominal_constant": calibration_constant if not is_lut else None,
        "lut_shape": list(calibration_lut.shape) if is_lut and calibration_lut is not None else None,
        "noise_floor_db": noise_floor_db,
        "scientific_note": (
            "Calibration applied using ESA Sentinel-1 IPF range lookup table."
            if is_lut
            else "Nominal scalar calibration constant applied. Authoritative ESA product calibration requires range-dependent calibration vectors from annotation/calibration/ XML."
        ),
    }

    for pol, raw in raster.data.items():
        # Mask nodata
        mask_valid = np.isfinite(raw)
        if nodata is not None:
            mask_valid &= raw != nodata
        mask_valid &= raw > 0

        linear = np.full(raw.shape, np.nan, dtype=np.float32)
        db = np.full(raw.shape, np.nan, dtype=np.float32)

        if np.any(mask_valid):
            dn_valid = raw[mask_valid].astype(np.float64)
            if is_lut:
                cal_broadcast = np.broadcast_to(cal_factor, raw.shape)[mask_valid].astype(np.float64)
                cal_broadcast = np.where(cal_broadcast > 0, cal_broadcast, float(calibration_constant))
                lin_vals = (dn_valid ** 2) / (cal_broadcast ** 2)
            else:
                lin_vals = (dn_valid ** 2) / (float(calibration_constant) ** 2)

            linear[mask_valid] = lin_vals.astype(np.float32)

            # Convert to decibels with noise floor clamp
            clamped_lin = np.maximum(lin_vals, min_linear)
            db_vals = 10.0 * np.log10(clamped_lin)
            db[mask_valid] = db_vals.astype(np.float32)

        raster.calibrated_linear[pol] = linear
        raster.calibrated_db[pol] = db

    return raster


def lee_speckle_filter(
    image: np.ndarray,
    *,
    window_size: int = 7,
    enl: float = 4.9,
    nodata: float | None = None,
) -> np.ndarray:
    """Apply the standard Enhanced Lee Speckle Filter to SAR intensity/backscatter.

    Parameters:
    - image: 2D float32 array (linear power or intensity).
    - window_size: filter kernel width/height (odd integer, default 7).
    - enl: Equivalent Number of Looks (default 4.9 for Sentinel-1 IW GRD).
    - nodata: value to treat as missing data.

    Returns:
    - 2D float32 filtered image with preserved edges and suppressed speckle noise.
    """
    _require_scipy()
    if image.ndim != 2:
        raise SarProcessingError("Lee filter requires a 2D array.")
    if window_size % 2 == 0 or window_size < 3:
        raise SarProcessingError("Window size must be an odd integer >= 3.")

    valid_mask = np.isfinite(image)
    if nodata is not None:
        valid_mask &= image != nodata
    valid_mask &= image > 0

    filtered = np.copy(image)
    if not np.any(valid_mask):
        return filtered

    # Fill invalid with local median for convolution stability
    clean_image = np.where(valid_mask, image, 0.0)

    # Local mean and mean of squares
    local_mean = uniform_filter(clean_image, size=window_size, mode="reflect")
    local_sq_mean = uniform_filter(clean_image ** 2, size=window_size, mode="reflect")

    # Local variance
    local_var = np.maximum(0.0, local_sq_mean - local_mean ** 2)

    # Theoretical noise variance based on ENL
    # var_noise = (local_mean^2) / ENL
    noise_var = (local_mean ** 2) / float(enl)

    # Weighting factor: W = max(0, (var - noise_var) / var)
    weight = np.where(local_var > 0, np.maximum(0.0, (local_var - noise_var) / (local_var + 1e-8)), 0.0)
    weight = np.clip(weight, 0.0, 1.0)

    # Lee filtered estimate: R_hat = mean + W * (I - mean)
    result = local_mean + weight * (clean_image - local_mean)
    # Ensure positivity
    result = np.maximum(0.0, result)

    # Re-apply nodata mask
    filtered[valid_mask] = result[valid_mask].astype(np.float32)
    filtered[~valid_mask] = np.nan if nodata is None else nodata
    return filtered


def filter_sar_raster(
    raster: ValidatedSarRaster,
    *,
    window_size: int = 7,
    enl: float = 4.9,
) -> ValidatedSarRaster:
    """Filter all polarizations of a calibrated SAR raster using Lee filter.

    Computes filtered linear backscatter, then derives speckle_filtered_db.
    """
    if not raster.calibrated_linear:
        calibrate_sentinel1_backscatter(raster)

    for pol, lin in raster.calibrated_linear.items():
        filtered_lin = lee_speckle_filter(
            lin,
            window_size=window_size,
            enl=enl,
            nodata=np.nan,
        )
        # Convert filtered linear to dB
        valid = np.isfinite(filtered_lin) & (filtered_lin > 0)
        filtered_db = np.full(filtered_lin.shape, np.nan, dtype=np.float32)
        if np.any(valid):
            filtered_db[valid] = (10.0 * np.log10(np.maximum(1e-5, filtered_lin[valid]))).astype(np.float32)
        raster.speckle_filtered_db[pol] = filtered_db

    return raster


def classify_sar_flood_water(
    raster: ValidatedSarRaster,
    *,
    vv_threshold_db: float = -16.0,
    vh_threshold_db: float = -24.0,
    method: str = "dual_pol_threshold",
) -> SarWaterClassificationResult:
    """Classify water/inundation from calibrated and speckle-filtered SAR backscatter.

    Physics rationale:
    Smooth open water acts as a specular reflector for radar microwave pulses,
    scattering radar energy away from the sensor. This results in very dark pixels
    with extremely low backscatter (typically VV < -16 dB, VH < -24 dB).

    Returns SarWaterClassificationResult with binary mask and water area.
    """
    if not raster.speckle_filtered_db:
        filter_sar_raster(raster)

    has_vv = Sentinel1Polarization.VV in raster.speckle_filtered_db
    has_vh = Sentinel1Polarization.VH in raster.speckle_filtered_db

    if not has_vv and not has_vh:
        raise MissingPolarizationError("Neither VV nor VH backscatter is available for water classification.")

    height, width = raster.metadata.height, raster.metadata.width
    water_mask = np.zeros((height, width), dtype=np.uint8)
    valid_mask = np.ones((height, width), dtype=bool)

    if has_vv:
        vv_db = raster.speckle_filtered_db[Sentinel1Polarization.VV]
        vv_valid = np.isfinite(vv_db)
        valid_mask &= vv_valid
    if has_vh:
        vh_db = raster.speckle_filtered_db[Sentinel1Polarization.VH]
        vh_valid = np.isfinite(vh_db)
        valid_mask &= vh_valid

    # Decision rule
    if has_vv and has_vh:
        vv_db = raster.speckle_filtered_db[Sentinel1Polarization.VV]
        vh_db = raster.speckle_filtered_db[Sentinel1Polarization.VH]
        is_water = valid_mask & (vv_db < vv_threshold_db) & (vh_db < vh_threshold_db)
    elif has_vv:
        vv_db = raster.speckle_filtered_db[Sentinel1Polarization.VV]
        is_water = valid_mask & (vv_db < vv_threshold_db)
    else:
        vh_db = raster.speckle_filtered_db[Sentinel1Polarization.VH]
        is_water = valid_mask & (vh_db < vh_threshold_db)

    water_mask[valid_mask] = np.where(is_water[valid_mask], 1, 0)
    water_mask[~valid_mask] = 255  # NoData flag

    water_count = int(np.sum(is_water))
    valid_count = int(np.sum(valid_mask))
    water_fraction = (water_count / valid_count) if valid_count > 0 else 0.0

    # Calculate geographic area (m^2 to km^2)
    # Estimate pixel area from affine transform
    a, b, _, d, e, _ = raster.metadata.transform
    # Pixel area in CRS units (if projected, m^2; if geographic, approx degrees^2)
    pixel_area_m2 = abs(a * e - b * d)
    if "4326" in raster.metadata.crs or "WGS 84" in raster.metadata.crs:
        # Approximate 1 degree ~ 111,320m at equator
        pixel_area_km2 = pixel_area_m2 * (111.32 ** 2)
    else:
        # Assume CRS in meters
        pixel_area_km2 = (pixel_area_m2 / 1_000_000.0) if pixel_area_m2 > 0 else 0.0001

    total_water_area_km2 = round(water_count * pixel_area_km2, 4)

    provenance = {
        "sensor": "Sentinel-1 C-SAR",
        "product_type": raster.metadata.product_type,
        "instrument_mode": raster.metadata.instrument_mode,
        "polarizations_used": [p.value for p in raster.speckle_filtered_db.keys()],
        "vv_threshold_db": vv_threshold_db if has_vv else None,
        "vh_threshold_db": vh_threshold_db if has_vh else None,
        "method": method,
        "algorithm_version": "sentinel1_grd_sar_flood_v1.0",
        "classified_at": datetime.now(timezone.utc).isoformat(),
    }

    return SarWaterClassificationResult(
        water_mask=water_mask,
        water_pixel_count=water_count,
        valid_pixel_count=valid_count,
        water_fraction=round(water_fraction, 4),
        estimated_water_area_km2=total_water_area_km2,
        threshold_vv_db=vv_threshold_db if has_vv else None,
        threshold_vh_db=vh_threshold_db if has_vh else None,
        method=method,
        metadata=raster.metadata,
        provenance=provenance,
    )


def calculate_sar_change_detection(
    baseline: ValidatedSarRaster,
    event: ValidatedSarRaster,
    *,
    drop_threshold_db: float = -3.0,
    vv_water_threshold_db: float = -16.0,
) -> SarChangeDetectionResult:
    """Multi-temporal SAR change detection for event vs baseline inundation mapping.

    Logic:
    1. Compares post-disaster event backscatter against dry pre-disaster baseline.
    2. Delta_dB = event_dB - baseline_dB.
    3. Pixels with significant backscatter drop (Delta_dB <= drop_threshold_db) AND
       event backscatter below the water threshold are flagged as newly inundated.
    4. Pixels with low backscatter in both baseline and event are flagged as persistent water.
    """
    if not baseline.speckle_filtered_db:
        filter_sar_raster(baseline)
    if not event.speckle_filtered_db:
        filter_sar_raster(event)

    # Use VV polarization for change detection (highest contrast between dry soil and water)
    pol = Sentinel1Polarization.VV if Sentinel1Polarization.VV in event.speckle_filtered_db else Sentinel1Polarization.VH
    if pol not in baseline.speckle_filtered_db:
        pol = next(iter(baseline.speckle_filtered_db.keys()))

    base_db = baseline.speckle_filtered_db[pol]
    event_db = event.speckle_filtered_db[pol]

    # Align dimensions if needed
    if base_db.shape != event_db.shape:
        raise SarProcessingError(
            f"Baseline shape {base_db.shape} and event shape {event_db.shape} mismatch. Reprojection required."
        )

    valid_mask = np.isfinite(base_db) & np.isfinite(event_db)
    diff_db = np.full(base_db.shape, np.nan, dtype=np.float32)
    diff_db[valid_mask] = (event_db[valid_mask] - base_db[valid_mask]).astype(np.float32)

    # Classify event water
    event_water = valid_mask & (event_db < vv_water_threshold_db)
    base_water = valid_mask & (base_db < vv_water_threshold_db)

    # Inundation mask:
    # 0 = No change / non-water
    # 1 = Newly inundated (backscatter dropped by >= |drop_threshold| and event is water)
    # 2 = Persistent water (water in both baseline and event)
    # 255 = Invalid
    inundation_mask = np.zeros(base_db.shape, dtype=np.uint8)

    persistent = base_water & event_water
    newly_inundated = valid_mask & (diff_db <= drop_threshold_db) & event_water & ~persistent

    inundation_mask[valid_mask] = 0
    inundation_mask[persistent] = 2
    inundation_mask[newly_inundated] = 1
    inundation_mask[~valid_mask] = 255

    new_count = int(np.sum(newly_inundated))
    persistent_count = int(np.sum(persistent))
    valid_count = int(np.sum(valid_mask))

    # Area calculation
    a, b, _, d, e, _ = event.metadata.transform
    pixel_area_m2 = abs(a * e - b * d)
    if "4326" in event.metadata.crs or "WGS 84" in event.metadata.crs:
        pixel_area_km2 = pixel_area_m2 * (111.32 ** 2)
    else:
        pixel_area_km2 = (pixel_area_m2 / 1_000_000.0) if pixel_area_m2 > 0 else 0.0001

    newly_inundated_km2 = round(new_count * pixel_area_km2, 4)

    provenance = {
        "sensor": "Sentinel-1 C-SAR",
        "polarization": pol.value,
        "drop_threshold_db": drop_threshold_db,
        "vv_water_threshold_db": vv_water_threshold_db,
        "algorithm": "sentinel1_grd_multitemporal_sar_change_v1.0",
        "calculated_at": datetime.now(timezone.utc).isoformat(),
    }

    return SarChangeDetectionResult(
        difference_db=diff_db,
        inundation_mask=inundation_mask,
        newly_inundated_pixels=new_count,
        persistent_water_pixels=persistent_count,
        total_valid_pixels=valid_count,
        newly_inundated_area_km2=newly_inundated_km2,
        drop_threshold_db=drop_threshold_db,
        metadata=event.metadata,
        provenance=provenance,
    )


def extract_flood_polygons_from_mask(
    mask: np.ndarray,
    metadata: SarRasterMetadata,
    *,
    target_value: int = 1,
    min_pixels: int = 4,
) -> list[dict[str, Any]]:
    """Extract GeoJSON polygon features from a binary raster mask."""
    _require_rasterio()
    if shapes is None:
        raise SarProcessingError("rasterio.features.shapes is not available.")

    binary = (mask == target_value).astype(np.uint8)
    affine = metadata.to_affine()

    features: list[dict[str, Any]] = []
    # Extract polygon rings
    for geom, value in shapes(binary, mask=(binary == 1), transform=affine):
        if value == 1:
            features.append(geom)

    return features


def write_sar_geotiff(
    data: np.ndarray,
    metadata: SarRasterMetadata,
    output_path: str | Path,
    *,
    dtype: str = "float32",
    nodata: float | None = -9999.0,
) -> Path:
    """Write a 2D SAR array as a georeferenced GeoTIFF."""
    _require_rasterio()
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    arr = data.astype(dtype)
    crs = metadata.to_crs()
    transform = metadata.to_affine()

    with rasterio.open(
        out,
        "w",
        driver="GTiff",
        height=metadata.height,
        width=metadata.width,
        count=1,
        dtype=dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
        compress="lzw",
    ) as dst:
        dst.write(arr, 1)

    return out


def read_sar_geotiff(path: str | Path) -> tuple[np.ndarray, SarRasterMetadata]:
    """Read a single-band SAR GeoTIFF and return (data, metadata)."""
    _require_rasterio()
    with rasterio.open(path) as src:
        data = src.read(1).astype(np.float32)
        meta = SarRasterMetadata(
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
            polarizations=(Sentinel1Polarization.VV,),
            dtype=str(src.dtypes[0]),
        )
        return data, meta
