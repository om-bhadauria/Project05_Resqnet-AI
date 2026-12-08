# Phase 3: Rescue Coordination — Repository Audit & Gap Analysis

**Repository:** `E:\project\RESQNET-AI`  
**Git HEAD at Baseline:** `728c82c0852315d66199602d760eb4d0151fde0b`  
**Alembic Head:** `20261207_0017` (Phase 3 migration revision `20261206_0013`)  
**Baseline Reference:** [rescue-coordination-audit.md](file:///E:/project/RESQNET-AI/docs/phase-3/rescue-coordination-audit.md)

---

## 1. Audited Scope

1. **Backend Domain (`backend/app/rescue_coordination/`):**
   - [schemas.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/schemas.py) — Enums, `extra="forbid"` request schemas, coordinate pair validation, and response envelopes.
   - [repository.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/repository.py) — `RescueRepository` team/task CRUD, optimistic version control, atomic team claim/release, priority overrides, Phase 5/6 destination associations, summary/public summary, assignment history, and audit trail.
   - [prioritization.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/prioritization.py) — Rule-based priority engine (`phase3-rule-priority-v1`).
   - [matching.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/matching.py) — Advisory decision-support team ranking using availability, capability token overlap, workload, and straight-line WGS84 distance.
   - [notifications.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/notifications.py) — `RescueNotificationDispatcher` safe simulation/isolation boundary.
2. **Transport Layer:** [rescue_tasks.py](file:///E:/project/RESQNET-AI/backend/app/api/routes/rescue_tasks.py).
3. **ORM Models & Schema Migration:** [models.py](file:///E:/project/RESQNET-AI/backend/app/core/models.py#L102-L199), [20261206_0013_rescue_coordination.py](file:///E:/project/RESQNET-AI/backend/migrations/versions/20261206_0013_rescue_coordination.py).
4. **Frontend Surfaces:**
   - [RescueCoordinationPanel.tsx](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/RescueCoordinationPanel.tsx), [rescueState.ts](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/rescueState.ts), [App.tsx](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/App.tsx).
   - [IncidentsPage.tsx](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx) (`GET /api/v1/rescue-tasks/public-summary` read-only widget; `apps/main-web` keeps `/teams` disabled by design in [nav.ts](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/nav.ts#L221-L226)).

---

## 2. Genuine Defects Identified & Remediated

| # | Area | Finding | Severity | Fix Applied |
| --- | --- | --- | --- | --- |
| 1 | Optimistic concurrency in `RescueRepository.assign()` | `assign()` executed the conditional SQL `UPDATE rescue_teams` claim *before* validating `payload.expected_version`, mutating session team state unnecessarily on stale-client `409` retries. | Medium | Added fail-fast `expected_version` check in [repository.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/repository.py) prior to claiming `RescueTeamModel`, preserving atomic SQL `WHERE version == current_version` in `_bump_task_version_and_update()`. |
| 2 | Rejected task re-queue state (`rejected -> pending`) | Transitioning `rejected -> pending` released `RescueTeamModel` availability but left `RescueTaskModel.assigned_team_id` pointing to the rejecting unit, blocking re-selection of that unit in UI checks (`assignedToThis`) and misleading operators. | Medium | Cleared `assigned_team_id = None` inside `change_status()` when transitioning `rejected -> pending`, while retaining append-only `rescue_task_assignments` and `audit_events` history. |
| 3 | Notification dedupe cache eviction cliff | `RescueNotificationDispatcher` stored dedupe keys in a plain `set` and called `.clear()` at `> 2000` keys, dropping all recent deduplication protection simultaneously on item 2001. | Low/Medium | Replaced the `set` with a bounded LRU `OrderedDict` (`MAX_DEDUPE_CACHE_SIZE = 2000`) in [notifications.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/notifications.py), evicting only the oldest entry via `popitem(last=False)`. |
| 4 | Independent verification coverage gaps | Lacked automated multi-thread race test (`ThreadPoolExecutor`) for simultaneous team claims and `expected_version` races, DB commit-failure notification suppression test, LRU eviction test, `administrator` role task creation check, and `rejected -> pending` UI state test. | Medium | Added targeted tests in [test_rescue_coordination_phase3.py](file:///E:/project/RESQNET-AI/backend/tests/test_rescue_coordination_phase3.py) and [rescueCoordination.test.mjs](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/rescueCoordination.test.mjs). |

---

## 3. Verified Non-Issues (Already Compliant)

- **Main Web Team Console Boundary:** `Rescue Teams` remains disabled in `apps/main-web` (`nav.ts:221-226`) by architectural design; all dispatch and roster management live in `apps/rescue-dashboard` while `apps/main-web` surfaces only redacted read-only counts from `/rescue-tasks/public-summary`.
- **Team Deletion & Assignment Integrity:** No destructive `DELETE /rescue-teams/{id}` endpoint exists; historical `rescue_task_assignments` rows remain immutable and append-only.
- **UI Conflict Recovery:** `App.tsx` mutation catch handlers (`assignTeam`, `updateTaskStatus`, `overridePriorityAction`, `changeTeamAvailability`) call `await loadOperations(token)` so stale client state refreshes after any `409 Conflict`.
