"""Deterministic provider-ingestion reliability harness (Phase 3A.1).

Every test here serves provider documents through ``FakeHttpClient``; no test
performs network access. The module adds the coverage that the Phase 1B suites
did not have: the zero-record versus malformed distinction, per-record savepoint
rollback, three-provider failure isolation, adapter record limits, USGS
duplicate detection, non-fabricated coordinates/timestamps at the persistence
boundary, and the invariants that re-ingestion never duplicates source records
and never merges suspected cross-provider duplicates.

Existing Phase 1B suites remain the place for baseline parsing assertions; this
module intentionally covers only gaps.
"""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

import pytest
from sqlalchemy import func, select

import app.ingestion.service as ingestion_service_module
from app.core.models import DisasterEventModel, EventSourceRecordModel
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from tests.ingestion_reliability_support import (
    MALFORMED_DOCUMENTS,
    ZERO_RECORD_DOCUMENTS,
    build_adapter,
    build_service,
)
from tests.phase1b_support import (
    NOW,
    eonet_document,
    eonet_event,
    gdacs_item,
    gdacs_rss,
    http_response,
    iso_timestamp,
    usgs_collection,
    usgs_feature,
)


def _count(database, model) -> int:
    with database.session() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def _parse(provider_id: str, document: str):
    return build_adapter(provider_id).parse(
        http_response(document, url=f"https://provider.test/{provider_id}")
    )


# --------------------------------------------------------------------------
# Zero-record documents are valid input, not failures
# --------------------------------------------------------------------------


@pytest.mark.parametrize("provider_id", sorted(ZERO_RECORD_DOCUMENTS))
def test_zero_record_document_parses_to_an_empty_batch(provider_id: str) -> None:
    batch = _parse(provider_id, ZERO_RECORD_DOCUMENTS[provider_id])

    assert batch.received == 0
    assert batch.events == []
    assert batch.rejections == []


# --------------------------------------------------------------------------
# EONET: invalid dates, missing geometry, record limit
# --------------------------------------------------------------------------


@pytest.mark.parametrize("bad_date", ["not-a-date", "2026-10-30T10:00:00", ""])
def test_eonet_geometry_with_invalid_date_is_not_timestamped(bad_date: str) -> None:
    batch = _parse(
        "eonet",
        eonet_document(
            [
                eonet_event(
                    event_id="EONET_BAD_DATE",
                    geometry=[
                        {
                            "type": "Point",
                            "coordinates": [77.59, 12.97],
                            "date": bad_date,
                        }
                    ],
                )
            ]
        ),
    )

    event = batch.events[0]
    # The location is still usable; only the unusable provider time is dropped.
    assert event.latitude == pytest.approx(12.97)
    assert event.longitude == pytest.approx(77.59)
    assert event.occurrence_at is None
    assert event.source_updated_at is None
    assert "latest_geometry_date" not in event.attributes
    assert "first_geometry_date" not in event.attributes


def test_eonet_event_without_geometry_keeps_unknown_location() -> None:
    batch = _parse(
        "eonet",
        eonet_document([eonet_event(event_id="EONET_NO_GEOMETRY", geometry=[])]),
    )

    event = batch.events[0]
    assert event.latitude is None
    assert event.longitude is None
    assert event.geometry is None
    assert event.occurrence_at is None
    assert event.attributes["geometry_count"] == 0
    assert event.attributes["valid_geometry_count"] == 0
    assert not event.attributes.get("geometry_rejected")


def test_eonet_record_limit_is_respected() -> None:
    document = eonet_document(
        [
            eonet_event(event_id="EONET_LIMIT_1"),
            eonet_event(event_id="EONET_LIMIT_2"),
        ]
    )
    adapter = EonetAdapter(max_records=1, feed_url="https://provider.test/eonet")
    batch = adapter.parse(http_response(document))

    assert batch.received == 1
    assert [event.external_event_id for event in batch.events] == ["EONET_LIMIT_1"]


# --------------------------------------------------------------------------
# USGS: duplicate identifiers, limits, malformed entries, invalid epochs
# --------------------------------------------------------------------------


def test_usgs_duplicate_identifier_in_payload_is_rejected() -> None:
    feature = usgs_feature(event_id="us-duplicate")
    batch = _parse("usgs", usgs_collection([feature, feature]))

    assert batch.received == 2
    assert len(batch.events) == 1
    assert batch.events[0].external_event_id == "us-duplicate"
    assert [rejection.category for rejection in batch.rejections] == [
        "duplicate_in_payload"
    ]


def test_usgs_record_limit_is_respected() -> None:
    document = usgs_collection(
        [usgs_feature(event_id=f"us-limit-{index}") for index in range(3)]
    )
    adapter = UsgsAdapter(max_records=2, feed_url="https://provider.test/usgs")
    batch = adapter.parse(http_response(document))

    assert batch.received == 2
    assert [event.external_event_id for event in batch.events] == [
        "us-limit-0",
        "us-limit-1",
    ]


def test_usgs_non_object_feature_is_rejected_but_others_parse() -> None:
    batch = _parse(
        "usgs",
        usgs_collection([usgs_feature(event_id="us-good"), "not-an-object"]),
    )

    assert batch.received == 2
    assert [event.external_event_id for event in batch.events] == ["us-good"]
    assert [rejection.category for rejection in batch.rejections] == ["invalid_event"]


def test_usgs_feature_without_properties_keeps_unknown_values() -> None:
    batch = _parse(
        "usgs",
        usgs_collection(
            [
                {
                    "type": "Feature",
                    "id": "us-no-props",
                    "properties": None,
                    "geometry": {
                        "type": "Point",
                        "coordinates": [77.59, 12.97, 5.0],
                    },
                }
            ]
        ),
    )

    event = batch.events[0]
    assert event.external_event_id == "us-no-props"
    assert event.hazard == "other"
    assert event.title == "USGS event us-no-props"
    assert event.occurrence_at is None
    assert event.source_updated_at is None
    assert event.location_label is None
    assert event.latitude == pytest.approx(12.97)
    assert event.longitude == pytest.approx(77.59)
    assert "magnitude" not in event.attributes
    assert "review_status" not in event.attributes


def test_usgs_invalid_epoch_values_are_not_timestamped() -> None:
    feature = usgs_feature(event_id="us-bad-time")
    feature["properties"]["time"] = 1e30
    feature["properties"]["updated"] = True
    batch = _parse("usgs", usgs_collection([feature]))

    event = batch.events[0]
    assert event.occurrence_at is None
    assert event.source_updated_at is None
    # The valid geometry survives; only the unusable times are discarded.
    assert event.latitude == pytest.approx(12.97)


# --------------------------------------------------------------------------
# GDACS: invalid coordinates
# --------------------------------------------------------------------------


@pytest.mark.parametrize("point", ["abc def", "NaN Inf", "12.97 77.59 88"])
def test_gdacs_non_numeric_coordinates_are_rejected(point: str) -> None:
    batch = _parse("gdacs", gdacs_rss([gdacs_item(event_id="99", point=point)]))

    event = batch.events[0]
    assert event.latitude is None
    assert event.longitude is None
    assert event.geometry is None
    assert event.attributes["coordinates_rejected"] is True


# --------------------------------------------------------------------------
# Zero-record versus malformed responses at the service boundary
# --------------------------------------------------------------------------


@pytest.mark.parametrize("provider_id", sorted(ZERO_RECORD_DOCUMENTS))
def test_zero_record_feed_is_successful_not_failed(client, provider_id: str) -> None:
    service = build_service(
        client.app.state.database, **{provider_id: ZERO_RECORD_DOCUMENTS[provider_id]}
    )
    summary = service.run(provider_id)

    assert summary.status == "succeeded"
    assert summary.received == 0
    assert summary.accepted == 0
    assert summary.rejected == 0
    assert summary.error_category is None

    source = client.get(f"/api/v1/sources/{provider_id}").json()["data"]
    assert source["freshness"] == "current"
    assert source["last_error_category"] is None
    assert source["last_received_records"] == 0
    assert source["last_accepted_records"] == 0

    assert client.get("/api/v1/events").json()["meta"]["total"] == 0


@pytest.mark.parametrize("provider_id", sorted(MALFORMED_DOCUMENTS))
def test_malformed_document_is_failed_and_unavailable_for_every_provider(
    client, provider_id: str
) -> None:
    service = build_service(
        client.app.state.database, **{provider_id: MALFORMED_DOCUMENTS[provider_id]}
    )
    summary = service.run(provider_id)

    assert summary.status == "failed"
    assert summary.received == 0
    assert summary.error_category == "invalid_response"

    source = client.get(f"/api/v1/sources/{provider_id}").json()["data"]
    assert source["freshness"] == "unavailable"
    assert source["last_successful_update_at"] is None
    assert source["last_error_category"] == "invalid_response"

    assert client.get("/api/v1/events").json()["meta"]["total"] == 0


# --------------------------------------------------------------------------
# Idempotency and per-record transaction isolation
# --------------------------------------------------------------------------


def test_gdacs_duplicate_identifier_inside_payload_yields_one_source_record(
    client,
) -> None:
    duplicate_item = gdacs_item(event_id="501")
    service = build_service(
        client.app.state.database,
        gdacs=gdacs_rss([duplicate_item, duplicate_item]),
    )
    summary = service.run("gdacs")

    assert summary.status == "succeeded"
    assert (summary.received, summary.inserted, summary.duplicates, summary.rejected) == (
        2,
        1,
        1,
        0,
    )

    assert client.get("/api/v1/events").json()["meta"]["total"] == 1
    assert _count(client.app.state.database, EventSourceRecordModel) == 1


def test_record_failure_rolls_back_only_that_record(client, monkeypatch) -> None:
    database = client.app.state.database
    service = build_service(
        database,
        gdacs=gdacs_rss(
            [
                gdacs_item(event_id="1"),
                gdacs_item(event_id="2"),
                gdacs_item(event_id="3"),
            ]
        ),
    )

    real_persist = ingestion_service_module._persist_event

    def fail_second_record(session, event, metadata, retrieved_at, now):
        if event.external_event_id == "FL2":
            raise RuntimeError("simulated per-record persistence failure")
        return real_persist(session, event, metadata, retrieved_at, now)

    monkeypatch.setattr(
        ingestion_service_module, "_persist_event", fail_second_record
    )

    summary = service.run("gdacs")

    assert summary.status == "partial"
    assert (summary.received, summary.accepted, summary.rejected) == (3, 2, 1)
    assert summary.inserted == 2

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 2
    assert {event["sources"][0]["external_event_id"] for event in payload["data"]} == {
        "FL1",
        "FL3",
    }

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["last_accepted_records"] == 2
    assert source["last_rejected_records"] == 1
    assert _count(database, EventSourceRecordModel) == 2


def test_middle_provider_parse_failure_does_not_stop_the_third_provider(
    client,
) -> None:
    service = build_service(
        client.app.state.database,
        gdacs=gdacs_rss([gdacs_item(event_id="801")]),
        eonet=MALFORMED_DOCUMENTS["eonet"],
        usgs=usgs_collection([usgs_feature(event_id="us-third")]),
    )

    summaries = {
        summary.provider_id: summary
        for summary in service.run_many(["gdacs", "eonet", "usgs"])
    }

    assert summaries["gdacs"].status == "succeeded"
    assert summaries["eonet"].status == "failed"
    assert summaries["eonet"].error_category == "invalid_response"
    assert summaries["usgs"].status == "succeeded"

    assert client.get("/api/v1/events").json()["meta"]["total"] == 2
    eonet_source = client.get("/api/v1/sources/eonet").json()["data"]
    assert eonet_source["freshness"] == "unavailable"


def test_reingesting_every_provider_keeps_one_source_record_each(client) -> None:
    database = client.app.state.database
    service = build_service(
        database,
        gdacs=gdacs_rss([gdacs_item(event_id="111")]),
        eonet=eonet_document([eonet_event(event_id="EONET_IDEMPOTENT")]),
        usgs=usgs_collection([usgs_feature(event_id="us-idempotent")]),
    )
    provider_ids = ["gdacs", "eonet", "usgs"]

    first = service.run_many(provider_ids)
    assert [summary.inserted for summary in first] == [1, 1, 1]

    second = service.run_many(provider_ids)
    for summary in second:
        assert summary.status == "succeeded"
        assert summary.inserted == 0
        assert summary.updated == 0
        assert summary.duplicates == 1

    assert _count(database, DisasterEventModel) == 3
    assert _count(database, EventSourceRecordModel) == 3
    assert client.get("/api/v1/events").json()["meta"]["total"] == 3


def test_eonet_changed_content_updates_the_existing_event(client) -> None:
    database = client.app.state.database
    first_service = build_service(
        database,
        eonet=eonet_document(
            [eonet_event(event_id="EONET_CHANGED", title="Original title")]
        ),
    )
    assert first_service.run("eonet").inserted == 1

    second_service = build_service(
        database,
        eonet=eonet_document(
            [eonet_event(event_id="EONET_CHANGED", title="Updated title")]
        ),
    )
    summary = second_service.run("eonet")

    assert summary.status == "succeeded"
    assert (summary.inserted, summary.updated, summary.duplicates) == (0, 1, 0)
    assert _count(database, DisasterEventModel) == 1
    assert _count(database, EventSourceRecordModel) == 1

    event = client.get("/api/v1/events").json()["data"][0]
    assert event["title"] == "Updated title"


def test_suspected_cross_provider_duplicate_stays_unmerged_after_reingestion(
    client,
) -> None:
    database = client.app.state.database
    service = build_service(
        database,
        gdacs=gdacs_rss([gdacs_item(event_id="301")]),
        eonet=eonet_document(
            [
                eonet_event(
                    event_id="EONET_NEAR",
                    category="floods",
                    category_title="Floods",
                    geometry=[
                        {
                            "type": "Point",
                            "coordinates": [77.60, 12.98],
                            "date": iso_timestamp(NOW - timedelta(minutes=10)),
                        }
                    ],
                )
            ]
        ),
    )

    service.run_many(["gdacs", "eonet"])

    before = {
        event["sources"][0]["provider_id"]: event
        for event in client.get("/api/v1/events").json()["data"]
    }
    assert len(before) == 2
    assert before["gdacs"]["duplicate"]["status"] == "none"
    assert before["eonet"]["duplicate"]["status"] == "suspected"
    assert before["eonet"]["duplicate"]["of_event_id"] == before["gdacs"]["id"]
    suspected_event_id = before["eonet"]["id"]
    duplicate_of = before["eonet"]["duplicate"]["of_event_id"]

    service.run_many(["gdacs", "eonet"])

    after = {
        event["sources"][0]["provider_id"]: event
        for event in client.get("/api/v1/events").json()["data"]
    }
    assert len(after) == 2
    assert after["eonet"]["id"] == suspected_event_id
    assert after["eonet"]["duplicate"]["status"] == "suspected"
    assert after["eonet"]["duplicate"]["of_event_id"] == duplicate_of
    assert after["gdacs"]["duplicate"]["status"] == "none"
    assert _count(database, DisasterEventModel) == 2
    assert _count(database, EventSourceRecordModel) == 2


# --------------------------------------------------------------------------
# Invalid provider values are never replaced with fabricated defaults
# --------------------------------------------------------------------------


def test_invalid_provider_values_are_persisted_as_unknown_not_defaults(client) -> None:
    service = build_service(
        client.app.state.database,
        gdacs=gdacs_rss(
            [
                gdacs_item(
                    event_id="77",
                    point="95 200",
                    from_date="not-a-date",
                    modified="not-a-date",
                )
            ]
        ),
    )
    summary = service.run("gdacs")
    assert summary.status == "succeeded"

    event = client.get("/api/v1/events").json()["data"][0]
    assert event["location"]["latitude"] is None
    assert event["location"]["longitude"] is None
    assert event["geometry"] is None
    assert event["occurrence_at"] is None
    assert event["freshness"] == "unknown"
    assert event["sources"][0]["source_updated_at"] is None
    # Retrieval time is recorded, but it is not a provider timestamp.
    assert event["sources"][0]["retrieved_at"] is not None
    assert event["sources"][0]["attributes"]["coordinates_rejected"] is True


def test_ingestion_does_not_add_or_reclassify_public_incidents(client) -> None:
    before = client.get("/api/v1/incidents").json()["data"]
    assert before
    assert all(
        incident["data_classification"] in {"demo", "operational"}
        for incident in before
    )

    service = build_service(
        client.app.state.database,
        gdacs=gdacs_rss([gdacs_item(event_id="401")]),
    )
    assert service.run("gdacs").status == "succeeded"

    after = client.get("/api/v1/incidents").json()["data"]
    assert [incident["id"] for incident in after] == [
        incident["id"] for incident in before
    ]
    assert Counter(
        incident["data_classification"] for incident in after
    ) == Counter(incident["data_classification"] for incident in before)


def test_batch_ingestion_minimizes_sql_queries_for_inserts_and_duplicates(
    client,
) -> None:
    from sqlalchemy import event as sa_event

    database = client.app.state.database
    eonet_items = [
        eonet_event(
            event_id=f"EONET_BATCH_{idx}",
            title=f"Event #{idx}",
            geometry=[
                {
                    "type": "Point",
                    "coordinates": [10.0 + (idx % 50) * 0.2, 20.0 + (idx // 50) * 0.2],
                    "date": iso_timestamp(NOW - timedelta(minutes=idx % 30)),
                }
            ],
        )
        for idx in range(200)
    ]
    service = build_service(database, eonet=eonet_document(eonet_items))

    query_count = 0

    def count_queries(*_args, **_kwargs) -> None:
        nonlocal query_count
        query_count += 1

    sa_event.listen(database.engine, "before_cursor_execute", count_queries)
    try:
        query_count = 0
        first = service.run("eonet")
        first_queries = query_count

        query_count = 0
        second = service.run("eonet")
        second_queries = query_count
    finally:
        sa_event.remove(database.engine, "before_cursor_execute", count_queries)

    assert (first.inserted, first.duplicates, first.rejected) == (200, 0, 0)
    assert (second.inserted, second.duplicates, second.rejected) == (0, 200, 0)
    assert first_queries <= 25
    assert second_queries <= 15
