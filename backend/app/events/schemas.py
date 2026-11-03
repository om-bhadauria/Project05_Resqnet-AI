from __future__ import annotations

from datetime import datetime
from enum import Enum
import math
import re
from typing import Annotated, Self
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
from app.core.timeutil import require_timezone, utc_timestamp
from app.hazards.taxonomy import normalize_hazard_id


class EventVerificationStatus(str, Enum):
    """RESQNET review state for an external event.

    Source-reported existence is not verification. Events start unverified and
    only a future review workflow may promote them. ``unknown`` is kept for
    imported records whose review state is genuinely unavailable.
    """

    unverified = "unverified"
    under_review = "under_review"
    corroborated = "corroborated"
    verified = "verified"
    rejected = "rejected"
    unknown = "unknown"


class EventFreshness(str, Enum):
    current = "current"
    stale = "stale"
    unknown = "unknown"


class DuplicateStatus(str, Enum):
    none = "none"
    suspected = "suspected"
    confirmed = "confirmed"


class InvalidEventQueryError(ValueError):
    pass


GEOJSON_GEOMETRY_TYPES = {"Point", "LineString", "Polygon", "MultiPolygon"}

ProviderAttributeValue = str | int | float | bool | None
_PROVIDER_ATTRIBUTE_KEY = re.compile(r"^[a-z0-9_]{1,64}$")
_MAX_PROVIDER_ATTRIBUTES = 32
_MAX_PROVIDER_ATTRIBUTE_TEXT = 500


def _validate_provider_attributes(
    value: dict | None,
) -> dict[str, ProviderAttributeValue] | None:
    """Allow only a small, curated set of provider-specific scalar values.

    Raw payloads are never stored. Keys are stable snake_case identifiers and
    values are bounded scalars, so an adapter cannot smuggle an entire feed
    document, a nested object, or a credential-bearing URL list into the
    provenance row.
    """

    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("provider attributes must be an object")
    if len(value) > _MAX_PROVIDER_ATTRIBUTES:
        raise ValueError(
            f"provider attributes may contain at most {_MAX_PROVIDER_ATTRIBUTES} keys"
        )

    cleaned: dict[str, ProviderAttributeValue] = {}
    for key, item in value.items():
        if not isinstance(key, str) or not _PROVIDER_ATTRIBUTE_KEY.fullmatch(key):
            raise ValueError(
                "provider attribute keys must be lowercase snake_case identifiers"
            )
        if item is None or isinstance(item, bool):
            cleaned[key] = item
        elif isinstance(item, int):
            cleaned[key] = item
        elif isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("provider attribute numbers must be finite")
            cleaned[key] = item
        elif isinstance(item, str):
            if len(item) > _MAX_PROVIDER_ATTRIBUTE_TEXT:
                raise ValueError("provider attribute text is too long")
            cleaned[key] = item
        else:
            raise ValueError("provider attributes must contain only scalar values")
    return cleaned


def _validate_geojson_geometry(value: dict | None) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("geometry must be a GeoJSON geometry object")
    if set(value) - {"type", "coordinates"}:
        raise ValueError("geometry may only contain type and coordinates")
    geometry_type = value.get("type")
    if geometry_type not in GEOJSON_GEOMETRY_TYPES:
        raise ValueError(
            "geometry type must be one of Point, LineString, Polygon, MultiPolygon"
        )
    coordinates = value.get("coordinates")
    if not isinstance(coordinates, list) or not coordinates:
        raise ValueError("geometry coordinates must be a non-empty array")

    def assert_numeric(node: object) -> None:
        if isinstance(node, list):
            if not node:
                raise ValueError("geometry coordinates must not contain empty arrays")
            for child in node:
                assert_numeric(child)
            return
        if not isinstance(node, (int, float)) or isinstance(node, bool):
            raise ValueError("geometry coordinates must contain only numbers")
        if not math.isfinite(float(node)):
            raise ValueError("geometry coordinates must be finite numbers")

    assert_numeric(coordinates)
    return value


class SourceRecordInput(BaseModel):
    """Provider-specific record supplied by an ingestion adapter.

    Credentials never belong here; ``raw_reference`` must be a public-safe
    locator.
    """

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    source_id: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]{1,63}$")]
    external_event_id: Annotated[str, Field(min_length=1, max_length=200)]
    source_url: Annotated[str | None, Field(default=None, max_length=1000)] = None
    source_severity: Annotated[str | None, Field(default=None, max_length=120)] = None
    source_status: Annotated[str | None, Field(default=None, max_length=120)] = None
    retrieved_at: datetime | None = None
    source_updated_at: datetime | None = None
    attribution: Annotated[str | None, Field(default=None, max_length=300)] = None
    raw_reference: Annotated[str | None, Field(default=None, max_length=500)] = None
    raw_payload_hash: Annotated[
        str | None,
        Field(default=None, max_length=64, pattern=r"^[a-fA-F0-9]{64}$"),
    ] = None
    attributes: dict[str, ProviderAttributeValue] | None = None

    @field_validator("attributes")
    @classmethod
    def validate_attributes(
        cls,
        value: dict | None,
    ) -> dict[str, ProviderAttributeValue] | None:
        return _validate_provider_attributes(value)

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("https://", "http://")):
            raise ValueError("source_url must be an http or https URL")
        return value

    @field_validator("retrieved_at", "source_updated_at")
    @classmethod
    def validate_timezone(cls, value: datetime | None, info) -> datetime | None:
        if value is None:
            return None
        return require_timezone(value, info.field_name)

    @field_validator("source_severity", "source_status")
    @classmethod
    def reject_blank_optional_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank when supplied")
        return value


class EventCreate(BaseModel):
    """Internal write shape used by adapters and tests. No public write route exists."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    hazard: Annotated[str, Field(min_length=1, max_length=64)]
    title: Annotated[str, Field(min_length=3, max_length=300)]
    description: Annotated[str | None, Field(default=None, max_length=2000)] = None
    location_label: Annotated[str | None, Field(default=None, max_length=200)] = None
    latitude: Annotated[float | None, Field(default=None, ge=-90.0, le=90.0)] = None
    longitude: Annotated[float | None, Field(default=None, ge=-180.0, le=180.0)] = None
    geometry: dict | None = None
    occurrence_at: datetime | None = None
    first_detected_at: datetime | None = None
    last_updated_at: datetime | None = None
    verification_status: EventVerificationStatus = EventVerificationStatus.unverified
    source: SourceRecordInput

    @field_validator("hazard")
    @classmethod
    def validate_hazard(cls, value: str) -> str:
        return normalize_hazard_id(value)

    @field_validator("description", "location_label")
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("occurrence_at", "first_detected_at", "last_updated_at")
    @classmethod
    def validate_timezone(cls, value: datetime | None, info) -> datetime | None:
        if value is None:
            return None
        return require_timezone(value, info.field_name)

    @field_validator("geometry")
    @classmethod
    def validate_geometry(cls, value: dict | None) -> dict | None:
        return _validate_geojson_geometry(value)

    @model_validator(mode="after")
    def validate_coordinates(self) -> Self:
        has_latitude = self.latitude is not None
        has_longitude = self.longitude is not None
        if has_latitude != has_longitude:
            raise ValueError("latitude and longitude must both be provided or both omitted")
        if has_latitude and has_longitude:
            if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
                raise ValueError("coordinates must be finite numbers")
        return self

    # ``occurrence_at`` may legitimately be in the future for forecast events
    # (for example a cyclone track), so timestamps are validated individually
    # and are not forced into a particular order.


class EventLocation(BaseModel):
    label: str | None
    latitude: float | None
    longitude: float | None


class EventSourceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    provider_name: str
    external_event_id: str
    source_url: str | None
    source_severity: str | None
    source_status: str | None
    retrieved_at: datetime | None
    source_updated_at: datetime | None
    ingested_at: datetime
    attribution: str | None
    license_url: str | None
    raw_reference: str | None
    raw_payload_hash: str | None
    attributes: dict[str, ProviderAttributeValue] | None
    is_primary: bool

    @field_validator("attributes")
    @classmethod
    def validate_attributes(
        cls,
        value: dict | None,
    ) -> dict[str, ProviderAttributeValue] | None:
        return _validate_provider_attributes(value)

    @field_serializer("retrieved_at", "source_updated_at", "ingested_at")
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None


class DuplicateInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: DuplicateStatus
    of_event_id: UUID | None
    reason: str | None


class DisasterEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: UUID
    hazard: str
    hazard_label: str
    title: str
    description: str | None
    location: EventLocation
    geometry: dict | None
    occurrence_at: datetime | None
    first_detected_at: datetime
    last_updated_at: datetime
    verification_status: EventVerificationStatus
    freshness: EventFreshness
    source_severity: str | None
    source_status: str | None
    sources: list[EventSourceResponse]
    duplicate: DuplicateInfo
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "occurrence_at",
        "first_detected_at",
        "last_updated_at",
        "created_at",
        "updated_at",
    )
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None

    @model_validator(mode="after")
    def validate_source_records(self) -> Self:
        if not self.sources:
            raise ValueError("an event must expose at least one source record")
        if sum(1 for source in self.sources if source.is_primary) > 1:
            raise ValueError("an event may have at most one primary source record")
        return self


class EventListEnvelope(BaseModel):
    data: list[DisasterEventResponse]
    meta: PaginatedResponseMeta


class EventEnvelope(BaseModel):
    data: DisasterEventResponse
    meta: ResponseMeta
