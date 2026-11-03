# Integrated end-to-end rehearsal — 2026-10-30

Target: prove the local demo lifecycle for October 31, 2026 with one isolated
backend database and real clients. This is a **debug/demo rehearsal**, not a
production certification. No emergency dispatch, SMS, paging, or external
provider was contacted.

## 1. Result summary

Scenarios are marked `PASS` only when executed and verified with evidence in the
run directory; `NOT RUN` means no evidence exists.

| # | Scenario | Result | Evidence |
| --- | --- | --- | --- |
| 1 | Fresh isolated SQLite database, normal Alembic migration, health check | PASS | `db/rehearsal-031746.db`, `logs/alembic-*.log`, `logs/health.json` |
| 2 | Citizen submits a valid incident through the API; backend persists it unverified | PASS | incident `494e0fa4-71da-4755-86ac-0acfbc9ae928`, `evidence/lifecycle-result.json` |
| 3 | Public website shows only the permitted projection | PASS | `screenshots/main-web-public-verified-wait.png`, `evidence/public-before-review.json`, `evidence/public-after-review.json` |
| 4 | Authorized verifier reviews and verifies; unauthorized roles receive 403 | PASS | transitions `unverified → under_review → verified`; role checks 403 |
| 5 | Authorized operator creates/assigns a task and updates status through completion | PASS | task `f6551a0b-aca2-40ea-9567-67ca5643034a`, final `completed`, team Delta-07 |
| 6 | Timeline/audit reflects citizen, verifier, and operator actions | PASS | 9 events in `evidence/incident-timeline-after-tz-fix.json` |
| 7 | Live Android app signs in, submits, and receives a reference matching the database | PASS | emulator report `3c57f094-2609-4f2e-8a13-d78ffd9599fc`, `screenshots/live-success-scrolled.png` |
| 8 | Demo Android app works with no backend and labels the submission simulated | PASS | `DEMO-0001`, `screenshots/demo-simulation-scrolled.png`; database unchanged (6 → 6) |
| 9 | Controlled backend failure shows an error, not success; retry creates one report | PASS | `screenshots/live-submit-failure-scrolled.png`, retry report `04c67077-e2ee-4fbd-abfc-b028507677a8`, 6 → 7 rows |
| 10 | Public website backend-down state is explicit, not stale | PASS | `screenshots/main-web-backend-down.png` |
| 11 | Physical Android phone Live + Demo | **NOT RUN** | no device attached (`adb devices` empty); instructions in §7 |
| 12 | Backend regression suite | PASS | 96 passed, `logs/backend-pytest-final.log` |
| 13 | Main web tests, typecheck, production build | PASS | 35 tests, typecheck 0, build 427.61 kB JS |
| 14 | Rescue dashboard typecheck and production build | PASS | 0 errors, build 244.51 kB JS |
| 15 | Flutter analyze and tests | PASS | no issues; 20 tests passed |
| 16 | APK identity, permissions, checksums | PASS | `evidence/apk-manifest-audit.txt`, `evidence/phase3-apk-sha256.txt` |
| 17 | Shared contract conformance | PASS after fix | `evidence/contracts-check.json`; nine pre-fix timestamp deviations documented in §8 |
| 18 | Cleanup of phase-owned processes, evidence preserved | PASS | `evidence/cleanup-verification.txt` |

## 2. Environment and isolation

| Item | Value |
| --- | --- |
| Repository | `E:\project\RESQNET-AI` (no commits made, no staging, no push) |
| Run directory | `%LOCALAPPDATA%\Temp\resqnet-phase3-20261030-031558` (pointer in `resqnet-phase3-current.txt`) |
| Database | run-directory SQLite `db/rehearsal-031746.db`; no application database was touched |
| Backend | FastAPI + uvicorn, `127.0.0.1:8103`, `RESQNET_ENV=development` |
| Main web | Vite 7, `127.0.0.1:5183` |
| Rescue dashboard | Vite 7, `127.0.0.1:5184` |
| CORS | explicit origins for 5183/5184 only |
| Weather | `RESQNET_WEATHER_PROVIDER=disabled` (the UI shows "Weather provider is disabled") |
| Seed | documented demo organization, three demo users, three teams, four seeded incidents |
| Emulator | AVD `resqnet_api36`, API 36 x86_64, software rendering, `emulator-5554` |
| Physical phone | none attached |

Identities used (documented demo accounts, password verified by successful login,
never printed): `citizen@demo.resqnet.local`, `verifier@demo.resqnet.local`,
`operator@demo.resqnet.local`. Server-side role and organization came from the
database; no request supplied its own identity.

## 3. Lifecycle evidence (Steps 1–7)

1. **Isolation** — new SQLite file, Alembic migration logs, health
   `mode=local-persistent-demo`. Port 8103 was confirmed unused before start.
2. **Citizen submission** — API harness and, separately, the Live app created
   reports that start `unverified`/`reported`/`unknown`. The success screen
   states the report is unverified and does not trigger emergency services.
3. **Persistence** — row counts moved exactly as expected: API report 5 → 6
   (before app tests), Live emulator report 6, retry report 7. No duplicate was
   created by the failed attempt.
4. **Public projection** — before review: label "Approximate area — urban
   waterlogging report", `12.9, 77.61`, `coarse`, 1100 m. After verification:
   "Approximate area — verified urban waterlogging observation",
   `12.901, 77.61`, `approximate`, 110 m. Reporter identity, description,
   source, organization, and stored geometry are not in the public payload.
   The public site shows the unverified and verified states with the risk and
   verification legends kept separate.
5. **Verification** — authorized verifier performed
   `unverified → under_review → verified`; a citizen and a rescue operator
   received 403 on the same route, and a verifier received 403 creating an
   incident. Observed status moved `reported → triaged → active`.
6. **Rescue coordination** — operator created a draft task, assigned team
   Delta-07 (availability changed accordingly), then
   `assigned → in_progress → completed`. Task audit and the combined incident
   timeline record all actions with actor IDs.
7. **Web surfaces** — the main web displayed the public feed, map, risk and
   verification legends, weather-disabled notice, and point-risk card. The
   rescue dashboard loaded the review queue, selected record, team list, task
   record, and chronological audit timeline from the real isolated API.

## 4. Android device tests (emulator)

### Live variant

- Built from the repository with
  `RESQNET_API_BASE_URL=http://10.0.2.2:8103/api/v1`; package
  `com.resqnet.citizen`, label "RESQNET Citizen Live".
- Merged manifest contains `android.permission.INTERNET`; APK SHA-256
  `99a090cc9814d4ce408021e2607addf5b0333d7ec78b675b37163ee10cfb9b48`
  (155,098,208 bytes), copied to
  `apks/RESQNET-Citizen-Live-P3-8103-debug.apk`.
- The UI shows the local API target. Sign-in, a complete form, and submission
  succeeded; the success reference matched the persisted incident ID.
- Failure drill: the phase-owned backend was stopped. Submission displayed
  "Unable to reach the local demo API. Check the server address and connection."
  with the form retained, no success screen, and the database still at 6 rows.
  After restarting the same isolated backend, one retry produced exactly one
  new report (`04c67077-…`, database 7) and the success screen repeated the
  unverified/no-dispatch statement.

### Demo variant

- Package `com.resqnet.citizen.demo`, label "RESQNET Citizen Demo"; byte-identical
  to the Phase 2 demo build, SHA-256
  `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317`.
- Merged manifest and on-device `dumpsys` show **no** `android.permission.INTERNET`.
- Compiled Dart code contains no `10.0.2.2`, `127.0.0.1`, `api/v1`, or
  `RESQNET_API_BASE_URL` strings; the gateway is `SimulatedReportGateway`
  (`lib/demo_app.dart`, `lib/simulated_report_gateway.dart`).
- Banner "STANDALONE DEMO · SIMULATION ONLY · NOTHING IS SENT", no sign-in.
  Submission returned `DEMO-0001` and stated "SIMULATION — NOT SENT. … Nothing
  was sent to a server and no emergency service was contacted."
- Backend row count unchanged before and after (6 → 6).

### Physical phone

No Android device was visible to `adb`, so no phone scenario was executed and
no phone evidence is claimed. See §7 for exact instructions.

## 5. Backend-down web behavior

With the backend stopped, the main web showed "Backend unavailable — Failed to
fetch the FastAPI server, then try again." and a "Retry connection" action,
"Showing all reports (0)", and unavailable labels for weather and point risk.
It did not present cached data as current. The layered risk banner still adds
the parenthetical "Incident reports remain active" when its own risk fetch
fails; this is accurate for the risk layer but reads oddly with an empty feed —
recorded as a minor UX follow-up, not a data-truth defect.

## 6. Regression results

| Suite | Command (summarized) | Result |
| --- | --- | --- |
| Backend | `pytest backend/tests -q --basetemp=<run>\pytest-tmp-final -o addopts=""` | 96 passed (22.19 s) |
| Main web tests | `npm test` | 35 passed |
| Main web types | `npm run typecheck` | 0 errors |
| Main web build | `npm run build` | 427.61 kB JS / 128.10 kB gzip |
| Rescue types | `npm run typecheck` | 0 errors |
| Rescue build | `npm run build` | 244.51 kB JS / 75.20 kB gzip |
| Flutter static | `flutter analyze` | No issues |
| Flutter tests | `flutter test` | 20 passed |
| Contracts | `config/contracts_check.py` | post-fix payloads conform; see §8 |

Logs are in the run directory `logs/`. Tests used external basetemps; no
existing database was migrated, seeded, or reset.

## 7. Physical phone instructions (NOT RUN)

Live over USB (preferred; no router or firewall change):

1. Enable developer options and USB debugging, connect the phone, accept the
   RSA prompt, confirm the serial with `adb devices -l`.
2. Install the already-built Live APK (it targets `127.0.0.1:8103` on the phone):
   `adb -s <serial> install -r apks\RESQNET-Citizen-Live-P3-8103-debug.apk`
3. Forward the port: `adb -s <serial> reverse tcp:8103 tcp:8103`.
   Re-run after every reconnect; check with `adb reverse --list`.
4. Start the isolated backend on the laptop as in the runbook, then open the app,
   sign in with the demo citizen account, submit, and confirm the reference
   exists in the run database.
5. Capture: `adb -s <serial> exec-out screencap -p > phone-live-success.png`,
   `adb -s <serial> shell "uiautomator dump /sdcard/window.xml"`, and a read-only
   row count from `db/rehearsal-031746.db`.

Live over trusted LAN (fallback, not rehearsed): start uvicorn with
`--host 0.0.0.0`, allow TCP 8103 in the private-network firewall profile,
rebuild the APK with `RESQNET_API_BASE_URL=http://<laptop-LAN-IP>:8103/api/v1`,
install it, and repeat step 4. Do not use a public tunnel.

Demo on the phone: `adb -s <serial> install -r <demo apk>`, then enable airplane
mode, submit, and confirm `SIMULATION — NOT SENT` and an unchanged database.

These steps were not executed; treat the phone columns of any demo-day checklist
as unverified until they are.

## 8. Defect found and fixed

Contract validation and a dashboard screenshot exposed a real timestamp defect:
SQLite returns naive datetimes, and authenticated responses serialized them
without an offset (for example `2026-10-29T21:50:24.116524`). The dashboard
formats with `timeZone: "UTC"`, so JavaScript parsed the value as local time and
displayed **04:20 PM UTC** for a **21:50 UTC** event — a 5.5-hour error on the
operator timeline and incident detail.

Fix, limited to serialization (no schema or data migration):

- `backend/app/incidents/schemas.py`: one `_utc_timestamp` helper; explicit UTC
  serializers on `IncidentResponse.observed_at/reported_at`,
  `AuditEventResponse.created_at`, and `IncidentTimelineEventResponse.occurred_at`.
- `backend/tests/test_api.py` and `backend/tests/test_verification_console.py`:
  assertions that these fields end in `Z`.

Verified: focused tests 33 passed, full suite 96 passed, fresh evidence shows
`…Z` on detail, timeline, and audit (`evidence/utc-serialization-check.json`),
and the recaptured dashboard shows **10:29 PM UTC**
(`screenshots/rescue-operator-session-after-tz-fix.png`).

Known remaining deviations: rescue-task `created_at`/`updated_at` and assignment
`assigned_at` are still serialized without an offset. The dashboard does not
display them today, so they were left out of this minimal fix and should be
normalized before any client consumes them.

## 9. Evidence index

- `evidence/lifecycle-result.json`, `incident-created.json`,
  `public-before-review.json`, `public-after-review.json`,
  `incident-timeline*.json`, `incident-audit.json`, `task-*.json`
- `evidence/apk-manifest-audit.txt`, `evidence/phase3-apk-sha256.txt`
- `evidence/contracts-check.json`, `evidence/utc-serialization-check.json`
- `evidence/process-ownership-before-cleanup.txt`, `evidence/cleanup-verification.txt`
- `logs/` (backend, pytest, builds, Flutter, contract/timestamp checks)
- `screenshots/` (public feed before/after verification, backend down and
  recovered, verifier/operator sessions before and after the timestamp fix,
  Live success/failure/retry, Demo simulation)
- `apks/` (Phase 3 Live APK plus preserved Phase 2 builds)

Timestamps in this document are UTC unless a local run timestamp is quoted.

## 10. Cleanup and current state

The phase-owned backend, both Vite servers, and the emulator started during this
phase were stopped after the tests; port ownership was recorded first. The
isolated database, logs, screenshots, and APKs were preserved. No pre-existing
service was stopped, no database was deleted, and nothing was committed or
pushed. The ADB server and unrelated applications were left alone.

## 11. Limitations

- Rule-based risk and simulated flood polygons remain demo heuristics; lower
  risk is never a safety guarantee.
- Weather is disabled; no external model data was used or claimed.
- No notification, SMS, paging, rescue dispatch, or external provider is wired.
- The public projection reduces precision; it is not anonymization.
- Physical phone scenarios and LAN networking were not executed.
- The demo database contains synthetic reports; do not present them as real
  incidents.
