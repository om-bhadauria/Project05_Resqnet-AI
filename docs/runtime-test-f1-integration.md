# RESQNET AI F1 API integration test

**Status:** Complete, approved
**Test marker:** `F1-20261028T185324Z`
**Execution time:** 2026-10-28 18:53:24 UTC (2026-10-29 00:23 local, IST)
**Result:** 40 of 40 API checks passed; 0 failed.

## 1. Purpose and scope

F1 validates the RESQNET AI backend as a complete HTTP workflow across all three demo roles — citizen report, verifier review, rescue-operator coordination — on an isolated instance so the existing development environment could not be affected.

Included: health, authentication, incident creation, public reads, verification state machine, rescue task lifecycle, assignment history, audit records, merged incident timeline, and role/access rejection paths.

Excluded by design: any UI interaction (React dashboard, Flutter mobile), live weather, satellite or AI providers, notification/SMS delivery, and any change to application code, documentation, schema, environment files, or existing databases.

**This was an API-level integration test only.** It did not exercise the React verifier/operator dashboard in a browser, and it did not exercise the Flutter mobile app. No claim is made here about production readiness, live operational use, real dispatch capability, or delivery of real notifications.

## 2. Test environment and isolated database setup

| Item | Value |
|---|---|
| Backend | FastAPI/Uvicorn from the repository virtualenv, `--app-dir backend` |
| Bind address | `127.0.0.1:8001` only (PID 13744) |
| Database URL | `sqlite:///C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/resqnet-f1.db` |
| Database lifecycle | Directory and DB file confirmed absent before starting; created solely by `alembic upgrade head` against the new file |
| Effective config check | `Settings.from_environment()` resolved to the exact temp URL before migrations ran |
| Schema version | `20261027_0001` |
| Weather | `RESQNET_WEATHER_PROVIDER=disabled` |
| Logging | `RESQNET_LOG_LEVEL=INFO`, output redirected to the F1 log file |
| Credentials | Documented demo accounts read from `backend/.env.example` at run time; no password or token was printed, logged, or stored in any artifact |
| Pre-test DB contents | 3 users, 4 seeded demo incidents, 3 demo teams, 0 rescue tasks, 0 assignments, 0 audit events |

Isolation was confirmed before the first write: directory absent, DB file absent, config resolved to that path, Alembic applied only there, port 8001 unused, port 8000 already serving and left alone.

## 3. The 40 checks

### 3.1 Health and authentication (F1-2)

| Check | Status | Evidence |
|---|---|---|
| F1-2a health on 8001 | PASS 200 | `mode=local-persistent-demo` |
| F1-2b citizen login | PASS 200 | `role=citizen` |

### 3.2 Incident creation (F1-3)

Synthetic `urban_waterlogging` report, description prefixed with the F1 marker, demo location "F1 synthetic test location (demo area)", coordinates 12.9749 / 77.5979.

| Check | Status | Evidence |
|---|---|---|
| F1-3 incident created | PASS 201 | incident ID `41ea627b-d145-4d56-8ed3-3525f0653d9d` |
| F1-3b server-owned state | PASS | `verification=unverified`, `observed=reported`, `risk=unknown`, `demo=True`, `source=citizen_report_demo` |
| F1-3c location echoed | PASS | label, latitude, longitude match request |

### 3.3 Public reads before verification (F1-4)

| Check | Status | Evidence |
|---|---|---|
| F1-4a public list contains incident | PASS 200 | 5 incidents returned, F1 record present exactly once |
| F1-4b public list demo/unverified | PASS | `demo=True`, `verification=unverified` |
| F1-4c public detail | PASS 200 | `verification=unverified` |

### 3.4 Verifier review (F1-5)

| Check | Status | Evidence |
|---|---|---|
| F1-5a verifier login | PASS 200 | `role=verifier` |
| F1-5b review queue contains incident | PASS 200 | queue size 5, F1 ID present |

### 3.5 Verification transitions (F1-6)

Documented path `unverified → under_review → corroborated`, each with a supplied reason and server-recorded reviewer.

`corroborated` is an intermediate state in the documented verification state machine, not a terminal state. The terminal states are `verified` and `rejected`; this test stopped at `corroborated` and did not exercise either terminal outcome. Verification also remains independent of incident lifecycle and estimated risk in this run.

| Check | Status | Evidence |
|---|---|---|
| F1-6a initial timeline | PASS 200 | `['incident.created']` |
| F1-6b transition under_review | PASS 200 | `under_review` |
| F1-6c transition corroborated | PASS 200 | `corroborated` |

### 3.6 Rescue task lifecycle (F1-7)

| Check | Status | Evidence |
|---|---|---|
| F1-7a operator login | PASS 200 | `role=rescue_operator` |
| F1-7b available demo team | PASS 200 | `Delta-07`, `Foxtrot-03` |
| F1-7c task created | PASS 201 | task ID `cc24d128-fa30-4fa4-9ac6-ed3ac30f756d`, `draft`, no team, `demo=True` |
| F1-7d assignment | PASS 200 | `assigned`, team set |
| F1-7e team marked assigned | PASS 200 | availability `assigned` |
| F1-7f status in_progress | PASS 200 | `in_progress` |
| F1-7g status completed | PASS 200 | `completed` |
| F1-7h team released | PASS 200 | availability back to `available` |
| F1-7i closed task rejected | PASS 409 | reassignment of completed task refused |

### 3.7 History, audit, and merged timeline (F1-8)

| Check | Status | Evidence |
|---|---|---|
| F1-8a assignment history | PASS 200 | 1 record, team set, `previous_team_id=null` |
| F1-8b task audit sequence | PASS 200 | `created, assigned, status_changed, status_changed` |
| F1-8c incident audit sequence | PASS 200 | `created, verification_changed, verification_changed` |
| F1-8d merged timeline sequence | PASS 200 | 7 events: 3 incident + 4 task, in order |
| F1-8e timeline chronological | PASS | `occurred_at` strictly ordered |
| F1-8f timeline task metadata | PASS | task title consistent; states `draft, assigned, in_progress, completed`; team `Delta-07`; no previous team on first assignment |
| F1-8g incident events carry no task metadata | PASS | 3 incident events, task fields null |

### 3.8 Negative access control (F1-9)

| Check | Expected | Observed |
|---|---|---|
| F1-9a anonymous incident create | 401 | 401 |
| F1-9b anonymous review queue | 401 | 401 |
| F1-9c anonymous timeline | 401 | 401 |
| F1-9d citizen review queue | 403 | 403 |
| F1-9e citizen rescue tasks | 403 | 403 |
| F1-9f citizen timeline | 403 | 403 |
| F1-9g verifier task creation | 403 | 403 |
| F1-9h verifier teams | 403 | 403 |
| F1-9i operator verification | 403 | 403 |
| F1-9j operator incident creation | 403 | 403 |

### 3.9 Final public state (F1-10)

| Check | Status | Evidence |
|---|---|---|
| F1-10 public detail final state | PASS 200 | `verification=corroborated` |

## 4. Post-test database evidence (read-only)

| Item | Result |
|---|---|
| Incidents | 5 total, **0 non-demo** — 4 seeded demo fixtures + the F1 citizen report |
| F1 incident final state | `observed=reported`, `verification=corroborated`, `risk=unknown`, `is_demo=1`, `source=citizen_report_demo` |
| Rescue tasks | 1, `completed`, `high`, demo |
| Assignment history | 1 record (`4dc105cf-bbf3-4566-b66d-0b78f295552a`), no previous team |
| Audit events | 7, all referencing the F1 incident or F1 task |
| Users / teams | 3 users; 3 teams (Delta-07 available after release, Foxtrot-03 available, Echo-12 monitoring) |
| Alert/notification/SMS/delivery tables | none present |
| Notifications capability | `app/notifications/` is empty; no alert/notification route is registered |
| Alembic version | `20261027_0001` |

## 5. No external notification, SMS, or dispatch

- No alert, notification, SMS, or delivery tables exist in the test database; no such route is registered in `app/main.py`'s route set.
- The server log contains only loopback traffic: 23×200, 2×201, 3×401, 7×403, 1×409. No 5xx, no traceback, and no external hostname appears.
- Weather was disabled, so no provider call occurred.
- All rescue actions were server-side state changes to demo records; nothing left the machine, and no real team was dispatched.

## 6. Existing environment untouched

| Item | Evidence |
|---|---|
| Port-8000 backend | PID 14828, health 200 both before and after; never stopped or restarted |
| Port-8000 database | `resqnet-local.db` mtime unchanged at `2026-10-27 23:28:02.687`; `test.db` unchanged at `2026-10-27 18:04:44.533` |
| Test backend | 8001 PID 13744, health 200, still running per the no-cleanup instruction |
| Android emulator and APK | not started, stopped, or modified; the APK still targets port 8000 |
| Smart App Control | `VerifiedAndReputablePolicyState = 1` |
| Mobile backup | `citizen-mobile-backup-20261028-020014.zip`, 7,271 bytes, `2026-10-28 02:00:16`, SHA-256 `1839358e…f6fe` — unchanged |
| Repository | no source, documentation, or environment file created or modified except this report |
| Disk free | C: 6.6 GB, E: 20 GB |

## 7. Artifacts

The paths below are specific to the machine that ran F1 and the temporary directory created for this run. They are not portable locations.

| Artifact | Path |
|---|---|
| Test driver | `C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/f1_test.py` (13,521 bytes) |
| Summary JSON | `C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/f1-summary.json` (304 bytes) |
| Server log | `C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/uvicorn-f1.log` (size grows as requests are logged; 3,599 bytes immediately after the test) |
| Temporary database | `C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/resqnet-f1.db` (151,552 bytes) |

All four remain in place; nothing was deleted or cleaned up.

## 8. Limitations and unverified areas

1. **API only.** The React verifier/operator dashboard was not opened against port 8001; its queue rendering, timeline rendering, and mutation flows are untested in this run.
2. **Mobile not exercised.** The Flutter app and installed APK point at port 8000, so mobile-to-8001 integration was not tested and this report makes no claim about the mobile UI.
3. **Partial state-machine coverage.** Verification was driven to `corroborated`, not to the terminal `verified` or `rejected` states. `corroborated` must not be read as equivalent to `verified`. Observed-status transitions (triaged/active/resolved) were not exercised.
4. **Assignment history depth.** Only the first assignment and the closed-task rejection were tested; a positive reassignment from one team to another (including `previous_team_id` population) was not.
5. **Single organization.** All users, incidents, tasks, and teams belong to one demo organization; cross-organization isolation was not exercised.
6. **No load or concurrency testing.** One sequential run, no parallel verification, no rate-limit boundary checks. No conclusion about throughput, durability under load, or race behavior is supported.
7. **Environment state.** The 8001 backend and its database are still live by instruction; the report describes a snapshot, not a torn-down environment.
8. **Timestamp note.** The marker `F1-20261028T185324Z` is UTC; the artifact directory name reflects 2026-10-29 00:19:50 IST.
