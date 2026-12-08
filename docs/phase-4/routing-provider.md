# Phase 4: Routing Provider Architecture & Configuration

Implemented in `backend/app/routing/providers.py` and configured in `backend/app/core/config.py`.

---

## 1. Provider Abstraction (`RoutingProvider`)
`RoutingProvider` defines a provider-independent contract normalizing external responses into internal typed dataclasses (`ProviderRoutingResult`, `ProviderRouteOption`, `ProviderRouteStep`):
- `UnconfiguredRoutingProvider`: Default active adapter (`RESQNET_ROUTING_PROVIDER=disabled`). Reports `configured=False, status="unconfigured"` and raises `RoutingConfigurationError` (`503 routing_not_configured`) on calculation requests rather than fabricating routes.
- `OsrmRoutingProvider`: Queries OSRM HTTP `/route/v1/{profile}/{coords}` (`overview=full`, `geometries=geojson`, `steps=true`, `alternatives=true`). Supports alternative routes; explicitly sets `supports_avoidance=False` (`avoidance_enforced=False`) because standard OSRM HTTP does not enforce custom polygon exclusion per request.
- `OpenRouteServiceProvider`: Queries OpenRouteService `/v2/directions/{profile}/geojson` using server-side `Authorization` header (`RESQNET_ROUTING_API_KEY`). Supports alternative routes AND `options.avoid_polygons` (`supports_avoidance=True`).

---

## 2. Environment Configuration (`.env.example` placeholders only)
- `RESQNET_ROUTING_PROVIDER`: `disabled` (default) | `osrm` | `openrouteservice`
- `RESQNET_ROUTING_BASE_URL`: Provider HTTP(S) base URL (never read from user request params)
- `RESQNET_ROUTING_API_KEY`: Server-side credential (`repr=False`, never logged or returned in API JSON)
- `RESQNET_ROUTING_TIMEOUT_SECONDS`: Default `10`
- `RESQNET_ROUTING_MAX_ALTERNATIVES`: Default `3` (`1..5`)
- `RESQNET_ROUTING_MAX_WAYPOINTS`: Default `5` (`2..10`)
- `RESQNET_RATE_LIMIT_ROUTING_REQUESTS`: Default `20` per window per client IP

---

## 3. Operational Status Summary
- **Implemented & Tested Locally**: Adapter interface, HTTP response normalization, error handling (`504 timeout`, `429 rate limit`, `502 unavailable/malformed`, `422 no route`, `503 unconfigured`), controlled test doubles, `httpx.MockTransport` unit tests.
- **Provider Unconfigured by Default**: `RESQNET_ROUTING_PROVIDER=disabled` until an authorized self-hosted OSRM instance or OpenRouteService key is configured in server environment settings.
- **Attribution & Licensing**: OSRM requires `Routing via OSRM; Map data © OpenStreetMap contributors` (`BSD-2-Clause / ODbL`); OpenRouteService requires `© openrouteservice.org by HeiGIT | Map data © OpenStreetMap contributors`.
