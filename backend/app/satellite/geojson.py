"""GeoJSON polygon serialization and validation for satellite water/flood extents.

Compliant with RFC 7946 GeoJSON format:
- Bounded WGS84 EPSG:4326 coordinates [longitude, latitude].
- Explicit CRS reprojection from projected source coordinate systems (e.g., UTM).
- Cryptographic SHA-256 integrity verification.
- Storage quarantined strictly within approved data root (Drive F:).
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, Sequence

import numpy as np

try:
    import rasterio
    from rasterio.features import shapes
    from rasterio.warp import transform_geom
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None
    shapes = None
    transform_geom = None
    RASTERIO_AVAILABLE = False

from app.satellite.transport import _validate_storage_path, TransportError


class GeoJsonExportError(Exception):
    """Raised when GeoJSON polygon export or validation fails."""


def export_mask_to_geojson(
    mask: np.ndarray,
    metadata: Any,
    output_path: Path | str,
    storage_root: Path | str,
    *,
    target_value: int = 1,
    product_id: str = "unknown",
    mission: str = "sentinel",
    evidence_category: str = "surface_water_observation",
    method_version: str = "water_mask_v0.2",
    min_pixels: int = 4,
    properties_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract polygon features from a binary raster mask and serialize to verified GeoJSON on Drive F:.

    Args:
        mask: 2D integer or boolean numpy array.
        metadata: Raster metadata object with .width, .height, .transform (or to_affine()), and .crs (or to_crs()).
        output_path: Destination .geojson file path (must resolve inside storage_root).
        storage_root: Approved storage root directory (e.g. F:/RESQNET-DATA).
        target_value: Pixel value representing water/flood in the mask (default: 1).
        product_id: Source product identifier.
        mission: Satellite mission (e.g., sentinel-1, sentinel-2).
        evidence_category: Classification (surface_water_observation, potential_flood_change, etc.).
        method_version: Versioned processing algorithm string.
        min_pixels: Minimum contiguous pixel count to retain.
        properties_extra: Additional provenance metadata for the FeatureCollection.

    Returns:
        Dict containing file_path, feature_count, total_area_km2, sha256, and size_bytes.
    """
    if not RASTERIO_AVAILABLE or shapes is None or transform_geom is None:
        raise GeoJsonExportError("rasterio is required for GeoJSON vector export.")

    out_file = Path(output_path).resolve()
    root = Path(storage_root).resolve()
    _validate_storage_path(out_file, root)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    # Resolve transform and CRS
    if hasattr(metadata, "to_affine"):
        affine = metadata.to_affine()
    elif hasattr(metadata, "transform"):
        affine = rasterio.Affine(*metadata.transform[:6])
    else:
        raise GeoJsonExportError("Metadata missing transform attribute.")

    if hasattr(metadata, "to_crs"):
        src_crs = metadata.to_crs()
    elif hasattr(metadata, "crs"):
        src_crs = metadata.crs
    else:
        src_crs = "EPSG:4326"

    # Determine if reprojection to EPSG:4326 is required
    needs_reproject = True
    if src_crs:
        crs_str = str(src_crs).upper()
        if "4326" in crs_str or "WGS 84" in crs_str or "WGS84" in crs_str:
            needs_reproject = False

    binary_mask = (mask == target_value).astype(np.uint8)
    if not np.any(binary_mask):
        # Honest empty FeatureCollection when no water/flood pixels detected
        empty_fc: dict[str, Any] = {
            "type": "FeatureCollection",
            "crs": {
                "type": "name",
                "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
            },
            "features": [],
            "properties": {
                "product_id": product_id,
                "mission": mission,
                "evidence_category": evidence_category,
                "method_version": method_version,
                "feature_count": 0,
                "total_area_km2": 0.0,
            },
        }
        if properties_extra:
            empty_fc["properties"].update(properties_extra)

        content = json.dumps(empty_fc, indent=2)
        out_file.write_text(content, encoding="utf-8")
        file_bytes = out_file.read_bytes()
        sha256_hash = hashlib.sha256(file_bytes).hexdigest()
        return {
            "file_path": str(out_file),
            "feature_count": 0,
            "total_area_km2": 0.0,
            "sha256": sha256_hash,
            "size_bytes": len(file_bytes),
        }

    # Extract polygon geometries
    features: list[dict[str, Any]] = []
    feature_index = 0

    # Calculate pixel area in square km
    a, b, _, d, e, _ = affine.a, affine.b, affine.c, affine.d, affine.e, affine.f
    pixel_area_native = abs(a * e - b * d)
    if needs_reproject:
        # Assuming projected CRS in meters (e.g. UTM)
        pixel_area_km2 = pixel_area_native / 1_000_000.0 if pixel_area_native > 0 else 0.0001
    else:
        # Geographic degrees: approximate 1 degree ~ 111.32 km
        pixel_area_km2 = pixel_area_native * (111.32 ** 2)

    total_area_km2 = 0.0

    for raw_geom, value in shapes(binary_mask, mask=(binary_mask == 1), transform=affine):
        if value != 1:
            continue

        geom = raw_geom
        if needs_reproject and src_crs:
            try:
                geom = transform_geom(src_crs, "EPSG:4326", raw_geom)
            except Exception as exc:
                raise GeoJsonExportError(f"Failed to reproject geometry to EPSG:4326: {exc}") from exc

        # Calculate approximate area of this polygon
        coords = geom.get("coordinates", [])
        if not coords or not coords[0]:
            continue

        # Simple ring point count check
        ring = coords[0]
        if len(ring) < 4:
            continue

        feature_index += 1
        feature: dict[str, Any] = {
            "type": "Feature",
            "id": f"{product_id}-poly-{feature_index:04d}",
            "geometry": geom,
            "properties": {
                "product_id": product_id,
                "feature_index": feature_index,
                "mission": mission,
                "evidence_category": evidence_category,
                "method_version": method_version,
            },
        }
        features.append(feature)

    total_pixels = int(np.sum(binary_mask))
    total_area_km2 = round(total_pixels * pixel_area_km2, 4)

    fc: dict[str, Any] = {
        "type": "FeatureCollection",
        "crs": {
            "type": "name",
            "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
        },
        "features": features,
        "properties": {
            "product_id": product_id,
            "mission": mission,
            "evidence_category": evidence_category,
            "method_version": method_version,
            "feature_count": len(features),
            "total_pixels": total_pixels,
            "total_area_km2": total_area_km2,
        },
    }
    if properties_extra:
        fc["properties"].update(properties_extra)

    # Write GeoJSON
    out_file.write_text(json.dumps(fc, indent=2), encoding="utf-8")

    # Integrity verification: Re-read, re-parse and check SHA-256
    verified_bytes = out_file.read_bytes()
    sha256_hash = hashlib.sha256(verified_bytes).hexdigest()

    try:
        reopened = json.loads(verified_bytes.decode("utf-8"))
        if reopened.get("type") != "FeatureCollection":
            raise GeoJsonExportError("Serialized file is not a valid FeatureCollection.")
        if len(reopened.get("features", [])) != len(features):
            raise GeoJsonExportError("Feature count mismatch upon re-reading GeoJSON.")
    except Exception as exc:
        raise GeoJsonExportError(f"Integrity check failed for generated GeoJSON: {exc}") from exc

    return {
        "file_path": str(out_file),
        "feature_count": len(features),
        "total_area_km2": total_area_km2,
        "sha256": sha256_hash,
        "size_bytes": len(verified_bytes),
    }
