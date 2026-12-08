# Phase 3: Rescue Task & Team Lifecycle State Machines

**Source of Truth:** [repository.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/repository.py#L95-L133) | [schemas.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/schemas.py) | [rescueState.ts](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/rescueState.ts)

---

## 1. Rescue Task Finite State Machine (`ALLOWED_TASK_TRANSITIONS`)

- **`draft`** → `{pending, cancelled}` (and directly assignable to `assigned` via `assign()`)
- **`pending`** → `{cancelled}` (assignable to `assigned` via `assign()`)
- **`assigned`** → `{accepted, en_route, on_scene, in_progress, completed, cancelled, rejected}`
- **`accepted`** → `{en_route, on_scene, in_progress, cancelled, rejected}`
- **`en_route`** → `{on_scene, in_progress, cancelled, rejected}`
- **`on_scene`** → `{in_progress, completed, cancelled}`
- **`in_progress`** → `{completed, cancelled}`
- **`rejected`** → `{pending, cancelled}` (note: transitioning `rejected -> pending` clears `assigned_team_id` to `None` while retaining full assignment and audit logs)
- **`completed`** → `{}` *(terminal)*
- **`cancelled`** → `{}` *(terminal)*

### Incident Eligibility Gate
Tasks can only be created for organization incidents whose `verification_status` is `"corroborated"` or `"verified"`. Unverified or rejected incidents are rejected with HTTP `409 Conflict`.

### Lifecycle Timestamps & Outcome Capture
- `accepted` → sets `accepted_at`
- `en_route` → sets `en_route_at`
- `on_scene` → sets `on_scene_at`
- `completed` → sets `completed_at`, `completion_notes` (defaults to `reason` if omitted), and `outcome` (`RescueTaskOutcome`, defaults to `"resolved_on_site"`)
- `cancelled` → sets `cancelled_at` (and optional `completion_notes`)
- `rejected` → sets `rejected_at`, `rejection_reason = reason`

---

## 2. Rescue Team Availability Synchronization

Valid states (`TeamAvailability`): `available`, `monitoring`, `assigned`, `en_route`, `on_scene`, `busy`, `unavailable`, `offline`.

1. **Creation Guard:** New teams cannot start in active dispatch states (`assigned`, `en_route`, `on_scene`).
2. **Atomic Claim (`assign()`):** Validates `expected_version` first, then executes conditional SQL:
   `UPDATE rescue_teams SET availability = 'assigned' WHERE id = :team_id AND organization_id = :org AND availability = 'available'`.
   Competes cleanly with concurrent threads/transactions so only one writer (`rowcount == 1`) wins and others receive `409 Conflict`.
3. **Status Coupling:**
   - Task moves to `en_route` → assigned team moves to `en_route`
   - Task moves to `on_scene` → assigned team moves to `on_scene`
   - Task moves to `accepted` / `in_progress` → assigned team stays `assigned`
   - Task moves to `completed`, `cancelled`, or `rejected` (or is reassigned to another team) → `_release_team_if_idle()` releases the prior team back to `available` once no other active task (`assigned`, `accepted`, `en_route`, `on_scene`, `in_progress`) references it.
4. **Manual Release Lock:** Manual `PATCH /rescue-teams/{team_id}/availability` rejects (`409`) attempts to mark a team `available`, `monitoring`, `unavailable`, or `offline` while it still owns an active task.

---

## 3. Optimistic Concurrency & Idempotency

- **Version Locking:** `_bump_task_version_and_update()` verifies optional `expected_version` and performs `UPDATE rescue_tasks SET version = version + 1 WHERE id = :id AND organization_id = :org AND version = :current_version`. Concurrent version conflicts raise `RescueWorkflowError` (`409 Conflict`).
- **Task Creation Idempotency:** `POST /rescue-tasks` accepts `Idempotency-Key` header or `idempotency_key` body field uniquely scoped per `(organization_id, idempotency_key)`, returning the previously created task cleanly on retries.
