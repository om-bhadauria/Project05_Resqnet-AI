from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.timeutil import utc_timestamp
from app.hazards.taxonomy import normalize_hazard_id


class SourceErrorCategory(str, Enum):
    timeout = "timeout"
    unavailable = "unavailable"
    rate_limited = "rate_limited"
    invalid_response = "invalid_response"
    unauthorized = "unauthorized"
    configuration = "configuration"
    unknown = "unknown"


class SourceFreshness(str, Enum):
    current = "current"
    stale = "stale"
    unknown = "unknown"
    # No successful fetch has ever completed and an ingestion attempt failed.
    # This is a provider-health state, not a claim that the hazard is absent.
    unavailable = "unavailable"


class SourceAvailabilityStatus(str, Enum):
    healthy = "healthy"
    degraded = "degraded"
    unavailable = "unavailable"
    disabled = "disabled"
    unknown = "unknown"


class InvalidSourceQueryError(ValueError):
    pass


class SourceAuthentication(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    required: bool = False
    note: Annotated[str | None, Field(default=None, max_length=250)] = None

    @field_validator("note")
    @classmethod
    def reject_blank_note(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank when supplied")
        return value


class SourceCreate(BaseModel):
    """Internal registry write shape. No public write route exists in Phase 1A."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]{1,63}$")]
    name: Annotated[str, Field(min_length=2, max_length=200)]
    category: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-z][a-z0-9_]{1,63}$")]
    documentation_url: Annotated[str | None, Field(default=None, max_length=1000)] = None
    data_format: Annotated[str | None, Field(default=None, max_length=120)] = None
    geographic_coverage: Annotated[str | None, Field(default=None, max_length=200)] = None
    supported_hazards: Annotated[list[str], Field(min_length=1)]
    authentication: SourceAuthentication = Field(default_factory=SourceAuthentication)
    attribution: Annotated[str | None, Field(default=None, max_length=300)] = None
    license_url: Annotated[str | None, Field(default=None, max_length=1000)] = None
    enabled: bool = False
    expected_update_interval_minutes: Annotated[int | None, Field(default=None, ge=1, le=525600)] = None

    @field_validator("documentation_url", "license_url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.startswith(("https://", "http://")):
            raise ValueError("must be an http or https URL")
        return value

    @field_validator("supported_hazards")
    @classmethod
    def validate_hazards(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            hazard = normalize_hazard_id(value)
            if hazard not in normalized:
                normalized.append(hazard)
        if not normalized:
            raise ValueError("at least one supported hazard is required")
        return normalized

    @field_validator("data_format", "geographic_coverage", "attribution")
    @classmethod
    def reject_blank_optional_text(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("must not be blank when supplied")
        return value

    @model_validator(mode="after")
    def validate_authentication_note(self) -> Self:
        if self.authentication.required and not self.authentication.note:
            raise ValueError(
                "authentication.note must describe the requirement when authentication is required"
            )
        return self


class SourceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    category: str
    documentation_url: str | None
    data_format: str | None
    geographic_coverage: str | None
    supported_hazards: list[str]
    authentication: SourceAuthentication
    attribution: str | None
    license_url: str | None
    enabled: bool
    expected_update_interval_minutes: int | None
    last_successful_update_at: datetime | None
    last_attempted_update_at: datetime | None
    last_successful_ingestion_at: datetime | None
    last_ingestion_attempted_at: datetime | None
    last_received_records: int | None
    last_accepted_records: int | None
    last_inserted_records: int | None
    last_rejected_records: int | None
    last_updated_records: int | None
    last_duplicate_records: int | None
    last_error_category: SourceErrorCategory | None
    freshness: SourceFreshness
    status: SourceAvailabilityStatus
    created_at: datetime
    updated_at: datetime

    @field_serializer(
        "last_successful_update_at",
        "last_attempted_update_at",
        "last_successful_ingestion_at",
        "last_ingestion_attempted_at",
        "created_at",
        "updated_at",
    )
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None


class SourceListEnvelope(BaseModel):
    data: list[SourceResponse]
    meta: PaginatedResponseMeta


class SourceEnvelope(BaseModel):
    data: SourceResponse
    meta: ResponseMeta
