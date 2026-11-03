"""Public response shapes for manual refresh jobs.

Only operational metadata is exposed. Provider feed URLs, response bodies,
client addresses, request headers, and credentials have no field here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_serializer

from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.timeutil import utc_timestamp
from app.sources.schemas import SourceErrorCategory


RefreshJobStatus = Literal[
    "queued",
    "running",
    "succeeded",
    "partial",
    "failed",
    "interrupted",
]
RefreshProviderStatus = Literal[
    "pending",
    "running",
    "succeeded",
    "partial",
    "failed",
]


class RefreshRequest(BaseModel):
    """Optional provider allowlist. Omitting it refreshes all providers."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    providers: (
        Annotated[
            list[Annotated[str, Field(min_length=1, max_length=32)]],
            Field(max_length=10),
        ]
        | None
    ) = None


class RefreshProviderProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_id: str
    status: RefreshProviderStatus
    received: int = 0
    accepted: int = 0
    rejected: int = 0
    inserted: int = 0
    updated: int = 0
    duplicates: int = 0
    error_category: SourceErrorCategory | None = None
    error_detail: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @field_serializer("started_at", "finished_at")
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None


class RefreshTotals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    providers_total: int = 0
    providers_completed: int = 0
    providers_succeeded: int = 0
    providers_failed: int = 0
    received: int = 0
    accepted: int = 0
    rejected: int = 0
    inserted: int = 0
    updated: int = 0
    duplicates: int = 0


class RefreshJobResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    status: RefreshJobStatus
    trigger: str
    requested_providers: list[str]
    providers: list[RefreshProviderProgress]
    totals: RefreshTotals
    requested_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cooldown_until: datetime | None
    error_category: SourceErrorCategory | None
    error_detail: str | None

    @field_serializer(
        "requested_at",
        "started_at",
        "finished_at",
        "cooldown_until",
    )
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None


class RefreshStatusData(BaseModel):
    """Cheap pre-flight used by the website and after page reloads."""

    model_config = ConfigDict(extra="forbid")

    mode: Literal["manual"]
    allowed_providers: list[str]
    active_job: RefreshJobResponse | None
    latest_job: RefreshJobResponse | None
    cooldown_active: bool
    cooldown_retry_after_seconds: int
    cooldown_until: datetime | None

    @field_serializer("cooldown_until")
    def _serialize_timestamps(self, value: datetime | None) -> str | None:
        return utc_timestamp(value) if value is not None else None


class RefreshJobEnvelope(BaseModel):
    data: RefreshJobResponse
    meta: ResponseMeta


class RefreshJobListEnvelope(BaseModel):
    data: list[RefreshJobResponse]
    meta: PaginatedResponseMeta


class RefreshStatusEnvelope(BaseModel):
    data: RefreshStatusData
    meta: ResponseMeta
