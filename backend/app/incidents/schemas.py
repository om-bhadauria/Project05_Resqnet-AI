from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
import math
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.api.schemas import PaginatedResponseMeta, ResponseMeta


class IncidentCategory(str, Enum):
    flood = "flood"
    urban_waterlogging = "urban_waterlogging"


def _utc_timestamp(value: datetime) -> str:
    """Serialize SQLite's naive timestamps as explicit RFC 3339 UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


class ObservedIncidentStatus(str, Enum):
    reported = "reported"
    triaged = "triaged"
    active = "active"
    resolved = "resolved"


class EstimatedRisk(str, Enum):
    high = "high"
    elevated = "elevated"
    lower = "lower"
    unknown = "unknown"


class VerificationStatus(str, Enum):
    unverified = "unverified"
    under_review = "under_review"
    corroborated = "corroborated"
    verified = "verified"
    rejected = "rejected"


class IncidentLocation(BaseModel):
    label: str
    latitude: float | None = None
    longitude: float | None = None


class IncidentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    category: IncidentCategory
    description: Annotated[str, Field(min_length=10, max_length=1000)]
    location_text: Annotated[str | None, Field(default=None, max_length=200)] = None
    latitude: Annotated[float | None, Field(default=None, ge=-90.0, le=90.0)] = None
    longitude: Annotated[float | None, Field(default=None, ge=-180.0, le=180.0)] = None
    observed_at: datetime | None = None

    @field_validator("location_text")
    @classmethod
    def reject_blank_location(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank when supplied")
        return value

    @field_validator("observed_at")
    @classmethod
    def require_timezone(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("must include a timezone offset")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_coordinates(self) -> Self:
        has_lat = self.latitude is not None
        has_lon = self.longitude is not None
        if has_lat != has_lon:
            raise ValueError("latitude and longitude must both be provided or both omitted")
        if has_lat and has_lon:
            if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
                raise ValueError("coordinates must be finite numbers")
        return self


class TransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: str = Field(min_length=3, max_length=40)
    reason: str = Field(min_length=3, max_length=500)


class VerificationTransitionRequest(TransitionRequest):
    status: VerificationStatus


class ObservedStatusTransitionRequest(TransitionRequest):
    status: ObservedIncidentStatus


class IncidentResponse(BaseModel):
    id: UUID
    category: IncidentCategory
    description: str
    location: IncidentLocation
    observed_at: datetime
    reported_at: datetime
    observed_status: ObservedIncidentStatus
    estimated_risk: EstimatedRisk
    verification_status: VerificationStatus
    source: str
    is_demo: bool

    @field_serializer("observed_at", "reported_at")
    def _serialize_timestamps(self, value: datetime) -> str:
        return _utc_timestamp(value)


class IncidentListEnvelope(BaseModel):
    data: list[IncidentResponse]
    meta: ResponseMeta


class IncidentEnvelope(BaseModel):
    data: IncidentResponse
    meta: ResponseMeta


class MyIncidentListEnvelope(BaseModel):
    """Paginated own-report history for the authenticated citizen only."""

    data: list[IncidentResponse]
    meta: PaginatedResponseMeta


class EvidenceResponse(BaseModel):
    """Authorized owner view of one stored incident photo.

    Only opaque identifiers, the detected media type, the verified size, and a
    relative API content path are exposed. The storage locator and any
    user-supplied filename are deliberately absent.
    """

    id: UUID
    incident_id: UUID
    media_type: Literal["image/jpeg", "image/png"]
    byte_size: int
    uploaded_at: datetime
    content_url: str

    @field_serializer("uploaded_at")
    def _serialize_uploaded_at(self, value: datetime) -> str:
        return _utc_timestamp(value)


class EvidenceListEnvelope(BaseModel):
    data: list[EvidenceResponse]
    meta: ResponseMeta


class EvidenceEnvelope(BaseModel):
    data: EvidenceResponse
    meta: ResponseMeta


class PublicLocationPrecision(str, Enum):
    coarse = "coarse"
    approximate = "approximate"
    unavailable = "unavailable"


class PublicIncidentLocation(BaseModel):
    """Approximate public location. Never the stored precision or reporter label for unreviewed reports."""

    label: str
    latitude: float | None = None
    longitude: float | None = None
    precision: PublicLocationPrecision
    precision_meters: int | None = None


class PublicIncidentResponse(BaseModel):
    """Privacy-reduced incident record safe for unauthenticated public clients.

    Deliberately excludes description, source, reporter linkage, organization linkage,
    and exact stored coordinates. Full records remain on authorized operational routes.
    """

    id: UUID
    category: IncidentCategory
    summary: str
    location: PublicIncidentLocation
    observed_at: datetime
    reported_at: datetime
    observed_status: ObservedIncidentStatus
    estimated_risk: EstimatedRisk
    verification_status: VerificationStatus
    is_demo: bool
    data_classification: Literal["demo", "operational"]

    @model_validator(mode="after")
    def reject_hidden_verification_state(self) -> Self:
        if self.verification_status is VerificationStatus.rejected:
            raise ValueError("rejected incidents are not part of the public projection")
        return self


class PublicIncidentListEnvelope(BaseModel):
    data: list[PublicIncidentResponse]
    meta: ResponseMeta


class PublicIncidentEnvelope(BaseModel):
    data: PublicIncidentResponse
    meta: ResponseMeta


class AuditEventResponse(BaseModel):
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


class AuditListEnvelope(BaseModel):
    data: list[AuditEventResponse]
    meta: ResponseMeta


class IncidentTimelineEventResponse(BaseModel):
    id: str
    occurred_at: datetime
    entity_type: str
    entity_id: str
    action: str
    actor_user_id: str | None
    reason: str
    details: dict[str, str]
    task_title: str | None = None
    task_status: str | None = None
    team_name: str | None = None
    previous_team_name: str | None = None

    @field_serializer("occurred_at")
    def _serialize_occurred_at(self, value: datetime) -> str:
        return _utc_timestamp(value)


class IncidentTimelineEnvelope(BaseModel):
    data: list[IncidentTimelineEventResponse]
    meta: ResponseMeta


class IncidentSatelliteEvidenceResponse(BaseModel):
    incident_id: UUID
    latitude: float
    longitude: float
    satellite_status: Literal["available", "unavailable"]
    water_detected: bool = False
    evidence_category: Literal[
        "surface_water_observation",
        "persistent_surface_water",
        "new_surface_water_observation",
        "potential_flood_change",
        "validated_flood_evidence",
        "uncertain",
        "baseline_unavailable",
        "satellite_unavailable",
    ] = "satellite_unavailable"
    sensor: str | None = None
    mission: str | None = None
    observed_at: datetime | None = None
    area_km2: float | None = None
    confidence: str | None = None
    baseline_status: str | None = None
    scl_status: str | None = None
    valid_coverage_percent: float | None = None
    point_risk_score: float | None = None
    point_risk_level: str | None = None
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str = (
        "Citizen reports start unverified. Submission is not confirmation. "
        "Satellite observations indicate surface water or detected change but do not "
        "automatically verify reports or trigger rescue team dispatch. Ground validation required."
    )

    @field_serializer("observed_at")
    def _serialize_observed_at(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return _utc_timestamp(value)


class IncidentSatelliteEvidenceEnvelope(BaseModel):
    data: IncidentSatelliteEvidenceResponse
    meta: ResponseMeta

