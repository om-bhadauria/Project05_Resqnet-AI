# Phase 8: Audit & Integration API Reference

## 1. Overview

This document consolidates audit-related endpoints across all phases. All endpoints follow the standard envelope format:

```json
{
  "data": { ... },
  "meta": { "request_id": "uuid" }
}
```

Errors:
```json
{
  "error": { "code": "string", "message": "string", "details": [...] },
  "meta": { "request_id": "uuid" }
}
```

---

## 2. Audit Endpoints by Domain

### 2.1 Incidents

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/incidents/{id}/timeline` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Combined incident + rescue task audit timeline |

**Response:** `IncidentTimelineEnvelope`
```json
{
  "data": [
    {
      "id": "audit-event-id",
      "occurred_at": "2026-12-08T14:30:00.000Z",
      "entity_type": "incident|rescue_task",
      "entity_id": "resource-id",
      "action": "incident.verified",
      "actor_user_id": "user-id",
      "reason": "Verified by satellite imagery",
      "details": { "from": "under_review", "to": "verified" },
      "task_title": "Rescue at Riverside",
      "task_status": "assigned",
      "team_name": "Water Team Alpha",
      "previous_team_name": "Water Team Bravo"
    }
  ],
  "meta": { "request_id": "..." }
}
```

---

### 2.2 Alerts

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/alerts/{id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Alert lifecycle audit events |

**Response:** `AuditListEnvelope`
```json
{
  "data": [
    {
      "id": "audit-event-id",
      "action": "alert.dispatched",
      "entity_type": "alert",
      "entity_id": "alert-id",
      "actor_user_id": "user-id",
      "reason": "Dispatched to 1,240 recipients via SMS",
      "details": { "channels": "[\"sms\"]", "recipient_count": "1240" },
      "created_at": "2026-12-08T14:30:00.000Z"
    }
  ],
  "meta": { "request_id": "..." }
}
```

---

### 2.3 Flood Intelligence

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/flood/areas/{area_key}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Flood alert evaluation history for an area |

**Response:** `AuditListEnvelope` (filtered by `action="flood.alert_evaluated"`, `entity_type="flood_area"`)

---

### 2.4 Hospitals

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/hospitals/{id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Facility lifecycle audit |

**Response:** `AuditListEnvelope` (filtered by `entity_type="medical_facility"`)

---

### 2.5 Shelters & Safe Zones

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/shelters/{id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Shelter lifecycle audit |

**Response:** `AuditListEnvelope` (filtered by `entity_type="shelter_safe_zone"`)

---

### 2.6 Emergency Resources

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/resources/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Resource audit events (catalog, storage, inventory, requests, allocations, dispatches) |

**Query Parameters:**
- `entity_type` — Filter by entity type (optional)
- `entity_id` — Filter by specific resource (optional)
- `action` — Filter by action (optional)
- `limit` — Default 100, max 500
- `offset` — Default 0

**Response:** `AuditListEnvelope`

---

### 2.7 Rescue Tasks

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/rescue-tasks/{id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Task lifecycle audit |

**Response:** `AuditListEnvelope` (filtered by `entity_type="rescue_task"`)

---

### 2.8 Satellite Jobs

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/satellite/jobs/{id}/audit` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Processing job audit |

**Response:** `AuditListEnvelope` (filtered by `entity_type="satellite_job"`)

---

### 2.9 Safe Routing (Phase 4)

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/routing/assessments` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | List route assessments (org-scoped) |
| `GET` | `/api/v1/routing/assessments/{id}` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Assessment detail with full audit trail |

**Assessment Detail Response:** `RouteAssessmentEnvelope`
```json
{
  "data": {
    "id": "assessment-id",
    "rescue_task_id": "task-id",
    "origin_label": "Team Base Alpha",
    "destination_label": "Incident Site",
    "destination_type": "incident",
    "travel_mode": "heavy_rescue",
    "provider": "osrm",
    "overall_classification": "elevated_risk",
    "avoidance_requested": true,
    "avoidance_enforced": false,
    "is_demo": false,
    "calculated_at": "2026-12-08T14:30:00.000Z",
    "summary": { ... full RouteCalculationData ... }
  },
  "meta": { "request_id": "..." }
}
```

**Missing Endpoint:** `GET /api/v1/routing/assessments/{id}/audit` — would provide explicit audit trail for consistency.

---

### 2.10 Road Closures

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| `GET` | `/api/v1/routing/closures` | Optional (public: verified only) | List active closures |
| `POST` | `/api/v1/routing/closures` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Report closure |
| `PATCH` | `/api/v1/routing/closures/{id}/verification` | `verifier` only | Verify/change closure status |

---

## 3. Shared Schemas

### 3.1 AuditEventResponse

```python
class AuditEventResponse(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    actor_user_id: str | None
    reason: str
    details: dict[str, str]
    created_at: datetime  # RFC 3339 UTC
```

### 3.2 AuditListEnvelope

```python
class AuditListEnvelope(BaseModel):
    data: list[AuditEventResponse]
    meta: ResponseMeta
```

### 3.3 ResponseMeta

```python
class ResponseMeta(BaseModel):
    request_id: str
```

### 3.4 PaginatedResponseMeta (for list endpoints with pagination)

```python
class PaginatedResponseMeta(ResponseMeta):
    limit: int
    offset: int
    count: int
    total: int
```

---

## 4. Error Responses

### 4.1 Standard Error Envelope

```json
{
  "error": {
    "code": "string",
    "message": "string",
    "details": [
      { "field": "string", "reason": "string" }
    ]
  },
  "meta": { "request_id": "uuid" }
}
```

### 4.2 Common Error Codes

| Code | HTTP Status | Description |
|------|-------------|-------------|
| `unauthorized` | 401 | Missing or invalid authentication |
| `forbidden` | 403 | Insufficient role permissions |
| `not_found` | 404 | Resource not found or cross-org access |
| `validation_error` | 422 | Request validation failed |
| `rate_limited` | 429 | Too many requests (includes `Retry-After` header) |
| `conflict` | 409 | Idempotency key conflict, version mismatch |
| `internal_error` | 500 | Unexpected server error |
| `service_unavailable` | 503 | Provider unavailable, feature disabled |

---

## 5. Rate Limiting Headers

| Header | Description |
|--------|-------------|
| `Retry-After` | Seconds until next allowed request (on 429) |
| `X-RateLimit-Limit` | Bucket limit (not currently implemented) |
| `X-RateLimit-Remaining` | Remaining requests (not currently implemented) |

---

## 6. Authentication

### 6.1 JWT Bearer Token

```
Authorization: Bearer <access_token>
```

### 6.2 Token Claims

```json
{
  "sub": "user-id",
  "org": "organization-id",
  "role": "rescue_operator",
  "exp": 1702045800,
  "iat": 1702042200
}
```

### 6.3 Public Endpoints (No Auth)

| Endpoint | Description |
|----------|-------------|
| `GET /api/v1/health` | Service health |
| `GET /api/v1/health/ready` | Readiness probe |
| `GET /api/v1/events` | Public disaster events |
| `GET /api/v1/incidents` | Public incidents (verified only) |
| `GET /api/v1/incidents/{id}` | Public incident detail |
| `POST /api/v1/incidents` | Citizen incident submission |
| `GET /api/v1/flood/assess` | Flood point assessment |
| `GET /api/v1/flood/zones` | Flood zones |
| `GET /api/v1/routing/provider` | Routing provider status |
| `POST /api/v1/routing/calculate` | Route calculation (public coords only) |
| `GET /api/v1/routing/closures` | Public road closures (verified only) |
| `GET /api/v1/hospitals` | Public hospitals (verified only) |
| `GET /api/v1/shelters` | Public shelters (verified only) |

---

## 7. CORS

Production requires explicit `RESQNET_CORS_ORIGINS` (comma-separated). No wildcards allowed.

Development defaults: `http://localhost:5173`, `http://localhost:5174`

---

## 8. Versioning

- API version in path: `/api/v1/`
- Contract version in `shared/contracts/*.v1.json`
- Breaking changes require v2 contracts and v2 API path

---

## 9. File References

| Endpoint | Route File | Schema File |
|----------|------------|-------------|
| Incident Timeline | `backend/app/incidents/timeline.py` | `backend/app/incidents/schemas.py` |
| Alert Audit | `backend/app/api/routes/alerts.py` | `backend/app/incidents/schemas.py` |
| Flood Audit | `backend/app/flood/repository.py` | `backend/app/incidents/schemas.py` |
| Hospital Audit | `backend/app/hospitals/repository.py` | `backend/app/incidents/schemas.py` |
| Shelter Audit | `backend/app/shelters/repository.py` | `backend/app/incidents/schemas.py` |
| Resource Audit | `backend/app/resources/repository.py` | `backend/app/incidents/schemas.py` |
| Task Audit | `backend/app/rescue_coordination/repository.py` | `backend/app/incidents/schemas.py` |
| Satellite Audit | `backend/app/satellite/repository.py` | `backend/app/incidents/schemas.py` |
| Routing Assessments | `backend/app/api/routes/routing.py` | `backend/app/routing/schemas.py` |
| Road Closures | `backend/app/api/routes/routing.py` | `backend/app/routing/schemas.py` |