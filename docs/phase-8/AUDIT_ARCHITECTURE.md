# Phase 8: Audit Architecture

## 1. Overview

RESQNET-AI uses a **centralized audit event architecture** with a single `audit_events` table serving all operational domains (Phases 1–7). This document describes the architecture, data model, creation patterns, query APIs, and integration points.

---

## 2. Data Model

### 2.1 AuditEventModel

**Table:** `audit_events`  
**Defined in:** `backend/app/core/models.py:188-199`

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `String(36)` | PK, default `uuid4()` | Unique event identifier |
| `organization_id` | `String(36)` | FK → `organizations.id`, nullable, indexed | Tenant scope; null for system events |
| `actor_user_id` | `String(36)` | FK → `users.id`, nullable | Authenticated actor; null for anonymous |
| `action` | `String(120)` | Indexed | Namespaced action verb (e.g., `"incident.verified"`) |
| `entity_type` | `String(80)` | Indexed | Resource type (e.g., `"incident"`, `"road_closure"`) |
| `entity_id` | `String(36)` | Indexed | Resource primary key |
| `reason` | `String(500)` | | Human-readable explanation |
| `details` | `JSON` | Default `{}` | Structured before/after or metadata |
| `created_at` | `DateTime(timezone=True)` | Default `utc_now()`, indexed | UTC timestamp |

### 2.2 Indexes

```sql
CREATE INDEX ix_audit_events_organization_id ON audit_events (organization_id);
CREATE INDEX ix_audit_events_action ON audit_events (action);
CREATE INDEX ix_audit_events_entity_type ON audit_events (entity_type);
CREATE INDEX ix_audit_events_entity_id ON audit_events (entity_id);
CREATE INDEX ix_audit_events_created_at ON audit_events (created_at);
```

### 2.3 Entity Type Taxonomy

| Entity Type | Domain | Example Actions |
|-------------|--------|-----------------|
| `incident` | Phase 1 | `incident.created`, `incident.verified`, `incident.status_changed` |
| `road_closure` | Phase 4 | `road_closure.created`, `road_closure.verification_changed` |
| `route_assessment` | Phase 4 | `route_assessment.calculated` |
| `rescue_task` | Phase 3 | `rescue_task.created`, `rescue_task.assigned`, `rescue_task.status_changed` |
| `rescue_team` | Phase 3 | `rescue_team.created`, `rescue_team.updated` |
| `medical_facility` | Phase 5 | `medical_facility.created`, `medical_facility.verified`, `medical_facility.capacity_updated` |
| `shelter_safe_zone` | Phase 6 | `shelter_safe_zone.created`, `shelter_safe_zone.verified`, `shelter_safe_zone.capacity_updated` |
| `resource_catalog` | Phase 7 | `resource_catalog.created` |
| `resource_storage_location` | Phase 7 | `resource_storage_location.created`, `resource_storage_location.verified` |
| `resource_inventory_item` | Phase 7 | `resource_inventory_item.verified` |
| `resource_request` | Phase 7 | `resource_request.created`, `resource_request.reviewed`, `resource_request.approved` |
| `resource_allocation` | Phase 7 | `resource_allocation.created`, `resource_allocation.status_changed` |
| `resource_dispatch` | Phase 7 | `resource_dispatch.created`, `resource_dispatch.delivered`, `resource_dispatch.verified` |
| `alert` | Phase 3 | `alert.created`, `alert.approved`, `alert.dispatched` |
| `flood_area` | Phase 2 | `flood.alert_evaluated` |
| `satellite_job` | Phase 2 | `satellite_job.created`, `satellite_job.status_changed` |
| `refresh_job` | Phase 1 | `refresh_job.requested`, `refresh_job.completed` |

---

## 3. Event Creation Patterns

### 3.1 Standard Pattern

All services follow this pattern:

```python
def some_operation(self, payload, actor: UserModel) -> Result:
    # 1. Validate & authorize
    # 2. Perform state change
    row = Model(...)
    self._session.add(row)
    self._session.flush()  # Get generated ID

    # 3. Create audit event
    self._session.add(
        AuditEventModel(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="domain.action_performed",
            entity_type="resource_type",
            entity_id=row.id,
            reason="Human-readable explanation for operators",
            details={
                "key_field": "value",
                "from": "previous_state",  # For state transitions
                "to": "new_state",
            },
        )
    )

    # 4. Return result (commit handled by caller or middleware)
    return Result(...)
```

### 3.2 State Transition Events

For status/verification changes, include `from`/`to` in details:

```python
details={
    "from": previous_status,
    "to": new_status,
    "closure_type": payload.closure_type,  # Context
}
```

### 3.3 Anonymous/Public Actions

For unauthenticated actions (e.g., citizen incident submission):

```python
AuditEventModel(
    organization_id=None,  # Or inferred from context
    actor_user_id=None,
    action="incident.submitted",
    entity_type="incident",
    entity_id=incident.id,
    reason="Citizen submitted flood report",
    details={"source": "citizen_mobile_app"},
)
```

### 3.4 System Events

For automated processes (refresh jobs, satellite processing):

```python
AuditEventModel(
    organization_id=org_id,
    actor_user_id=None,  # System actor
    action="refresh_job.completed",
    entity_type="refresh_job",
    entity_id=job.id,
    reason="Scheduled refresh completed",
    details={
        "trigger": "scheduled",
        "providers": "[\"gdacs\", \"eonet\"]",
        "accepted": "142",
        "rejected": "3",
    },
)
```

---

## 4. Query APIs

### 4.1 Domain-Specific Endpoints

Each domain exposes audit history for its resources:

| Domain | Endpoint | Response Model |
|--------|----------|----------------|
| Incidents | `GET /api/v1/incidents/{id}/timeline` | `IncidentTimelineEnvelope` |
| Alerts | `GET /api/v1/alerts/{id}/audit` | `AuditListEnvelope` |
| Flood | `GET /api/v1/flood/areas/{key}/audit` | `AuditListEnvelope` |
| Hospitals | `GET /api/v1/hospitals/{id}/audit` | `AuditListEnvelope` |
| Shelters | `GET /api/v1/shelters/{id}/audit` | `AuditListEnvelope` |
| Resources | `GET /api/v1/resources/audit` | `AuditListEnvelope` |
| Rescue Tasks | `GET /api/v1/rescue-tasks/{id}/audit` | `AuditListEnvelope` |
| Satellite | `GET /api/v1/satellite/jobs/{id}/audit` | `AuditListEnvelope` |

### 4.2 Response Schema

**AuditEventResponse** (`backend/app/incidents/schemas.py:231-243`):

```python
class AuditEventResponse(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    actor_user_id: str | None
    reason: str
    details: dict[str, str]
    created_at: datetime  # Serialized as RFC 3339 UTC
```

**AuditListEnvelope** (`backend/app/incidents/schemas.py:246-248`):

```python
class AuditListEnvelope(BaseModel):
    data: list[AuditEventResponse]
    meta: ResponseMeta
```

### 4.3 Query Implementation Pattern

```python
def get_audit_events(
    self,
    entity_type: str,
    entity_id: str,
    organization_id: str,
) -> list[AuditEventModel]:
    return self._session.scalars(
        select(AuditEventModel)
        .where(
            AuditEventModel.entity_type == entity_type,
            AuditEventModel.entity_id == entity_id,
            AuditEventModel.organization_id == organization_id,
        )
        .order_by(AuditEventModel.created_at.asc())
    ).all()
```

---

## 5. Integration Points

### 5.1 Cross-Domain Event Correlation

Currently **no shared correlation ID** exists. Each domain creates independent audit events. Example flow:

```
1. POST /rescue-tasks → creates task + audit("rescue_task.created")
2. POST /routing/calculate (with rescue_task_id) → creates assessment + audit("route_assessment.calculated")
3. POST /resource-requests (with rescue_task_id) → creates request + audit("resource_request.created")
```

**Gap:** No `correlation_id` links these three events.

### 5.2 Recommended Correlation Pattern

Add optional `correlation_id` to `AuditEventModel.details`:

```python
details={
    "correlation_id": "req-abc-123",  # From request header or generated
    "from": "previous",
    "to": "current",
}
```

Propagate via:
- Request header `X-Correlation-ID` (generated by middleware if absent)
- Passed through service layer via `request.state.correlation_id`
- Included in all audit events within the request scope

### 5.3 Transaction Boundaries

Audit events are created **within the same SQLAlchemy session** as the business operation. The calling endpoint uses `commit_or_raise(session)` which commits both the business data and audit event atomically.

```python
# In endpoint
data = service.operation(payload, actor)
commit_or_raise(session)  # Commits both
```

**Rollback behavior:** If `commit_or_raise` raises, the entire transaction (including audit event) rolls back. No false-positive audit events.

---

## 6. Security & Privacy

### 6.1 Data Minimization

| Included | Excluded |
|----------|----------|
| `actor_user_id` (FK) | Password hashes, tokens |
| `organization_id` (FK) | API keys, secrets |
| `entity_id` (FK) | Full request bodies |
| `action`, `reason` | Unstructured headers |
| `details` (curated) | Credentials, private paths |

### 6.2 Access Control

- All audit endpoints require authenticated operational role (`verifier`, `rescue_operator`, `coordinator`, `administrator`)
- Queries filtered by `organization_id == actor.organization_id`
- Cross-org access returns 404 (not 403 — prevents enumeration)
- No public audit endpoints

### 6.3 Immutable by Design

- No `updated_at` on `AuditEventModel`
- No UPDATE/DELETE endpoints
- Corrections represented as new events (e.g., `verification_changed` with `from`/`to`)

---

## 7. Operational Procedures

### 7.1 Retention

No automated retention policy implemented. Current approach:

| Event Type | Retention | Rationale |
|------------|-----------|-----------|
| Operational (incidents, tasks, routes) | Indefinite | Regulatory/legal |
| System (refresh jobs, satellite) | Indefinite | Debugging/forensics |
| High-volume (stock movements) | Indefinite | Inventory audit |

**Future:** Add retention policy table + scheduled archival job.

### 7.2 Monitoring

Recommended alerts:
- Audit event creation rate drops to zero (ingestion pipeline stalled)
- Failed audit commits (caught by `commit_or_raise` → 500)
- Cross-org audit access attempts (potential IDOR probing)

---

## 8. Limitations & Future Work

| Limitation | Mitigation | Priority |
|------------|------------|----------|
| No cryptographic tamper-proofing | Application-level append-only; DB access restricted | Medium |
| No correlation IDs | Add middleware + `details.correlation_id` | High |
| No unified audit query | Add cross-domain endpoint with filters | Low |
| No retention automation | Document manual process; plan archival job | Medium |
| Free-form `details` JSON | Define schemas per action type | Medium |
| No meta-audit (who viewed audit) | Add read-access logging if required | Low |

---

## 9. File References

| File | Purpose |
|------|---------|
| `backend/app/core/models.py:188-199` | `AuditEventModel` definition |
| `backend/app/incidents/schemas.py:231-248` | Audit response schemas |
| `backend/app/api/routes/alerts.py:324-349` | Alert audit endpoint |
| `backend/app/incidents/repository.py:431-440` | Incident audit query |
| `backend/app/incidents/timeline.py:34-52` | Incident timeline (multi-entity) |
| `backend/app/routing/service.py:182-195, 211-221, 881-896` | Routing audit creation |
| `backend/app/rescue_coordination/repository.py:996-1005` | Task audit query |
| `backend/app/resources/repository.py:2262-2276` | Resources audit query |
| `backend/app/hospitals/repository.py:819-825` | Hospital audit query |
| `backend/app/shelters/repository.py:1108-1114` | Shelter audit query |