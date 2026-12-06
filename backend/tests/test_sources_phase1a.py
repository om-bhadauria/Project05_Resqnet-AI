from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.sources.repository import create_source, record_sync_attempt
from app.sources.schemas import SourceAuthentication, SourceCreate, SourceErrorCategory
from tests.phase1a_support import register_source


SOURCE_KEYS = {
    "id",
    "name",
    "category",
    "documentation_url",
    "data_format",
    "geographic_coverage",
    "supported_hazards",
    "authentication",
    "attribution",
    "license_url",
    "enabled",
    "expected_update_interval_minutes",
    "last_successful_update_at",
    "last_attempted_update_at",
    # Phase 1B additive ingestion-health fields.
    "last_successful_ingestion_at",
    "last_ingestion_attempted_at",
    "last_received_records",
    "last_accepted_records",
    "last_inserted_records",
    "last_rejected_records",
    "last_updated_records",
    "last_duplicate_records",
    "last_error_category",
    "freshness",
    "status",
    "created_at",
    "updated_at",
}


def test_source_registry_starts_empty(client) -> None:
    response = client.get("/api/v1/sources")
    assert response.status_code == 200
    assert response.json()["data"] == []
    assert response.json()["meta"]["total"] == 0


def test_registered_source_is_listed_without_credentials(client) -> None:
    register_source(client, "test-agency", name="Test Agency", enabled=True)

    response = client.get("/api/v1/sources")
    assert response.status_code == 200
    item = response.json()["data"][0]

    assert set(item) == SOURCE_KEYS
    assert item["id"] == "test-agency"
    assert item["supported_hazards"] == ["flood", "cyclone"]
    assert item["authentication"] == {
        "required": True,
        "note": "Public API key requested from the provider portal.",
    }
    assert item["enabled"] is True
    # Phase 1A performs no polling: a configured source is not a synced source.
    assert item["freshness"] == "unknown"
    assert item["status"] == "unknown"
    assert item["last_inserted_records"] is None
    assert item["last_successful_update_at"] is None
    assert item["created_at"].endswith("Z")

    serialized = response.text.lower()
    for forbidden in ("api_key", "apikey", "secret", "password", "bearer "):
        assert forbidden not in serialized


def test_source_detail_and_enabled_filter(client) -> None:
    register_source(client, "alpha", name="Alpha", enabled=True)
    register_source(client, "beta", name="Beta", enabled=False)

    detail = client.get("/api/v1/sources/alpha")
    assert detail.status_code == 200
    assert detail.json()["data"]["id"] == "alpha"

    enabled = client.get("/api/v1/sources", params={"enabled": "true"}).json()
    assert [item["id"] for item in enabled["data"]] == ["alpha"]
    disabled = client.get("/api/v1/sources", params={"enabled": "false"}).json()
    assert [item["id"] for item in disabled["data"]] == ["beta"]

    missing = client.get(f"/api/v1/sources/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


def test_source_health_tracks_attempts_without_external_calls(client) -> None:
    register_source(client, "test-agency", interval=60)

    with client.app.state.database.transaction() as session:
        record_sync_attempt(
            session,
            "test-agency",
            succeeded=False,
            attempted_at=datetime.now(timezone.utc),
            error_category=SourceErrorCategory.timeout,
        )

    failed = client.get("/api/v1/sources/test-agency").json()["data"]
    assert failed["last_error_category"] == "timeout"
    assert failed["last_successful_update_at"] is None
    assert failed["freshness"] == "unknown"
    assert failed["status"] == "unavailable"

    with client.app.state.database.transaction() as session:
        record_sync_attempt(
            session,
            "test-agency",
            succeeded=True,
            attempted_at=datetime.now(timezone.utc),
            received_records=5,
            accepted_records=4,
            rejected_records=0,
            updated_records=1,
            duplicate_records=1,
        )

    healthy = client.get("/api/v1/sources/test-agency").json()["data"]
    assert healthy["last_error_category"] is None
    assert healthy["last_successful_update_at"] is not None
    assert healthy["freshness"] == "current"
    assert healthy["status"] == "healthy"
    assert healthy["last_inserted_records"] == 2

    with client.app.state.database.transaction() as session:
        record_sync_attempt(
            session,
            "test-agency",
            succeeded=True,
            attempted_at=datetime.now(timezone.utc) - timedelta(days=10),
        )

    stale = client.get("/api/v1/sources/test-agency").json()["data"]
    assert stale["freshness"] == "stale"
    assert stale["status"] == "degraded"

    register_source(client, "disabled-agency", name="Disabled Agency", enabled=False)
    disabled = client.get("/api/v1/sources/disabled-agency").json()["data"]
    assert disabled["status"] == "disabled"


def test_source_validation_rules(client) -> None:
    with pytest.raises(ValidationError):
        SourceCreate(
            id="bad id",
            name="Bad",
            category="official_agency",
            supported_hazards=["flood"],
            authentication=SourceAuthentication(),
        )
    with pytest.raises(ValidationError):
        SourceCreate(
            id="test-source",
            name="Test",
            category="official_agency",
            supported_hazards=["meteor_strike"],
            authentication=SourceAuthentication(),
        )
    with pytest.raises(ValidationError):
        SourceCreate(
            id="test-source",
            name="Test",
            category="official_agency",
            supported_hazards=["flood"],
            authentication=SourceAuthentication(required=True),
        )

    register_source(client, "duplicate-source")
    with pytest.raises(ValueError, match="already registered"):
        register_source(client, "duplicate-source")
