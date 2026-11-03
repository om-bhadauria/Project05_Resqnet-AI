"""Shared helpers for deterministic Phase 1B provider-ingestion tests.

No test in this module performs network access. Provider documents are built
from small, representative fixtures that mirror the real field shapes observed
during the Phase 1B connectivity check.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json

from app.ingestion.http import HttpClient, HttpResponse

NOW = datetime.now(timezone.utc).replace(microsecond=0)
FIXED_NOW = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)

# Fixture timeline anchored to the controlled clock. Provider timestamps must
# never be hardcoded historical literals: freshness is evaluated against the
# real clock by the read API, so a fixed literal would silently age from
# "current" to "stale" as wall-clock time advances.
GDACS_OCCURRED_AT = NOW - timedelta(hours=2)
GDACS_UPDATED_AT = NOW - timedelta(minutes=30)
EONET_OBSERVED_AT = NOW - timedelta(hours=2)


def rfc822_timestamp(value: datetime) -> str:
    """Render an aware datetime in the RFC 822 form the GDACS feed uses."""

    return format_datetime(value.astimezone(timezone.utc), usegmt=True)


def iso_timestamp(value: datetime) -> str:
    """Render an aware datetime in the ISO-8601 UTC form EONET uses."""

    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FakeHttpClient(HttpClient):
    """Deterministic HTTP stand-in keyed by request URL."""

    def __init__(self, responses: dict[str, HttpResponse | Exception]) -> None:
        self._responses = responses
        self.calls: list[str] = []

    def get(self, url: str, *, headers: dict[str, str] | None = None) -> HttpResponse:
        self.calls.append(url)
        if url not in self._responses:
            raise AssertionError(f"unexpected provider URL requested: {url}")
        value = self._responses[url]
        if isinstance(value, Exception):
            raise value
        return value


def http_response(
    content: str | bytes,
    *,
    url: str = "https://provider.test/feed",
    status_code: int = 200,
    retrieved_at: datetime = NOW,
) -> HttpResponse:
    body = content.encode("utf-8") if isinstance(content, str) else content
    return HttpResponse(
        url=url,
        status_code=status_code,
        content=body,
        headers={"content-type": "application/xml"},
        retrieved_at=retrieved_at,
    )


# --------------------------------------------------------------------------
# GDACS RSS fixtures
# --------------------------------------------------------------------------


def gdacs_rss(items: list[str]) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0" '
        'xmlns:gdacs="http://www.gdacs.org" '
        'xmlns:georss="http://www.georss.org/georss" '
        'xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#">'
        "<channel><title>GDACS</title>"
        + "".join(items)
        + "</channel></rss>"
    )


def gdacs_item(
    *,
    event_id: str = "12345",
    event_type: str = "FL",
    title: str = "Flood in Testland",
    description: str = "River levels above the warning threshold.",
    point: str | None = "12.97 77.59",
    from_date: str | None = rfc822_timestamp(GDACS_OCCURRED_AT),
    modified: str | None = rfc822_timestamp(GDACS_UPDATED_AT),
    alert_level: str = "Orange",
    severity_text: str = "Flood severity: 2.1",
    is_current: str = "true",
    link: str = "https://www.gdacs.org/report.aspx?eventid=12345",
) -> str:
    parts = [
        "<item>",
        f"<title>{title}</title>",
        f"<description>{description}</description>",
        f"<link>{link}</link>",
        "<guid>gdacs-fixture-guid</guid>",
        f"<gdacs:eventid>{event_id}</gdacs:eventid>",
        f"<gdacs:eventtype>{event_type}</gdacs:eventtype>",
        "<gdacs:eventname>Testland flood</gdacs:eventname>",
        "<gdacs:country>Testland</gdacs:country>",
        "<gdacs:iso3>TST</gdacs:iso3>",
        f"<gdacs:alertlevel>{alert_level}</gdacs:alertlevel>",
        "<gdacs:alertscore>2</gdacs:alertscore>",
        (
            f'<gdacs:severity unit="m" value="2.1">'
            f"{severity_text}</gdacs:severity>"
        ),
        "<gdacs:episodeid>7</gdacs:episodeid>",
        f"<gdacs:iscurrent>{is_current}</gdacs:iscurrent>",
    ]
    if point is not None:
        parts.append(f"<georss:point>{point}</georss:point>")
    if from_date is not None:
        parts.append(f"<gdacs:fromdate>{from_date}</gdacs:fromdate>")
    if modified is not None:
        parts.append(f"<gdacs:datemodified>{modified}</gdacs:datemodified>")
    parts.append("</item>")
    return "".join(parts)


# --------------------------------------------------------------------------
# NASA EONET fixtures
# --------------------------------------------------------------------------


def eonet_document(events: list[dict]) -> str:
    return json.dumps({"title": "EONET Events", "events": events})


def eonet_event(
    *,
    event_id: str = "EONET_1",
    title: str = "Test wildfire",
    category: str = "wildfires",
    category_title: str = "Wildfires",
    geometry: list[dict] | None = None,
    closed: str | None = None,
    sources: list[dict] | None = None,
) -> dict:
    if geometry is None:
        geometry = [
            {
                "magnitudeValue": 300.0,
                "magnitudeUnit": "acres",
                "date": iso_timestamp(EONET_OBSERVED_AT),
                "type": "Point",
                "coordinates": [77.59, 12.97],
            }
        ]
    return {
        "id": event_id,
        "title": title,
        "description": "Provider-described event.",
        "link": f"https://eonet.gsfc.nasa.gov/api/v3/events/{event_id}",
        "closed": closed,
        "categories": [{"id": category, "title": category_title}],
        "sources": sources
        if sources is not None
        else [
            {
                "id": "InciWeb",
                "url": "https://example.test/eonet-source",
            }
        ],
        "geometry": geometry,
    }


# --------------------------------------------------------------------------
# USGS GeoJSON fixtures
# --------------------------------------------------------------------------


def usgs_collection(features: list[dict]) -> str:
    return json.dumps(
        {
            "type": "FeatureCollection",
            "metadata": {"generated": 1790000000000, "status": 200},
            "features": features,
        }
    )


def usgs_feature(
    *,
    event_id: str = "us7000abcd",
    magnitude: float | None = 4.5,
    place: str | None = "10 km N of Testville",
    coordinates: list[float] | None = None,
    time_ms: int | None = None,
    updated_ms: int | None = None,
    status: str | None = "reviewed",
    alert: str | None = "yellow",
    event_type: str = "earthquake",
    url: str | None = "https://earthquake.usgs.gov/earthquakes/eventpage/us7000abcd",
    detail: str | None = "https://earthquake.usgs.gov/fdsnws/event/1/query?eventid=us7000abcd",
) -> dict:
    if coordinates is None:
        coordinates = [77.59, 12.97, 10.0]
    if time_ms is None:
        time_ms = int((NOW - timedelta(minutes=30)).timestamp() * 1000)
    if updated_ms is None:
        updated_ms = int((NOW - timedelta(minutes=5)).timestamp() * 1000)
    properties = {
        "mag": magnitude,
        "magType": "ml",
        "place": place,
        "time": time_ms,
        "updated": updated_ms,
        "status": status,
        "alert": alert,
        "type": event_type,
        "tsunami": 0,
        "sig": 312,
        "felt": 12,
        "cdi": 3.4,
        "mmi": 3.1,
        "nst": 42,
        "dmin": 0.4,
        "rms": 0.6,
        "gap": 80.0,
        "net": "us",
        "code": "7000abcd",
        "title": f"M {magnitude} - {place}" if magnitude is not None and place else None,
        "url": url,
        "detail": detail,
    }
    return {
        "type": "Feature",
        "id": event_id,
        "properties": properties,
        "geometry": (
            {"type": "Point", "coordinates": coordinates}
            if coordinates is not None
            else None
        ),
    }
