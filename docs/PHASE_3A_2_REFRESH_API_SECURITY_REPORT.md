# Phase 3A.2 — Refresh API Authentication & Audit

Date: 2026-11-06
Repository: `E:\project\RESQNET-AI`
Scope: backend authorization and audit for manual ingestion refresh; no frontend,
scheduler, provider, notification, dependency, migration, or deployment changes.

## 1. Objective

Restrict the four manual ingestion refresh control endpoints to authenticated
operators using the repository's existing bearer-token and role infrastructure,
and record every accepted manual trigger in the existing audit trail.

Routes covered:

- `GET /api/v1/ingestion/refresh`
- `POST /api/v1/ingestion/refresh`
- `GET /api/v1/ingestion/refresh/status`
- `GET /api/v1/ingestion/refresh/{job_id}`

## 2. Inspection result

| Concern | Existing implementation | Decision |
| --- | --- | --- |
| Token format | HMAC-SHA256 bearer token issued by `app/auth/security.py` (`issue_token`, `read_token`) | Reused unchanged |
| Authentication dependency | `get_current_user` in `app/api/dependencies.py`; 401 for missing/invalid/inactive | Reused unchanged |
| Authorization dependency | `require_roles(*roles)`; 403 for role mismatch | Reused unchanged |
| Registered roles | `citizen`, `verifier`, `rescue_operator`; no admin role exists | `rescue_operator` is the narrowest existing operator role |
| Audit storage | `AuditEventModel` / `audit_events` with `organization_id`, `actor_user_id`, `action`, `entity_type`, `entity_id`, `reason`, JSON `details`, `created_at` | Reused; no new table or migration |
| Audit write pattern | Domain repositories add `AuditEventModel` inside their unit of work | Same pattern used here |
| Refresh job storage | `refresh_jobs` with single-flight `active_key`, cooldown, trigger field | Unchanged schema |
| Refresh route dependencies | None; all four routes were anonymous | Guarded now |
| Refresh rate limiting | Middleware bucket `"refresh"` for `POST /api/v1/ingestion/refresh` | Unchanged |
| Main Website operator session | No operator session. Only a citizen token exists (`App.tsx`); `apps/main-web/src/lib/refresh.ts` calls refresh with no token | Not integrated; documented as blocker |
| Rescue Dashboard session | An operator token exists in `apps/rescue-dashboard/src/App.tsx`, but `loadRefreshStatus()` in `apps/rescue-dashboard/src/api.ts` sends no token | Not changed in this phase; documented as blocker |

No role, permission, token format, or audit schema was invented.

## 3. Files modified

| File | Change |
| --- | --- |
| `backend/app/api/routes/refresh.py` | Every route depends on `require_roles("rescue_operator")`; POST passes the authenticated actor into `RefreshService.start` |
| `backend/app/ingestion/refresh.py` | Added `RefreshActor`, trigger/outcome audit writers, actor threading, and outcome audits for completion, unstarted failure, and interrupted recovery |
| `backend/tests/test_refresh_phase1c2.py` | Existing API tests now authenticate as the seeded operator; missing-table test creates all schema except `refresh_jobs` so operator login still works |
| `backend/tests/test_refresh_security_phase3a2.py` | New 23-case authorization, no-side-effect, audit, regression, and public-read suite |
| `docs/PHASE_3A_2_REFRESH_API_SECURITY_REPORT.md` | This report |

Pre-existing unrelated working-tree changes (Citizen App, satellite identity,
`alembic.ini`, other docs and artifacts) were left untouched.

## 4. Authorization decision

`INGESTION_OPERATOR_ROLES = ("rescue_operator",)` in
`backend/app/api/routes/refresh.py:38`, applied to all four routes at lines
53, 68, 87, and 112.

Behaviour:

- Missing, malformed, expired, unknown, or inactive-user credentials → `401`
  ("Authentication is required." / "Invalid or expired token.").
- Authenticated `citizen` or `verifier` → `403` ("Insufficient role permission.").
- `rescue_operator` → the existing behaviour (202/200/409/429/404) is preserved.

The dependency chain (`require_roles` → `get_current_user` → `HTTPBearer`)
resolves identity from the `Authorization: Bearer` header and the server-side
user row. No request body, query parameter, or client-supplied identity is
trusted for authorization.

## 5. Audit behaviour

Constants in `backend/app/ingestion/refresh.py:55-57`:

- entity type: `refresh_job`
- accepted trigger: `ingestion.refresh.requested`
- final outcome: `ingestion.refresh.completed`

Accepted trigger (`RefreshJobStore.create`, `refresh.py:274`):

- Written in the **same transaction** as the `refresh_jobs` row. A rejected or
  rolled-back request leaves neither a job nor an audit event.
- Fields: `organization_id` and `actor_user_id` from the authenticated
  `UserModel`; `entity_type="refresh_job"`; `entity_id` = job UUID;
  `created_at` = job request time.
- `details`: `trigger="manual"`, `job_id`, `requested_providers`
  (comma-joined provider IDs).

Final outcome (`RefreshJobStore.finish`, `fail_unstarted`,
`recover_interrupted`):

- `outcome` = `succeeded` / `partial` / `failed` / `interrupted`.
- `details` also carries `providers_completed`, `providers_failed`, `received`,
  `accepted`, `rejected` and repeats `trigger`, `job_id`,
  `requested_providers`.
- Written atomically with the terminal job state.
- Interrupted recovery looks up the original requested audit row so the
  original actor and organization are retained; legacy jobs without a
  requested audit are still recorded with a null actor.
- A worker that cannot be scheduled or built records `failed` before the
  request returns 503.

Details are string-only. Passwords, tokens, `Authorization` headers, client
addresses, provider URLs, and provider payloads are never written to audit
events or job rows. Tests assert both the audit text and job response contain
no token, header name, provider host, or URL.

Rejected requests produce no audit event:

- `401`/`403` stop at the dependency before `start()`.
- `422` invalid provider lists stop at `_validate()` before `create()`.
- `409` single-flight and `429` cooldown/rate-limit stop before the insert;
  conflict/cooldown tests confirm the audit count stays at one for one
  accepted trigger.

## 6. Preserved refresh behaviour

- Rate limiting is unchanged: the `"refresh"` middleware bucket still applies
  before the route dependency, so anonymous or unauthorized floods are bounded.
- Single-flight is unchanged: the `active_key="global"` unique constraint and
  the 409 conflict response with the active job ID still work for operators.
- Cooldown is unchanged: 429 with `Retry-After` still applies after a run.
- Job execution, provider isolation, recovery, and response shapes are
  unchanged. `RefreshActor` is optional at the service layer so existing
  internal/direct callers keep working; the HTTP route always supplies it.

## 7. Tests added

`backend/tests/test_refresh_security_phase3a2.py` (23 cases):

- Anonymous, invalid-token, and non-Bearer-scheme rejection for all four
  routes (401), with zero jobs, zero audits, and zero provider calls.
- Citizen and verifier rejection for all four routes (403), with the same
  zero-side-effect assertions.
- Operator success across POST, job detail, status, and history.
- Requested-audit correctness: actor ID, organization ID, entity/job ID,
  action, timestamp, trigger, and provider list.
- Completed-audit correctness: outcome and per-job counters.
- Invalid provider request rejected before any job or audit.
- Conflict and cooldown rejections add no duplicate trigger audit.
- Authorized rate limiting and single-flight regressions.
- Credential/URL leakage checks on audit rows and API responses.
- Interrupted recovery writes an `interrupted` outcome with the original actor.
- Unstartable worker writes a `failed` outcome.
- Public `/api/v1/events` and `/api/v1/sources` remain readable anonymously.

## 8. Commands and results

Run from `E:\project\RESQNET-AI` with the project virtual environment.

```text
.venv/Scripts/python.exe -m pytest backend/tests/test_refresh_phase1c2.py backend/tests/test_refresh_security_phase3a2.py -q
41 passed in 23.08s
```

```text
.venv/Scripts/python.exe -m pytest backend/tests/test_api.py backend/tests/test_demo_session.py backend/tests/test_hardening.py backend/tests/test_events_phase1a.py backend/tests/test_sources_phase1a.py backend/tests/test_provider_reliability_phase3a1.py -q
97 passed in 40.66s
```

```text
.venv/Scripts/python.exe -m pytest backend/tests -q
519 passed, 3 skipped in 153.61s (0:02:33)
```

Baseline before this phase was 496 passed, 3 skipped; the 23 new cases account
for the delta. The default temporary test directory is on `E:` (31 GiB free at
run time), which satisfies the storage reserve guard noted in Phase 3A.1.

## 9. Database and migration safety

No schema change was required. `audit_events` and `refresh_jobs` already exist
with every column used. No Alembic revision was created or applied. The active
database and its data were not opened for migration. Tests used isolated
temporary SQLite databases only.

## 10. Frontend compatibility and blockers

### B-3A2-01 — Main Website cannot trigger or inspect refresh (High for that feature)

`apps/main-web/src/lib/refresh.ts:286` posts to `ingestion/refresh` and polls
the job without an `Authorization` header. The API helper supports an optional
token (`apps/main-web/src/lib/api.ts:329`), but the Main Website has only a
citizen login (`apps/main-web/src/App.tsx:606`). There is no operator session
to borrow and no privileged credential is stored in frontend configuration.

Consequence: the Main Website live-refresh control now receives `401`. This is
intentional and was not weakened to preserve anonymous refresh. Public event
and source reads are unaffected. A future authorized phase must add a real
operator sign-in/session to the Main Website (or move the control to an
operator-only surface) before the refresh UI works again.

### B-3A2-02 — Rescue Dashboard status panel now unauthorized (Medium)

`apps/rescue-dashboard/src/api.ts:294` requests
`/ingestion/refresh/status` without a token, although the dashboard already
holds an operator token in `App.tsx`. The status poll in `App.tsx:254` will now
show an authorization error. No Rescue Dashboard change was made, per the
phase restriction. The minimal future fix is to pass the existing operator
token to `loadRefreshStatus` (and catch 401/403 explicitly); no backend change
would be needed.

### Public surface

`GET /api/v1/events` and `GET /api/v1/sources` remain public; this is verified
by automated tests and by no guard being added to those routers.

## 11. Safety and scope compliance

- No scheduler, automatic trigger, new provider, external notification,
  dependency upgrade, deployment, Citizen App change, or Rescue Dashboard
  change.
- No unrelated refactoring; only the refresh route, refresh service, and their
  tests changed.
- No secrets, tokens, headers, or provider payloads are logged or audited.
- No active database or migration was modified.
- Pre-existing worktree changes and user data were preserved.

## 12. Next authorized step

Choose one, with separate approval:

1. Add an operator session to the Main Website and send its bearer token from
   the refresh controller.
2. Or pass the Rescue Dashboard's existing operator token to
   `loadRefreshStatus` and add an operator refresh control there.
