# RESQNET AI F2M authenticated browser test

**Status:** Complete; awaiting report approval
**Test window:** 2026-10-28 20:55–22:20 UTC (2026-10-29 02:25–03:50 IST); run directory `resqnet-f2m-20261028-205555`
**Result:** All planned authenticated workflows completed; 0 workflow failures; exactly 10 audit events; 0 isolation failures. Six unsuccessful login POSTs were also observed during the credential steps; they were credential-entry attempts, not test failures.

## 1. Purpose and scope

F2M completes the authenticated browser coverage that F2 could not exercise. It runs against a new, isolated SQLite database and backend, using an agent-owned browser tab and user-entered credentials.

Tested in F2M:

- Citizen sign-in and submission of one synthetic incident report.
- The new report through `unverified → under_review → corroborated → verified`.
- The separate seeded East Market Road incident through `unverified → under_review → rejected`.
- One simulated rescue task, assigned exactly once to one team, then `assigned → in_progress → completed`.
- Merged timeline, terminal verification states, team availability, and audit counts checked against the F2M database.
- Isolation from the existing 8000/8001 backends and 5173/5174 dev servers.

Not tested in F2M:

- Citizen-role denial inside the rescue dashboard.
- Cross-organization access, parallel sessions, concurrency, and rate-limit boundaries.
- Real dispatch, notification, SMS, weather-provider, or external data behavior.
- The Flutter mobile client.

This report describes a local demo run only. It does not establish production readiness.

## 2. Test environment

| Item | Value |
|---|---|
| Backend under test | `127.0.0.1:8002`, PID 21396, health 200 |
| Database | New SQLite file `C:/Users/ombha/AppData/Local/Temp/resqnet-f2m-20261028-205555/resqnet-f2m.db` |
| Migration | Alembic `20261027_0001` (head) |
| Main dashboard | Vite 7.3.7, `127.0.0.1:5175`, listener PID 8708 |
| Rescue dashboard | Vite 7.3.7, `127.0.0.1:5176`, listener PID 8772 |
| API base URL | Process-scoped `VITE_API_BASE_URL=http://127.0.0.1:8002/api/v1` |
| Weather | `RESQNET_WEATHER_PROVIDER=disabled`; no external weather request |
| Seed state | 4 incidents, 3 users, 3 teams, 0 tasks, 0 assignments, 0 audit events |
| CORS | Explicitly limited to `127.0.0.1`/`localhost` on 5175 and 5176 |
| Rate limiting | Enabled; auth window allowed 10 requests |
| Browser | Qoder in-app browser, agent-owned tab only |

## 3. Credential handling

Passwords were entered only by the user directly into the browser. The agent filled non-secret account emails and focused the password field, then paused. The agent did not read, type, copy, log, screenshot, or evaluate any password or token.

No password, token, or credential hash appears in this report or in the evidence file. The configured password was confirmed to be the documented default by value-free boolean checks; existing databases and `.env` files were not modified.

Login activity observed in the F2M server log: 9 `POST /api/v1/auth/login` requests — 3 successful sessions (citizen, verifier, operator) and 6 `401` responses. Authentication is read-only; those failures wrote nothing. No lockout occurred, and security controls were not relaxed.

## 4. Workflow results

### 4.1 Citizen synthetic report

| Item | Observed |
|---|---|
| Reference | `61f661aa-81cd-449c-9f6e-3f4356f37c2b` |
| Category | `urban_waterlogging` |
| Description | “F2M synthetic report: knee-deep water pooling around the storm drain near 5th Cross. No live data.” |
| Location | `5th Cross synthetic test point` |
| Coordinates | `12.972100, 77.595100` (WGS84) |
| Initial status | observed `reported`; verification `unverified`; risk `unknown`; demo-flagged |
| Public feed | 5 reports; the new entry appeared with an Unverified badge |

Exactly one report was submitted. The success card showed the reference ID, category, observed status, `unverified` verification, coordinates, and location. The public feed increased from 4 to 5 records.

### 4.2 Verified verification path

The new report moved through three verifier transitions:

| Step | UI state after action | Database state | Audit total |
|---|---|---|---:|
| Under Review | `under review`; actions Corroborate/Verify/Reject | `under_review` | 2 |
| Corroborate | `corroborated`; actions Verify/Reject | `corroborated` | 3 |
| Verify | `verified`; terminal note; no actions | `verified` | 4 |

The incident timeline contained 4 events: 1 creation and 3 verification changes. The terminal state blocked further verification actions.

### 4.3 Rejected verification path

East Market Road (`10000000-0000-4000-8000-000000000003`) was processed separately:

| Step | UI state after action | Database state | Audit total |
|---|---|---|---:|
| Under Review | `under review`; actions Corroborate/Verify/Reject | `under_review` | 5 |
| Reject | `rejected`; terminal note; no actions | `rejected` | 6 |

Its timeline contained 2 verification events. The verified and rejected outcomes were kept on separate incidents.

### 4.4 Simulated rescue task lifecycle

| Item | Observed |
|---|---|
| Task | `5571ad34-309e-4bc8-98ec-ebdfce6888d9` |
| Title | `Demo coordination: 5th Cross synthetic test point` |
| Incident | `61f661aa-81cd-449c-9f6e-3f4356f37c2b` |
| Priority | `medium` |
| Team | Delta-07 (`30000000-0000-4000-8000-000000000001`) |
| Assignment | `362ff06b-6dbf-429a-8311-e8713230e5cb`; `previous_team_id` NULL |
| Assignment count | 1 — no reassignment |
| Lifecycle | `draft → assigned → in_progress → completed` |
| Final task state | `completed` |

After completion, Delta-07 returned to `available`. Echo-12 remained `monitoring` and Foxtrot-03 remained `available`.

The UI labelled the task “demo only” and displayed “SIMULATION ONLY: Delta-07 is recorded by the local backend … No real team was dispatched.” No dispatch, notification, SMS, or external provider call occurred.

## 5. Audit breakdown

Exactly 10 audit events were recorded:

| Action | Count | Notes |
|---|---:|---|
| `incident.created` | 1 | New citizen report |
| `incident.verification_changed` | 5 | 3 on the new report; 2 on East Market Road |
| `rescue_task.created` | 1 | Single simulated task |
| `rescue_task.assigned` | 1 | Single assignment to Delta-07 |
| `rescue_task.status_changed` | 2 | `in_progress`, then `completed` |
| **Total** | **10** | Matches the planned total |

## 6. Final database state

| Item | Value |
|---|---|
| Incidents | 5 |
| Rescue tasks | 1 |
| Task assignments | 1 |
| Audit events | 10 |
| Users | 3 |
| Teams | 3 |
| Migration revision | `20261027_0001` (head) |
| Database SHA-256 | `0874bf8141eacfa1765970c9e84ad5b515969922bdd62098c98845a9cb989c61` |

Final incident states:

| Incident | Verification | Observed status | Estimated risk |
|---|---|---|---|
| `…0001` Riverside Ward 4 | `verified` | `active` | `high` |
| `…0002` Central Underpass | `corroborated` | `triaged` | `elevated` |
| `…0003` East Market Road | `rejected` | `reported` | `lower` |
| `…0004` North Transit Loop | `under_review` | `reported` | `unknown` |
| `61f661aa…` 5th Cross synthetic test point | `verified` | `reported` | `unknown` |

All records remain demo-flagged. Verification, observed status, and estimated risk stayed separate fields.

## 7. Merged timeline

The new incident timeline contained 8 events in order:

1. Incident reported.
2. Verification changed (under review).
3. Verification changed (corroborated).
4. Verification changed (verified).
5. Rescue task created.
6. Team assigned.
7. Task status changed (in progress).
8. Task status changed (completed).

This matches the database audit trail: 1 creation, 3 verification changes, 1 task creation, 1 assignment, and 2 task-status changes.

## 8. Isolation and security checks

| Check | Result |
|---|---|
| Browser API origins | Only `http://127.0.0.1:8002`; page assets from `http://127.0.0.1:5175`/`5176` |
| Requests to 8000 or 8001 | 0 |
| Requests to 5173 or 5174 | None in the final origin check; page assets came from 5175/5176 |
| F2M server 5xx responses | 0 |
| CORS | 5175/5176 allowed; 5173 preflight rejected with 400 |
| Authentication | Required for every report, verification, and task action |
| Rate limiting | Enabled throughout |
| Tokens in output | None printed, logged, screenshotted, or stored |
| External effects | No SMS, notification, dispatch, weather, or provider call |

The citizen-phase browser check showed 0 requests to 8000/8001 and 11 requests to 8002 before submission. The final rescue-phase check showed only the 5176 asset origin and the 8002 API origin.

## 9. Unchanged environment

| Item | Result |
|---|---|
| F1 database | SHA-256 `622fa5dbaa62e53a87ab3f07b30954aa78b2e28c9db91aff8835ec5725b52eb4`; 151,552 bytes; mtime `2026-10-29 00:23:24.476`; counts 5/1/1/7/3/3 |
| `resqnet-local.db` | SHA-256 `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999`; mtime unchanged |
| `test.db` | SHA-256 `434fcca60daf42fe1a4ee55edb73087b09681242a3892fa3933de828fd6bafae`; mtime unchanged |
| Backend 8000 | PID 14828; health 200; never restarted |
| Backend 8001 | PID 13744; health 200; never restarted |
| Vite 5173/5174 | PIDs 20596/20992; health 200; never restarted |
| F2M backend/dashboards | PIDs 21396/8708/8772 left running |
| Android emulator | `emulator-5554 device`; PIDs 8628 and 18380 unchanged |
| Smart App Control | `VerifiedAndReputablePolicyState = 1` |
| Mobile backup | SHA-256 `1839358e8a31fd3750027ef3d802b822be3bf8e869ff8ac8a9f333954390f6fe` |
| Repository source | 107-file manifest identical before and after execution |
| `backend/.env` | Absent |

Only the F2M database was mutated. No F1 or repository database was written, reset, or replaced.

## 10. Limitations

1. **Verifier and operator screenshots were not captured.** The in-app browser surface was hidden, so screenshot capture failed; those steps are evidenced by DOM text captures and direct database queries.
2. **Citizen-role denial was not exercised.** Testing it would have required another credential entry in the rescue dashboard.
3. **Six failed login POSTs occurred.** They produced `401` responses and no database writes; they are not counted as workflow failures.
4. **Single sequential session.** No parallel users, multiple browsers, cross-organization access, concurrency, or rate-limit boundary was tested.
5. **No mobile coverage.** The Flutter client and emulator application were untouched.
6. **No real operations.** Rescue tasks, dispatch, notifications, and weather remain simulated or disabled; no real team was dispatched and no external message was sent.
7. **Snapshot, not torn down.** Services, the F2M database, logs, and evidence remain in place by instruction.
8. **Machine-specific paths.** All paths refer to the machine that ran F2M.
9. **No production-readiness claim.** This run covers loopback demo infrastructure only.

## 11. Artifacts

All paths are machine-specific. Nothing was deleted or cleaned up.

| Artifact | Path |
|---|---|
| Evidence directory | `C:/Users/ombha/AppData/Local/Temp/resqnet-f2m-20261028-205555/` |
| Value-free execution evidence | `.../f2m-execution-evidence.txt` |
| Frozen run manifest | `.../f2m-run-manifest.json` |
| Preflight gates | `.../f2m-gates-pre.txt` |
| Services and PIDs | `.../f2m-services.txt` |
| Pre/post source manifests | `.../f2m-source-pre.sha256`, `.../f2m-source-post.sha256` |
| Password configuration diagnosis | `.../f2m-password-diagnosis.txt` |
| Citizen success screenshot | `.../f2m-citizen-report-recorded.png` |
| Backend log | `.../uvicorn-f2m.log` |
| Dev-server logs | `.../main-web.log`, `.../rescue.log` |
| F2M database | `.../resqnet-f2m.db` |

## 12. Conclusion

F2M verified the authenticated browser path end to end on isolated loopback infrastructure: one citizen report, a complete verified transition, a separate rejected transition, one simulated task with one assignment and a completed lifecycle, and exactly 10 audit events. The F1 database, repository databases, existing services, emulator, backup, and source tree remained unchanged. No real dispatch or external notification occurred.
