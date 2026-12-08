# Phase 4: Known Limitations & Production Prerequisites

## 1. Provider & Dataset Limitations
- **Live Routing Unconfigured by Default**: Shipping configuration sets `RESQNET_ROUTING_PROVIDER=disabled`. Live route geometries require configuring either an operator-hosted OSRM instance (`RESQNET_ROUTING_PROVIDER=osrm`, `RESQNET_ROUTING_BASE_URL`) or OpenRouteService credentials (`RESQNET_ROUTING_PROVIDER=openrouteservice`, `RESQNET_ROUTING_API_KEY`).
- **Avoidance Capabilities Vary by Provider**: Standard OSRM HTTP does not enforce runtime custom polygon exclusion (`avoidance_enforced=False`); runtime polygon avoidance requires `openrouteservice` (or future OSM graph penalty preprocessing).
- **No External DOT / Traffic / Road Closure Feed**: Road closures rely on verified/reported entries in RESQNET's `road_closures` table. Missing entries in unmapped areas result in `insufficient_data`, never confirmation that roads are passable.
- **No External Hospital / Shelter Registry**: Hospital/shelter destination datasets are not yet connected; coordinates must be entered manually or linked from verified incidents/team bases.
- **No DEM Elevation, Bridge Clearance, or Live Vehicle GPS**: Heavy rescue mode maps to OSM driving/HGV profiles without verified bridge load/flood-depth physics or real-time vehicle GPS telemetry.

## 2. Production Deployment Prerequisites
1. Apply Alembic migrations `20261206_0012`, `20261206_0013`, and `20261206_0014` to production Supabase only during an authorized migration window.
2. Configure `RESQNET_ROUTING_PROVIDER`, `RESQNET_ROUTING_BASE_URL`, and `RESQNET_ROUTING_API_KEY` (if ORS) in Render secret environment settings.
3. Comply with OpenStreetMap ODbL (`© OpenStreetMap contributors`) and chosen engine attribution notices in deployed UI builds.
