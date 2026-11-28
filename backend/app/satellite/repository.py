from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import (
    AuditEventModel,
    SatelliteAcquisitionModel,
    SatelliteAnalysisResultModel,
    SatelliteAoiModel,
    SatelliteFloodExtentModel,
    SatelliteProcessingJobModel,
    SatelliteProductModel,
    UserModel,
)
from app.satellite.geometry import InvalidAoiGeometryError, summarize_polygon
from app.satellite.jobs import InvalidJobTransitionError, validate_job_transition
from app.satellite.provider import (
    COPERNICUS_ATTRIBUTION,
    COPERNICUS_LICENSE,
    COPERNICUS_PROVIDER,
    COPERNICUS_PROVIDER_URL,
    SUPPORTED_COLLECTIONS,
    ProviderProduct,
)
from app.satellite.schemas import (
    AcquisitionCreate,
    AcquisitionResponse,
    AoiBbox,
    AoiCentroid,
    AoiCreate,
    AoiResponse,
    DiscoveryRequest,
    DiscoveryResponse,
    ExtentResponse,
    JobCreate,
    JobResponse,
    ProductResponse,
    ResultProvenance,
    ResultResponse,
)


SATELLITE_ALGORITHM = "sar-change"
SATELLITE_METHOD_VERSION = "sar-change-v0.1"
MAX_ACQUISITION_GAP_HOURS = 90 * 24
ACTIVE_JOB_STATUSES = {"queued", "running"}


class SatelliteNotFoundError(LookupError):
    pass


class SatelliteValidationError(ValueError):
    pass


class SatelliteWorkflowError(ValueError):
    pass


@dataclass(frozen=True)
class DiscoveryPersistResult:
    products: tuple[SatelliteProductModel, ...]
    created: int
    updated: int
    unchanged: int


class SatelliteRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # AOI -----------------------------------------------------------------

    def create_aoi(self, payload: AoiCreate, actor: UserModel) -> AoiResponse:
        try:
            summary = summarize_polygon(payload.geometry.model_dump())
        except InvalidAoiGeometryError as exc:
            raise SatelliteValidationError(str(exc)) from None

        existing = self.session.scalar(
            select(SatelliteAoiModel.id).where(
                SatelliteAoiModel.organization_id == actor.organization_id,
                SatelliteAoiModel.name == payload.name,
            )
        )
        if existing is not None:
            raise SatelliteWorkflowError("An AOI with this name already exists.")

        aoi = SatelliteAoiModel(
            organization_id=actor.organization_id,
            created_by_user_id=actor.id,
            name=payload.name,
            description=payload.description,
            geometry=summary.geometry,
            bbox_west=summary.bbox_west,
            bbox_south=summary.bbox_south,
            bbox_east=summary.bbox_east,
            bbox_north=summary.bbox_north,
            area_km2=summary.area_km2,
            centroid_latitude=summary.centroid_latitude,
            centroid_longitude=summary.centroid_longitude,
        )
        self.session.add(aoi)
        self.session.flush()
        self._audit(
            actor,
            "satellite_aoi.created",
            "satellite_aoi",
            aoi.id,
            "Satellite area of interest created",
            {
                "area_km2": f"{summary.area_km2:.6f}",
                "name": payload.name,
            },
        )
        return self._aoi_response(aoi)

    def list_aois(
        self,
        organization_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AoiResponse]:
        records = self.session.scalars(
            select(SatelliteAoiModel)
            .where(SatelliteAoiModel.organization_id == organization_id)
            .order_by(SatelliteAoiModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._aoi_response(record) for record in records]

    def get_aoi(self, aoi_id: UUID, organization_id: str) -> AoiResponse:
        return self._aoi_response(self.get_aoi_model(aoi_id, organization_id))

    def get_aoi_model(self, aoi_id: UUID, organization_id: str) -> SatelliteAoiModel:
        record = self.session.get(SatelliteAoiModel, str(aoi_id))
        if record is None or record.organization_id != organization_id:
            raise SatelliteNotFoundError(str(aoi_id))
        return record

    # Product catalog -----------------------------------------------------

    def persist_discovery(
        self,
        aoi_id: UUID,
        provider: str,
        products: tuple[ProviderProduct, ...],
        actor: UserModel,
        *,
        skipped: int,
        truncated: bool,
    ) -> DiscoveryPersistResult:
        aoi = self.get_aoi_model(aoi_id, actor.organization_id)
        created = 0
        updated = 0
        unchanged = 0
        persisted: list[SatelliteProductModel] = []
        now = datetime.now(timezone.utc)

        for product in products:
            existing = self.session.scalar(
                select(SatelliteProductModel).where(
                    SatelliteProductModel.organization_id == actor.organization_id,
                    SatelliteProductModel.provider == provider,
                    SatelliteProductModel.provider_product_id
                    == product.provider_product_id,
                )
            )
            if existing is None:
                record = SatelliteProductModel(
                    organization_id=actor.organization_id,
                    provider=provider,
                    collection=product.collection,
                    provider_product_id=product.provider_product_id,
                    mission=product.mission,
                    product_type=product.product_type,
                    platform=product.platform,
                    instrument=product.instrument,
                    acquired_at=product.acquired_at,
                    bbox_west=product.bbox[0],
                    bbox_south=product.bbox[1],
                    bbox_east=product.bbox[2],
                    bbox_north=product.bbox[3],
                    footprint=product.footprint,
                    polarisation=product.polarisation,
                    orbit_direction=product.orbit_direction,
                    relative_orbit=product.relative_orbit,
                    size_bytes=product.size_bytes,
                    online=product.online,
                    cloud_cover_percent=product.cloud_cover_percent,
                    provider_metadata=product.metadata,
                    asset_metadata=self._serialize_assets(product.assets),
                )
                self.session.add(record)
                self.session.flush()
                created += 1
                persisted.append(record)
                continue

            changed = self._apply_product(existing, product, now)
            updated += 1 if changed else 0
            unchanged += 0 if changed else 1
            persisted.append(existing)

        self._audit(
            actor,
            "satellite.discovery_completed",
            "satellite_aoi",
            aoi.id,
            "Provider satellite catalog discovery completed",
            {
                "aoi_id": aoi.id,
                "provider": provider,
                "returned": str(len(products)),
                "created": str(created),
                "updated": str(updated),
                "unchanged": str(unchanged),
                "skipped": str(skipped),
                "truncated": "true" if truncated else "false",
            },
        )
        return DiscoveryPersistResult(
            products=tuple(persisted),
            created=created,
            updated=updated,
            unchanged=unchanged,
        )

    def list_products(
        self,
        organization_id: str,
        *,
        collection: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ProductResponse]:
        if collection is not None and collection not in SUPPORTED_COLLECTIONS:
            raise SatelliteValidationError("Unsupported satellite collection.")
        if start is not None and end is not None and start >= end:
            raise SatelliteValidationError("start must precede end.")
        statement = select(SatelliteProductModel).where(
            SatelliteProductModel.organization_id == organization_id
        )
        if collection is not None:
            statement = statement.where(SatelliteProductModel.collection == collection)
        if start is not None:
            statement = statement.where(SatelliteProductModel.acquired_at >= start)
        if end is not None:
            statement = statement.where(SatelliteProductModel.acquired_at < end)
        records = self.session.scalars(
            statement.order_by(SatelliteProductModel.acquired_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self.to_product_response(record) for record in records]

    def get_product(self, product_id: UUID, organization_id: str) -> ProductResponse:
        return self.to_product_response(
            self.get_product_model(product_id, organization_id)
        )

    def get_product_model(
        self, product_id: UUID, organization_id: str
    ) -> SatelliteProductModel:
        record = self.session.get(SatelliteProductModel, str(product_id))
        if record is None or record.organization_id != organization_id:
            raise SatelliteNotFoundError(str(product_id))
        return record

    # Acquisition pairing -------------------------------------------------

    def create_acquisition(
        self, payload: AcquisitionCreate, actor: UserModel
    ) -> AcquisitionResponse:
        aoi = self.get_aoi_model(payload.aoi_id, actor.organization_id)
        baseline = self.get_product_model(
            payload.baseline_product_id, actor.organization_id
        )
        event = self.get_product_model(payload.event_product_id, actor.organization_id)
        if baseline.id == event.id:
            raise SatelliteValidationError(
                "Baseline and event products must be different acquisitions."
            )
        if baseline.collection != event.collection:
            raise SatelliteValidationError(
                "Baseline and event products must belong to the same collection."
            )
        if not _bbox_intersects(aoi, baseline) or not _bbox_intersects(aoi, event):
            raise SatelliteValidationError(
                "Both products must intersect the AOI bounding box."
            )
        baseline_at = _utc(baseline.acquired_at)
        event_at = _utc(event.acquired_at)
        if event_at <= baseline_at:
            raise SatelliteValidationError(
                "The event product must be acquired after the baseline product."
            )
        gap_hours = (event_at - baseline_at).total_seconds() / 3600.0
        if gap_hours > MAX_ACQUISITION_GAP_HOURS:
            raise SatelliteValidationError(
                "The acquisition pair may be at most 90 days apart."
            )

        duplicate = self.session.scalar(
            select(SatelliteAcquisitionModel.id).where(
                SatelliteAcquisitionModel.organization_id == actor.organization_id,
                SatelliteAcquisitionModel.aoi_id == aoi.id,
                SatelliteAcquisitionModel.baseline_product_id == baseline.id,
                SatelliteAcquisitionModel.event_product_id == event.id,
            )
        )
        if duplicate is not None:
            raise SatelliteWorkflowError("This acquisition pair already exists.")

        acquisition = SatelliteAcquisitionModel(
            organization_id=actor.organization_id,
            aoi_id=aoi.id,
            baseline_product_id=baseline.id,
            event_product_id=event.id,
            status="candidate",
            time_gap_hours=round(gap_hours, 3),
            quality_flags=[
                "metadata_only_validation",
                "no_pixel_quality_check",
                "no_terrain_or_water_mask_check",
            ],
            created_by_user_id=actor.id,
        )
        self.session.add(acquisition)
        self.session.flush()
        self._audit(
            actor,
            "satellite_acquisition.created",
            "satellite_acquisition",
            acquisition.id,
            payload.reason,
            {
                "aoi_id": aoi.id,
                "baseline_product_id": baseline.id,
                "event_product_id": event.id,
                "time_gap_hours": f"{gap_hours:.3f}",
            },
        )
        return self._acquisition_response(acquisition)

    def list_acquisitions(
        self,
        organization_id: str,
        *,
        aoi_id: UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AcquisitionResponse]:
        statement = select(SatelliteAcquisitionModel).where(
            SatelliteAcquisitionModel.organization_id == organization_id
        )
        if aoi_id is not None:
            statement = statement.where(SatelliteAcquisitionModel.aoi_id == str(aoi_id))
        records = self.session.scalars(
            statement.order_by(SatelliteAcquisitionModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._acquisition_response(record) for record in records]

    def get_acquisition(
        self, acquisition_id: UUID, organization_id: str
    ) -> AcquisitionResponse:
        return self._acquisition_response(
            self.get_acquisition_model(acquisition_id, organization_id)
        )

    def get_acquisition_model(
        self, acquisition_id: UUID, organization_id: str
    ) -> SatelliteAcquisitionModel:
        record = self.session.get(SatelliteAcquisitionModel, str(acquisition_id))
        if record is None or record.organization_id != organization_id:
            raise SatelliteNotFoundError(str(acquisition_id))
        return record

    # Processing jobs -----------------------------------------------------

    def create_job(
        self,
        payload: JobCreate,
        actor: UserModel,
        *,
        processor_available: bool,
    ) -> JobResponse:
        acquisition = self.get_acquisition_model(
            payload.acquisition_id, actor.organization_id
        )
        active_job = self.session.scalar(
            select(SatelliteProcessingJobModel.id).where(
                SatelliteProcessingJobModel.organization_id == actor.organization_id,
                SatelliteProcessingJobModel.acquisition_id == acquisition.id,
                SatelliteProcessingJobModel.status.in_(ACTIVE_JOB_STATUSES),
            )
        )
        if active_job is not None:
            raise SatelliteWorkflowError(
                "An active processing job already exists for this acquisition."
            )

        job = SatelliteProcessingJobModel(
            organization_id=actor.organization_id,
            aoi_id=acquisition.aoi_id,
            acquisition_id=acquisition.id,
            created_by_user_id=actor.id,
            algorithm=SATELLITE_ALGORITHM,
            method_version=SATELLITE_METHOD_VERSION,
            parameters=payload.parameters,
            status="queued",
            processor="configured" if processor_available else "unavailable",
            progress_percent=0,
        )
        self.session.add(job)
        self.session.flush()
        self._audit(
            actor,
            "satellite_job.created",
            "satellite_job",
            job.id,
            payload.reason,
            {
                "acquisition_id": acquisition.id,
                "algorithm": SATELLITE_ALGORITHM,
                "method_version": SATELLITE_METHOD_VERSION,
                "processor": job.processor,
            },
        )
        return self._job_response(job)

    def list_jobs(
        self,
        organization_id: str,
        *,
        acquisition_id: UUID | None = None,
        status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[JobResponse]:
        statement = select(SatelliteProcessingJobModel).where(
            SatelliteProcessingJobModel.organization_id == organization_id
        )
        if acquisition_id is not None:
            statement = statement.where(
                SatelliteProcessingJobModel.acquisition_id == str(acquisition_id)
            )
        if status is not None:
            statement = statement.where(SatelliteProcessingJobModel.status == status)
        records = self.session.scalars(
            statement.order_by(SatelliteProcessingJobModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._job_response(record) for record in records]

    def get_job(self, job_id: UUID, organization_id: str) -> JobResponse:
        return self._job_response(self.get_job_model(job_id, organization_id))

    def get_job_model(
        self, job_id: UUID, organization_id: str
    ) -> SatelliteProcessingJobModel:
        record = self.session.get(SatelliteProcessingJobModel, str(job_id))
        if record is None or record.organization_id != organization_id:
            raise SatelliteNotFoundError(str(job_id))
        return record

    def transition_job(
        self,
        job_id: UUID,
        organization_id: str,
        actor: UserModel,
        target: str,
        reason: str,
        *,
        error_category: str | None = None,
        error_detail: str | None = None,
        progress_percent: int | None = None,
    ) -> JobResponse:
        job = self.get_job_model(job_id, organization_id)
        previous = job.status
        try:
            validate_job_transition(previous, target)
        except InvalidJobTransitionError as exc:
            raise SatelliteWorkflowError(str(exc)) from None

        now = datetime.now(timezone.utc)
        job.status = target
        if target == "running":
            job.started_at = now
            job.progress_percent = 5 if progress_percent is None else progress_percent
            job.error_category = None
            job.error_detail = None
        elif target in {"succeeded", "failed", "cancelled"}:
            job.finished_at = now
            job.progress_percent = 100 if target == "succeeded" else job.progress_percent
        elif target == "blocked":
            job.finished_at = now
        if progress_percent is not None:
            job.progress_percent = progress_percent
        if target in {"failed", "blocked"}:
            job.error_category = (error_category or "processing_failed")[:64]
            job.error_detail = (
                error_detail or "The analysis could not complete."
            )[:200]
        elif target != "running":
            job.error_category = None
            job.error_detail = None

        self._audit(
            actor,
            "satellite_job.status_changed",
            "satellite_job",
            job.id,
            reason,
            {
                "from": previous,
                "to": target,
                "error_category": job.error_category or "",
            },
        )
        return self._job_response(job)

    # Analysis results ----------------------------------------------------

    def list_results(
        self,
        organization_id: str,
        *,
        aoi_id: UUID | None = None,
        job_id: UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ResultResponse]:
        statement = select(SatelliteAnalysisResultModel).where(
            SatelliteAnalysisResultModel.organization_id == organization_id
        )
        if aoi_id is not None:
            statement = statement.where(SatelliteAnalysisResultModel.aoi_id == str(aoi_id))
        if job_id is not None:
            statement = statement.where(SatelliteAnalysisResultModel.job_id == str(job_id))
        records = self.session.scalars(
            statement.order_by(SatelliteAnalysisResultModel.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._result_response(record) for record in records]

    def get_result(self, result_id: UUID, organization_id: str) -> ResultResponse:
        return self._result_response(self.get_result_model(result_id, organization_id))

    def get_result_model(
        self, result_id: UUID, organization_id: str
    ) -> SatelliteAnalysisResultModel:
        record = self.session.get(SatelliteAnalysisResultModel, str(result_id))
        if record is None or record.organization_id != organization_id:
            raise SatelliteNotFoundError(str(result_id))
        return record

    # Audit ---------------------------------------------------------------

    def job_audit_events(
        self, job_id: UUID, organization_id: str
    ) -> list[AuditEventModel]:
        job = self.get_job_model(job_id, organization_id)
        return self.session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.entity_type == "satellite_job",
                AuditEventModel.entity_id == job.id,
                AuditEventModel.organization_id == organization_id,
            )
            .order_by(AuditEventModel.created_at.asc())
        ).all()

    def has_result_for_job(self, job_id: str) -> bool:
        return (
            self.session.scalar(
                select(SatelliteAnalysisResultModel.id).where(
                    SatelliteAnalysisResultModel.job_id == job_id
                )
            )
            is not None
        )

    # Serializers ---------------------------------------------------------

    def _aoi_response(self, record: SatelliteAoiModel) -> AoiResponse:
        return AoiResponse(
            id=UUID(record.id),
            name=record.name,
            description=record.description,
            geometry=record.geometry,
            bbox=AoiBbox(
                west=record.bbox_west,
                south=record.bbox_south,
                east=record.bbox_east,
                north=record.bbox_north,
            ),
            centroid=AoiCentroid(
                latitude=record.centroid_latitude,
                longitude=record.centroid_longitude,
            ),
            area_km2=record.area_km2,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def to_product_response(self, record: SatelliteProductModel) -> ProductResponse:
        return ProductResponse(
            id=UUID(record.id),
            provider=record.provider,
            collection=record.collection,
            provider_product_id=record.provider_product_id,
            mission=record.mission,
            product_type=record.product_type,
            platform=record.platform,
            instrument=record.instrument,
            acquired_at=record.acquired_at,
            bbox=AoiBbox(
                west=record.bbox_west,
                south=record.bbox_south,
                east=record.bbox_east,
                north=record.bbox_north,
            ),
            footprint=record.footprint,
            polarisation=record.polarisation,
            orbit_direction=record.orbit_direction,
            relative_orbit=record.relative_orbit,
            size_bytes=record.size_bytes,
            online=record.online,
            cloud_cover_percent=record.cloud_cover_percent,
            provider_metadata=record.provider_metadata,
            discovered_at=record.discovered_at,
            updated_at=record.updated_at,
        )

    def _acquisition_response(
        self, record: SatelliteAcquisitionModel
    ) -> AcquisitionResponse:
        return AcquisitionResponse(
            id=UUID(record.id),
            aoi_id=UUID(record.aoi_id),
            baseline_product_id=UUID(record.baseline_product_id),
            event_product_id=UUID(record.event_product_id),
            status=record.status,
            time_gap_hours=record.time_gap_hours,
            quality_flags=record.quality_flags,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def _job_response(self, record: SatelliteProcessingJobModel) -> JobResponse:
        return JobResponse(
            id=UUID(record.id),
            aoi_id=UUID(record.aoi_id),
            acquisition_id=UUID(record.acquisition_id),
            algorithm=record.algorithm,
            method_version=record.method_version,
            parameters=record.parameters,
            status=record.status,
            processor=record.processor,
            processor_available=record.processor != "unavailable",
            progress_percent=record.progress_percent,
            error_category=record.error_category,
            error_detail=record.error_detail,
            requested_at=record.requested_at,
            started_at=record.started_at,
            finished_at=record.finished_at,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def _result_response(self, record: SatelliteAnalysisResultModel) -> ResultResponse:
        extents = self.session.scalars(
            select(SatelliteFloodExtentModel)
            .where(SatelliteFloodExtentModel.result_id == record.id)
            .order_by(SatelliteFloodExtentModel.created_at.asc())
        ).all()
        baseline = self.session.get(SatelliteProductModel, record.baseline_product_id)
        provider = baseline.provider if baseline is not None else COPERNICUS_PROVIDER
        return ResultResponse(
            id=UUID(record.id),
            job_id=UUID(record.job_id),
            aoi_id=UUID(record.aoi_id),
            acquisition_id=UUID(record.acquisition_id),
            status=record.status,
            method_version=record.method_version,
            algorithm=record.algorithm,
            parameters=record.parameters,
            baseline_product_id=UUID(record.baseline_product_id),
            event_product_id=UUID(record.event_product_id),
            computed_at=record.computed_at,
            extent_area_km2=record.extent_area_km2,
            flood_pixel_count=record.flood_pixel_count,
            valid_pixel_count=record.valid_pixel_count,
            no_data_pixel_count=record.no_data_pixel_count,
            confidence=record.confidence,
            quality=record.quality,
            limitations=record.limitations,
            error_category=record.error_category,
            error_detail=record.error_detail,
            is_demo=record.is_demo,
            created_at=record.created_at,
            provenance=ResultProvenance(
                provider=provider,
                provider_url=COPERNICUS_PROVIDER_URL,
                attribution=COPERNICUS_ATTRIBUTION,
                license=COPERNICUS_LICENSE,
                baseline_product_id=UUID(record.baseline_product_id),
                event_product_id=UUID(record.event_product_id),
                algorithm=record.algorithm,
                method_version=record.method_version,
            ),
            flood_extents=[self._extent_response(extent) for extent in extents],
        )

    def _extent_response(self, record: SatelliteFloodExtentModel) -> ExtentResponse:
        return ExtentResponse(
            id=UUID(record.id),
            geometry=record.geometry,
            area_km2=record.area_km2,
            method_version=record.method_version,
            confidence=record.confidence,
            quality=record.quality,
            is_demo=record.is_demo,
            created_at=record.created_at,
        )

    # Helpers -------------------------------------------------------------

    def _apply_product(
        self,
        record: SatelliteProductModel,
        product: ProviderProduct,
        now: datetime,
    ) -> bool:
        values = {
            "collection": product.collection,
            "mission": product.mission,
            "product_type": product.product_type,
            "platform": product.platform,
            "instrument": product.instrument,
            "polarisation": product.polarisation,
            "orbit_direction": product.orbit_direction,
            "relative_orbit": product.relative_orbit,
            "size_bytes": product.size_bytes,
            "online": product.online,
            "cloud_cover_percent": product.cloud_cover_percent,
            "provider_metadata": product.metadata,
            "asset_metadata": self._serialize_assets(product.assets),
            "footprint": product.footprint,
            "bbox_west": product.bbox[0],
            "bbox_south": product.bbox[1],
            "bbox_east": product.bbox[2],
            "bbox_north": product.bbox[3],
        }
        changed = False
        for field, value in values.items():
            if getattr(record, field) != value:
                setattr(record, field, value)
                changed = True
        if _utc(record.acquired_at) != _utc(product.acquired_at):
            record.acquired_at = product.acquired_at
            changed = True
        if changed:
            record.updated_at = now
        return changed

    def _serialize_assets(self, assets: tuple[ProviderAsset, ...]) -> dict:
        """Serialize ProviderAsset tuple to JSON-compatible dict."""
        return {
            "assets": [
                {
                    "name": asset.name,
                    "href": asset.href,
                    "media_type": asset.media_type,
                    "roles": list(asset.roles),
                    "size_bytes": asset.size_bytes,
                    "checksum": asset.checksum,
                    "checksum_algorithm": asset.checksum_algorithm,
                    "requires_signing": asset.requires_signing,
                    "expires_at": asset.expires_at.isoformat() if asset.expires_at else None,
                    "title": asset.title,
                    "description": asset.description,
                    "asset_type": asset.asset_type,
                    "access_state": asset.access_state,
                }
                for asset in assets
            ]
        }

    def record_audit(
        self,
        actor: UserModel,
        action: str,
        entity_type: str,
        entity_id: str,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self._audit(actor, action, entity_type, entity_id, reason, details)

    def _audit(
        self,
        actor: UserModel,
        action: str,
        entity_type: str,
        entity_id: str,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self.session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                reason=reason[:500],
                details={key: value[:500] for key, value in details.items()},
            )
        )


def build_discovery_response(
    request: DiscoveryRequest,
    provider_name: str,
    persisted: DiscoveryPersistResult,
    *,
    skipped: int,
    truncated: bool,
    retrieved_at: datetime,
    repository: SatelliteRepository,
) -> DiscoveryResponse:
    return DiscoveryResponse(
        aoi_id=request.aoi_id,
        provider=provider_name,
        collections=[collection.value for collection in request.collections],
        window_start=request.start,
        window_end=request.end,
        requested_limit=request.limit,
        returned_count=len(persisted.products),
        created_count=persisted.created,
        updated_count=persisted.updated,
        unchanged_count=persisted.unchanged,
        skipped_count=skipped,
        truncated=truncated,
        discovered_at=retrieved_at,
        products=[
            repository.to_product_response(record) for record in persisted.products
        ],
        limitations=[
            "Catalog metadata only. No imagery was downloaded or processed.",
            "Discovery does not confirm flooding, change incident verification, or trigger alerts.",
            "Coverage, orbit geometry, terrain, and cloud can make a scene unusable.",
        ],
    )


def _bbox_intersects(aoi: SatelliteAoiModel, product: SatelliteProductModel) -> bool:
    return not (
        product.bbox_east < aoi.bbox_west
        or product.bbox_west > aoi.bbox_east
        or product.bbox_north < aoi.bbox_south
        or product.bbox_south > aoi.bbox_north
    )


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
