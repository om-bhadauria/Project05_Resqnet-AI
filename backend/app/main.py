from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from uuid import uuid4

import httpx

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.middleware import (
    RateLimitMiddleware,
    RequestBodyLimitMiddleware,
    StructuredServerErrorMiddleware,
)
from app.api.router import api_router
from app.core.config import Settings
from app.core.database import Database, TransactionCommitError
from app.events.repository import EventNotFoundError
from app.events.schemas import InvalidEventQueryError
from app.incidents.evidence import (
    EvidenceExistsError,
    EvidenceNotFoundError,
    EvidenceTooLargeError,
    EvidenceValidationError,
)
from app.incidents.repository import (
    DuplicateIncidentError,
    IncidentNotFoundError,
    InvalidIncidentQueryError,
    InvalidIncidentTransitionError,
)
from app.incidents.seed import seed_demo_data
from app.flood.repository import (
    FloodStorageUnavailableError,
    InvalidFloodQueryError,
)
from app.hospitals.exceptions import (
    HospitalCapacityNotFoundError,
    HospitalNotFoundError,
    HospitalWorkflowError,
    InvalidHospitalQueryError,
)
from app.shelters.exceptions import (
    InvalidShelterQueryError,
    ShelterCapacityNotFoundError,
    ShelterNotFoundError,
    ShelterWorkflowError,
)
from app.resources.exceptions import (
    InventoryItemNotFoundError,
    ResourceAllocationNotFoundError,
    ResourceDispatchNotFoundError,
    ResourceNotFoundError,
    ResourceRequestNotFoundError,
    ResourceValidationError,
    ResourceWorkflowError,
    StorageLocationNotFoundError,
)
from app.ingestion.http import HttpxHttpClient
from app.ingestion.refresh import (
    InvalidRefreshRequestError,
    RefreshCooldownError,
    RefreshConflictError,
    RefreshJobNotFoundError,
    RefreshRateLimitError,
    RefreshService,
    RefreshStorageUnavailableError,
)
from app.ingestion.registry import PROVIDER_IDS, build_all_adapters
from app.ingestion.service import IngestionService
from app.rescue_coordination.repository import (
    InvalidRescueQueryError,
    RescueTaskNotFoundError,
    RescueTeamNotFoundError,
    RescueWorkflowError,
)
from app.routing.providers import (
    RoutingConfigurationError,
    RoutingMalformedResponseError,
    RoutingNoRouteFoundError,
    RoutingProviderUnavailableError,
    RoutingRateLimitError,
    RoutingTimeoutError,
)
from app.routing.service import (
    InvalidRoutingRequestError,
    RoadClosureNotFoundError,
    RouteAssessmentNotFoundError,
    RoutingAuthorizationError,
)
from app.satellite.provider import (
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderNotConfigured,
    SatelliteProviderTimeout,
    SatelliteProviderUnavailable,
    SatelliteRateLimited,
    build_satellite_provider,
)
from app.satellite.registry import build_provider_registry
from app.satellite.repository import (
    SatelliteNotFoundError,
    SatelliteValidationError,
    SatelliteWorkflowError,
)
from app.satellite.retrieval import SatelliteRetrievalService
from app.satellite.transport import CdseDownloadTransport
from app.sources.repository import SourceNotFoundError
from app.sources.schemas import InvalidSourceQueryError
from app.storage.config import StorageConfig
from app.storage.downloads import DownloadManager
from app.storage.instance import StorageInstanceLock
from app.storage.errors import (
    ChecksumMismatchError,
    ChecksumMissingError,
    DownloadInProgressError,
    DownloadInterruptedError,
    DownloadUnavailableError,
    DuplicateDownloadError,
    InsufficientVolumeSpaceError,
    ManifestError,
    ProductTooLargeError,
    QuotaExceededError,
    StorageConfigurationError,
    StorageDisabledError,
    StorageError,
    StorageIntegrityError,
    StoragePermissionError,
    StorageRootError,
    StorageSizeMismatchError,
    UnsafeStoragePathError,
    WorkspaceLimitExceededError,
)
from app.storage.service import StorageService
from app.weather.service import build_weather_service


logger = logging.getLogger("resqnet.error")


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {"code": code, "message": message, "details": details},
            "meta": {"request_id": getattr(request.state, "request_id", str(uuid4()))},
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings.from_environment()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # One storage root supports exactly one backend process. Take the OS
        # lock before any startup write; a second process fails closed instead
        # of racing on finalization or retention. The lock file is inspected
        # first but never deleted: a stale file is harmless because the OS lock,
        # not the file, decides ownership.
        instance_lock: StorageInstanceLock | None = None
        if app_settings.storage_enabled and app.state.storage_service.root.is_dir():
            instance_lock = StorageInstanceLock(app.state.storage_service.root)
            previous = instance_lock.inspect()
            recovered_stale = instance_lock.acquire()
            if recovered_stale and previous.pid is not None:
                logger.info(
                    "Recovered stale storage lock from PID %s after verifying "
                    "the process is not running. The lock file was not deleted.",
                    previous.pid,
                )
        app.state.storage_instance_lock = instance_lock
        try:
            if app_settings.seed_demo_data:
                with app.state.database.transaction() as session:
                    seed_demo_data(session, app_settings.demo_password)
            if app_settings.is_production:
                try:
                    app.state.refresh_service.register_providers()
                except Exception as exc:
                    # Missing or read-only source table must leave startup resilient.
                    logger.warning(
                        "Provider metadata registration skipped (%s)",
                        type(exc).__name__,
                    )
            try:
                recovered = app.state.refresh_service.initialize()
                if recovered:
                    logger.info("Recovered %s interrupted refresh job(s)", recovered)
            except Exception as exc:
                # Missing refresh/lease schema must leave unrelated endpoints available.
                logger.warning(
                    "Refresh job recovery skipped (%s)",
                    type(exc).__name__,
                )
            try:
                with app.state.database.transaction() as session:
                    retrieval = SatelliteRetrievalService(
                        session,
                        settings=app_settings,
                        storage=app.state.storage_service,
                        downloads=app.state.satellite_download_manager,
                        transport=None,
                    )
                    recovered_downloads = retrieval.recover_interrupted_downloads()
                if recovered_downloads:
                    logger.info(
                        "Recovered %s interrupted satellite download(s)",
                        recovered_downloads,
                    )
            except Exception as exc:
                # A database created before migration 20261101_0006 must still
                # boot. Storage endpoints report the migration gap safely.
                logger.warning(
                    "Satellite download recovery skipped (%s)",
                    type(exc).__name__,
                )
            try:
                storage_snapshot = app.state.storage_service.snapshot()
                if storage_snapshot.ready:
                    partials = app.state.storage_service.scan_partials()
                    if partials:
                        logger.info(
                            "Found %s incomplete incoming download file(s)",
                            len(partials),
                        )
            except Exception as exc:
                logger.warning(
                    "Satellite storage inspection skipped (%s)",
                    type(exc).__name__,
                )
            yield
        finally:
            try:
                app.state.refresh_service.close()
            finally:
                try:
                    app.state.ingestion_http_client.close()
                finally:
                    try:
                        provider = app.state.satellite_provider
                        close = getattr(provider, "close", None)
                        if callable(close):
                            close()
                    finally:
                        if app.state.storage_instance_lock is not None:
                            app.state.storage_instance_lock.release()

    app = FastAPI(
        title=app_settings.app_name,
        version="0.2.0",
        description="Persistent local demo API. It does not use live emergency or external data.",
        lifespan=lifespan,
    )
    app.state.settings = app_settings
    app.state.database = Database(app_settings.database_url)
    app.state.weather_service = build_weather_service(app_settings)
    # Satellite storage is configured from an explicit root and bounded
    # limits. Construction never touches the disk; every operation validates
    # the root, the actual volume, the quota, and the reserve.
    storage_config = StorageConfig.from_settings(app_settings)
    app.state.storage_service = StorageService(storage_config)
    # An unsafe quota/reserve split must fail closed before the first write.
    # A missing root is tolerated so the API can boot for catalogue reads, but
    # an existing root is checked against the actual volume capacity.
    if storage_config.enabled and storage_config.root.is_dir():
        app.state.storage_service.validate(require_directories=False)
    app.state.satellite_download_manager = DownloadManager(
        max_concurrent=storage_config.max_concurrent_downloads
    )
    # Download transport for satellite asset acquisition.
    # Production deployments instantiate a CdseDownloadTransport when CDSE credentials
    # and provider access are authorized. Without credentials or transport, downloads fail
    # closed with "download_unavailable".
    if (
        app_settings.satellite_provider == "copernicus_cdse"
        and app_settings.satellite_client_id.strip()
        and app_settings.satellite_client_secret.strip()
    ):
        app.state.satellite_download_transport = CdseDownloadTransport(
            client=httpx.Client(timeout=app_settings.satellite_timeout_seconds),
            token_url=app_settings.satellite_token_url,
            client_id=app_settings.satellite_client_id,
            client_secret=app_settings.satellite_client_secret,
            odata_url=app_settings.satellite_cdse_odata_url,
            timeout_seconds=app_settings.satellite_cdse_download_timeout_seconds,
            chunk_size=app_settings.satellite_cdse_chunk_size,
            max_retries=app_settings.satellite_cdse_max_retries,
        )
    else:
        app.state.satellite_download_transport = None
    # Satellite catalog access is read-only and optional. No credentials are
    # assumed and no request is made until an operator runs discovery. Phase 2A
    # ships no raster processor, so queued jobs are blocked explicitly.
    app.state.satellite_processing_engine = None
    try:
        app.state.satellite_provider = build_satellite_provider(app_settings)
    except RuntimeError as exc:
        logger.warning("Satellite provider disabled at startup: %s", str(exc))
        app.state.satellite_provider = None
    # The registry describes every known provider but only receives the
    # explicitly selected adapter. Registration never implies authentication,
    # download readiness, or health.
    app.state.satellite_provider_registry = build_provider_registry(
        app_settings,
        active_adapter=app.state.satellite_provider,
    )

    # One bounded HTTP client is shared by manual refresh jobs. No request is
    # made until an operator explicitly triggers a refresh.
    ingestion_http_client = HttpxHttpClient(
        timeout_seconds=app_settings.ingestion_timeout_seconds,
        max_retries=app_settings.ingestion_max_retries,
    )
    app.state.ingestion_http_client = ingestion_http_client

    def build_ingestion_service() -> IngestionService:
        return IngestionService(
            app.state.database,
            http_client=ingestion_http_client,
            adapters=build_all_adapters(),
        )

    app.state.refresh_service = RefreshService(
        app.state.database,
        ingestion_factory=build_ingestion_service,
        provider_ids=PROVIDER_IDS,
        cooldown_seconds=app_settings.refresh_cooldown_seconds,
        global_window_seconds=app_settings.refresh_global_window_seconds,
        global_max_requests=app_settings.refresh_global_max_requests,
    )

    # Added first so they end up inside CORS and request-id in the final stack:
    # a rejected request still receives CORS headers and a request identifier.
    app.add_middleware(RateLimitMiddleware, settings=app_settings)
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_bytes=app_settings.max_request_bytes,
        upload_max_bytes=app_settings.incident_evidence_max_bytes,
        refresh_max_bytes=app_settings.refresh_body_max_bytes,
    )
    app.add_middleware(StructuredServerErrorMiddleware, logger=logger)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(app_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def add_request_id_and_security_headers(request: Request, call_next):
        request_id = str(uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if app_settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response

    @app.exception_handler(TransactionCommitError)
    async def commit_error_handler(
        request: Request,
        exc: TransactionCommitError,
    ) -> JSONResponse:
        logger.error(
            "Transaction commit failed for %s %s (request_id=%s)",
            request.method,
            request.url.path,
            getattr(request.state, "request_id", "unknown"),
        )
        return _error_response(
            request,
            500,
            "commit_failed",
            "The change could not be saved. Please retry.",
        )

    @app.exception_handler(IncidentNotFoundError)
    @app.exception_handler(EvidenceNotFoundError)
    @app.exception_handler(RescueTaskNotFoundError)
    @app.exception_handler(RescueTeamNotFoundError)
    @app.exception_handler(RoadClosureNotFoundError)
    @app.exception_handler(RouteAssessmentNotFoundError)
    @app.exception_handler(EventNotFoundError)
    @app.exception_handler(SourceNotFoundError)
    @app.exception_handler(RefreshJobNotFoundError)
    @app.exception_handler(SatelliteNotFoundError)
    @app.exception_handler(HospitalNotFoundError)
    @app.exception_handler(HospitalCapacityNotFoundError)
    @app.exception_handler(ShelterNotFoundError)
    @app.exception_handler(ShelterCapacityNotFoundError)
    @app.exception_handler(ResourceNotFoundError)
    @app.exception_handler(StorageLocationNotFoundError)
    @app.exception_handler(InventoryItemNotFoundError)
    @app.exception_handler(ResourceRequestNotFoundError)
    @app.exception_handler(ResourceAllocationNotFoundError)
    @app.exception_handler(ResourceDispatchNotFoundError)
    async def not_found_handler(
        request: Request,
        exc: LookupError,
    ) -> JSONResponse:
        return _error_response(request, 404, "not_found", "The requested resource was not found.")

    @app.exception_handler(RefreshConflictError)
    async def refresh_conflict_handler(
        request: Request,
        exc: RefreshConflictError,
    ) -> JSONResponse:
        job_id = exc.active_job.get("id")
        return _error_response(
            request,
            409,
            "refresh_in_progress",
            "A live refresh is already running. Wait for it to finish.",
            details=(
                [{"field": "job_id", "reason": str(job_id)}] if job_id else None
            ),
        )

    @app.exception_handler(RefreshCooldownError)
    async def refresh_cooldown_handler(
        request: Request,
        exc: RefreshCooldownError,
    ) -> JSONResponse:
        return _error_response(
            request,
            429,
            "refresh_cooldown",
            "A refresh completed recently. Please wait before retrying.",
            details=[
                {
                    "field": "retry_after_seconds",
                    "reason": str(exc.retry_after_seconds),
                }
            ],
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(RefreshRateLimitError)
    async def refresh_rate_limit_handler(
        request: Request,
        exc: RefreshRateLimitError,
    ) -> JSONResponse:
        return _error_response(
            request,
            429,
            "rate_limited",
            "Too many refresh requests. Please retry after the indicated delay.",
            details=[
                {
                    "field": "retry_after_seconds",
                    "reason": str(exc.retry_after_seconds),
                }
            ],
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )

    @app.exception_handler(RefreshStorageUnavailableError)
    async def refresh_storage_handler(
        request: Request,
        exc: RefreshStorageUnavailableError,
    ) -> JSONResponse:
        return _error_response(
            request,
            503,
            "refresh_unavailable",
            "Manual refresh is unavailable on this server.",
        )

    @app.exception_handler(DuplicateIncidentError)
    async def duplicate_incident_handler(
        request: Request,
        exc: DuplicateIncidentError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "duplicate_submission",
            "An identical report was submitted recently. Check the existing record instead of resubmitting.",
            details=[{"field": "incident_id", "reason": exc.incident_id}],
        )

    @app.exception_handler(EvidenceExistsError)
    async def evidence_exists_handler(
        request: Request,
        exc: EvidenceExistsError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "evidence_exists",
            "This incident already has stored photo evidence.",
            details=[{"field": "evidence_id", "reason": exc.evidence_id}],
        )

    @app.exception_handler(EvidenceTooLargeError)
    async def evidence_too_large_handler(
        request: Request,
        exc: EvidenceTooLargeError,
    ) -> JSONResponse:
        return _error_response(
            request,
            413,
            "evidence_too_large",
            "The uploaded photo exceeds the configured size limit.",
            details=[
                {
                    "field": "body",
                    "reason": (
                        f"Maximum {app_settings.incident_evidence_max_bytes} bytes."
                    ),
                }
            ],
        )

    @app.exception_handler(EvidenceValidationError)
    async def evidence_validation_handler(
        request: Request,
        exc: EvidenceValidationError,
    ) -> JSONResponse:
        return _error_response(
            request,
            422,
            "evidence_invalid",
            str(exc),
        )

    @app.exception_handler(InvalidIncidentTransitionError)
    @app.exception_handler(RescueWorkflowError)
    @app.exception_handler(SatelliteWorkflowError)
    @app.exception_handler(HospitalWorkflowError)
    @app.exception_handler(ShelterWorkflowError)
    @app.exception_handler(ResourceWorkflowError)
    async def conflict_handler(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(request, 409, "workflow_conflict", str(exc))

    @app.exception_handler(InvalidIncidentQueryError)
    @app.exception_handler(InvalidEventQueryError)
    @app.exception_handler(InvalidSourceQueryError)
    @app.exception_handler(InvalidRefreshRequestError)
    @app.exception_handler(InvalidFloodQueryError)
    @app.exception_handler(InvalidRescueQueryError)
    @app.exception_handler(InvalidRoutingRequestError)
    @app.exception_handler(SatelliteValidationError)
    @app.exception_handler(InvalidHospitalQueryError)
    @app.exception_handler(InvalidShelterQueryError)
    @app.exception_handler(ResourceValidationError)
    async def query_error_handler(request: Request, exc: ValueError) -> JSONResponse:
        return _error_response(request, 422, "validation_error", str(exc))

    @app.exception_handler(SatelliteProviderNotConfigured)
    async def satellite_not_configured_handler(
        request: Request,
        exc: SatelliteProviderNotConfigured,
    ) -> JSONResponse:
        return _error_response(
            request,
            503,
            "satellite_not_configured",
            "Satellite catalog discovery is not configured on this server.",
        )

    @app.exception_handler(SatelliteAuthenticationError)
    async def satellite_auth_handler(
        request: Request,
        exc: SatelliteAuthenticationError,
    ) -> JSONResponse:
        # Authentication failure is a server-side configuration issue. The
        # provider response and any token material are never echoed.
        return _error_response(
            request,
            503,
            "satellite_authentication_failed",
            "The server could not authenticate with the satellite provider.",
        )

    @app.exception_handler(SatelliteRateLimited)
    async def satellite_rate_limit_handler(
        request: Request,
        exc: SatelliteRateLimited,
    ) -> JSONResponse:
        retry_after = exc.retry_after_seconds or 60
        return _error_response(
            request,
            429,
            "satellite_rate_limited",
            "The satellite provider rate limit was reached. Retry later.",
            details=[
                {"field": "retry_after_seconds", "reason": str(retry_after)}
            ],
            headers={"Retry-After": str(retry_after)},
        )

    @app.exception_handler(SatelliteProviderTimeout)
    async def satellite_timeout_handler(
        request: Request,
        exc: SatelliteProviderTimeout,
    ) -> JSONResponse:
        return _error_response(
            request,
            504,
            "satellite_timeout",
            "The satellite provider did not respond in time.",
        )

    @app.exception_handler(SatelliteProviderUnavailable)
    @app.exception_handler(SatelliteMalformedResponse)
    async def satellite_provider_error_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        return _error_response(
            request,
            502,
            "satellite_provider_error",
            "The satellite provider returned an unusable response.",
        )

    @app.exception_handler(StorageDisabledError)
    @app.exception_handler(StorageRootError)
    @app.exception_handler(StoragePermissionError)
    @app.exception_handler(StorageConfigurationError)
    async def storage_unavailable_handler(
        request: Request,
        exc: StorageError,
    ) -> JSONResponse:
        logger.warning(
            "Satellite storage unavailable (%s) for %s %s",
            exc.category,
            request.method,
            request.url.path,
        )
        return _error_response(
            request,
            503,
            "storage_unavailable",
            "Storage is not available on this server.",
        )

    @app.exception_handler(DownloadUnavailableError)
    async def download_unavailable_handler(
        request: Request,
        exc: DownloadUnavailableError,
    ) -> JSONResponse:
        return _error_response(
            request,
            503,
            "download_unavailable",
            "Satellite downloads are not enabled on this server.",
        )

    @app.exception_handler(InsufficientVolumeSpaceError)
    @app.exception_handler(QuotaExceededError)
    @app.exception_handler(WorkspaceLimitExceededError)
    async def storage_capacity_handler(
        request: Request,
        exc: StorageError,
    ) -> JSONResponse:
        logger.warning(
            "Satellite storage capacity rejected (%s) for %s %s",
            exc.category,
            request.method,
            request.url.path,
        )
        return _error_response(
            request,
            507,
            "insufficient_storage",
            "The requested storage operation would exceed an approved limit.",
        )

    @app.exception_handler(ProductTooLargeError)
    async def product_size_handler(
        request: Request,
        exc: ProductTooLargeError,
    ) -> JSONResponse:
        return _error_response(
            request,
            413,
            "product_too_large",
            "The satellite product exceeds the per-product storage limit.",
        )

    @app.exception_handler(DuplicateDownloadError)
    async def duplicate_download_handler(
        request: Request,
        exc: DuplicateDownloadError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "duplicate_download",
            "This satellite product is already stored.",
        )

    @app.exception_handler(DownloadInProgressError)
    async def download_in_progress_handler(
        request: Request,
        exc: DownloadInProgressError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "download_in_progress",
            "A satellite download is already active. Wait for it to finish.",
        )

    @app.exception_handler(DownloadInterruptedError)
    async def download_interrupted_handler(
        request: Request,
        exc: DownloadInterruptedError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "download_interrupted",
            "The satellite download was interrupted. A retry is allowed.",
        )

    @app.exception_handler(StorageIntegrityError)
    async def storage_integrity_handler(
        request: Request,
        exc: StorageIntegrityError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "storage_integrity_conflict",
            "Stored file metadata conflicts with the recorded state. Operator review is required.",
        )

    @app.exception_handler(ChecksumMismatchError)
    async def checksum_mismatch_handler(
        request: Request,
        exc: ChecksumMismatchError,
    ) -> JSONResponse:
        return _error_response(
            request,
            409,
            "checksum_mismatch",
            "The downloaded file failed checksum verification and was not stored.",
        )

    @app.exception_handler(UnsafeStoragePathError)
    @app.exception_handler(ChecksumMissingError)
    @app.exception_handler(StorageSizeMismatchError)
    async def storage_validation_handler(
        request: Request,
        exc: StorageError,
    ) -> JSONResponse:
        return _error_response(
            request,
            422,
            "storage_validation_error",
            "The storage operation failed validation.",
        )

    @app.exception_handler(ManifestError)
    @app.exception_handler(StorageError)
    async def storage_error_handler(
        request: Request,
        exc: StorageError,
    ) -> JSONResponse:
        logger.error(
            "Satellite storage operation failed (%s) for %s %s",
            exc.category,
            request.method,
            request.url.path,
        )
        return _error_response(
            request,
            500,
            "storage_error",
            "The storage operation failed.",
        )

    @app.exception_handler(FloodStorageUnavailableError)
    async def flood_storage_unavailable_handler(
        request: Request, exc: FloodStorageUnavailableError
    ) -> JSONResponse:
        return _error_response(
            request,
            503,
            "flood_storage_unavailable",
            "Flood risk persistence table is not available yet; apply migrations first.",
        )

    @app.exception_handler(RoutingAuthorizationError)
    async def routing_auth_handler(
        request: Request, exc: RoutingAuthorizationError
    ) -> JSONResponse:
        return _error_response(request, 403, "forbidden", str(exc))

    @app.exception_handler(RoutingConfigurationError)
    async def routing_unconfigured_handler(
        request: Request, exc: RoutingConfigurationError
    ) -> JSONResponse:
        return _error_response(request, 503, "routing_not_configured", str(exc))

    @app.exception_handler(RoutingTimeoutError)
    async def routing_timeout_handler(
        request: Request, exc: RoutingTimeoutError
    ) -> JSONResponse:
        return _error_response(request, 504, "routing_timeout", str(exc))

    @app.exception_handler(RoutingRateLimitError)
    async def routing_rate_limit_handler(
        request: Request, exc: RoutingRateLimitError
    ) -> JSONResponse:
        retry_after = exc.retry_after_seconds or 60
        return _error_response(
            request,
            429,
            "routing_rate_limited",
            str(exc),
            details=[{"field": "retry_after_seconds", "reason": str(retry_after)}],
            headers={"Retry-After": str(retry_after)},
        )

    @app.exception_handler(RoutingProviderUnavailableError)
    @app.exception_handler(RoutingMalformedResponseError)
    async def routing_provider_failure_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        return _error_response(request, 502, "routing_provider_error", str(exc))

    @app.exception_handler(RoutingNoRouteFoundError)
    async def routing_no_route_handler(
        request: Request, exc: RoutingNoRouteFoundError
    ) -> JSONResponse:
        return _error_response(request, 422, "routing_no_route", str(exc))

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        code = "unauthorized" if exc.status_code == 401 else "forbidden" if exc.status_code == 403 else "http_error"
        return _error_response(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in error["loc"]),
                "reason": error["msg"],
            }
            for error in exc.errors()
        ]
        return _error_response(
            request,
            422,
            "validation_error",
            "One or more fields are invalid.",
            details,
        )

    from app.api.routes.health import router as health_router
    app.include_router(health_router)
    app.include_router(api_router, prefix="/api/v1")
    return app


app = create_app()

