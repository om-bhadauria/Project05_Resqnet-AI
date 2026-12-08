from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.core.config import Settings
from app.routing.schemas import RoutingProviderStatus, RouteWaypoint, TravelMode


OSRM_ATTRIBUTION = "Routing via OSRM; Map data © OpenStreetMap contributors"
OSRM_LICENSE = "BSD-2-Clause (OSRM) / ODbL (OpenStreetMap)"
ORS_ATTRIBUTION = "© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors"
ORS_LICENSE = "OpenRouteService API / ODbL (OpenStreetMap)"


class RoutingProviderError(Exception):
    code = "routing_provider_error"

    def __init__(self, message: str, retry_after_seconds: int | None = None) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class RoutingConfigurationError(RoutingProviderError):
    code = "routing_not_configured"


class RoutingTimeoutError(RoutingProviderError):
    code = "routing_timeout"


class RoutingRateLimitError(RoutingProviderError):
    code = "routing_rate_limited"


class RoutingProviderUnavailableError(RoutingProviderError):
    code = "routing_provider_unavailable"


class RoutingMalformedResponseError(RoutingProviderError):
    code = "routing_invalid_response"


class RoutingNoRouteFoundError(RoutingProviderError):
    code = "routing_no_route"


@dataclass(frozen=True)
class ProviderRouteStep:
    road_name: str | None
    distance_meters: float
    duration_seconds: float
    coordinates: list[list[float]]  # GeoJSON [lon, lat]


@dataclass(frozen=True)
class ProviderRouteOption:
    geometry_coordinates: list[list[float]]  # GeoJSON LineString [lon, lat]
    distance_meters: float
    duration_seconds: float | None
    steps: list[ProviderRouteStep] = field(default_factory=list)


@dataclass(frozen=True)
class ProviderRoutingResult:
    provider: str
    provider_status: str  # "ready" | "test_double"
    attribution: str
    routes: list[ProviderRouteOption]
    avoidance_enforced: bool
    avoidance_note: str | None = None


class RoutingProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def supports_avoidance(self) -> bool: ...

    def status_summary(self) -> RoutingProviderStatus: ...

    def calculate_routes(
        self,
        *,
        points: list[RouteWaypoint],
        travel_mode: TravelMode,
        alternatives: bool,
        avoid_polygons: dict[str, Any] | None,
    ) -> ProviderRoutingResult: ...


def _parse_retry_after(raw: str | None) -> int | None:
    if not raw:
        return None
    try:
        val = int(raw.strip())
        return val if val > 0 else None
    except ValueError:
        return None


def _validate_coords_list(raw: object) -> list[list[float]]:
    if not isinstance(raw, list) or len(raw) < 2:
        raise RoutingMalformedResponseError("Provider route geometry is missing coordinates.")
    cleaned: list[list[float]] = []
    for pt in raw:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise RoutingMalformedResponseError("Provider route geometry contains an invalid point.")
        try:
            lon = float(pt[0])
            lat = float(pt[1])
        except (TypeError, ValueError) as exc:
            raise RoutingMalformedResponseError("Provider coordinates must be numeric.") from exc
        if not (-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0):
            raise RoutingMalformedResponseError("Provider coordinates exceed WGS84 bounds.")
        cleaned.append([lon, lat])
    return cleaned


class UnconfiguredRoutingProvider:
    name = "disabled"
    supports_avoidance = False

    def __init__(self, reason: str | None = None) -> None:
        self._reason = reason or (
            "Live road routing provider is disabled/unconfigured on this server. "
            "Set RESQNET_ROUTING_PROVIDER and RESQNET_ROUTING_BASE_URL in server config."
        )

    def status_summary(self) -> RoutingProviderStatus:
        return RoutingProviderStatus(
            provider="disabled",
            configured=False,
            status="unconfigured",
            attribution=None,
            license=None,
            supports_alternatives=False,
            supports_avoidance=False,
            supported_travel_modes=["driving", "heavy_rescue", "walking", "cycling"],
            limitations=[
                "No live road-network routing server is configured.",
                "RESQNET never fabricates road routes when routing is unconfigured.",
            ],
            note=self._reason,
        )

    def calculate_routes(
        self,
        *,
        points: list[RouteWaypoint],
        travel_mode: TravelMode,
        alternatives: bool,
        avoid_polygons: dict[str, Any] | None,
    ) -> ProviderRoutingResult:
        raise RoutingConfigurationError(self._reason)


class OsrmRoutingProvider:
    """OSRM HTTP Route API v1 adapter.

    OSRM computes driving/walking/cycling routes from OSM extracts. Standard HTTP
    OSRM does not enforce custom avoidance polygons per request; when avoidance is
    requested, avoidance_enforced is explicitly reported as False.
    """

    name = "osrm"
    supports_avoidance = False

    _PROFILE_MAP: dict[TravelMode, str] = {
        "driving": "driving",
        "heavy_rescue": "driving",
        "walking": "foot",
        "cycling": "bicycle",
    }

    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float = 10.0,
        max_alternatives: int = 3,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._max_alternatives = max_alternatives
        self._client = client

    def status_summary(self) -> RoutingProviderStatus:
        return RoutingProviderStatus(
            provider=self.name,
            configured=True,
            status="ready",
            attribution=OSRM_ATTRIBUTION,
            license=OSRM_LICENSE,
            supports_alternatives=True,
            supports_avoidance=False,
            supported_travel_modes=["driving", "heavy_rescue", "walking", "cycling"],
            limitations=[
                "OSRM HTTP API does not support per-request custom polygon exclusion; closure avoidance relies on post-route hazard flagging.",
                "OSRM driving profile is used for heavy_rescue vehicles (vehicle bridge weight limits not enforced).",
                "No live traffic feed is connected.",
            ],
            note="Configured OSRM routing endpoint ready.",
        )

    def calculate_routes(
        self,
        *,
        points: list[RouteWaypoint],
        travel_mode: TravelMode,
        alternatives: bool,
        avoid_polygons: dict[str, Any] | None,
    ) -> ProviderRoutingResult:
        profile = self._PROFILE_MAP[travel_mode]
        coord_path = ";".join(f"{pt.longitude:.6f},{pt.latitude:.6f}" for pt in points)
        url = f"{self._base_url}/route/v1/{profile}/{coord_path}"
        params = {
            "overview": "full",
            "geometries": "geojson",
            "steps": "true",
            "alternatives": str(self._max_alternatives) if alternatives else "false",
        }

        try:
            if self._client is not None:
                response = self._client.get(url, params=params, timeout=self._timeout)
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.get(url, params=params)
        except httpx.TimeoutException as exc:
            raise RoutingTimeoutError("OSRM routing service timed out.") from exc
        except httpx.HTTPError as exc:
            raise RoutingProviderUnavailableError(
                "Could not reach the configured OSRM routing service."
            ) from exc

        if response.status_code == 429:
            raise RoutingRateLimitError(
                "Routing provider rate limit reached.",
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if response.status_code >= 500:
            raise RoutingProviderUnavailableError(
                f"OSRM service returned HTTP {response.status_code}."
            )
        if response.status_code >= 400:
            raise RoutingNoRouteFoundError("No drivable route was found between the specified coordinates.")

        try:
            payload = response.json()
        except ValueError as exc:
            raise RoutingMalformedResponseError("OSRM returned non-JSON data.") from exc

        raw_routes = payload.get("routes") if isinstance(payload, dict) else None
        if not isinstance(raw_routes, list) or not raw_routes:
            raise RoutingNoRouteFoundError("OSRM returned zero route options.")

        options: list[ProviderRouteOption] = []
        for route in raw_routes[: self._max_alternatives]:
            if not isinstance(route, dict):
                continue
            geom = route.get("geometry") or {}
            coords = _validate_coords_list(geom.get("coordinates") if isinstance(geom, dict) else None)
            distance = float(route.get("distance", 0.0))
            duration = float(route["duration"]) if route.get("duration") is not None else None
            steps: list[ProviderRouteStep] = []
            for leg in route.get("legs") or []:
                for step in (leg.get("steps") or []) if isinstance(leg, dict) else []:
                    if not isinstance(step, dict):
                        continue
                    s_geom = step.get("geometry") or {}
                    s_raw_coords = s_geom.get("coordinates") if isinstance(s_geom, dict) else None
                    if isinstance(s_raw_coords, list) and len(s_raw_coords) >= 2:
                        s_coords = _validate_coords_list(s_raw_coords)
                        steps.append(
                            ProviderRouteStep(
                                road_name=(str(step.get("name") or "").strip() or None),
                                distance_meters=float(step.get("distance", 0.0)),
                                duration_seconds=float(step.get("duration", 0.0)),
                                coordinates=s_coords,
                            )
                        )
            options.append(
                ProviderRouteOption(
                    geometry_coordinates=coords,
                    distance_meters=distance,
                    duration_seconds=duration,
                    steps=steps,
                )
            )

        if not options:
            raise RoutingNoRouteFoundError("OSRM returned no valid route geometries.")

        avoidance_note = (
            "OSRM HTTP API does not enforce polygon avoidance constraints; segments intersecting verified closures are flagged as blocked."
            if avoid_polygons
            else None
        )
        return ProviderRoutingResult(
            provider=self.name,
            provider_status="ready",
            attribution=OSRM_ATTRIBUTION,
            routes=options,
            avoidance_enforced=False,
            avoidance_note=avoidance_note,
        )


class OpenRouteServiceProvider:
    """OpenRouteService Directions v2 GeoJSON adapter supporting polygon avoidance."""

    name = "openrouteservice"
    supports_avoidance = True

    _PROFILE_MAP: dict[TravelMode, str] = {
        "driving": "driving-car",
        "heavy_rescue": "driving-hgv",
        "walking": "foot-walking",
        "cycling": "cycling-regular",
    }

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 10.0,
        max_alternatives: int = 3,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout_seconds
        self._max_alternatives = max_alternatives
        self._client = client

    def status_summary(self) -> RoutingProviderStatus:
        return RoutingProviderStatus(
            provider=self.name,
            configured=True,
            status="ready",
            attribution=ORS_ATTRIBUTION,
            license=ORS_LICENSE,
            supports_alternatives=True,
            supports_avoidance=True,
            supported_travel_modes=["driving", "heavy_rescue", "walking", "cycling"],
            limitations=[
                "Avoidance polygons exclude verified closure areas known to RESQNET at request time; unmapped closures remain possible.",
                "Estimated travel times use OpenStreetMap speed profiles without live congestion traffic.",
            ],
            note="Configured OpenRouteService Directions v2 endpoint ready.",
        )

    def calculate_routes(
        self,
        *,
        points: list[RouteWaypoint],
        travel_mode: TravelMode,
        alternatives: bool,
        avoid_polygons: dict[str, Any] | None,
    ) -> ProviderRoutingResult:
        profile = self._PROFILE_MAP[travel_mode]
        url = f"{self._base_url}/v2/directions/{profile}/geojson"
        body: dict[str, Any] = {
            "coordinates": [[pt.longitude, pt.latitude] for pt in points],
            "instructions": True,
        }
        if alternatives:
            body["alternative_routes"] = {
                "target_count": min(self._max_alternatives, 3),
                "weight_factor": 1.6,
                "share_factor": 0.6,
            }
        if avoid_polygons:
            body["options"] = {"avoid_polygons": avoid_polygons}

        headers = {"Authorization": self._api_key, "Content-Type": "application/json"}
        try:
            if self._client is not None:
                response = self._client.post(
                    url, json=body, headers=headers, timeout=self._timeout
                )
            else:
                with httpx.Client(timeout=self._timeout) as client:
                    response = client.post(url, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise RoutingTimeoutError("OpenRouteService request timed out.") from exc
        except httpx.HTTPError as exc:
            raise RoutingProviderUnavailableError(
                "Could not reach OpenRouteService."
            ) from exc

        if response.status_code in (401, 403):
            raise RoutingConfigurationError(
                "OpenRouteService rejected the server routing credential."
            )
        if response.status_code == 429:
            raise RoutingRateLimitError(
                "OpenRouteService rate limit exceeded.",
                retry_after_seconds=_parse_retry_after(response.headers.get("Retry-After")),
            )
        if response.status_code >= 500:
            raise RoutingProviderUnavailableError(
                f"OpenRouteService returned HTTP {response.status_code}."
            )
        if response.status_code >= 400:
            raise RoutingNoRouteFoundError(
                "OpenRouteService could not compute a route satisfying the requested endpoints or avoidance zones."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise RoutingMalformedResponseError("OpenRouteService returned non-JSON data.") from exc

        features = payload.get("features") if isinstance(payload, dict) else None
        if not isinstance(features, list) or not features:
            raise RoutingNoRouteFoundError("OpenRouteService returned zero routes.")

        options: list[ProviderRouteOption] = []
        for feat in features[: self._max_alternatives]:
            if not isinstance(feat, dict):
                continue
            geom = feat.get("geometry") or {}
            coords = _validate_coords_list(geom.get("coordinates") if isinstance(geom, dict) else None)
            props = feat.get("properties") or {}
            summary = props.get("summary") or {} if isinstance(props, dict) else {}
            distance = float(summary.get("distance", 0.0))
            duration = float(summary["duration"]) if summary.get("duration") is not None else None
            steps: list[ProviderRouteStep] = []
            segments = props.get("segments") or [] if isinstance(props, dict) else []
            for seg in segments:
                for step in (seg.get("steps") or []) if isinstance(seg, dict) else []:
                    if not isinstance(step, dict):
                        continue
                    way_pts = step.get("way_points")
                    if (
                        isinstance(way_pts, list)
                        and len(way_pts) == 2
                        and isinstance(way_pts[0], int)
                        and isinstance(way_pts[1], int)
                        and 0 <= way_pts[0] < way_pts[1] < len(coords)
                    ):
                        steps.append(
                            ProviderRouteStep(
                                road_name=(str(step.get("name") or "").strip() or None),
                                distance_meters=float(step.get("distance", 0.0)),
                                duration_seconds=float(step.get("duration", 0.0)),
                                coordinates=coords[way_pts[0] : way_pts[1] + 1],
                            )
                        )
            options.append(
                ProviderRouteOption(
                    geometry_coordinates=coords,
                    distance_meters=distance,
                    duration_seconds=duration,
                    steps=steps,
                )
            )

        if not options:
            raise RoutingNoRouteFoundError("OpenRouteService returned no valid route geometries.")

        return ProviderRoutingResult(
            provider=self.name,
            provider_status="ready",
            attribution=ORS_ATTRIBUTION,
            routes=options,
            avoidance_enforced=bool(avoid_polygons),
            avoidance_note=(
                "Verified closure avoidance polygons were supplied to OpenRouteService."
                if avoid_polygons
                else None
            ),
        )


def build_routing_provider(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
) -> RoutingProvider:
    provider = settings.routing_provider.lower()
    if provider == "disabled":
        return UnconfiguredRoutingProvider()
    if provider == "osrm":
        if not settings.routing_base_url:
            return UnconfiguredRoutingProvider(
                "RESQNET_ROUTING_PROVIDER is 'osrm' but RESQNET_ROUTING_BASE_URL is empty."
            )
        return OsrmRoutingProvider(
            base_url=settings.routing_base_url,
            timeout_seconds=settings.routing_timeout_seconds,
            max_alternatives=settings.routing_max_alternatives,
            client=client,
        )
    if provider == "openrouteservice":
        base_url = settings.routing_base_url or "https://api.openrouteservice.org"
        if not settings.routing_api_key:
            return UnconfiguredRoutingProvider(
                "RESQNET_ROUTING_PROVIDER is 'openrouteservice' but RESQNET_ROUTING_API_KEY is missing."
            )
        return OpenRouteServiceProvider(
            base_url=base_url,
            api_key=settings.routing_api_key,
            timeout_seconds=settings.routing_timeout_seconds,
            max_alternatives=settings.routing_max_alternatives,
            client=client,
        )
    return UnconfiguredRoutingProvider(f"Unsupported routing provider '{provider}'.")
