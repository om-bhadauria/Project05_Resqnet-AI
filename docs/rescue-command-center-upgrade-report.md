# Rescue Operations Command Center Upgrade

Date: 2026-11-02
Scope: `apps/rescue-dashboard` plus the minimal backend demo-session support it requires. Main website, citizen mobile app, database contents, and Phase M3 were not modified.

## Local URLs

- Rescue Dashboard (exact): http://127.0.0.1:5174/
- Main website (unchanged): http://127.0.0.1:5173/
- Backend API: http://127.0.0.1:8000/api/v1
- Backend health: http://127.0.0.1:8000/api/v1/health

The dashboard is left running on port 5174 after verification.

## Demo authentication behavior

Opening the Rescue Dashboard in local development now lands directly on the Command Center:

1. The client calls `POST /api/v1/auth/demo-session` once on load.
2. The backend resolves the existing seeded demo operator (`operator@demo.resqnet.local`, role `rescue_operator`, demo organization) and returns the normal bearer token envelope with `demo_session: true`.
3. The client stores the token in React memory only. It is not written to `localStorage`, `sessionStorage`, cookies, or the URL, and it is discarded on reload or sign-out.
4. No password is hardcoded, transmitted, or stored by the client.
5. A visible `DEMO MODE` badge and a data-boundary strip identify the session and the demo fixtures.

This is not an authentication bypass. The backend route fails closed with `403` unless all of the following hold:

- `RESQNET_DEMO_AUTO_LOGIN` is true (default true in `development`/`test`, false otherwise),
- demo seeding is enabled,
- the environment is `development` or `test`,
- the request peer is loopback (`127.0.0.1`, `::1`, `localhost`, or the test client).

It returns `404` when the seeded operator is absent. Production rejects demo seeding, so this path cannot be enabled there. Every downstream route still requires the bearer token and still enforces role and organization scope. The demo operator token receives `403` from verifier-only verification transitions; this is asserted by backend tests. Normal email/password sign-in remains available through the login screen, including for a verifier account, and is unchanged.

Client opt-out: set `VITE_DISABLE_DEMO_AUTOLOGIN=true` before starting Vite; the dashboard then shows the manual sign-in screen. If the automatic request fails, the client shows a retry action and the manual form instead of falling back to any synthetic identity.

Frontend files: `src/App.tsx` (auto-session, session state, role gating), `src/components/LoginScreen.tsx` (demo/checking/retry/manual states), `src/api.ts` (`createDemoSession`, `login`).

Backend files: `backend/app/api/routes/auth.py` (route and gating), `backend/app/auth/service.py` (seeded operator lookup), `backend/app/core/config.py` (`demo_auto_login`), `backend/tests/test_demo_session.py` (11 tests), `backend/tests/conftest.py`, `backend/.env.example`, `docs/api-contracts.md`.

## Dashboard modules

### Command Center (default view)

- Header: RESQNET AI branding, `Command center` / `Incident operations` navigation, `DEMO MODE`, role/organization badge, refresh, sign out.
- Data boundary strip: counts of demo fixtures and operational records, plus `DEMO SESSION`. The strip never relabels demo records as operational.
- KPI cards (6): Active Incidents, High-Risk Incidents, Available Rescue Teams, Assigned Rescue Tasks, Nearby Hospitals, Available Safe Shelters.
  - Incidents/teams/tasks use live authenticated API data.
  - Hospitals and shelters show `—` with an `UNAVAILABLE` badge and the missing contract reason; they are never shown as zero.
  - Cards are actionable: they open the operations view or scroll to the relevant unavailable-data explanation.
- Live rescue map (central workspace):
  - Reference street basemap from OpenStreetMap raster tiles, rendered with a bespoke Web Mercator/SVG-CSS layer in React (no new dependency).
  - Organization incidents plotted only from stored WGS84 coordinates; marker color by estimated risk, ring state by verification status, label for the selected incident.
  - Provider-attributed official event layer loaded on demand for the current viewport through the public `/events` endpoint, with an event detail card and attribution.
  - Layer panel marks rescue-team locations, hospitals, relief shelters, safe zones, evacuation routes, and blocked roads as unavailable with explicit reasons. Only incidents and official events are toggleable.
  - Pan, double-click zoom, zoom buttons, fit-to-incidents, coordinates/zoom readout, OSM attribution, tile-failure warning, and “no mapped incidents” state.
- Selected-incident bar linking the map selection to the intelligence panel and to incident operations.
- Rescue intelligence panel:
  - Selected incident with risk/verification/observed tags and demo/operational chip.
  - Nearest hospitals, safe zones, emergency shelters, evacuation routes: each explicitly unavailable with the missing requirement; no route is labeled safe.
  - Rescue team availability from the real organization roster (name, capability, availability), with demo chips and no plotted location or live-tracking claim.
  - Incident prioritization: deterministic client-side triage of loaded records, labeled as a triage aid, not a prediction.
- Footnotes repeating the data-boundary and risk-meaning rules.

### Incident operations (preserved and refined)

- Organization-scoped incident review queue with risk bars and verification pills.
- Incident detail: category, observed status, estimated risk, verification, record type, observed time, coordinates, active task and assigned team.
- Verifier-only transition card: review note (minimum 3 characters), Under Review / Corroborate / Verify / Reject transitions limited to the legal state machine, terminal-state note. Hidden for operators.
- Operator-only assignment panel: available-team roster, `Assign team` / `Reassign`, disabled states for monitoring/unavailable/already-assigned teams, explicit “no real dispatch” statement, rescue eligibility enforced (corroborated or verified only).
- Task records with Start / Complete / Cancel transitions and reasons recorded by the backend.
- Audit timeline with action, timestamp, subject, reason, details, and actor; demo chip retained.
- Role and organization checks, 401 sign-out handling, and 403 guidance remain intact. All mutations still go through the existing authorized backend endpoints and audit log.

### User experience

- Dark emergency-command-center visual language: deep navy surfaces, accent cyan, critical red, warning amber, success green.
- Compact KPI cards, clear severity/verification encoding, large map, responsive breakpoints at 1460/1280/980/720/480 px.
- Navigation, KPI cards, layer checkboxes, map controls, official-event loading, selection, assignment, task status, verification, retry, refresh, and sign-out are wired to real behavior. No placeholder control was added.
- Reduced-motion support and keyboard-focusable controls; no horizontal overflow at the 544×633 px verification viewport.

## API endpoints used

| Purpose | Endpoint | Notes |
| --- | --- | --- |
| Demo session | `POST /auth/demo-session` | Loopback/dev/test only; returns normal token + `demo_session: true` |
| Manual sign-in | `POST /auth/login` | Unchanged |
| Review queue | `GET /incidents/review-queue` | Bearer token; organization-scoped |
| Incident timeline | `GET /incidents/{id}/timeline` | Bearer token; organization-scoped audit events |
| Verification transition | `POST /incidents/{id}/verification` | Verifier only; preserved |
| Team roster | `GET /rescue-teams` | Rescue operator only |
| Task roster | `GET /rescue-tasks` | Rescue operator only |
| Create task | `POST /rescue-tasks` | Rescue operator only; preserved |
| Assign/reassign | `POST /rescue-tasks/{id}/assignments` | Rescue operator only; preserved |
| Task status | `PATCH /rescue-tasks/{id}/status` | Rescue operator only; preserved |
| Official events | `GET /events?bbox=...&limit=200` | Public; provider-attributed records in the map viewport |

## Features still unavailable (honest gaps)

- Hospitals: no facility endpoint, capacity feed, or coordinates in the current contract. The KPI and intelligence section show `UNAVAILABLE`; nothing is plotted.
- Safe zones: no verified safe-zone geometry. No area is labeled safe.
- Emergency/relief shelters: no shelter registry or status feed.
- Evacuation routes and blocked roads: no routing engine or verified road-condition source. No calculated route is presented and no route is labeled safe.
- Rescue team locations/live tracking: the team contract has name, capability, and availability only.
- Official event coverage in the demo viewport: the local database holds 789 provider-attributed events, but zero fall inside the Bengaluru viewport at the loaded zoom. The map honestly reports “0 official events in view” rather than inventing local events.
- Basemap: OpenStreetMap raster tiles require network access; if tiles fail, the map shows an explicit warning while incident coordinates remain accurate.
- No dispatch, SMS, notification delivery, external AI, or live provider connection is added.

## Tests and build results

Commands were run from the repository with the project virtual environment.

| Check | Command | Result |
| --- | --- | --- |
| Dashboard typecheck | `npm run typecheck` (apps/rescue-dashboard) | Pass, no errors |
| Dashboard unit tests | `npm test` (apps/rescue-dashboard) | 17 passed, 0 failed |
| Dashboard production build | `npm run build` | Pass (38 modules; JS 280.73 kB / 85.76 kB gzip; CSS 35.46 kB / 8.01 kB gzip) |
| Demo-session backend tests | `.venv/Scripts/python.exe -m pytest backend/tests/test_demo_session.py -q` | 11 passed |
| Verification/operations authorization tests | `.venv/Scripts/python.exe -m pytest backend/tests/test_verification_console.py backend/tests/test_operational_foundation.py -q` | 8 passed |
| Service responses | `curl` to health, main web, dashboard, public events | 200 / 200 / 200 / 200 |

Browser verification (local in-app browser):

- Auto demo session succeeded; `DEMO MODE` visible; role `Rescue Operator`; demo organization shown.
- Data boundary reported 4 demo fixtures and 0 operational records.
- KPIs loaded: Active Incidents 1, High-Risk Incidents 1, Available Rescue Teams 1, Assigned Rescue Tasks 1; hospitals and shelters `—` / `UNAVAILABLE`.
- Map rendered 4 incident markers with risk/verification state; layer panel listed 8 layers, with 6 unavailable and reasons.
- “Load official events in view” completed and reported 0 events in the Bengaluru viewport with no error.
- Intelligence sections rendered; unavailable facilities explicitly explained; team roster showed Delta-07, Echo-12, Foxtrot-03.
- Incident operations: 4 queue items; Riverside Ward 4 detail; active task `assigned` to Foxtrot-03; `Reassign` available for Delta-07; Echo-12 unavailable; Foxtrot-03 assigned and disabled; verifier actions correctly hidden for the operator; audit timeline rendered 3 events.
- KPI actions switched to operations or scrolled to the unavailable-data explanation as designed.
- Network log showed only expected 200 responses (demo-session, review-queue, rescue-teams, rescue-tasks, timeline, events). No console errors after reload; the only preserved warning was a dev-time HMR artifact from editing `KpiGrid`, and it did not recur.
- Layout at the available 544×633 viewport: single-column command/operations grids, no horizontal overflow. Pixel screenshots were unavailable because the in-app browser surface was hidden (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`); verification used DOM, computed layout, network, and console evidence instead.

Database safety: the active `resqnet-local.db` was only read during verification. Counts remained 4 incidents, 3 rescue teams, 1 rescue task, 3 users, 3 audit events, and 789 disaster events. No reset, delete, or migration was performed.

## Files changed

Backend:

- `backend/app/core/config.py`
- `backend/app/auth/service.py`
- `backend/app/api/routes/auth.py`
- `backend/tests/conftest.py`
- `backend/tests/test_demo_session.py` (new)
- `backend/.env.example`
- `docs/api-contracts.md`

Rescue Dashboard:

- `apps/rescue-dashboard/src/App.tsx`
- `apps/rescue-dashboard/src/api.ts` (new)
- `apps/rescue-dashboard/src/types.ts` (new)
- `apps/rescue-dashboard/src/format.ts` (new)
- `apps/rescue-dashboard/src/rescueState.ts`
- `apps/rescue-dashboard/src/rescueState.test.mjs`
- `apps/rescue-dashboard/src/styles.css`
- `apps/rescue-dashboard/src/components/Icon.tsx` (new)
- `apps/rescue-dashboard/src/components/KpiGrid.tsx` (new)
- `apps/rescue-dashboard/src/components/RescueMap.tsx` (new)
- `apps/rescue-dashboard/src/components/Intelligence.tsx` (new)
- `apps/rescue-dashboard/src/components/OperationsView.tsx` (new)
- `apps/rescue-dashboard/src/components/LoginScreen.tsx` (new)
- `apps/rescue-dashboard/index.html`

Not modified: main website source, citizen mobile app, database contents, shared runtime contracts beyond the documented demo-session route, deployment configuration.

## Run commands

- Backend (already running): uvicorn on `127.0.0.1:8000` with the existing local database.
- Dashboard: `npm run dev` in `apps/rescue-dashboard`, served at http://127.0.0.1:5174/.

## Next authorized step

None. This scoped upgrade is complete; Phase M3 was not started. Any future work to add hospital, shelter, safe-zone, routing, road-condition, or team-location features requires new backend contracts, verified data sources, and explicit authorization.
