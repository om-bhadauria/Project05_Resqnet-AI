# Phase 3: Rescue Coordination — Baseline Audit

**Audit Date:** 2026-12-06  
**Repository:** `E:\project\RESQNET-AI`  
**Git Baseline:** `728c82c0852315d66199602d760eb4d0151fde0b`  
**Scope:** Existing backend `rescue_coordination` domain, ORM models, RBAC/authentication, `apps/rescue-dashboard`, notification boundary, and automated tests.

---

## 1. Existing Backend Architecture

### 1.1 ORM Models (`backend/app/core/models.py`)
- **`RescueTeamModel` (`rescue_teams`)** — Lines 101–109:
  - Fields: `id`, `organization_id` (indexed FK), `name` (unique per organization via `uq_team_organization_name`), `capability`, `availability` (default `"available"`), `is_demo` (default `True`).
  - **Missing operational fields:** `specialization`, `capabilities` JSON list, `team_leader`, `member_count`, `contact_reference` (protected internal contact ref), `operating_area`, `latitude`/`longitude` (optional base coordinates), `updated_at`.
- **`RescueTaskModel` (`rescue_tasks`)** — Lines 112–126:
  - Fields: `id`, `organization_id` (indexed FK), `incident_id` (indexed FK), `assigned_team_id` (nullable FK), `created_by_user_id` (FK), `title`, `priority`, `status` (default `"draft"`), `is_demo`, `created_at`, `updated_at`.
  - **Missing operational fields:** `notes`/`description`, `priority_score`, `priority_factors` JSON, `priority_override_reason`, `completion_notes`, `outcome`, `rejected_reason`, lifecycle timestamps (`accepted_at`, `en_route_at`, `on_scene_at`, `completed_at`, `cancelled_at`, `rejected_at`), optimistic concurrency `version`.
- **`RescueTaskAssignmentModel` (`rescue_task_assignments`)** — Lines 129–139:
  - Immutable append-only log storing `id`, `rescue_task_id`, `previous_team_id`, `assigned_team_id`, `actor_user_id`, `reason`, `assigned_at`.
- **`AuditEventModel` (`audit_events`)**:
  - Records `organization_id`, `entity_type` (`"rescue_task"`, `"incident"`, and extendable to `"rescue_team"`), `entity_id`, `action`, `actor_user_id`, `reason`, `details`, `created_at`.

### 1.2 Domain Schemas, Repository & Routes
- **`backend/app/rescue_coordination/schemas.py`:**
  - `TeamAvailability`: `available`, `monitoring`, `unavailable`, `assigned`.
  - `RescueTaskStatus`: `draft`, `assigned`, `in_progress`, `completed`, `cancelled`.
- **`backend/app/rescue_coordination/repository.py` (`RescueRepository`):**
  - Supports `teams()`, `tasks()`, `get_task()`, `create_task()`, `assign()`, `change_status()`, `audit_events()`, `assignment_history()`.
  - `create_task()` enforces incident existence inside `user.organization_id`, enforces `verification_status in ("corroborated", "verified")`, inherits `is_demo`, and records `rescue_task.created`.
  - `assign()` verifies the target team is `"available"` and in the same organization, transitions previous team (if any) back to `"available"`, sets the new team to `"assigned"`, sets task status to `"assigned"`, appends `RescueTaskAssignmentModel`, and logs `rescue_task.assigned`.
  - `change_status()` allows only `draft -> cancelled`, `assigned -> in_progress | cancelled`, `in_progress -> completed | cancelled`, releasing `assigned_team_id` back to `"available"` on `completed`/`cancelled`.
- **`backend/app/api/routes/rescue_tasks.py`:**
  - 7 routes: `GET /rescue-teams`, `GET /rescue-tasks`, `POST /rescue-tasks`, `POST /rescue-tasks/{task_id}/assignments`, `PATCH /rescue-tasks/{task_id}/status`, `GET /rescue-tasks/{task_id}/assignments`, `GET /rescue-tasks/{task_id}/audit`.
  - All 7 require `require_roles("rescue_operator")`.

### 1.3 Baseline Gaps & Defects Identified
1. **No Team Management CRUD / Availability Transitions:** Teams can only be seeded or created in SQL; no endpoint exists to register a team, update team specialization/roster metadata, or transition team availability (`available`, `monitoring`, `unavailable`, `offline`, etc.) while blocking release if actively assigned.
2. **Incomplete Task Lifecycle:** Missing `pending`, `accepted`, `en_route`, `on_scene`, `rejected` workflow stages, completion notes/outcome capture, and full status timestamps. Existing `draft` state must remain backward-compatible.
3. **Concurrency & Double-Assignment Hardening Needed:** `assign()` reads and mutates ORM attributes in memory without atomic optimistic-lock/version check (`version` conditional update or explicit row-state re-verification inside transaction).
4. **No Explainable Task Prioritization or Override Audit:** Task priority is currently an arbitrary user string (`low|medium|high|critical`) without risk/severity/verification/staleness scoring or audited manual override tracking.
5. **No Advisory Team Matching / Workload Visibility:** Operators have no ranked recommendation combining availability, specialization fit, active workload, and honest straight-line distance (when coordinates exist on both incident and team).
6. **No Pagination / Filtering / Queue Summary / Public Summary:** `GET /rescue-tasks` and `GET /rescue-teams` return unbounded flat lists without search/status/priority filters or summary counts, and `apps/main-web` has no safe, redacted read-only operational rescue summary endpoint.
7. **No Notification Boundary Integration:** Rescue task assignment/acceptance/completion transitions do not dispatch internal simulated notifications via `app.notifications.providers` (keeping real SMS/push strictly disabled).
8. **Role System Mismatch (`coordinator` / `administrator` vs `rescue_operator`):**
   - `seed.py` seeds 4 users: `citizen`, `verifier`, `rescue_operator`, `coordinator`.
   - `RescueTasks` routes allow only `rescue_operator`, locking out `coordinator` / `administrator` oversight or coordination where appropriate, while `apps/rescue-dashboard/src/App.tsx` rejects `coordinator` and `administrator` at login (`REVIEW_ROLES = ["verifier", "rescue_operator"]`) even though `AlertOperationsPanel.tsx` explicitly checks for `coordinator` and `administrator`.
9. **Frontend Timeline Filter Bug (`apps/rescue-dashboard/src/rescueState.ts`):**
   - `filterTimelineEvents(..., "task")` matches `e.entity_type === "rescue-task" || e.entity_type === "task"`, whereas backend audit logs emit `entity_type == "rescue_task"` (underscore), hiding rescue-task events in the Tasks filter tab.
10. **Frontend Rescue Coordination UX Gaps (`OperationsView.tsx` & `App.tsx`):**
    - No standalone team creation/edit/availability controls.
    - No custom task creation modal/form (hardcoded title `"Coordination: <label>"` and automatic immediate assignment).
    - No `draft` / `pending` / `accepted` / `en_route` / `on_scene` / `rejected` task progression UI, no completion notes/outcome input, no task-level audit/assignment timeline drawer, no task filters/pagination, and `operationFeedback` renders errors with neutral styling without refreshing on `409` conflict.

---

## 2. Baseline Verification Snapshot
Before Phase 3 modifications:
- `python -m pytest --basetemp=E:/resqnet-test-tmp/phase3-baseline -k "rescue" backend/tests tests`: **6 passed**, 1253 deselected (exit code `0`).
- `npm --prefix apps/rescue-dashboard test`: **59 passed, 0 failed** (exit code `0`).
