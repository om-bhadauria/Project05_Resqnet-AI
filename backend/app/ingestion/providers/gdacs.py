"""GDACS provider adapter.

Primary public endpoint: the official GDACS REST GeoJSON API documented under
https://www.gdacs.org/gdacsapi/swagger/index.html and referenced from
https://gdacs.org/feed_reference.aspx (``geteventlist/events4app``). Unlike the
legacy ``/xml/rss_24h.xml`` edge URL (which serves an HTML anti-bot challenge
without browser execution), this documented public API returns standard UTF-8
GeoJSON ``FeatureCollection`` responses to non-spoofing HTTP clients. Legacy
RSS 2.0 XML documents remain supported for explicit XML feeds and tests, while
HTTP 200 HTML interstitial pages fail honestly as ``unavailable``.

GDACS is operated by the European Commission Joint Research Centre (JRC) in
cooperation with the United Nations. Attribution and the JRC disclaimer are
recorded with every event.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import xml.etree.ElementTree as ET

from app.ingestion.adapter import ProviderAdapter
from app.ingestion.errors import ProviderFetchError, ProviderParseError
from app.ingestion.http import HttpResponse, _classify_status
from app.ingestion.models import (
    NormalizedEvent,
    ProviderBatch,
    ProviderMetadata,
    RejectedRecord,
)
from app.ingestion.parsing import (
    clean_attributes,
    clip_text,
    finite_float,
    finite_int,
    header_value,
    http_url,
    looks_like_html_document,
    parse_rfc822,
    point_geometry,
    valid_coordinates,
)
from app.sources.schemas import SourceErrorCategory


NS = {
    "gdacs": "http://www.gdacs.org",
    "georss": "http://www.georss.org/georss",
    "geo": "http://www.w3.org/2003/01/geo/wgs84_pos#",
}

# Documented GDACS event types. Unknown values are retained as ``other`` and
# the raw provider type is preserved in the provenance attributes.
HAZARD_BY_EVENT_TYPE = {
    "EQ": "earthquake",
    "TC": "cyclone",
    "FL": "flood",
    "VO": "volcanic_activity",
    "WF": "wildfire",
    "DR": "drought",
    "TS": "tsunami",
}

ATTRIBUTION = (
    "GDACS (European Commission JRC, in cooperation with the United Nations). "
    "JRC is not responsible for any damage or loss resulting from use."
)
DOCUMENTATION_URL = "https://gdacs.org/feed_reference.aspx"
FEED_URL = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/events4app"

_PARSE_DETAIL_PREFIX = "GDACS RSS document could not be parsed"
_PARSE_DETAIL_LIMIT = 200
_UNSAFE_REASON_CHAR = re.compile(r"[^A-Za-z0-9 ():,.-]")
_WHITESPACE_RUN = re.compile(r"\s+")


def _parse_failure_detail(exc: ET.ParseError) -> str:
    """Describe a document-level parse failure without echoing the document.

    Expat messages contain a reason and a line/column position. The character
    filter is defence in depth: should a future message include a
    provider-controlled encoding or entity name, markup, URLs, and separators
    outside the parser vocabulary are dropped before the detail is stored.
    """

    reason = _WHITESPACE_RUN.sub(
        " ", _UNSAFE_REASON_CHAR.sub(" ", str(exc))
    ).strip()
    if not reason:
        return _PARSE_DETAIL_PREFIX
    budget = _PARSE_DETAIL_LIMIT - len(_PARSE_DETAIL_PREFIX) - 2
    return f"{_PARSE_DETAIL_PREFIX}: {reason[:budget].rstrip()}"


def _text(item: ET.Element, path: str) -> str | None:
    value = item.findtext(path, namespaces=NS)
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _number_attr(item: ET.Element, path: str, name: str) -> str | None:
    element = item.find(path, NS)
    if element is None:
        return None
    value = element.attrib.get(name)
    return value.strip() if isinstance(value, str) and value.strip() else None


def _parse_point(item: ET.Element) -> tuple[float, float] | None:
    point = _text(item, "georss:point")
    if point:
        parts = point.replace(",", " ").split()
        if len(parts) == 2:
            pair = valid_coordinates(parts[0], parts[1])
            if pair is not None:
                return pair
    pair = valid_coordinates(
        _text(item, "geo:lat"),
        _text(item, "geo:long"),
    )
    return pair


def _external_id(item: ET.Element) -> str | None:
    event_id = _text(item, "gdacs:eventid")
    event_type = (_text(item, "gdacs:eventtype") or "").upper()
    if event_id:
        return f"{event_type}{event_id}" if event_type else event_id
    guid = _text(item, "guid")
    if guid:
        return guid
    return None


def _status(item: ET.Element) -> str | None:
    current = (_text(item, "gdacs:iscurrent") or "").lower()
    if current in {"true", "1", "yes"}:
        return "current"
    if current in {"false", "0", "no"}:
        return "not_current"
    return None


def _severity(item: ET.Element) -> tuple[str | None, str | None]:
    """Return the provider's own alert level, falling back to its severity text.

    GDACS ``alertlevel`` is the provider's published classification and is kept
    verbatim. It is not a RESQNET risk score. The free-text severity stays in
    the provenance attributes rather than being concatenated into this field.
    """

    alert = _text(item, "gdacs:alertlevel")
    severity_text = _text(item, "gdacs:severity")
    return clip_text(alert or severity_text, 120), alert


_HTML_DETAIL = "GDACS returned an HTML anti-bot or challenge page instead of RSS XML"


def _parse_gdacs_api_timestamp(value: object) -> datetime | None:
    """Parse ISO timestamps returned by the official GDACS REST API.

    Cross-verified against official GDACS/USGS events, the REST GeoJSON API
    serializes timestamps in UTC without a trailing ``Z`` suffix (matching the
    GMT timestamps published in GDACS RSS). Naive strings from this endpoint are
    therefore normalized to UTC explicitly rather than fabricated.
    """

    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _geojson_point(feature: dict) -> tuple[float | None, float | None, dict | None, bool]:
    geometry = feature.get("geometry")
    if geometry is None:
        return None, None, None, False
    if not isinstance(geometry, dict):
        return None, None, None, True
    if geometry.get("type") != "Point":
        return None, None, None, False
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None, None, None, True
    pair = valid_coordinates(coordinates[1], coordinates[0])
    if pair is None:
        return None, None, None, True
    lat, lon = pair
    return lat, lon, point_geometry(lat, lon), False


def _geojson_external_id(feature: dict, properties: dict) -> str | None:
    event_id_raw = properties.get("eventid")
    event_type = str(properties.get("eventtype") or "").strip().upper()
    if isinstance(event_id_raw, int) and not isinstance(event_id_raw, bool):
        event_id_text = str(event_id_raw)
    elif isinstance(event_id_raw, str) and event_id_raw.strip():
        event_id_text = event_id_raw.strip()
    else:
        event_id_text = ""
    if event_id_text:
        return f"{event_type}{event_id_text}" if event_type else event_id_text
    fallback = properties.get("guid") or feature.get("id")
    if isinstance(fallback, str) and fallback.strip():
        return fallback.strip()
    return None


class GdacsAdapter(ProviderAdapter):
    provider_id = "gdacs"
    feed_url = FEED_URL
    metadata = ProviderMetadata(
        provider_id="gdacs",
        name="GDACS",
        category="official_agency",
        documentation_url=DOCUMENTATION_URL,
        data_format="GeoJSON FeatureCollection / RSS 2.0 XML",
        geographic_coverage="Global",
        supported_hazards=(
            "earthquake",
            "tsunami",
            "cyclone",
            "flood",
            "volcanic_activity",
            "wildfire",
            "drought",
            "other",
        ),
        attribution=ATTRIBUTION,
        # No explicit dataset licence statement was found on the public feed
        # reference page; attribution/disclaimer are applied and the absence of
        # a licence URL is recorded rather than invented.
        license_url=None,
        expected_update_interval_minutes=6,
    )

    def __init__(self, *, max_records: int = 250, feed_url: str | None = None) -> None:
        self.max_records = max_records
        if feed_url:
            self.feed_url = feed_url

    def parse(self, response: HttpResponse) -> ProviderBatch:
        if not (200 <= response.status_code < 300):
            raise ProviderFetchError(
                _classify_status(response.status_code),
                f"provider returned HTTP {response.status_code}",
            )
        content = response.content.lstrip(b"\xef\xbb\xbf")
        if looks_like_html_document(content, response.headers):
            raise ProviderParseError(
                SourceErrorCategory.unavailable,
                _HTML_DETAIL,
            )
        media_type = (
            header_value(response.headers, "content-type")
            .split(";", 1)[0]
            .strip()
            .lower()
        )
        trimmed = content.lstrip()
        if (
            media_type in {"application/json", "application/geo+json"}
            or media_type.endswith("+json")
            or trimmed.startswith((b"{", b"["))
        ):
            return self._parse_geojson(content)
        return self._parse_rss(content)

    def _parse_geojson(self, content: bytes) -> ProviderBatch:
        try:
            document = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "GDACS GeoJSON document could not be parsed",
            ) from exc
        if (
            not isinstance(document, dict)
            or document.get("type") != "FeatureCollection"
            or not isinstance(document.get("features"), list)
        ):
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "GDACS GeoJSON document has no features array",
            )

        events: list[NormalizedEvent] = []
        rejections: list[RejectedRecord] = []
        seen: set[str] = set()

        for feature in document["features"][: self.max_records]:
            if not isinstance(feature, dict):
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="invalid_event",
                        detail="GDACS GeoJSON feature was not an object",
                    )
                )
                continue
            properties = feature.get("properties")
            if not isinstance(properties, dict):
                properties = {}
            external_id = _geojson_external_id(feature, properties)
            if external_id is None:
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="missing_identifier",
                        detail="GDACS GeoJSON feature has no event identifier",
                    )
                )
                continue
            if external_id in seen:
                rejections.append(
                    RejectedRecord(
                        external_event_id=external_id,
                        category="duplicate_in_payload",
                        detail="GDACS payload repeated an event identifier",
                    )
                )
                continue
            try:
                event = self._parse_geojson_feature(feature, properties, external_id)
            except (TypeError, ValueError, KeyError, AttributeError):
                rejections.append(
                    RejectedRecord(
                        external_event_id=external_id,
                        category="invalid_event",
                        detail="GDACS GeoJSON feature could not be normalized",
                    )
                )
                continue
            seen.add(external_id)
            events.append(event)

        return ProviderBatch.build(events, rejections)

    def _parse_geojson_feature(
        self,
        feature: dict,
        properties: dict,
        external_id: str,
    ) -> NormalizedEvent:
        event_type = str(properties.get("eventtype") or "").strip().upper()
        if not event_type:
            match = re.match(r"^([A-Za-z]+)", external_id)
            event_type = match.group(1).upper() if match else ""
        hazard = HAZARD_BY_EVENT_TYPE.get(event_type, "other")

        title = (
            clip_text(properties.get("name"), 300)
            or clip_text(properties.get("eventname"), 300)
            or f"{event_type or 'GDACS'} event {external_id}"
        )
        description = clip_text(properties.get("description"), 2000)
        country = clip_text(properties.get("country"), 200)
        event_name = clip_text(properties.get("eventname"), 200)
        location_label = country or event_name

        latitude, longitude, geometry, coords_rejected = _geojson_point(feature)

        occurrence_at = _parse_gdacs_api_timestamp(properties.get("fromdate"))
        occurs_to = _parse_gdacs_api_timestamp(properties.get("todate"))
        source_updated_at = _parse_gdacs_api_timestamp(properties.get("datemodified"))

        alert_level = clip_text(properties.get("alertlevel"), 120)
        severity_obj = properties.get("severitydata")
        if not isinstance(severity_obj, dict):
            severity_obj = {}
        severity_text = clip_text(severity_obj.get("severitytext"), 120)
        severity_value = finite_float(severity_obj.get("severity"))
        severity_unit = clip_text(severity_obj.get("severityunit"), 80)
        source_severity = alert_level or severity_text

        current_raw = str(properties.get("iscurrent") or "").strip().lower()
        status = (
            "current"
            if current_raw in {"true", "1", "yes"}
            else "not_current"
            if current_raw in {"false", "0", "no"}
            else None
        )

        urls_obj = properties.get("url")
        if not isinstance(urls_obj, dict):
            urls_obj = {}
        source_url = http_url(urls_obj.get("report"))
        raw_reference = source_url or external_id

        episode_raw = properties.get("episodeid")
        episode_id = (
            str(episode_raw)
            if isinstance(episode_raw, int) and not isinstance(episode_raw, bool)
            else clip_text(episode_raw, 80)
        )

        attributes = clean_attributes(
            {
                "provider_event_type": event_type or None,
                "episode_id": episode_id,
                "alert_level": alert_level,
                "alert_score": finite_int(properties.get("alertscore")),
                "episode_alert_level": clip_text(properties.get("episodealertlevel"), 80),
                "episode_alert_score": finite_int(
                    properties.get("episodealertscore")
                ),
                "severity_text": severity_text,
                "severity_value": severity_value,
                "severity_unit": severity_unit,
                "country": country,
                "iso3": clip_text(properties.get("iso3"), 16),
                "glide": clip_text(properties.get("glide"), 80),
                "provider_source": clip_text(properties.get("source"), 120),
                "is_current": (status == "current") if status is not None else None,
                "occurs_to": occurs_to.isoformat() if occurs_to else None,
                "coordinates_rejected": coords_rejected or None,
            }
        )

        return NormalizedEvent(
            external_event_id=external_id[:200],
            hazard=hazard,
            title=title,
            description=description,
            location_label=location_label,
            latitude=latitude,
            longitude=longitude,
            geometry=geometry,
            occurrence_at=occurrence_at,
            source_updated_at=source_updated_at,
            source_url=source_url,
            source_severity=source_severity,
            source_status=status,
            raw_reference=clip_text(raw_reference, 500),
            attributes=attributes,
        )

    def _parse_rss(self, content: bytes) -> ProviderBatch:
        try:
            root = ET.fromstring(content)
        except ET.ParseError as exc:
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                _parse_failure_detail(exc),
            ) from exc

        channel = root.find("channel")
        if channel is None:
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "GDACS RSS document has no channel",
            )

        items = channel.findall("item")[: self.max_records]
        events: list[NormalizedEvent] = []
        rejections: list[RejectedRecord] = []

        for item in items:
            try:
                event = self._parse_item(item)
            except (TypeError, ValueError, KeyError, AttributeError):
                rejections.append(
                    RejectedRecord(
                        external_event_id=_text(item, "guid"),
                        category="invalid_event",
                        detail="GDACS item could not be normalized",
                    )
                )
                continue
            if event is None:
                rejections.append(
                    RejectedRecord(
                        external_event_id=_text(item, "guid"),
                        category="missing_identifier",
                        detail="GDACS item has no event identifier",
                    )
                )
                continue
            events.append(event)

        return ProviderBatch.build(events, rejections)

    def _parse_item(self, item: ET.Element) -> NormalizedEvent | None:
        external_id = _external_id(item)
        if external_id is None:
            return None

        event_type = (_text(item, "gdacs:eventtype") or "").upper()
        if not event_type:
            match = re.match(r"^([A-Za-z]+)", external_id)
            event_type = match.group(1).upper() if match else ""
        hazard = HAZARD_BY_EVENT_TYPE.get(event_type, "other")

        title = (
            _text(item, "gdacs:title")
            or _text(item, "title")
            or f"{event_type or 'GDACS'} event {external_id}"
        )
        description = (
            _text(item, "gdacs:description")
            or _text(item, "description")
        )
        country = _text(item, "gdacs:country")
        event_name = _text(item, "gdacs:eventname")
        location_label = clip_text(country or event_name, 200)

        pair = _parse_point(item)
        latitude = pair[0] if pair else None
        longitude = pair[1] if pair else None
        geometry = point_geometry(latitude, longitude)

        occurrence_at = parse_rfc822(_text(item, "gdacs:fromdate"))
        occurs_to = parse_rfc822(_text(item, "gdacs:todate"))
        source_updated_at = parse_rfc822(_text(item, "gdacs:datemodified"))
        if source_updated_at is None:
            # Publication time is not an update time; keep it separate.
            published_at = parse_rfc822(_text(item, "pubDate"))
        else:
            published_at = None

        severity, alert_level = _severity(item)
        status = _status(item)
        source_url = http_url(_text(item, "link"))
        raw_reference = source_url or external_id

        severity_value = finite_float(_number_attr(item, "gdacs:severity", "value"))
        severity_unit = _number_attr(item, "gdacs:severity", "unit")
        population_value = finite_float(
            _number_attr(item, "gdacs:population", "value")
        )
        population_unit = _number_attr(item, "gdacs:population", "unit")

        attributes = clean_attributes(
            {
                "provider_event_type": event_type or None,
                "episode_id": _text(item, "gdacs:episodeid"),
                "alert_level": alert_level,
                "alert_score": finite_int(_text(item, "gdacs:alertscore")),
                "episode_alert_level": _text(item, "gdacs:episodealertlevel"),
                "episode_alert_score": finite_int(
                    _text(item, "gdacs:episodealertscore")
                ),
                "severity_text": _text(item, "gdacs:severity"),
                "severity_value": severity_value,
                "severity_unit": severity_unit,
                "country": country,
                "iso3": _text(item, "gdacs:iso3"),
                "bbox": _text(item, "gdacs:bbox"),
                "glide": _text(item, "gdacs:glide"),
                "calculation_type": _text(item, "gdacs:calculationtype"),
                "is_current": (status == "current") if status is not None else None,
                "occurs_to": occurs_to.isoformat() if occurs_to else None,
                "published_at": published_at.isoformat() if published_at else None,
                "population_value": population_value,
                "population_unit": population_unit,
                "coordinates_rejected": bool(_text(item, "georss:point")) and pair is None,
            }
        )

        return NormalizedEvent(
            external_event_id=external_id[:200],
            hazard=hazard,
            title=clip_text(title, 300) or f"GDACS event {external_id}",
            description=clip_text(description, 2000),
            location_label=location_label,
            latitude=latitude,
            longitude=longitude,
            geometry=geometry,
            occurrence_at=occurrence_at,
            source_updated_at=source_updated_at,
            source_url=source_url,
            source_severity=severity,
            source_status=status,
            raw_reference=clip_text(raw_reference, 500),
            attributes=attributes,
        )
