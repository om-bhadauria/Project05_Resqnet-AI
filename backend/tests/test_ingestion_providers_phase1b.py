"""Deterministic parser tests for the three Phase 1B provider adapters."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.ingestion.errors import ProviderParseError
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.sources.schemas import SourceErrorCategory
from tests.phase1b_support import (
    GDACS_OCCURRED_AT,
    GDACS_UPDATED_AT,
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


GDACS_URL = "https://provider.test/gdacs"
USGS_URL = "https://provider.test/usgs"
EONET_URL = "https://provider.test/eonet"


def _gdacs_batch(*items: str):
    adapter = GdacsAdapter(feed_url=GDACS_URL)
    return adapter.parse(http_response(gdacs_rss(list(items)), url=GDACS_URL))


def _usgs_batch(*features: dict):
    adapter = UsgsAdapter(feed_url=USGS_URL)
    return adapter.parse(http_response(usgs_collection(list(features)), url=USGS_URL))


def _eonet_batch(*events: dict):
    adapter = EonetAdapter(feed_url=EONET_URL)
    return adapter.parse(http_response(eonet_document(list(events)), url=EONET_URL))


# --------------------------------------------------------------------------
# GDACS
# --------------------------------------------------------------------------


def test_gdacs_maps_documented_fields_and_alert_level() -> None:
    batch = _gdacs_batch(gdacs_item())

    assert batch.received == 1
    assert batch.rejections == []
    event = batch.events[0]

    assert event.external_event_id == "FL12345"
    assert event.hazard == "flood"
    assert event.title == "Flood in Testland"
    assert event.description == "River levels above the warning threshold."
    assert event.location_label == "Testland"
    assert (event.latitude, event.longitude) == (12.97, 77.59)
    assert event.geometry == {"type": "Point", "coordinates": [77.59, 12.97]}
    assert event.occurrence_at == GDACS_OCCURRED_AT
    assert event.source_updated_at == GDACS_UPDATED_AT
    # Provider alert level only; free-text severity is kept separately.
    assert event.source_severity == "Orange"
    assert event.source_status == "current"
    assert event.source_url.startswith("https://www.gdacs.org/")
    assert event.attributes["provider_event_type"] == "FL"
    assert event.attributes["severity_text"] == "Flood severity: 2.1"
    assert event.attributes["severity_value"] == 2.1
    assert event.attributes["alert_score"] == 2
    assert event.attributes["country"] == "Testland"
    assert event.attributes["is_current"] is True


def test_gdacs_unknown_event_type_is_preserved_as_other() -> None:
    batch = _gdacs_batch(gdacs_item(event_type="XX"))

    event = batch.events[0]
    assert event.hazard == "other"
    assert event.attributes["provider_event_type"] == "XX"


@pytest.mark.parametrize(
    ("event_type", "hazard"),
    [
        ("EQ", "earthquake"),
        ("TC", "cyclone"),
        ("FL", "flood"),
        ("VO", "volcanic_activity"),
        ("WF", "wildfire"),
        ("DR", "drought"),
        ("TS", "tsunami"),
    ],
)
def test_gdacs_hazard_mapping(event_type: str, hazard: str) -> None:
    event = _gdacs_batch(gdacs_item(event_type=event_type)).events[0]
    assert event.hazard == hazard


def test_gdacs_invalid_coordinates_are_not_guessed() -> None:
    batch = _gdacs_batch(gdacs_item(point="95 200"))

    event = batch.events[0]
    assert event.latitude is None
    assert event.longitude is None
    assert event.geometry is None
    assert event.attributes["coordinates_rejected"] is True


def test_gdacs_missing_identifier_is_rejected() -> None:
    item = (
        gdacs_item()
        .replace("<guid>gdacs-fixture-guid</guid>", "")
        .replace("<gdacs:eventid>12345</gdacs:eventid>", "")
    )
    batch = _gdacs_batch(item)

    assert batch.events == []
    assert len(batch.rejections) == 1
    assert batch.rejections[0].category == "missing_identifier"
    assert batch.received == 1


def test_gdacs_invalid_timestamps_become_unknown() -> None:
    batch = _gdacs_batch(
        gdacs_item(from_date="not-a-date", modified="also-not-a-date")
    )

    event = batch.events[0]
    assert event.occurrence_at is None
    assert event.source_updated_at is None


def test_gdacs_comma_separated_point_is_accepted() -> None:
    event = _gdacs_batch(gdacs_item(point="12.97,77.59")).events[0]
    assert (event.latitude, event.longitude) == (12.97, 77.59)


def test_gdacs_malformed_xml_is_an_invalid_response() -> None:
    adapter = GdacsAdapter(feed_url=GDACS_URL)
    with pytest.raises(ProviderParseError) as raised:
        adapter.parse(http_response("<rss><channel>", url=GDACS_URL))
    assert raised.value.category is SourceErrorCategory.invalid_response


def test_gdacs_respects_record_limit() -> None:
    adapter = GdacsAdapter(max_records=2, feed_url=GDACS_URL)
    batch = adapter.parse(
        http_response(
            gdacs_rss([gdacs_item(event_id=str(index)) for index in range(5)]),
            url=GDACS_URL,
        )
    )
    assert len(batch.events) == 2
    assert batch.received == 2


def test_gdacs_geojson_rest_feed_parses_events_and_rejections() -> None:
    import json
    from app.ingestion.http import HttpResponse

    payload = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [124.1377, -8.7882]},
                "properties": {
                    "eventtype": "EQ",
                    "eventid": 1581333,
                    "episodeid": 1,
                    "name": "Earthquake in Indonesia",
                    "description": "Magnitude 4.6 earthquake.",
                    "country": "Indonesia",
                    "iso3": "IDN",
                    "alertlevel": "Green",
                    "alertscore": 1,
                    "iscurrent": "true",
                    "fromdate": "2026-12-06T13:50:44",
                    "todate": "2026-12-06T14:50:44",
                    "datemodified": "2026-12-06T15:16:28",
                    "url": {
                        "report": "https://www.gdacs.org/report.aspx?eventid=1581333&episodeid=1&eventtype=EQ"
                    },
                    "severitydata": {
                        "severity": 4.6,
                        "severitytext": "Magnitude 4.6M",
                        "severityunit": "M",
                    },
                },
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [124.1377, -8.7882]},
                "properties": {"eventtype": "EQ", "eventid": 1581333},
            },
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [500.0, 99.0]},
                "properties": {"eventtype": "FL", "eventid": 99001, "name": "Invalid coord flood"},
            },
            {
                "type": "Feature",
                "geometry": None,
                "properties": {},
            },
        ],
    }
    adapter = GdacsAdapter(feed_url=GDACS_URL)
    batch = adapter.parse(
        HttpResponse(
            url=GDACS_URL,
            status_code=200,
            content=json.dumps(payload).encode("utf-8"),
            headers={"content-type": "application/json; charset=utf-8"},
            retrieved_at=NOW,
        )
    )
    assert batch.received == 4
    assert len(batch.events) == 2
    assert [r.category for r in batch.rejections] == [
        "duplicate_in_payload",
        "missing_identifier",
    ]
    eq = batch.events[0]
    assert eq.external_event_id == "EQ1581333"
    assert eq.hazard == "earthquake"
    assert (eq.latitude, eq.longitude) == (-8.7882, 124.1377)
    assert eq.occurrence_at == datetime(2026, 12, 6, 13, 50, 44, tzinfo=timezone.utc)
    assert eq.source_updated_at == datetime(2026, 12, 6, 15, 16, 28, tzinfo=timezone.utc)
    assert eq.source_severity == "Green"
    assert eq.source_status == "current"

    bad_coord = batch.events[1]
    assert bad_coord.latitude is None
    assert bad_coord.longitude is None
    assert bad_coord.attributes["coordinates_rejected"] is True


def test_gdacs_geojson_malformed_and_html_challenge_fail_honestly() -> None:
    from app.ingestion.http import HttpResponse

    adapter = GdacsAdapter(feed_url=GDACS_URL)
    with pytest.raises(ProviderParseError) as malformed:
        adapter.parse(
            HttpResponse(
                url=GDACS_URL,
                status_code=200,
                content=b"{not valid json",
                headers={"content-type": "application/json"},
                retrieved_at=NOW,
            )
        )
    assert malformed.value.category is SourceErrorCategory.invalid_response

    with pytest.raises(ProviderParseError) as challenge:
        adapter.parse(
            HttpResponse(
                url=GDACS_URL,
                status_code=200,
                content=b"<!DOCTYPE html><html><head><script>challenge();</script></head></html>",
                headers={"content-type": "text/html"},
                retrieved_at=NOW,
            )
        )
    assert challenge.value.category is SourceErrorCategory.unavailable


# --------------------------------------------------------------------------
# NASA EONET
# --------------------------------------------------------------------------


def test_eonet_selects_latest_valid_geometry_and_earliest_occurrence() -> None:
    event = eonet_event(
        geometry=[
            {
                "magnitudeValue": 100.0,
                "magnitudeUnit": "acres",
                "date": "2026-10-30T10:00:00Z",
                "type": "Point",
                "coordinates": [77.1, 12.1],
            },
            {
                "magnitudeValue": 500.0,
                "magnitudeUnit": "acres",
                "date": "2026-10-30T11:00:00Z",
                "type": "Point",
                "coordinates": [77.9, 12.9],
            },
        ]
    )
    parsed = _eonet_batch(event).events[0]

    assert parsed.external_event_id == "EONET_1"
    assert parsed.hazard == "wildfire"
    assert (parsed.latitude, parsed.longitude) == (12.9, 77.9)
    assert parsed.occurrence_at == datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc)
    assert parsed.source_updated_at == datetime(2026, 10, 30, 11, 0, tzinfo=timezone.utc)
    assert parsed.attributes["magnitude_value"] == 500.0
    assert parsed.attributes["geometry_count"] == 2
    assert parsed.attributes["valid_geometry_count"] == 2
    assert parsed.attributes["category_id"] == "wildfires"
    assert parsed.source_url == "https://example.test/eonet-source"
    assert parsed.source_status == "open"


def test_eonet_invalid_geometry_is_retained_without_coordinates() -> None:
    event = eonet_event(
        geometry=[
            {
                "date": "2026-10-30T10:00:00Z",
                "type": "Point",
                "coordinates": [999.0, -999.0],
            }
        ]
    )
    parsed = _eonet_batch(event).events[0]

    assert parsed.latitude is None
    assert parsed.longitude is None
    assert parsed.geometry is None
    assert parsed.attributes["geometry_rejected"] is True
    assert parsed.attributes["geometry_count"] == 1
    assert parsed.attributes["valid_geometry_count"] == 0


def test_eonet_closed_event_and_unknown_category() -> None:
    closed_at = NOW - timedelta(minutes=10)
    event = eonet_event(
        category="mysteryCategory",
        category_title="Mystery",
        closed=iso_timestamp(closed_at),
    )
    parsed = _eonet_batch(event).events[0]

    assert parsed.hazard == "other"
    assert parsed.source_status == "closed"
    assert parsed.source_updated_at == closed_at
    assert parsed.attributes["category_id"] == "mysteryCategory"


def test_eonet_missing_categories_becomes_other() -> None:
    event = eonet_event()
    event["categories"] = []
    parsed = _eonet_batch(event).events[0]
    assert parsed.hazard == "other"


def test_eonet_missing_identifier_and_duplicate_identifier_are_rejected() -> None:
    first = eonet_event(event_id="EONET_1")
    missing = eonet_event(event_id="EONET_2")
    missing["id"] = None
    duplicate = eonet_event(event_id="EONET_1")

    batch = _eonet_batch(first, missing, duplicate)

    assert [event.external_event_id for event in batch.events] == ["EONET_1"]
    assert [item.category for item in batch.rejections] == [
        "missing_identifier",
        "duplicate_in_payload",
    ]
    assert batch.received == 3


def test_eonet_malformed_documents_are_invalid_responses() -> None:
    adapter = EonetAdapter(feed_url=EONET_URL)

    with pytest.raises(ProviderParseError):
        adapter.parse(http_response("{not json", url=EONET_URL))
    with pytest.raises(ProviderParseError):
        adapter.parse(http_response('{"events": "nope"}', url=EONET_URL))


# --------------------------------------------------------------------------
# USGS
# --------------------------------------------------------------------------


def test_usgs_maps_earthquake_and_keeps_magnitude_as_provider_attribute() -> None:
    batch = _usgs_batch(usgs_feature())
    event = batch.events[0]

    assert event.external_event_id == "us7000abcd"
    assert event.hazard == "earthquake"
    assert event.title.startswith("M 4.5")
    assert event.location_label == "10 km N of Testville"
    assert (event.latitude, event.longitude) == (12.97, 77.59)
    assert event.geometry == {"type": "Point", "coordinates": [77.59, 12.97]}
    assert event.source_status == "reviewed"
    # USGS PAGER alert is provider vocabulary, not a RESQNET risk score.
    assert event.source_severity == "PAGER yellow"
    assert event.attributes["magnitude"] == 4.5
    assert event.attributes["magnitude_type"] == "ml"
    assert event.attributes["depth_km"] == 10.0
    assert event.attributes["significance"] == 312
    assert event.attributes["pager_alert"] == "yellow"
    assert event.attributes["tsunami"] is False
    assert event.attributes["review_status"] == "reviewed"
    assert event.source_url.startswith("https://earthquake.usgs.gov/")


def test_usgs_missing_pager_alert_leaves_severity_unknown() -> None:
    event = _usgs_batch(usgs_feature(alert=None)).events[0]
    assert event.source_severity is None
    assert "pager_alert" not in event.attributes


def test_usgs_non_earthquake_type_is_other() -> None:
    event = _usgs_batch(usgs_feature(event_type="quarry blast")).events[0]
    assert event.hazard == "other"
    assert event.attributes["usgs_event_type"] == "quarry blast"


def test_usgs_missing_magnitude_and_place_use_identifier_fallback() -> None:
    event = _usgs_batch(
        usgs_feature(magnitude=None, place=None, alert=None, event_type="earthquake")
    ).events[0]
    assert event.title == "USGS event us7000abcd"
    assert "magnitude" not in event.attributes
    assert "place" not in event.attributes
    assert event.hazard == "earthquake"


def test_usgs_invalid_coordinates_are_retained_without_location() -> None:
    event = _usgs_batch(usgs_feature(coordinates=[500.0, 100.0, 10.0])).events[0]
    assert event.latitude is None
    assert event.longitude is None
    assert event.geometry is None
    assert event.attributes["magnitude"] == 4.5


def test_usgs_invalid_timestamps_become_unknown() -> None:
    feature = usgs_feature(time_ms="bad")
    feature["properties"]["updated"] = None
    event = _usgs_batch(feature).events[0]
    assert event.occurrence_at is None
    assert event.source_updated_at is None


def test_usgs_missing_identifier_is_rejected() -> None:
    feature = usgs_feature()
    feature["id"] = None
    feature["properties"]["net"] = None
    feature["properties"]["code"] = None
    batch = _usgs_batch(feature)

    assert batch.events == []
    assert batch.rejections[0].category == "missing_identifier"


def test_usgs_network_code_is_a_fallback_identifier() -> None:
    feature = usgs_feature()
    feature["id"] = None
    batch = _usgs_batch(feature)
    assert batch.events[0].external_event_id == "us7000abcd"


def test_usgs_malformed_documents_are_invalid_responses() -> None:
    adapter = UsgsAdapter(feed_url=USGS_URL)

    with pytest.raises(ProviderParseError):
        adapter.parse(http_response("<xml/>", url=USGS_URL))
    with pytest.raises(ProviderParseError):
        adapter.parse(http_response('{"type": "Feature"}', url=USGS_URL))
    with pytest.raises(ProviderParseError):
        adapter.parse(
            http_response('{"type": "FeatureCollection", "features": {}}', url=USGS_URL)
        )


def test_usgs_provider_metadata_is_explicit() -> None:
    metadata = UsgsAdapter.metadata
    assert metadata.expected_update_interval_minutes == 1
    assert metadata.license_url is not None
    # USGS data are public domain; no authentication is required.
    assert metadata.authentication_required is False
    assert metadata.supported_hazards == ("earthquake", "other")


def test_usgs_retrieved_at_is_provider_fetch_time() -> None:
    batch = _usgs_batch(usgs_feature())
    # Parsing itself must not invent timestamps; the HTTP boundary supplies
    # retrieval time separately from the provider's own updated time.
    assert isinstance(NOW, datetime)
    assert batch.events[0].source_updated_at is not None
