# Phase M2 · Unified Citizen App · Stage 2 Report
## My Reports: authenticated own-history endpoint and Flutter integration

Date: 2026-11-03
Status: implementation complete; automated verification complete. **No APK was built and no device/emulator run was performed in this stage.**
Scope: Stage 2 only. Stage 3 was not started.

---

## 1. Summary

The Citizen "My Reports" screen previously showed only a session memory notice. It
now reads the authenticated citizen's own submitted reports from a new
server-side endpoint, `GET /api/v1/incidents/mine`, and renders real records with
loading, empty, error/retry, pull-to-refresh, load-more pagination, status and
verification labels, and a native detail view built from the returned record.

Ownership is established exclusively from the verified token's server-side user
record:

- `organization_id` and `reporter_user_id` both come from the authenticated
  `UserModel`, never from request input;
- incidents created through `POST /incidents` already store
  `reporter_user_id=actor.id` and `organization_id=actor.organization_id`;
- seeded or legacy rows with a NULL reporter are excluded, not attributed to
  anyone.

Because the reporter column and its population already existed, **no schema
change, no migration and no backfill were required**. Nothing was guessed or
invented for historical data.

Implemented:

- `GET /api/v1/incidents/mine` with citizen-token authorization, validated
  `limit`/`offset` pagination, deterministic newest-first ordering and an
  empty-page response;
- a dedicated ownership-isolation backend test module (7 tests);
- a rewritten Flutter `MyReportsScreen` wired to the existing `ApiClient` and
  `SessionManager`, plus a read-only own-report detail screen;
- 7 new Flutter widget tests, plus updates to existing fakes and one existing
  navigation assertion.

Not implemented (out of scope): GPS, camera, evidence upload, SOS, push
notifications, offline queue, globe changes, Main Website changes, APK builds.

---

## 2. Endpoint contract and authorization design

`GET /api/v1/incidents/mine`

| Aspect | Behavior |
| --- | --- |
| Authentication | `HTTPBearer` + signed token via `require_roles("citizen")`; missing/invalid/inactive → `401 unauthorized`; non-citizen roles → `403 forbidden` |
| Ownership source | `user.organization_id` and `user.id` from `get_current_user` only |
| Request identity params | Ignored. `user_id`, `reporter_user_id`, `organization_id` query parameters have no effect |
| Pagination | `limit` default 20, range 1–100; `offset` default 0, range 0–100000; out-of-range → `422 validation_error` |
| Ordering | `reported_at DESC, id DESC` — deterministic, stable across pages |
| Response | `data: list[IncidentResponse]`, `meta: PaginatedResponseMeta` with `request_id`, `limit`, `offset`, `count`, `total` |
| Empty result | `200` with `data: []`, `count: 0`, `total: 0` — not an error |
| Field exposure | Existing `IncidentResponse` projection (category, description, location label, coordinates, observed/reported timestamps, observed status, verification status, estimated risk, source, `is_demo`). Internal columns `reporter_user_id` and `organization_id` are not exposed |
| Route ordering | `/mine` is declared before `/{incident_id}` so the literal path is not captured as a UUID |

Implementation points:

- Route: [backend/app/api/routes/incidents.py:72](file:///E:/project/RESQNET-AI/backend/app/api/routes/incidents.py#L72)
- Envelope: [backend/app/incidents/schemas.py:142](file:///E:/project/RESQNET-AI/backend/app/incidents/schemas.py#L142)
- Query: [backend/app/incidents/repository.py:225](file:///E:/project/RESQNET-AI/backend/app/incidents/repository.py#L225)

The repository applies both tenant and reporter predicates in the filtered
select and in the `COUNT`, orders by `reported_at DESC, id DESC`, then applies
`limit`/`offset`. No ORM lazy-loading, no cross-tenant fallback, no
client-selectable owner.

---

## 3. How ownership is established

`SqlAlchemyIncidentRepository.create()` sets `reporter_user_id=actor.id` and
`organization_id=actor.organization_id` from the authenticated actor on every
`POST /incidents` submission. The column exists in the initial migration
(`backend/migrations/versions/20261027_0001_initial_schema.py:43`) as a nullable
FK, which is why no schema change was needed.

Consequences, stated explicitly:

- Every report submitted through the API since that column was populated is
  attributable to its submitter with certainty.
- Seeded demo fixtures and any legacy rows with a NULL reporter cannot be
  attributed. They are excluded from `/mine` and documented as a limitation
  rather than backfilled. No historical ownership was invented.

---

## 4. Files changed or created

Backend — modified:

- `backend/app/incidents/repository.py` — added `list_mine()` and the `func`
  import.
- `backend/app/incidents/schemas.py` — added `MyIncidentListEnvelope`, imports
  `PaginatedResponseMeta`.
- `backend/app/api/routes/incidents.py` — added the `/mine` route, `Query`
  import, `PaginatedResponseMeta`, `MyIncidentListEnvelope`.

Backend — new:

- `backend/tests/test_incidents_mine.py` — 7 ownership/authorization tests.

Flutter — new:

- `apps/citizen-mobile/lib/models/owned_incident.dart` — own-record model with
  display labels for category, verification, observation and risk.
- `apps/citizen-mobile/lib/features/incidents/my_report_detail_screen.dart` —
  native detail view of one own report.
- `apps/citizen-mobile/test/my_reports_test.dart` — 7 widget tests.

Flutter — modified:

- `apps/citizen-mobile/lib/services/incident_repository.dart` — added
  `OwnedIncidentPage`, `fetchMyIncidents(...)` on the interface, the HTTP
  implementation (`/incidents/mine?limit=&offset=`), and a Demo-mode
  implementation that reports history as unavailable.
- `apps/citizen-mobile/lib/features/incidents/my_reports_screen.dart` —
  rewritten as a stateful screen with loading/success/empty/error, retry,
  pull-to-refresh, load-more, session reference card and detail navigation.
- `apps/citizen-mobile/lib/app/app_shell.dart` — passes the incident repository
  and `_openOwnedReport` to `MyReportsScreen`.
- `apps/citizen-mobile/test/support/fakes.dart` — added owned-incident sample
  builders and paginated `fetchMyIncidents` support with call/token/limit/offset
  capture.
- `apps/citizen-mobile/test/app_shell_test.dart` — replaced one navigation
  assertion that expected the old "history not available" text and extended the
  My Reports flow test. No test was deleted or weakened.

Docs — modified:

- `docs/api-contracts.md` — endpoint table row, full `/incidents/mine` section,
  and a Phase 2 workflow rule covering ownership derivation and NULL-reporter
  exclusion.

Not changed: globe module, Main Website, rescue dashboard, shared contracts,
authentication architecture, seed data, existing APKs or artifacts.

---

## 5. Flutter UI behavior

Live mode:

- On open, the screen loads page 1 (limit 20) with the stored access token.
- Loading shows a keyed loading state (`myReportsLoading`).
- Success renders report cards (`myReportCard-<id>`) with category,
  verification badge, observed badge, risk badge, `DemoBadge` when applicable,
  location label and reported timestamp. Tapping a card opens
  `myReportDetailScreen`, built from the `/mine` payload (private description and
  supplied coordinates included, with an explicit in-app notice that this is not
  the public projection).
- Empty history shows `myReportsEmpty` ("No reports submitted yet") and states
  that records imported without a reporter are not part of the history.
- Load failure on first page shows `myReportsError` with a retry action; a
  load-more failure keeps the existing list and surfaces a SnackBar.
- `RefreshIndicator` and a refresh button key (`myReportsRefreshButton`) reload
  from offset 0.
- Pagination shows `myReportsLoadMore` ("Load more (X of Y)") while
  `offset + count < total`, and a footer "Showing X of Y reports."
- `401` from the endpoint calls the existing
  `SessionManager.handleUnauthorized()`, clears the session and returns the user
  to the login gate. No second authentication system was introduced.
- The pre-existing session reference card is retained with its exact wording
  ("No operational report has been submitted in this session. This is not a
  record of your full history.") and its link to the public status screen.

Demo mode:

- No account exists and no server history is fetched. The screen shows the exact
  notice: "Demo mode has no account and no server-side report history.
  Simulated submissions are never sent."

Nothing is persisted locally beyond the existing secure session; the list is
fetched per screen load and paged from the server, not accumulated as the only
copy in session memory.

---

## 6. Test results

Backend — new ownership suite (`backend/tests/test_incidents_mine.py`, 7 tests,
all passing). Isolated temporary SQLite database per test; the developer's local
database was not reset or overwritten.

1. User A sees only A's reports; user B sees only B's; paginated meta correct;
   full fields present; `reporter_user_id`/`organization_id` absent; seeded
   NULL-reporter incident absent.
2. Unauthenticated and invalid-token requests → `401 unauthorized`.
3. Forged `user_id` / `reporter_user_id` / `organization_id` query parameters do
   not change filtering.
4. Empty history → `200`, `[]`, `count 0`, `total 0`.
5. Pagination newest-first without duplicates; invalid `limit=0`, `limit=101`,
   `offset=-1` → `422 validation_error`.
6. Role/organization boundaries preserved: verifier and rescue-operator tokens
   → `403 forbidden`; a citizen of another organization sees only their own.
7. Review progress is reflected in `/mine` (verification status changes) without
   regressing submission data.

Scoped backend regression (incidents, authorization, public projection,
compatibility):

```
backend/tests/test_incidents_mine.py backend/tests/test_operational_foundation.py
backend/tests/test_api.py backend/tests/test_verification_console.py
backend/tests/test_public_projection.py backend/tests/test_incident_compat_phase1a.py
→ 40 passed
```

Full backend suite:

```
445 passed, 3 skipped, 2 failed
```

The two failures are in `backend/tests/test_satellite_mpc_stac.py`
(`test_mpc_search_rejects_unsupported_collections_and_invalid_inputs`,
`test_mpc_missing_timing_or_platform_yields_an_incomplete_identity`). They belong
to the in-progress MPC STAC work (tasks #224–#227) and are unrelated to this
stage; no incident, auth or My Reports code is involved.

Migration consistency: `alembic heads` → single head `20261101_0006`. No new
migration file was created.

Flutter:

```
flutter analyze  → No issues found
flutter test     → 133 passed (all)
```

New Flutter tests (`apps/citizen-mobile/test/my_reports_test.dart`, 7 tests):

1. loading state, access token forwarded, page parameters;
2. success list with badges and detail navigation;
3. empty state;
4. API failure with retry (repository called twice);
5. unauthorized/session-expired clears the session and returns to login;
6. pagination of 25 items (20 then 5, offset 20, footer "Showing 25 of 25
   reports.");
7. refresh resets to offset 0 and shows the new item.

Existing Flutter tests were preserved; the single changed assertion reflects the
screen's new behavior (real empty state instead of the retired placeholder).

Not verified in this stage: device or emulator rendering, real network behavior
on Android, APK build/signing. No claim of device verification is made.

---

## 7. Database and schema impact

- No schema change.
- No migration added or applied.
- No backfill and no ownership reconstruction.
- No existing table, row or local database was reset or overwritten by tests;
  backend tests use isolated temporary databases.

Rollback: removing the route, envelope, repository method and Flutter wiring is
sufficient; the database is unaffected.

---

## 8. Known limitations

- Incidents with a NULL `reporter_user_id` (seeded demo fixtures, legacy rows)
  never appear in My Reports. This is intentional and documented; attributing
  them would require inventing ownership.
- The endpoint returns the operational projection (including description and
  supplied coordinates) because it is the submitter's own record. It is not a
  public projection and the Flutter detail screen states this.
- There is no server-side full-text search, filtering or sorting control; order
  is fixed newest-first.
- Load-more is offset-based; concurrent insertions between page fetches can shift
  items. Ordering is deterministic within a page, and duplicates are not
  currently de-duplicated client-side.
- Demo mode has no report history by design.
- No APK was built and no device/emulator test was performed in this stage.

## 9. Items requiring approval

None. No schema change, destructive migration, new provider, credential or
production workflow was needed or introduced.

---

## 10. Next authorized step

Stage 3, when explicitly authorized. Stage 2 stops here.
