"""Alaska Satellite Facility search adapter.

This is **catalog discovery only**. ASF public search needs no credential, but
ASF product download requires NASA Earthdata Login and is deliberately absent.
The adapter sends no Authorization header, stores no credential, and has no
download method.

ASF's documented Search API exposes ``maxResults`` but no page, offset, or
next-token keyword. The adapter therefore performs one bounded request: it
never loops, never guesses a page parameter, and reports a full result set as
``possibly_truncated`` rather than exhaustive.

ASF JSON field names are read defensively from both camelCase and snake_case
variants. A recorded live response fixture is still required before an
operator authorizes live discovery; the offline tests use synthetic fixtures
built from the documented shape.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import math
from typing import Mapping, Sequence
import httpx

from app.satellite.identity import finite_number, normalize_polarisation, normalize_product_type
from app.satellite.provider import (
    ProviderProduct,
    ProviderSearchResult,
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderTimeout,
    SatelliteProviderUnavailable,
    SatelliteRateLimited,
)


DEFAULT_ASF_BASE_URL = (
    "https://api.daac.asf.alaska.edu/services/search/param"
)
SUPPORTED_ASF_COLLECTIONS = ("sentinel-1-grd",)
MAX_ASF_WINDOW_DAYS = 120
_MAX_RESULT_LIMIT = 200

_GRANULE_KEYS = (
    "granuleName",
    "granule_name",
    "sceneName",
    "scene_name",
    "fileName",
    "file_name",
    "productName",
    "product_name",
)
_START_KEYS = ("startTime", "start_time", "acquisitionStart", "acquisition_start", "start")
_END_KEYS = ("stopTime", "stop_time", "acquisitionEnd", "acquisition_end", "end")
_PLATFORM_KEYS = ("platform", "platformName", "platform_name")
_PROCESSING_KEYS = (
    "processingLevel",
    "processing_level",
    "productType",
    "product_type",
)
_MODE_KEYS = (
    "beamModeType",
    "beamMode",
    "beam_mode",
    "instrumentMode",
    "instrument_mode",
    "sar:instrument_mode",
)
_POLARISATION_KEYS = ("polarization", "polarisation", "polarizations")
_ORBIT_DIRECTION_KEYS = ("flightDirection", "flight_direction", "orbitDirection")
_RELATIVE_ORBIT_KEYS = ("relativeOrbit", "relative_orbit")
_ABSOLUTE_ORBIT_KEYS = ("absoluteOrbit", "absolute_orbit")
_SIZE_KEYS = ("bytes", "fileSize", "file_size", "size")
_INSTRUMENT_KEYS = ("instrument", "instrumentName", "instrument_name")


@dataclass(frozen=True)
class AsfSearchFilters:
    """Optional provider filters supported by the documented ASF keywords."""

    platform: str | None = None
    processing_level: str | None = None
    beam_mode: str | None = None
    polarisation: tuple[str, ...] | None = None
    relative_orbit: int | None = None
    absolute_orbit: int | None = None
    flight_direction: str | None = None
    instrument: str | None = None

    def query_parameters(self) -> list[tuple[str, str]]:
        platform = _text(self.platform) or "Sentinel-1"
        processing_level = _text(self.processing_level) or "GRD"
        beam_mode = _text(self.beam_mode) or "IW"
        parameters: list[tuple[str, str]] = [
            ("dataset", "SENTINEL-1"),
            ("platform", platform),
            ("processingLevel", processing_level),
            ("beamMode", beam_mode),
        ]
        if self.polarisation:
            normalized = normalize_polarisation(list(self.polarisation))
            if normalized:
                parameters.append(("polarization", normalized))
        if self.relative_orbit is not None:
            parameters.append(("relativeOrbit", str(self.relative_orbit)))
        if self.absolute_orbit is not None:
            parameters.append(("absoluteOrbit", str(self.absolute_orbit)))
        direction = _text(self.flight_direction)
        if direction:
            parameters.append(("flightDirection", direction.upper()))
        instrument = _text(self.instrument)
        if instrument:
            parameters.append(("instrument", instrument))
        return parameters


class AsfCatalogProvider:
    """Read-only ASF Search API client for Sentinel-1 GRD discovery."""

    provider_id: str = "asf"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_ASF_BASE_URL,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("The ASF catalog URL is required.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("The ASF timeout must be positive.")
        self._base_url = base_url.strip()
        self._timeout_seconds = float(timeout_seconds)
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout_seconds,
            headers={"User-Agent": "RESQNET-AI-satellite-foundation/0.2"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def search(
        self,
        *,
        bbox: tuple[float, float, float, float],
        start: datetime,
        end: datetime,
        collections: tuple[str, ...],
        limit: int,
        filters: AsfSearchFilters | None = None,
        polarisation: tuple[str, ...] | None = None,
        orbit_direction: str | None = None,
        relative_orbit: int | None = None,
        absolute_orbit: int | None = None,
    ) -> ProviderSearchResult:
        _validate_search_inputs(bbox, start, end, collections, limit)

        # Merge explicit filter parameters with the filters dataclass
        effective_filters = filters or AsfSearchFilters()
        if polarisation is not None:
            effective_filters = replace(effective_filters, polarisation=polarisation)
        if orbit_direction is not None:
            effective_filters = replace(effective_filters, flight_direction=orbit_direction)
        if relative_orbit is not None:
            effective_filters = replace(effective_filters, relative_orbit=relative_orbit)
        if absolute_orbit is not None:
            effective_filters = replace(effective_filters, absolute_orbit=absolute_orbit)

        parameters = effective_filters.query_parameters()
        parameters.extend(
            [
                ("start", _asf_time(start)),
                ("end", _asf_time(end)),
                ("bbox", _bbox_parameter(bbox)),
                ("maxResults", str(limit)),
                ("output", "json"),
            ]
        )

        try:
            response = self._client.get(
                self._base_url,
                params=parameters,
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException:
            raise SatelliteProviderTimeout("ASF catalog search timed out.") from None
        except httpx.HTTPError:
            raise SatelliteProviderUnavailable("ASF catalog is unreachable.") from None

        if response.status_code in {401, 403}:
            raise SatelliteAuthenticationError("ASF catalog rejected the request.")
        if response.status_code == 429:
            raise SatelliteRateLimited(
                "ASF catalog rate limit reached.",
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if response.status_code >= 400:
            raise SatelliteProviderUnavailable(
                "ASF catalog returned an error.",
                status_code=response.status_code,
            )

        try:
            document = response.json()
        except ValueError:
            raise SatelliteMalformedResponse("ASF catalog returned unreadable data.") from None

        features = _extract_features(document)
        if features is None:
            raise SatelliteMalformedResponse(
                "ASF catalog returned an unexpected payload."
            )

        products: list[ProviderProduct] = []
        skipped = 0
        for feature in features:
            if len(products) >= limit:
                break
            product = _parse_asf_feature(feature)
            if product is None:
                skipped += 1
                continue
            products.append(product)

        returned_rows = len(features)
        # ASF has no documented continuation. A response that reaches the
        # requested bound may have more rows, so truncation is reported
        # conservatively rather than claiming the result is exhaustive.
        truncated = returned_rows >= limit or len(products) >= limit
        return ProviderSearchResult(
            products=tuple(products),
            skipped=skipped,
            truncated=truncated,
            completeness="possibly_truncated" if truncated else "complete",
            returned_rows=returned_rows,
        )


def _validate_search_inputs(
    bbox: tuple[float, float, float, float],
    start: datetime,
    end: datetime,
    collections: tuple[str, ...],
    limit: int,
) -> None:
    if not collections or any(
        collection not in SUPPORTED_ASF_COLLECTIONS for collection in collections
    ):
        raise ValueError("ASF discovery supports only sentinel-1-grd.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _MAX_RESULT_LIMIT:
        raise ValueError("ASF result limit must be between 1 and 200.")
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("ASF search start must include a timezone.")
    if end.tzinfo is None or end.utcoffset() is None:
        raise ValueError("ASF search end must include a timezone.")
    if start >= end:
        raise ValueError("ASF search start must precede end.")
    if end - start > timedelta(days=MAX_ASF_WINDOW_DAYS):
        raise ValueError("ASF search window must be 120 days or shorter.")
    west, south, east, north = bbox
    if not all(math.isfinite(value) for value in bbox):
        raise ValueError("ASF search bounds must be finite.")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("ASF search bounds are invalid.")


def _extract_features(document: object) -> list | None:
    if isinstance(document, dict):
        features = document.get("features")
        return features if isinstance(features, list) else None
    if isinstance(document, list):
        return document
    return None


def _parse_asf_feature(feature: object) -> ProviderProduct | None:
    if not isinstance(feature, dict):
        return None

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        # Some ASF JSON modes flatten properties into the record itself.
        properties = feature

    product_id = _first_text(properties, _GRANULE_KEYS) or _text(feature.get("id"))
    if product_id is None:
        return None

    start = _first_time(properties, _START_KEYS)
    end = _first_time(properties, _END_KEYS)
    if start is None or end is None or end < start:
        return None

    geometry = feature.get("geometry")
    if not isinstance(geometry, dict):
        geometry = properties.get("geometry")
    bbox = _parse_bbox(feature.get("bbox")) or _parse_bbox(properties.get("bbox"))
    if bbox is None:
        bbox = _bbox_from_geometry(geometry)
    if bbox is None:
        return None

    footprint = _footprint(geometry, bbox)
    platform = _normalized_platform(_first_text(properties, _PLATFORM_KEYS))
    processing_level = _first_text(properties, _PROCESSING_KEYS)
    product_type = normalize_product_type(processing_level) or "GRD"
    instrument_mode = _first_text(properties, _MODE_KEYS)
    polarisation = normalize_polarisation(
        _first_value(properties, _POLARISATION_KEYS)
    )
    orbit_direction = _first_text(properties, _ORBIT_DIRECTION_KEYS)
    if orbit_direction is not None:
        orbit_direction = orbit_direction.lower()
    relative_orbit = _first_int(properties, _RELATIVE_ORBIT_KEYS)
    absolute_orbit = _first_int(properties, _ABSOLUTE_ORBIT_KEYS)
    size_bytes = _first_int(properties, _SIZE_KEYS)
    instrument = _first_text(properties, _INSTRUMENT_KEYS)

    metadata: dict[str, str | int | float | bool | None] = {
        "asf_granule_name": product_id,
        "asf_processing_level": processing_level,
        "asf_beam_mode": instrument_mode,
        "asf_flight_direction": orbit_direction,
        "asf_relative_orbit": relative_orbit,
        "asf_absolute_orbit": absolute_orbit,
        "asf_polarisation": polarisation,
        # The download URL is deliberately not retained. It is not needed for
        # discovery and future signed links must stay in memory only.
        "asf_has_download_url": bool(_text(properties.get("downloadUrl"))),
    }
    metadata = {key: value for key, value in metadata.items() if value is not None}

    return ProviderProduct(
        provider_product_id=product_id,
        collection="sentinel-1-grd",
        mission="sentinel-1",
        product_type=product_type,
        platform=platform,
        instrument=instrument,
        acquired_at=start,
        bbox=bbox,
        footprint=footprint,
        polarisation=polarisation,
        orbit_direction=orbit_direction,
        relative_orbit=relative_orbit,
        size_bytes=size_bytes,
        online=None,
        cloud_cover_percent=None,
        metadata=metadata,
        acquisition_start=start,
        acquisition_end=end,
        absolute_orbit=absolute_orbit,
        instrument_mode=instrument_mode,
        processing_level=processing_level,
    )


def _first_text(properties: Mapping, keys: Sequence[str]) -> str | None:
    for key in keys:
        value = _text(properties.get(key))
        if value is not None:
            return value
    return None


def _first_value(properties: Mapping, keys: Sequence[str]) -> object:
    for key in keys:
        value = properties.get(key)
        if value is not None:
            return value
    return None


def _first_int(properties: Mapping, keys: Sequence[str]) -> int | None:
    for key in keys:
        value = _int(properties.get(key))
        if value is not None:
            return value
    return None


def _first_time(properties: Mapping, keys: Sequence[str]) -> datetime | None:
    for key in keys:
        value = _time(properties.get(key))
        if value is not None:
            return value
    return None


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        # ASF documents UTC timestamps, but a missing offset is still unsafe to
        # interpret. Skip the record instead of assuming a timezone.
        return None
    return parsed.astimezone(timezone.utc)


def _normalized_platform(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip().lower().replace("_", "-").replace(" ", "-")


def _parse_bbox(value: object) -> tuple[float, float, float, float] | None:
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) == 4:
        raw = value
    elif len(value) == 6:
        raw = (value[0], value[1], value[3], value[4])
    else:
        return None
    numbers: list[float] = []
    for item in raw:
        number = finite_number(item)
        if number is None:
            return None
        numbers.append(number)
    west, south, east, north = numbers
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return None
    return west, south, east, north


def _bbox_from_geometry(
    geometry: object,
) -> tuple[float, float, float, float] | None:
    if not isinstance(geometry, dict):
        return None
    if geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        return None
    coordinates = geometry.get("coordinates")
    if not isinstance(coordinates, (list, tuple)):
        return None

    positions: list[tuple[float, float]] = []
    for position in _iter_positions(coordinates):
        longitude = finite_number(position[0]) if len(position) >= 2 else None
        latitude = finite_number(position[1]) if len(position) >= 2 else None
        if longitude is None or latitude is None:
            return None
        positions.append((longitude, latitude))
    if not positions:
        return None

    west = min(item[0] for item in positions)
    east = max(item[0] for item in positions)
    south = min(item[1] for item in positions)
    north = max(item[1] for item in positions)
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return None
    return west, south, east, north


def _iter_positions(value: object):
    if not isinstance(value, (list, tuple)):
        return
    if (
        len(value) >= 2
        and isinstance(value[0], (int, float))
        and isinstance(value[1], (int, float))
        and not isinstance(value[0], bool)
        and not isinstance(value[1], bool)
    ):
        yield value
        return
    for item in value:
        yield from _iter_positions(item)


def _footprint(geometry: object, bbox: tuple[float, float, float, float]) -> dict:
    if isinstance(geometry, dict) and geometry.get("type") in {
        "Polygon",
        "MultiPolygon",
    }:
        return geometry
    west, south, east, north = bbox
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [west, south],
                [east, south],
                [east, north],
                [west, north],
                [west, south],
            ]
        ],
    }


def _bbox_parameter(bbox: tuple[float, float, float, float]) -> str:
    west, south, east, north = bbox
    return f"{west},{south},{east},{north}"


def _asf_time(value: datetime) -> str:
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _parse_retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        seconds = int(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None
