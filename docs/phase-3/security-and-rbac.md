# Phase 3: Security, RBAC, Concurrency & Privacy Controls

## 1. Role-Based Access Control (RBAC)
All coordination routes enforce `require_roles("rescue_operator", "coordinator", "administrator")`:
- **`citizen`**: Blocked (`403`) from team rosters, task queues, and all mutations.
- **`verifier`**: Retains exclusive authority over incident verification (`POST /incidents/{id}/verification`), blocked (`403`) from rescue task/team dispatch & mutations.
- **`rescue_operator` / `coordinator` / `administrator`**: Authorized for organization rescue coordination (`teams`, `tasks`, `assignments`, `priority override`, `advisory-matches`, `summary`) and reading `review-queue` / `timeline` / `observed-status`.

## 2. Tenant / Organization Isolation (IDOR Protection)
Every single query (`get_team`, `get_task`, `teams_page`, `tasks_page`, `assign`, `change_status`, `override_priority`, `advisory_matches`, `audit_events`, `assignment_history`) scopes on `actor.organization_id`. Cross-organization resource IDs raise `RescueTaskNotFoundError` / `RescueTeamNotFoundError` / `IncidentNotFoundError`, returning `404 not_found` without revealing existence.

## 3. Concurrency & Race-Condition Protection
- **Team Assignment Claim**: Uses conditional SQL `UPDATE rescue_teams SET availability = 'assigned' WHERE id = :id AND organization_id = :org AND availability = 'available'`. Only one concurrent writer can claim an idle team (`rowcount == 1`); competing writers receive `409`.
- **Optimistic Version Control**: Task updates check `expected_version` (when sent) and perform `UPDATE rescue_tasks SET version = version + 1 WHERE id = :id AND version = :current_version`. Stale clients receive `409`.
- **Idempotency**: `Idempotency-Key` deduplicates retries without generating duplicate tasks or audits.

## 4. Privacy & Data Classification
- `rescue_tasks` inherit `is_demo` from their linked `incidents` record.
- `GET /rescue-tasks/public-summary` returns ONLY aggregate numeric counts and status/priority totals — omitting team callsigns, leaders, `contact_reference`, coordinates, and citizen details.
- Notification dispatchers hash/mask destinations to `internal-team-channel:<team_id[:8]>` and never log raw contact numbers or tokens.
