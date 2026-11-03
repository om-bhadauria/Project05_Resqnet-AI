"""Optional real-data read verification for Phase 1B.

This module is skipped unless ``RESQNET_P1B_LIVE_DB`` points at an isolated,
already-migrated SQLite database populated by ``python -m app.ingestion.cli``.
It performs read-only API checks and never writes to that database.

Example::

    RESQNET_P1B_LIVE_DB="sqlite:///C:/Temp/resqnet-p1b-live/live.db" \\
        python -m pytest tests/test_real_connectivity_phase1b.py -q -s
"""

from __future__ import annotations

import json
import os
from collections import Counter

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from tests.contract_validation import validate


LIVE_DB_URL = os.getenv("RESQNET_P1B_LIVE_DB")

pytestmark = pytest.mark.skipif(
    not LIVE_DB_URL,
    reason="set RESQNET_P1B_LIVE_DB to an isolated ingested database to run",
)


@pytest.fixture
def live_client() -> TestClient:
    settings = Settings(
        app_name="RESQNET AI Phase 1B Read Verification",
        environment="test",
        database_url=LIVE_DB_URL or "",
        token_secret="read-only-verification",
        token_ttl_minutes=60,
        cors_origins=("http://testserver",),
        seed_demo_data=False,
        demo_password="unused",
    )
    app = create_app(settings)
    with TestClient(app) as client:
        yield client


def _all_events(client: TestClient) -> list[dict]:
    events: list[dict] = []
    for offset in (0, 200, 400, 600):
        page = client.get(
            "/api/v1/events", params={"limit": 200, "offset": offset}
        ).json()
        events.extend(page["data"])
        if len(events) >= page["meta"]["total"]:
            break
    return events


def test_real_ingested_events_are_readable_and_contract_valid(live_client) -> None:
    page = live_client.get("/api/v1/events", params={"limit": 200}).json()
    assert page["meta"]["total"] > 0

    events = _all_events(live_client)
    assert len(events) == page["meta"]["total"]

    providers = Counter(event["sources"][0]["provider_id"] for event in events)
    hazards = Counter(event["hazard"] for event in events)
    duplicates = Counter(event["duplicate"]["status"] for event in events)
    freshness = Counter(event["freshness"] for event in events)

    print(
        json.dumps(
            {
                "total_events": page["meta"]["total"],
                "providers": dict(providers),
                "hazards": dict(hazards),
                "duplicate_statuses": dict(duplicates),
                "event_freshness": dict(freshness),
            },
            indent=2,
            sort_keys=True,
        )
    )

    for provider in ("gdacs", "eonet", "usgs"):
        assert providers[provider] > 0, provider

    for event in events[:20]:
        validate(event, "disaster_event.v1.json")
        for record in event["sources"]:
            validate(record, "provenance.v1.json")
        assert event["verification_status"] in {"unverified", "unknown"}
        assert event["duplicate"]["status"] != "confirmed"


def test_real_event_detail_filters_bbox_and_pagination(live_client) -> None:
    sample = live_client.get("/api/v1/events", params={"limit": 1}).json()["data"][0]
    detail = live_client.get(f"/api/v1/events/{sample['id']}").json()["data"]

    validate(detail, "disaster_event.v1.json")
    for record in detail["sources"]:
        validate(record, "provenance.v1.json")
    assert detail["id"] == sample["id"]
    assert detail["sources"]
    assert detail["sources"][0]["attribution"]

    earthquake = live_client.get(
        "/api/v1/events", params={"hazard": "earthquake", "limit": 1}
    ).json()
    wildfire = live_client.get(
        "/api/v1/events", params={"hazard": "wildfire", "limit": 1}
    ).json()
    flood = live_client.get(
        "/api/v1/events", params={"hazard": "flood", "limit": 1}
    ).json()
    print(
        json.dumps(
            {
                "earthquake_total": earthquake["meta"]["total"],
                "wildfire_total": wildfire["meta"]["total"],
                "flood_total": flood["meta"]["total"],
            }
        )
    )
    # Current feeds reliably contain USGS earthquakes and EONET wildfires;
    # flood may legitimately be empty in a given 24-hour window.
    assert earthquake["meta"]["total"] >= 1
    assert wildfire["meta"]["total"] >= 1
    if flood["meta"]["total"] == 0:
        assert flood["data"] == []

    if detail["location"]["latitude"] is not None:
        latitude = detail["location"]["latitude"]
        longitude = detail["location"]["longitude"]
        bbox = (
            f"{longitude - 0.1},{latitude - 0.1},"
            f"{longitude + 0.1},{latitude + 0.1}"
        )
        nearby = live_client.get("/api/v1/events", params={"bbox": bbox}).json()
        assert nearby["meta"]["total"] >= 1

    paged = live_client.get(
        "/api/v1/events", params={"limit": 1, "offset": 1}
    ).json()
    assert paged["meta"]["limit"] == 1
    assert paged["meta"]["offset"] == 1
    assert paged["meta"]["count"] <= 1
    assert paged["meta"]["total"] == detail_count(live_client)


def test_real_source_health_and_taxonomy_are_contract_valid(live_client) -> None:
    sources = live_client.get("/api/v1/sources").json()
    assert sources["meta"]["total"] >= 3
    for source in sources["data"]:
        validate(source, "source_registry.v1.json")
        validate(source["freshness"], "data_freshness.v1.json")
        if source["id"] in {"gdacs", "eonet", "usgs"}:
            assert source["last_successful_update_at"] is not None
            assert source["last_ingestion_attempted_at"] is not None
            assert source["last_received_records"] is not None

    taxonomy = live_client.get("/api/v1/hazards").json()
    validate(taxonomy, "hazard_taxonomy.v1.json")
    assert len(taxonomy["data"]["hazards"]) >= 14


def detail_count(client: TestClient) -> int:
    return client.get("/api/v1/events", params={"limit": 1}).json()["meta"]["total"]
