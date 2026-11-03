"""Read-API integration tests for ingested Phase 1B provider events."""

from __future__ import annotations

from datetime import timedelta

from app.core.models import EventSourceRecordModel
from app.ingestion.errors import ProviderFetchError
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.ingestion.service import IngestionService
from app.sources.schemas import SourceErrorCategory
from tests.contract_validation import validate
from tests.phase1a_support import register_source
from tests.phase1b_support import (
    NOW,
    FakeHttpClient,
    eonet_document,
    eonet_event,
    gdacs_item,
    gdacs_rss,
    http_response,
    usgs_collection,
    usgs_feature,
)


GDACS_URL = "https://provider.test/gdacs"
EONET_URL = "https://provider.test/eonet"
USGS_URL = "https://provider.test/usgs"


def _ingest(client, *, gdacs=None, eonet=None, usgs=None):
    responses = {}
    adapters = []
    if gdacs is not None:
        responses[GDACS_URL] = http_response(gdacs, url=GDACS_URL)
        adapters.append(GdacsAdapter(feed_url=GDACS_URL))
    if eonet is not None:
        responses[EONET_URL] = http_response(eonet, url=EONET_URL)
        adapters.append(EonetAdapter(feed_url=EONET_URL))
    if usgs is not None:
        responses[USGS_URL] = http_response(usgs, url=USGS_URL)
        adapters.append(UsgsAdapter(feed_url=USGS_URL))
    service = IngestionService(
        client.app.state.database,
        http_client=FakeHttpClient(responses),
        adapters=adapters,
        now_factory=lambda: NOW,
    )
    return service.run_many([adapter.provider_id for adapter in adapters])


def _seed_two_sources(client):
    return _ingest(
        client,
        gdacs=gdacs_rss([gdacs_item()]),
        usgs=usgs_collection(
            [
                usgs_feature(
                    event_id="us-api-1",
                    place="Near Testville",
                    coordinates=[78.5, 13.5, 12.0],
                )
            ]
        ),
    )


def test_ingested_events_are_queryable_and_filterable(client) -> None:
    summaries = _seed_two_sources(client)
    assert [summary.status for summary in summaries] == ["succeeded", "succeeded"]

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 2
    assert payload["meta"]["count"] == 2

    by_provider = {
        event["sources"][0]["provider_id"]: event for event in payload["data"]
    }
    assert set(by_provider) == {"gdacs", "usgs"}

    floods = client.get("/api/v1/events", params={"hazard": "flood"}).json()
    assert floods["meta"]["total"] == 1
    assert floods["data"][0]["hazard_label"] == "Flood"

    quakes = client.get("/api/v1/events", params={"hazard": "EARTHQUAKE"}).json()
    assert quakes["meta"]["total"] == 1
    assert quakes["data"][0]["sources"][0]["provider_id"] == "usgs"

    near_flood = client.get(
        "/api/v1/events", params={"bbox": "77.4,12.8,77.8,13.1"}
    ).json()
    assert near_flood["meta"]["total"] == 1
    assert near_flood["data"][0]["sources"][0]["provider_id"] == "gdacs"

    near_quakes = client.get(
        "/api/v1/events", params={"bbox": "78.3,13.3,78.7,13.7"}
    ).json()
    assert near_quakes["meta"]["total"] == 1
    assert near_quakes["data"][0]["sources"][0]["provider_id"] == "usgs"

    page = client.get(
        "/api/v1/events", params={"limit": 1, "offset": 1}
    ).json()
    assert page["meta"] == {
        "request_id": page["meta"]["request_id"],
        "limit": 1,
        "offset": 1,
        "count": 1,
        "total": 2,
    }

    empty = client.get(
        "/api/v1/events", params={"bbox": "0,0,1,1"}
    ).json()
    assert empty["data"] == []
    assert empty["meta"]["total"] == 0


def test_event_detail_and_sources_expose_provenance(client) -> None:
    _ingest(
        client,
        gdacs=gdacs_rss([gdacs_item()]),
    )
    listed = client.get("/api/v1/events").json()["data"][0]
    detail = client.get(f"/api/v1/events/{listed['id']}").json()["data"]

    assert detail["id"] == listed["id"]
    assert detail["verification_status"] == "unverified"
    assert detail["source_severity"] == "Orange"
    assert detail["source_status"] == "current"
    assert detail["duplicate"]["status"] == "none"
    assert detail["location"]["label"] == "Testland"
    assert len(detail["sources"]) == 1

    record = detail["sources"][0]
    assert record["provider_id"] == "gdacs"
    assert record["provider_name"] == "GDACS"
    assert record["external_event_id"] == "FL12345"
    assert record["source_url"].startswith("https://www.gdacs.org/")
    assert record["retrieved_at"] is not None
    assert record["source_updated_at"] is not None
    assert record["ingested_at"] is not None
    assert record["attribution"].startswith("GDACS")
    assert record["raw_reference"] is not None
    assert record["raw_payload_hash"]
    assert record["is_primary"] is True
    assert record["attributes"]["country"] == "Testland"

    validate(detail, "disaster_event.v1.json")
    for source_record in detail["sources"]:
        validate(source_record, "provenance.v1.json")
    validate(detail["freshness"], "data_freshness.v1.json")

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    validate(source, "source_registry.v1.json")


def test_event_with_multiple_source_records_is_rendered_primary_first(client) -> None:
    _ingest(client, gdacs=gdacs_rss([gdacs_item()]))
    event = client.get("/api/v1/events").json()["data"][0]

    register_source(client, "secondary-agency", name="Secondary Agency")
    with client.app.state.database.transaction() as session:
        session.add(
            EventSourceRecordModel(
                event_id=event["id"],
                source_id="secondary-agency",
                external_event_id="SEC-1",
                source_url="https://secondary.test/event/1",
                source_severity="High",
                source_status="Ongoing",
                retrieved_at=NOW,
                source_updated_at=NOW - timedelta(minutes=3),
                ingested_at=NOW,
                attribution="Secondary Agency",
                raw_reference="secondary:1",
                raw_payload_hash="a" * 64,
                source_attributes={"confidence": "reported"},
                is_primary=False,
            )
        )

    detail = client.get(f"/api/v1/events/{event['id']}").json()["data"]
    assert len(detail["sources"]) == 2
    assert detail["sources"][0]["provider_id"] == "gdacs"
    assert detail["sources"][0]["is_primary"] is True
    assert detail["sources"][1]["provider_id"] == "secondary-agency"
    assert detail["sources"][1]["is_primary"] is False
    assert detail["sources"][1]["attributes"] == {"confidence": "reported"}
    # Summary severity remains the primary provider's own vocabulary.
    assert detail["source_severity"] == "Orange"

    validate(detail, "disaster_event.v1.json")
    for source_record in detail["sources"]:
        validate(source_record, "provenance.v1.json")


def test_stale_provider_timestamp_is_not_presented_as_current(client) -> None:
    old = int((NOW - timedelta(hours=8)).timestamp() * 1000)
    _ingest(
        client,
        usgs=usgs_collection(
            [
                usgs_feature(
                    event_id="us-stale-1",
                    updated_ms=old,
                    time_ms=old,
                )
            ]
        ),
    )

    event = client.get("/api/v1/events").json()["data"][0]
    assert event["freshness"] == "stale"
    source = client.get("/api/v1/sources/usgs").json()["data"]
    # Provider health is current (the fetch worked) even though the event data
    # itself is stale. These are deliberately different signals.
    assert source["freshness"] == "current"


def test_event_without_provider_timestamp_reports_unknown_freshness(client) -> None:
    event_payload = eonet_event(
        event_id="EONET_NO_DATE",
        geometry=[
            {
                "type": "Point",
                "coordinates": [77.59, 12.97],
            }
        ],
    )
    _ingest(client, eonet=eonet_document([event_payload]))

    event = client.get("/api/v1/events").json()["data"][0]
    # Retrieval time is not a provider timestamp; missing provider time stays
    # unknown rather than becoming a false "current" signal.
    assert event["freshness"] == "unknown"
    assert event["sources"][0]["source_updated_at"] is None
    assert event["sources"][0]["retrieved_at"] is not None


def test_provider_failure_preserves_previously_ingested_events(client) -> None:
    _ingest(client, gdacs=gdacs_rss([gdacs_item()]))
    before = client.get("/api/v1/events").json()
    assert before["meta"]["total"] == 1

    service = IngestionService(
        client.app.state.database,
        http_client=FakeHttpClient(
            {
                GDACS_URL: ProviderFetchError(
                    SourceErrorCategory.timeout, "provider request timed out"
                )
            }
        ),
        adapters=[GdacsAdapter(feed_url=GDACS_URL)],
        now_factory=lambda: NOW,
    )
    summary = service.run("gdacs")
    assert summary.status == "failed"

    after = client.get("/api/v1/events").json()
    assert after["meta"]["total"] == 1
    assert after["data"][0]["id"] == before["data"][0]["id"]

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    # The last successful fetch was moments ago, so provider freshness remains
    # current; the failed attempt is visible through the error and counters.
    assert source["freshness"] == "current"
    assert source["last_error_category"] == "timeout"
    assert source["last_successful_update_at"] is not None


def test_source_registry_exposes_all_registered_providers_without_fetch(client) -> None:
    service = IngestionService(
        client.app.state.database,
        http_client=FakeHttpClient({}),
        adapters=[
            GdacsAdapter(feed_url=GDACS_URL),
            EonetAdapter(feed_url=EONET_URL),
            UsgsAdapter(feed_url=USGS_URL),
        ],
    )
    assert service.register_providers() == ["gdacs", "eonet", "usgs"]

    payload = client.get("/api/v1/sources").json()
    assert payload["meta"]["total"] == 3
    names = {source["id"]: source for source in payload["data"]}
    assert set(names) == {"gdacs", "eonet", "usgs"}

    gdacs = names["gdacs"]
    assert gdacs["authentication"] == {"required": False, "note": None}
    assert gdacs["license_url"] is None  # not invented
    assert gdacs["expected_update_interval_minutes"] == 6
    assert gdacs["freshness"] == "unknown"
    assert gdacs["last_received_records"] is None

    eonet = names["eonet"]
    assert eonet["expected_update_interval_minutes"] is None  # no documented cadence

    usgs = names["usgs"]
    assert usgs["expected_update_interval_minutes"] == 1
    assert "public domain" in usgs["attribution"]

    for source in payload["data"]:
        validate(source, "source_registry.v1.json")
        assert "api_key" not in str(source).lower()


def test_no_public_ingestion_trigger_exists(client) -> None:
    for path in (
        "/api/v1/ingest",
        "/api/v1/ingestion",
        "/api/v1/ingestion/run",
        "/api/v1/sources/ingest",
    ):
        assert client.get(path).status_code == 404, path
        assert client.post(path).status_code in {404, 405}, path


def test_invalid_event_query_still_returns_structured_422(client) -> None:
    _seed_two_sources(client)

    for params in (
        {"hazard": "meteor_strike"},
        {"bbox": "1,2,3"},
        {"bbox": "200,10,210,20"},
    ):
        response = client.get("/api/v1/events", params=params)
        assert response.status_code == 422, params
        assert response.json()["error"]["code"] == "validation_error"

    assert client.get("/api/v1/events/not-a-uuid").status_code == 422
    assert client.get("/api/v1/events/00000000-0000-4000-8000-000000000000").status_code == 404
