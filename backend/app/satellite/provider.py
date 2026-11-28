from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import math
from threading import Lock
import time
from typing import Protocol

import httpx

from app.core.config import Settings


COPERNICUS_PROVIDER = "copernicus_cdse"
ASF_PROVIDER = "asf"
MPC_PROVIDER = "mpc"
CONFIGURABLE_PROVIDERS = (
    "disabled",
    COPERNICUS_PROVIDER,
    ASF_PROVIDER,
    MPC_PROVIDER,
)
COPERNICUS_PROVIDER_URL = "https://dataspace.copernicus.eu/"
COPERNICUS_ATTRIBUTION = (
    "Contains modified Copernicus Sentinel data retrieved from the "
    "Copernicus Data Space Ecosystem."
)
COPERNICUS_LICENSE = "Copernicus Sentinel data: free, full and open access"

SUPPORTED_COLLECTIONS = ("sentinel-1-grd", "sentinel-2-l2a")
COLLECTION_METADATA = {
    "sentinel-1-grd": ("sentinel-1", "GRD"),
    "sentinel-2-l2a": ("sentinel-2", "L2A"),
}

PROVIDER_LIMITATIONS = [
    "Catalog discovery returns provider metadata only; no imagery is downloaded.",
    "A discovered product is not evidence of flooding and is not verification.",
    "Acquisition coverage, orbit geometry, cloud, and terrain can make a scene unusable.",
    "No raster processing, flood extent, confidence, or exposure result is produced in Phase 2A.",
]


class SatelliteProviderError(Exception):
    reason = "provider_error"

    def __init__(
        self,
        message: str,
        retry_after_seconds: int | None = None,
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
        # The HTTP status is diagnostic metadata, never the response body.
        self.status_code = status_code


class SatelliteProviderTimeout(SatelliteProviderError):
    reason = "timeout"


class SatelliteRateLimited(SatelliteProviderError):
    reason = "rate_limited"


class SatelliteAuthenticationError(SatelliteProviderError):
    reason = "unauthorized"


class SatelliteProviderUnavailable(SatelliteProviderError):
    reason = "provider_error"


class SatelliteMalformedResponse(SatelliteProviderError):
    reason = "invalid_response"


class SatelliteProviderNotConfigured(SatelliteProviderError):
    reason = "not_configured"


@dataclass(frozen=True)
class ProviderAsset:
    """One provider-declared asset.

    ``href`` can be a signed or otherwise bearer URL. It is discovery-time
    metadata held in memory only: never log it, persist it, or return it in an
    API response. ``requires_signing`` and ``expires_at`` let a future adapter
    describe a short-lived link without scattering signing rules.
    """

    name: str
    href: str | None
    media_type: str | None = None
    roles: tuple[str, ...] = ()
    size_bytes: int | None = None
    checksum: str | None = None
    checksum_algorithm: str | None = None
    requires_signing: bool = False
    expires_at: datetime | None = None
    # Additive in Phase 2B.2C. These describe metadata only; nothing here is
    # persisted or serialized by the current API. ``access_state`` is
    # ``unverified`` unless the href itself already carried signing parameters.
    title: str | None = None
    description: str | None = None
    asset_type: str | None = None
    access_state: str | None = None


@dataclass(frozen=True)
class ProviderProduct:
    provider_product_id: str
    collection: str
    mission: str
    product_type: str
    platform: str | None
    instrument: str | None
    acquired_at: datetime
    bbox: tuple[float, float, float, float]
    footprint: dict
    polarisation: str | None
    orbit_direction: str | None
    relative_orbit: int | None
    size_bytes: int | None
    online: bool | None
    cloud_cover_percent: float | None
    metadata: dict[str, str | int | float | bool | None]
    # Multi-provider identity fields (Phase 2B.2B). They are additive and are
    # not persisted yet; the current schema keeps the provider observation.
    acquisition_start: datetime | None = None
    acquisition_end: datetime | None = None
    absolute_orbit: int | None = None
    instrument_mode: str | None = None
    processing_level: str | None = None
    assets: tuple[ProviderAsset, ...] = ()


@dataclass(frozen=True)
class ProviderSearchResult:
    products: tuple[ProviderProduct, ...]
    skipped: int
    truncated: bool
    # ``complete`` means the provider returned fewer rows than the requested
    # limit and supplied no continuation. ``possibly_truncated`` means the
    # bound was reached, so completeness cannot be claimed. ``unknown`` is the
    # default for adapters that cannot report either state.
    completeness: str = "unknown"
    returned_rows: int | None = None


class CatalogProvider(Protocol):
    def search(
        self,
        *,
        bbox: tuple[float, float, float, float],
        start: datetime,
        end: datetime,
        collections: tuple[str, ...],
        limit: int,
    ) -> ProviderSearchResult: ...


class CopernicusCatalogProvider:
    """Read-only Sentinel Hub Catalog (STAC) client for Copernicus Data Space.

    Authentication uses an OAuth2 client-credentials access token. The token
    is cached in memory only and is never persisted, returned, or logged. The
    adapter performs catalog search only; it has no download method.
    """

    provider_id: str = COPERNICUS_PROVIDER

    def __init__(
        self,
        *,
        catalog_url: str,
        token_url: str,
        client_id: str,
        client_secret: str,
        timeout_seconds: float = 20.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not client_id.strip() or not client_secret.strip():
            raise SatelliteProviderNotConfigured(
                "Copernicus discovery requires OAuth client credentials."
            )
        self._catalog_url = catalog_url
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._timeout_seconds = timeout_seconds
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=timeout_seconds,
            headers={"User-Agent": "RESQNET-AI-satellite-foundation/0.1"},
        )
        self._token_lock = Lock()
        self._access_token_value: str | None = None
        self._access_token_expires_at = 0.0
        self._access_token_expires_in = 0.0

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
        cloud_cover_max: float | None = None,
        tile_id: str | None = None,
        polarisation: tuple[str, ...] | None = None,
        orbit_direction: str | None = None,
        relative_orbit: int | None = None,
    ) -> ProviderSearchResult:
        _validate_search_inputs(bbox, start, end, collections, limit)
        token = self._access_token()

        payload = {
            "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
            "datetime": f"{_stac_time(start)}/{_stac_time(end)}",
            "collections": list(collections),
            "limit": limit,
        }

        query: dict[str, dict] = {}
        if cloud_cover_max is not None:
            query["eo:cloud_cover"] = {"lte": cloud_cover_max}
        if tile_id is not None:
            query["s2:tile_id"] = {"eq": tile_id}
        if polarisation is not None:
            query["sar:polarizations"] = {"contains": list(polarisation)}
        if orbit_direction is not None:
            query["sat:orbit_state"] = {"eq": orbit_direction.lower()}
        if relative_orbit is not None:
            query["sat:relative_orbit"] = {"eq": relative_orbit}
        if query:
            payload["query"] = query
        try:
            response = self._client.post(
                self._catalog_url,
                json=payload,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self._timeout_seconds,
            )
        except httpx.TimeoutException:
            raise SatelliteProviderTimeout("Satellite catalog search timed out.") from None
        except httpx.HTTPError:
            raise SatelliteProviderUnavailable(
                "Satellite catalog is unreachable."
            ) from None

        if response.status_code in {401, 403}:
            raise SatelliteAuthenticationError(
                "Satellite catalog rejected the access token."
            )
        if response.status_code == 429:
            raise SatelliteRateLimited(
                "Satellite catalog rate limit reached.",
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if response.status_code >= 400:
            raise SatelliteProviderUnavailable(
                "Satellite catalog returned an error."
            )

        try:
            document = response.json()
        except ValueError:
            raise SatelliteMalformedResponse(
                "Satellite catalog returned unreadable data."
            ) from None
        if not isinstance(document, dict):
            raise SatelliteMalformedResponse(
                "Satellite catalog returned an unexpected payload."
            )
        features = document.get("features")
        if not isinstance(features, list):
            raise SatelliteMalformedResponse(
                "Satellite catalog response omitted features."
            )

        products: list[ProviderProduct] = []
        skipped = 0
        for feature in features:
            product = _parse_feature(feature)
            if product is None:
                skipped += 1
                continue
            products.append(product)

        return ProviderSearchResult(
            products=tuple(products),
            skipped=skipped,
            truncated=_has_next_page(document),
        )

    def authenticate(self) -> int:
        """Obtain or reuse one OAuth token and return its declared lifetime.

        This is the single authentication path used both by catalog search and
        by the Phase 2B.1B verification command. It returns only the provider's
        ``expires_in`` value; the access token itself is never returned, logged,
        or persisted. At most one token request is made per uncached call.
        """

        self._access_token()
        return int(self._access_token_expires_in)

    def _access_token(self) -> str:
        now = time.monotonic()
        with self._token_lock:
            if self._access_token_value and now < self._access_token_expires_at:
                return self._access_token_value

            try:
                response = self._client.post(
                    self._token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                    },
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    timeout=self._timeout_seconds,
                )
            except httpx.TimeoutException:
                raise SatelliteProviderTimeout(
                    "Satellite identity service timed out."
                ) from None
            except httpx.HTTPError:
                raise SatelliteProviderUnavailable(
                    "Satellite identity service is unreachable."
                ) from None

            if response.status_code == 429:
                raise SatelliteRateLimited(
                    "Satellite identity service rate limit reached.",
                    retry_after_seconds=_parse_retry_after(
                        response.headers.get("Retry-After")
                    ),
                    status_code=429,
                )
            if response.status_code >= 500:
                raise SatelliteProviderUnavailable(
                    "Satellite identity service returned an error.",
                    status_code=response.status_code,
                )
            if response.status_code >= 400:
                raise SatelliteAuthenticationError(
                    "Satellite provider authentication failed.",
                    status_code=response.status_code,
                )
            try:
                token_payload = response.json()
            except ValueError:
                raise SatelliteMalformedResponse(
                    "Satellite identity service returned unreadable data."
                ) from None
            token = token_payload.get("access_token") if isinstance(token_payload, dict) else None
            if not isinstance(token, str) or not token.strip():
                raise SatelliteMalformedResponse(
                    "Satellite identity service omitted an access token."
                )
            expires_in = token_payload.get("expires_in", 300)
            if isinstance(expires_in, bool) or not isinstance(expires_in, (int, float)):
                expires_in = 300
            if not math.isfinite(float(expires_in)) or float(expires_in) <= 0:
                raise SatelliteMalformedResponse(
                    "Satellite identity service returned an unusable token lifetime."
                )
            # Do not reuse a token close to expiry. Never expose the value.
            lifetime = max(1.0, float(expires_in) - 60.0)
            self._access_token_value = token
            self._access_token_expires_at = now + lifetime
            self._access_token_expires_in = float(expires_in)
            return token


def build_satellite_provider(
    settings: Settings,
) -> CatalogProvider | None:
    """Construct the explicitly selected discovery adapter.

    Construction never performs a request. ASF discovery is public, so no
    credential is required; CDSE still fails closed without OAuth client
    credentials. MPC has no adapter in Phase 2B.2B.
    """

    if settings.satellite_provider == "disabled":
        return None
    if settings.satellite_provider == ASF_PROVIDER:
        # Imported lazily so the ASF module can reuse the shared product
        # dataclasses without a circular import at module load time.
        from app.satellite.asf import AsfCatalogProvider

        if (
            not settings.satellite_asf_catalog_url.strip()
            or settings.satellite_asf_timeout_seconds <= 0
        ):
            raise RuntimeError(
                "ASF discovery requires a catalog URL and a positive timeout."
            )
        return AsfCatalogProvider(
            base_url=settings.satellite_asf_catalog_url,
            timeout_seconds=settings.satellite_asf_timeout_seconds,
        )
    if settings.satellite_provider == MPC_PROVIDER:
        # Public STAC search only. No credential, SAS token, or asset access is
        # involved; the import stays lazy for the same reason as ASF.
        from app.satellite.planetary_computer import PlanetaryComputerCatalogProvider

        if (
            not settings.satellite_mpc_catalog_url.strip()
            or settings.satellite_mpc_timeout_seconds <= 0
        ):
            raise RuntimeError(
                "MPC discovery requires a STAC URL and a positive timeout."
            )
        return PlanetaryComputerCatalogProvider(
            base_url=settings.satellite_mpc_catalog_url,
            timeout_seconds=settings.satellite_mpc_timeout_seconds,
        )
    if settings.satellite_provider != COPERNICUS_PROVIDER:
        raise RuntimeError(
            "RESQNET_SATELLITE_PROVIDER must be disabled, copernicus_cdse, asf, "
            "or mpc."
        )
    if not settings.satellite_client_id or not settings.satellite_client_secret:
        raise RuntimeError(
            "Copernicus discovery requires RESQNET_COPERNICUS_CLIENT_ID and "
            "RESQNET_COPERNICUS_CLIENT_SECRET."
        )
    return CopernicusCatalogProvider(
        catalog_url=settings.satellite_catalog_url,
        token_url=settings.satellite_token_url,
        client_id=settings.satellite_client_id,
        client_secret=settings.satellite_client_secret,
        timeout_seconds=settings.satellite_timeout_seconds,
    )


def satellite_configuration_status(settings: Settings) -> str:
    if settings.satellite_provider == "disabled":
        return "disabled"
    if settings.satellite_provider == ASF_PROVIDER:
        # Public discovery needs no credential; this only states that the
        # endpoint and timeout are configured, not that it was contacted.
        return "configured"
    if settings.satellite_provider == MPC_PROVIDER:
        # The MPC STAC search endpoint is public. This is endpoint
        # completeness, never a successful contact or asset authorization.
        return "configured"
    if settings.satellite_client_id and settings.satellite_client_secret:
        return "configured"
    return "missing_credentials"


def _validate_search_inputs(
    bbox: tuple[float, float, float, float],
    start: datetime,
    end: datetime,
    collections: tuple[str, ...],
    limit: int,
) -> None:
    if not collections or any(
        collection not in SUPPORTED_COLLECTIONS for collection in collections
    ):
        raise ValueError("Unsupported satellite collection.")
    if limit < 1 or limit > 200:
        raise ValueError("Satellite search limit must be between 1 and 200.")
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("Satellite search times must include a timezone.")
    if start >= end:
        raise ValueError("Satellite search start must precede end.")
    west, south, east, north = bbox
    if not all(math.isfinite(value) for value in bbox):
        raise ValueError("Satellite search bounds must be finite.")
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Satellite search bounds are invalid.")


def _parse_feature(feature: object) -> ProviderProduct | None:
    if not isinstance(feature, dict):
        return None
    product_id = feature.get("id")
    if not isinstance(product_id, str) or not product_id.strip():
        return None
    collection = feature.get("collection")
    if not isinstance(collection, str) or collection not in SUPPORTED_COLLECTIONS:
        return None
    acquired_at = _parse_optional_time(feature.get("datetime"))
    if acquired_at is None:
        return None
    bbox = _parse_bbox(feature.get("bbox"))
    if bbox is None:
        return None
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        properties = {}

    mission, product_type = COLLECTION_METADATA[collection]
    platform = _optional_text(properties.get("platform"))
    instrument = _optional_text(properties.get("instrument")) or _join_instruments(
        properties.get("instruments")
    )
    polarisation = _join_values(
        properties.get("sar:polarizations") or properties.get("polarisation")
    )
    orbit_direction = _optional_text(
        properties.get("sat:orbit_state") or properties.get("orbit_direction")
    )
    if orbit_direction is not None:
        orbit_direction = orbit_direction.lower()
    relative_orbit = _optional_int(properties.get("sat:relative_orbit"))
    size_bytes = _optional_int(properties.get("file:size") or properties.get("file:bytes"))
    cloud_cover = _optional_ratio(properties.get("eo:cloud_cover"))
    order_status = _optional_text(properties.get("order:status"))
    online = order_status.lower() == "available" if order_status else None

    declared_type = _optional_text(
        properties.get("product:type") or properties.get("product_type")
    )
    if declared_type:
        product_type = declared_type.upper()

    footprint = _parse_footprint(feature.get("geometry"), bbox)
    instrument_mode = _optional_text(properties.get("sar:instrument_mode"))
    processing_level = _optional_text(properties.get("processing:level"))
    absolute_orbit = _optional_int(
        properties.get("sat:absolute_orbit") or properties.get("absolute_orbit")
    )
    metadata = {
        "collection": collection,
        "product_type": product_type,
        "platform": platform,
        "instrument": instrument,
        "polarisation": polarisation,
        "orbit_direction": orbit_direction,
        "relative_orbit": relative_orbit,
        "order_status": order_status,
        "cloud_cover_percent": cloud_cover,
        "sar_frequency_band": _optional_text(properties.get("sar:frequency_band")),
        "instrument_mode": instrument_mode,
        "processing_level": processing_level,
    }
    metadata = {key: value for key, value in metadata.items() if value is not None}

    return ProviderProduct(
        provider_product_id=product_id.strip(),
        collection=collection,
        mission=mission,
        product_type=product_type,
        platform=platform,
        instrument=instrument,
        acquired_at=acquired_at,
        bbox=bbox,
        footprint=footprint,
        polarisation=polarisation,
        orbit_direction=orbit_direction,
        relative_orbit=relative_orbit,
        size_bytes=size_bytes,
        online=online,
        cloud_cover_percent=cloud_cover,
        metadata=metadata,
        # A STAC item timestamp is a single instant. CDSE does not expose the
        # acquisition stop in this catalog, so only the start is known and
        # canonical identity remains incomplete for this provider.
        acquisition_start=acquired_at,
        acquisition_end=None,
        absolute_orbit=absolute_orbit,
        instrument_mode=instrument_mode,
        processing_level=processing_level,
    )


def _parse_bbox(value: object) -> tuple[float, float, float, float] | None:
    if not isinstance(value, (list, tuple)):
        return None
    if len(value) == 4:
        raw = value
    elif len(value) == 6:
        raw = (value[0], value[1], value[3], value[4])
    else:
        return None
    try:
        west, south, east, north = (float(item) for item in raw)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(item) for item in (west, south, east, north)):
        return None
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return None
    return west, south, east, north


def _parse_footprint(value: object, bbox: tuple[float, float, float, float]) -> dict:
    if isinstance(value, dict) and value.get("type") in {"Polygon", "MultiPolygon"}:
        return value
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


def _parse_optional_time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _optional_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def _join_instruments(value: object) -> str | None:
    return _join_values(value)


def _join_values(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, (list, tuple)):
        items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        return ",".join(items) if items else None
    return None


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _optional_ratio(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0 or number > 100:
        return None
    return number


def _has_next_page(document: dict) -> bool:
    context = document.get("context")
    if isinstance(context, dict) and context.get("next") is not None:
        return True
    links = document.get("links")
    if isinstance(links, list):
        return any(
            isinstance(link, dict) and link.get("rel") == "next" for link in links
        )
    return False


def _parse_retry_after(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        seconds = int(value.strip())
    except ValueError:
        return None
    return seconds if seconds >= 0 else None


def _stac_time(value: datetime) -> str:
    normalized = value.astimezone(timezone.utc)
    return normalized.isoformat(timespec="seconds").replace("+00:00", "Z")
