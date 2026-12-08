# Phase 4: Security, Authorization & Privacy Review

## 1. Access Control & Sensitive Destination Protection
- **Operational Task & Team Destinations**: `POST /routing/calculate` permits unauthenticated route evaluation ONLY on explicit WGS84 point pairs (or corroborated/verified public incidents). Any request referencing `rescue_task_id`, `origin_team_id`, or `destination_team_id` without a `rescue_operator`, `coordinator`, or `administrator` role fails closed with `403 forbidden` (`RoutingAuthorizationError`).
- **Assessment Persistence Reads**: `GET /routing/assessments` and `GET /routing/assessments/{id}` require authenticated operational/verifier roles (`require_roles("verifier", "rescue_operator", "coordinator", "administrator")`) and scope strictly on `organization_id` (`404` on cross-org IDOR).
- **Road Closure Verification Separation**: Any operational/verifier role may report an unverified road closure (`POST /routing/closures`), but transitioning verification state (`PATCH /routing/closures/{id}/verification`) requires the `"verifier"` role strictly (`403` for operators/coordinators/citizens).
- **Redacted Public Closures**: Unauthenticated calls to `GET /routing/closures` strictly filter out unverified reports and internal-only items.

## 2. Provider & Input Hardening
- **No Arbitrary URL Fetching (No SSRF)**: `OsrmRoutingProvider` and `OpenRouteServiceProvider` read `RESQNET_ROUTING_BASE_URL` exclusively from validated server `Settings` (`http`/`https` schemes with netloc validated on startup); callers can never supply routing provider URLs.
- **No Exposed Secrets**: `Settings.routing_api_key` uses `field(default="", repr=False)` and is never serialized into `RoutingProviderStatus`, `RouteCalculationData`, or server error envelopes.
- **Input & Rate Limiting**:
  - Waypoint coordinates reject non-finite numbers, out-of-range lat/lon, duplicate adjacent stops, and waypoint counts above `routing_max_waypoints` (`<= 10`).
  - `RateLimitMiddleware` assigns a dedicated sliding-window bucket `routing_calculate` (`RESQNET_RATE_LIMIT_ROUTING_REQUESTS`, default `20/min`) returning `429` with `Retry-After`.
