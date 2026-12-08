# Phase 3: RBAC, Tenant Isolation & Security Controls

**Source Modules:** [rescue_tasks.py](file:///E:/project/RESQNET-AI/backend/app/api/routes/rescue_tasks.py) | [repository.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/repository.py) | [notifications.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/notifications.py)

---

## 1. Role-Based Access Control (RBAC)

- **`COORDINATOR_ROLES`:** `("rescue_operator", "coordinator", "administrator")`. All operational team and task read/write endpoints enforce `require_roles(*COORDINATOR_ROLES)`.
- **Unauthenticated Callers:** Rejected with HTTP `401 Unauthorized` on all operational endpoints. Only `GET /api/v1/rescue-tasks/public-summary` permits unauthenticated access.
- **`citizen` & `verifier`:** Rejected with HTTP `403 Forbidden` across `/rescue-teams*` and `/rescue-tasks*`. Conversely, `coordinator` and `rescue_operator` remain barred (`403`) from mutating incident verification (`POST /incidents/{id}/verification`), preserving strict separation of duties between incident triage verification and rescue dispatch.
- **`administrator`:** Authorized for rescue coordination oversight alongside `rescue_operator` and `coordinator`.

---

## 2. Multi-Tenant / Organization Isolation (IDOR Prevention)

Every query and update inside `RescueRepository` filters strictly by `self.organization_id` (`actor.organization_id`):
- Team lookups/updates/availability checks
- Task lookups/filters/status transitions/assignments/priority overrides
- Audit log and assignment history endpoints
- Incident resolution and Phase 5 facility / Phase 6 shelter validation

Cross-organization team, task, incident, facility, or shelter IDs raise domain `NotFoundError` classes mapped to HTTP `404 not_found`, leaking no tenant existence metadata.

---

## 3. Input Validation, Coordinates & Secret Hygiene

- **Strict Pydantic Models:** Request schemas use `extra="forbid"`, trim whitespace, require non-empty audit reasons, and enforce length bounds.
- **WGS84 Coordinate Pairing:** `RescueTeamCreate` and `RescueTeamUpdate` reject partial lat/lon pairs and enforce `-90 <= lat <= 90` and `-180 <= lon <= 180`.
- **Audit Trail (`audit_events`):** Every team creation, profile update, availability transition, task creation, assignment, lifecycle transition, priority override, and destination link records an organization-scoped audit event containing `actor_user_id`, `action`, `reason`, and safe string metadata.
- **Zero-PII Public Summary & Notification Masking:**
  - `GET /rescue-tasks/public-summary` strips team names/callsigns, leader names, `contact_reference`, coordinates, notes, and user emails, returning strictly aggregate counts.
  - `RescueNotificationDispatcher._safe_channel_target()` emits `internal-team-channel:<team_id[:8]>` rather than raw `contact_reference` phone numbers or user contacts.
- **Simulation Isolation (`is_demo`):** Tasks inherit `is_demo` from their parent incident so demo records remain visibly flagged downstream and are blocked from real notification delivery.
