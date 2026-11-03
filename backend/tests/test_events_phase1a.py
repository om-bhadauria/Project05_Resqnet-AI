from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.models import DisasterEventModel, EventSourceRecordModel
from app.events.repository import UnknownSourceError
from app.events.schemas import (
    DuplicateStatus,
    EventCreate,
    EventFreshness,
    EventVerificationStatus,
    SourceRecordInput,
)
from app.hazards.taxonomy import UnknownHazardError
from tests.phase1a_support import FIXED_NOW, register_source, seed_event


def login(client, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def count(client, model) -> int:
    with client.app.state.database.session() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_empty_event_feed_is_a_correct_empty_response(client) -> None:
    response = client.get("/api/v1/events")
    assert response.status_code == 200
    body = response.json()
    assert body["data"] == []
    assert body["meta"]["limit"] == 50
    assert body["meta"]["offset"] == 0
    assert body["meta"]["count"] == 0
    assert body["meta"]["total"] == 0
    assert body["meta"]["request_id"]


def test_event_serialization_keeps_source_values_and_separates_concepts(client) -> None:
    register_source(client)
    summary = seed_event(client, now=datetime.now(timezone.utc))

    response = client.get(f"/api/v1/events/{summary.id}")
    assert response.status_code == 200
    event = response.json()["data"]

    assert event["id"] == str(summary.id)
    assert event["hazard"] == "flood"
    assert event["hazard_label"] == "Flood"
    assert event["verification_status"] == "unverified"
    assert event["source_severity"] == "Orange"
    assert event["source_status"] == "Ongoing"
    assert event["freshness"] in {"current", "stale", "unknown"}
    assert event["duplicate"]["status"] == "none"
    assert event["duplicate"]["of_event_id"] is None
    assert event["occurrence_at"].endswith("Z")
    assert event["first_detected_at"].endswith("Z")
    assert event["created_at"].endswith("Z")

    assert len(event["sources"]) == 1
    source = event["sources"][0]
    assert source["provider_id"] == "test-agency"
    assert source["provider_name"] == "Test Agency"
    assert source["external_event_id"] == "evt-0001"
    assert source["source_severity"] == "Orange"
    assert source["attribution"] == "Test Agency"
    assert source["license_url"] == "https://example.test/license"
    assert source["is_primary"] is True
    assert source["ingested_at"].endswith("Z")

    # No citizen-report, reporter, organization, or internal record fields leak.
    assert "reporter_user_id" not in event
    assert "organization_id" not in event
    assert "is_demo" not in event
    assert "raw_payload" not in source


def test_missing_values_stay_explicitly_empty(client) -> None:
    register_source(client)
    summary = seed_event(
        client,
        "test-agency",
        "evt-empty",
        description=None,
        location_label=None,
        latitude=None,
        longitude=None,
        geometry=None,
        occurrence_at=None,
        source_severity=None,
        source_status=None,
        source_updated_at=None,
        retrieved_at=None,
    )

    assert summary.description is None
    assert summary.location.label is None
    assert summary.location.latitude is None
    assert summary.location.longitude is None
    assert summary.geometry is None
    assert summary.occurrence_at is None
    assert summary.source_severity is None
    assert summary.source_status is None
    assert summary.verification_status == EventVerificationStatus.unverified
    # No provider timestamps supplied: freshness must not become "current"
    # merely because RESQNET stored the row now.
    assert summary.freshness == EventFreshness.unknown
    assert summary.first_detected_at is not None
    assert summary.last_updated_at is not None
    assert summary.sources[0].retrieved_at is None
    assert summary.sources[0].source_updated_at is None


def test_provider_unknown_severity_is_preserved_not_inferred(client) -> None:
    register_source(client)
    summary = seed_event(
        client,
        source_severity="Unknown",
        source_status="Unknown",
    )
    assert summary.source_severity == "Unknown"
    assert summary.source_status == "Unknown"


def test_freshness_uses_provider_timestamps_only(client) -> None:
    register_source(client)

    current = seed_event(
        client,
        "test-agency",
        "evt-current",
        now=FIXED_NOW,
        source_updated_at=FIXED_NOW - timedelta(minutes=5),
    )
    assert current.freshness == EventFreshness.current

    stale = seed_event(
        client,
        "test-agency",
        "evt-stale",
        now=FIXED_NOW,
        source_updated_at=FIXED_NOW - timedelta(hours=7),
        retrieved_at=FIXED_NOW - timedelta(hours=7),
    )
    assert stale.freshness == EventFreshness.stale

    retrieved_only = seed_event(
        client,
        "test-agency",
        "evt-retrieved",
        now=FIXED_NOW,
        source_updated_at=None,
        retrieved_at=FIXED_NOW - timedelta(minutes=10),
    )
    # Phase 1B tightened this rule: retrieval time is when RESQNET fetched the
    # record, not a provider freshness timestamp. Without one, freshness is
    # unknown rather than a just-fetched record being presented as current.
    assert retrieved_only.freshness == EventFreshness.unknown


def test_timestamps_require_timezone_and_serialize_as_utc(client) -> None:
    with pytest.raises(ValidationError):
        EventCreate(
            hazard="flood",
            title="Naive occurrence timestamp",
            occurrence_at=datetime(2026, 10, 30, 12, 0),
            source=SourceRecordInput(
                source_id="test-agency",
                external_event_id="evt-naive",
            ),
        )

    register_source(client)
    summary = seed_event(
        client,
        source_updated_at=datetime(
            2026, 10, 30, 17, 30, tzinfo=timezone(timedelta(hours=5, minutes=30))
        ),
    )
    dumped = summary.model_dump()
    assert dumped["sources"][0]["source_updated_at"].endswith("Z")
    assert summary.occurrence_at.tzinfo is not None


def test_create_event_requires_registered_source_and_safe_verification(client) -> None:
    with pytest.raises(UnknownSourceError):
        seed_event(client, "unregistered-provider", "evt-x")

    register_source(client)
    with pytest.raises(ValueError, match="must start as unverified or unknown"):
        seed_event(client, "test-agency", "evt-verified-start", verification_status="verified")


def test_same_source_and_external_id_is_idempotent(client) -> None:
    register_source(client)
    first = seed_event(client, "test-agency", "evt-same", title="First title")
    second = seed_event(client, "test-agency", "evt-same", title="A different retry title")

    assert str(first.id) == str(second.id)
    assert count(client, DisasterEventModel) == 1
    assert count(client, EventSourceRecordModel) == 1
    detail = client.get(f"/api/v1/events/{first.id}").json()["data"]
    assert detail["title"] == "First title"


def test_event_filters_and_bounded_pagination(client) -> None:
    register_source(client, hazards=("flood", "cyclone"))

    flood_a = seed_event(
        client,
        "test-agency",
        "evt-flood-a",
        now=FIXED_NOW,
        hazard="flood",
        occurrence_at=FIXED_NOW - timedelta(minutes=30),
        latitude=12.9716,
        longitude=77.5946,
    )
    cyclone = seed_event(
        client,
        "test-agency",
        "evt-cyclone",
        now=FIXED_NOW,
        hazard="cyclone",
        occurrence_at=FIXED_NOW - timedelta(minutes=120),
        latitude=19.0760,
        longitude=72.8777,
    )
    flood_c = seed_event(
        client,
        "test-agency",
        "evt-flood-c",
        now=FIXED_NOW,
        hazard="flood",
        occurrence_at=FIXED_NOW - timedelta(minutes=60),
        latitude=28.6139,
        longitude=77.2090,
    )

    floods = client.get("/api/v1/events", params={"hazard": "FLOOD"}).json()
    assert floods["meta"]["total"] == 2
    assert [item["id"] for item in floods["data"]] == [
        str(flood_a.id),
        str(flood_c.id),
    ]

    bbox = client.get(
        "/api/v1/events",
        params={"bbox": "77.5,12.9,77.7,13.0"},
    ).json()
    assert bbox["meta"]["total"] == 1
    assert bbox["data"][0]["id"] == str(flood_a.id)

    after = client.get(
        "/api/v1/events",
        params={"occurred_from": (FIXED_NOW - timedelta(minutes=45)).isoformat()},
    ).json()
    assert {item["id"] for item in after["data"]} == {str(flood_a.id)}

    before = client.get(
        "/api/v1/events",
        params={"occurred_to": (FIXED_NOW - timedelta(minutes=90)).isoformat()},
    ).json()
    assert {item["id"] for item in before["data"]} == {str(cyclone.id)}

    page = client.get("/api/v1/events", params={"limit": 1, "offset": 1}).json()
    assert page["meta"] == {
        "request_id": page["meta"]["request_id"],
        "limit": 1,
        "offset": 1,
        "count": 1,
        "total": 3,
    }
    assert page["data"][0]["id"] == str(flood_c.id)

    with client.app.state.database.transaction() as session:
        event = session.get(DisasterEventModel, str(flood_c.id))
        assert event is not None
        event.verification_status = "verified"

    verified = client.get(
        "/api/v1/events",
        params={"verification_status": "verified"},
    ).json()
    assert [item["id"] for item in verified["data"]] == [str(flood_c.id)]


def test_invalid_event_queries_are_consistent_422_errors(client) -> None:
    cases = [
        {"hazard": "meteor_strike"},
        {"bbox": "1,2,3"},
        {"bbox": "200,10,210,20"},
        {"occurred_from": "2026-10-30T10:00:00"},
        {
            "occurred_from": (FIXED_NOW + timedelta(hours=1)).isoformat(),
            "occurred_to": FIXED_NOW.isoformat(),
        },
        {"verification_status": "probably_fine"},
        {"limit": 0},
        {"limit": 500},
    ]
    for params in cases:
        response = client.get("/api/v1/events", params=params)
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "validation_error"
        assert response.json()["meta"]["request_id"]


def test_event_retrieval_errors(client) -> None:
    assert client.get(f"/api/v1/events/{uuid4()}").status_code == 404
    assert client.get("/api/v1/events/not-a-uuid").status_code == 422


def test_cross_provider_duplicates_are_flagged_never_merged(client) -> None:
    register_source(client, "alpha", name="Alpha Agency")
    register_source(client, "beta", name="Beta Agency")

    original = seed_event(client, "alpha", "alpha-1")
    suspected = seed_event(client, "beta", "beta-1")

    assert str(original.id) != str(suspected.id)
    assert suspected.duplicate.status == DuplicateStatus.suspected
    assert str(suspected.duplicate.of_event_id) == str(original.id)
    assert "not merged" in suspected.duplicate.reason
    assert count(client, DisasterEventModel) == 2
    assert count(client, EventSourceRecordModel) == 2

    # Different hazard at the same place and time is not a duplicate candidate.
    different_hazard = seed_event(client, "beta", "beta-2", hazard="cyclone")
    assert different_hazard.duplicate.status == DuplicateStatus.none

    # Same hazard and place but far outside the time window is not flagged.
    far_in_time = seed_event(
        client,
        "beta",
        "beta-3",
        occurrence_at=FIXED_NOW + timedelta(hours=8),
    )
    assert far_in_time.duplicate.status == DuplicateStatus.none

    # Same hazard and time but far outside the distance window is not flagged.
    far_in_space = seed_event(
        client,
        "beta",
        "beta-4",
        latitude=10.0,
        longitude=76.0,
    )
    assert far_in_space.duplicate.status == DuplicateStatus.none

    # A second record from the same provider is retained without a
    # cross-provider flag; provider-internal reconciliation is out of scope.
    same_provider = seed_event(
        client,
        "alpha",
        "alpha-2",
        latitude=0.0,
        longitude=0.0,
    )
    assert same_provider.duplicate.status == DuplicateStatus.none
    assert count(client, DisasterEventModel) == 6


def test_events_and_citizen_incidents_stay_separate(client, demo_password) -> None:
    headers = login(client, "citizen@demo.resqnet.local", demo_password)
    before = client.get("/api/v1/incidents").json()
    assert before["data"]

    created = client.post(
        "/api/v1/incidents",
        headers=headers,
        json={
            "category": "flood",
            "description": "Citizen report of water over the service road near the test junction.",
            "location_text": "Test junction",
            "latitude": 12.9716,
            "longitude": 77.5946,
        },
    )
    assert created.status_code == 201
    incident = created.json()["data"]

    events = client.get("/api/v1/events").json()
    assert events["data"] == []
    assert events["meta"]["total"] == 0

    detail = client.get(f"/api/v1/events/{incident['id']}")
    assert detail.status_code == 404

    # Existing public incident behaviour still works and stays privacy-reduced.
    public = client.get(f"/api/v1/incidents/{incident['id']}")
    assert public.status_code == 200
    public_body = public.json()["data"]
    assert public_body["category"] == "flood"
    assert public_body["verification_status"] == "unverified"
    assert "description" not in public_body
    assert "reporter_user_id" not in public_body


def test_unknown_hazard_is_rejected_before_storage(client) -> None:
    register_source(client)
    with pytest.raises((UnknownHazardError, ValidationError)):
        seed_event(client, hazard="meteor_strike")
