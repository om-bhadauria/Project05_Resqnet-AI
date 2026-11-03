# Phase 1 — Operational Data Foundation

Date: 2026-11-01  
Repository: `E:\project\RESQNET-AI`  
Phase status: **Implemented and verified within the local prototype boundary.**  
Production readiness: **Not claimed.** No real emergency data, dispatch, SMS, provider ingestion, or production identity system is involved.

## 1. Outcome

The local lifecycle now works end to end:

Citizen Live submission → server-classified operational incident → organization-scoped website queue → authorized verification → eligible rescue task → team assignment → task status updates → persistent audit timeline.

Key results:

- An authenticated Live citizen submission through `POST /api/v1/incidents` is persisted as an operational record (`is_demo: false`, `source: citizen_report`).
- Seeded practice records remain explicitly demo (`is_demo: true`, `data_classification: demo`) and were never relabelled.
- The standalone Flutter Demo app still has no HTTP transport and sends nothing.
- The Main Website has a new authenticated `/incidents` operations console for inspection, filtering, verification, and rejection.
- The Rescue Dashboard uses the same backend incident records and now blocks task creation until an incident is `corroborated` or `verified`; tasks inherit the incident's operational/demo classification.
- Verification, assignment, and status history survived a real backend restart against the same temporary SQLite database.
- Cross-role and cross-organization attempts were rejected in API and browser/API verification.

No database schema or migration change was required.

Product boundaries were preserved: Overview keeps its dashboard-style layout, the Global Disaster Map keeps its immersive globe and floating tools, the two pages remain separate, all pre-existing routes remain available, and this phase added no visual redesign. The only navigation change is enabling the new `/incidents` route.

## 2. Initial findings and discrepancies

The inspection used the current source and tests rather than older audit prose.

| Area | Finding before this phase | Action taken |
|---|---|---|
| Citizen Live submission | `POST /incidents` hard-coded every report as demo (`source: citizen_report_demo`, `is_demo: true`), including the Flutter Live build. This was documented as gap G-02 in the earlier audit. | Introduced a server-owned `IncidentClassification`; the HTTP route uses `OPERATIONAL_CITIZEN_SUBMISSION`. The client cannot supply `is_demo` or `source`. |
| Flutter Live/Demo boundary | Live uses `HttpReportGateway`; Demo uses `SimulatedReportGateway` with no HTTP client. The transport boundary was already correct. | Preserved it. Live copy still described submissions as "demo data"; corrected the Live copy to operational/unverified wording. Demo copy remains explicitly simulated. |
| Main Website | Public incident pages existed, but there was no authenticated incident operations console and no verification UI. | Added `/incidents` as an enabled route with a role-gated, organization-scoped console. |
| Rescue Dashboard | A verifier/operator console and rescue task workflow already existed. Task creation did not explicitly reject unreviewed incidents at the repository boundary, and task UI language was demo-oriented. | Added corroborated/verified eligibility, classification inheritance, operational/demo task labels, neutral coordination language, and an eligibility guard in the UI. |
| Duplicate submissions | No duplicate guard existed for repeated identical reports. | Added a five-minute, same-reporter/same-organization duplicate check returning `409 duplicate_submission`. |
| Review queue filtering | The queue existed but lacked operational filtering/search fields. | Added server-side `q`, `verification_status`, `observed_status`, `estimated_risk`, `record_mode`, and `history` filters. |
| Documentation | `docs/api-contracts.md`, `README.md`, and `docs/local-development.md` stated that new reports are demo data. | Updated current documentation. Historical dated audit reports were left unchanged and are treated as historical evidence, not current behavior. |

## 3. Changed files and reasons

### Backend

| File | Reason |
|---|---|
| `backend/app/incidents/repository.py` | Added `IncidentClassification`, `OPERATIONAL_CITIZEN_SUBMISSION`, `DuplicateIncidentError`, the five-minute duplicate guard, classification-driven `create()`, classification in the creation audit event, and queue filters. |
| `backend/app/api/routes/incidents.py` | The create route now uses `OPERATIONAL_CITIZEN_SUBMISSION`; the review queue forwards the new filters. |
| `backend/app/main.py` | Added the structured `409` handler for `DuplicateIncidentError`. |
| `backend/app/rescue_coordination/repository.py` | Task creation now requires `corroborated` or `verified`; the task inherits `incident.is_demo`; the creation audit records the inherited classification. |
| `backend/tests/test_operational_foundation.py` | New tests for operational/demo separation, queue filtering, verification, eligibility, assignment, history, restart persistence, role denial, and organization isolation. |
| `backend/tests/test_api.py` | Fixtures updated to create tasks from a verified seeded incident under the stricter eligibility rule. |
| `backend/tests/test_transaction_reliability.py` | Same eligibility fixture update. No assertions were weakened or removed. |

### Main Website

| File | Reason |
|---|---|
| `apps/main-web/src/pages/IncidentsPage.tsx` | New authenticated operations console: sign-in, role gate, summary counts, filters, list/detail split, operational/demo/historical badges, verification form, audit timeline, loading/empty/error states. |
| `apps/main-web/src/lib/incidentConsole.ts` | Pure state-machine, label, tone, query, summary, timeline, and eligibility helpers. |
| `apps/main-web/src/lib/nav.ts` | Enabled `/incidents` and added its page title/description. Existing routes were preserved. |
| `apps/main-web/src/RootApp.tsx` | Routed `/incidents` and updated the not-found availability text. |
| `apps/main-web/src/styles/shell.css` | Added console layout, form, badge, timeline, error, and responsive rules. No redesign of existing pages. |
| `apps/main-web/src/test/entry.ts` | Exported the incident console helpers for tests. |
| `apps/main-web/src/nav.test.mjs` | Updated enabled-navigation expectations and added `/incidents`. |
| `apps/main-web/src/render.test.mjs` | Updated planned-link counts and added an assertion that `/incidents` is an enabled link. |
| `apps/main-web/src/incidentConsole.test.mjs` | New pure-helper tests. |
| `apps/main-web/package.json` | Added the new test file to the test command. |

### Rescue Dashboard

| File | Reason |
|---|---|
| `apps/rescue-dashboard/src/App.tsx` | Added eligibility guard, operational/demo task chips, mode-aware success feedback, neutral coordination wording, and an eligibility note. Invalid task creation is blocked before the request; the backend remains authoritative. |
| `apps/rescue-dashboard/src/styles.css` | Added the operational task chip style. |

### Citizen Mobile

| File | Reason |
|---|---|
| `apps/citizen-mobile/lib/report_screen.dart` | Corrected Live-only copy that still called submissions "demo data". Live now describes an operational, unverified submission that never triggers dispatch; Demo still displays "SIMULATION — NOT SENT". No gateway, validation, or transport behavior changed. |
| `apps/citizen-mobile/test/widget_test.dart` | Updated the two Live copy assertions and added an assertion that the Live submit button does not say "Submit demo report". |

### Documentation

| File | Reason |
|---|---|
| `docs/api-contracts.md` | Documented operational Live classification, demo seeding, duplicate `409`, queue filters, task eligibility, and classification inheritance. |
| `README.md` | Replaced the outdated "new reports are demo data" statement. |
| `docs/local-development.md` | Corrected the Live submission result wording. |
| `docs/phase-1-operational-data-foundation.md` | This report. |

## 4. Database and migration changes

None.

- No model, column, index, or migration was added.
- The isolated verification database was created from Alembic head `20261030_0004`; the same head remained after the run.
- Existing `is_demo`, source, verification, assignment, and audit fields were already sufficient.
- The original development database was not opened or modified. Verification used a temporary database under `C:\Users\ombha\AppData\Local\Temp\resqnet-phase1-e2e-20261101\phase1.db`.

## 5. API changes

### `POST /api/v1/incidents`

- Still requires an authenticated citizen.
- Server sets `verification_status=unverified`, `observed_status=reported`, `estimated_risk=unknown`, source `citizen_report`, `is_demo=false`.
- Server rejects client-supplied `is_demo` or `source` with `422 validation_error`.
- The creation audit event records `details.classification = "operational"` and, when supplied, coordinates.
- An identical repeat by the same reporter in the same organization within five minutes returns `409` with `code: "duplicate_submission"` and the existing incident ID in the error details.
- Existing validation is preserved: description length, category, WGS84 ranges, both-or-neither coordinates, and timezone-aware `observed_at`.

### `GET /api/v1/incidents/review-queue`

Added optional server-side filters:

- `q` (bounded text search)
- `verification_status`
- `observed_status`
- `estimated_risk`
- `record_mode` (`operational` or `demo`)
- `history` (`active` or `historical`)

Invalid filter values return `422 validation_error`. Organization scoping is unchanged.

### Rescue task creation

- Requires an incident in `corroborated` or `verified` state; other states return `409 workflow_conflict`.
- The task inherits `incident.is_demo`; the client cannot choose the mode.
- The task creation audit records the inherited classification.
- Existing assignment, reassignment, status transition, and cross-organization rules are unchanged.

No shared contract file required a change. `incident_submission.v1.json` already disallows additional properties, which enforces that clients cannot submit `is_demo`; `public_incident.v1.json` already carries `is_demo` and `data_classification`.

## 6. Live versus Demo behavior

| Path | Transport | Backend record | Marker |
|---|---|---|---|
| Citizen Live (`HttpReportGateway`) | Authenticated HTTP `POST /api/v1/incidents` | Persisted operational incident | `is_demo=false`, `data_classification=operational`, source `citizen_report` |
| Citizen Demo (`SimulatedReportGateway`) | No HTTP client; no INTERNET permission in the Demo build | No backend record | UI says "SIMULATION — NOT SENT" and returns a local `DEMO-…` reference |
| Seeded backend fixtures | Direct seed writes, never the HTTP route | Persisted practice incidents | `is_demo=true`, `data_classification=demo` |
| Rescue task from operational incident | Authenticated HTTP | Persisted task | `is_demo=false` |
| Rescue task from demo incident | Authenticated HTTP | Persisted practice task | `is_demo=true` |

The Live/Demo boundary is therefore a server-owned classification plus two separate client paths, not a global flag flip. Operational and demo records remain distinct in storage, API responses, audit details, and UI.

## 7. End-to-end verification

Environment:

- Isolated temporary SQLite database, migrated to `20261030_0004`.
- Second organization, verifier, operator, and team created only in the temporary database.
- Backend on `127.0.0.1:8197`; Main Website preview on `127.0.0.1:5197`; Rescue Dashboard preview on `127.0.0.1:5198`.
- Weather provider disabled; no ingestion, dispatch, SMS, or external action.
- Free ports were checked first. Only services started in this session were stopped or restarted.

### Pre-restart API workflow

Exact result: **55 of 55 checks passed** (`artifacts/phase-1-operational-foundation/e2e-results.json`). Temporary bearer-token values in the captured JSON were redacted before preservation.

| Requirement | Evidence |
|---|---|
| A. Live submission → operational | `201`; `is_demo=false`; source `citizen_report`; starts `unverified`; public projection labels it operational and omits description/source/reporter. |
| B. Demo remains demo | Seeded fixture stayed `is_demo=true`; operational filter returned only the Live record; demo filter/summary counted four fixtures. The standalone Demo app was verified by source and widget tests to send nothing. |
| C. Authorized inspection | Verifier review queue contained the operational record; search found exactly that record; verification/status/risk/history filters behaved. |
| D. Verify/reject | `under_review → verified` succeeded; queue state and timeline updated; timeline recorded one creation and two verification events with the verifier's identity. |
| E. Task creation/assignment | `verified` incident produced a `201` task with `is_demo=false`; available team assigned; assignment history had one record. |
| F. Task status/history | `in_progress → completed` persisted; audit contained one create, one assignment, and two status events; actor identity recorded; reopening a completed task returned `409`. |
| G. Unauthorized actions | Citizen queue read `403`; citizen verification `403`; unauthenticated queue read `401`; verifier task creation `403`; verifier team assignment `403`. |
| H. Cross-organization | Other organization's queue and task list excluded the protected records; timeline read, task mutation, and assignment read returned `404`; session belonged to a different organization. |
| I. Invalid/duplicate | Short description `422`; half coordinates `422`; client `is_demo` `422`; naive timestamp `422`; validation envelope included `code` and `request_id`; duplicate returned `409 duplicate_submission`. |

### Restart persistence

The backend was stopped and restarted against the same temporary database. Exact result: **19 of 19 checks passed** (`artifacts/phase-1-operational-foundation/e2e-restart-results.json`).

Verified after restart:

- Both seeded accounts could authenticate again.
- The incident remained `verified`, operational, and searchable.
- The timeline still had the creation and both verification events with the verifier's actor ID.
- The task remained `completed`, operational, and assigned to the same team.
- Assignment history and the four task audit events persisted.
- The public projection remained operational and still excluded the description.

Temporary database state after restart:

| Measure | Count |
|---|---|
| Incidents | 5 |
| Operational incidents | 1 |
| Demo incidents | 4 |
| Rescue tasks | 1 (operational, completed) |
| Assignments | 1 |
| Audit events | 7 (3 incident, 4 rescue task) |
| Users / organizations | 4 / 2 |
| Alembic version | `20261030_0004` |

The counts confirm that restarting did not duplicate the seed data and did not lose operational history.

## 8. Browser verification

Evidence:

- `artifacts/phase-1-operational-foundation/screenshot-main-web-incidents.png`
- `artifacts/phase-1-operational-foundation/screenshot-rescue-dashboard.png`

Main Website (`#/incidents`):

- Signed in as the seeded verifier.
- Summary showed 5 visible records, 1 operational, 4 demo fixtures, 2 awaiting review.
- The operational E2E report showed its description, timestamps, original location, WGS84 coordinates, `citizen_report` source, verified state, and the full incident plus rescue-task audit history.
- The `record_mode=operational` filter reduced the queue to exactly the one operational record and showed 0 demo fixtures.
- Rejected a demo fixture through the UI. It became `Rejected`/`Historical` while remaining labeled `Demo`, with the rejection note and actor in the timeline.
- Terminal records showed no further verification action.

Rescue Dashboard:

- Signed in as the seeded rescue operator.
- The operational E2E incident was visible with an `Operational record` label.
- The existing task appeared as `E2E coordination: bridge road · completed OPERATIONAL`, assigned to `Delta-07`.
- The timeline showed creation, assignment, in-progress, and completed events with actor identities.
- Safety copy stated that no dispatch, SMS, or external provider is connected.

Browser console: no console messages were reported on either application.

## 9. Tests and builds

| Check | Command | Exact result |
|---|---|---|
| Backend full suite | `cd backend && ../.venv/Scripts/python.exe -m pytest -q --basetemp=.test-tmp` | **219 passed, 3 skipped, 1 failed** |
| Phase 1 focused backend | `... -m pytest tests/test_operational_foundation.py -q --basetemp=.test-tmp-p1` | **4 passed** |
| Main Website | `cd apps/main-web && npm test` | **235 tests, 235 pass, 0 fail, 0 skipped** |
| Main Website production build | `VITE_API_BASE_URL=http://127.0.0.1:8197/api/v1 npm run build` | **Success** (typecheck included; Vite emitted only the existing large-chunk warning) |
| Rescue Dashboard production build | `VITE_API_BASE_URL=http://127.0.0.1:8197/api/v1 npm run build` | **Success** (typecheck included) |
| Flutter analyze | `flutter analyze` | **No issues found** |
| Flutter tests | `flutter test` | **20 passed** |

The single backend failure is the pre-existing time-dependent test `tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health`. It inserts a fixed historical timestamp and expects freshness `current`; at the current date the service correctly reports `stale` (`assert 'stale' == 'current'`). The test was not modified, skipped, or weakened because it is outside this phase and encodes a real time-relative contract that needs a deterministic clock, not a loosened assertion.

## 10. Known limitations

- **No evidence storage.** Evidence upload, malware scanning, and evidence review are not implemented. The console explicitly states that no attachments are stored and that the description plus audit history are the review material.
- **Demo workflow B is local-only.** The standalone Demo app produces a local `DEMO-…` simulation and never creates a backend record. Seeded backend fixtures are the explicit demo records used for queue/dashboard practice. This is intentional and is not a substitute for a server-side demo-submission route.
- **Session handling.** The Main Website keeps its bearer token in memory only; a page reload signs the user out. This is safer than local storage but is not a production session design.
- **Authentication is prototype-grade.** No MFA, refresh tokens, revocation, lockout, onboarding, or production key management. Seeded local accounts remain the only accounts.
- **Rate limits are in-process.** Multi-worker or proxied deployment needs shared limiting and trusted client-identity handling.
- **No new APK was built.** The Flutter change is copy-only and was verified with `flutter analyze` and 20 widget tests. Existing APK artifacts predate this copy change; a device/APK refresh remains a follow-up.
- **Operational does not mean production.** "Operational record" means a persisted, network-submitted local record with server-owned classification. Public incident data remains precision-reduced, not anonymized, and the local backend is not a production emergency system.
- **The end-to-end harness is not committed.** Its check names and results are preserved in the two JSON artifacts; the durable regression coverage is `backend/tests/test_operational_foundation.py`.
- **The Main Website must be built with `VITE_API_BASE_URL`.** A default build points at `http://localhost:8000/api/v1`, so the preview used an explicit build-time value.
- **No per-field evidence metadata exists yet.** The detail view shows recorded timestamps, location, source, and IDs, but there are no attachment records to display.

## 11. Remaining dependencies for the next phase

1. Evidence upload, storage references, type/size validation, scanning, access control, and evidence-linked verification.
2. Production identity and session lifecycle: onboarding, MFA, refresh/revocation, lockout, secure key rotation, and role administration.
3. Shared machine-readable contracts and fixtures for the review queue, verification requests, rescue tasks, and assignment history.
4. Deterministic-clock repair of the pre-existing ingestion freshness test.
5. Rebuild the Live and Demo APKs, install them, and repeat the citizen submission check on a device/emulator.
6. A production data store, spatial indexing suitable for the public feed, and shared rate limiting.
7. A server-side demo-submission mode only if product requirements need demo records to travel through the HTTP boundary; the current design deliberately keeps demo seeding separate.

## 12. Repository and safety compliance

- No original development database was opened or modified.
- No migration or schema change was made.
- No provider integration was changed and no ingestion was triggered.
- No SMS, dispatch, alert delivery, or real emergency action occurred.
- No credentials were added to source, docs, or logs. The temporary run used a local fixture password and a non-production token secret.
- No existing report, screenshot, APK, or artifact was deleted.
- No Git staging, commit, push, reset, checkout, or cleanup was performed.
- Ports were checked before service startup. Only the backend and preview servers started in this session were stopped at cleanup; unrelated processes were left untouched.
- Verification used an isolated temporary database and a second test organization created only there.
