from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import math
import re
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.api.schemas import ResponseMeta
from app.satellite.geometry import summarize_polygon


def _utc_timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


class SatelliteCollection(str, Enum):
    sentinel_1_grd = "sentinel-1-grd"
    sentinel_2_l2a = "sentinel-2-l2a"


class SatelliteJobStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    blocked = "blocked"
    cancelled = "cancelled"


class SatelliteResultStatus(str, Enum):
    succeeded = "succeeded"
    failed = "failed"
    no_data = "no_data"


class SatelliteConfidence(str, Enum):
    unassessed = "unassessed"
    low = "low"
    medium = "medium"
    high = "high"


class SatelliteAcquisitionStatus(str, Enum):
    candidate = "candidate"


class SatelliteStorageStatus(str, Enum):
    not_stored = "not_stored"
    queued = "queued"
    downloading = "downloading"
    verifying = "verifying"
    stored = "stored"
    failed = "failed"
    interrupted = "interrupted"
    quarantined = "quarantined"
    cancelled = "cancelled"


class AoiBbox(BaseModel):
    model_config = ConfigDict(extra="forbid")
    west: float = Field(..., ge=-180, le=180)
    south: float = Field(..., ge=-90, le=90)
    east: float = Field(..., ge=-180, le=180)
    north: float = Field(..., ge=-90, le=90)


class AoiCentroid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    latitude: float = Field(..., ge=-90, le=90)
    longitude: float = Field(..., ge=-180, le=180)


class GeoJsonPolygon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]]

    @model_validator(mode="after")
    def validate_ring(self) -> Self:
        # Reuse the server geometry checks so an invalid ring fails at the API
        # boundary rather than inside a transaction.
        summarize_polygon(self.model_dump())
        return self


class AoiCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    geometry: GeoJsonPolygon

    @field_validator("description")
    @classmethod
    def reject_blank_description(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            return None
        return value


class AoiResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    geometry: dict
    bbox: AoiBbox
    centroid: AoiCentroid
    area_km2: float = Field(..., gt=0)
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _serialize_timestamps(self, value: datetime) -> str:
        return _utc_timestamp(value)


class AoiEnvelope(BaseModel):
    data: AoiResponse
    meta: ResponseMeta


class AoiListEnvelope(BaseModel):
    data: list[AoiResponse]
    meta: ResponseMeta


class ProductResponse(BaseModel):
    id: UUID
    provider: str
    collection: str
    provider_product_id: str
    mission: str
    product_type: str
    platform: str | None
    instrument: str | None
    acquired_at: datetime
    bbox: AoiBbox
    footprint: dict
    polarisation: str | None
    orbit_direction: str | None
    relative_orbit: int | None
    size_bytes: int | None
    online: bool | None
    cloud_cover_percent: float | None
    provider_metadata: dict[str, str | int | float | bool | None]
    discovered_at: datetime
    updated_at: datetime

    @field_serializer("acquired_at", "discovered_at", "updated_at")
    def _serialize_timestamps(self, value: datetime) -> str:
        return _utc_timestamp(value)


class ProductEnvelope(BaseModel):
    data: ProductResponse
    meta: ResponseMeta


class ProductListEnvelope(BaseModel):
    data: list[ProductResponse]
    meta: ResponseMeta


class DiscoveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    aoi_id: UUID
    start: datetime
    end: datetime
    collections: list[SatelliteCollection] = Field(..., min_length=1, max_length=2)
    limit: int = Field(default=25, ge=1, le=100)
    # Sentinel-2 L2A specific filters (optical)
    cloud_cover_max: float | None = Field(default=None, ge=0, le=100)
    tile_id: str | None = Field(default=None, pattern=r"^[0-9]{2}[A-Z]{3}$")
    # Sentinel-1 GRD specific filters (SAR)
    polarisation: list[str] | None = Field(default=None, max_length=4)
    orbit_direction: str | None = Field(default=None, pattern=r"^(ascending|descending)$")
    relative_orbit: int | None = Field(default=None, ge=1, le=175)

    @field_validator("start", "end")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("must include a timezone offset")
        return value.astimezone(timezone.utc)

    @field_validator("collections")
    @classmethod
    def reject_duplicate_collections(
        cls, value: list[SatelliteCollection]
    ) -> list[SatelliteCollection]:
        if len(set(value)) != len(value):
            raise ValueError("collections must not contain duplicates")
        return value

    @model_validator(mode="after")
    def validate_window(self) -> Self:
        if self.start >= self.end:
            raise ValueError("start must precede end")
        if (self.end - self.start).total_seconds() > 120 * 24 * 60 * 60:
            raise ValueError("the discovery window must be 120 days or shorter")
        return self

    @model_validator(mode="after")
    def validate_collection_specific_filters(self) -> Self:
        has_sentinel2 = any(c.value == "sentinel-2-l2a" for c in self.collections)
        has_sentinel1 = any(c.value == "sentinel-1-grd" for c in self.collections)

        if has_sentinel2:
            if self.polarisation is not None:
                raise ValueError("polarisation filter is not supported for sentinel-2-l2a")
            if self.orbit_direction is not None:
                raise ValueError("orbit_direction filter is not supported for sentinel-2-l2a")
            if self.relative_orbit is not None:
                raise ValueError("relative_orbit filter is not supported for sentinel-2-l2a")
        if has_sentinel1:
            if self.cloud_cover_max is not None:
                raise ValueError("cloud_cover_max filter is not supported for sentinel-1-grd")
            if self.tile_id is not None:
                raise ValueError("tile_id filter is not supported for sentinel-1-grd")
        return self


class DiscoveryResponse(BaseModel):
    aoi_id: UUID
    provider: str
    collections: list[str]
    window_start: datetime
    window_end: datetime
    requested_limit: int
    returned_count: int
    created_count: int
    updated_count: int
    unchanged_count: int
    skipped_count: int
    truncated: bool
    discovered_at: datetime
    products: list[ProductResponse]
    limitations: list[str]

    @field_serializer("window_start", "window_end", "discovered_at")
    def _serialize_timestamps(self, value: datetime) -> str:
        return _utc_timestamp(value)


class DiscoveryEnvelope(BaseModel):
    data: DiscoveryResponse
    meta: ResponseMeta


class AcquisitionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    aoi_id: UUID
    baseline_product_id: UUID
    event_product_id: UUID
    reason: str = Field(..., min_length=3, max_length=500)


class AcquisitionResponse(BaseModel):
    id: UUID
    aoi_id: UUID
    baseline_product_id: UUID
    event_product_id: UUID
    status: SatelliteAcquisitionStatus
    time_gap_hours: float
    quality_flags: list[str]
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _serialize_timestamps(self, value: datetime) -> str:
        return _utc_timestamp(value)


class AcquisitionEnvelope(BaseModel):
    data: AcquisitionResponse
    meta: ResponseMeta


class AcquisitionListEnvelope(BaseModel):
    data: list[AcquisitionResponse]
    meta: ResponseMeta


_SCALAR_TYPES = (str, int, float, bool, type(None))


class JobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    acquisition_id: UUID
    parameters: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("parameters")
    @classmethod
    def validate_parameters(
        cls, value: dict[str, str | int | float | bool | None]
    ) -> dict[str, str | int | float | bool | None]:
        if len(value) > 32:
            raise ValueError("parameters may contain at most 32 keys")
        for key, item in value.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", key):
                raise ValueError(
                    "parameter keys must be lower_snake_case and at most 64 characters"
                )
            if not isinstance(item, _SCALAR_TYPES):
                raise ValueError("parameter values must be scalar")
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError("parameter numbers must be finite")
            if isinstance(item, str) and len(item) > 200:
                raise ValueError("parameter strings must be 200 characters or fewer")
        return value


class JobActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(..., min_length=3, max_length=500)


class JobResponse(BaseModel):
    id: UUID
    aoi_id: UUID
    acquisition_id: UUID
    algorithm: str
    method_version: str
    parameters: dict[str, str | int | float | bool | None]
    status: SatelliteJobStatus
    processor: str
    processor_available: bool
    progress_percent: int = Field(..., ge=0, le=100)
    error_category: str | None
    error_detail: str | None
    requested_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "requested_at",
        "started_at",
        "finished_at",
        "created_at",
        "updated_at",
    )
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_timestamp(value)


class JobEnvelope(BaseModel):
    data: JobResponse
    meta: ResponseMeta


class JobListEnvelope(BaseModel):
    data: list[JobResponse]
    meta: ResponseMeta


class ExtentResponse(BaseModel):
    id: UUID
    geometry: dict
    area_km2: float = Field(..., ge=0)
    method_version: str
    confidence: SatelliteConfidence
    quality: dict
    is_demo: bool
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created_at(self, value: datetime) -> str:
        return _utc_timestamp(value)


class ResultProvenance(BaseModel):
    provider: str
    provider_url: str
    attribution: str
    license: str
    retrieval: Literal["provider_catalog"] = "provider_catalog"
    baseline_product_id: UUID
    event_product_id: UUID
    algorithm: str
    method_version: str


class ResultResponse(BaseModel):
    id: UUID
    job_id: UUID
    aoi_id: UUID
    acquisition_id: UUID
    status: SatelliteResultStatus
    method_version: str
    algorithm: str
    parameters: dict[str, str | int | float | bool | None | list[str] | list[int] | list[float]]
    baseline_product_id: UUID
    event_product_id: UUID
    computed_at: datetime | None
    extent_area_km2: float | None = Field(default=None, ge=0)
    flood_pixel_count: int | None = Field(default=None, ge=0)
    valid_pixel_count: int | None = Field(default=None, ge=0)
    no_data_pixel_count: int | None = Field(default=None, ge=0)
    confidence: SatelliteConfidence
    quality: dict
    limitations: list[str]
    error_category: str | None
    error_detail: str | None
    is_demo: bool
    created_at: datetime
    provenance: ResultProvenance
    flood_extents: list[ExtentResponse]

    @field_serializer("computed_at", "created_at")
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_timestamp(value)


class ResultEnvelope(BaseModel):
    data: ResultResponse
    meta: ResponseMeta


class ResultListEnvelope(BaseModel):
    data: list[ResultResponse]
    meta: ResponseMeta


class ProviderCapabilityResponse(BaseModel):
    """One provider's declared capability, independent of the others.

    Registration is not authentication and not download readiness. No field
    here is set from a live health check in Phase 2B.2B.
    """

    provider: str
    display_name: str
    selected: bool
    registered: bool = True
    discovery_implemented: bool
    discovery_configured: bool
    authentication_required: bool
    authentication_verified: bool
    asset_access_implemented: bool
    # Additive in Phase 2B.2C. Metadata extraction is separate from signing,
    # authenticated access, and download.
    asset_metadata_implemented: bool = False
    asset_signing_implemented: bool = False
    download_implemented: bool
    processing_available: bool
    readiness: Literal[
        "not_implemented", "not_configured", "configured_not_verified"
    ]
    collections: list[str]
    unavailable_reason: str | None
    limitations: list[str]


class ProviderStatusResponse(BaseModel):
    provider: str
    enabled: bool
    configuration: Literal["disabled", "configured", "missing_credentials"]
    collections: list[str]
    download_enabled: Literal[False] = False
    processing_enabled: Literal[False] = False
    limitations: list[str]
    # Additive in Phase 2B.2B. The legacy fields above keep their meaning for
    # existing clients; this list describes every registered provider.
    providers: list[ProviderCapabilityResponse] = Field(default_factory=list)


class ProviderStatusEnvelope(BaseModel):
    data: ProviderStatusResponse
    meta: ResponseMeta


class JobAuditEntry(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    actor_user_id: str | None
    reason: str
    details: dict[str, str]
    created_at: datetime

    @field_serializer("created_at")
    def _serialize_created_at(self, value: datetime) -> str:
        return _utc_timestamp(value)


class JobAuditEnvelope(BaseModel):
    data: list[JobAuditEntry]
    meta: ResponseMeta


class ProductDownloadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(..., min_length=3, max_length=500)


class ProductStorageResponse(BaseModel):
    product_id: UUID
    status: SatelliteStorageStatus
    locator: str | None
    catalog_size_bytes: int | None
    file_size_bytes: int | None
    sha256: str | None
    checksum_verified: bool
    file_present: bool
    progress_percent: int = Field(..., ge=0, le=100)
    download_started_at: datetime | None
    download_completed_at: datetime | None
    verified_at: datetime | None
    error_category: str | None
    error_detail: str | None

    @field_serializer(
        "download_started_at",
        "download_completed_at",
        "verified_at",
    )
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return None if value is None else _utc_timestamp(value)


class ProductStorageEnvelope(BaseModel):
    data: ProductStorageResponse
    meta: ResponseMeta


class StorageStatusResponse(BaseModel):
    enabled: bool
    ready: bool
    root_label: str
    volume_total_bytes: int | None
    volume_free_bytes: int | None
    quota_bytes: int
    used_bytes: int
    quota_remaining_bytes: int
    reserve_bytes: int
    max_product_bytes: int
    work_cap_bytes: int
    work_used_bytes: int
    max_concurrent_downloads: int
    missing_directories: list[str]
    download_transport_configured: bool
    limitations: list[str]


class StorageStatusEnvelope(BaseModel):
    data: StorageStatusResponse
    meta: ResponseMeta
