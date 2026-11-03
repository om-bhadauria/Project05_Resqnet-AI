# Incident Management — Public View Without Login Wall Report

Date: 2026-11-03
Scope: `apps/main-web` — Incident Management page (`/#/incidents`)
Backend: existing FastAPI service at `http://127.0.0.1:8000/api/v1` (unmodified)

This report records only what was changed, run, or observed. Items verified only by automated
tests or source inspection are marked as such. No backend, database, or contract change was made.

---

## 1. Summary

| Area | State |
| --- | --- |
| Login wall | Removed from the default Incident Management view |
| Default view | Public incident feed loads immediately, no token required |
| Data source | Existing public projection `GET /api/v1/incidents` (privacy-reduced) |
| Records shown | Real backend records; each record's demo/operational classification is displayed |
| Fields shown | ID, summary, location label, published approximate coordinates, precision, category, verification, observed status, estimated risk, reported/observed time, record type |
| Search and filters | Client-side over the loaded public snapshot (verification, observed status, severity, record type) |
| States | Loading, error, empty feed, no-match, and detail selection states |
| Design | Reuses the existing dark RESQNET-AI design tokens and layout |
| Responsive | Verified at a 476 px viewport; single-column metrics, stacked filter controls, readable detail |
| Operator access | Still available behind an explicit "Operator console" tab; sign-in unchanged |
| Backend authorization | Unchanged — privileged routes still reject unauthenticated requests |
| Frontend tests | 253 passed (`npm test`) |
| Build | `npm run typecheck` clean; production build succeeded (pre-existing chunk-size warning only) |
| Backend checks | 11 focused public-projection and verification-console tests passed |

---

## 2. What changed

| File | Change |
| --- | --- |
| [apps/main-web/src/pages/IncidentsPage.tsx:78](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L78) | Adds a `public` / `operator` view state; `public` is the default |
| [apps/main-web/src/pages/IncidentsPage.tsx:136](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L136) | Loads `GET /incidents` with no token, with abort handling and explicit error state |
| [apps/main-web/src/pages/IncidentsPage.tsx:413](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L413) | Adds the accessible `Public incidents` / `Operator console` tab switch |
| [apps/main-web/src/pages/IncidentsPage.tsx:586](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L586) | Renders the privacy-projection note and client-side filter bar |
| [apps/main-web/src/pages/IncidentsPage.tsx:636](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L636) | Adds the no-match empty state; the loaded-feed empty and error states reuse `StatePanel` |
| [apps/main-web/src/pages/IncidentsPage.tsx:858](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/IncidentsPage.tsx#L858) | Operator sign-in is reached only by selecting the operator tab; copy explains public access remains available |
| [apps/main-web/src/lib/publicIncidents.ts:40](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/publicIncidents.ts#L40) | New pure module: public record types, filters, labels, tones, precision formatting, summaries |
| [apps/main-web/src/lib/publicIncidents.test.mjs](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/publicIncidents.test.mjs) | 7 unit tests for filters, summaries, labels, and precision handling |
| [apps/main-web/src/test/entry.ts:33](file:///E:/project/RESQNET-AI/apps/main-web/src/test/entry.ts#L33) | Exposes the new module to the Node test harness |
| [apps/main-web/package.json:10](file:///E:/project/RESQNET-AI/apps/main-web/package.json#L10) | Registers the new test file in the test script |
| [apps/main-web/src/styles/shell.css:5068](file:///E:/project/RESQNET-AI/apps/main-web/src/styles/shell.css#L5068) | Tab-switch styles using existing design tokens, plus mobile rules at [shell.css:5383](file:///E:/project/RESQNET-AI/apps/main-web/src/styles/shell.css#L5383) |

No backend file, migration, contract, Rescue Dashboard file, or database record was modified.

---

## 3. Public data source and field mapping

The page uses the pre-existing unauthenticated route
[backend/app/api/routes/incidents.py:44](file:///E:/project/RESQNET-AI/backend/app/api/routes/incidents.py#L44),
which returns the privacy-reduced `PublicIncidentResponse` projection.

A direct unauthenticated read during verification returned HTTP 200 with four records. The
response keys were exactly:

```text
category, data_classification, estimated_risk, id, is_demo, location,
observed_at, observed_status, reported_at, summary, verification_status
```

and `location` contained only `label, latitude, longitude, precision, precision_meters`.

| API field | UI presentation |
| --- | --- |
| `id` | Incident ID (full value in detail, short form in the list) |
| `summary` | Record title and detail summary |
| `location.label` | Location |
| `location.latitude` / `longitude` | Published coordinates, or "Not published" when null |
| `location.precision` / `precision_meters` | Location precision (e.g. "Approximate area · ±110 m") |
| `category` | Category label |
| `verification_status` | Verification badge, filter, and detail field |
| `observed_status` | Observed-status label, filter, and detail field |
| `estimated_risk` | Estimated-risk label, filter, and detail field |
| `reported_at` / `observed_at` | Reported / observed timestamps in UTC |
| `is_demo` / `data_classification` | "Demo fixture" or "Operational record" labels |

Fields that are not part of the public projection — description, source, reporter identity,
organization, evidence — are neither requested nor rendered. The page states this limitation in
the UI instead of inventing values.

Records in this environment were the four seeded demo fixtures (`is_demo: true`); the UI labels
them "Demo fixture" rather than presenting them as operational reports.

---

## 4. Page behaviour

### 4.1 Default public view

Opening `/#/incidents` without a token shows:

- Page title "Incident management" and a lede explaining that the public feed needs no account
  while verification and organization-scoped review remain restricted.
- Summary metrics: Loaded records, Visible after filters, Active, Awaiting review, Demo fixtures.
- Filter bar: search, verification, observed status, severity, record type, Apply search,
  Clear filters, Reload feed.
- Public feed list and a selected-record detail panel.

The filter bar states that search and filters apply to the loaded public snapshot, because the
public endpoint supports only bbox filtering.

### 4.2 Search and filters

Browser checks on the seeded feed:

| Action | Observed result |
| --- | --- |
| Apply search `urban` | Visible count 2 of 4; list shows only the two waterlogging records |
| Observed status = `Resolved`, search still `urban` | Visible count 0; "No incidents match" state with Clear filters action |
| Clear filters (in empty state) | Restored 4 of 4 records and the default selection |
| Reload feed | Re-fetched the public endpoint; detail selection preserved when still present |

Verification filtering offers Unverified, Under review, Corroborated, and Verified. Rejected
records are excluded by the backend projection and therefore are not offered as a public filter.

### 4.3 Loading, empty, error, and detail states

- Initial load uses the existing `StatePanel` loading treatment; `showcase` builds keep the
  public view idle and do not call the backend.
- A failed request sets an explicit error panel with a Reload action; the page never falls back
  to fabricated records.
- An empty feed and a no-match filter result are separate states with different copy.
- The detail panel shows the full ID, summary, category, verification, observed status,
  estimated risk, record type, reported and observed times, location, published coordinates,
  and location precision.
- A safety note in the detail panel states that an empty filtered list is not a safety signal
  and that estimated risk is a separate rule-based indicator.

### 4.4 Visual design and responsiveness

The page uses the existing shell, panels, buttons, badges, and colour tokens; no new palette was
introduced. At a 476 px viewport the tab switch spans the width, the five metrics collapse into a
two-column grid, filter controls stack vertically, and the detail fields remain legible. This
task's visual check was at the narrow viewport; the wider layout reuses the existing console grid
styles and was not separately re-measured.

---

## 5. Operator access preserved

> **Superseded on 2026-11-03.** The operator console tab and its sign-in form were removed from
> this public page. Operator verification and rescue coordination now live only in the
> rescue dashboard. The backend authorization described below is unchanged. See
> `docs/planned-modules-complete-implementation-audit.md`, Section 6.

- The default view is public. The operator console was originally an explicit second tab; visitors
  were never redirected to a login form to read public incident information.
- The operator sign-in panel retained the email/password form and the in-memory session handling.
  Only surrounding copy and a "Back to public incidents" action were added.
- The authenticated operator console code (queue, verification actions, timeline, rescue task
  creation) was otherwise unchanged.
- Protected backend routes are untouched: organization scoping, role checks, and audit context
  are still enforced by the server.
- The authenticated operator UI itself was not re-exercised with credentials in this task;
  privileged-route rejection was verified unauthenticated (Section 6).

---

## 6. Security verification

### 6.1 No private data rendered

- The public response key set (Section 3) contains no description, source, reporter identity,
  organization, or evidence fields.
- A DOM text scan for `organization_id`, `reported_by`, `user_id`, `citizen_report`, email-like
  strings, and phone-like strings found no matches. The only occurrence of "evidence" was the
  explanatory note saying evidence is not part of the public API.
- The UI does not display fields the API does not provide.

### 6.2 No token sent for the public read

A fetch wrapper installed in the page captured the app's own reload request:

```json
[{ "url": "http://localhost:8000/api/v1/incidents", "hasAuth": false }]
```

The public view reloads exactly this endpoint and sends no `Authorization` header.

### 6.3 Privileged routes still rejected without a token

Direct unauthenticated requests against the running backend:

| Request | Status |
| --- | --- |
| `GET /api/v1/incidents` | 200 |
| `GET /api/v1/incidents/{id}` | 200 |
| `GET /api/v1/incidents/review-queue` | 401 |
| `GET /api/v1/incidents/{id}/timeline` | 401 |
| `GET /api/v1/incidents/mine` | 401 |
| `GET /api/v1/incidents/{id}/evidence` | 401 |
| `GET /api/v1/incidents/{id}/audit` | 401 |
| `POST /api/v1/incidents/{id}/verification` | 401 |
| `PATCH /api/v1/incidents/{id}/observed-status` | 401 |

No backend authentication was disabled or relaxed, and no protected route was exposed to avoid
the login screen.

---

## 7. Verification runs

| Check | Command | Result |
| --- | --- | --- |
| Frontend tests | `npm test` in `apps/main-web` | 253 passed, 0 failed (includes 7 new public-view tests) |
| Type check | `npm run typecheck` | Clean |
| Production build | `npm run build` | Succeeded; only the existing chunk-size warning |
| Backend focused tests | `.venv/Scripts/python.exe -m pytest backend/tests/test_public_projection.py backend/tests/test_verification_console.py -q` | 11 passed |
| Browser | In-app browser at `http://127.0.0.1:5173/#/incidents` | Login wall absent; public feed loaded; search, filter, empty state, detail, tab switch, and 476 px layout checked |

---

## 8. Limitations and things not claimed

- The public endpoint returns the full public list without pagination metadata and supports only
  bbox filtering. Search and filters are therefore client-side over the loaded snapshot. If
  public incident volume grows, server-side filtering and pagination will be needed.
- Only the fields in the public projection are displayed. The page cannot show description,
  source, reporter, organization, or evidence because the API intentionally does not expose them.
- Published coordinates are privacy-reduced and may be null; the UI shows "Not published" and a
  precision label rather than implying exact location.
- The current environment contained four demo fixtures and no operational public incidents, so
  operational-record rendering was exercised only by unit tests, not with live operational data.
- Responsive behaviour was checked at one narrow viewport (476 px) plus the CSS breakpoints; no
  physical mobile device was used for this task.
- Authenticated operator workflows were not re-run after sign-in in this task; only the
  unauthenticated rejection of privileged routes was verified.
- No claim is made that this makes RESQNET-AI production-ready; the public projection is a
  deliberate privacy reduction, not anonymization.

---

## 9. Next authorized step

If desired, add server-side filtering/pagination to the public incident endpoint (contract and
tests first) so the queue stays usable as public incident volume grows. Any change to public
fields must remain within the existing privacy-reduction policy.
