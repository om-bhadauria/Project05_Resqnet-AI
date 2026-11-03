# RESQNET AI F2 browser integration test

**Status:** Complete, approved
**Test window:** 2026-10-29, from 00:40 local (IST); run directory `resqnet-f2-20261029-004021`
**Result:** 12 PASS, 0 FAIL, 7 SKIPPED; 0 failed checks; 0 database writes; two unsuccessful login POST requests were observed.

## 1. Purpose and scope

F2 validates the browser behavior of the two React clients against the already-isolated F1 backend on `127.0.0.1:8001`:

- `apps/main-web` — public situation view, incident details, weather context, filtering, report-form gating, and failure handling.
- `apps/rescue-dashboard` — pre-login state and unauthenticated/negative sign-in behavior.

F2 is a UI-level complement to the API-level F1 run. It does not replace F1, and it does not establish complete browser integration coverage.

### Tested versus untested

| Area | Tested in F2 | Not tested in F2 |
|---|---|---|
| Main feed and details | Feed, F1 incident detail, seeded incident detail | Authenticated citizen report submission |
| Main weather/filtering | Disabled-provider weather card, viewport filter, refresh | Real weather-provider behavior |
| Main authentication | Sign-in requirement for reporting, failed sign-in | Successful citizen sign-in and authenticated submit |
| Rescue pre-login | Empty queue state and absence of protected requests | — |
| Rescue authentication | Failed sign-in, simulated login transport failure | Successful verifier/operator sign-in |
| Rescue authenticated flows | — | Queue, timeline, incident selection, refresh, verification actions, operator teams/tasks/assignments, sign-out, citizen-role rejection |
| Failure handling | Page-level simulated feed and login failures | Real backend outage or real network loss |

## 2. Test environment

| Item | Value |
|---|---|
| Backend under test | Existing F1 backend on `127.0.0.1:8001`, PID 13744, health 200 |
| Database | F1 temporary SQLite file `C:/Users/ombha/AppData/Local/Temp/resqnet-f1-20261029-001950/resqnet-f1.db` |
| Untouched backend | Existing development backend on `127.0.0.1:8000`, PID 14828, health 200 |
| Main dashboard | Vite 7.3.7 on `127.0.0.1:5173`, npm PID 3042, listener PID 20596 |
| Rescue dashboard | Vite 7.3.7 on `127.0.0.1:5174`, npm PID 3045, listener PID 20992 |
| API base URL | Process-scoped `VITE_API_BASE_URL=http://127.0.0.1:8001/api/v1`; no repository `.env` created |
| Weather | F1 backend configured with `RESQNET_WEATHER_PROVIDER=disabled` |
| Browser | Qoder in-app browser; only an agent-owned blank tab was used. No user-owned tab was navigated, closed, or reused. |
| Credentials | No clipboard access and no entry of the demo password. Only deliberately wrong, non-credential values were entered for the two failed-login checks. No password or token was printed, logged, or captured in a screenshot. |
| Network gate | All API traffic was verified to target `127.0.0.1:8001`; no API request targeted port 8000. The abort condition was never triggered. |
| Page guard | A page-level `fetch` wrapper was installed on both clients as an additional read-only precaution. It was not the sole protection; no write action was attempted. |

The duplicate initial feed requests observed in the browser performance entries are consistent with React StrictMode’s development double-effect, not retries or a defect.

## 3. Results summary

Nineteen planned checks were defined: nine main-dashboard checks and ten rescue-dashboard checks.

| Result | Count |
|---|---:|
| PASS | 12 |
| FAIL | 0 |
| SKIPPED | 7 |
| BLOCKED by environment | 0 |

All seven skipped checks require a successful authenticated session. Safeguard 5 prohibited clipboard use without separate approval and prohibited typing the demo password as a fallback, so no positive login was performed. The optional authenticated citizen-report path was also not run and is outside the nineteen-check count.

## 4. Main situation dashboard results

| ID | Check | Result | Evidence |
|---|---|---|---|
| M1 | Feed loads all five F1-database incidents, including the F1 synthetic report, with demo labeling | PASS | Five rows rendered; expected labels; screenshot `f2-m1-m2-feed-detail.png` |
| M2 | F1 incident detail reflects server-owned state | PASS | ID `41ea627b-d145-4d56-8ed3-3525f0653d9d`; Corroborated; Unknown estimated risk; Reported observed status; source `citizen_report_demo`; detail GET 200 |
| M3 | Selecting a seeded incident updates the detail panel | PASS | Riverside Ward 4; Verified; High estimated risk; Active; seeded ID ending `…001`; screenshot `f2-m3-m4-seeded-detail-weather.png` |
| M4 | Disabled weather provider is reported without fabricated data | PASS | `UNAVAILABLE`; “Weather provider is disabled”; server message “Weather context is disabled by server configuration.” |
| M5 | Refresh triggers a new feed read and preserves the selected detail | PASS | Browser resource-entry count for `/incidents` increased by one after Refresh; selected detail remained intact |
| M6 | Viewport filter updates the visible set | PASS | “Filtered to view (5 of 5)”; five rows; bbox read issued; no error state |
| M7 | Report modal enforces authentication before submission | PASS, limited scope | “Local Citizen Sign-In Required” shown; submit disabled; zero `POST /incidents`; safety banner visible. The form’s minimum-length message was unreachable without a session; only source inspection covers that branch. Screenshot `f2-m7-m8-modal-login-failure.png` |
| M8 | Failed citizen sign-in is handled | PASS | 401 → “Invalid email or password.”; password field masked; no token established; no report POST |
| M9 | Simulated feed outage is handled and recovered | PASS, simulated | “Backend unavailable”; “F2 simulated network failure”; Retry; feed cleared; reload restored five rows. Screenshot `f2-m9-failure-state.png` |

## 5. Rescue dashboard results

| ID | Check | Result | Evidence |
|---|---|---|---|
| R1 | Pre-login state exposes no protected data | PASS | “Sign in to open the review queue” / `SIGN-IN REQUIRED`; zero fetch/XHR before sign-in; screenshot `f2-r1-prelogin.png` |
| R2 | Verifier sign-in and review queue load | SKIPPED | Requires successful credential entry |
| R3 | F1 incident timeline shows ordered events and team metadata | SKIPPED | Requires R2 session |
| R4 | Selecting another incident changes the timeline | SKIPPED | Requires R2 session |
| R5 | Queue refresh preserves selection | SKIPPED | Requires R2 session |
| R6 | Simulated login transport failure is displayed | PASS, simulated | “F2 simulated login network failure”; no request reached the server; reload restored normal state; screenshot `f2-r6-login-network-failure.png` |
| R7 | Failed sign-in is handled | PASS | 401 → “Invalid email or password. Sign in with a seeded verifier or rescue operator account.”; only `POST /auth/login`; console showed only the expected 401s; screenshot `f2-r7-login-failure.png` |
| R8 | Citizen role is rejected by the rescue client | SKIPPED | Requires a successful citizen sign-in |
| R9 | Operator sign-in, teams, and tasks load | SKIPPED | Requires successful credential entry |
| R10 | Sign-out clears the session and queue | SKIPPED | Requires an authenticated session |

## 6. Simulated failures versus real outages

M9 and R6 were deliberate page-level `fetch` overrides. Their displayed messages contained the literal “F2 simulated…” text. No corresponding server request appeared in the F1 log, and both backends continued returning health 200 throughout. No 5xx response, traceback, timeout, restart, or real network loss occurred.

No actual backend outage was injected or observed.

## 7. Database and isolation evidence

### 7.1 F1 database fingerprint, before and after

The F1 database was fingerprinted immediately before F2 and again afterward. All values are identical:

| Item | Before | After |
|---|---|---|
| SHA-256 | `622fa5dbaa62e53a87ab3f07b30954aa78b2e28c9db91aff8835ec5725b52eb4` | Same |
| Size | 151,552 bytes | Same |
| Modification time | `2026-10-29 00:23:24.476` | Same |
| Incidents | 5 | 5 |
| Non-demo incidents | 0 | 0 |
| Rescue tasks | 1 | 1 |
| Assignments | 1 | 1 |
| Audit events | 7 | 7 |
| Users | 3 | 3 |
| Teams | 3 | 3 |

The F1 server log gained exactly two entries during F2, both `POST /api/v1/auth/login` → 401, from the two deliberately failed sign-in attempts. Older non-GET entries in the filtered evidence file belong to the earlier F1 run and predate F2. No write reached the F1 database.

### 7.2 Existing databases and services

| Item | Result |
|---|---|
| Port-8000 backend | PID 14828; health 200 before and after; never stopped or restarted |
| Port-8001 backend | PID 13744; health 200 before and after; never stopped or restarted |
| `resqnet-local.db` | 151,552 bytes; mtime unchanged at `2026-10-27 23:28:02.687` |
| `test.db` | 139,264 bytes; mtime unchanged at `2026-10-27 18:04:44.533` |
| Android emulator | `emulator-5554 device`; `emulator.exe` PID 8628 and `qemu-system-x86_64.exe` PID 18380 unchanged |
| Smart App Control | `VerifiedAndReputablePolicyState = 1` (enabled) |
| Mobile backup | `citizen-mobile-backup-20261028-020014.zip`; SHA-256 `1839358e8a31fd3750027ef3d802b822be3bf8e869ff8ac8a9f333954390f6fe` |
| Repository | No source, documentation, environment, or database file was created or edited by the F2 execution. Git status showed the same top-level untracked entries as before. Because the repository is entirely untracked, Git cannot detect intra-directory changes; no write action was performed. Vite may have refreshed ignored caches under `node_modules/.vite`. |
| Dev servers | Left running at the end of the run: 5173 and 5174, both health 200 |

### 7.3 No external effects

Only HTTP reads and the two failed login attempts occurred. No report submission, verification, assignment, reassignment, or task-status action was clicked. No alert, notification, SMS, dispatch, weather-provider call, or external data request was made. Weather was disabled.

## 8. Untested flows and limitations

1. **Seven checks skipped by credential policy.** Successful verifier and operator sign-in, review queue, timeline, incident selection, queue refresh, citizen-role rejection, operator teams/tasks, and sign-out were not exercised in the browser.
2. **Authenticated citizen report path not run.** The optional check for a successful citizen sign-in and report submission was not executed.
3. **M7 is partial.** Authentication gating was verified, but the in-form minimum-length validation could not be reached without a session.
4. **No authenticated UI mutations were tested.** Verification transitions, task creation, assignment, and status changes remain covered only by F1’s API-level checks.
5. **Simulated failures are not outage tests.** M9 and R6 validate client error rendering against page-level overrides, not real backend unavailability.
6. **Single browser, single sequential session.** No parallel sessions, multiple browsers, cross-organization access, load, concurrency, or rate-limit boundary testing was performed.
7. **Mobile not exercised.** The Flutter application and installed APK still target port 8000 and were untouched.
8. **No production-readiness claim.** This run covers a demo environment on loopback only. It does not establish production readiness, real dispatch capability, notification delivery, or live operational use.
9. **Machine-specific artifacts.** All paths in this report refer to the machine that ran F2 and are not portable.
10. **Snapshot, not torn-down environment.** The F1 backend, F2 dev servers, and temporary files remain in place by instruction.

## 9. Artifacts

All paths below are machine-specific. Nothing was deleted or cleaned up.

| Artifact | Path |
|---|---|
| Evidence directory | `C:/Users/ombha/AppData/Local/Temp/resqnet-f2-20261029-004021/` |
| Pre-flight gates | `.../f2-gates.txt` |
| Pre-test fingerprint | `.../f2-pre-fingerprint.txt` |
| Post-test fingerprint | `.../f2-post-fingerprint.txt` |
| Post-test environment | `.../f2-post-env.txt` |
| Main feed and F1 detail | `.../f2-m1-m2-feed-detail.png` |
| Seeded detail and weather | `.../f2-m3-m4-seeded-detail-weather.png` |
| Report modal and failed login | `.../f2-m7-m8-modal-login-failure.png` |
| Simulated feed failure | `.../f2-m9-failure-state.png` |
| Rescue pre-login | `.../f2-r1-prelogin.png` |
| Simulated login failure | `.../f2-r6-login-network-failure.png` |
| Failed rescue sign-in | `.../f2-r7-login-failure.png` |
| Main dev-server log | `.../main-web.log` |
| Rescue dev-server log | `.../rescue.log` |
| Dev-server PIDs | `.../main-web.pid`, `.../rescue.pid` |
