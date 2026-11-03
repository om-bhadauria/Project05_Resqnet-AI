# Rescue Dashboard — Direct Demo Access and Complete Official Disaster Feed

**Date:** 2026-11-02
**Scope:** `apps/rescue-dashboard` plus local verification. No backend, Main Website, Citizen Flutter App, database migration, or dependency change.
**Dashboard URL:** `http://127.0.0.1:5174/`
**Evidence capture:** approximately 18:10–18:14 UTC on 2026-11-02.

## 1. Outcome

The Rescue Command Center now opens directly in the existing local demo configuration without a visible email/password form, and it displays every event currently returned by the existing event API across GDACS, NASA EONET, and USGS.

- The demo login form and retry-login panel are gone from the local demo path.
- The client calls the existing demo-session endpoint and keeps the normal server-issued scoped bearer token.
- All **789** events were loaded from the bounded `/events` pages, including **446 USGS**, **201 NASA EONET**, and **142 GDACS** events.
- The map, feed filters, marker clustering, and event detail panel work against those records.
- Official provider events remain separate from RESQNET operational incidents. No event was verified, converted, or assigned.
- Existing rescue operations, authorization, and audit behavior is unchanged.

## 2. Exact API usage

All requests go to the existing local FastAPI base URL `http://localhost:8000/api/v1`.

| Purpose | Endpoint | Auth | Notes |
| --- | --- | --- | --- |
| Automatic local demo session | `POST /auth/demo-session` | Loopback/demo gating | Returns the same scoped operator token shape as password login; the token is never logged or printed by the client |
| Manual sign-in (non-demo builds only) | `POST /auth/login` | Email/password | Only shown when `VITE_DISABLE_DEMO_AUTOLOGIN=true` |
| Official events | `GET /events?limit=200&offset=N` | Public read | Existing contract: `limit` 1–200, `offset` ≤ 100000; client pages until 789 are loaded |
| Provider health | `GET /sources?limit=20` | Public read | Three registered providers with freshness and last ingestion counters |
| Ingestion refresh status | `GET /ingestion/refresh/status` | Public read | Read-only status; the dashboard never starts ingestion |
| Operational incidents | `GET /incidents/review-queue` | Bearer, organization-scoped | Unchanged |
| Incident timeline | `GET /incidents/{id}/timeline` | Bearer, organization-scoped | Unchanged |
| Rescue teams / tasks | `GET /rescue-teams`, `GET /rescue-tasks` | Bearer, organization-scoped | Unchanged |

The browser refresh action re-reads the same GET endpoints. A captured refresh request sequence contained only:

```
GET /api/v1/events?limit=200&offset=0
GET /api/v1/sources?limit=20
GET /api/v1/ingestion/refresh/status
GET /api/v1/events?limit=200&offset=200
GET /api/v1/events?limit=200&offset=400
GET /api/v1/events?limit=200&offset=600
```

No refresh job, ingestion POST, incident mutation, verification, or assignment request is issued by the dashboard refresh.

### 2.1 Automatic demo-session gating

The backend route fails closed unless all of the following are true:

- `RESQNET_DEMO_AUTO_LOGIN` is enabled;
- `RESQNET_SEED_DEMO_DATA` is enabled;
- `environment` is `development` or `test`;
- the client host is loopback (`127.0.0.1`, `::1`, `localhost`, or the test client).

The route returns the seeded demo operator's normal token and role scope. It is not an authorization bypass: downstream routes still enforce role and organization authorization and audit logging. If the endpoint fails, the dashboard shows a clear boot error and a retry action; it never falls back to an unauthenticated command center. Manual authentication remains available for non-demo configurations through `VITE_DISABLE_DEMO_AUTOLOGIN=true`.

## 3. Provider event counts

Direct API aggregation after loading all four pages:

| Measure | Value |
| --- | --- |
| Server-reported total | 789 |
| Loaded by dashboard | 789 |
| USGS | 446 |
| NASA EONET | 201 |
| GDACS | 142 |
| Events with stored coordinates | 789 |
| Events missing coordinates | 0 |
| Verification status | 789 `unverified`, 0 of any other status |
| Duplicate status | 749 `none`, 40 `suspected` |
| Freshness (18:13 UTC capture) | 190 `current`, 599 `stale`, 0 unknown |
| Event time range | 2026-08-05T10:05Z → 2026-11-02T17:20Z |

Hazard distribution:

| Hazard | Count |
| --- | --- |
| Earthquake | 483 |
| Wildfire | 299 |
| Severe storm | 4 |
| Cyclone | 2 |
| Other | 1 |

Provider health from `/sources` at the same capture: all three providers enabled and `current`; last successful ingestion between 17:24:22Z and 17:24:38Z; received 102 GDACS / 200 EONET / 250 USGS records; rejected 0; no reported error category. `/ingestion/refresh/status` reported the latest job as `succeeded` with 102/200/250 accepted.

Freshness and counts are time-dependent: an earlier capture during the same session showed 191 current / 598 stale. The UI always displays the values returned by the current response.

## 4. Filter behavior

Filters are applied client-side to the fully loaded event set because the existing `/events` contract exposes only `hazard`, `bbox`, `occurred_from`/`occurred_to`, and `verification_status`; it has no provider, severity, or free-text parameters. No duplicate ingestion or new backend endpoint was introduced.

| Filter | Behavior |
| --- | --- |
| Provider | Matches any source record on the event, not only the primary source. Quick chips and the select show counts from loaded data. |
| Category | Exact hazard value (`earthquake`, `wildfire`, `severe_storm`, `cyclone`, `other`, …). |
| Severity | Derived display band: critical / high / moderate / low / not available. Missing provider severity is never guessed. |
| Date range | UTC inclusive day range (`from` starts 00:00:00.000Z, `to` ends 23:59:59.999Z) using the best available event timestamp: `occurrence_at` → `first_detected_at` → `created_at` → `updated_at`. Events with no valid timestamp are excluded only while a date filter is active. |
| Search | Case-insensitive AND match over all whitespace-separated tokens. Searches title, description, hazard, location label, provider name/id, original event ID, attribution, provider status/severity, and provider attributes such as place, country, ISO3, alert level, category title, and primary source ID. |
| Clear filters | Resets provider, category, severity, dates, and search to the unfiltered set. |

### 4.1 Severity derivation

| Provider | Rule disclosed in the UI |
| --- | --- |
| USGS | From stored magnitude: ≥7 critical, ≥6 high, ≥4.5 moderate, otherwise low; missing magnitude is “not available”. |
| GDACS | Red critical, Orange high, Green moderate; unknown labels remain unknown. |
| NASA EONET | Wind units: kts ≥96/64/34 or km/h ≥178/119/63 or m/s ≥50/33/18 map to critical/high/moderate. Other units such as acres stay “not available” rather than being forced into a band. |
| Other | Provider severity label is mapped only when it matches a disclosed generic vocabulary; otherwise “not available”. |

Severity is a deterministic display and triage aid derived from provider scales. It is not a validated risk model, a safety statement, or a RESQNET verification decision.

### 4.2 Browser-verified filter results

| Action | Result |
| --- | --- |
| Initial load | 789 of 789 events; 789 map events; 19 clusters + 8 single markers + 4 incident markers |
| GDACS provider chip | 142 of 789; 9 clusters + 11 single markers = 20 map markers/clusters |
| Category = Wildfire | 299 of 789 |
| Category = Earthquake, 2026-11-01 → 2026-11-02 UTC | 432 of 789 |
| Search = `Greece` | 4 of 789; the first card was `M 5.3 - 81 km SSE of Palekastro, Greece` |
| Wildfire + Critical | 0 of 789, shown as an explicit empty state (GDACS Green is moderate, not critical) |
| Clear filters | 789 of 789; clear button disabled again |

## 5. Map and event detail behavior

- The map fits all loaded official events on first arrival; the verified initial view was `-4.6985, 0.0076 · z2` with 19 clusters and 8 single event markers.
- Markers use stored WGS84 coordinates only. Dense cells cluster by a 58 px screen grid at the current zoom.
- A single marker click opened the details panel with the selected event’s title, derived severity, hazard, freshness, provider, original event ID, coordinates, timestamps, severity basis, attribution, license, and provider attributes. The verified example was `M 4.3 - 37 km SSE of Farkhār, Afghanistan`, one USGS source record, marked unverified and stale.
- A cluster click opened the cluster card. The verified 36-event cluster listed its top 10 prioritized events and offered “Zoom into this area”; the remainder stay accessible by zooming.
- Organization incidents use a separate incident layer and marker style. The initial load showed 4 demo incident markers alongside 789 official events.
- The selected-event panel explicitly states that the source event is not a RESQNET operational incident and creates no verification, task, or dispatch.
- Missing coordinates, missing severity, missing timestamps, stale freshness, and duplicate status are labeled rather than filled.

## 6. Dashboard experience order

The command-center view now renders in this order:

1. Global disaster map with official event and incident layers.
2. Official event intelligence panel: loaded/current/stale/provider counts, high-priority official events, provider health, refresh/freshness status.
3. Dedicated global official event feed with provider chips, filters, cards, and load-more.
4. Operational incident summary: KPI grid, rescue intelligence, and incident operations access.

The existing command-center modules, incident review, team assignment, task management, and audit timeline are preserved.

## 7. Separation guarantees

- An official event is presented as a provider-reported observation or alert. All 789 loaded records remained `unverified`.
- No dashboard path verifies an official event, creates a rescue task from it, assigns a team to it, or converts it into an incident.
- The 4 seeded operational incidents remain demo fixtures with their existing verification state; no fixture or database row was deleted or migrated.
- Backend authorization and audit requirements for verification and rescue coordination are unchanged.
- The dashboard refresh only re-reads GET endpoints; it does not start provider ingestion.

## 8. Validation results

### 8.1 Automated checks

| Check | Result |
| --- | --- |
| `npm test` in `apps/rescue-dashboard` | **29 passed, 0 failed** (12 new event-feed tests + 17 existing dashboard tests) |
| `npx tsc --noEmit` | Pass, no diagnostics |
| `npm run build` | Pass; 43 modules transformed; CSS 52.70 kB, JS 315.07 kB |
| Focused backend pytest (`test_demo_session.py`, `test_verification_console.py`, `test_api.py`, `test_operational_foundation.py`) | **35 passed** in 17.83 s |

### 8.2 Browser checks

Performed in the in-app browser at `http://127.0.0.1:5174/`:

- Fresh navigation produced the command center directly, with a DEMO MODE badge, the seeded rescue-operator role, and **zero** password or email inputs.
- 789 official events and all 3 providers appeared; the feed loaded 40 cards initially, and “Load 40 more” advanced the list to 80 with the expected remaining count.
- Provider, category, severity, date, and search filters produced the counts in section 4.2.
- Map markers and clusters were present and stable after filters; marker and cluster selection worked.
- Event detail and cluster detail panels opened and closed correctly.
- Refresh showed a loading label and re-read all event pages, provider health, and refresh status using GET only.
- A simulated page-local event-feed failure showed a clear inline error while retaining 40 previously loaded cards, the 789-event summary, and an “Official event layer unavailable” map status. Restoring the feed and retrying cleared the error and returned 789 events / 27 markers-clusters.
- Signing out returned to the demo boot error state (“Demo session unavailable”) with no credential fields and an explicit statement that authorization is not bypassed. Retry restored the command center.
- At a 544×633 hidden-browser viewport, the layout produced no horizontal overflow (scroll width 529 = client width 529); the official grid and feed collapsed to one column as designed.

Screenshot capture was unavailable because the in-app browser reported no visible viewport (`NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`). Visual verification therefore used DOM structure, computed styles, element geometry, and text/state assertions rather than pixels.

### 8.3 Services left running

| Service | URL | Status |
| --- | --- | --- |
| FastAPI backend | `http://localhost:8000` | HTTP 200 on `/api/v1/health` |
| Main Website | `http://127.0.0.1:5173` | HTTP 200 |
| Rescue Dashboard | `http://127.0.0.1:5174` | HTTP 200 |

## 9. Changed files

All changes are confined to the Rescue Dashboard and this report.

| File | Change |
| --- | --- |
| `apps/rescue-dashboard/src/App.tsx` | Demo boot gate, full event/source/refresh loading, client filters, map-first layout, event selection, operational summary placement |
| `apps/rescue-dashboard/src/api.ts` | Bounded all-event paging, source health, refresh-status calls; removed unused local event request path |
| `apps/rescue-dashboard/src/types.ts` | Event source/duplicate and provider/refresh status types |
| `apps/rescue-dashboard/src/disasterEvents.ts` | **New.** Severity mapping, filtering, provider/freshness summaries, triage ordering, clustering |
| `apps/rescue-dashboard/src/disasterEvents.test.mjs` | **New.** 12 pure-helper tests |
| `apps/rescue-dashboard/src/rescueState.ts` | Updated event layer note; no behavioral incident change |
| `apps/rescue-dashboard/src/styles.css` | Styles for demo boot, official panel/detail, feed filters/cards/chips, map clusters/markers, operational access, responsive layout |
| `apps/rescue-dashboard/src/components/DemoBootScreen.tsx` | **New.** Automatic demo-session checking and error/retry state without credential fields |
| `apps/rescue-dashboard/src/components/LoginScreen.tsx` | Manual-auth-only sign-in form, without demo strip or demo retry |
| `apps/rescue-dashboard/src/components/GlobalEventFeed.tsx` | **New.** Dedicated official event feed with filters, cards, load-more |
| `apps/rescue-dashboard/src/components/OfficialEventPanel.tsx` | **New.** High-priority triage, provider health, refresh/freshness, separation note |
| `apps/rescue-dashboard/src/components/OfficialEventDetail.tsx` | **New.** Selected event detail, source records, attribution, missing-field labels |
| `apps/rescue-dashboard/src/components/RescueMap.tsx` | Global event plotting, severity markers, clustering, cluster card, fit controls, resize fallback |
| `apps/rescue-dashboard/package.json` | Dashboard test script now includes event-feed tests |
| `apps/rescue-dashboard/tsconfig.json` | `allowImportingTsExtensions` for Node 24 type-stripped tests |
| `docs/rescue-dashboard-global-disaster-feed-report.md` | **New.** This report |

No backend application code, Main Website source, Citizen Flutter App source, shared contract, database migration, or dependency lockfile was modified. No package was installed.

## 10. Limitations and risks

1. **The `/events` API has no provider, severity, or search parameters.** Provider/severity/search filters operate on the fully loaded set. This is complete today (789 events) but client-side and not server-paginated per filter.
2. **Bounded retrieval.** Loading is capped at 25 pages × 200 = 5,000 events. Above that, the UI warns that the feed is truncated and filters remain client-side. Today’s 789 events are well below the cap.
3. **Most loaded events are stale by the server’s freshness rule** (599 of 789 at capture). Stale events remain visible and labeled; freshness changes over time.
4. **All official events are unverified provider records.** Severity bands are disclosed derivations, not a validated risk assessment. Missing EONET units and missing provider fields stay “not available”.
5. **40 events have a suspected duplicate status.** They remain listed with a duplicate chip and lower triage priority; no records were merged or deleted.
6. **Map basemap tiles depend on OpenStreetMap network access.** If tiles fail, the dashboard warns that the basemap is unavailable while stored marker coordinates remain authoritative.
7. **Hidden-browser visual limits.** Screenshots and real pointer clicks were unavailable in the current in-app browser. Verification used programmatic DOM activation, network inspection, computed styles, and geometry. A visible-browser visual pass remains recommended before a live demo.
8. **Local demo convenience is environment-gated.** Automatic demo access is not a production authentication mode and is rejected by the backend outside development/test, with demo seeding disabled, or from a non-loopback client.

## 11. Recommended next step

Perform a brief visible-browser visual pass at the actual demo resolution (map, feed cards, detail panel, cluster card) and, if desired, add a future authorized backend filter contract for provider/severity/search rather than extending client-side filtering. No further change was made because the task scope did not authorize backend contract changes.
