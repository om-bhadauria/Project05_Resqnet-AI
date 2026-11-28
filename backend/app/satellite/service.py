from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.orm import Session

import httpx

from app.core.config import Settings
from app.core.models import UserModel
from app.satellite.engine import ProcessingEngineImpl
from app.satellite.jobs import ProcessingEngine, ProcessingEngineError
from app.satellite.provider import (
    PROVIDER_LIMITATIONS,
    SUPPORTED_COLLECTIONS,
    CatalogProvider,
    SatelliteProviderNotConfigured,
    satellite_configuration_status,
)
from app.satellite.registry import ProviderRegistry
from app.satellite.repository import (
    SatelliteRepository,
    SatelliteValidationError,
    SatelliteWorkflowError,
    build_discovery_response,
)
from app.satellite.schemas import (
    AcquisitionCreate,
    AcquisitionResponse,
    AoiCreate,
    AoiResponse,
    DiscoveryRequest,
    DiscoveryResponse,
    JobActionRequest,
    JobCreate,
    JobResponse,
    ProviderCapabilityResponse,
    ProviderStatusResponse,
    ResultResponse,
)
from app.satellite.transport import (
    CdseDownloadTransport,
    DownloadTransport,
    MockDownloadTransport,
    MpcDownloadTransport,
)
from app.storage.service import StorageService
from app.storage.config import StorageConfig
from app.satellite.retrieval import SatelliteRetrievalService
from app.storage.downloads import DownloadManager


class SatelliteService:
    """Orchestrates AOI, discovery, pairing, and job workflows.

    The service never downloads imagery and never creates analysis results on
    its own. Without an injected processing engine a queued job is blocked with
    ``processor_unavailable`` instead of producing synthetic output.
    """

    def __init__(
        self,
        session: Session,
        *,
        settings: Settings,
        provider: CatalogProvider | None,
        processing_engine: ProcessingEngine | None = None,
        registry: ProviderRegistry | None = None,
        now_factory=lambda: datetime.now(timezone.utc),
    ) -> None:
        self._repository = SatelliteRepository(session)
        self._settings = settings
        self._provider = provider
        self._registry = registry
        self._now = now_factory

        # Create download transport if provider supports downloads
        self._download_transport: DownloadTransport | None = None
        provider_id = (
            getattr(provider, "provider_id", None)
            or (provider if isinstance(provider, str) else None)
            or settings.satellite_provider
        )
        if (
            provider_id == "copernicus_cdse"
            and settings.satellite_client_id.strip()
            and settings.satellite_client_secret.strip()
        ):
            self._download_transport = CdseDownloadTransport(
                client=httpx.Client(timeout=settings.satellite_timeout_seconds),
                token_url=settings.satellite_token_url,
                client_id=settings.satellite_client_id,
                client_secret=settings.satellite_client_secret,
                odata_url=settings.satellite_cdse_odata_url,
                timeout_seconds=settings.satellite_cdse_download_timeout_seconds,
                chunk_size=settings.satellite_cdse_chunk_size,
                max_retries=settings.satellite_cdse_max_retries,
            )
        elif provider_id == "mpc":
            sas_url = getattr(
                settings,
                "satellite_mpc_sas_url",
                "https://planetarycomputer.microsoft.com/api/sas/v1/token",
            )
            self._download_transport = MpcDownloadTransport(
                client=httpx.Client(timeout=settings.satellite_timeout_seconds),
                token_url=sas_url,
                timeout_seconds=settings.satellite_timeout_seconds,
            )

        # Create processing engine lazily if not provided
        self._processing_engine: ProcessingEngine | None = processing_engine

    @property
    def repository(self) -> SatelliteRepository:
        return self._repository

    @property
    def session(self) -> Session:
        return self._repository.session

    @property
    def download_transport(self) -> DownloadTransport | None:
        return self._download_transport

    @property
    def processing_engine(self) -> ProcessingEngine:
        if self._processing_engine is None:
            self._processing_engine = ProcessingEngineImpl(
                session=self._repository.session,
                settings=self._settings,
                storage=StorageService(StorageConfig.from_settings(self._settings)),
                retrieval=SatelliteRetrievalService(
                    session=self._repository.session,
                    settings=self._settings,
                    storage=StorageService(StorageConfig.from_settings(self._settings)),
                    downloads=DownloadManager(max_concurrent=self._settings.storage_max_concurrent_downloads),
                    transport=self._download_transport,
                ),
                download_transport=self._download_transport,
                now_factory=self._now,
            )
        return self._processing_engine

    def provider_status(self) -> ProviderStatusResponse:
        configuration = satellite_configuration_status(self._settings)
        collections = list(SUPPORTED_COLLECTIONS)
        limitations = list(PROVIDER_LIMITATIONS)
        providers: list[ProviderCapabilityResponse] = []

        if self._registry is not None:
            providers = [
                self._capability_response(registration)
                for registration in self._registry.registrations()
            ]
            selected = self._settings.satellite_provider
            if selected in self._registry:
                registration = self._registry.resolve(selected)
                collections = list(registration.collections)
                limitations = list(registration.limitations)

        return ProviderStatusResponse(
            provider=self._settings.satellite_provider,
            enabled=configuration == "configured" and self._provider is not None,
            configuration=configuration,
            collections=collections,
            limitations=limitations,
            providers=providers,
        )

    def _capability_response(self, registration) -> ProviderCapabilityResponse:
        capabilities = registration.capabilities
        return ProviderCapabilityResponse(
            provider=registration.provider_id,
            display_name=registration.display_name,
            selected=registration.provider_id == self._settings.satellite_provider,
            discovery_implemented=capabilities.discovery_implemented,
            discovery_configured=capabilities.discovery_configured,
            authentication_required=capabilities.authentication_required,
            authentication_verified=capabilities.authentication_verified,
            asset_access_implemented=capabilities.asset_access_implemented,
            asset_metadata_implemented=capabilities.asset_metadata_implemented,
            asset_signing_implemented=capabilities.asset_signing_implemented,
            download_implemented=capabilities.download_implemented,
            processing_available=capabilities.processing_available,
            readiness=capabilities.readiness,
            collections=list(registration.collections),
            unavailable_reason=registration.unavailable_reason,
            limitations=list(registration.limitations),
        )

    # AOI -----------------------------------------------------------------

    def create_aoi(self, payload: AoiCreate, actor: UserModel) -> AoiResponse:
        return self._repository.create_aoi(payload, actor)

    def list_aois(self, organization_id: str, *, limit: int, offset: int) -> list[AoiResponse]:
        return self._repository.list_aois(
            organization_id, limit=limit, offset=offset
        )

    def get_aoi(self, aoi_id: UUID, organization_id: str) -> AoiResponse:
        return self._repository.get_aoi(aoi_id, organization_id)

    # Discovery -----------------------------------------------------------

    def discover(
        self, payload: DiscoveryRequest, actor: UserModel
    ) -> DiscoveryResponse:
        if self._provider is None:
            raise SatelliteProviderNotConfigured(
                "Satellite catalog discovery is not configured on this server."
            )
        if payload.limit > self._settings.satellite_max_results:
            raise SatelliteValidationError(
                "The discovery limit exceeds the configured maximum."
            )
        aoi = self._repository.get_aoi_model(payload.aoi_id, actor.organization_id)

        result = self._provider.search(
            bbox=(aoi.bbox_west, aoi.bbox_south, aoi.bbox_east, aoi.bbox_north),
            start=payload.start,
            end=payload.end,
            collections=tuple(collection.value for collection in payload.collections),
            limit=payload.limit,
            cloud_cover_max=payload.cloud_cover_max,
            tile_id=payload.tile_id,
            polarisation=tuple(payload.polarisation) if payload.polarisation else None,
            orbit_direction=payload.orbit_direction,
            relative_orbit=payload.relative_orbit,
        )
        persisted = self._repository.persist_discovery(
            payload.aoi_id,
            self._settings.satellite_provider,
            result.products,
            actor,
            skipped=result.skipped,
            truncated=result.truncated,
        )
        return build_discovery_response(
            payload,
            self._settings.satellite_provider,
            persisted,
            skipped=result.skipped,
            truncated=result.truncated,
            retrieved_at=self._now(),
            repository=self._repository,
        )

    # Acquisitions --------------------------------------------------------

    def create_acquisition(
        self, payload: AcquisitionCreate, actor: UserModel
    ) -> AcquisitionResponse:
        return self._repository.create_acquisition(payload, actor)

    # Jobs ----------------------------------------------------------------

    def create_job(self, payload: JobCreate, actor: UserModel) -> JobResponse:
        return self._repository.create_job(
            payload,
            actor,
            processor_available=self._processing_engine is not None,
        )

    def run_job(
        self, job_id: UUID, payload: JobActionRequest, actor: UserModel
    ) -> JobResponse:
        job = self._repository.get_job_model(job_id, actor.organization_id)
        if job.status != "queued":
            raise SatelliteWorkflowError(
                "Only a queued processing job can be started."
            )

        if self._processing_engine is None:
            return self._repository.transition_job(
                job_id,
                actor.organization_id,
                actor,
                "blocked",
                payload.reason,
                error_category="processor_unavailable",
                error_detail=(
                    "No satellite raster processor is configured in Phase 2A; "
                    "no analysis result was produced."
                ),
            )

        self._repository.transition_job(
            job_id,
            actor.organization_id,
            actor,
            "running",
            payload.reason,
        )
        try:
            self._processing_engine.run(job)
        except ProcessingEngineError as exc:
            return self._repository.transition_job(
                job_id,
                actor.organization_id,
                actor,
                "failed",
                payload.reason,
                error_category=exc.category,
                error_detail=exc.detail,
            )
        except Exception:
            # Engine failures are reported by category only. Provider payloads,
            # credentials, and stack traces are never returned to the client.
            return self._repository.transition_job(
                job_id,
                actor.organization_id,
                actor,
                "failed",
                payload.reason,
                error_category="processing_failed",
                error_detail="The satellite processor failed unexpectedly.",
            )

        if not self._repository.has_result_for_job(job.id):
            return self._repository.transition_job(
                job_id,
                actor.organization_id,
                actor,
                "failed",
                payload.reason,
                error_category="missing_result",
                error_detail=(
                    "The processor finished without persisting an analysis "
                    "result; the job is not marked succeeded."
                ),
            )
        return self._repository.transition_job(
            job_id,
            actor.organization_id,
            actor,
            "succeeded",
            payload.reason,
        )

    def cancel_job(
        self, job_id: UUID, payload: JobActionRequest, actor: UserModel
    ) -> JobResponse:
        return self._repository.transition_job(
            job_id,
            actor.organization_id,
            actor,
            "cancelled",
            payload.reason,
        )

    def list_results(
        self,
        organization_id: str,
        *,
        aoi_id: UUID | None,
        job_id: UUID | None,
        limit: int,
        offset: int,
    ) -> list[ResultResponse]:
        return self._repository.list_results(
            organization_id,
            aoi_id=aoi_id,
            job_id=job_id,
            limit=limit,
            offset=offset,
        )
