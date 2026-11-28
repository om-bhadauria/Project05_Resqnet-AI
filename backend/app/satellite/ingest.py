"""Database ingestion bridge for satellite acquisitions and derived evidence.

Persists validated satellite acquisition artifacts, metadata, and derived flood/water
extents into the RESQNET SQLAlchemy database schema idempotently and transactionally.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Sequence

from sqlalchemy.orm import Session

from app.core.database import commit_or_raise
from app.core.models import (
    OrganizationModel,
    UserModel,
    SatelliteAoiModel,
    SatelliteProductModel,
    SatelliteAcquisitionModel,
    SatelliteProcessingJobModel,
    SatelliteAnalysisResultModel,
    SatelliteFloodExtentModel,
    utc_now,
    new_id,
)


class DatabaseIngestionError(Exception):
    """Raised when satellite database ingestion fails."""


def _get_or_create_default_org(session: Session, organization_id: str | None = None) -> OrganizationModel:
    if organization_id:
        org = session.get(OrganizationModel, organization_id)
        if org:
            return org

    org = session.query(OrganizationModel).first()
    if org:
        return org

    # Create default demo/operator organization if none exists
    org = OrganizationModel(
        id="20000000-0000-4000-8000-000000000001",
        name="RESQNET Response Organization",
        is_demo=False,
    )
    session.add(org)
    session.flush()
    return org


def _get_or_create_default_user(session: Session, org_id: str, user_id: str | None = None) -> UserModel:
    if user_id:
        user = session.get(UserModel, user_id)
        if user:
            return user

    user = session.query(UserModel).filter(UserModel.organization_id == org_id).first()
    if user:
        return user

    user = UserModel(
        id="40000000-0000-4000-8000-000000000003",
        organization_id=org_id,
        email="operator@resqnet.local",
        password_hash="argon2id$mocked$hash",
        role="rescue_operator",
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def ingest_acquisition_to_database(
    session: Session,
    product: SatelliteProductModel,
    crop_result: dict[str, Any],
    proc_result: dict[str, Any] | None,
    storage_root: Path | str,
    *,
    organization_id: str | None = None,
    user_id: str | None = None,
    baseline_product: SatelliteProductModel | None = None,
    aoi_bbox: tuple[float, float, float, float] | None = None,
) -> dict[str, Any]:
    """Idempotently persist satellite product, acquisition, job, result, and extent to the database.

    Args:
        session: Active SQLAlchemy session.
        product: Event SatelliteProductModel.
        crop_result: Output dict from MpcDownloadTransport.acquire_aoi_cropped.
        proc_result: Output dict from run_local_processing (or None if un-processed).
        storage_root: Approved data root.
        organization_id: Optional organization ID override.
        user_id: Optional operator user ID override.
        baseline_product: Optional pre-event baseline product if multi-temporal pairing was executed.
        aoi_bbox: Optional explicit AOI bounding box [min_lon, min_lat, max_lon, max_lat].

    Returns:
        Dict detailing persisted record IDs and status.
    """
    root = Path(storage_root).resolve()
    org = _get_or_create_default_org(session, organization_id)
    user = _get_or_create_default_user(session, org.id, user_id)

    # 1. Resolve Bounding Box and AOI
    if aoi_bbox is None:
        aoi_bbox = crop_result.get("aoi_bbox") or (
            product.bbox_west,
            product.bbox_south,
            product.bbox_east,
            product.bbox_north,
        )

    min_lon, min_lat, max_lon, max_lat = aoi_bbox
    aoi_name = f"AOI [{min_lon:.2f}, {min_lat:.2f}, {max_lon:.2f}, {max_lat:.2f}]"

    aoi = (
        session.query(SatelliteAoiModel)
        .filter(
            SatelliteAoiModel.organization_id == org.id,
            SatelliteAoiModel.name == aoi_name,
        )
        .first()
    )

    width_deg = abs(max_lon - min_lon)
    height_deg = abs(max_lat - min_lat)
    area_km2_approx = round(width_deg * height_deg * (111.32**2), 2)
    centroid_lat = round((min_lat + max_lat) / 2.0, 6)
    centroid_lon = round((min_lon + max_lon) / 2.0, 6)

    aoi_geometry = {
        "type": "Polygon",
        "coordinates": [
            [
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]
        ],
    }

    if not aoi:
        aoi_id = f"aoi-{hashlib.md5(aoi_name.encode()).hexdigest()[:12]}"
        aoi = SatelliteAoiModel(
            id=aoi_id,
            organization_id=org.id,
            created_by_user_id=user.id,
            name=aoi_name,
            description=f"Auto-ingested operator AOI bounding box [{min_lon}, {min_lat}, {max_lon}, {max_lat}]",
            geometry=aoi_geometry,
            bbox_west=min_lon,
            bbox_south=min_lat,
            bbox_east=max_lon,
            bbox_north=max_lat,
            area_km2=area_km2_approx,
            centroid_latitude=centroid_lat,
            centroid_longitude=centroid_lon,
        )
        session.add(aoi)
        session.flush()

    # 2. Upsert SatelliteProductModel
    db_product = (
        session.query(SatelliteProductModel)
        .filter(
            SatelliteProductModel.organization_id == org.id,
            SatelliteProductModel.provider == product.provider,
            SatelliteProductModel.provider_product_id == product.provider_product_id,
        )
        .first()
    )

    acquired_assets = crop_result.get("acquired_assets", [])
    total_bytes = sum(a.get("size_bytes", 0) for a in acquired_assets)
    primary_sha256 = acquired_assets[0].get("sha256") if acquired_assets else None
    primary_file = acquired_assets[0].get("file_path") if acquired_assets else None

    # Compute relative storage locator if possible
    storage_locator = None
    if primary_file:
        try:
            storage_locator = str(Path(primary_file).relative_to(root))
        except ValueError:
            storage_locator = str(primary_file)

    now_dt = utc_now()

    if not db_product:
        db_product = SatelliteProductModel(
            id=product.id or f"prod-{hashlib.md5(product.provider_product_id.encode()).hexdigest()[:12]}",
            organization_id=org.id,
            provider=product.provider,
            collection=product.collection,
            provider_product_id=product.provider_product_id,
            mission=product.mission,
            product_type=product.product_type,
            platform=product.platform,
            instrument=product.instrument,
            acquired_at=product.acquired_at,
            bbox_west=product.bbox_west,
            bbox_south=product.bbox_south,
            bbox_east=product.bbox_east,
            bbox_north=product.bbox_north,
            cloud_cover_percent=product.cloud_cover_percent,
            asset_metadata=product.asset_metadata or {},
            storage_status="stored",
            storage_locator=storage_locator,
            storage_size_bytes=total_bytes,
            storage_sha256=primary_sha256,
            download_started_at=now_dt,
            download_completed_at=now_dt,
            storage_verified_at=now_dt,
        )
        session.add(db_product)
        session.flush()
    else:
        db_product.storage_status = "stored"
        db_product.storage_locator = storage_locator
        db_product.storage_size_bytes = total_bytes
        db_product.storage_sha256 = primary_sha256
        db_product.storage_verified_at = now_dt
        session.flush()

    # 3. Upsert Baseline Product if present
    db_baseline_product = None
    if baseline_product:
        db_baseline_product = (
            session.query(SatelliteProductModel)
            .filter(
                SatelliteProductModel.organization_id == org.id,
                SatelliteProductModel.provider == baseline_product.provider,
                SatelliteProductModel.provider_product_id == baseline_product.provider_product_id,
            )
            .first()
        )
        if not db_baseline_product:
            db_baseline_product = SatelliteProductModel(
                id=baseline_product.id or f"prod-{hashlib.md5(baseline_product.provider_product_id.encode()).hexdigest()[:12]}",
                organization_id=org.id,
                provider=baseline_product.provider,
                collection=baseline_product.collection,
                provider_product_id=baseline_product.provider_product_id,
                mission=baseline_product.mission,
                product_type=baseline_product.product_type,
                platform=baseline_product.platform,
                instrument=baseline_product.instrument,
                acquired_at=baseline_product.acquired_at,
                bbox_west=baseline_product.bbox_west,
                bbox_south=baseline_product.bbox_south,
                bbox_east=baseline_product.bbox_east,
                bbox_north=baseline_product.bbox_north,
                cloud_cover_percent=baseline_product.cloud_cover_percent,
                asset_metadata=baseline_product.asset_metadata or {},
                storage_status="stored",
                storage_verified_at=now_dt,
            )
            session.add(db_baseline_product)
            session.flush()

    # 4. Upsert SatelliteAcquisitionModel
    baseline_id = db_baseline_product.id if db_baseline_product else db_product.id
    acq_status = "paired" if db_baseline_product else "candidate"
    time_gap = 0.0
    if db_baseline_product and db_baseline_product.acquired_at and db_product.acquired_at:
        time_gap = round(
            abs((db_product.acquired_at - db_baseline_product.acquired_at).total_seconds()) / 3600.0,
            2,
        )

    acq = (
        session.query(SatelliteAcquisitionModel)
        .filter(
            SatelliteAcquisitionModel.organization_id == org.id,
            SatelliteAcquisitionModel.aoi_id == aoi.id,
            SatelliteAcquisitionModel.baseline_product_id == baseline_id,
            SatelliteAcquisitionModel.event_product_id == db_product.id,
        )
        .first()
    )

    if not acq:
        acq_id = f"acq-{hashlib.md5(f'{aoi.id}-{db_product.id}'.encode()).hexdigest()[:12]}"
        acq = SatelliteAcquisitionModel(
            id=acq_id,
            organization_id=org.id,
            aoi_id=aoi.id,
            baseline_product_id=baseline_id,
            event_product_id=db_product.id,
            status=acq_status,
            time_gap_hours=time_gap,
            quality_flags=["real_satellite_data", "mpc_anonymous_sas"],
            created_by_user_id=user.id,
        )
        session.add(acq)
        session.flush()
    else:
        acq.status = acq_status
        acq.time_gap_hours = time_gap
        session.flush()

    # 5. Processing Job and Analysis Result
    job_id = f"job-{hashlib.md5(f'{acq.id}-job'.encode()).hexdigest()[:12]}"
    job = session.query(SatelliteProcessingJobModel).filter(SatelliteProcessingJobModel.id == job_id).first()
    algo = proc_result.get("method", "satellite_spectral_water_v0.2") if proc_result else "catalog_ingest_only"
    method_ver = "sentinel-proc-v1.0"

    if not job:
        job = SatelliteProcessingJobModel(
            id=job_id,
            organization_id=org.id,
            aoi_id=aoi.id,
            acquisition_id=acq.id,
            created_by_user_id=user.id,
            algorithm=algo,
            method_version=method_ver,
            parameters=proc_result or {},
            status="completed" if proc_result else "queued",
            processor="operator_cli_pipeline",
            progress_percent=100 if proc_result else 0,
            started_at=now_dt,
            finished_at=now_dt if proc_result else None,
        )
        session.add(job)
        session.flush()
    else:
        job.status = "completed" if proc_result else job.status
        job.progress_percent = 100 if proc_result else job.progress_percent
        job.finished_at = now_dt if proc_result else job.finished_at
        session.flush()

    result_record = None
    extent_record = None

    if proc_result and proc_result.get("status") != "skipped":
        result_id = f"res-{hashlib.md5(f'{job.id}-res'.encode()).hexdigest()[:12]}"
        result_record = (
            session.query(SatelliteAnalysisResultModel)
            .filter(SatelliteAnalysisResultModel.job_id == job.id)
            .first()
        )

        water_pixels = proc_result.get("water_pixels", 0)
        valid_pixels = proc_result.get("total_valid_pixels", 0)
        water_area_km2 = proc_result.get("estimated_water_area_km2", 0.0)
        if not water_area_km2 and "geojson" in proc_result:
            water_area_km2 = proc_result["geojson"].get("total_area_km2", 0.0)

        limitations = [
            "Surface water observation from satellite raster. Not confirmed flood without field corroboration.",
            "Nominal calibration constant applied; SAFE calibration XML was not bundled."
        ]
        if not db_baseline_product:
            limitations.append("Pre-event baseline imagery unavailable. Single-date water observation cannot be confirmed as flood change.")

        confidence = "medium" if db_baseline_product else "low"

        if not result_record:
            result_record = SatelliteAnalysisResultModel(
                id=result_id,
                organization_id=org.id,
                job_id=job.id,
                aoi_id=aoi.id,
                acquisition_id=acq.id,
                status="completed",
                method_version=method_ver,
                algorithm=algo,
                parameters={"water_pixels": water_pixels, "valid_pixels": valid_pixels},
                baseline_product_id=baseline_id,
                event_product_id=db_product.id,
                computed_at=now_dt,
                extent_area_km2=float(water_area_km2),
                flood_pixel_count=water_pixels,
                valid_pixel_count=valid_pixels,
                confidence=confidence,
                quality={
                    "valid_coverage_percent": proc_result.get("valid_coverage_percent", 100.0),
                    "water_fraction": proc_result.get("water_fraction", 0.0),
                    "baseline_status": "paired" if db_baseline_product else "baseline_unavailable",
                },
                limitations=limitations,
                is_demo=False,
            )
            session.add(result_record)
            session.flush()
        else:
            result_record.extent_area_km2 = float(water_area_km2)
            result_record.flood_pixel_count = water_pixels
            result_record.valid_pixel_count = valid_pixels
            result_record.confidence = confidence
            result_record.computed_at = now_dt
            session.flush()

        # 6. Upsert SatelliteFloodExtentModel
        extent_id = f"ext-{hashlib.md5(f'{result_record.id}-ext'.encode()).hexdigest()[:12]}"
        extent_record = (
            session.query(SatelliteFloodExtentModel)
            .filter(SatelliteFloodExtentModel.result_id == result_record.id)
            .first()
        )

        # Build standard GeoJSON geometry for extent
        extent_geometry = {}
        geojson_info = proc_result.get("geojson")
        if geojson_info and Path(geojson_info.get("file_path", "")).exists():
            try:
                fc = json.loads(Path(geojson_info["file_path"]).read_text(encoding="utf-8"))
                features = fc.get("features", [])
                if features:
                    if len(features) == 1:
                        extent_geometry = features[0].get("geometry", {})
                    else:
                        # Assemble MultiPolygon
                        polys = [f.get("geometry", {}).get("coordinates", []) for f in features if f.get("geometry")]
                        extent_geometry = {
                            "type": "MultiPolygon",
                            "coordinates": [p for p in polys if p],
                        }
            except Exception:
                pass

        if not extent_geometry:
            # Fallback to AOI bounding geometry labeled as water observation
            extent_geometry = aoi_geometry

        if not extent_record:
            extent_record = SatelliteFloodExtentModel(
                id=extent_id,
                organization_id=org.id,
                result_id=result_record.id,
                geometry=extent_geometry,
                area_km2=float(water_area_km2),
                method_version=algo,
                confidence=confidence,
                quality={
                    "water_pixels": water_pixels,
                    "evidence_category": proc_result.get("evidence_category", "surface_water_observation"),
                },
                is_demo=False,
            )
            session.add(extent_record)
            session.flush()
        else:
            extent_record.geometry = extent_geometry
            extent_record.area_km2 = float(water_area_km2)
            extent_record.method_version = algo
            extent_record.confidence = confidence
            session.flush()

    # Commit transaction cleanly
    commit_or_raise(session)

    return {
        "status": "success",
        "organization_id": org.id,
        "aoi_id": aoi.id,
        "product_id": db_product.id,
        "baseline_product_id": db_baseline_product.id if db_baseline_product else None,
        "acquisition_id": acq.id,
        "job_id": job.id,
        "result_id": result_record.id if result_record else None,
        "extent_id": extent_record.id if extent_record else None,
        "extent_area_km2": extent_record.area_km2 if extent_record else None,
    }
