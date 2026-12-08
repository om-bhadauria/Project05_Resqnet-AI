# Phase 3: Rescue Coordination — API Contracts

Base prefix: `/api/v1`  
Error envelope: `{"error": {"code": str, "message": str, "details": [...] | null}, "meta": {"request_id": str}}`

---

## 1. Rescue Teams

| Method & Path | Roles | Purpose | Notes |
| --- | --- | --- | --- |
| `GET /rescue-teams` | `rescue_operator`, `coordinator`, `administrator` | List organization teams | Supports `availability`, `specialization`, `q`, `limit`, `offset` (`PaginatedResponseMeta` when paginated). |
| `POST /rescue-teams` | `rescue_operator`, `coordinator`, `administrator` | Register a rescue team | Enforces org-unique team `name` (`409`); rejects initial `assigned`/`en_route`/`on_scene` status. |
| `PATCH /rescue-teams/{team_id}` | `rescue_operator`, `coordinator`, `administrator` | Update team metadata | Requires audit `reason`; validates paired lat/lon WGS84 coordinates. |
| `PATCH /rescue-teams/{team_id}/availability` | `rescue_operator`, `coordinator`, `administrator` | Transition team availability | Blocks releasing a team (`409`) if owning an active task. |

---

## 2. Rescue Tasks & Coordination

| Method & Path | Roles | Purpose | Notes |
| --- | --- | --- | --- |
| `GET /rescue-tasks` | `rescue_operator`, `coordinator`, `administrator` | List/filter coordination tasks | Supports `status`, `priority`, `incident_id`, `team_id`, `is_demo`, `q`, `limit`, `offset`. |
| `GET /rescue-tasks/{task_id}` | `rescue_operator`, `coordinator`, `administrator` | Task detail | Org-isolated (`404` across orgs). |
| `POST /rescue-tasks` | `rescue_operator`, `coordinator`, `administrator` | Create task (`draft` / `pending`) | Requires `corroborated`/`verified` incident (`409` otherwise); supports `Idempotency-Key` & optional `team_id`. |
| `POST /rescue-tasks/{task_id}/assignments` | `rescue_operator`, `coordinator`, `administrator` | Assign or reassign team | Atomic claim (`409` if team unavailable or task version conflict); appends `rescue_task_assignments`. |
| `PATCH /rescue-tasks/{task_id}/status` | `rescue_operator`, `coordinator`, `administrator` | Advance lifecycle status | Supports `completion_notes`, `outcome`, `expected_version`; syncs team availability & audit trail. |
| `PATCH /rescue-tasks/{task_id}/priority` | `rescue_operator`, `coordinator`, `administrator` | Audited manual priority override | Records `priority_override_reason`, `priority_overridden_by`, and `rescue_task.priority_overridden`. |
| `GET /rescue-tasks/{task_id}/assignments` | `rescue_operator`, `coordinator`, `administrator` | Assignment history | Ordered oldest-first. |
| `GET /rescue-tasks/{task_id}/audit` | `rescue_operator`, `coordinator`, `administrator` | Task audit trail | Returns `AuditListEnvelope` with string `details` dict. |
| `GET /rescue-tasks/advisory-matches?incident_id=...` | `rescue_operator`, `coordinator`, `administrator` | Advisory team ranking | Computes fit, workload, straight-line WGS84 distance (if coords exist), and priority score. |
| `GET /rescue-tasks/summary` | `rescue_operator`, `coordinator`, `administrator` | Organization operational summary | Task/team counts scoped to caller org. |
| `GET /rescue-tasks/public-summary` | Public (unauthenticated allowed) | Read-only aggregate summary | Redacted counts only; ZERO team names, leaders, contacts, coordinates, or PII. |
