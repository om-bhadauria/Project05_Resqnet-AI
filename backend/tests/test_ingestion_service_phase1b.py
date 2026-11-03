"""Deterministic ingestion-service tests: persistence, idempotency, health."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from app.core.database import TransactionCommitError
from app.core.freshness import EVENT_STALE_AFTER_MINUTES, freshness_from_timestamps
from app.core.models import DisasterEventModel, EventSourceRecordModel
from app.events.repository import get_event
from app.ingestion.errors import ProviderFetchError
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.ingestion.service import IngestionService
from app.sources.schemas import SourceErrorCategory
from tests.phase1b_support import (
    GDACS_UPDATED_AT,
    NOW,
    FakeHttpClient,
    eonet_document,
    eonet_event,
    gdacs_item,
    gdacs_rss,
    http_response,
    iso_timestamp,
    rfc822_timestamp,
    usgs_collection,
    usgs_feature,
)


GDACS_URL = "https://provider.test/gdacs"
EONET_URL = "https://provider.test/eonet"
USGS_URL = "https://provider.test/usgs"


def _gdacs_document(*items: str) -> str:
    return gdacs_rss(list(items))


def _sqlite_utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _service(
    client,
    *,
    gdacs: str | None = None,
    eonet: str | None = None,
    usgs: str | None = None,
    error: Exception | None = None,
    commit=None,
) -> IngestionService:
    responses: dict[str, object] = {}
    if gdacs is not None:
        responses[GDACS_URL] = (
            error if error is not None else http_response(gdacs, url=GDACS_URL)
        )
    if eonet is not None:
        responses[EONET_URL] = (
            error if error is not None else http_response(eonet, url=EONET_URL)
        )
    if usgs is not None:
        responses[USGS_URL] = (
            error if error is not None else http_response(usgs, url=USGS_URL)
        )
    adapters = []
    if gdacs is not None or error is not None:
        adapters.append(GdacsAdapter(feed_url=GDACS_URL))
    if eonet is not None:
        adapters.append(EonetAdapter(feed_url=EONET_URL))
    if usgs is not None:
        adapters.append(UsgsAdapter(feed_url=USGS_URL))
    return IngestionService(
        client.app.state.database,
        http_client=FakeHttpClient(responses),  # type: ignore[arg-type]
        adapters=adapters,
        now_factory=lambda: NOW,
        commit=commit,
    )


def test_provider_registration_does_not_fetch_or_claim_health(client) -> None:
    service = _service(client, gdacs="<rss/>")

    assert service.register_providers() == ["gdacs"]
    source = client.get("/api/v1/sources/gdacs").json()["data"]

    assert source["enabled"] is True
    assert source["freshness"] == "unknown"
    assert source["last_attempted_update_at"] is None
    assert source["last_ingestion_attempted_at"] is None
    assert source["last_received_records"] is None


def test_ingestion_inserts_canonical_event_and_updates_health(client) -> None:
    service = _service(client, gdacs=_gdacs_document(gdacs_item()))
    summary = service.run("gdacs")

    assert summary.status == "succeeded"
    assert (summary.received, summary.accepted, summary.rejected) == (1, 1, 0)
    assert (summary.inserted, summary.updated, summary.duplicates) == (1, 0, 0)

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 1
    event = payload["data"][0]

    assert event["hazard"] == "flood"
    assert event["verification_status"] == "unverified"
    assert event["source_severity"] == "Orange"
    assert event["source_status"] == "current"
    assert event["duplicate"] == {"status": "none", "of_event_id": None, "reason": None}
    assert event["freshness"] == "current"
    assert event["location"]["latitude"] == 12.97
    assert event["location"]["label"] == "Testland"

    source_record = event["sources"][0]
    assert source_record["provider_id"] == "gdacs"
    assert source_record["external_event_id"] == "FL12345"
    assert source_record["attribution"].startswith("GDACS")
    assert source_record["is_primary"] is True
    assert source_record["attributes"]["alert_level"] == "Orange"
    assert source_record["raw_payload_hash"] is not None

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["freshness"] == "current"
    assert source["last_successful_update_at"] is not None
    assert source["last_successful_ingestion_at"] is not None
    assert source["last_ingestion_attempted_at"] is not None
    assert source["last_received_records"] == 1
    assert source["last_accepted_records"] == 1
    assert source["last_rejected_records"] == 0
    assert source["last_updated_records"] == 0
    assert source["last_duplicate_records"] == 0
    assert source["last_error_category"] is None


def test_repeated_ingestion_is_idempotent(client) -> None:
    _service(client, gdacs=_gdacs_document(gdacs_item())).run("gdacs")
    first = client.get("/api/v1/events").json()["data"][0]

    summary = _service(client, gdacs=_gdacs_document(gdacs_item())).run("gdacs")

    assert summary.status == "succeeded"
    assert (summary.inserted, summary.updated, summary.duplicates) == (0, 0, 1)

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 1
    assert payload["data"][0]["id"] == first["id"]
    assert len(payload["data"][0]["sources"]) == 1
    assert payload["data"][0]["sources"][0]["external_event_id"] == "FL12345"

    with client.app.state.database.session() as session:
        assert session.scalar(select(func.count()).select_from(EventSourceRecordModel)) == 1


def test_provider_update_changes_content_but_preserves_identity(client) -> None:
    _service(client, gdacs=_gdacs_document(gdacs_item(title="Flood A"))).run("gdacs")
    first = client.get("/api/v1/events").json()["data"][0]

    summary = _service(
        client,
        gdacs=_gdacs_document(
            gdacs_item(
                title="Flood B",
                description="Updated provider description.",
                modified=rfc822_timestamp(NOW - timedelta(minutes=5)),
            )
        ),
    ).run("gdacs")

    assert summary.status == "succeeded"
    assert (summary.inserted, summary.updated, summary.duplicates) == (0, 1, 0)

    updated = client.get("/api/v1/events").json()["data"][0]
    assert updated["id"] == first["id"]
    assert updated["title"] == "Flood B"
    assert updated["description"] == "Updated provider description."
    assert updated["verification_status"] == "unverified"
    assert updated["first_detected_at"] == first["first_detected_at"]
    assert updated["sources"][0]["raw_payload_hash"] != first["sources"][0]["raw_payload_hash"]


def test_missing_provider_fields_do_not_erase_known_values(client) -> None:
    _service(client, gdacs=_gdacs_document(gdacs_item())).run("gdacs")
    first = client.get("/api/v1/events").json()["data"][0]

    _service(
        client,
        gdacs=_gdacs_document(
            gdacs_item(
                title="Flood B",
                point=None,
                description="",
                modified=rfc822_timestamp(NOW - timedelta(minutes=5)),
            )
        ),
    ).run("gdacs")

    updated = client.get("/api/v1/events").json()["data"][0]
    assert updated["title"] == "Flood B"
    # A later record that omits coordinates or description must not erase them.
    assert updated["location"]["latitude"] == first["location"]["latitude"]
    assert updated["description"] == first["description"]
    assert updated["geometry"] == first["geometry"]


def test_invalid_record_is_rejected_without_losing_valid_records(client) -> None:
    broken = (
        gdacs_item(event_id="999")
        .replace("<guid>gdacs-fixture-guid</guid>", "")
        .replace("<gdacs:eventid>999</gdacs:eventid>", "")
    )
    service = _service(
        client,
        gdacs=_gdacs_document(gdacs_item(event_id="1"), broken),
    )
    summary = service.run("gdacs")

    assert summary.status == "partial"
    assert (summary.received, summary.accepted, summary.rejected) == (2, 1, 1)
    assert summary.inserted == 1
    assert summary.error_category is None

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 1
    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["last_received_records"] == 2
    assert source["last_accepted_records"] == 1
    assert source["last_rejected_records"] == 1


def test_provider_timeout_is_isolated_and_recorded(client) -> None:
    service = _service(
        client,
        gdacs="",
        error=ProviderFetchError(SourceErrorCategory.timeout, "provider request timed out"),
    )
    summary = service.run("gdacs")

    assert summary.status == "failed"
    assert summary.error_category == "timeout"
    assert summary.inserted == 0
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["freshness"] == "unavailable"
    assert source["last_error_category"] == "timeout"
    assert source["last_successful_update_at"] is None
    assert source["last_ingestion_attempted_at"] is not None
    assert source["last_successful_ingestion_at"] is None
    assert source["last_received_records"] == 0


def test_malformed_document_is_not_healthy_even_with_http_200(client) -> None:
    service = _service(client, gdacs="<rss><channel>")
    summary = service.run("gdacs")

    assert summary.status == "failed"
    assert summary.error_category == "invalid_response"
    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["freshness"] == "unavailable"
    assert source["last_error_category"] == "invalid_response"
    assert source["last_successful_update_at"] is None


def test_all_records_rejected_marks_source_unhealthy(client) -> None:
    broken = (
        gdacs_item(event_id="1")
        .replace("<guid>gdacs-fixture-guid</guid>", "")
        .replace("<gdacs:eventid>1</gdacs:eventid>", "")
    )
    summary = _service(client, gdacs=_gdacs_document(broken)).run("gdacs")

    assert summary.status == "failed"
    assert summary.error_category == "invalid_response"
    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["freshness"] == "unavailable"
    assert source["last_rejected_records"] == 1


def test_one_provider_failure_does_not_stop_another(client) -> None:
    responses = {
        GDACS_URL: http_response(_gdacs_document(gdacs_item()), url=GDACS_URL),
        EONET_URL: ProviderFetchError(
            SourceErrorCategory.unavailable, "provider connection failed"
        ),
    }
    service = IngestionService(
        client.app.state.database,
        http_client=FakeHttpClient(responses),  # type: ignore[arg-type]
        adapters=[
            GdacsAdapter(feed_url=GDACS_URL),
            EonetAdapter(feed_url=EONET_URL),
        ],
        now_factory=lambda: NOW,
    )

    summaries = service.run_many(["gdacs", "eonet"])
    by_provider = {summary.provider_id: summary for summary in summaries}

    assert by_provider["gdacs"].status == "succeeded"
    assert by_provider["eonet"].status == "failed"
    assert by_provider["eonet"].error_category == "unavailable"
    assert client.get("/api/v1/events").json()["meta"]["total"] == 1
    assert client.get("/api/v1/sources/eonet").json()["data"]["freshness"] == "unavailable"


def test_commit_failure_rolls_back_batch_and_records_failure(client) -> None:
    def failing_commit(session) -> None:
        raise TransactionCommitError("forced commit failure")

    summary = _service(
        client,
        gdacs=_gdacs_document(gdacs_item()),
        commit=failing_commit,
    ).run("gdacs")

    assert summary.status == "failed"
    assert summary.error_category == "unknown"
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0

    source = client.get("/api/v1/sources/gdacs").json()["data"]
    assert source["freshness"] == "unavailable"
    assert source["last_successful_update_at"] is None
    assert source["last_successful_ingestion_at"] is None


def test_eonet_event_without_valid_geometry_is_still_persisted(client) -> None:
    event = eonet_event(
        category="floods",
        category_title="Floods",
        geometry=[
            {
                "date": iso_timestamp(NOW - timedelta(hours=2)),
                "type": "Point",
                "coordinates": [181.0, 91.0],
            }
        ],
    )
    summary = _service(client, eonet=eonet_document([event])).run("eonet")

    assert summary.status == "succeeded"
    stored = client.get("/api/v1/events").json()["data"][0]
    assert stored["hazard"] == "flood"
    assert stored["location"]["latitude"] is None
    assert stored["location"]["longitude"] is None
    assert stored["geometry"] is None
    assert stored["sources"][0]["attributes"]["geometry_rejected"] is True


def test_cross_provider_near_match_is_flagged_not_merged(client) -> None:
    _service(client, gdacs=_gdacs_document(gdacs_item())).run("gdacs")
    gdacs_event = client.get("/api/v1/events").json()["data"][0]

    eonet = eonet_event(
        event_id="EONET_FLOOD_1",
        title="Flood near Testland",
        category="floods",
        category_title="Floods",
        geometry=[
            {
                "date": iso_timestamp(NOW - timedelta(minutes=5)),
                "type": "Point",
                "coordinates": [77.60, 12.98],
            }
        ],
    )
    _service(client, eonet=eonet_document([eonet])).run("eonet")

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 2
    events = {event["sources"][0]["provider_id"]: event for event in payload["data"]}

    assert events["gdacs"]["duplicate"]["status"] == "none"
    assert events["eonet"]["duplicate"]["status"] == "suspected"
    assert events["eonet"]["duplicate"]["of_event_id"] == gdacs_event["id"]
    assert events["eonet"]["duplicate"]["reason"].startswith("Potential cross-provider")


def test_same_provider_never_flags_itself_as_duplicate(client) -> None:
    doc = _gdacs_document(gdacs_item(event_id="1"), gdacs_item(event_id="2"))
    _service(client, gdacs=doc).run("gdacs")

    payload = client.get("/api/v1/events").json()
    assert payload["meta"]["total"] == 2
    assert all(event["duplicate"]["status"] == "none" for event in payload["data"])


def test_usgs_ingestion_preserves_earthquake_details(client) -> None:
    summary = _service(
        client,
        usgs=usgs_collection([usgs_feature()]),
    ).run("usgs")

    assert summary.inserted == 1
    event = client.get("/api/v1/events").json()["data"][0]
    assert event["hazard"] == "earthquake"
    assert event["source_severity"] == "PAGER yellow"
    attributes = event["sources"][0]["attributes"]
    assert attributes["magnitude"] == 4.5
    assert attributes["depth_km"] == 10.0
    assert attributes["significance"] == 312
    assert event["sources"][0]["source_status"] == "reviewed"


def test_unknown_provider_selection_fails_without_side_effects(client) -> None:
    service = _service(client, gdacs=_gdacs_document(gdacs_item()))
    summary = service.run("not-a-provider")

    assert summary.status == "failed"
    assert summary.error_category == "configuration"
    assert client.get("/api/v1/events").json()["meta"]["total"] == 0
    assert client.get("/api/v1/sources").json()["meta"]["total"] == 0


def test_upsert_retains_single_record_and_created_at(client) -> None:
    _service(client, usgs=usgs_collection([usgs_feature()])).run("usgs")
    first = client.get("/api/v1/events").json()["data"][0]

    # A changed provider payload updates the same canonical event because the
    # provider id + external id are the identity, not the content hash.
    _service(
        client,
        usgs=usgs_collection(
            [usgs_feature(magnitude=4.7, place="Updated place")]
        ),
    ).run("usgs")

    updated = client.get("/api/v1/events").json()["data"][0]
    assert updated["id"] == first["id"]
    assert updated["title"].startswith("M 4.7")
    assert updated["sources"][0]["attributes"]["magnitude"] == 4.7
    assert updated["created_at"] == first["created_at"]


def test_unique_conflict_is_retried_as_idempotent_duplicate(client, monkeypatch) -> None:
    from sqlalchemy.exc import IntegrityError

    import app.ingestion.service as service_module

    original = service_module._persist_event
    attempts = {"count": 0}

    def flaky_persist(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise IntegrityError(
                "INSERT INTO event_source_records",
                {},
                Exception("UNIQUE constraint failed"),
            )
        return original(*args, **kwargs)

    monkeypatch.setattr(service_module, "_persist_event", flaky_persist)

    summary = _service(client, gdacs=_gdacs_document(gdacs_item())).run("gdacs")

    assert attempts["count"] == 2
    assert summary.status == "succeeded"
    assert summary.inserted == 1
    assert client.get("/api/v1/events").json()["meta"]["total"] == 1


def test_repository_upsert_is_idempotent_on_second_identical_call(client) -> None:
    service = _service(client, gdacs=_gdacs_document(gdacs_item()))
    service.run("gdacs")

    with client.app.state.database.session() as session:
        event = session.scalar(select(DisasterEventModel))
        assert event is not None
        first_detected = _sqlite_utc(event.first_detected_at)
        assert get_event(session, event.id, now=NOW).title == "Flood in Testland"
        assert first_detected <= NOW

    assert client.get("/api/v1/events").json()["meta"]["total"] == 1


def test_gdacs_fixture_timeline_is_relative_to_the_controlled_clock() -> None:
    """The fixture timeline must not age into "stale" as wall time advances.

    ``gdacs_item`` expresses its provider timestamps as offsets from ``NOW``.
    Evaluating that same offset against arbitrary calendar dates keeps the
    freshness classification current, which is what makes the ingestion test
    independent of the day it runs on.
    """

    fixture_age = NOW - GDACS_UPDATED_AT
    assert fixture_age < timedelta(minutes=EVENT_STALE_AFTER_MINUTES)

    for simulated_now in (
        NOW + timedelta(days=1),
        NOW + timedelta(days=365),
        datetime(2099, 12, 31, 23, 59, tzinfo=timezone.utc),
    ):
        assert (
            freshness_from_timestamps(
                [simulated_now - fixture_age],
                now=simulated_now,
                stale_after_minutes=EVENT_STALE_AFTER_MINUTES,
            )
            == "current"
        )
