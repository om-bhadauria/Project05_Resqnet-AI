"""Microsoft Planetary Computer STAC discovery adapter (Phase 2B.2C).

This adapter is **catalog discovery and asset metadata only**. It performs a
bounded STAC item search against the public MPC endpoint, normalizes only fields
that are genuinely present, and records asset metadata in memory.

It does not sign asset URLs, issue or cache SAS tokens, open an asset, or
download imagery. No credential is sent. A public STAC search never proves that
an asset is anonymously accessible: MPC assets can require a short-lived SAS
signature or an account entitlement.

Pagination uses the STAC ``next`` link. A link is followed only when it stays on
the configured HTTPS origin, the number of pages is bounded, and a repeated
next token terminates the walk. A response that still advertises a next page
when the caller's limit or the page bound is reached is reported as
``possibly_truncated`` rather than complete.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import math
import re
from typing import Mapping, Sequence
from urllib.parse import urlparse

import httpx

from app.satellite.assets import NormalizedAsset, normalize_asset
from app.satellite.identity import (
    finite_number,
    normalize_platform,
    normalize_polarisation,
    normalize_product_type,
)
from app.satellite.provider import (
    ProviderAsset,
    ProviderProduct,
    ProviderSearchResult,
    SatelliteAuthenticationError,
    SatelliteMalformedResponse,
    SatelliteProviderTimeout,
    SatelliteProviderUnavailable,
    SatelliteRateLimited,
)


DEFAULT_MPC_STAC_URL = "https://planetarycomputer.microsoft.com/api/stac/v1"
SUPPORTED_MPC_COLLECTIONS = ("sentinel-1-grd",)
MAX_MPC_WINDOW_DAYS = 120
MAX_MPC_PAGES = 5
_MAX_RESULT_LIMIT = 200

# Sentinel-1 product identifiers encode the acquisition start and stop. They
# are used only to recover those two timestamps; the item ID itself is never an
# identity key and the STAC ``datetime`` midpoint is never used as a start.
_SENTINEL1_ID_INTERVAL = re.compile(r"(\d{8}T\d{6})_(\d{8}T\d{6})")

_START_KEYS = ("start_datetime", "acquisition_start", "s1:start_datetime")
_END_KEYS = ("end_datetime", "acquisition_end", "s1:end_datetime")
_PRODUCT_TYPE_KEYS = ("sar:product_type", "product:type", "product_type")
_PROCESSING_LEVEL_KEYS = ("processing:level", "processing_level", "s1:processing_level")
_POLARISATION_KEYS = ("sar:polarizations", "polarizations")
_MODE_KEYS = ("sar:instrument_mode", "instrument_mode")
_ORBIT_STATE_KEYS = ("sat:orbit_state", "orbit_state")
_RELATIVE_ORBIT_KEYS = ("sat:relative_orbit", "relative_orbit")
_ABSOLUTE_ORBIT_KEYS = ("sat:absolute_orbit", "absolute_orbit")


@dataclass(frozen=True)
class MpcSearchFilters:
    """Optional filters that map onto the documented STAC Query extension.

    Empty values are omitted. Polarisation is sent as a ``contains`` query
    against the array property ``sar:polarizations``; if a deployment does not
    advertise that extension, the caller should omit the filter rather than
    invent a provider-specific parameter.
    """

    platform: str | None = None
    instrument_mode: str | None = None
    orbit_direction: str | None = None
    polarisation: tuple[str, ...] | None = None
    relative_orbit: int | None = None
    absolute_orbit: int | None = None

    def query_payload(self) -> dict:
        query: dict[str, dict[str, object]] = {}
        platform = normalize_platform(self.platform)
        if platform:
            query["platform"] = {"eq": platform}
        mode = _text(self.instrument_mode)
        if mode:
            query["sar:instrument_mode"] = {"eq": mode.upper()}
        direction = _text(self.orbit_direction)
        if direction:
            query["sat:orbit_state"] = {"eq": direction.lower()}
        if self.polarisation:
            ordered = normalize_polarisation(list(self.polarisation))
            if ordered:
                query["sar:polarizations"] = {
                    "contains": ordered.split(",")
                }
        if self.relative_orbit is not None:
            query["sat:relative_orbit"] = {"eq": self.relative_orbit}
        if self.absolute_orbit is not None:
            query["sat:absolute_orbit"] = {"eq": self.absolute_orbit}
        return {"query": query} if query else {}


class PlanetaryComputerCatalogProvider:
    """Read-only MPC STAC client for Sentinel-1 GRD discovery."""

    provider_id: str = "mpc"

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_MPC_STAC_URL,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("The MPC STAC URL is required.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("The MPC timeout must be positive.")
        parsed = urlparse(base_url.strip())
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("The MPC STAC URL must be an https origin.")
        self._base_url = base_url.strip().rstrip("/")
        self._search_url = f"{self._base_url}/search"
        self._timeout_seconds = float(timeout_seconds)
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout_seconds,
            headers={"User-Agent": "RESQNET-AI-satellite-foundation/0.3"},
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
        filters: MpcSearchFilters | None = None,
    ) -> ProviderSearchResult:
        _validate_search_inputs(bbox, start, end, collections, limit)

        base_payload: dict[str, object] = {
            "collections": list(collections),
            "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
            "datetime": f"{_utc_stac_time(start)}/{_utc_stac_time(end)}",
            "limit": limit,
        }
        base_payload.update((filters or MpcSearchFilters()).query_payload())

        products: list[ProviderProduct] = []
        skipped = 0
        returned_rows = 0
        pages = 0
        truncated = False
        seen_tokens: set[str] = set()

        method = "POST"
        url = self._search_url
        payload: dict[str, object] | None = base_payload

        while True:
            if pages >= MAX_MPC_PAGES:
                truncated = True
                break

            document = self._request(method, url, payload)
            features = _extract_features(document)
            if features is None:
                raise SatelliteMalformedResponse(
                    "MPC STAC returned an unexpected search payload."
                )
            pages += 1
            returned_rows += len(features)

            overflow_products = 0
            for feature in features:
                product = _parse_item(feature)
                if product is None:
                    skipped += 1
                    continue
                if len(products) >= limit:
                    overflow_products += 1
                    continue
                products.append(product)

            next_request = _next_request(document, self._search_url, base_payload)
            if len(products) >= limit:
                # Either this page held more usable rows than the remaining
                # budget, or the provider advertises another page.
                truncated = overflow_products > 0 or next_request is not None
                break
            if next_request is None:
                # An unsafe, malformed, or repeated next link also lands here.
                # If the document advertised a continuation that could not be
                # used safely, the result must not be reported as complete.
                truncated = _has_next_link(document)
                break

            token, next_method, next_url, next_payload = next_request
            if token in seen_tokens:
                # A repeated continuation token would loop forever. Stop and
                # tell the caller the result is not exhaustive.
                truncated = True
                break
            seen_tokens.add(token)
            method, url, payload = next_method, next_url, next_payload

        return ProviderSearchResult(
            products=tuple(products),
            skipped=skipped,
            truncated=truncated,
            completeness="possibly_truncated" if truncated else "complete",
            returned_rows=returned_rows,
        )

    def _request(
        self,
        method: str,
        url: str,
        payload: Mapping[str, object] | None,
    ) -> dict:
        try:
            if method == "POST":
                response = self._client.post(
                    url,
                    json=dict(payload or {}),
                    timeout=self._timeout_seconds,
                )
            else:
                response = self._client.get(
                    url,
                    timeout=self._timeout_seconds,
                )
        except httpx.TimeoutException:
            raise SatelliteProviderTimeout("MPC STAC search timed out.") from None
        except httpx.HTTPError:
            raise SatelliteProviderUnavailable("MPC STAC is unreachable.") from None

        if response.status_code in {401, 403}:
            raise SatelliteAuthenticationError("MPC STAC rejected the request.")
        if response.status_code == 429:
            raise SatelliteRateLimited(
                "MPC STAC rate limit reached.",
                retry_after_seconds=_parse_retry_after(
                    response.headers.get("Retry-After")
                ),
            )
        if response.status_code >= 400:
            raise SatelliteProviderUnavailable(
                "MPC STAC returned an error.",
                status_code=response.status_code,
            )
        try:
            document = response.json()
        except ValueError:
            raise SatelliteMalformedResponse("MPC STAC returned unreadable data.") from None
        if not isinstance(document, dict):
            raise SatelliteMalformedResponse("MPC STAC returned an unexpected payload.")
        return document


def normalize_assets(item: Mapping) -> tuple[NormalizedAsset, ...]:
    """Return normalized asset metadata for one STAC item.

    The original href stays in the returned objects only. It is never placed in
    ``ProviderProduct.metadata`` or any API response.
    """

    assets = item.get("assets")
    if not isinstance(assets, Mapping):
        return ()
    normalized: list[NormalizedAsset] = []
    for key, document in assets.items():
        asset = normalize_asset(
            key,
            document,
            provider_metadata={"source": "mpc_stac"},
        )
        if asset is not None:
            normalized.append(asset)
    return tuple(normalized)


def _extract_features(document: Mapping) -> list | None:
    features = document.get("features")
    return features if isinstance(features, list) else None


def _validate_search_inputs(
    bbox: tuple[float, float, float, float],
    start: datetime,
    end: datetime,
    collections: tuple[str, ...],
    limit: int,
) -> None:
    if not collections or any(
        collection not in SUPPORTED_MPC_COLLECTIONS for collection in collections
    ):
        raise ValueError("MPC discovery supports only sentinel-1-grd.")
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= _MAX_RESULT_LIMIT
    ):
        raise ValueError("MPC result limit must be between 1 and 200.")
    if start.tzinfo is None or start.utcoffset() is None:
        raise ValueError("MPC search start must include a timezone.")
    if end.tzinfo is None or end.utcoffset() is None:
        raise ValueError("MPC search end must include a timezone.")
    if start >= end:
        raise ValueError("MPC search start must precede end.")
    if end - start > timedelta(days=MAX_MPC_WINDOW_DAYS):
        raise ValueError("MPC search window must be 120 days or shorter.")
    west, south, east, north = bbox
    if not all(math.isfinite(value) for value in bbox):
        raise ValueError("MPC search bounds must be finite.")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("MPC search bounds are invalid.")


def _has_next_link(document: Mapping) -> bool:
    links = document.get("links")
    if not isinstance(links, list):
        return False
    return any(
        isinstance(link, dict) and link.get("rel") == "next" for link in links
    )


def _next_request(
    document: Mapping,
    search_url: str,
    base_payload: Mapping[str, object],
) -> tuple[str, str, str, dict[str, object] | None] | None:
    """Return ``(token, method, url, payload)`` for a safe next page.

    ``None`` means no continuation. A next link on a different origin, a
    non-HTTPS link, or a link carrying userinfo is ignored entirely rather than
    followed; ignoring it can only shorten the walk, and the caller reports
    truncation when a limit was reached.
    """

    links = document.get("links")
    if not isinstance(links, list):
        return None
    for link in links:
        if not isinstance(link, dict) or link.get("rel") != "next":
            continue

        body = link.get("body")
        if isinstance(body, dict) and body:
            merged = {**base_payload, **body}
            token = _stable_token(merged)
            return token, "POST", search_url, merged

        href = link.get("href")
        if not isinstance(href, str) or not href.strip():
            return None
        if not _same_origin(href, search_url):
            return None
        declared_method = str(link.get("method") or "GET").upper()
        if declared_method == "POST":
            token = _stable_token({"href": href, "payload": base_payload})
            return token, "POST", href, dict(base_payload)
        token = href.strip()
        return token, "GET", href.strip(), None
    return None


def _stable_token(value: object) -> str:
    return json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))


def _same_origin(href: str, reference: str) -> bool:
    try:
        candidate = urlparse(href)
        base = urlparse(reference)
        candidate_port = _effective_port(candidate)
        base_port = _effective_port(base)
    except ValueError:
        return False
    if candidate.scheme != "https" or base.scheme != "https":
        return False
    if candidate.username or candidate.password:
        return False
    if not candidate.hostname or not base.hostname:
        return False
    if candidate.hostname.lower() != base.hostname.lower():
        return False
    return candidate_port == base_port


def _effective_port(parsed) -> int:
    if parsed.port is not None:
        return parsed.port
    return 443 if parsed.scheme == "https" else 80


def _parse_item(feature: object) -> ProviderProduct | None:
    if not isinstance(feature, dict):
        return None
    item_id = _text(feature.get("id"))
    if item_id is None:
        return None

    collection = _text(feature.get("collection")) or "sentinel-1-grd"
    if collection not in SUPPORTED_MPC_COLLECTIONS:
        return None

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        properties = {}

    explicit_start = _first_time(properties, _START_KEYS) or _time(
        feature.get("start_datetime")
    )
    explicit_end = _first_time(properties, _END_KEYS) or _time(
        feature.get("end_datetime")
    )
    id_start, id_end = _interval_from_id(item_id)
    start = explicit_start or id_start
    end = explicit_end or id_end
    if start is not None and end is not None and end < start:
        return None

    midpoint = _time(properties.get("datetime"))
    acquired_at = start or end or midpoint
    if acquired_at is None:
        # Without any timestamp the record cannot be placed in a window.
        return None

    geometry = feature.get("geometry")
    if not isinstance(geometry, dict):
        geometry = properties.get("geometry")
    bbox = _parse_bbox(feature.get("bbox")) or _parse_bbox(properties.get("bbox"))
    if bbox is None:
        bbox = _bbox_from_geometry(geometry)
    if bbox is None:
        return None

    platform = normalize_platform(_text(properties.get("platform")))
    product_type = (
        normalize_product_type(_first_text(properties, _PRODUCT_TYPE_KEYS)) or "GRD"
    )
    processing_level = _first_text(properties, _PROCESSING_LEVEL_KEYS)
    instrument_mode = _first_text(properties, _MODE_KEYS)
    polarisation = normalize_polarisation(
        _first_value(properties, _POLARISATION_KEYS)
    )
    orbit_direction = _first_text(properties, _ORBIT_STATE_KEYS)
    if orbit_direction is not None:
        orbit_direction = orbit_direction.lower()
    relative_orbit = _first_int(properties, _RELATIVE_ORBIT_KEYS)
    absolute_orbit = _first_int(properties, _ABSOLUTE_ORBIT_KEYS)
    instrument = _text(properties.get("instrument"))
    size_bytes = _int(properties.get("file:size"))
    cloud_cover = None

    assets = normalize_assets(feature)
    provider_assets: tuple[ProviderAsset, ...] = tuple(
        asset.to_provider_asset() for asset in assets
    )

    metadata: dict[str, str | int | float | bool | None] = {
        "mpc_item_id": item_id,
        "mpc_collection": collection,
        "mpc_created": _text(properties.get("created")),
        "mpc_updated": _text(properties.get("updated")),
        "mpc_platform": platform,
        "mpc_sar_frequency_band": _text(properties.get("sar:frequency_band")),
        "mpc_processing_level": processing_level,
        "mpc_processing_baseline": _text(properties.get("s1:processing_baseline")),
        "mpc_datatake_id": _text(properties.get("s1:datatake_id")),
        "mpc_product_unique_id": _text(properties.get("s1:product_unique_id")),
        "mpc_orbit_state": orbit_direction,
        "mpc_relative_orbit": relative_orbit,
        "mpc_absolute_orbit": absolute_orbit,
        "mpc_instrument_mode": instrument_mode,
        "mpc_polarizations": polarisation,
        "mpc_product_type": product_type,
        "mpc_asset_count": len(provider_assets),
    }
    metadata = {key: value for key, value in metadata.items() if value is not None}

    return ProviderProduct(
        provider_product_id=item_id,
        collection=collection,
        mission="sentinel-1",
        product_type=product_type,
        platform=platform,
        instrument=instrument,
        acquired_at=acquired_at,
        bbox=bbox,
        footprint=_footprint(geometry, bbox),
        polarisation=polarisation,
        orbit_direction=orbit_direction,
        relative_orbit=relative_orbit,
        size_bytes=size_bytes,
        online=None,
        cloud_cover_percent=cloud_cover,
        metadata=metadata,
        acquisition_start=start,
        acquisition_end=end,
        absolute_orbit=absolute_orbit,
        instrument_mode=instrument_mode,
        processing_level=processing_level,
        assets=provider_assets,
    )


def _first_text(properties: Mapping, keys: Sequence[str]) -> str | None:
    for key in keys:
        text = _text(properties.get(key))
        if text is not None:
            return text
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
        return None
    return parsed.astimezone(timezone.utc)


def _interval_from_id(item_id: str) -> tuple[datetime | None, datetime | None]:
    match = _SENTINEL1_ID_INTERVAL.search(item_id)
    if match is None:
        return None, None
    try:
        start = datetime.strptime(match.group(1), "%Y%m%dT%H%M%S").replace(
            tzinfo=timezone.utc
        )
        end = datetime.strptime(match.group(2), "%Y%m%dT%H%M%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None, None
    if end < start:
        return None, None
    return start, end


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


def _utc_stac_time(value: datetime) -> str:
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
