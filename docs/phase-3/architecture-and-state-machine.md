# Phase 3: Rescue Coordination — Architecture & State Machines

## 1. Domain Boundaries

Phase 3 resides within the existing modular monolith architecture:
- **Backend Domain (`backend/app/rescue_coordination/`):**
  - `schemas.py` — Enums (`TeamAvailability`, `RescueTaskStatus`, `RescueTaskPriority`, `RescueTaskOutcome`) and Pydantic request/response contracts.
  - `repository.py` — `RescueRepository` managing team lifecycle, task creation, optimistic concurrency, conditional team claims, audit events, summaries, and advisory matching delegation.
  - `prioritization.py` — Explainable rule-based heuristic `compute_task_priority()`.
  - `matching.py` — Advisory team ranking `advisory_team_matches()` using `app.core.geo.haversine_km`.
  - `notifications.py` — `RescueNotificationDispatcher` boundary integrating with `app.notifications.providers`.
- **Transport (`backend/app/api/routes/rescue_tasks.py`):** Thin FastAPI routers translating payloads, caller role scope, and HTTP error mappings (via `backend/app/main.py`), plus calling `commit_or_raise(session)` before dispatching notifications.
- **Frontend (`apps/rescue-dashboard` & `apps/main-web`):**
  - `RescueCoordinationPanel.tsx` renders full team/task/advisory/audit controls inside `OperationsView.tsx`.
  - `apps/main-web/src/pages/IncidentsPage.tsx` consumes `GET /api/v1/rescue-tasks/public-summary` strictly read-only.

---

## 2. Rescue Team Availability State Machine

Valid states (`TeamAvailability`):
- `available` — Ready for task assignment
- `monitoring` — Standby/monitoring (cannot be auto-assigned without operator moving to `available`)
- `assigned` — Actively assigned to a task
- `en_route` — En route on an assigned task
- `on_scene` — Operating at the incident site
- `busy` — Occupied on another operation
- `unavailable` — Temporarily out of service
- `offline` — Out of shift/disconnected

### Operational Rules
1. Only teams in `available` state can be atomically claimed by `POST /rescue-tasks/{task_id}/assignments` (`UPDATE ... WHERE availability = 'available'`).
2. Teams owning an active task (`assigned`, `accepted`, `en_route`, `on_scene`, `in_progress`) are blocked (`409`) from manual transitions to `available`, `monitoring`, `unavailable`, or `offline`.
3. Completing, cancelling, rejecting, or reassigning a task releases the prior team back to `available` once no other active tasks reference that team.

---

## 3. Rescue Task Lifecycle State Machine

Valid states (`RescueTaskStatus`):
- `draft` -> `{pending, cancelled}` (can also transition directly to `assigned` via `assign()`)
- `pending` -> `{cancelled}` (transitions to `assigned` via `assign()`)
- `assigned` -> `{accepted, en_route, on_scene, in_progress, completed, cancelled, rejected}`
- `accepted` -> `{en_route, on_scene, in_progress, cancelled, rejected}`
- `en_route` -> `{on_scene, in_progress, cancelled, rejected}`
- `on_scene` -> `{in_progress, completed, cancelled}`
- `in_progress` -> `{completed, cancelled}`
- `rejected` -> `{pending, cancelled}` (or directly assignable via `assign()`)
- `completed` -> `{}` (terminal)
- `cancelled` -> `{}` (terminal)

### Optimistic Concurrency & Idempotency
- Every task mutation executes `_bump_task_version_and_update()` checking optional `expected_version` and matching `WHERE id = :id AND version = :current_version` atomically, returning `409` on concurrent writes.
- `POST /rescue-tasks` honors `Idempotency-Key` header or body `idempotency_key` scoped uniquely by `(organization_id, idempotency_key)` to prevent duplicate task creation on retries.
