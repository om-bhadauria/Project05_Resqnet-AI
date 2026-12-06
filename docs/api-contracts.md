# RESQNET AI Initial API Contracts

## Status and conventions

This is the versioned Phase 2 local contract. Health, incident list/detail/create, local login, organization-scoped review queue, incident workflow, incident timeline, read-only weather context, manual official-source refresh, rescue-task endpoints, and the Phase 2A satellite catalog foundation are implemented against a persistent SQLAlchemy repository. All seeded and newly created local records are marked as demo data. Alert endpoints remain proposals only. Examples use placeholder data only.

Phase 2A satellite endpoints are analyst-only and organization-scoped. They expose AOI registration, Copernicus catalog product discovery, acquisition pairing, a processing-job lifecycle, and the result schema. No raster processor, imagery download, or flood-extent computation exists yet; jobs block explicitly rather than producing results. Phase 3 adds analyst-only storage status, per-product storage metadata, and a bounded download endpoint that is unavailable unless a transport is explicitly configured; it enables no live Copernicus download.

- Base path: /api/v1; breaking changes use a new versioned base path.
- Transport: HTTPS in deployed environments and UTF-8 JSON.
- Time: RFC 3339 UTC, for example 2026-10-27T09:00:00Z.
- Location: WGS84 GeoJSON Point coordinates are [longitude, latitude].
- IDs: server-generated opaque UUIDs.
- Lists: cursor pagination using limit and cursor.
- Retries: mutating requests accept Idempotency-Key.
- Correlation: accept/return X-Request-ID.
- Implemented protected endpoints require an `Authorization: Bearer <token>` header. The local Phase 2 authentication interface is documented below; external identity-provider integration remains out of scope.

Success response format:

    { "data": {}, "meta": { "request_id": "uuid", "next_cursor": null } }

Error response format:

    {
      "error": {
        "code": "validation_error",
        "message": "One or more fields are invalid.",
        "details": [{ "field": "location.coordinates", "reason": "must be WGS84 longitude, latitude" }]
      },
      "meta": { "request_id": "uuid" }
    }

Use 400 for malformed JSON, 401 for missing/invalid auth, 403 for authorization denial, 404 for inaccessible/nonexistent resource where safe, 409 for state conflict, 413 for oversized request, 422 for invalid fields, and 429 for rate limits. Never expose internal traces or secrets.

### Abuse, size, and error limits

- The API applies an in-memory, per-client sliding-window rate limit. Login, incident creation, weather context, refresh triggers, and satellite catalog discovery have stricter buckets than general reads. Rejections return 429 with `error.code: "rate_limited"`, a `Retry-After` header, and the request ID.
- Request bodies are capped by `RESQNET_MAX_REQUEST_BYTES` (1 MiB by default). Oversized bodies return 413 with `error.code: "request_too_large"` and are never routed to a handler. The citizen evidence upload (`POST /incidents/{incident_id}/evidence`) uses a separate cap, `RESQNET_EVIDENCE_MAX_BYTES` (5 MiB by default, at most 20 MiB), and the same 413 envelope; JSON routes keep the smaller cap even when the evidence cap is larger.
- CORS accepts only explicit `http`/`https` origins. Wildcard origins are rejected at startup; production requires an explicit origin list.
- Unhandled server errors return 500 with `error.code: "internal_error"` and a request ID. By default the server logs the exception type, method, path, and request ID; full tracebacks are DEBUG-only. Request bodies, headers, credentials, and query strings are never logged.
- Limits are per process. Behind multiple workers the effective limits multiply, and behind a proxy the client address is the proxy unless proxy handling is configured at the server layer. A shared limiter is required before horizontally scaled production use.

## Shared state vocabulary

| Concept | Values / rule |
| --- | --- |
| Information kind | predicted_risk, observed_incident, weather_context, evidence, alert |
| Verification | unverified, under_review, corroborated, verified, rejected |
| Freshness | current, stale, unavailable, with assessed_at or retrieved_at |
| Incident lifecycle | reported, triaged, active, resolved, closed; separate from verification |
| Incident photo evidence | at most one JPEG/PNG per incident; readable only by the reporter who owns the incident; never part of the public projection |
| Alert status | draft, pending_approval, approved, queued, processing, sent, partially_delivered, failed, cancelled |
| Simulation | true persists downstream and makes real SMS delivery ineligible |
| Satellite collection | sentinel-1-grd, sentinel-2-l2a |
| Satellite acquisition status | candidate (metadata-only pairing; not a confirmed flood observation) |
| Satellite job status | queued, running, blocked, failed, cancelled, succeeded |
| Satellite result status | pending, succeeded, failed, blocked |
| Satellite confidence | unassessed, low, medium, high; `unassessed` until a verified processor computes it |
| Satellite storage status | not_stored, queued, downloading, verifying, stored, failed, interrupted, quarantined, cancelled; `stored` requires a verified checksum and atomic finalization, not merely an existing file |
| Satellite result kind | estimated_flood_extent; separate from observed_incident, predicted_risk, weather_context, and citizen reports |

## Proposed endpoints

| Method and path | Purpose | Proposed access |
| --- | --- | --- |
| GET /health | Liveness/readiness without provider details | Implemented local public check |
| GET /version | API and contract version | Proposed |
| POST /auth/login | Exchange local credentials for a signed bearer token | Implemented |
| POST /auth/demo-session | Issue a normal scoped token for the seeded demo operator in local development/test only | Implemented; development/test + demo seeding + loopback client required |
| POST /incidents | Submit an observed incident report | Implemented; citizen token required |
| POST /incidents/{incident_id}/evidence | Attach one camera photo to an incident the caller owns | Implemented; citizen token required; raw image body |
| GET /incidents/{incident_id}/evidence | List the caller's evidence metadata for one owned incident | Implemented; citizen token required |
| GET /incidents/{incident_id}/evidence/{evidence_id}/content | Read the caller's stored evidence bytes | Implemented; citizen token required |
| GET /incidents | Read the public, privacy-reduced incident feed | Implemented local public projection |
| GET /incidents/{incident_id} | Read one public, privacy-reduced incident; rejected reports return 404 | Implemented local public projection |
| GET /incidents/mine | Read the authenticated citizen's own submitted reports, newest first | Implemented; citizen token required |
| GET /incidents/review-queue | Read the caller organization's operational review queue | Implemented; verifier or rescue-operator token required |
| GET /incidents/{incident_id}/timeline | Read combined incident and related rescue-task audit history | Implemented; verifier or rescue-operator token required |
| POST /incidents/{incident_id}/verification | Record a verification transition | Implemented; verifier token required |
| GET /risk/assessments | List synthetic demo risk polygons, optionally filtered by bbox | Implemented local public read-only demo |
| GET /risk/assessments/point | Read-only explainable point flood risk from rainfall, forecast, and eligible public incident evidence | Implemented local public demo heuristic; not validated |
| GET /weather/context | Read provider-attributed rainfall context for a WGS84 point | Implemented local public read-only |
| GET /ingestion/refresh/status | Read the active/latest manual refresh job and cooldown | Implemented public read-only |
| GET /ingestion/refresh | List recent manual refresh jobs | Implemented public read-only |
| POST /ingestion/refresh | Queue a manual refresh of allowlisted official providers | Implemented public trigger with abuse limits; optional `rescue_operator` token records operator audit attribution |
| GET /ingestion/refresh/{job_id} | Read one refresh job's provider progress and totals | Implemented public read-only |
| GET /satellite/provider | Read satellite catalog capability without credentials | Implemented local public read-only |
| POST /satellite/aois | Register an analysis AOI | Implemented; verifier or rescue-operator token required |
| GET /satellite/aois | List organization AOIs | Implemented; verifier or rescue-operator token required |
| GET /satellite/aois/{aoi_id} | Read one organization AOI | Implemented; verifier or rescue-operator token required |
| POST /satellite/discovery | Search the Copernicus catalog for an AOI window and persist metadata | Implemented; verifier or rescue-operator token required |
| GET /satellite/products | List discovered product metadata | Implemented; verifier or rescue-operator token required |
| GET /satellite/products/{product_id} | Read one discovered product | Implemented; verifier or rescue-operator token required |
| GET /satellite/storage | Read storage capacity, readiness, and limits without the absolute root | Implemented; verifier or rescue-operator token required |
| GET /satellite/products/{product_id}/storage | Read one product's storage and integrity state | Implemented; verifier or rescue-operator token required |
| POST /satellite/products/{product_id}/download | Attempt one bounded, checksum-verified product download | Implemented; returns 503 unless a transport is explicitly configured |
| POST /satellite/acquisitions | Pair baseline and event products for later processing | Implemented metadata-only; verifier or rescue-operator token required |
| GET /satellite/acquisitions | List acquisitions | Implemented; verifier or rescue-operator token required |
| GET /satellite/acquisitions/{acquisition_id} | Read one acquisition | Implemented; verifier or rescue-operator token required |
| POST /satellite/jobs | Queue a processing job | Implemented; no processor configured |
| GET /satellite/jobs | List processing jobs | Implemented; verifier or rescue-operator token required |
| GET /satellite/jobs/{job_id} | Read one processing job | Implemented; verifier or rescue-operator token required |
| POST /satellite/jobs/{job_id}/start | Attempt to start a queued job | Implemented; blocks safely without a processor |
| POST /satellite/jobs/{job_id}/cancel | Cancel a queued, running, or blocked job | Implemented; verifier or rescue-operator token required |
| GET /satellite/jobs/{job_id}/audit | Read job audit entries | Implemented; verifier or rescue-operator token required |
| GET /satellite/results | List analysis results | Implemented; empty until a processor exists |
| GET /satellite/results/{result_id} | Read one analysis result and extents | Implemented; verifier or rescue-operator token required |
| GET /alerts | List scope-filtered alerts | Public/authorized |
| POST /alerts | Create an alert draft only | Operator or Coordinator |
| POST /alerts/{alert_id}/approve | Approve a supported alert | Coordinator or Administrator |
| POST /alerts/{alert_id}/dispatch | Dispatch an approved alert to targeted recipients | Operator or Coordinator |
| GET /alerts/{alert_id}/deliveries | Read delivery stats and attempts (contact-masked) | Operator or Coordinator |
| POST /alerts/{alert_id}/retry | Retry failed delivery attempts (MAX_DELIVERY_RETRIES=3) | Operator or Coordinator |
| GET /events | List global disaster events (bbox, hazard, severity, provider_id, country) | Public read-only |
| PATCH /incidents/{incident_id}/observed-status | Record an observed-status transition | Implemented; verifier or rescue-operator token required |
| GET /incidents/{incident_id}/audit | Read incident audit entries | Implemented; verifier or rescue-operator token required |
| GET /rescue-teams | List organization-scoped demo teams | Implemented; rescue-operator token required |
| GET /rescue-tasks | List organization-scoped rescue tasks | Implemented; rescue-operator token required |
| POST /rescue-tasks | Create a rescue task | Implemented; rescue-operator token required |
| POST /rescue-tasks/{task_id}/assignments | Assign or reassign a team | Implemented; rescue-operator token required |
| GET /rescue-tasks/{task_id}/assignments | Read persistent assignment history | Implemented; rescue-operator token required |
| PATCH /rescue-tasks/{task_id}/status | Change task state with audit reason | Implemented; rescue-operator token required |
| GET /rescue-tasks/{task_id}/audit | Read task audit entries | Implemented; rescue-operator token required |

## Endpoint details

### POST /api/v1/auth/demo-session

A local-demo convenience for the Rescue Command Center. It accepts no body and no password. It resolves only the fixed seeded operator (`operator@demo.resqnet.local`, role `rescue_operator`, seeded demo organization) and returns the same signed bearer token contract as `/auth/login`, plus `demo_session: true`.

It is not an authorization bypass and does not disable checks: every downstream route still requires the token and still enforces role and organization scope. For example, the demo operator token receives `403` from the verifier-only verification route. The route fails closed with `403` unless **all** of the following hold: `RESQNET_DEMO_AUTO_LOGIN` is true (default: true for `development`/`test`, false otherwise), demo seeding is enabled, the environment is `development` or `test`, and the request peer is loopback (`127.0.0.1`, `::1`, `localhost`, or the test client). Production rejects demo seeding, so the route cannot be enabled there. Returns `404` if the seeded operator is absent.

### POST /api/v1/incidents

Creates an **observed report**, not verified fact. Requires a citizen bearer token. The server derives the reporter organization, sets verification_status to unverified, and records source/provenance. Clients cannot set lifecycle, risk, verification, organization, or demo markers. Accepts optional WGS84 GPS coordinates (`latitude` between -90 and 90, `longitude` between -180 and 180), which must both be supplied if either is present.

The backend applies its own incident classification rather than trusting the client. A successful authenticated submission through this route is an **operational** record (`is_demo: false`, source `citizen_report`). Demo fixtures are written directly by the seed routine and never pass through this endpoint, so the Live/Demo boundary is not a client flag.

```json
{
  "category": "urban_waterlogging",
  "observed_at": "2026-10-27T08:45:00Z",
  "description": "Water reported across the road.",
  "location_text": "Near the east underpass",
  "latitude": 12.9716,
  "longitude": 77.5946
}
```

Return 201 Created with incident ID, lifecycle status reported, verification status unverified, source, created time, and visibility-safe location. Raw storage URLs are not accepted; a photo is attached afterwards through `POST /incidents/{incident_id}/evidence`. This authenticated response is the reporter's own record; it is not the public projection described below. A repeated identical submission (same reporter, organization, category, description, location, and coordinates) inside the five-minute duplicate window returns 409 with `code: "duplicate_submission"` instead of creating a second operational incident. Invalid payloads return 422 with the structured `validation_error` envelope; client-supplied `is_demo` is rejected rather than honored.

Submitting an incident never uploads evidence by itself. The client may retry the evidence upload against the returned reference; it must not resubmit the incident to retry a photo, because a repeated submission creates a second report (or is rejected as a duplicate).

### GET /api/v1/incidents and GET /api/v1/incidents/{incident_id}

Both routes are public and return a dedicated `PublicIncidentResponse` projection; the internal incident model is never serialized directly. The feed accepts the optional `bbox` query described under Phase 2 workflow rules. The public feed is citywide and is **not** organization-scoped; organization scoping applies only to authorized operational routes.

```json
{
  "id": "10000000-0000-4000-8000-000000000001",
  "category": "flood",
  "summary": "Verified flood observation in the local demo area.",
  "location": {
    "label": "Riverside Ward 4 (demo area)",
    "latitude": 12.972,
    "longitude": 77.595,
    "precision": "approximate",
    "precision_meters": 110
  },
  "observed_at": "2026-10-27T07:30:00Z",
  "reported_at": "2026-10-27T07:35:00Z",
  "observed_status": "active",
  "estimated_risk": "high",
  "verification_status": "verified",
  "is_demo": true,
  "data_classification": "demo"
}
```

Privacy rules:

- The projection never contains `description`, `source`, `reporter_user_id`, `organization_id`, or stored geometry such as `location_wkt`.
- Public `location.label` values are always server-generated and never echo citizen-supplied or stored location text, regardless of `verification_status`.
- `unverified` and `under_review` reports use a generic summary and label that do not echo citizen free text, and coordinates rounded to two decimal degrees (`precision: "coarse"`, about 1.1 km).
- `corroborated` and `verified` reports use a generic server-generated label that identifies only the category and review state, and coordinates rounded to three decimal degrees (`precision: "approximate"`, about 110 m). Exact stored coordinates and the original stored location label remain available only on authorized organization-scoped routes.
- Reports without stored coordinates return `latitude: null`, `longitude: null`, `precision: "unavailable"`, and `precision_meters: null`.
- `rejected` reports are excluded from the public feed and return 404 from public detail. They remain visible with full internal fields in the caller organization's review queue.
- Verification status, observed status, estimated risk, and the `is_demo`/`data_classification` marker remain separate fields.
- The optional `bbox` filter is applied to the published approximate coordinates, never to stored coordinates, so probing with narrow bounding boxes cannot recover a more precise location than the response itself discloses.
- All public timestamps are timezone-aware ISO 8601 values with `Z` or an explicit offset.

The machine-readable schema is `shared/contracts/public_incident.v1.json`.

Known limitations of this boundary:

- The projection reduces precision but does not provide k-anonymity or differential privacy; a rounded point can still be identifying in sparsely reported areas.
- Coordinates are rounded rather than displaced, so repeated observations of the same location remain linkable across records.
- Summaries are server-generated text; they intentionally discard reporter narrative rather than attempting redaction.
- There is no public evidence or photo endpoint. Photo evidence is attached to an incident through authenticated, owner-scoped routes only; it is never part of the public projection described here.
- Public `bbox` filtering runs in application code over the projected list because SQLite cannot express the mixed 2/3-decimal rounding portably. This is acceptable at demo scale but needs a precision-safe spatial index before production.
- Rate limiting and abuse controls on the public feed are the existing backend-wide controls, not a per-endpoint privacy control.

### GET /api/v1/incidents/mine

Returns the authenticated citizen's own report history. It is the only citizen-scoped history route and requires a citizen bearer token.

Ownership and tenant scope are derived exclusively from the verified server-side user record: an incident is returned only when both its `organization_id` and `reporter_user_id` match the token's user. Any `user_id`, `reporter_user_id`, or `organization_id` supplied in the query string is ignored, so it cannot widen or redirect the result. Request bodies are not read.

Pagination is bounded and deterministic:

- `limit` defaults to 20 and must be between 1 and 100.
- `offset` defaults to 0 and must be between 0 and 100000.
- Ordering is `reported_at` descending, with incident ID descending as the tie-breaker.
- The envelope is `{"data": [IncidentResponse, ...], "meta": {"request_id", "limit", "offset", "count", "total"}}`. Each record uses the full incident response contract already returned by authenticated operational routes, including description, the stored location label, nullable coordinates, observed status, estimated risk, verification status, source, and `is_demo`.
- An account with no reports receives `200` with `data: []`, `count: 0`, and `total: 0`; an empty history is not an error.

Records created through `POST /incidents` always store the authenticated actor as `reporter_user_id`. Seeded fixtures and any legacy rows with a null reporter are excluded from this route; the backend does not infer or backfill historical ownership. The public feed is never used to build this history.

### Incident photo evidence

A citizen can attach at most **one** photo to an incident they own. Evidence is a separate observed-media record: it is not verification, not a confirmed incident, and it never changes the incident's verification or lifecycle fields. Photo evidence is available only in Live mode; the Demo build requests no location or camera permission and sends nothing.

All three routes require a citizen bearer token and re-check ownership on the server. An incident is addressable only when both its `organization_id` and `reporter_user_id` match the token's user; a non-owned or nonexistent identifier is indistinguishable and returns **404**. No client-supplied owner, organization, filename, path, or media type is trusted.

**POST /api/v1/incidents/{incident_id}/evidence** — body is the raw image bytes (no multipart parser). The declared `Content-Type` is a claim only:

- Accepted declarations are `image/jpeg`, `image/png`, or `application/octet-stream` (an undeclared binary body). Any other declared type returns **422** `evidence_invalid`.
- The stored media type is derived from the bytes: JPEG requires a valid `FFD8…FFD9` structure with a readable SOF frame header; PNG requires the PNG signature, a 13-byte IHDR chunk, and a terminating IEND. If a specific image type is declared, it must match the detected structure.
- Dimensions must be positive, at most 12,000 px per side, and at most 40,000,000 pixels.
- Photographic metadata is removed before storage without re-encoding pixels: JPEG APP1 (Exif/XMP), APP3–APP13, APP15, and COM segments, plus PNG `eXIf`, `tEXt`, `zTXt`, `iTXt`, and `tIME` chunks. APP0 (JFIF), APP2 (ICC), and APP14 (Adobe) are retained for correct rendering. The stored byte size and SHA-256 describe the sanitized file.
- The body must be non-empty and no larger than `RESQNET_EVIDENCE_MAX_BYTES` (default 5 MiB; startup rejects values above 20 MiB). Oversized requests are rejected at the middleware boundary.
- The response is **201** with the evidence record. A second upload for the same incident returns **409** `evidence_exists` with `details: [{"field": "evidence_id", "reason": "<existing id>"}]`; the client can fetch the existing record instead of treating the retry as a failure.

Successful response data:

```json
{
  "id": "50000000-0000-4000-8000-000000000001",
  "incident_id": "10000000-0000-4000-8000-000000000001",
  "media_type": "image/jpeg",
  "byte_size": 284311,
  "uploaded_at": "2026-11-03T09:12:00Z",
  "content_url": "/api/v1/incidents/10000000-0000-4000-8000-000000000001/evidence/50000000-0000-4000-8000-000000000001/content"
}
```

`content_url` is an authenticated route, not a public or static URL. Responses never contain the storage root, relative storage path, client filename, original metadata, or checksum.

Storage and failure behaviour:

- Files are written through the existing private `StorageService` under `evidence/<incident UUID>/<evidence UUID>.(jpg|png)` beneath the approved storage root. Paths are generated only from server UUIDs; client text never becomes a path, and an existing file is never overwritten.
- The stored SHA-256 and byte size are verified during the atomic write and re-verified on every read. A checksum or size mismatch returns a bounded storage error rather than serving altered bytes.
- The database row is written only after the file is safely stored. If the row write is rejected, the just-written file is removed; a failed upload leaves neither a row nor a claim of stored evidence.
- Evidence requires storage to be enabled and its root to exist. Disabled or unusable storage returns **503** `storage_unavailable`; capacity refusals return **507** `insufficient_storage`. No response exposes the absolute root or internal paths.
- Each successful upload writes an organization-scoped `incident.evidence_uploaded` audit event with the evidence ID, media type, byte size, and SHA-256.

**GET /api/v1/incidents/{incident_id}/evidence** — returns `{"data": [EvidenceResponse, ...], "meta": {"request_id"}}`. At most one record is returned; an incident with no evidence is `200` with `data: []`, not an error.

**GET /api/v1/incidents/{incident_id}/evidence/{evidence_id}/content** — returns the raw bytes with the stored media type and the headers `Cache-Control: private, no-store`, `Content-Disposition: inline; filename="evidence-<evidence_id>.<ext>"`, and `X-Content-Type-Options: nosniff`. The evidence ID must belong to the named incident and to the caller. Missing files, altered files, and cross-owner identifiers are not served.

Error summary:

| Status | `error.code` | Meaning |
| --- | --- | --- |
| 401 | `unauthorized` | Missing or invalid bearer token. |
| 403 | `forbidden` | The token's role is not `citizen`. |
| 404 | `not_found` | Incident or evidence absent, not owned by the caller, or the stored file is missing. |
| 409 | `evidence_exists` | The incident already has one stored photo. |
| 413 | `request_too_large` / `evidence_too_large` | Body exceeds the upload cap; the middleware rejects before routing, and a body that passed the cap but exceeds the validated image limit is reported as `evidence_too_large`. |
| 422 | `evidence_invalid` | Empty body, unsupported or mismatched type, malformed/incomplete image, or excessive dimensions. |
| 429 | `rate_limited` | The evidence upload bucket (default 12 per 60 s) was exceeded; includes `Retry-After`. |
| 503 | `storage_unavailable` | Storage is disabled or the root is missing/unusable. |
| 507 | `insufficient_storage` | The write would exceed the configured quota or reserve. |
| 500 | `storage_error` | A bounded generic storage failure, including a read-time checksum or size mismatch; no path or credential detail is returned. |

There is still **no public evidence or photo endpoint**. The public incident projection never includes evidence, and the response above is limited to the authenticated reporter.

### GET /api/v1/incidents/review-queue

Returns incidents belonging to the authenticated verifier's or rescue operator's organization. This endpoint is the operational queue; it is not the public incident feed. Both roles require a bearer token, and records from other organizations are never returned. The response uses the incident-list envelope and includes ID, category, description, the original stored location label, nullable WGS84 coordinates, observed status, estimated risk, verification status, source, and the `is_demo`/`data_classification` pair.

Optional queue filters are server-side and additive: `verification_status`, `observed_status`, `estimated_risk`, `record_mode` (`operational` or `demo`), `history` (`active` or `historical`), and `q` for a bounded text search over the organization's records. The main website console and rescue dashboard both use this route; neither builds a local operational record.

### GET /api/v1/incidents/{incident_id}/timeline

Returns a chronological, read-only audit history for one incident within the caller's organization. Available to verifier and rescue-operator roles. The timeline includes incident audit events and audit events for rescue tasks linked to that incident, including task creation, team assignment/reassignment, and task-status changes.

```json
{
  "id": "80000000-0000-4000-8000-000000000001",
  "occurred_at": "2026-10-27T09:15:00Z",
  "entity_type": "rescue_task",
  "entity_id": "90000000-0000-4000-8000-000000000001",
  "action": "rescue_task.assigned",
  "actor_user_id": "40000000-0000-4000-8000-000000000003",
  "reason": "Initial simulated allocation.",
  "details": { "from_team_id": "", "to_team_id": "30000000-0000-4000-8000-000000000001" },
  "task_title": "Demo coordination: Central Underpass (demo area)",
  "task_status": "assigned",
  "team_name": "Delta-07",
  "previous_team_name": null
}
```

Incident events leave `task_title`, `task_status`, `team_name`, and `previous_team_name` null. A cross-organization or nonexistent incident returns 404; a citizen or unauthenticated caller is denied.

### GET /api/v1/risk/assessments

Returns the existing synthetic demo risk polygon `FeatureCollection`. The optional `bbox=min_lon,min_lat,max_lon,max_lat` filter is unchanged. This endpoint remains an offline demo: the four static polygons are not live predictions and are not derived from weather or incident data.

Milestone 1 adds `factors` and `inputs` to every assessment's properties additively. Static polygons serialize `factors: []` and `inputs: null`; existing clients that ignore unknown fields continue to work.

### GET /api/v1/risk/assessments/point

Returns a read-only, explainable flood-risk heuristic for one WGS84 point. The endpoint is public because it reads only the public incident projection and read-only weather context; it never exposes stored incident coordinates, descriptions, labels, reporter linkage, or incident IDs. It performs no database writes, persists no assessment, and triggers no notification.

Query parameters: required `latitude` (-90 to 90) and `longitude` (-180 to 180). Missing, out-of-range, NaN, or infinite values return 422 `validation_error`.

The response uses the risk-assessment envelope and a one-feature `FeatureCollection`. Geometry is a synthetic square cell of ±0.005° (about 1 km) centered on the queried point; it is display-only and is not an incident footprint or a flood boundary. `depth_estimate_cm` is always `null`, `is_demo` is always `true`, and `method_version` is `flood-rules-v0.1`.

Scoring is a documented heuristic, not a machine-learning model and not a validated flood model:

| Component | Nominal weight | Normalization |
| --- | --- | --- |
| `current_rainfall` | 0.40 | `min(current precipitation_mm / 10, 1)` |
| `forecast_rainfall` | 0.25 | `min(forecast precipitation_sum_mm / 30, 1)` |
| `incident_evidence` | 0.35 | `min((0.5 × verified + 0.3 × corroborated + 0.1 × under_review) / 0.5, 1)` |

Weights are renormalized over usable components only. For each factor, `contribution = normalized_value × weight`, and contributions sum to `score` (within rounding). `weight` is the effective weight after renormalization. Thresholds: `lower` below 0.35, `elevated` from 0.35 to below 0.65, and `high` at or above 0.65.

Input rules:

- Current rainfall and forecast values are provider model data from the weather service. They are used only when weather status is `available` and freshness is `current`; stale or unavailable weather is recorded in `factors` with `available: false` and excluded from the score.
- Incident evidence is built only from the privacy-reduced public projection. Reports must be within 2 km of the published approximate point and have a server `reported_at` within the last 180 minutes and not in the future. Citizen `observed_at` is not used for eligibility.
- `under_review`, `corroborated`, and `verified` reports are eligible at the weights above. `unverified` reports are counted in `inputs.unverified_incident_count` but excluded from scoring. `rejected` reports are not part of the public projection.
- If no component is usable, the result is `risk_level: "unknown"`, `score: 0.0`, `freshness: "unavailable"`, and a note that unknown is not low risk. Absence of reports is never treated as evidence of safety.
- Overall `freshness` is `current` when current weather was used, `stale` when the score relies only on incident evidence or excluded stale weather, and `unavailable` when nothing was usable.
- `confidence` describes input completeness, not accuracy. It is `medium` only when current weather is combined with forecast or incident evidence; otherwise it is `low`. Milestone 1 never emits `high`.

Example response properties (abridged):

```json
{
  "id": "risk-point-12.97500-77.59800",
  "risk_level": "elevated",
  "score": 0.45,
  "confidence": "medium",
  "depth_estimate_cm": null,
  "freshness": "current",
  "method_version": "flood-rules-v0.1",
  "is_demo": true,
  "factors": [
    {
      "name": "current_rainfall",
      "available": true,
      "raw_value": 1.25,
      "unit": "mm",
      "normalized_value": 0.125,
      "weight": 0.4,
      "contribution": 0.05,
      "source": "open_meteo:model_current",
      "freshness": "current"
    }
  ],
  "inputs": {
    "weather_status": "available",
    "weather_freshness": "current",
    "weather_provider": "open_meteo",
    "incident_count": 3,
    "unverified_incident_count": 1,
    "incident_radius_km": 2.0,
    "incident_lookback_minutes": 180,
    "demo_inputs": true
  }
}
```

The full schema is `shared/contracts/risk_assessment.v1.json`.

Known limitations of this heuristic:

- Weights, saturation values, and thresholds are hand-chosen for a first testable milestone. They are not calibrated against observed flooding and have no measured accuracy or precision.
- The incident saturation reference (one verified report) is a calibration choice, not an evidentiary standard.
- Distances use the public approximate coordinates, so evidence eligibility inherits that rounding. Incident evidence within 2 km is aggregate and does not identify or locate a report.
- Provider model rainfall is point-based and may not represent street-level conditions. Stale or unavailable weather becomes missing input, not low risk.
- The synthetic cell and `is_demo: true` marker remain display aids. Lower risk, unknown risk, or missing data must never be presented as an area being safe.

### GET /api/v1/weather/context

Returns read-only rainfall context for one WGS84 point from a server-side provider adapter (Open-Meteo by default). This endpoint is public, performs no database writes, and is not linked to incidents, verification, risk polygons, alerts, or dispatch.

Query parameters: `latitude` (-90 to 90) and `longitude` (-180 to 180), both required. Missing, out-of-range, NaN, or infinite values return 422 `validation_error`.

Weather values are **provider model data**, not rain-gauge observations. `current` is labelled `model_current` and `forecast` is labelled `model_forecast`; neither value is an observed rainfall measurement. Rainfall context alone does not prove flooding and does not determine an official risk level.

Successful provider responses are cached server-side for a short TTL (default 60 seconds, at most 128 entries) keyed by coordinates rounded to three decimal places (about 110 m). A cache hit reuses the original provider payload and `retrieved_at`, recomputes freshness, and reports `cache.status: "hit"` with `cached_at`, `ttl_seconds`, and `age_seconds`. Unavailable responses are never cached, so provider recovery is not masked. The cache and rate limiter are in-process, per worker.

```json
{
  "data": {
    "status": "available",
    "reason": null,
    "message": "Weather context is available from provider model data.",
    "location": { "latitude": 12.975, "longitude": 77.598 },
    "units": { "precipitation": "mm", "probability": "percent" },
    "current": {
      "time": "2026-10-28T08:55:00Z",
      "precipitation_mm": 1.2,
      "rain_mm": 1.0,
      "showers_mm": 0.2,
      "data_kind": "model_current",
      "note": "Provider model current conditions; not a rain-gauge observation."
    },
    "forecast": {
      "start": "2026-10-28T09:00:00Z",
      "end": "2026-10-28T15:00:00Z",
      "precipitation_sum_mm": 6.0,
      "max_probability_percent": 60,
      "data_kind": "model_forecast",
      "note": "Provider model forecast; not an observed rainfall measurement."
    },
    "retrieved_at": "2026-10-28T09:00:00Z",
    "freshness": "current",
    "stale_after_minutes": 60,
    "retry_after_seconds": null,
    "cache": {
      "status": "hit",
      "cached_at": "2026-10-28T09:00:00Z",
      "ttl_seconds": 60,
      "age_seconds": 12.4,
      "key_precision_decimals": 3
    },
    "provenance": {
      "provider": "open_meteo",
      "provider_url": "https://open-meteo.com/",
      "attribution": "Weather data by Open-Meteo.com",
      "license": "CC BY 4.0",
      "retrieval": "backend_adapter",
      "is_demo": false
    },
    "limitations": [
      "Weather values are model-derived context from the configured provider, not rain-gauge observations."
    ]
  },
  "meta": { "request_id": "uuid" }
}
```

Failure behavior:

- Provider timeout, unreachability, rate limiting, or a malformed payload returns **200** with `status: "unavailable"`, `freshness: "unavailable"`, and a `reason` of `timeout`, `rate_limited`, `provider_error`, or `invalid_response`. An explicitly disabled provider returns `reason: "disabled"`.
- Unavailable responses keep `provenance` and `limitations`, omit `current` and `forecast`, and must not be interpreted as confirming or ruling out flooding.
- A rate-limited response may include `retry_after_seconds`. Provider keys, if ever required, remain server-side and are never returned or logged.
- `cache` is `null` when caching is disabled. On an unavailable response it reports `status: "bypass"` and nothing is stored.
- `freshness: "stale"` means provider data is older than `stale_after_minutes`; the values remain visible with the stale marker.
- Weather unavailability never removes, hides, or modifies incident pins or simulated risk polygons.

The machine-readable schema is `shared/contracts/weather_context.v1.json`.

### Official data sources (`GET /api/v1/sources`)

`GET /api/v1/sources` lists registered external disaster feed providers (`gdacs`, `eonet`, `usgs`) with registry metadata, timestamps, ingested record counters, error categories, and normalized availability status (`healthy`, `degraded`, `unavailable`, `disabled`, `unknown`). Each record includes `freshness` (`current`, `stale`, `unknown`), `status`, `last_received_records`, `last_accepted_records`, `last_inserted_records` (present when `last_accepted_records`, `last_updated_records`, and `last_duplicate_records` are recorded), `last_updated_records`, `last_duplicate_records`, `last_rejected_records`, and `last_error_category`. Machine-readable contract: `shared/contracts/source_registry.v1.json`.

### Manual official-source refresh

Four endpoints expose an explicit manual refresh of the Phase 1B provider adapters (GDACS, NASA EONET, USGS). All four Data Sources endpoints are publicly accessible so the Main Dashboard can display provider health, inspect active/recent runs, and trigger a bounded manual refresh without requiring operator sign-in. They perform no scheduled or automatic ingestion and accept only code-registered provider identifiers (`gdacs`, `eonet`, `usgs`). No URL, command, adapter module, feed configuration, credential, or user-supplied code is accepted. An optional bearer token, when supplied, must still be a valid `rescue_operator` session (`401`/`403` otherwise); accepted triggers write a sanitized audit event recording `access_scope` (`"public"` or `"authenticated"`), actor metadata when authenticated, requested providers, job identifier, and final outcome.

- **POST /api/v1/ingestion/refresh** — optional JSON body `{"providers": ["gdacs"]}` capped at 4,096 bytes (`413` if exceeded). Omitting the body or sending `{}` refreshes every registered provider. Unknown, duplicated, oversized (`>3` items), or empty provider lists return `422`; extra fields are rejected. Returns **202** immediately with the queued job and never waits for provider feeds. The work runs in a background worker sequentially across requested providers through `IngestionService` (with batch duplicate/update optimization, content hashing, idempotency, cross-provider similarity flagging, and provider failure isolation).
- **GET /api/v1/ingestion/refresh/{job_id}** — poll one job. Unknown IDs return `404`.
- **GET /api/v1/ingestion/refresh** — list jobs, newest first; `limit` 1–100 and `offset` 0–10000.
- **GET /api/v1/ingestion/refresh/status** — cheap pre-flight returning `mode: "manual"`, `allowed_providers`, `active_job`, `latest_job`, `cooldown_active`, `cooldown_retry_after_seconds`, and `cooldown_until`. It never creates a job.

Job status is `queued`, `running`, `succeeded`, `partial`, `failed`, or `interrupted`. A job is `succeeded` only when every requested provider succeeded. `partial` means at least one provider failed or partially succeeded while at least one produced a usable result. `failed` means no provider produced a usable result, including a worker that stopped before every provider reached a terminal state. `interrupted` means a server restart closed the job; unfinished providers are marked failed and the job is not resumed.

```json
{
  "data": {
    "id": "1c3d0a8e-9c4f-4f3e-8f0b-2b6c5f7a9d10",
    "status": "queued",
    "trigger": "manual",
    "requested_providers": ["usgs"],
    "providers": [
      {
        "provider_id": "usgs",
        "status": "pending",
        "received": 0,
        "accepted": 0,
        "rejected": 0,
        "inserted": 0,
        "updated": 0,
        "duplicates": 0,
        "error_category": null,
        "error_detail": null,
        "started_at": null,
        "finished_at": null
      }
    ],
    "totals": {
      "providers_total": 1,
      "providers_completed": 0,
      "providers_succeeded": 0,
      "providers_failed": 0,
      "received": 0,
      "accepted": 0,
      "rejected": 0,
      "inserted": 0,
      "updated": 0,
      "duplicates": 0
    },
    "requested_at": "2026-10-30T18:31:00Z",
    "started_at": null,
    "finished_at": null,
    "cooldown_until": null,
    "error_category": null,
    "error_detail": null
  },
  "meta": { "request_id": "uuid" }
}
```

Counters: `received` is the provider payload count; `accepted` is `inserted + updated + duplicates`; `rejected` is the validated-out count; `inserted` and `updated` are writes; `duplicates` is an existing event whose content did not change. A duplicate is not an error and does not count as new data. Failure of one provider never deletes prior events and never hides another provider's success.

Additional error behavior:

| Status | `error.code` | Meaning |
| --- | --- | --- |
| 409 | `refresh_in_progress` | Another job is queued or running; `details` may carry its `job_id`. |
| 413 | `request_too_large` | Trigger payload exceeds `RESQNET_REFRESH_BODY_MAX_BYTES` (default 4,096 bytes). |
| 429 | `refresh_cooldown` | Post-run cooldown (`RESQNET_REFRESH_COOLDOWN_SECONDS`, default 30 s); includes `Retry-After`. |
| 429 | `rate_limited` | Per-client trigger bucket (`RESQNET_RATE_LIMIT_REFRESH_REQUESTS`, default 3 per 60 s), read bucket (`RESQNET_RATE_LIMIT_REFRESH_READ_REQUESTS`, default 60 per 60 s), or DB-backed global rolling trigger cap (`RESQNET_REFRESH_GLOBAL_MAX_REQUESTS`, default 10 per `900 s`); includes `Retry-After`. |
| 422 | `validation_error` | Invalid provider list, extra fields, or malformed job ID. |
| 503 | `refresh_unavailable` | The job table is missing or the service is not configured. |

Single-flight (`active_key = "global"`) and the global rolling trigger window are enforced by the database, not only by the process. `GET /status` returns `cooldown_active`, `cooldown_retry_after_seconds`, and `cooldown_until`; cooldown is global across all providers. Handling `interrupted` requires a new explicit refresh. There is no automatic retry, cron, or polling loop. GDACS fetches its official public REST GeoJSON feed (`events4app`) with RSS 2.0 XML parser compatibility and explicitly marks HTML/anti-bot interstitial responses as `unavailable` rather than malformed XML.

Response payloads contain no provider feed URLs, response bodies, headers, client addresses, credentials, or stack traces. A provider `error_detail` is a bounded, sanitized sentence. Job rows persist operational metadata only.

Per-client middleware buckets (`rate_limit_refresh_requests` and `rate_limit_refresh_read_requests`) remain process-local and proxy-client-IP-bound unless trusted proxy headers are terminated upstream, whereas database single-flight, post-run cooldown, and the DB-backed global rolling window coordinate across processes sharing the database. Protected operational actions (citizen incident verification, review queues, rescue tasks, alert workflows, and analyst satellite workflows) remain strictly authenticated and role-enforced.

### Satellite intelligence foundation (Phase 2A)

These endpoints form an isolated analyst domain. They never create or modify incidents, official disaster events, risk assessments, weather context, rescue tasks, or alerts. Satellite analysis output is an **estimated flood extent**, never an observed incident and never a verification decision. All endpoints except `GET /satellite/provider` require a `verifier` or `rescue_operator` token and are scoped to the caller's organization. Cross-organization IDs return **404**.

`GET /api/v1/satellite/provider` is public and read-only. The legacy fields remain `provider`, `enabled`, `configuration` (`disabled`, `configured`, `missing_credentials`), supported `collections`, `download_enabled: false`, `processing_enabled: false`, and bounded `limitations`. Phase 2B.2B adds a `providers` list describing every registered provider independently: `provider`, `display_name`, `selected`, `registered`, `discovery_implemented`, `discovery_configured`, `authentication_required`, `authentication_verified`, `asset_access_implemented`, `download_implemented`, `processing_available`, `readiness`, `collections`, `unavailable_reason`, and `limitations`. `readiness` is one of `not_implemented`, `not_configured`, or `configured_not_verified`; there is no `healthy` state because this phase performs no live verification. `copernicus_cdse` and `asf` are registered discovery providers; `mpc` is registered as not implemented. Registration never implies authentication, asset access, download readiness, or processing. The response never returns credentials, tokens, catalog payloads, download URLs, or signed asset URLs. `download_enabled: false` remains a capability statement: Phase 3 storage exists, but no live download transport is shipped or enabled by default.

Selecting ASF (`RESQNET_SATELLITE_PROVIDER=asf`) enables public Sentinel-1 GRD catalog discovery only. It sends no credential, requires no Earthdata Login, and cannot download a product. Selecting CDSE keeps the existing OAuth behavior. MPC is not selectable in Phase 2B.2B.

#### AOIs

`POST /api/v1/satellite/aois` registers a single-ring GeoJSON Polygon. The server validates closure, coordinate ranges, a position count between 4 and 500, at least three distinct positions, and an envelope area between 0.01 and 20,000 km². Self-intersection and antimeridian crossing are **not** detected in Phase 2A and must be reviewed before production use. The server computes `bbox`, `centroid`, and `area_km2`; clients cannot supply them. Names are unique per organization. `GET /aois` and `GET /aois/{aoi_id}` list and read the caller's AOIs with `limit` 1–200 and `offset` ≥ 0.

```json
{
  "name": "Riverside monitoring zone",
  "description": "Demo analytical AOI; not an incident boundary.",
  "geometry": {
    "type": "Polygon",
    "coordinates": [[[77.55, 12.94], [77.63, 12.94], [77.63, 13.00], [77.55, 13.00], [77.55, 12.94]]]
  }
}
```

#### Catalog discovery

`POST /api/v1/satellite/discovery` searches the configured Copernicus Data Space catalog for one AOI. Body: `aoi_id`, ISO 8601 `start` and `end` with timezone offsets, `collections` (one or both, no duplicates), and `limit` 1–100. The window must be positive and at most 120 days. The effective result count is also capped by `RESQNET_SATELLITE_MAX_RESULTS` (default 100, maximum 200); an ungranted request above that cap returns **422**.

Discovery stores provider metadata only. It performs no imagery download and no pixel inspection. Products are deduplicated on `(organization, provider, provider_product_id)`. Response fields: `aoi_id`, `provider`, `collections`, `window_start`, `window_end`, `requested_limit`, `returned_count`, `created_count`, `updated_count`, `unchanged_count`, `skipped_count`, `truncated`, `discovered_at`, `products`, and `limitations`. `skipped_count` counts provider features that lacked a usable identifier, time, or footprint. `truncated` is true when the provider reported more matches than were requested. Discovered metadata is untrusted provider input and is normalized, not executed.

Product fields include `provider_product_id`, `collection`, `mission`, `product_type`, `platform`, `instrument`, `acquired_at`, `bbox`, `footprint`, `polarisation`, `orbit_direction`, `relative_orbit`, `size_bytes`, `online`, `cloud_cover_percent`, and bounded `provider_metadata`. A product is **not** evidence of flooding. `GET /satellite/products` supports `collection`, `start`, `end`, `limit`, and `offset`; time filters require a timezone offset.

#### Acquisitions

`POST /api/v1/satellite/acquisitions` pairs a baseline and event product for an AOI, with a required `reason`. Both products must be owned by the caller's organization, intersect the AOI bounding box, belong to the same collection, differ, and be no more than 90 days apart; the event product must be later than the baseline. The pair is stored with status `candidate` and quality flags `metadata_only_validation`, `no_pixel_quality_check`, and `no_terrain_or_water_mask_check`. `time_gap_hours` is derived by the server. Creating an acquisition does **not** imply that either scene is usable or that change detection has run. Read routes support `aoi_id`, `limit`, and `offset`.

#### Processing jobs

`POST /api/v1/satellite/jobs` queues a job for an acquisition with free-form scalar `parameters` (at most 32 lower_snake_case keys, scalar values, finite numbers, strings ≤ 200 characters) and a required `reason`. The server fixes `algorithm` and `method_version` (`sar-change`, `sar-change-v0.1`); clients cannot override them. Duplicate active jobs for the same acquisition are rejected.

`POST /satellite/jobs/{job_id}/start` requires `{"reason": "..."}`. Because no raster processor is configured in Phase 2A, a queued job transitions to `blocked` with `error_category: "processor_unavailable"` and produces **no** result or extent. If a processor is later configured, `running` must be followed by either a persisted result for that job or a `failed` transition; a processor that returns without writing a result is marked `failed` with `missing_result`. `POST /cancel` is legal from `queued`, `running`, or `blocked`. `GET /jobs` supports `acquisition_id`, `status`, `limit`, and `offset`. `GET /jobs/{job_id}/audit` returns organization-scoped audit entries with action, reason, actor, and bounded details.

Job status transitions:

    queued   -> running | blocked | cancelled
    running  -> succeeded | failed | cancelled
    blocked  -> cancelled
    succeeded | failed | cancelled -> terminal

#### Results and extents

`GET /satellite/results` and `GET /satellite/results/{result_id}` return the persisted result schema. In Phase 2A the list is empty because no processor exists. A result row, when a future verified processor creates one, must carry: `job_id`, `aoi_id`, `acquisition_id`, `method_version`, `algorithm`, `parameters`, baseline and event product IDs, `computed_at`, `extent_area_km2`, `flood_pixel_count`, `valid_pixel_count`, `no_data_pixel_count`, `confidence`, `quality`, `limitations`, `error_category`, `error_detail`, `is_demo`, and `provenance`. Provenance includes provider, provider URL, attribution, license, retrieval mode, and both product IDs. Extents are polygon features with their own `area_km2`, `method_version`, `confidence`, `quality`, and `is_demo`.

`confidence` defaults to `unassessed` and may only be set by a processor that records its method. An extent is an **estimate of satellite-observed inundation**, not an official flood boundary, not a damage assessment, not exposure, and not a citizen report. It must never be merged into a single risk score or relabeled as verified fact.

#### Satellite storage and retrieval (Phase 3)

These routes manage downloaded-file metadata separately from catalogue metadata. A stored file is a provider product on disk; it is **not** evidence that flooding occurred, not a processed extent, and not a safety statement. Storage is organization-scoped and restricted to `verifier` and `rescue_operator` roles.

`GET /api/v1/satellite/storage` reports `enabled`, `ready`, `root_label` (its final path component only, never the absolute root), `volume_total_bytes`, `volume_free_bytes`, `quota_bytes`, `used_bytes`, `quota_remaining_bytes`, `reserve_bytes`, `max_product_bytes`, `work_cap_bytes`, `work_used_bytes`, `max_concurrent_downloads`, `missing_directories`, `download_transport_configured`, and bounded `limitations`. It makes no download.

`GET /api/v1/satellite/products/{product_id}/storage` reports `product_id`, `status`, `locator` (relative), `catalog_size_bytes`, `file_size_bytes`, `sha256`, `checksum_verified`, `file_present`, `progress_percent`, `download_started_at`, `download_completed_at`, `verified_at`, `error_category`, and `error_detail`. Storage status is one of `not_stored`, `queued`, `downloading`, `verifying`, `stored`, `failed`, `interrupted`, `quarantined`, or `cancelled`. `checksum_verified` is true only after a successful SHA-256 verification and atomic finalization.

`POST /api/v1/satellite/products/{product_id}/download` requires `{"reason": "..."}` (3–500 characters) and accepts no URL, path, credential, or byte range. The server resolves the product and collection from persisted metadata, allows only `sentinel-1-grd`, applies the ordered capacity gates, and stages bytes in `incoming` before verifying SHA-256 and size and atomically moving the file to its `raw` locator. A successful response is the same schema as the storage read route with `status: "stored"` and `progress_percent: 100`. The flow never overwrites an existing target, never creates a target before verification, and writes an audit event on completion. Interrupted and failed attempts persist a bounded error category and can be retried; stale `downloading`/`verifying` rows are marked `interrupted` at startup.

The endpoint returns `503 download_unavailable` when no transport is configured. Phase 3 does not ship or enable a live Copernicus download transport, so the default deployment performs no real download. With an injected transport, capacity violations return `507`, an oversized product returns `413`, checksum/duplicate/in-progress/interruption conflicts return `409`, unsafe paths or missing checksums return `422`, and disabled or misconfigured storage returns `503`. No response contains the absolute root, provider credentials, access token, raw provider body, or stack trace.

Storage configuration is server-side; `RESQNET_STORAGE_ROOT` defaults to `F:\RESQNET-DATA`, `RESQNET_STORAGE_QUOTA_GIB` to 20, `RESQNET_STORAGE_RESERVE_GIB` to 10, `RESQNET_STORAGE_MAX_PRODUCT_GIB` to 3, `RESQNET_STORAGE_WORK_GIB` to 12, and `RESQNET_STORAGE_MAX_CONCURRENT_DOWNLOADS` to 1. The four byte limits are validated against each other at startup; values above the quota fail rather than silently clamping. The quota plus reserve is also validated against the actual volume capacity when the root exists: an unsafe split fails closed with an error naming the byte values, is reported by the storage read route as `ready: false` with a `configuration_error`, and never deletes existing data.

The Phase 2 product response and `shared/contracts/satellite_product.v1.json` deliberately do not include storage fields, so catalogue clients are unaffected. Storage metadata is exposed only through the routes above.

#### Satellite error behavior

| Status | `error.code` | Meaning |
| --- | --- | --- |
| 404 | `not_found` | AOI, product, acquisition, job, or result absent or owned by another organization. |
| 409 | `workflow_conflict` | Illegal job transition, duplicate active job, or duplicate AOI/acquisition. |
| 422 | `validation_error` | Invalid geometry, window, collection list, parameters, or malformed ID. |
| 429 | `rate_limited` | Discovery bucket exceeded (default 10 per 60 s); includes `Retry-After`. |
| 503 | `satellite_not_configured` | Provider disabled or credentials missing. |
| 503 | `satellite_authentication_failed` | Copernicus rejected the OAuth2 client credentials. |
| 429 | `satellite_rate_limited` | Copernicus rate-limited the catalog; includes `Retry-After`. |
| 504 | `satellite_timeout` | Catalog request exceeded `RESQNET_SATELLITE_TIMEOUT_SECONDS`. |
| 502 | `satellite_provider_error` | Catalog unreachable or returned an unparseable payload. |
| 503 | `storage_unavailable` | Storage disabled, root missing, unreadable, or misconfigured. |
| 503 | `download_unavailable` | No download transport is configured for this server. |
| 507 | `insufficient_storage` | Volume free space, quota, workspace cap, or reserve would be exceeded. |
| 413 | `product_too_large` | Product exceeds the per-product storage limit. |
| 409 | `duplicate_download` | The product file is already stored and is not overwritten. |
| 409 | `download_in_progress` | Another download holds the single concurrency ticket. |
| 409 | `download_interrupted` | The stream ended before a verified target was finalized; retry is allowed. |
| 409 | `checksum_mismatch` | Staged bytes failed SHA-256 and were quarantined, not stored. |
| 409 | `storage_integrity_conflict` | Recorded and on-disk metadata conflict; operator review is required. |
| 422 | `storage_validation_error` | Unsafe path, missing checksum, or size mismatch. |
| 500 | `storage_error` | Bounded generic storage failure with no path or credential detail. |

Provider error messages are bounded, sanitized sentences. They never include the client secret, bearer token, raw provider body, request headers, or client address. Provider status is `disabled` by default; enabling `copernicus_cdse` without credentials fails startup validation rather than silently falling back.

Shared machine-readable schemas are `shared/contracts/satellite_aoi.v1.json`, `satellite_product.v1.json`, `satellite_discovery.v1.json`, `satellite_acquisition.v1.json`, `satellite_job.v1.json`, and `satellite_result.v1.json`. The Phase 3 storage responses and storage status vocabulary are defined by the server schemas only; no storage contract is published yet, and the existing product contract is unchanged.

### POST /api/v1/incidents/{incident_id}/verification

Records a legal reviewed transition with status, reason, and evidence IDs. The server records reviewer and reviewed time and rejects illegal transitions, insufficient permissions, or unverified evidence references. Verification remains independent of lifecycle and risk score.

### POST /api/v1/alerts

Creates an alert in draft. Require target area/audience, message, urgency, supporting incident and/or assessment IDs, simulation, and intended channels. Reject missing evidence and delivery directives. This endpoint never sends an alert.

### POST /api/v1/alerts/{alert_id}/approve

After server-side authorization and evidence checks, moves a qualifying alert to approved and returns approver audit metadata. Queueing/delivery are separate internal operations.

**Hard rule:** if an incident or alert is simulated, approval may create only simulated delivery records; it must never result in real SMS regardless of client input, role, or UI state.

### POST /api/v1/alerts/{alert_id}/dispatch

Dispatches an approved alert to eligible recipients in the target area. The alert transitions to `processing`, resolves contacts via targeting models, and initiates delivery across enabled channels (SMS, Push). For simulated alerts, attempts are marked `skipped_simulation` with no real network transmission.

### GET /api/v1/alerts/{alert_id}/deliveries

Returns delivery summary statistics (`total_recipients`, `delivered_count`, `skipped_simulation_count`, `failed_count`) and individualized delivery attempts with privacy-preserving contact masking (`mask_contact`: phone numbers and tokens never exposed in full).

### POST /api/v1/alerts/{alert_id}/retry

Retries delivery for failed attempts on an alert. Enforces bounded retries (`MAX_DELIVERY_RETRIES = 3`) and isolates permanent errors (`opted_out`, `invalid_recipient`, `number_unreachable_permanent`, `channel_unsupported`) from repeated execution. Transitions the alert back to `processing` during execution and computes final stats (`sent`, `partially_delivered`, `failed`).

### GET /api/v1/events (Global Disaster Intelligence)

Lists global disaster events from registered official providers (USGS, GDACS, NASA EONET). Supports query parameters:
- `bbox`: `min_lon,min_lat,max_lon,max_lat`. Fully supports antimeridian crossings where `min_lon > max_lon` across 180° dateline (e.g., Pacific Basin queries).
- `hazard`: hazard category filtering (e.g., `flood`, `earthquake`, `cyclone`).
- `severity`: severity band filtering (e.g., `critical`, `high`, `moderate`, `low`).
- `provider_id`: provider identifier (e.g., `usgs`, `gdacs`, `nasa_eonet`).
- `country`: case-insensitive match on event location label.
- `limit`, `offset`: pagination controls.

**Architectural Separation:** Global disaster events are external intelligence feeds and can never automatically create operational rescue incidents or trigger rescue dispatch without human verification and local corroboration.

### Rescue coordination

Rescue task contracts include team ID, task type, priority, location, state, and operational reason. They enforce organization scope. Public contracts never expose live team tracking, personnel contact data, or restricted notes. A coordination task can only be created from a `corroborated` or `verified` incident, and it inherits that incident's operational/demo classification rather than accepting a client-supplied mode.

## Contract evolution

A later contract-hardening task should add machine-readable schemas and fixtures in shared/contracts. Contract changes must update docs, types, fixtures, tests, and version notes. Add fields compatibly; do not redefine prediction, observation, verification, or simulation semantics in place.

## Phase 2 workflow rules

- POST /auth/login accepts email and password only. It returns an HMAC-signed bearer token with a short expiry; client-supplied roles and organization IDs are never accepted.
- POST /auth/demo-session issues the same token type for the seeded operator only in local development/test with demo seeding, the explicit `RESQNET_DEMO_AUTO_LOGIN` flag, and a loopback peer. It is not a global authentication bypass; verifier-only routes still return 403 for the operator token.
- POST /incidents requires a citizen token. The server derives the organization from the authenticated user and creates an observed report as reported, unknown estimated risk, and unverified. It is an operational record (`is_demo: false`, `data_classification: "operational"`); demo fixtures are seeded directly with `is_demo: true` and do not use this route. The classification is server-authoritative and cannot be set by the client.
- GET /incidents/mine requires a citizen token and returns only incidents whose organization and reporter both match the authenticated user. Reporter identity is never accepted from request input. Seeded or legacy records with no reporter are excluded rather than assigned to a user.
- GET /incidents/review-queue requires a verifier or rescue-operator token and returns only the caller organization's incidents. The public GET /incidents feed is a separate citywide projection that excludes rejected reports and withholds protected fields and precise coordinates.
- Verification may progress from unverified to under_review; under_review may move to corroborated, verified, or rejected; corroborated may move to verified or rejected. Verified and rejected are terminal in Phase 2. Protected transitions and audit entries are limited to the incident's organization. The verifier console renders only actions permitted by this state machine.
- GET /incidents/{incident_id}/timeline requires a verifier or rescue-operator token, scopes the incident and its linked rescue tasks to the caller organization, and orders events chronologically by recorded time.
- GET /weather/context is read-only and point-based. It returns provider attribution, units, retrieval time, freshness, and unavailable/stale states. Successful responses use a bounded short-lived server cache. It never changes incident verification, lifecycle, estimated risk, synthetic risk polygons, or notification state.
- Observed status progresses reported to triaged, then active or resolved; active can resolve. These transitions do not change risk or verification fields.
- Task state progresses draft to cancelled, assigned to in_progress or cancelled, and in_progress to completed or cancelled. Task creation requires an incident in `corroborated` or `verified` state and is rejected for every other verification state. A task inherits its incident's `is_demo`/`data_classification` value; task audit details record the inherited classification. Task creation, assignment, reassignment, task audit, and team access are limited to the operator's organization. Assignment verifies that the organization owns the team and that it is available. Reassignment releases the prior team and appends assignment history.
- GET /incidents accepts an optional bbox query in min_longitude,min_latitude,max_longitude,max_latitude order. The public projection filters on its published approximate coordinates rather than stored coordinates; the implementation no longer uses SQL-side coordinate predicates for the public feed.
