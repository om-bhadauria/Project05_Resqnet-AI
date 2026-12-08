# Phase 8: Audit Event Schema

## 1. Schema Definition

### 1.1 Database Schema (SQLAlchemy)

```python
class AuditEventModel(Base):
    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str | None] = mapped_column(
        ForeignKey("organizations.id"), nullable=True, index=True
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(120), index=True)
    entity_type: Mapped[str] = mapped_column(String(80), index=True)
    entity_id: Mapped[str] = mapped_column(String(36), index=True)
    reason: Mapped[str] = mapped_column(String(500))
    details: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )
```

### 1.2 API Response Schema (Pydantic)

```python
class AuditEventResponse(BaseModel):
    id: str
    action: str
    entity_type: str
    entity_id: str
    actor_user_id: str | None
    reason: str
    details: dict[str, str]
    created_at: datetime  # RFC 3339 UTC, e.g., "2026-12-08T12:34:56.789Z"

class AuditListEnvelope(BaseModel):
    data: list[AuditEventResponse]
    meta: ResponseMeta  # { request_id: str }
```

### 1.3 JSON Example

```json
{
  "data": [
    {
      "id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890",
      "action": "road_closure.verification_changed",
      "entity_type": "road_closure",
      "entity_id": "r1c2l3o4-s5u6-r7e8-9c0l-1o2s3u4r5e6",
      "actor_user_id": "u1s2e3r4-5i6d-7890-abcd-ef1234567890",
      "reason": "Verifier confirmed bridge closure after field inspection",
      "details": {
        "from": "unverified",
        "to": "verified",
        "closure_type": "bridge_out"
      },
      "created_at": "2026-12-08T14:30:00.000Z"
    }
  ],
  "meta": {
    "request_id": "req-abc-123-def-456"
  }
}
```

---

## 2. Action Naming Convention

### 2.1 Format

```
<domain>.<verb>[_<qualifier>]
```

| Domain | Verbs | Qualifiers |
|--------|-------|------------|
| `incident` | `created`, `verified`, `rejected`, `status_changed` | |
| `road_closure` | `created`, `verification_changed` | |
| `route_assessment` | `calculated` | |
| `rescue_task` | `created`, `assigned`, `reassigned`, `status_changed`, `priority_overridden` | |
| `rescue_team` | `created`, `updated`, `availability_changed` | |
| `medical_facility` | `created`, `verified`, `capacity_updated`, `status_changed` | |
| `shelter_safe_zone` | `created`, `verified`, `capacity_updated`, `status_changed` | |
| `resource_catalog` | `created`, `updated` | |
| `resource_storage_location` | `created`, `verified`, `status_changed` | |
| `resource_inventory_item` | `verified`, `observation_updated` | |
| `resource_request` | `created`, `reviewed`, `approved`, `rejected` | |
| `resource_allocation` | `created`, `status_changed`, `released` | |
| `resource_dispatch` | `created`, `in_transit`, `delivered`, `verified`, `shortage` | |
| `alert` | `created`, `approved`, `dispatched`, `cancelled` | |
| `flood_area` | `alert_evaluated` | |
| `satellite_job` | `created`, `status_changed` | |
| `refresh_job` | `requested`, `completed`, `failed` | |

### 2.2 Examples

| Action | Entity Type | Description |
|--------|-------------|-------------|
| `incident.verified` | `incident` | Verifier changed status to `verified` |
| `road_closure.verification_changed` | `road_closure` | Verification status transition |
| `route_assessment.calculated` | `route_assessment` | Advisory route computed |
| `rescue_task.assigned` | `rescue_task` | Team assigned to task |
| `medical_facility.capacity_updated` | `medical_facility` | Bed/ICU counts recorded |
| `resource_request.approved` | `resource_request` | Coordinator approved request |
| `resource_dispatch.delivered` | `resource_dispatch` | Delivery confirmed on-site |
| `alert.dispatched` | `alert` | Alert sent to recipients |

---

## 3. Details Field Specification

### 3.1 Standard Keys

| Key | Type | Required | Description |
|-----|------|----------|-------------|
| `from` | string | For state transitions | Previous value |
| `to` | string | For state transitions | New value |
| `correlation_id` | string | Recommended | Cross-operation trace ID |
| `trigger` | string | System events | `manual`, `scheduled`, `recovery` |

### 3.2 Domain-Specific Details

#### Incident Verification
```json
{
  "from": "under_review",
  "to": "verified",
  "verification_notes": "Confirmed by satellite imagery"
}
```

#### Road Closure Verification
```json
{
  "from": "unverified",
  "to": "verified",
  "closure_type": "bridge_out"
}
```

#### Route Assessment
```json
{
  "classification": "elevated_risk",
  "provider": "osrm",
  "rescue_task_id": "t1a2s3k4-5i6d-7890-abcd-ef1234567890"
}
```

#### Rescue Task Assignment
```json
{
  "previous_team_id": "team-old-id",
  "assigned_team_id": "team-new-id",
  "reason": "Original team redeployed"
}
```

#### Hospital Capacity
```json
{
  "total_beds": "250",
  "available_beds": "45",
  "icu_beds": "20",
  "available_icu_beds": "3",
  "capacity_verification_status": "verified"
}
```

#### Resource Request Approval
```json
{
  "request_id": "req-id",
  "approved_items": "[{\"resource_id\": \"res-1\", \"approved_quantity\": 100}]"
}
```

#### Resource Dispatch Delivery
```json
{
  "allocation_id": "alloc-id",
  "dispatched_quantity": "50",
  "delivered_quantity": "48",
  "shortage_quantity": "2",
  "delivery_verified_by_user_id": "user-id"
}
```

#### Alert Dispatch
```json
{
  "channels": "[\"sms\", \"push\"]",
  "recipient_count": "1240",
  "is_simulation": "false"
}
```

#### Flood Alert Evaluation
```json
{
  "area_key": "flood-zone-12",
  "risk_score": "0.68",
  "alert_threshold": "high_threshold_crossed",
  "confidence": "0.72"
}
```

---

## 4. Timestamp Format

All timestamps use **RFC 3339 UTC** with `Z` suffix:

```
2026-12-08T14:30:00.000Z
2026-12-08T14:30:00.123456Z
```

**Implementation:** `_utc_timestamp()` in `backend/app/incidents/schemas.py:26-32` ensures naive datetimes are treated as UTC.

---

## 5. Indexing & Query Patterns

### 5.1 Database Indexes

```sql
-- For organization-scoped history
CREATE INDEX ix_audit_events_org_created ON audit_events (organization_id, created_at DESC);

-- For entity-specific history
CREATE INDEX ix_audit_events_entity ON audit_events (entity_type, entity_id, created_at ASC);

-- For action-type filtering
CREATE INDEX ix_audit_events_action ON audit_events (action);

-- For actor attribution
CREATE INDEX ix_audit_events_actor ON audit_events (actor_user_id);
```

### 5.2 Common Queries

| Use Case | Query |
|----------|-------|
| Resource history | `WHERE entity_type = ? AND entity_id = ? ORDER BY created_at ASC` |
| Org activity feed | `WHERE organization_id = ? ORDER BY created_at DESC LIMIT 100` |
| Actor activity | `WHERE actor_user_id = ? ORDER BY created_at DESC` |
| Action type audit | `WHERE action = ? AND organization_id = ? ORDER BY created_at DESC` |
| Time-range audit | `WHERE organization_id = ? AND created_at BETWEEN ? AND ?` |

---

## 6. Validation Rules

### 6.1 Required Fields

| Field | Validation |
|-------|------------|
| `action` | Non-empty, max 120 chars, matches `<domain>.<verb>` pattern |
| `entity_type` | Non-empty, max 80 chars, known taxonomy value |
| `entity_id` | Valid UUID format (36 chars) |
| `reason` | Non-empty, max 500 chars |
| `details` | Valid JSON object, string keys/values only |
| `created_at` | Timezone-aware UTC |

### 6.2 Prohibited Content

| Content | Reason |
|---------|--------|
| Passwords, tokens, API keys | Credential leakage |
| Full request/response bodies | PII, size, sensitivity |
| Unstructured headers | May contain auth tokens |
| Private file paths | Internal infrastructure exposure |

---

## 7. Migration Considerations

### 7.1 Adding New Action Types

1. Add to taxonomy table above
2. Define `details` schema in this document
3. Update domain service to emit new action
4. Add test verifying audit event creation
5. Update frontend filter options if applicable

### 7.2 Schema Evolution

| Change | Approach |
|--------|----------|
| New optional `details` key | Add to domain-specific spec; no migration needed |
| New required `details` key | Backfill existing events or make conditional |
| New top-level column | Add column via migration; backfill or default |
| Rename action | Add alias; deprecate old name in queries |

---

## 8. Frontend Integration

### 8.1 Display Components

| Component | Location | Features |
|-----------|----------|----------|
| Incident Timeline | `apps/main-web/src/components/IncidentTimeline.tsx` | Multi-entity, chronological |
| Alert Audit | `apps/rescue-dashboard/src/components/AlertAudit.tsx` | Single-entity, action icons |
| Hospital Audit | `apps/rescue-dashboard/src/components/HospitalOperationsPanel.tsx` | Tabbed history |
| Shelter Audit | `apps/rescue-dashboard/src/components/ShelterOperationsPanel.tsx` | Tabbed history |
| Resource Audit | `apps/rescue-dashboard/src/components/ResourceOperationsPanel.tsx` | Filterable table |

### 8.2 Formatting

```typescript
// Timestamp display
formatTimestamp(isoString) → "Dec 8, 2026, 14:30 UTC"

// Action label
formatAction("road_closure.verification_changed") → "Road Closure: Verification Changed"

// Details rendering
renderDetails(details) → Key-value list with "From → To" highlight for state changes
```

---

## 9. Testing Requirements

### 9.1 Audit Event Tests

Each domain service test must verify:

```python
def test_operation_creates_audit_event():
    # 1. Perform operation
    result = service.operation(payload, actor)

    # 2. Query audit events
    events = session.scalars(
        select(AuditEventModel).where(
            AuditEventModel.entity_type == "resource_type",
            AuditEventModel.entity_id == result.id,
        )
    ).all()

    # 3. Assert
    assert len(events) == 1
    event = events[0]
    assert event.action == "domain.action_performed"
    assert event.actor_user_id == actor.id
    assert event.organization_id == actor.organization_id
    assert event.reason == "Expected human-readable reason"
    assert event.details == {"expected": "details"}
```

### 9.2 Negative Tests

```python
def test_failed_operation_no_audit_event():
    # Operation fails validation
    with pytest.raises(ValidationError):
        service.operation(bad_payload, actor)

    # No audit event created
    events = session.scalars(
        select(AuditEventModel).where(...)
    ).all()
    assert len(events) == 0
```

---

## 10. File References

| File | Purpose |
|------|---------|
| `backend/app/core/models.py:188-199` | Database model |
| `backend/app/incidents/schemas.py:231-248` | API response schemas |
| `backend/app/incidents/schemas.py:26-32` | UTC timestamp serializer |
| `backend/app/api/routes/alerts.py:335-348` | Alert audit endpoint |
| `backend/app/incidents/repository.py:431-440` | Incident audit query |
| `backend/app/incidents/timeline.py:34-52` | Multi-entity timeline |
| `backend/app/routing/service.py:182-195` | Road closure creation audit |
| `backend/app/routing/service.py:211-221` | Road closure verification audit |
| `backend/app/routing/service.py:881-896` | Route assessment audit |