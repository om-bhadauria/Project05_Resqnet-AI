# PHASE 2 — FLOOD INTELLIGENCE API REFERENCE

Base URL: `/api/v1/flood` (UTC timestamps, WGS84 coordinates, `X-Request-ID` envelope metadata). Also see [api-contracts.md](file:///e:/project/RESQNET-AI/docs/phase-2/api-contracts.md).

| Endpoint | Auth & Rate Limit | Request / Query Validation | Behavior & Failure Modes |
| --- | --- | --- | --- |
| `GET /api/v1/flood/overview` | Public (`default`: 240/60s) | Optional `bbox` (`422` if invalid) | Aggregates observed official flood/storm events, public flood reports (verified vs unverified excluded count), persisted risk counts, satellite readiness, and data limitations. Degrades cleanly (`persistence_available=false`) if unmigrated. |
| `GET /api/v1/flood/zones` | Public (`default`) | Optional `bbox`, `risk_level`, `limit` (`1–200`), `offset` (`0–100000`) | Returns persisted satellite extents (`is_extent_polygon=true`), persisted risk assessments, and monitoring cells (`is_extent_polygon=false`). Excludes `rejected` and confirmed/suspected duplicate events. |
| `GET /api/v1/flood/assess` | Public (`flood_assess`: 30/60s -> `429`) | Required `latitude` `[-90, 90]`, `longitude` `[-180, 180]`, optional `area_name` (`1–200`) | Stateless real-time `flood-heuristic-v1.0` calculation with contributing factors, missing inputs, weather provenance, and threshold status. |
| `GET /api/v1/flood/assessments` | Public (`default`) | Optional `bbox` (antimeridian-safe SQL), `risk_level`, `area_key`, `limit`, `offset` | Paginated persisted historical assessments (`FloodRiskAssessmentListEnvelope`). |
| `POST /api/v1/flood/assessments` | Authenticated `verifier`, `rescue_operator`, `coordinator`, `administrator` (`401`/`403`) | Strict `FloodAssessmentCreateRequest` (`extra="forbid"`) | Persists server-calculated snapshot + `flood.assessment_recorded` audit event (`201`). Returns `503 flood_storage_unavailable` if table unmigrated. |
| `GET /api/v1/flood/assessments/{area_key}/history` | Public (`default`) | `area_key`, `limit` (`1–200`) | Returns chronological assessment history for `area_key`. |
| `GET /api/v1/flood/sources` | Public (`default`) | None | Reports readiness and freshness for Open-Meteo, unconfigured keyed gauges, ingested Phase 1 feeds, satellite extents, and absent DEM/hydrology. |
| `POST /api/v1/flood/alerts/evaluate` | Authenticated `rescue_operator`, `coordinator`, `administrator` (`401`/`403`; `verifier` rejected `403`) | `FloodAlertEvaluateRequest` (`extra="forbid"`, `reason` `5–500` chars, optional `supporting_incident_id`, `create_draft`) | Evaluates thresholds + deduplication window + audit event `flood.alert_evaluated`. Creating a draft requires a `corroborated`/`verified` incident in the actor's org (`404` IDOR / `409` unverified). Always sets `auto_dispatched=false`. |
