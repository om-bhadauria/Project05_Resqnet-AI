# Phase 3A.5A — Live Operator Authentication and Refresh Verification

**Repository:** `E:\project\RESQNET-AI`
**Date:** 2026-11-06
**Status:** Verified against the local backend and local database. No source, migration, dependency, deployment, or signing change was made. One authorized manual refresh job was executed, as permitted by the phase brief.

**Basis**

- `docs/PHASE_3A_2_REFRESH_API_SECURITY_REPORT.md`
- `docs/PHASE_3A_3_OPERATOR_ACCESS_DESIGN_REPORT.md`
- `docs/PHASE_3A_4_OPERATOR_ACCESS_IMPLEMENTATION_REPORT.md`

---

## 1. Scope and outcome

The implemented public-first operator sign-in and protected ingestion refresh flow were exercised end to end in a local browser against the real local backend:

- public pages opened with no session;
- the operator entry opened the discreet sign-in page;
- a wrong password, a wrong-role account, and a valid `rescue_operator` account were each handled as designed;
- the session lived only in browser memory, was cleared by reload, and logout restored public browsing;
- anonymous and wrong-role refresh requests were rejected without creating a job;
- one authorized manual refresh created exactly one job with a bearer token on the POST and on every poll;
- the database recorded the job and exactly two audit events naming the operator, organization, and job ID.

No source file was changed during this phase. Only this report was added.

---

## 2. Pre-flight safety

### 2.1 Worktree

`git status --short` showed the pre-existing Phase 3A.4 worktree changes (modified Main Website/backend files plus untracked operator-session files and reports). Nothing was reset, reverted, staged, or committed. The only file created in this phase is this report.

### 2.2 Database identity

- **Path:** `E:\project\RESQNET-AI\resqnet-local.db` (the repository-root SQLite database resolved by `LOCAL_SQLITE_URL = "sqlite:///./resqnet-local.db"` with the backend started from the repository root).
- **Alembic revision:** `20261103_0007`
- **Integrity check:** `ok`
- No migration, reseed, reset, backup restore, or schema change was performed. Seeded demo users already existed, so backend startup seeding inserted nothing.

### 2.3 Seeded accounts inspected (no hashes or credentials exposed)

| Email | Role | Active |
| --- | --- | --- |
| `citizen@demo.resqnet.local` | `citizen` | yes |
| `verifier@demo.resqnet.local` | `verifier` | yes |
| `operator@demo.resqnet.local` | `rescue_operator` | yes |

All belong to organization `20000000-0000-4000-8000-000000000001`. Password hashes were never queried or printed. No account was created.

### 2.4 Credential handling

The demo password was never placed in tool arguments, report text, or logs. A temporary localhost-only broker (`127.0.0.1:8765`) read `Settings.from_environment().demo_password` from the backend configuration and returned the seeded demo email/password pair to the page origin `http://127.0.0.1:5173`. The broker was stopped after verification. Bearer tokens stayed inside page scripts and were only observed as header-presence, scheme, and length.

### 2.5 Baseline database counts (before any refresh)

| Table | Rows |
| --- | --- |
| `refresh_jobs` | 8 |
| `audit_events` | 16 |
| active refresh jobs (`active_key` not null) | 0 |
| `disaster_events` | 920 |
| `data_sources` | 3 |
| `incidents` | 4 |

Latest pre-existing job: `73c8e212-65c7-42f2-91c8-62af4611eaac` (`succeeded`, requested `2026-11-03 01:22:03`), cooldown long expired.

---

## 3. Services and browser

| Component | Detail |
| --- | --- |
| Backend | Started by this phase on `http://127.0.0.1:8000`: `.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000` (no `--reload`). `GET /api/v1/health` returned `200`. Stopped after verification. |
| Main Website | Pre-existing Vite dev server on `http://127.0.0.1:5173` (PID 13824). It was **not** started or restarted by this phase and was left running. |
| API base URL | Main Website default `http://localhost:8000/api/v1` (backend CORS allows `http://127.0.0.1:5173` and `http://localhost:5173`). |
| Browser | Chromium page driven through the local browser-automation MCP session, at `http://127.0.0.1:5173`. |
| Temporary broker | `127.0.0.1:8765`, localhost-only, stopped after verification. |

No duplicate server was started, no production service was contacted, and no provider refresh was triggered outside the single authorized job.

---

## 4. Browser verification

### 4.1 Routes exercised

| Route | Session state | Result |
| --- | --- | --- |
| `#/overview` | anonymous | Loaded the map-first dashboard (canvas present, navigation present, no connection error). |
| `#/events` | anonymous | "Disaster Events" loaded live data: `Snapshot · 600 of 1,117 loaded`; 12 event cards rendered; no alerts or connection errors. |
| `#/sources` | anonymous | Data Sources page loaded 3 provider cards; refresh area rendered the locked "Sign-in required" panel instead of triggers. |
| `#/operator?returnTo=%2Fevents` | anonymous | Discreet sign-in form with email/password fields and a return link. |
| `#/operator?returnTo=%2Fsources` | citizen attempt | Sign-in form remained; role rejection shown; no session. |
| `#/operator?returnTo=%2Fevents` | valid operator | Signed in and redirected back to `#/events`. |

The operator entry in the header carried `title="Operator access — sign in to refresh provider feeds"` while anonymous and `Operator session active · operator@demo.resqnet.local. Manage or end the session.` while signed in. `/operator` remained outside public navigation.

### 4.2 Login results

1. **Wrong password** (valid operator email, deliberately wrong password): form stayed on `#/operator?returnTo=%2Fevents`, displayed `Invalid email or password.`, and signed in no session.
2. **Wrong role** (`citizen@demo.resqnet.local`): login itself succeeded, but the website rejected the session with:
   `This account is not authorized for operator access. An existing rescue_operator account is required.`
   No session panel appeared.
3. **Valid operator** (`operator@demo.resqnet.local`): signed in successfully, redirected to `#/events`, and the operator page showed:
   - heading `Operator session`, badge `Signed in`;
   - identity `operator@demo.resqnet.local`, `Role rescue_operator`, organization `20000000-0000-4000-8000-000000000001`;
   - session metadata `Browser memory only` and `Provided by the server on every request`;
   - a `Sign out` action;
   - a header refresh control (`Refresh`) that was enabled because no job was active and cooldown was zero.
   At this point `localStorage` and `sessionStorage` had zero keys and `document.cookie` was empty.

### 4.3 Reload clears the session

A full `location.reload()` on `#/sources` produced:

- no `[aria-label="Operator session"]` panel;
- the header entry reverted to `Operator access — sign in to refresh provider feeds`;
- no header refresh button;
- the locked `[aria-label="Operator sign-in required"]` panel;
- zero `localStorage` keys, zero `sessionStorage` keys, and no cookies.

This confirms the token is memory-only and a reload ends the session by design.

### 4.4 Logout restores public browsing

After signing in again and opening `#/operator?returnTo=%2Fsources`, clicking `Sign out`:

- returned to `#/sources`;
- removed the operator session panel;
- removed the header refresh button;
- restored the anonymous operator entry and the locked refresh panel;
- left storage and cookie state empty.

The public Data Sources content (3 provider cards) remained readable without a session.

---

## 5. Protected API verification

All requests were made from the Main Website page origin. The temporary fetch instrumentation recorded method, URL, presence of an `Authorization` header, scheme, header length, and response status; token values were not recorded or printed.

### 5.1 Authorization matrix

| Request | Credential | Status | Notes |
| --- | --- | --- | --- |
| `GET /api/v1/ingestion/refresh/status` | none | `401` | Anonymous rejected. |
| `POST /api/v1/ingestion/refresh` | none | `401` | Anonymous rejected; no job. |
| `GET /api/v1/events?limit=1` | none | `200` | Public read. |
| `GET /api/v1/sources` | none | `200` | Public read. |
| `GET /api/v1/ingestion/refresh/status` | citizen bearer | `403` | Wrong role rejected by `require_roles`. |
| `POST /api/v1/ingestion/refresh` | citizen bearer | `403` | Wrong role rejected; no job. |
| `GET /api/v1/ingestion/refresh/status` | operator bearer | `200` | Status returned with `Authorization: Bearer …`. |
| `POST /api/v1/ingestion/refresh` | operator bearer | `202` | Accepted; one job created. |
| `GET /api/v1/ingestion/refresh/899cebc0-b372-4985-8f7d-a4ad4aa4758d` | operator bearer | `200` (7 polls) | Every poll carried `Authorization: Bearer …`. |

Evidence for bearer presence: the recorded entries had `hasAuth: true`, `scheme: "Bearer"`, and a 135-character header value for the operator session (the value itself was not retained). The anonymous and citizen attempts were the only refresh calls before the authorized POST; jobs stayed at 8 and audit events at 16 until the authorized `202`.

### 5.2 Authorized refresh job

The single authorized refresh was started from the signed-in header `Refresh` control (the Main Website's manual "all registered providers" action).

| Field | Value |
| --- | --- |
| Job ID | `899cebc0-b372-4985-8f7d-a4ad4aa4758d` |
| Trigger | `manual` |
| Requested providers | `gdacs`, `eonet`, `usgs` |
| Requested at | `2026-11-06 15:24:47` UTC |
| Started / finished | `15:24:47` / `15:24:57` UTC |
| Status | `partial` (one provider failed) |
| Totals | 3/3 providers completed · 2 succeeded · 1 failed · 394 received · 394 accepted · 0 rejected · 197 inserted · 2 updated · 195 duplicates |
| Cooldown until | `2026-11-06 15:25:27` UTC |

Provider detail:

- **GDACS — failed:** `GDACS RSS document could not be parsed` (0 records).
- **NASA EONET — succeeded:** 200 received, 3 inserted, 2 updated, 195 duplicates.
- **USGS — succeeded:** 194 received, 194 inserted.

The UI matched the server: badge `Refresh finished with provider errors`, provider rows as above, totals `New 197 · Updated 2 · Unchanged 195 · Rejected 0 · Failed providers 1`, caption `Provider-level results for refresh job 899cebc0-b372-4985-8f7d-a4ad4aa4758d`, then a cooldown countdown.

The GDACS failure is an observed external-feed response issue at run time; it did not affect authorization, job creation, polling, or audit recording. It is not a blocker for this verification and no remediation was attempted in this phase.

---

## 6. Audit verification

Exactly two audit events were written for the new job, both with:

- `entity_type`: `refresh_job`
- `entity_id`: `899cebc0-b372-4985-8f7d-a4ad4aa4758d`
- `actor_user_id`: `40000000-0000-4000-8000-000000000003` (`operator@demo.resqnet.local`)
- `organization_id`: `20000000-0000-4000-8000-000000000001`

| Action | Created at | Details |
| --- | --- | --- |
| `ingestion.refresh.requested` | `2026-11-06 15:24:47` UTC | `trigger=manual`, `job_id=899cebc0-…`, `requested_providers=gdacs,eonet,usgs` |
| `ingestion.refresh.completed` | `2026-11-06 15:24:57` UTC | same trigger/job/providers, `outcome=partial`, `providers_completed=3`, `providers_failed=1`, `received=394`, `accepted=394`, `rejected=0` |

No audit event was written for the anonymous `401` or citizen `403` attempts, and no job was created by them.

---

## 7. Database delta

| Metric | Before | After | Delta |
| --- | --- | --- | --- |
| `refresh_jobs` | 8 | 9 | +1 (the authorized job) |
| `audit_events` | 16 | 18 | +2 (requested + completed) |
| Active refresh jobs | 0 | 0 | 0 |
| `disaster_events` | 920 | 1,117 | +197 (USGS 194 + EONET 3) |
| `data_sources` | 3 | 3 | 0 |
| `incidents` | 4 | 4 | 0 |
| Integrity / revision | `ok` / `20261103_0007` | `ok` / `20261103_0007` | unchanged |

The event increase is the normal result of the one approved ingestion job. No citizen incident, source registry, user, or schema record was modified.

---

## 8. Commands and evidence

Backend start and health:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
curl -s -o NUL -w "%{http_code}" http://127.0.0.1:8000/api/v1/health   # 200
```

Read-only database inspection (no writes):

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect('resqnet-local.db'); ... select counts, job row, audit rows, pragma integrity_check ..."
```

Browser checks were executed in the page via the automation MCP:

- navigation: `location.hash = '#/overview'`, `'#/events'`, `'#/sources'`, `'#/operator?returnTo=…'`;
- login: fill `.rq-operator-form` inputs `email`/`password` using React-compatible value setters, then `form.requestSubmit()`;
- session checks: query `[aria-label="Operator session"]`, `.rq-operator-entry`, `.rq-refresh-button`, `localStorage`, `sessionStorage`, `document.cookie`;
- network evidence: a fetch wrapper recorded only `{method, url, hasAuth, scheme, tokenLength, status}` for `/ingestion/refresh` calls;
- reload: `location.reload()` followed by the same session checks;
- logout: click the `Sign out` button and re-check `#/sources`.

No command output included the demo password, a bearer token, or a password hash.

---

## 9. Restrictions compliance

- No source code changes.
- No database mutation beyond the one authorized refresh job (and its audit rows and ingested events).
- No migration, reseed, reset, or restore.
- No dependency changes.
- No deployment, release signing, or production service.
- No repeated live provider refresh: exactly one authorized job was started.
- No unrelated work.

---

## 10. Blockers and observations

- **No verification blockers.**
- GDACS returned an unparseable RSS document during the run; the job is recorded as `partial` and the audit outcome reflects the provider failure. The other two providers ingested normally.
- The backend token contract remains a single 3600-second bearer token with no refresh or revocation endpoint. Reload or expiry therefore ends the session, which the browser test confirmed.
- The Main Website Vite server was pre-existing and intentionally left running; the backend and credential broker started by this phase were stopped after verification.
- Browser evidence is DOM/network-state evidence from an automated Chromium session, not a manual visual review or screenshot set.
