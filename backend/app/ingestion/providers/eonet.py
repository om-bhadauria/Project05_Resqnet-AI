"""NASA EONET provider adapter.

API: https://eonet.gsfc.nasa.gov/api/v3/events (documented at
https://eonet.gsfc.nasa.gov/docs/v3). Phase 1B requests open events with an
explicit limit. The API documentation does not state an update frequency,
quota, or licence, so none is invented here; source links and attribution are
preserved per record.

EONET events may carry a track of geometry records. The newest valid geometry
is used as the canonical location and provider update time. The earliest valid
geometry date is used as the occurrence time. When no geometry is valid the
event is still retained with unknown coordinates rather than a guessed point.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math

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
    http_url,
    looks_like_html_document,
    parse_iso8601,
    valid_coordinates,
)
from app.sources.schemas import SourceErrorCategory


HAZARD_BY_CATEGORY = {
    "drought": "drought",
    "dustHaze": "other",
    "earthquakes": "earthquake",
    "floods": "flood",
    "landslides": "landslide",
    "manmade": "other",
    "seaLakeIce": "other",
    "severeStorms": "severe_storm",
    "snow": "extreme_weather",
    "tempExtremes": "extreme_weather",
    "volcanoes": "volcanic_activity",
    "waterColor": "other",
    "wildfires": "wildfire",
}

ATTRIBUTION = (
    "NASA Earth Observatory Natural Event Tracker (EONET); "
    "individual event sources are retained per record."
)
DOCUMENTATION_URL = "https://eonet.gsfc.nasa.gov/docs/v3"
FEED_URL = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=200"


def _clean_geometry(
    geometry: object,
) -> dict[str, object] | None:
    if not isinstance(geometry, dict):
        return None
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geometry_type not in {"Point", "LineString", "Polygon"}:
        return None
    if not isinstance(coordinates, list) or not coordinates:
        return None

    def numeric(node: object) -> bool:
        if isinstance(node, list):
            return bool(node) and all(numeric(child) for child in node)
        return (
            isinstance(node, (int, float))
            and not isinstance(node, bool)
            and math.isfinite(float(node))
        )

    def valid_position(node: object) -> bool:
        return (
            isinstance(node, list)
            and len(node) >= 2
            and valid_coordinates(node[1], node[0]) is not None
        )

    if not numeric(coordinates):
        return None

    if geometry_type == "Point":
        if not valid_position(coordinates):
            return None
        # GeoJSON positions are [longitude, latitude]; preserve that order.
        return {
            "type": "Point",
            "coordinates": [float(coordinates[0]), float(coordinates[1])],
        }
    if geometry_type == "LineString":
        if not all(valid_position(position) for position in coordinates):
            return None
        return {"type": geometry_type, "coordinates": coordinates}
    # Polygon: every position of every ring must be a valid WGS84 pair.
    if not all(
        isinstance(ring, list) and all(valid_position(position) for position in ring)
        for ring in coordinates
    ):
        return None
    return {"type": geometry_type, "coordinates": coordinates}


def _point_pair(
    geometry: dict[str, object] | None,
) -> tuple[float, float] | None:
    if geometry is None or geometry.get("type") != "Point":
        return None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    return valid_coordinates(coordinates[1], coordinates[0])


class EonetAdapter(ProviderAdapter):
    provider_id = "eonet"
    feed_url = FEED_URL
    metadata = ProviderMetadata(
        provider_id="eonet",
        name="NASA EONET",
        category="official_agency",
        documentation_url=DOCUMENTATION_URL,
        data_format="JSON (EONET v3)",
        geographic_coverage="Global",
        supported_hazards=(
            "drought",
            "earthquake",
            "flood",
            "landslide",
            "severe_storm",
            "extreme_weather",
            "volcanic_activity",
            "wildfire",
            "other",
        ),
        attribution=ATTRIBUTION,
        # The public API documentation states no dataset licence or update
        # cadence. Both remain explicit nulls instead of invented guarantees.
        license_url=None,
        expected_update_interval_minutes=None,
    )

    def __init__(self, *, max_records: int = 200, feed_url: str | None = None) -> None:
        self.max_records = max_records
        # A configurable limit keeps the request bounded without claiming a
        # documented maximum. The public API accepted limit=200 during the
        # Phase 1B connectivity check.
        self.feed_url = feed_url or (
            f"https://eonet.gsfc.nasa.gov/api/v3/events"
            f"?status=open&limit={max_records}"
        )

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
                "EONET returned an HTML page instead of JSON",
            )
        try:
            document = json.loads(content.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "EONET response was not valid JSON",
            ) from exc
        if not isinstance(document, dict) or not isinstance(
            document.get("events"), list
        ):
            raise ProviderParseError(
                SourceErrorCategory.invalid_response,
                "EONET response has no events array",
            )

        events: list[NormalizedEvent] = []
        rejections: list[RejectedRecord] = []
        seen: set[str] = set()

        for raw in document["events"][: self.max_records]:
            if not isinstance(raw, dict):
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="invalid_event",
                        detail="EONET event entry was not an object",
                    )
                )
                continue
            event_id = raw.get("id")
            if not isinstance(event_id, str) or not event_id.strip():
                rejections.append(
                    RejectedRecord(
                        external_event_id=None,
                        category="missing_identifier",
                        detail="EONET event has no identifier",
                    )
                )
                continue
            event_id = event_id.strip()
            if event_id in seen:
                rejections.append(
                    RejectedRecord(
                        external_event_id=event_id,
                        category="duplicate_in_payload",
                        detail="EONET payload repeated an event identifier",
                    )
                )
                continue

            try:
                event = self._parse_event(raw, event_id)
            except (TypeError, ValueError, KeyError, AttributeError):
                rejections.append(
                    RejectedRecord(
                        external_event_id=event_id,
                        category="invalid_event",
                        detail="EONET event could not be normalized",
                    )
                )
                continue
            seen.add(event_id)
            events.append(event)

        return ProviderBatch.build(events, rejections)

    def _parse_event(
        self,
        raw: dict,
        event_id: str,
    ) -> NormalizedEvent:
        categories = raw.get("categories")
        if not isinstance(categories, list):
            categories = []
        category_ids = [
            str(category.get("id"))
            for category in categories
            if isinstance(category, dict) and category.get("id")
        ]
        category_titles = [
            str(category.get("title"))
            for category in categories
            if isinstance(category, dict) and category.get("title")
        ]
        primary_category = category_ids[0] if category_ids else ""
        hazard = HAZARD_BY_CATEGORY.get(primary_category, "other")

        geometries = raw.get("geometry")
        if not isinstance(geometries, list):
            geometries = []

        candidates: list[tuple[datetime | None, int, dict[str, object]]] = []
        for index, geometry in enumerate(geometries):
            cleaned = _clean_geometry(geometry)
            if cleaned is None:
                continue
            date = parse_iso8601(geometry.get("date")) if isinstance(geometry, dict) else None
            candidates.append((date, index, cleaned))

        chosen_index: int | None = None
        chosen: dict[str, object] | None = None
        chosen_date: datetime | None = None
        if candidates:
            selected = max(
                candidates,
                key=lambda item: (
                    item[0] or datetime.min.replace(tzinfo=timezone.utc),
                    item[1],
                ),
            )
            chosen_date, chosen_index, chosen = selected
        dated = [item[0] for item in candidates if item[0] is not None]
        first_date = min(dated) if dated else None

        pair = _point_pair(chosen)
        latitude = pair[0] if pair else None
        longitude = pair[1] if pair else None

        closed_at = parse_iso8601(raw.get("closed"))
        source_updated_at = chosen_date
        if closed_at is not None and (
            source_updated_at is None or closed_at > source_updated_at
        ):
            source_updated_at = closed_at

        sources = raw.get("sources")
        if not isinstance(sources, list):
            sources = []
        valid_sources = [
            source
            for source in sources
            if isinstance(source, dict)
        ]
        primary_source = valid_sources[0] if valid_sources else None
        source_url = http_url(primary_source.get("url")) if primary_source else None
        source_url = source_url or http_url(raw.get("link"))
        raw_reference = http_url(raw.get("link")) or event_id

        title = clip_text(raw.get("title"), 300) or f"EONET event {event_id}"
        description = clip_text(raw.get("description"), 2000)
        # EONET v3 exposes ``closed`` rather than a status field of its own.
        # Preserve an explicit status if a future response adds one; otherwise
        # derive the provider's documented open/closed state from that date.
        supplied_status = clip_text(raw.get("status"), 120)
        status = supplied_status or ("closed" if closed_at is not None else "open")

        chosen_magnitude = None
        chosen_unit = None
        if chosen_index is not None:
            chosen_raw = geometries[chosen_index]
            if isinstance(chosen_raw, dict):
                chosen_magnitude = finite_float(chosen_raw.get("magnitudeValue"))
                chosen_unit = clip_text(chosen_raw.get("magnitudeUnit"), 120)

        attributes = clean_attributes(
            {
                "category_id": primary_category or None,
                "category_title": category_titles[0] if category_titles else None,
                "category_ids": ",".join(category_ids) or None,
                "closed_at": closed_at.isoformat() if closed_at else None,
                "geometry_count": len(geometries),
                "valid_geometry_count": len(candidates),
                "geometry_rejected": bool(geometries) and not candidates,
                "first_geometry_date": first_date.isoformat() if first_date else None,
                "latest_geometry_date": chosen_date.isoformat() if chosen_date else None,
                "magnitude_value": chosen_magnitude,
                "magnitude_unit": chosen_unit,
                "primary_source_id": (
                    clip_text(primary_source.get("id"), 120)
                    if primary_source
                    else None
                ),
                "source_count": len(valid_sources),
                "eonet_link": http_url(raw.get("link")),
            }
        )

        return NormalizedEvent(
            external_event_id=event_id[:200],
            hazard=hazard,
            title=title,
            description=description,
            # EONET supplies no place label; the category is not a location.
            location_label=None,
            latitude=latitude,
            longitude=longitude,
            geometry=chosen,
            occurrence_at=first_date,
            source_updated_at=source_updated_at,
            source_url=source_url,
            source_severity=None,
            source_status=status,
            raw_reference=clip_text(raw_reference, 500),
            attributes=attributes,
        )
