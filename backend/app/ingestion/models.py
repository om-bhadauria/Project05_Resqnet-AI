"""Provider-neutral ingestion value objects.

Adapters produce ``NormalizedEvent`` values. The shared ingestion service is
the only component that converts them into the Phase 1A ``EventCreate`` shape,
so provider code cannot bypass canonical validation or provenance handling.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


ProviderAttribute = str | int | float | bool | None


@dataclass(frozen=True)
class ProviderMetadata:
    provider_id: str
    name: str
    category: str
    documentation_url: str
    data_format: str
    geographic_coverage: str
    supported_hazards: tuple[str, ...]
    attribution: str
    license_url: str | None
    expected_update_interval_minutes: int | None
    enabled: bool = True
    authentication_required: bool = False
    authentication_note: str | None = None


@dataclass(frozen=True)
class NormalizedEvent:
    external_event_id: str
    hazard: str
    title: str
    description: str | None
    location_label: str | None
    latitude: float | None
    longitude: float | None
    geometry: dict | None
    occurrence_at: datetime | None
    source_updated_at: datetime | None
    source_url: str | None
    source_severity: str | None
    source_status: str | None
    raw_reference: str | None
    attributes: dict[str, ProviderAttribute] = field(default_factory=dict)


@dataclass(frozen=True)
class RejectedRecord:
    external_event_id: str | None
    category: str
    detail: str


@dataclass(frozen=True)
class ProviderBatch:
    events: list[NormalizedEvent]
    rejections: list[RejectedRecord]
    received: int

    @classmethod
    def build(
        cls,
        events: list[NormalizedEvent],
        rejections: list[RejectedRecord],
    ) -> "ProviderBatch":
        return cls(
            events=events,
            rejections=rejections,
            received=len(events) + len(rejections),
        )
