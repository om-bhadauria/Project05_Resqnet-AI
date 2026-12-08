# Phase 4: Route Risk Assessment Methodology (`route-risk-v1.0`)

Implemented deterministically in `backend/app/routing/methodology.py` and orchestrated in `backend/app/routing/service.py`.

---

## 1. Corridor Loading & Spatial Association
- Loads all active hazards intersecting a bounded corridor envelope (`±0.25°` around origin, waypoints, and destination) in batched queries (no N+1 loops):
  1. `RoadClosureModel` (`road_closures`): Verified/corroborated closures vs unverified obstructions (`resolved` and expired rows excluded).
  2. `IncidentModel` (`incidents`): Active unresolved corroborated/verified incidents vs unverified reports.
  3. `FloodRiskAssessmentModel` (`flood_risk_assessments`): Moderate/high/critical monitoring cells & satellite extent polygons.
  4. `SatelliteFloodExtentModel` (`satellite_flood_extents`): SAR/optical polygon flood extents.
  5. `DisasterEventModel` (`disaster_events`): Official active non-duplicate hazard events.

---

## 2. Segment Splitting & Intersection Geometry
- Routes are decomposed along returned road steps (or vertices) and subdivided into segments of length `<= 0.5 km` (`MAX_SEGMENT_LENGTH_KM = 0.5`).
- For each segment:
  - Polygon / MultiPolygon hazards test ray-cast containment (`point_in_ring`) and edge intersections (`_segments_intersect`).
  - LineString hazards test edge intersections and minimum point-to-segment distance.
  - Point hazards compute minimum WGS84 tangent planar point-to-segment distance (`distance_point_to_segment_km`).

---

## 3. Distinct Hazard Categories & Thresholds
| Segment Category | Trigger / Threshold | Meaning & Caveat |
| --- | --- | --- |
| `verified_road_impact` | Verified closure (`<= 0.08 km` or `radius_km`) or verified/corroborated flood incident (`<= 0.15 km`) | Confirmed road impact / obstruction on corridor. |
| `reported_obstruction` | Unverified closure/incident report (`<= 0.12 km`) | Reported obstruction awaiting verification; not treated as confirmed closure. |
| `predicted_flood_risk` | Flood Intelligence zone or satellite extent (`intersects` or `<= 0.25 km`) | Potential flood exposure / water extent; NOT physical proof of road blockage. |
| `nearby_hazard_unconfirmed` | Flood incident or disaster event (`<= 0.50 km`) | Proximity warning; road passability unverified. |
| `insufficient_data` | Zero current hazard records cover the corridor | Never treated as safe; warns that evidence is missing. |
| `no_observed_hazard` | Current sources exist in corridor with zero hits | Within current feed coverage only; not a guarantee of passability. |

---

## 4. Freshness Windows, Confidence & Route Classification
- **Staleness thresholds**: Closures `24h`, Incidents `24h`, Flood assessments `12h`, Satellite extents `72h`, Official events `72h`.
- **Stale/Missing degradation**: Missing sources drop confidence and trigger `insufficient_data` when no current coverage exists; stale corridor sources trigger `"stale"` disclosure, degrade confidence to `"low"`, and prevent `"lower_observed_risk"` claims without flagging stale context.
- **Route Classifications**:
  - `blocked_or_confirmed_affected`: At least 1 `verified_road_impact` segment.
  - `insufficient_data`: No current evidence across corridor (`insufficient_count == len(segments)`).
  - `high_risk`: `reported_obstruction` hits, `>= 2` predicted flood segments, or weighted risk `>= 0.65`.
  - `elevated_risk`: Predicted flood exposure, nearby unconfirmed hazard, or stale corridor evidence.
  - `lower_observed_risk`: Zero observed/predicted hits within current hazard coverage (explicitly accompanied by non-safety-guarantee disclaimer).

---

## 5. Alternative Comparison (`compare_assessed_routes`)
- Evaluates every alternative independently and ranks according to `preference`:
  - `safest_feasible` (default): `lower_observed_risk` < `elevated_risk` < `insufficient_data` < `high_risk` < `blocked_or_confirmed_affected`, breaking ties by confirmed/reported/predicted/unknown segment counts before distance.
  - Shortest routes with confirmed hazards or incomplete data are NEVER preferred over viable lower-risk alternatives within coverage.
  - When a provider returns 1 option, explicitly states `"Only 1 route option was returned by the routing provider; no alternative route was available."`

---

## 6. Known Scientific & Operational Limitations
- No DEM elevation, road culvert depth, drainage capacity, or bridge load/clearance datasets exist.
- Heuristic rainfall/flood zones (`flood-heuristic-v1.0`) and satellite footprints do not confirm street-level water depth.
- Speed estimates reflect OpenStreetMap road profiles without live traffic or congestion feeds.
