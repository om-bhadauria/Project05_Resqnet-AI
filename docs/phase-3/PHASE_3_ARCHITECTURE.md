# Phase 3: Rescue Coordination — Architecture & Schema Reference

**Primary Baseline:** [architecture-and-state-machine.md](file:///E:/project/RESQNET-AI/docs/phase-3/architecture-and-state-machine.md) | [database-migrations.md](file:///E:/project/RESQNET-AI/docs/phase-3/database-migrations.md) | [api-contracts.md](file:///E:/project/RESQNET-AI/docs/phase-3/api-contracts.md)

---

## 1. Modular Monolith Layout

```text
apps/rescue-dashboard (React/Vite)        apps/main-web (React/Vite)
  ├── RescueCoordinationPanel.tsx          └── IncidentsPage.tsx (read-only public-summary)
  ├── OperationsView.tsx
  ├── rescueState.ts (pure helpers)
  └── api.ts
           │                                       │
           ▼ Authenticated API (Bearer JWT)         ▼ Unauthenticated Read-Only Aggregate
backend/app/api/routes/rescue_tasks.py (FastAPI transport + commit_or_raise + post-commit dispatch)
           │
           ▼
backend/app/rescue_coordination/
  ├── repository.py      (RescueRepository: CRUD, locks, FSM, audits, Phase 5/6 links)
  ├── schemas.py         (Strict Pydantic contracts, extra="forbid", coordinate validators)
  ├── prioritization.py  (Deterministic rule scoring: phase3-rule-priority-v1)
  ├── matching.py        (Advisory ranking: availability + keywords + workload + WGS84 haversine)
  └── notifications.py   (RescueNotificationDispatcher: bounded LRU dedupe + simulation guard)
           │
           ▼
backend/app/core/models.py (RescueTeamModel, RescueTaskModel, RescueTaskAssignmentModel, AuditEventModel)
```

---

## 2. Persistence Schema & Migration (`20261206_0013`)

Migration: [20261206_0013_rescue_coordination.py](file:///E:/project/RESQNET-AI/backend/migrations/versions/20261206_0013_rescue_coordination.py) (`down_revision = "20261206_0012"`, SQLite batch-alter + PostgreSQL compatible).

### Tables & Key Columns
1. **`rescue_teams` (`RescueTeamModel`, [models.py#L102-L123](file:///E:/project/RESQNET-AI/backend/app/core/models.py#L102-L123)):**
   - Unique per org: `UniqueConstraint("organization_id", "name", name="uq_team_organization_name")`.
   - Core + Phase 3 fields: `capability`, `specialization`, `capabilities` (JSON), `team_leader`, `member_count` (default `1`), `contact_reference` (internal redacted), `operating_area`, optional base `latitude`/`longitude`, `availability`, `is_demo`, `status_updated_at`, `created_at`, `updated_at`.
2. **`rescue_tasks` (`RescueTaskModel`, [models.py#L125-L174](file:///E:/project/RESQNET-AI/backend/app/core/models.py#L125-L174)):**
   - Indexes: `ix_rescue_tasks_org_status`, `ix_rescue_tasks_org_priority`, `ix_rescue_tasks_org_incident`, `ix_rescue_tasks_assigned_team`.
   - Unique idempotency constraint: `uq_rescue_tasks_org_idempotency` on `(organization_id, idempotency_key)`.
   - Priority & audit fields: `priority`, `priority_score`, `priority_factors` (JSON), `priority_override_reason`, `priority_overridden_by`.
   - Lifecycle fields: `status`, `version` (server default `1`), `description`, `completion_notes`, `outcome`, `rejection_reason`, timestamps (`accepted_at`, `en_route_at`, `on_scene_at`, `completed_at`, `cancelled_at`, `rejected_at`, `created_at`, `updated_at`).
   - Cross-phase nullable FKs: `destination_facility_id` (`medical_facilities.id`, Phase 5) and `destination_shelter_id` (`shelters_safe_zones.id`, Phase 6).
3. **`rescue_task_assignments` (`RescueTaskAssignmentModel`, [models.py#L176-L186](file:///E:/project/RESQNET-AI/backend/app/core/models.py#L176-L186)):**
   - Immutable assignment ledger storing `rescue_task_id`, `previous_team_id`, `assigned_team_id`, `actor_user_id`, `reason`, and `assigned_at`.

---

## 3. Transport Endpoint Summary (`backend/app/api/routes/rescue_tasks.py`)

- **Teams:** `GET /rescue-teams`, `POST /rescue-teams`, `PATCH /rescue-teams/{team_id}`, `PATCH /rescue-teams/{team_id}/availability`
- **Tasks & Queries:** `GET /rescue-tasks`, `GET /rescue-tasks/{task_id}`, `POST /rescue-tasks` (`Idempotency-Key` supported), `GET /rescue-tasks/advisory-matches`, `GET /rescue-tasks/summary`, `GET /rescue-tasks/public-summary` (unauthenticated aggregate counts only)
- **Mutations & Audits:** `POST /rescue-tasks/{task_id}/assignments`, `PATCH /rescue-tasks/{task_id}/status`, `PATCH /rescue-tasks/{task_id}/priority`, `PATCH /rescue-tasks/{task_id}/facility`, `PATCH /rescue-tasks/{task_id}/shelter`, `GET /rescue-tasks/{task_id}/assignments`, `GET /rescue-tasks/{task_id}/audit`
