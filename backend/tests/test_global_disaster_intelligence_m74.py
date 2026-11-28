"""Tests for M7.4 Global Disaster Intelligence: Antimeridian BBox and Event Filters."""

from __future__ import annotations

from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.geo import parse_bbox
from app.core.models import (
    Base,
    DataSourceModel,
    DisasterEventModel,
    EventSourceRecordModel,
)
from app.events.repository import list_events
from app.events.schemas import InvalidEventQueryError


@pytest.fixture
def db_session() -> Session:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()

    # Seed test sources
    source_usgs = DataSourceModel(
        id="usgs",
        name="USGS Earthquake Hazards Program",
        category="official_agency",
        enabled=True,
    )
    source_gdacs = DataSourceModel(
        id="gdacs",
        name="GDACS",
        category="official_agency",
        enabled=True,
    )
    session.add_all([source_usgs, source_gdacs])

    now = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)

    # Seed 3 events across various longitudes:
    # Event 1: Fiji / Pacific East of 180 (lon 178.5)
    e1 = DisasterEventModel(
        id="00000000-0000-0000-0000-000000000001",
        hazard_category="earthquake",
        title="M 5.8 Fiji Region",
        location_label="Fiji Islands",
        latitude=-18.0,
        longitude=178.5,
        occurrence_at=now,
        first_detected_at=now,
        verification_status="unverified",
    )
    r1 = EventSourceRecordModel(
        id="rec-1",
        event_id=e1.id,
        source_id="usgs",
        external_event_id="usgs_fiji_1",
        source_severity="moderate",
        is_primary=True,
        retrieved_at=now,
    )

    # Event 2: Samoa / Pacific West of 180 (lon -171.5)
    e2 = DisasterEventModel(
        id="00000000-0000-0000-0000-000000000002",
        hazard_category="cyclone",
        title="Tropical Cyclone Tino",
        location_label="Samoa Region",
        latitude=-14.0,
        longitude=-171.5,
        occurrence_at=now,
        first_detected_at=now,
        verification_status="unverified",
    )
    r2 = EventSourceRecordModel(
        id="rec-2",
        event_id=e2.id,
        source_id="gdacs",
        external_event_id="gdacs_tino_1",
        source_severity="severe",
        is_primary=True,
        retrieved_at=now,
    )

    # Event 3: Prime Meridian / Greenwich (lon 0.5)
    e3 = DisasterEventModel(
        id="00000000-0000-0000-0000-000000000003",
        hazard_category="flood",
        title="Thames Basin Flood Warning",
        location_label="London, United Kingdom",
        latitude=51.5,
        longitude=0.5,
        occurrence_at=now,
        first_detected_at=now,
        verification_status="unverified",
    )
    r3 = EventSourceRecordModel(
        id="rec-3",
        event_id=e3.id,
        source_id="gdacs",
        external_event_id="gdacs_thames_1",
        source_severity="minor",
        is_primary=True,
        retrieved_at=now,
    )

    session.add_all([e1, e2, e3, r1, r2, r3])
    session.commit()

    try:
        yield session
    finally:
        session.close()


def test_parse_bbox_antimeridian_crossing():
    # Standard box
    bounds = parse_bbox("-10.0,40.0,20.0,60.0")
    assert bounds == (-10.0, 40.0, 20.0, 60.0)

    # Antimeridian-crossing box (170E to 170W = 170.0 to -170.0)
    crossing_bounds = parse_bbox("170.0,-25.0,-160.0,-10.0")
    assert crossing_bounds == (170.0, -25.0, -160.0, -10.0)

    # Invalid lat reversed
    with pytest.raises(ValueError, match="invalid or reversed"):
        parse_bbox("10.0,50.0,20.0,40.0")

    # Invalid out of range
    with pytest.raises(ValueError, match="invalid or reversed"):
        parse_bbox("-190.0,0.0,10.0,10.0")


def test_list_events_antimeridian_query(db_session: Session):
    # Query spanning across the dateline from 170E to 160W (170.0, -30.0, -160.0, 0.0)
    # Should find e1 (lon 178.5) and e2 (lon -171.5), but NOT e3 (lon 0.5)
    events, total = list_events(
        db_session,
        bbox="170.0,-30.0,-160.0,0.0",
    )
    assert total == 2
    event_ids = {str(e.id) for e in events}
    assert "00000000-0000-0000-0000-000000000001" in event_ids
    assert "00000000-0000-0000-0000-000000000002" in event_ids
    assert "00000000-0000-0000-0000-000000000003" not in event_ids


def test_list_events_standard_bbox(db_session: Session):
    # Query around Europe/UK: -10 to 10 lon, 45 to 60 lat
    events, total = list_events(
        db_session,
        bbox="-10.0,45.0,10.0,60.0",
    )
    assert total == 1
    assert str(events[0].id) == "00000000-0000-0000-0000-000000000003"
    assert events[0].title == "Thames Basin Flood Warning"


def test_list_events_filters_provider_and_severity(db_session: Session):
    # Filter by provider "usgs"
    usgs_events, usgs_total = list_events(db_session, provider_id="usgs")
    assert usgs_total == 1
    assert str(usgs_events[0].id) == "00000000-0000-0000-0000-000000000001"

    # Filter by provider "gdacs"
    gdacs_events, gdacs_total = list_events(db_session, provider_id="gdacs")
    assert gdacs_total == 2

    # Filter by severity "severe"
    severe_events, severe_total = list_events(db_session, severity="severe")
    assert severe_total == 1
    assert str(severe_events[0].id) == "00000000-0000-0000-0000-000000000002"

    # Filter by country/location "United Kingdom"
    uk_events, uk_total = list_events(db_session, country="United Kingdom")
    assert uk_total == 1
    assert str(uk_events[0].id) == "00000000-0000-0000-0000-000000000003"


def test_http_client_jitter_behavior():
    import httpx
    from app.ingestion.http import HttpxHttpClient
    from app.ingestion.errors import ProviderFetchError

    # Test 1: jitter=False produces exact deterministic backoff
    sleeps_default: list[float] = []

    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with HttpxHttpClient(
        timeout_seconds=1,
        max_retries=2,
        backoff_seconds=0.5,
        jitter=False,
        sleep=lambda s: sleeps_default.append(s),
        transport=httpx.MockTransport(failing_handler),
    ) as client:
        with pytest.raises(ProviderFetchError):
            client.get("https://provider.test/feed")

    assert sleeps_default == [0.5, 1.0]

    # Test 2: jitter_fn supplies custom jitter multiplier
    sleeps_custom: list[float] = []
    with HttpxHttpClient(
        timeout_seconds=1,
        max_retries=2,
        backoff_seconds=0.5,
        jitter_fn=lambda: 1.1,
        sleep=lambda s: sleeps_custom.append(round(s, 2)),
        transport=httpx.MockTransport(failing_handler),
    ) as client:
        with pytest.raises(ProviderFetchError):
            client.get("https://provider.test/feed")

    assert sleeps_custom == [0.55, 1.1]

    # Test 3: jitter=True applies random jitter in [0.8, 1.2] range
    sleeps_jitter: list[float] = []
    with HttpxHttpClient(
        timeout_seconds=1,
        max_retries=2,
        backoff_seconds=1.0,
        jitter=True,
        sleep=lambda s: sleeps_jitter.append(s),
        transport=httpx.MockTransport(failing_handler),
    ) as client:
        with pytest.raises(ProviderFetchError):
            client.get("https://provider.test/feed")

    assert len(sleeps_jitter) == 2
    # attempt 1: base 1.0 * [0.8, 1.2] => [0.8, 1.2]
    assert 0.8 <= sleeps_jitter[0] <= 1.2
    # attempt 2: base 2.0 * [0.8, 1.2] => [1.6, 2.4]
    assert 1.6 <= sleeps_jitter[1] <= 2.4

