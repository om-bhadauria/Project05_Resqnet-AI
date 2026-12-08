# Phase 2 — Flood Intelligence API Contracts

Base path: `/api/v1` (UTF-8 JSON, RFC 3339 UTC timestamps, WGS84 coordinates, `X-Request-ID` correlation).

---

## 1. Weather Context Extension (`GET /api/v1/weather/context`)

Schema: [weather_context.v1.json](file:///e:/project/RESQNET-AI/shared/contracts/weather_context.v1.json)

Compatibly extends existing `WeatherContext` responses with optional trailing 24h accumulation and intensity fields when Open-Meteo returns past hourly records:
- `recent_rainfall` (`object | null`): `{ start, end, hours_count, precipitation_sum_mm, max_hourly_mmh, average_humidity_percent, data_kind: "model_past_24h", note }`
- `forecast`: preserves 6h `precipitation_sum_mm` while adding optional `precipitation_12h_mm`, `max_hourly_mmh`, `horizon_hours`.
- `max_hourly_intensity_mmh` (`number | null`): maximum hourly rate across `current.precipitation_mm` and `recent_rainfall.max_hourly_mmh`.

If past hours are missing or weather fails (`timeout`, `rate_limited`, `provider_error`, `invalid_response`, `disabled`), `recent_rainfall` is `null` (never defaulted to zero).

---

## 2. Flood Intelligence Endpoints (`/api/v1/flood/*`)

| Method & Path | Purpose | Access & Rate Limit |
| --- | --- | --- |
| `GET /flood/overview` | Summarizes observed flood/storm events, public flood reports (verified vs excluded unverified), persisted area counts, satellite extent readiness, and data limitations (`bbox` filter optional). | Public read-only (`default` bucket: 240/60s) |
| `GET /flood/zones` | Paginated & `bbox`-filtered flood intelligence zones (`limit` 1–200, `offset` 0–100000, `risk_level` filter). Surfaces real `SatelliteFloodExtentModel` (`is_extent_polygon: true`) first, latest persisted assessments, and monitoring reference cells (`is_extent_polygon: false`). Malformed `bbox` returns `422 validation_error`. | Public read-only (`default` bucket) |
| `GET /flood/assess` | Computes real-time explainable `flood-heuristic-v1.0` assessment for `latitude`, `longitude`, optional `area_name` without mutating DB (`risk_level`, `risk_score`, `confidence_score`, `confidence_level`, `contributing_factors`, `missing_inputs`, `limitations`, `weather_inputs`, `observed_evidence`). | Public read-only (`flood_assess` bucket: 30/60s) |
| `GET /flood/assessments` | Lists persisted `flood_risk_assessments` rows with optional `bbox`, `risk_level`, `area_key`, `limit`, `offset`. Returns empty list if migration `20261206_0012` is not applied yet. | Public read-only (`default` bucket) |
| `POST /flood/assessments` | Computes authoritative server assessment for `{ latitude, longitude, area_name? }` and persists an immutable row + `flood.assessment_recorded` audit event. Returns `201 Created` or `503 flood_storage_unavailable` if table not migrated. | Authenticated `verifier` or `rescue_operator` (`401`/`403`) |
| `GET /flood/assessments/{area_key}/history` | Lists persisted historical assessments for a normalized `area_key` (e.g., `pt:25.590,85.140`), newest first. | Public read-only (`default` bucket) |
| `GET /flood/sources` | Returns status & freshness for Open-Meteo, unconfigured keyed gauge APIs, ingested providers (`gdacs`, `eonet`, `usgs`), satellite flood extents, and unconfigured DEM/hydrology layers. | Public read-only (`default` bucket) |
| `POST /flood/alerts/evaluate` | Evaluates configurable thresholds (`RESQNET_FLOOD_ALERT_HIGH_THRESHOLD=0.50`, `RESQNET_FLOOD_ALERT_CRITICAL_THRESHOLD=0.75`, `RESQNET_FLOOD_ALERT_MIN_CONFIDENCE=0.45`) with deduplication (`RESQNET_FLOOD_ALERT_DEDUPE_MINUTES=60`) and `AuditEventModel` logging (`flood.alert_evaluated`). Optional `create_draft: true` requires a `corroborated`/`verified` `supporting_incident_id` (`409 Conflict` on unverified/rejected, `404` if missing). `auto_dispatched` is strictly `false`. | Authenticated `coordinator` or `rescue_operator` (`401`/`403`) |
