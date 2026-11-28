from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import ResponseMeta
from app.core.config import Settings
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.satellite.repository import SatelliteValidationError
from app.satellite.retrieval import SatelliteRetrievalService
from app.satellite.schemas import (
    AcquisitionCreate,
    AcquisitionEnvelope,
    AcquisitionListEnvelope,
    AoiCreate,
    AoiEnvelope,
    AoiListEnvelope,
    DiscoveryEnvelope,
    DiscoveryRequest,
    JobActionRequest,
    JobAuditEnvelope,
    JobAuditEntry,
    JobCreate,
    JobEnvelope,
    JobListEnvelope,
    ProductDownloadRequest,
    ProductEnvelope,
    ProductListEnvelope,
    ProductStorageEnvelope,
    ProviderStatusEnvelope,
    ResultEnvelope,
    ResultListEnvelope,
    StorageStatusEnvelope,
)
from app.satellite.service import SatelliteService


router = APIRouter(prefix="/satellite", tags=["satellite intelligence"])

ANALYST_ROLES = ("verifier", "rescue_operator")


def get_satellite_service(
    request: Request,
    session: Session = Depends(get_session),
) -> SatelliteService:
    settings: Settings = request.app.state.settings
    return SatelliteService(
        session,
        settings=settings,
        provider=request.app.state.satellite_provider,
        processing_engine=request.app.state.satellite_processing_engine,
        registry=getattr(request.app.state, "satellite_provider_registry", None),
    )


def get_satellite_retrieval(
    request: Request,
    session: Session = Depends(get_session),
    service: SatelliteService = Depends(get_satellite_service),
) -> SatelliteRetrievalService:
    settings: Settings = request.app.state.settings
    # Allow tests or app startup to override the transport via app.state.satellite_download_transport
    if hasattr(request.app.state, "satellite_download_transport"):
        transport = request.app.state.satellite_download_transport
    else:
        transport = service.download_transport
    return SatelliteRetrievalService(
        session,
        settings=settings,
        storage=request.app.state.storage_service,
        downloads=request.app.state.satellite_download_manager,
        transport=transport,
    )


def _aware(value: datetime | None, field: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise SatelliteValidationError(f"{field} must include a timezone offset.")
    return value.astimezone(timezone.utc)


@router.get("/provider", response_model=ProviderStatusEnvelope)
def provider_status(
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
) -> ProviderStatusEnvelope:
    """Public capability status. It never returns credentials or tokens."""

    return ProviderStatusEnvelope(
        data=service.provider_status(),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/storage", response_model=StorageStatusEnvelope)
def satellite_storage_status(
    request: Request,
    retrieval: SatelliteRetrievalService = Depends(get_satellite_retrieval),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> StorageStatusEnvelope:
    """Capacity and layout status without absolute server paths."""

    return StorageStatusEnvelope(
        data=retrieval.storage_status(),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post(
    "/aois",
    response_model=AoiEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_aoi(
    payload: AoiCreate,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AoiEnvelope:
    data = service.create_aoi(payload, user)
    commit_or_raise(service.session)
    return AoiEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/aois", response_model=AoiListEnvelope)
def list_aois(
    request: Request,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AoiListEnvelope:
    return AoiListEnvelope(
        data=service.list_aois(user.organization_id, limit=limit, offset=offset),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/aois/{aoi_id}", response_model=AoiEnvelope)
def get_aoi(
    aoi_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AoiEnvelope:
    return AoiEnvelope(
        data=service.get_aoi(aoi_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("/discovery", response_model=DiscoveryEnvelope)
def discover_products(
    payload: DiscoveryRequest,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> DiscoveryEnvelope:
    data = service.discover(payload, user)
    commit_or_raise(service.session)
    return DiscoveryEnvelope(
        data=data, meta=ResponseMeta(request_id=request.state.request_id)
    )


@router.get("/products", response_model=ProductListEnvelope)
def list_products(
    request: Request,
    collection: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ProductListEnvelope:
    return ProductListEnvelope(
        data=service.repository.list_products(
            user.organization_id,
            collection=collection,
            start=_aware(start, "start"),
            end=_aware(end, "end"),
            limit=limit,
            offset=offset,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/products/{product_id}", response_model=ProductEnvelope)
def get_product(
    product_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ProductEnvelope:
    return ProductEnvelope(
        data=service.repository.get_product(product_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/products/{product_id}/storage", response_model=ProductStorageEnvelope)
def get_product_storage(
    product_id: UUID,
    request: Request,
    retrieval: SatelliteRetrievalService = Depends(get_satellite_retrieval),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ProductStorageEnvelope:
    """File metadata for one catalogue product, separate from its catalog row."""

    return ProductStorageEnvelope(
        data=retrieval.product_storage(product_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post(
    "/products/{product_id}/download",
    response_model=ProductStorageEnvelope,
)
def download_product(
    product_id: UUID,
    payload: ProductDownloadRequest,
    request: Request,
    retrieval: SatelliteRetrievalService = Depends(get_satellite_retrieval),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ProductStorageEnvelope:
    """Attempt a bounded Sentinel-1 GRD download through the configured transport.

    Phase 3 configures no transport, so this fails closed with
    ``download_unavailable`` before any network call. A configured transport is
    exercised only by tests and by a later authorized phase.
    """

    data = retrieval.request_download(product_id, user, payload.reason)
    commit_or_raise(retrieval.session)
    return ProductStorageEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post(
    "/acquisitions",
    response_model=AcquisitionEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_acquisition(
    payload: AcquisitionCreate,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AcquisitionEnvelope:
    data = service.create_acquisition(payload, user)
    commit_or_raise(service.session)
    return AcquisitionEnvelope(
        data=data, meta=ResponseMeta(request_id=request.state.request_id)
    )


@router.get("/acquisitions", response_model=AcquisitionListEnvelope)
def list_acquisitions(
    request: Request,
    aoi_id: UUID | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AcquisitionListEnvelope:
    return AcquisitionListEnvelope(
        data=service.repository.list_acquisitions(
            user.organization_id,
            aoi_id=aoi_id,
            limit=limit,
            offset=offset,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/acquisitions/{acquisition_id}", response_model=AcquisitionEnvelope)
def get_acquisition(
    acquisition_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> AcquisitionEnvelope:
    return AcquisitionEnvelope(
        data=service.repository.get_acquisition(
            acquisition_id, user.organization_id
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post(
    "/jobs",
    response_model=JobEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_job(
    payload: JobCreate,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobEnvelope:
    data = service.create_job(payload, user)
    commit_or_raise(service.session)
    return JobEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/jobs", response_model=JobListEnvelope)
def list_jobs(
    request: Request,
    acquisition_id: UUID | None = None,
    job_status: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobListEnvelope:
    return JobListEnvelope(
        data=service.repository.list_jobs(
            user.organization_id,
            acquisition_id=acquisition_id,
            status=job_status,
            limit=limit,
            offset=offset,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/jobs/{job_id}", response_model=JobEnvelope)
def get_job(
    job_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobEnvelope:
    return JobEnvelope(
        data=service.repository.get_job(job_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("/jobs/{job_id}/start", response_model=JobEnvelope)
def start_job(
    job_id: UUID,
    payload: JobActionRequest,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobEnvelope:
    data = service.run_job(job_id, payload, user)
    commit_or_raise(service.session)
    return JobEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/jobs/{job_id}/cancel", response_model=JobEnvelope)
def cancel_job(
    job_id: UUID,
    payload: JobActionRequest,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobEnvelope:
    data = service.cancel_job(job_id, payload, user)
    commit_or_raise(service.session)
    return JobEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/jobs/{job_id}/audit", response_model=JobAuditEnvelope)
def job_audit(
    job_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> JobAuditEnvelope:
    events = service.repository.job_audit_events(job_id, user.organization_id)
    return JobAuditEnvelope(
        data=[
            JobAuditEntry(
                id=event.id,
                action=event.action,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                actor_user_id=event.actor_user_id,
                reason=event.reason,
                details=event.details,
                created_at=event.created_at,
            )
            for event in events
        ],
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/results", response_model=ResultListEnvelope)
def list_results(
    request: Request,
    aoi_id: UUID | None = None,
    job_id: UUID | None = None,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ResultListEnvelope:
    return ResultListEnvelope(
        data=service.list_results(
            user.organization_id,
            aoi_id=aoi_id,
            job_id=job_id,
            limit=limit,
            offset=offset,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/results/{result_id}", response_model=ResultEnvelope)
def get_result(
    result_id: UUID,
    request: Request,
    service: SatelliteService = Depends(get_satellite_service),
    user: UserModel = Depends(require_roles(*ANALYST_ROLES)),
) -> ResultEnvelope:
    return ResultEnvelope(
        data=service.repository.get_result(result_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
