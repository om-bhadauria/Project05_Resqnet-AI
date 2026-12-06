"""USGS earthquake provider adapter.

Feed: https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson
documented at https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php.
The GeoJSON summary feeds are documented as updated every minute.

Magnitude is *not* converted into a RESQNET risk or disaster severity class.
It is retained as a provider attribute together with magnitude type, depth,
review status, significance, and the source PAGER alert when supplied. The
canonical ``source_severity`` is null unless USGS supplies a PAGER alert, in
which case the provider's own label is preserved.
"""

from __future__ import annotations

import json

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
    http_url,
    looks_like_html_document,
    parse_epoch_milliseconds,
    point_geometry,
    valid_coordinates,
)
from app.sources.schemas import SourceErrorCategory


ATTRIBUTION = (
    "USGS Earthquake Hazards Program. USGS-authored data are in the public "
    "domain; no attribution is required."
)
DOCUMENTATION_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php"
LICENSE_URL = (
    "https://www.usgs.gov/information-policies-and-instructions/"
    "copyrights-and-credits"
)
FEED_URL = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson"

PAGER_ALERTS = {"green", "yellow", "orange", "red"}


def _usgs_event_type(properties: dict) -> str:
    value = properties.get("type")
    if isinstance(value, str) and value.strip():
        text = value.strip().lower()
        if text == "earthquake":
            return "earthquake"
    return "other"


def _hazard(properties: dict) -> str:
    return "earthquake" if _usgs_event_type(properties) == "earthquake" else "other"


class UsgsAdapter(ProviderAdapter):
    provider_id = "usgs"
    feed_url = FEED_URL
    metadata = ProviderMetadata(
        provider_id="usgs",
        name="USGS Earthquake Hazards Program",
        category="official_agency",
        documentation_url=DOCUMENTATION_URL,
        data_format="GeoJSON FeatureCollection",
        geographic_coverage="Global",
        supported_hazards=("earthquake", "other"),
        attribution=ATTRIBUTION,
        license_url=LICENSE_URL,
        expected_update_interval_minutes=1,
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
                "USGS returned an HTML page instead of GeoJSON",
            )
        try:
            document = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "USGS response was not valid JSON",
            ) from exc
        if not isinstance(document, dict):
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "USGS response was not a GeoJSON object",
            )
        if document.get("type") != "FeatureCollection":
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "USGS response was not a FeatureCollection",
            )
        features = document.get("features")
        if not isinstance(features, list):
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "USGS response has no features array",
            )

        events: list[NormalizedEvent] = []
        rejections: list[RejectedRecord] = []
        seen: set[str] = set()

        for feature in features[: self.max_records]:
            if not isinstance(feature, dict):
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="invalid_event",
                        detail="USGS feature was not an object",
                    )
                )
                continue
            properties = feature.get("properties")
            if not isinstance(properties, dict):
                properties = {}
            external_id = self._external_id(feature, properties)
            if external_id is None:
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="missing_identifier",
                        detail="USGS feature has no event identifier",
                    )
                )
                continue
            if external_id in seen:
                rejections.append(
                    RejectedRecord(
                        external_event_id=external_id,
                        category="duplicate_in_payload",
                        detail="USGS payload repeated an event identifier",
                    )
                )
                continue
            try:
                event = self._parse_feature(feature, properties, external_id)
            except (TypeError, ValueError, KeyError, AttributeError):
                rejections.append(
                    RejectedRecord(
                        external_event_id=external_id,
                        category="invalid_event",
                        detail="USGS feature could not be normalized",
                    )
                )
                continue
            seen.add(external_id)
            events.append(event)

        return ProviderBatch.build(events, rejections)

    def _external_id(self, feature: dict, properties: dict) -> str | None:
        value = feature.get("id")
        if isinstance(value, str) and value.strip():
            return value.strip()
        network = properties.get("net")
        code = properties.get("code")
        if isinstance(network, str) and isinstance(code, str):
            combined = f"{network}{code}".strip()
            if combined:
                return combined
        return None

    def _parse_feature(
        self,
        feature: dict,
        properties: dict,
        external_id: str,
    ) -> NormalizedEvent:
        geometry = feature.get("geometry")
        latitude = longitude = depth_km = None
        point = None
        if isinstance(geometry, dict) and geometry.get("type") == "Point":
            coordinates = geometry.get("coordinates")
            if isinstance(coordinates, list) and len(coordinates) >= 2:
                pair = valid_coordinates(coordinates[1], coordinates[0])
                if pair is not None:
                    latitude, longitude = pair
                    point = point_geometry(latitude, longitude)
                    if len(coordinates) >= 3:
                        depth_km = finite_float(coordinates[2])

        magnitude = finite_float(properties.get("mag"))
        magnitude_type = clip_text(properties.get("magType"), 40)
        place = clip_text(properties.get("place"), 200)
        title = clip_text(properties.get("title"), 300) or (
            f"M {magnitude} - {place}" if magnitude is not None and place else None
        ) or f"USGS event {external_id}"

        occurrence_at = parse_epoch_milliseconds(properties.get("time"))
        source_updated_at = parse_epoch_milliseconds(properties.get("updated"))

        status = clip_text(properties.get("status"), 120)
        alert = clip_text(properties.get("alert"), 40)
        alert_label = alert.lower() if alert else None
        source_severity = (
            f"PAGER {alert_label}"
            if alert_label in PAGER_ALERTS
            else None
        )

        url = http_url(properties.get("url"))
        detail_url = http_url(properties.get("detail"))
        raw_reference = detail_url or url or external_id

        tsunami_value = properties.get("tsunami")
        if isinstance(tsunami_value, bool):
            tsunami = tsunami_value
        elif isinstance(tsunami_value, int):
            tsunami = bool(tsunami_value)
        else:
            tsunami = None

        attributes = clean_attributes(
            {
                "magnitude": magnitude,
                "magnitude_type": magnitude_type,
                "depth_km": depth_km,
                "place": place,
                "significance": finite_int(properties.get("sig")),
                "pager_alert": alert_label,
                "review_status": status,
                "usgs_event_type": clip_text(properties.get("type"), 80),
                "network": clip_text(properties.get("net"), 40),
                "code": clip_text(properties.get("code"), 80),
                "tsunami": tsunami,
                "felt": finite_int(properties.get("felt")),
                "cdi": finite_float(properties.get("cdi")),
                "mmi": finite_float(properties.get("mmi")),
                "nst": finite_int(properties.get("nst")),
                "dmin": finite_float(properties.get("dmin")),
                "rms": finite_float(properties.get("rms")),
                "gap": finite_float(properties.get("gap")),
                "detail_url": detail_url,
            }
        )

        return NormalizedEvent(
            external_event_id=external_id[:200],
            hazard=_hazard(properties),
            title=title,
            description=None,
            location_label=place,
            latitude=latitude,
            longitude=longitude,
            geometry=point,
            occurrence_at=occurrence_at,
            source_updated_at=source_updated_at,
            source_url=url,
            source_severity=source_severity,
            source_status=status,
            raw_reference=clip_text(raw_reference, 500),
            attributes=attributes,
        )
