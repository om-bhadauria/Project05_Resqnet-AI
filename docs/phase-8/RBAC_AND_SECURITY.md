# Phase 8: RBAC & Security Audit

## 1. Role Taxonomy

### 1.1 Defined Roles

| Role | Description | Typical Permissions |
|------|-------------|---------------------|
| `citizen` | Public reporter | Submit incidents, view public events/incidents, manage own reports |
| `verifier` | Incident reviewer | Verify/reject incidents, verify road closures, view org-scoped audit |
| `rescue_operator` | Field coordinator | Create/manage rescue tasks, assign teams, request resources, plan routes |
| `coordinator` | Operations manager | All operator permissions + alert approval, team management, override priority |
| `administrator` | System admin | All coordinator permissions + user management, org settings |

### 1.2 Role Hierarchy

```
citizen < verifier < rescue_operator < coordinator < administrator
```

**Note:** `verifier` and `rescue_operator` are lateral — verifier has closure verification; operator has task/team management. Neither inherits the other's permissions.

---

## 2. Permission Matrix

### 2.1 Core Domain Permissions

| Resource | citizen | verifier | rescue_operator | coordinator | administrator |
|----------|---------|----------|-----------------|-------------|---------------|
| **Incidents** | | | | | |
| Create (POST) | ✅ Own | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| List (GET) | ✅ Public | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Detail (GET) | ✅ Public* | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Verify (PATCH) | ❌ | ✅ Org | ❌ | ❌ | ✅ Org |
| Status Transition (PATCH) | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Evidence Upload | ✅ Own | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| **Events (Disaster)** | | | | | |
| List/Detail | ✅ Public | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Ingestion Trigger | ❌ | ❌ | ❌ | ✅ | ✅ |
| **Flood Intelligence** | | | | | |
| Assess Point | ✅ | ✅ | ✅ | ✅ | ✅ |
| List Zones | ✅ | ✅ | ✅ | ✅ | ✅ |
| Alert Evaluation | ❌ | ❌ | ❌ | ✅ | ✅ |
| **Rescue Coordination** | | | | | |
| Team CRUD | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Task CRUD | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Task Assignment | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Priority Override | ❌ | ❌ | ❌ | ✅ Org | ✅ Org |
| **Safe Routing** | | | | | |
| Provider Status | ✅ | ✅ | ✅ | ✅ | ✅ |
| Calculate Route (public coords) | ✅ | ✅ | ✅ | ✅ | ✅ |
| Calculate Route (task/team) | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Assessment History | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Road Closure List | ✅ Verified only | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Road Closure Create | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Road Closure Verify | ❌ | ✅ Org | ❌ | ❌ | ✅ Org |
| **Hospitals** | | | | | |
| Facility CRUD | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Capacity Observation | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Verification | ❌ | ✅ Org | ❌ | ❌ | ✅ Org |
| **Shelters** | | | | | |
| Shelter CRUD | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Capacity Observation | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Verification | ❌ | ✅ Org | ❌ | ❌ | ✅ Org |
| **Emergency Resources** | | | | | |
| Catalog/Storage/Inventory CRUD | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Request Create | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Request Review/Approve | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Allocation/Dispatch/Delivery | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| **Alerts** | | | | | |
| Create Draft | ❌ | ❌ | ✅ Org | ✅ Org | ✅ Org |
| Approve | ❌ | ❌ | ❌ | ✅ Org | ✅ Org |
| Dispatch | ❌ | ❌ | ❌ | ✅ Org | ✅ Org |
| **Audit/History** | | | | | |
| Incident Timeline | ✅ Public* | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Alert Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Flood Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Hospital Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Shelter Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Resource Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |
| Task Audit | ❌ | ✅ Org | ✅ Org | ✅ Org | ✅ Org |

*Public incidents: only `verified`/`corroborated` with redacted fields

---

## 3. Authorization Implementation

### 3.1 Dependency Injection

**File:** `backend/app/api/dependencies.py`

```python
def require_roles(*roles: str):
    def _require(user: UserModel = Depends(get_current_user)) -> UserModel:
        if user.role not in roles:
            raise HTTPException(403, f"Required roles: {roles}")
        return user
    return _require

# Usage in routes:
user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator"))
```

### 3.2 Public vs Authenticated

| Dependency | Returns | Use Case |
|------------|---------|----------|
| `get_current_user` | `UserModel` | Required auth (401 if missing) |
| `get_current_user_optional` | `UserModel \| None` | Optional auth (public endpoints) |

### 3.3 Organization Scoping

All multi-tenant queries filter by `organization_id`:

```python
# Pattern used in all repositories
stmt = select(Model).where(Model.organization_id == actor.organization_id)

# Cross-org access returns 404 (not 403 — prevents enumeration)
row = session.get(Model, id)
if row is None or row.organization_id != actor.organization_id:
    raise NotFoundError(id)
```

---

## 4. Security Controls by Domain

### 4.1 Incident Management (Phase 1)

| Control | Implementation |
|---------|----------------|
| Citizen submission | `citizen` role only; coordinates validated WGS84 |
| Verification | `verifier` role only; state machine enforced |
| Evidence upload | Authenticated citizen; 5MB limit; type validation (PNG/JPEG); metadata stripping |
| Public view | Only `verified`/`corroborated`; coordinates approximated; no reporter info |

**Test:** `test_citizen_authentication_is_required_for_incident_creation`, `test_verification_requires_verifier_role_and_audits_transition`

### 4.2 Disaster Events (Phase 1)

| Control | Implementation |
|---------|----------------|
| Ingestion | Operator-only trigger (`/ingestion/refresh`); rate limited |
| Source credentials | Never stored in DB; validated at startup |
| Provider failures | Graceful degradation; previous data preserved |

**Test:** `test_provider_failure_preserves_previously_ingested_events`

### 4.3 Flood Intelligence (Phase 2)

| Control | Implementation |
|---------|----------------|
| Point assessment | Public endpoint; coordinates validated; no PII |
| Alert evaluation | Coordinator-only; deduplication (60 min); confidence threshold |
| Zone listing | Public; risk levels never imply safety |

**Test:** `test_flood_api_end_to_end_persistence_rbac_and_alert_fencing`

### 4.4 Rescue Coordination (Phase 3)

| Control | Implementation |
|---------|----------------|
| Task creation | Operational roles; incident must be reviewed |
| Team assignment | Versioned optimistic locking; availability check |
| Priority override | Coordinator-only; reason required; audited |
| Notifications | Simulation mode by default; no real SMS/push without config |

**Test:** `test_rescue_task_assignment_reassignment_transitions_and_audit`, `test_concurrent_team_claim_and_version_race_single_winner`

### 4.5 Safe Routing (Phase 4)

| Control | Implementation |
|---------|----------------|
| Provider URLs | Server config only (`Settings.routing_base_url`); never from request |
| API keys | `repr=False`; never in logs/responses |
| Task/team routing | Requires operational role; 403 for citizen |
| Closure verification | Verifier-only; 403 for operator |
| Public closures | Only `verified`/`corroborated` |
| Rate limiting | 20/min dedicated bucket |

**Test:** `test_security_idor_sensitive_destinations_and_rate_limiting`, `test_routing_rate_limit_enforced_with_retry_after`

### 4.6 Hospitals (Phase 5)

| Control | Implementation |
|---------|----------------|
| Facility CRUD | Verifier+; org-scoped |
| Verification | Verifier-only; coordinates immutable after verify |
| Capacity | Nullable = unknown; never defaulted to 0 |
| Routing integration | Task destination resolution; no auto-dispatch |

**Test:** `test_public_citizen_and_operator_rbac_boundaries`, `test_hardened_capacity_timezone_unavailable_freshness_rejected_workflow_and_active_routing`

### 4.7 Shelters (Phase 6)

| Control | Implementation |
|---------|----------------|
| Shelter CRUD | Verifier+; org-scoped |
| Safe zone vs shelter | Separate `location_kind`; distinct capabilities |
| Physical safety | Separate boolean; never inferred from flood risk |
| Capacity | Nullable = unknown; occupancy ≤ capacity enforced |

**Test:** `test_verification_separation_coordinate_reverification_and_idor_fencing`, `test_shelter_crud_capability_quad_states_and_capacity_invariants`

### 4.8 Emergency Resources (Phase 7)

| Control | Implementation |
|---------|----------------|
| Catalog/Storage/Inventory | Verifier+; org-scoped |
| Request workflow | Draft → Review (coord) → Approve → Allocate → Dispatch → Deliver → Verify |
| Allocation | Optimistic locking on `ResourceInventoryItemModel.version` |
| Dispatch/Delivery | Separate records; delivery verification required |
| Low stock | Threshold per catalog item; monitoring endpoint |

**Test:** `test_request_approval_atomic_allocation_release_dispatch_and_verified_delivery`, `test_independent_review_hardening_multi_dispatch_and_rollback_atomicity`

### 4.9 Alerts & Notifications (Phase 3)

| Control | Implementation |
|---------|----------------|
| Alert draft | Coordinator/Operator; requires corroborated/verified incident |
| Approval | Coordinator-only; two-person rule |
| Dispatch | Approved only; simulation default; no real provider without config |
| Contact masking | Phone/token masked in UI; never in logs |
| Consent | Citizen preferences respected |

**Test:** `test_alert_draft_creation_eligible_incident`, `test_alert_approval_workflow`, `test_contact_masking_prevents_credential_and_phone_number_leakage_in_UI`

---

## 5. Input Validation & Sanitization

### 5.1 Coordinate Validation

All latitude/longitude inputs validated:

```python
# Pydantic model
latitude: float = Field(..., ge=-90.0, le=90.0)
longitude: float = Field(..., ge=-180.0, le=180.0)

# Additional finite check
@model_validator(mode="after")
def _ensure_finite(self):
    if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
        raise ValueError("Coordinates must be finite.")
```

### 5.2 Geometry Validation

- GeoJSON schemas validated (Point, LineString, Polygon)
- Bounding box checks for spatial queries
- Antimeridian handling in `build_bounding_box_filter`

### 5.3 Rate Limiting

| Bucket | Limit | Window |
|--------|-------|--------|
| `auth` | 10 | 60s |
| `incident_create` | 20 | 60s |
| `incident_evidence` | 12 | 60s |
| `weather` | 30 | 60s |
| `flood_assess` | 30 | 60s |
| `refresh` | 3 | 60s |
| `refresh_read` | 60 | 60s |
| `satellite` | 10 | 60s |
| `routing_calculate` | 20 | 60s |
| `default` | 240 | 60s |

**Implementation:** `SlidingWindowRateLimiter` in `middleware.py` — in-memory, per-process.

### 5.3 Request Body Limits

| Endpoint | Limit |
|----------|-------|
| Default JSON | 1 MB |
| Incident evidence upload | 5 MB |
| Refresh trigger | 4 KB |

**Implementation:** `RequestBodyLimitMiddleware` — buffers and rejects before routing.

---

## 6. Secrets & Credentials

### 6.1 Storage

| Secret | Storage | `repr=False` |
|--------|---------|--------------|
| `RESQNET_TOKEN_SECRET` | Env var | ✅ |
| `RESQNET_COPERNICUS_CLIENT_SECRET` | Env var | ✅ |
| `RESQNET_ROUTING_API_KEY` | Env var | ✅ |
| `RESQNET_TWILIO_AUTH_TOKEN` | Env var | ✅ |
| `RESQNET_FCM_CREDENTIALS_PATH` | Env var (path) | ✅ |
| Database password | `RESQNET_DATABASE_URL` | ✅ (masked in logs) |

### 6.2 Logging

- Structured JSON logging (`StructuredServerErrorMiddleware`)
- Request ID correlation
- **Never logs:** request bodies, headers, credentials, tokens, PII
- Error logs: exception type, method, path, request_id only

---

## 7. Cross-Org Isolation (IDOR Protection)

### 7.1 Pattern

```python
# All repository queries
stmt = select(Model).where(Model.organization_id == actor.organization_id)

# Single-record fetch
row = session.get(Model, id)
if row is None or row.organization_id != actor.organization_id:
    raise NotFoundError(id)  # 404, not 403
```

### 7.2 Test Coverage

| Test | Domain | Verifies |
|------|--------|----------|
| `test_rescue_task_blocks_unavailable_team_and_cross_organization_access` | Phase 3 | Team/task cross-org |
| `test_security_idor_sensitive_destinations_and_rate_limiting` | Phase 4 | Routing assessments cross-org |
| `test_cross_org_idor_and_proximity_filtering` | Phase 5 | Hospital cross-org |
| `test_verification_separation_coordinate_reverification_and_idor_fencing` | Phase 6 | Shelter cross-org |
| `test_resources_phase7.py` | Phase 7 | Resource cross-org |

**All pass:** Cross-org access returns 404 (not 403).

---

## 8. Transport Security

### 8.1 Production Requirements

| Setting | Value |
|---------|-------|
| HTTPS only | Enforced by reverse proxy (Render/Vercel) |
| CORS | Explicit origins only (`RESQNET_CORS_ORIGINS`); no wildcards in prod |
| HSTS | Configured at edge |
| CSP | Recommended at edge |

### 8.2 Development

- Local HTTP allowed
- CORS defaults to `localhost:5173`, `localhost:5174`
- Demo auto-login only on loopback with seeded data

---

## 9. Vulnerability Assessment

### 9.1 OWASP Top 10 Coverage

| Risk | Mitigation |
|------|------------|
| A01: Broken Access Control | RBAC + org scoping + 404 on cross-org |
| A02: Cryptographic Failures | JWT tokens (HS256), HTTPS in prod, secrets in env |
| A03: Injection | SQLAlchemy ORM (parameterized), Pydantic validation |
| A04: Insecure Design | Fail-closed defaults, explicit authorization |
| A05: Security Misconfiguration | `repr=False` secrets, no wildcard CORS, rate limits |
| A06: Vulnerable Components | Pinned dependencies, `pip-audit` in CI |
| A07: Auth Failures | JWT with expiry, refresh rotation, rate-limited login |
| A08: Software Integrity | Signed containers (prod), pinned deps |
| A09: Logging Failures | Structured logs, no PII/secrets, request ID correlation |
| A10: SSRF | Provider URLs from Settings only; validated HTTP(S) on startup |

### 9.2 Specific Findings

| Finding | Severity | Status |
|---------|----------|--------|
| In-memory rate limiter (per-process) | Medium | Acceptable for single-instance; needs Redis for scaling |
| No cryptographic audit integrity | Medium | Documented limitation |
| No correlation IDs | Low | Planned for Phase 8 |
| Demo auto-login on loopback | Low | Controlled by env flags |
| No password complexity policy | Low | Delegated to auth provider in prod |

---

## 10. Test Commands

```bash
# Run all security/RBAC tests
python -m pytest tests/ -k "rbac or security or idor or authorization or rate_limit" -v

# Specific domain tests
python -m pytest tests/test_api.py::test_verification_requires_verifier_role_and_audits_transition -v
python -m pytest tests/test_safe_routing_phase4.py::test_security_idor_sensitive_destinations_and_rate_limiting -v
python -m pytest tests/test_hospitals_phase5.py::test_public_citizen_and_operator_rbac_boundaries -v
python -m pytest tests/test_shelters_phase6.py::test_verification_separation_coordinate_reverification_and_idor_fencing -v
python -m pytest tests/test_resources_phase7.py::test_request_approval_atomic_allocation_release_dispatch_and_verified_delivery -v
```

---

## 11. File References

| File | Purpose |
|------|---------|
| `backend/app/api/dependencies.py` | `require_roles`, `get_current_user` |
| `backend/app/api/middleware.py` | Rate limiting, body limits, error handling |
| `backend/app/core/config.py` | Settings with `repr=False` secrets |
| `backend/app/auth/security.py` | JWT creation/validation |
| `backend/app/incidents/repository.py` | Incident org scoping |
| `backend/app/routing/service.py` | Routing authorization |
| `backend/app/rescue_coordination/repository.py` | Task/team org scoping |
| `backend/app/hospitals/repository.py` | Hospital org scoping |
| `backend/app/shelters/repository.py` | Shelter org scoping |
| `backend/app/resources/repository.py` | Resource org scoping |
| `backend/app/notifications/repository.py` | Alert org scoping |