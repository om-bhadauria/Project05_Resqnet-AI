"""Shared helpers for Phase 1A hazard-neutral tests.

These are test-only utilities. They use the public repository functions rather
than inserting rows directly, except where a test explicitly targets stored
state.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi.testclient import TestClient

from app.events.repository import create_event
from app.events.schemas import EventCreate, SourceRecordInput
from app.sources.repository import create_source
from app.sources.schemas import SourceAuthentication, SourceCreate


FIXED_NOW = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
_UNSET = object()


def register_source(
    client: TestClient,
    source_id: str = "test-agency",
    *,
    name: str = "Test Agency",
    hazards: tuple[str, ...] = ("flood", "cyclone"),
    enabled: bool = True,
    interval: int | None = 60,
) -> None:
    with client.app.state.database.transaction() as session:
        create_source(
            session,
            SourceCreate(
                id=source_id,
                name=name,
                category="official_agency",
                documentation_url="https://example.test/docs",
                data_format="JSON",
                geographic_coverage="Global test coverage",
                supported_hazards=list(hazards),
                authentication=SourceAuthentication(
                    required=True,
                    note="Public API key requested from the provider portal.",
                ),
                attribution=name,
                license_url="https://example.test/license",
                enabled=enabled,
                expected_update_interval_minutes=interval,
            ),
        )


def seed_event(
    client: TestClient,
    source_id: str = "test-agency",
    external_event_id: str = "evt-0001",
    *,
    now: datetime = FIXED_NOW,
    source_severity: str | None = "Orange",
    source_status: str | None = "Ongoing",
    source_updated_at: datetime | None | object = _UNSET,
    retrieved_at: datetime | None | object = _UNSET,
    **overrides: Any,
):
    payload_values: dict[str, Any] = {
        "hazard": "flood",
        "title": "River flood near the test reach",
        "description": "Provider-described river level above the warning threshold.",
        "location_label": "Test reach",
        "latitude": 12.9716,
        "longitude": 77.5946,
        "occurrence_at": now - timedelta(minutes=30),
        "first_detected_at": now - timedelta(minutes=15),
        "last_updated_at": now - timedelta(minutes=5),
        "source": SourceRecordInput(
            source_id=source_id,
            external_event_id=external_event_id,
            source_url=f"https://example.test/events/{external_event_id}",
            source_severity=source_severity,
            source_status=source_status,
            retrieved_at=(
                now - timedelta(minutes=2) if retrieved_at is _UNSET else retrieved_at
            ),
            source_updated_at=(
                now - timedelta(minutes=5)
                if source_updated_at is _UNSET
                else source_updated_at
            ),
            attribution="Test Agency",
            raw_reference=f"test:{external_event_id}",
        ),
    }
    payload_values.update(overrides)
    payload = EventCreate(**payload_values)
    with client.app.state.database.transaction() as session:
        return create_event(session, payload, now=now)
