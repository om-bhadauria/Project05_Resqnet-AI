"""Operator satellite imagery acquisition CLI.

Enables bounded, zero-cost acquisition of real Sentinel-1 SAR and Sentinel-2
multispectral imagery via Microsoft Planetary Computer's anonymous SAS token service.
All downloads and temporary files are strictly quarantined on Drive F: (approved data root).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sys
from typing import Any, Sequence

import httpx
import numpy as np

try:
    import rasterio
    RASTERIO_AVAILABLE = True
except ImportError:
    rasterio = None
    RASTERIO_AVAILABLE = False

from app.core.config import Settings
from app.core.database import Database
from app.core.models import SatelliteProductModel
from app.satellite.geojson import export_mask_to_geojson
from app.satellite.ingest import ingest_acquisition_to_database, DatabaseIngestionError
from app.satellite.provider import ProviderAsset
from app.satellite.transport import (
    MpcDownloadTransport,
    TransportError,
    _validate_storage_path,
)
from app.storage.config import StorageConfig
from app.storage.service import StorageService


DEFAULT_STORAGE_ROOT = Path("F:/RESQNET-DATA")
MPC_STAC_SEARCH_URL = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
MPC_TOKEN_URL = "https://planetarycomputer.microsoft.com/api/sas/v1/token"


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m app.satellite.acquire",
        description="RESQNET-AI Operator Satellite Acquisition Tool (MPC Anonymous SAS Path)",
    )
    parser.add_argument(
        "--sensor",
        choices=["sentinel-1", "sentinel-2", "both"],
        default="sentinel-1",
        help="Target satellite sensor (default: sentinel-1)",
    )
    parser.add_argument(
        "--bbox",
        nargs=4,
        type=float,
        required=True,
        metavar=("MIN_LON", "MIN_LAT", "MAX_LON", "MAX_LAT"),
        help="AOI bounding box coordinates in WGS84 degrees [min_lon, min_lat, max_lon, max_lat]",
    )
    parser.add_argument(
        "--start",
        type=str,
        default=None,
        help="Start date/time (ISO format, e.g. YYYY-MM-DD)",
    )
    parser.add_argument(
        "--end",
        type=str,
        default=None,
        help="End date/time (ISO format, e.g. YYYY-MM-DD)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Number of days to search back if --start is omitted (default: 30)",
    )
    parser.add_argument(
        "--max-cloud-cover",
        type=float,
        default=30.0,
        help="Maximum cloud cover percentage for Sentinel-2 (default: 30.0)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=3,
        help="Maximum candidate products to discover per sensor (default: 3)",
    )
    parser.add_argument(
        "--dry-run",
        "--discovery-only",
        action="store_true",
        dest="dry_run",
        help="Run discovery only; display candidate scenes and exit without downloading",
    )
    parser.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="Bypass interactive confirmation prompt before download",
    )
    parser.add_argument(
        "--storage-root",
        type=str,
        default=str(DEFAULT_STORAGE_ROOT),
        help=f"Approved satellite storage root directory (default: {DEFAULT_STORAGE_ROOT})",
    )
    parser.add_argument(
        "--process",
        action="store_true",
        help="Execute automated flood processing (SAR thresholding or optical water index) on acquired crop",
    )
    parser.add_argument(
        "--ingest-db",
        action="store_true",
        help="Persist acquisition metadata and derived flood/water extents into the database",
    )
    parser.add_argument(
        "--no-baseline",
        action="store_true",
        help="Skip multi-temporal baseline discovery, treating current scene as single-date observation",
    )
    parser.add_argument(
        "--baseline-days",
        type=int,
        default=30,
        help="Number of days to search back for pre-event baseline scene (default: 30)",
    )
    return parser.parse_args(args)


def validate_bbox(bbox: Sequence[float]) -> tuple[float, float, float, float]:
    if len(bbox) != 4:
        raise ValueError("Bounding box must contain exactly 4 coordinates.")
    min_lon, min_lat, max_lon, max_lat = bbox
    if not all(math.isfinite(x) for x in (min_lon, min_lat, max_lon, max_lat)):
        raise ValueError("Bounding box coordinates must be finite numbers.")
    if not (-180.0 <= min_lon < max_lon <= 180.0):
        raise ValueError(f"Invalid longitude range: [{min_lon}, {max_lon}]. Must be -180 <= min < max <= 180.")
    if not (-90.0 <= min_lat < max_lat <= 90.0):
        raise ValueError(f"Invalid latitude range: [{min_lat}, {max_lat}]. Must be -90 <= min < max <= 90.")
    return float(min_lon), float(min_lat), float(max_lon), float(max_lat)


def discover_products(
    client: httpx.Client,
    collection: str,
    bbox: tuple[float, float, float, float],
    start_dt: datetime,
    end_dt: datetime,
    limit: int = 5,
    max_cloud_cover: float | None = None,
) -> list[dict[str, Any]]:
    """Query MPC STAC search endpoint for matching candidate products."""
    start_iso = start_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    end_iso = end_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    payload: dict[str, Any] = {
        "collections": [collection],
        "bbox": list(bbox),
        "datetime": f"{start_iso}/{end_iso}",
        "limit": limit,
    }
    if max_cloud_cover is not None and collection == "sentinel-2-l2a":
        payload["query"] = {"eo:cloud_cover": {"lte": max_cloud_cover}}

    resp = client.post(MPC_STAC_SEARCH_URL, json=payload, timeout=25.0)
    if resp.status_code != 200:
        raise TransportError(f"MPC STAC search failed with HTTP {resp.status_code}: {resp.text[:200]}")

    features = resp.json().get("features", [])
    candidates = []
    for f in features:
        props = f.get("properties", {})
        cloud = props.get("eo:cloud_cover")
        if max_cloud_cover is not None and cloud is not None and float(cloud) > max_cloud_cover:
            continue
        candidates.append(f)
    return candidates


def stac_feature_to_model(feature: dict[str, Any]) -> SatelliteProductModel:
    """Convert STAC item dict into a transient SatelliteProductModel for transport operations."""
    props = feature.get("properties", {})
    assets_raw = feature.get("assets", {})
    asset_list = []
    for name, a in assets_raw.items():
        asset_list.append({
            "name": name,
            "href": a.get("href"),
            "roles": a.get("roles", ["data"] if a.get("type", "").startswith("image/tiff") else ["other"]),
            "media_type": a.get("type"),
            "size_bytes": a.get("file:size"),
            "checksum": a.get("file:checksum"),
            "requires_signing": False,
        })

    bbox = feature.get("bbox", [0.0, 0.0, 0.0, 0.0])
    dt_str = props.get("datetime") or props.get("start_datetime") or "2026-01-01T00:00:00Z"
    try:
        acquired_at = datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
    except Exception:
        acquired_at = datetime.now(timezone.utc)

    collection = feature.get("collection", "sentinel-1-grd")
    mission = "sentinel-1" if "sentinel-1" in collection else "sentinel-2"

    return SatelliteProductModel(
        id=f"prod-{hashlib.md5(feature['id'].encode()).hexdigest()[:12]}",
        organization_id="org-operator-cli",
        provider="mpc",
        collection=collection,
        provider_product_id=feature["id"],
        mission=mission,
        product_type="GRD" if mission == "sentinel-1" else "L2A",
        platform=props.get("platform"),
        instrument=props.get("instrument"),
        acquired_at=acquired_at,
        bbox_west=float(bbox[0]),
        bbox_south=float(bbox[1]),
        bbox_east=float(bbox[2]),
        bbox_north=float(bbox[3]),
        cloud_cover_percent=float(props.get("eo:cloud_cover")) if props.get("eo:cloud_cover") is not None else None,
        asset_metadata={
            "assets": asset_list,
            "proj:code": props.get("proj:code") or (f"EPSG:{props.get('proj:epsg')}" if props.get("proj:epsg") else None),
            "proj:transform": props.get("proj:transform"),
        },
        storage_status="not_stored",
    )


def discover_pre_event_baseline(
    client: httpx.Client,
    product: SatelliteProductModel,
    bbox: tuple[float, float, float, float],
    lookback_days: int = 30,
) -> SatelliteProductModel | None:
    """Discover an authentic pre-event reference baseline product from MPC STAC."""
    event_dt = product.acquired_at
    if event_dt.tzinfo is None:
        event_dt = event_dt.replace(tzinfo=timezone.utc)

    b_start = event_dt - timedelta(days=max(5, lookback_days))
    b_end = event_dt - timedelta(hours=6)

    try:
        max_cc = 25.0 if product.mission == "sentinel-2" else None
        candidates = discover_products(
            client=client,
            collection=product.collection,
            bbox=bbox,
            start_dt=b_start,
            end_dt=b_end,
            limit=5,
            max_cloud_cover=max_cc,
        )
        for item in candidates:
            if item["id"] == product.provider_product_id:
                continue
            item_model = stac_feature_to_model(item)
            if item_model.acquired_at < event_dt:
                return item_model
    except Exception:
        pass
    return None


def execute_acquisition(
    transport: MpcDownloadTransport,
    product: SatelliteProductModel,
    bbox: tuple[float, float, float, float],
    storage_root: Path,
    process_output: bool = False,
    no_baseline: bool = False,
    baseline_days: int = 30,
    ingest_db: bool = False,
) -> dict[str, Any]:
    """Execute bounded AOI acquisition, local processing, and optional database ingestion on Drive F:."""
    acq_dir = storage_root / "raw" / product.provider_product_id
    _validate_storage_path(acq_dir, storage_root)
    acq_dir.mkdir(parents=True, exist_ok=True)

    crop_result = transport.acquire_aoi_cropped(
        product=product,
        aoi_bbox=bbox,
        output_dir=acq_dir,
    )

    baseline_product: SatelliteProductModel | None = None
    baseline_crop: dict[str, Any] | None = None

    if process_output and not no_baseline:
        # Attempt baseline discovery
        baseline_product = discover_pre_event_baseline(
            client=transport._client,
            product=product,
            bbox=bbox,
            lookback_days=baseline_days,
        )
        if baseline_product:
            try:
                base_dir = storage_root / "raw" / baseline_product.provider_product_id
                _validate_storage_path(base_dir, storage_root)
                base_dir.mkdir(parents=True, exist_ok=True)
                baseline_crop = transport.acquire_aoi_cropped(
                    product=baseline_product,
                    aoi_bbox=bbox,
                    output_dir=base_dir,
                )
            except Exception as b_exc:
                baseline_product = None
                baseline_crop = None

    proc_result: dict[str, Any] | None = None
    if process_output:
        proc_result = run_local_processing(
            product=product,
            crop_result=crop_result,
            storage_root=storage_root,
            baseline_product=baseline_product,
            baseline_crop=baseline_crop,
        )

    db_result: dict[str, Any] | None = None
    if ingest_db:
        try:
            settings = Settings.from_environment(require_complete_satellite_credentials=False)
            db = Database(settings.database_url)
            with db.session() as session:
                db_result = ingest_acquisition_to_database(
                    session=session,
                    product=product,
                    crop_result=crop_result,
                    proc_result=proc_result,
                    storage_root=storage_root,
                    baseline_product=baseline_product,
                    aoi_bbox=bbox,
                )
        except Exception as exc:
            db_result = {"status": "failed", "error": str(exc)}

    return {
        "acquisition": crop_result,
        "processing": proc_result,
        "database_ingestion": db_result,
        "baseline_product": baseline_product.provider_product_id if baseline_product else None,
    }


def run_local_processing(
    product: SatelliteProductModel,
    crop_result: dict[str, Any],
    storage_root: Path,
    baseline_product: SatelliteProductModel | None = None,
    baseline_crop: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run genuine sensor-specific local processing with SCL masking, baseline comparison, and GeoJSON persistence."""
    derived_dir = storage_root / "derived" / product.provider_product_id
    _validate_storage_path(derived_dir, storage_root)
    derived_dir.mkdir(parents=True, exist_ok=True)

    assets_by_name = {a["name"].lower(): a for a in crop_result["acquired_assets"]}

    if product.mission == "sentinel-1":
        from app.satellite.sar import (
            validate_sentinel1_grd_raster,
            calibrate_sentinel1_backscatter,
            filter_sar_raster,
            classify_sar_flood_water,
            calculate_sar_change_detection,
            write_sar_geotiff,
        )
        vv_info = assets_by_name.get("vv")
        if not vv_info:
            return {"status": "skipped", "reason": "No VV polarization channel available for SAR processing"}

        sar_raster = validate_sentinel1_grd_raster(vv_info["file_path"], required_polarizations=["VV"])
        calibrate_sentinel1_backscatter(sar_raster)
        filter_sar_raster(sar_raster)

        # Baseline change detection if baseline crop is present
        change_result = None
        if baseline_product and baseline_crop:
            base_assets = {a["name"].lower(): a for a in baseline_crop.get("acquired_assets", [])}
            base_vv = base_assets.get("vv")
            if base_vv and Path(base_vv["file_path"]).exists():
                try:
                    base_sar = validate_sentinel1_grd_raster(base_vv["file_path"], required_polarizations=["VV"])
                    calibrate_sentinel1_backscatter(base_sar)
                    filter_sar_raster(base_sar)
                    # Align shapes if needed
                    if base_sar.speckle_filtered_db[base_sar.metadata.polarizations[0]].shape == sar_raster.speckle_filtered_db[sar_raster.metadata.polarizations[0]].shape:
                        change_result = calculate_sar_change_detection(
                            baseline=base_sar,
                            event=sar_raster,
                            drop_threshold_db=-3.0,
                            vv_water_threshold_db=-16.0,
                        )
                except Exception:
                    change_result = None

        if change_result is not None:
            evidence_category = "potential_flood_change"
            baseline_status = "paired"
            active_mask = change_result.inundation_mask
            out_mask_path = derived_dir / f"{product.provider_product_id}_sar_change_mask.tif"
            write_sar_geotiff(active_mask, sar_raster.metadata, out_mask_path, dtype="uint8", nodata=255)

            # Export newly inundated change polygons (value 1)
            out_geojson_path = derived_dir / f"{product.provider_product_id}_water_polygons.geojson"
            geojson_meta = export_mask_to_geojson(
                mask=active_mask,
                metadata=sar_raster.metadata,
                output_path=out_geojson_path,
                storage_root=storage_root,
                target_value=1,
                product_id=product.provider_product_id,
                mission="sentinel-1",
                evidence_category=evidence_category,
                method_version="sar_multitemporal_change_v1.0",
                properties_extra={
                    "baseline_product_id": baseline_product.provider_product_id if baseline_product else None,
                    "newly_inundated_pixels": change_result.newly_inundated_pixels,
                    "persistent_water_pixels": change_result.persistent_water_pixels,
                },
            )

            return {
                "sensor": "sentinel-1",
                "method": "sar_multitemporal_change_v1.0",
                "evidence_category": evidence_category,
                "baseline_status": baseline_status,
                "baseline_product_id": baseline_product.provider_product_id if baseline_product else None,
                "water_pixels": change_result.newly_inundated_pixels,
                "persistent_water_pixels": change_result.persistent_water_pixels,
                "total_valid_pixels": change_result.total_valid_pixels,
                "water_fraction": round(change_result.newly_inundated_pixels / max(1, change_result.total_valid_pixels), 4),
                "estimated_water_area_km2": change_result.newly_inundated_area_km2,
                "water_mask_file": str(out_mask_path),
                "geojson": geojson_meta,
                "flood_polygon_count": geojson_meta["feature_count"],
            }
        else:
            # Single-date observation (baseline unavailable)
            evidence_category = "surface_water_observation"
            baseline_status = "baseline_unavailable"
            classified = classify_sar_flood_water(sar_raster, vv_threshold_db=-16.0)

            out_mask_path = derived_dir / f"{product.provider_product_id}_sar_water_mask.tif"
            write_sar_geotiff(classified.water_mask, sar_raster.metadata, out_mask_path, dtype="uint8", nodata=255)

            out_geojson_path = derived_dir / f"{product.provider_product_id}_water_polygons.geojson"
            geojson_meta = export_mask_to_geojson(
                mask=classified.water_mask,
                metadata=sar_raster.metadata,
                output_path=out_geojson_path,
                storage_root=storage_root,
                target_value=1,
                product_id=product.provider_product_id,
                mission="sentinel-1",
                evidence_category=evidence_category,
                method_version="sar_backscatter_water_v0.2",
            )

            return {
                "sensor": "sentinel-1",
                "method": "sar_backscatter_water_v0.2",
                "evidence_category": evidence_category,
                "baseline_status": baseline_status,
                "water_pixels": classified.water_pixel_count,
                "total_valid_pixels": classified.valid_pixel_count,
                "water_fraction": round(classified.water_fraction, 4),
                "estimated_water_area_km2": classified.estimated_water_area_km2,
                "water_mask_file": str(out_mask_path),
                "geojson": geojson_meta,
                "flood_polygon_count": geojson_meta["feature_count"],
            }

    else:
        # Sentinel-2 Multispectral with SCL cloud/shadow masking
        from app.satellite.processing import (
            read_spectral_index_geotiff,
            write_spectral_index_geotiff,
            SpectralIndexResult,
            SpectralIndex,
        )
        b03_info = assets_by_name.get("b03")
        b11_info = assets_by_name.get("b11")
        scl_info = assets_by_name.get("scl")
        if not (b03_info and b11_info):
            return {"status": "skipped", "reason": "Requires both B03 (Green) and B11 (SWIR) for MNDWI"}

        b03_res = read_spectral_index_geotiff(b03_info["file_path"])
        b11_res = read_spectral_index_geotiff(b11_info["file_path"])
        b03_arr = b03_res.data
        b11_arr = b11_res.data

        # Align dimensions: resample B11 (20m) to B03 (10m) grid
        from scipy.ndimage import zoom
        if b03_arr.shape != b11_arr.shape:
            zoom_y = b03_arr.shape[0] / max(1, b11_arr.shape[0])
            zoom_x = b03_arr.shape[1] / max(1, b11_arr.shape[1])
            b11_aligned = zoom(b11_arr, (zoom_y, zoom_x), order=0)
            if b11_aligned.shape != b03_arr.shape:
                padded = np.zeros_like(b03_arr)
                h = min(padded.shape[0], b11_aligned.shape[0])
                w = min(padded.shape[1], b11_aligned.shape[1])
                padded[:h, :w] = b11_aligned[:h, :w]
                b11_aligned = padded
        else:
            b11_aligned = b11_arr

        # SCL Cloud and Shadow Masking
        scl_status = "missing_or_unreadable"
        cloud_pixels = 0
        cirrus_pixels = 0
        shadow_pixels = 0
        invalid_pixels = 0
        masked_out = np.zeros(b03_arr.shape, dtype=bool)

        if scl_info and Path(scl_info["file_path"]).exists():
            try:
                with rasterio.open(scl_info["file_path"]) as scl_src:
                    scl_arr = scl_src.read(1)
                # Align SCL (20m) to B03 (10m) grid using NEAREST NEIGHBOR (order=0)
                if scl_arr.shape != b03_arr.shape:
                    zy = b03_arr.shape[0] / max(1, scl_arr.shape[0])
                    zx = b03_arr.shape[1] / max(1, scl_arr.shape[1])
                    scl_aligned = zoom(scl_arr, (zy, zx), order=0)
                    if scl_aligned.shape != b03_arr.shape:
                        pad_scl = np.zeros_like(b03_arr, dtype=scl_arr.dtype)
                        h = min(pad_scl.shape[0], scl_aligned.shape[0])
                        w = min(pad_scl.shape[1], scl_aligned.shape[1])
                        pad_scl[:h, :w] = scl_aligned[:h, :w]
                        scl_aligned = pad_scl
                else:
                    scl_aligned = scl_arr

                # SCL classification classes:
                # 3: Cloud Shadow, 8: Cloud Medium, 9: Cloud High, 10: Cirrus
                # 0: NoData, 1: Defective, 2: Dark Area, 7: Unclassified
                cloud_mask = np.isin(scl_aligned, [8, 9])
                cirrus_mask = (scl_aligned == 10)
                shadow_mask = (scl_aligned == 3)
                inv_mask = np.isin(scl_aligned, [0, 1, 2, 7])

                cloud_pixels = int(np.sum(cloud_mask))
                cirrus_pixels = int(np.sum(cirrus_mask))
                shadow_pixels = int(np.sum(shadow_mask))
                invalid_pixels = int(np.sum(inv_mask))
                masked_out = cloud_mask | cirrus_mask | shadow_mask | inv_mask
                scl_status = "applied"
            except Exception:
                scl_status = "failed_to_load"

        denom = b03_arr + b11_aligned
        valid = (denom > 0) & np.isfinite(b03_arr) & np.isfinite(b11_aligned) & ~masked_out
        mndwi_arr = np.full(b03_arr.shape, np.nan, dtype=np.float32)
        mndwi_arr[valid] = np.clip((b03_arr[valid] - b11_aligned[valid]) / denom[valid], -1.0, 1.0)

        mndwi_res = SpectralIndexResult(
            index=SpectralIndex.MNDWI,
            data=mndwi_arr,
            metadata=b03_res.metadata,
            provenance={
                "sensor": "Sentinel-2 MSI",
                "formula": "(B03 - B11) / (B03 + B11)",
                "algorithm": "mndwi_spectral_v0.2",
                "scl_status": scl_status,
                "cloud_pixels": cloud_pixels,
                "shadow_pixels": shadow_pixels,
            },
        )

        out_mndwi_path = derived_dir / f"{product.provider_product_id}_mndwi.tif"
        write_spectral_index_geotiff(mndwi_res, str(out_mndwi_path))

        water_pixels = int(np.sum(mndwi_arr > 0.0))
        valid_pixels = int(np.sum(valid))
        total_px = b03_arr.size
        valid_coverage_pct = round(valid_pixels / max(1, total_px) * 100.0, 2)
        water_area_km2 = round(water_pixels * 0.0001, 4)

        # Multi-temporal optical change detection if baseline crop is present
        change_detected = False
        optical_change_meta = None
        target_val = 1
        if baseline_product and baseline_crop:
            base_assets = {a["name"].lower(): a for a in baseline_crop.get("acquired_assets", [])}
            base_b03 = base_assets.get("b03")
            base_b11 = base_assets.get("b11")
            base_scl = base_assets.get("scl")
            if base_b03 and base_b11 and Path(base_b03["file_path"]).exists() and Path(base_b11["file_path"]).exists():
                try:
                    b_b03_res = read_spectral_index_geotiff(base_b03["file_path"])
                    b_b11_res = read_spectral_index_geotiff(base_b11["file_path"])
                    b_b03_arr = b_b03_res.data
                    b_b11_arr = b_b11_res.data
                    if b_b03_arr.shape != b_b11_arr.shape:
                        from scipy.ndimage import zoom
                        zy = b_b03_arr.shape[0] / max(1, b_b11_arr.shape[0])
                        zx = b_b03_arr.shape[1] / max(1, b_b11_arr.shape[1])
                        b_b11_arr = zoom(b_b11_arr, (zy, zx), order=0)

                    b_scl_masked = np.zeros(b_b03_arr.shape, dtype=bool)
                    if base_scl and Path(base_scl["file_path"]).exists():
                        with rasterio.open(base_scl["file_path"]) as sb:
                            b_scl_raw = sb.read(1)
                        if b_scl_raw.shape != b_b03_arr.shape:
                            from scipy.ndimage import zoom
                            zy = b_b03_arr.shape[0] / max(1, b_scl_raw.shape[0])
                            zx = b_b03_arr.shape[1] / max(1, b_scl_raw.shape[1])
                            b_scl_raw = zoom(b_scl_raw, (zy, zx), order=0)
                        b_scl_masked = np.isin(b_scl_raw, [0, 1, 2, 3, 7, 8, 9, 10, 11])

                    b_denom = b_b03_arr + b_b11_arr
                    b_valid = (b_denom > 0) & np.isfinite(b_b03_arr) & np.isfinite(b_b11_arr) & ~b_scl_masked
                    b_mndwi_arr = np.full(b_b03_arr.shape, np.nan, dtype=np.float32)
                    b_mndwi_arr[b_valid] = np.clip((b_b03_arr[b_valid] - b_b11_arr[b_valid]) / b_denom[b_valid], -1.0, 1.0)

                    if b_mndwi_arr.shape == mndwi_arr.shape:
                        clear_both = valid & b_valid
                        water_event = clear_both & (mndwi_arr > 0.0)
                        water_base = clear_both & (b_mndwi_arr > 0.0)

                        persistent_px = int(np.sum(water_event & water_base))
                        new_water_mask = water_event & ~water_base & ((mndwi_arr - b_mndwi_arr) >= 0.15)
                        new_water_px = int(np.sum(new_water_mask))
                        receded_px = int(np.sum(water_base & ~water_event))

                        # Save multi-temporal change mask GeoTIFF
                        # 0=land, 1=potential_flood_change, 2=persistent_surface_water, 3=receded_water, 255=invalid/cloud
                        opt_change_mask = np.full(b03_arr.shape, 255, dtype=np.uint8)
                        opt_change_mask[clear_both] = 0
                        opt_change_mask[water_event & water_base] = 2
                        opt_change_mask[new_water_mask] = 1
                        opt_change_mask[water_base & ~water_event] = 3

                        out_change_tif = derived_dir / f"{product.provider_product_id}_optical_change_mask.tif"
                        with rasterio.open(
                            str(out_change_tif),
                            "w",
                            driver="GTiff",
                            width=b03_res.metadata.width,
                            height=b03_res.metadata.height,
                            count=1,
                            dtype="uint8",
                            crs=b03_res.metadata.to_crs(),
                            transform=b03_res.metadata.to_affine(),
                            nodata=255,
                            compress="deflate",
                        ) as dst:
                            dst.write(opt_change_mask, 1)
                            dst.set_band_description(1, "RESQNET_OPTICAL_WATER_CHANGE")
                            clear_land_px = int(np.sum(opt_change_mask == 0))
                            dst.update_tags(1, **{
                                "algorithm": "sentinel2_l2a_mndwi_change_v1.0",
                                "clear_land_pixels": str(clear_land_px),
                                "persistent_water_pixels": str(persistent_px),
                                "newly_observed_water_pixels": str(new_water_px),
                                "receded_water_pixels": str(receded_px),
                            })

                        change_detected = True
                        optical_change_meta = {
                            "clear_land_pixels": clear_land_px,
                            "clear_land_area_km2": round(clear_land_px * 0.0001, 4),
                            "persistent_water_pixels": persistent_px,
                            "persistent_water_area_km2": round(persistent_px * 0.0001, 4),
                            "newly_observed_water_pixels": new_water_px,
                            "newly_observed_water_area_km2": round(new_water_px * 0.0001, 4),
                            "receded_water_pixels": receded_px,
                            "receded_water_area_km2": round(receded_px * 0.0001, 4),
                            "change_mask_file": str(out_change_tif),
                        }
                except Exception as ex:
                    logging.getLogger(__name__).warning("Optical change detection calculation failed: %s", ex)

        if change_detected and optical_change_meta:
            if optical_change_meta["newly_observed_water_pixels"] > 10:
                evidence_category = "potential_flood_change"
                active_water_px = optical_change_meta["newly_observed_water_pixels"]
                active_water_area = optical_change_meta["newly_observed_water_area_km2"]
                target_val = 1
            else:
                evidence_category = "persistent_surface_water"
                active_water_px = optical_change_meta["persistent_water_pixels"]
                active_water_area = optical_change_meta["persistent_water_area_km2"]
                target_val = 2
            baseline_status = "paired"
            active_mask = opt_change_mask
            method_name = "mndwi_multitemporal_change_v1.0"
        else:
            evidence_category = "surface_water_observation"
            baseline_status = "baseline_unavailable"
            active_water_px = water_pixels
            active_water_area = water_area_km2
            active_mask = np.zeros(b03_arr.shape, dtype=np.uint8)
            active_mask[(mndwi_arr > 0.0) & valid] = 1
            active_mask[~valid] = 255
            method_name = "mndwi_scl_masked_v0.2"
            target_val = 1

        out_geojson_path = derived_dir / f"{product.provider_product_id}_water_polygons.geojson"
        geojson_meta = export_mask_to_geojson(
            mask=active_mask,
            metadata=b03_res.metadata,
            output_path=out_geojson_path,
            storage_root=storage_root,
            target_value=target_val,
            product_id=product.provider_product_id,
            mission="sentinel-2",
            evidence_category=evidence_category,
            method_version=method_name,
            properties_extra={
                "scl_status": scl_status,
                "cloud_pixels": cloud_pixels,
                "shadow_pixels": shadow_pixels,
                "valid_coverage_percent": valid_coverage_pct,
                **(optical_change_meta or {}),
            },
        )

        return {
            "sensor": "sentinel-2",
            "method": method_name,
            "evidence_category": evidence_category,
            "baseline_status": baseline_status,
            "baseline_product_id": baseline_product.provider_product_id if (baseline_product and change_detected) else None,
            "scl_status": scl_status,
            "cloud_pixels": cloud_pixels,
            "cirrus_pixels": cirrus_pixels,
            "shadow_pixels": shadow_pixels,
            "invalid_pixels": invalid_pixels,
            "total_pixels": total_px,
            "total_valid_pixels": valid_pixels,
            "valid_coverage_percent": valid_coverage_pct,
            "water_pixels": active_water_px,
            "water_fraction": round(active_water_px / max(1, valid_pixels), 4),
            "estimated_water_area_km2": active_water_area,
            "mndwi_index_file": str(out_mndwi_path),
            "change_details": optical_change_meta,
            "geojson": geojson_meta,
            "flood_polygon_count": geojson_meta["feature_count"],
        }


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        bbox = validate_bbox(args.bbox)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    storage_root = Path(args.storage_root).resolve()
    try:
        _validate_storage_path(storage_root, storage_root)
    except TransportError as exc:
        print(f"Storage Error: {exc}", file=sys.stderr)
        return 1

    # Date handling
    now_utc = datetime.now(timezone.utc)
    if args.end:
        try:
            end_dt = datetime.fromisoformat(args.end).replace(tzinfo=timezone.utc)
        except Exception:
            print("Error: Invalid --end date format (expected YYYY-MM-DD)", file=sys.stderr)
            return 1
    else:
        end_dt = now_utc

    if args.start:
        try:
            start_dt = datetime.fromisoformat(args.start).replace(tzinfo=timezone.utc)
        except Exception:
            print("Error: Invalid --start date format (expected YYYY-MM-DD)", file=sys.stderr)
            return 1
    else:
        start_dt = end_dt - timedelta(days=max(1, args.days))

    # Storage status
    storage_config = StorageConfig.from_settings(
        Settings.from_environment(require_complete_satellite_credentials=False)
    )
    storage_service = StorageService(storage_config)
    snapshot = storage_service.snapshot()

    print("================================================================================")
    print("RESQNET-AI OPERATOR SATELLITE ACQUISITION CLI (MPC ANONYMOUS SAS PATH)")
    print("================================================================================")
    print(f"Storage Root:        {storage_root}")
    print(f"Volume Free Space:   {snapshot.volume_free_bytes / (1024**3):.2f} GiB")
    print(f"Logical Quota:       {snapshot.quota_bytes / (1024**3):.2f} GiB (Remaining: {snapshot.quota_remaining_bytes / (1024**3):.2f} GiB)")
    print(f"Target AOI Bounding: [{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}]")
    print(f"Date Range (UTC):    {start_dt.strftime('%Y-%m-%d')} to {end_dt.strftime('%Y-%m-%d')}")
    print(f"Sensor Target:       {args.sensor}")
    print(f"Database Ingestion:  {'ENABLED (--ingest-db)' if args.ingest_db else 'OFF'}")
    print(f"Baseline Search:     {'DISABLED (--no-baseline)' if args.no_baseline else f'ENABLED (lookback {args.baseline_days}d)'}")
    print("--------------------------------------------------------------------------------")

    client = httpx.Client(timeout=30.0, follow_redirects=True)
    transport = MpcDownloadTransport(client=client, storage_root=storage_root)

    collections = []
    if args.sensor in ("sentinel-1", "both"):
        collections.append("sentinel-1-grd")
    if args.sensor in ("sentinel-2", "both"):
        collections.append("sentinel-2-l2a")

    discovered_by_collection: dict[str, list[dict[str, Any]]] = {}
    total_discovered = 0

    print("Searching Microsoft Planetary Computer public STAC catalog...")
    for col in collections:
        max_cc = args.max_cloud_cover if col == "sentinel-2-l2a" else None
        items = discover_products(
            client=client,
            collection=col,
            bbox=bbox,
            start_dt=start_dt,
            end_dt=end_dt,
            limit=args.limit,
            max_cloud_cover=max_cc,
        )
        discovered_by_collection[col] = items
        total_discovered += len(items)
        print(f"  • {col}: {len(items)} matching scene(s) found.")

    if total_discovered == 0:
        print("No matching satellite products found within specified criteria.")
        return 0

    print("\nDiscovered Candidate Products:")
    for col, items in discovered_by_collection.items():
        for i, item in enumerate(items, 1):
            props = item.get("properties", {})
            cc_str = f" | Cloud: {props.get('eo:cloud_cover'):.1f}%" if props.get("eo:cloud_cover") is not None else ""
            assets = list(item.get("assets", {}).keys())
            print(f"  [{col}] {item['id']}")
            print(f"      Acquired: {props.get('datetime')}{cc_str}")
            print(f"      Assets:   {', '.join(assets[:8])}...")

    if args.dry_run:
        print("\n[DRY-RUN / DISCOVERY ONLY] Discovered products displayed. Download skipped as requested.")
        return 0

    # User confirmation before actual acquisition
    if not args.yes:
        print("\nPlanned Acquisition: Bounded AOI Windowed Crop (< 30 MB total)")
        print(f"Target Destination:  {storage_root / 'raw'}")
        response = input("Proceed with acquisition? [y/N]: ").strip().lower()
        if response not in ("y", "yes"):
            print("Acquisition cancelled by operator.")
            return 0

    # Execute bounded acquisitions
    print("\nExecuting Bounded AOI Windowed Acquisitions...")
    results = []
    for col, items in discovered_by_collection.items():
        for item in items:
            prod_model = stac_feature_to_model(item)
            print(f"\nProcessing product: {prod_model.provider_product_id} ({col})...")
            try:
                res = execute_acquisition(
                    transport=transport,
                    product=prod_model,
                    bbox=bbox,
                    storage_root=storage_root,
                    process_output=args.process,
                    no_baseline=args.no_baseline,
                    baseline_days=args.baseline_days,
                    ingest_db=args.ingest_db,
                )
                results.append(res)
                acq = res["acquisition"]
                print(f"  Successfully acquired {len(acq['acquired_assets'])} asset(s):")
                for a in acq["acquired_assets"]:
                    print(f"    • {a['name'].upper()}: {a['width']}x{a['height']} ({a['size_bytes'] / (1024**2):.2f} MB)")
                    print(f"      Path:   {a['file_path']}")
                    print(f"      SHA256: {a['sha256']}")

                if res.get("processing"):
                    proc = res["processing"]
                    print(f"  Automated Processing ({proc.get('method')}):")
                    print(f"    Evidence Category: {proc.get('evidence_category')}")
                    print(f"    Baseline Status:   {proc.get('baseline_status')}")
                    if proc.get("scl_status"):
                        print(f"    SCL Cloud Mask:    {proc.get('scl_status')} (Valid Surface: {proc.get('valid_coverage_percent')}%, Cloud: {proc.get('cloud_pixels')} px, Shadow: {proc.get('shadow_pixels')} px)")
                    print(f"    Water Fraction:    {proc.get('water_fraction') * 100:.2f}% ({proc.get('water_pixels')} pixels)")
                    if proc.get("flood_polygon_count") is not None:
                        print(f"    Flood Polygons:    {proc.get('flood_polygon_count')}")
                    if proc.get("geojson"):
                        gj = proc["geojson"]
                        print(f"    GeoJSON Vector:    {gj['file_path']} ({gj['feature_count']} features, SHA256: {gj['sha256'][:16]}...)")

                if res.get("database_ingestion"):
                    db_ing = res["database_ingestion"]
                    if db_ing.get("status") == "success":
                        print(f"  Database Ingestion:  SUCCESS")
                        print(f"    Product ID:        {db_ing.get('product_id')}")
                        print(f"    Acquisition ID:    {db_ing.get('acquisition_id')}")
                        print(f"    Extent ID:         {db_ing.get('extent_id')} ({db_ing.get('extent_area_km2')} km²)")
                    else:
                        print(f"  Database Ingestion:  FAILED ({db_ing.get('error')})", file=sys.stderr)

            except Exception as exc:
                print(f"  Failed acquisition for {prod_model.provider_product_id}: {exc}", file=sys.stderr)

    print("\n================================================================================")
    print(f"ACQUISITION COMPLETED: {len(results)} product(s) acquired and verified.")
    print("================================================================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
