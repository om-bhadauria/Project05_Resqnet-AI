# Phase 1C — Website Foundation and Global Disaster Intelligence Dashboard

Date: 2026-10-30
Status: Phase 1C complete; Phase 1D not started.
Application: `apps/main-web` (React 19 + TypeScript + Vite).
Backend: unchanged Phase 1A/1B FastAPI service, consumed read-only.

## 1. Scope and outcome

Phase 1C replaces the former demo-oriented main website with a premium, dark,
command-centre shell for global disaster intelligence. The homepage now leads
with what is happening, where, how recent it is, which official provider
reported it, and how fresh that report is. Citizen reporting is no longer the
primary website story.

Delivered:

- A complete design foundation (tokens, typography, spacing, borders, shadows,
  radii, layout, navigation, status, hazard, motion, and breakpoint tokens).
- A fixed vertical sidebar with 20 modules in the required groups, a collapsible
  desktop rail, and a mobile drawer.
- A shared application header with identity, functional snapshot search,
  freshness summary, connectivity state, and a refresh action.
- Four implemented pages: Overview, Global Disaster Map, Active Disasters, and
  Data Sources.
- A global map built on the existing Leaflet stack, plotting only provider
  coordinates, with hazard styling, selection, detail revalidation, viewport
  bounding-box queries, and honest loading/error/empty states.
- An offline Showcase Mode that loads no data and makes no backend requests.
- Responsive layouts for desktop, laptop, tablet, and mobile, with keyboard
  navigation, focus management, and reduced-motion support.
- Deterministic frontend tests, typechecking, production builds, a showcase
  build, and browser verification against an isolated database populated by the
  real Phase 1B ingestion pipeline.

Not delivered (and not claimed): region selection, the 16 disabled modules,
AI/predictive risk, satellite processing, routing, hospital/shelter integration,
push/SMS/dispatch, production authentication/deployment, and any new ingestion.

## 2. Guardrails observed

- No `git clean`, `git reset --hard`, staging, committing, or pushing.
- No untracked file deletion; no existing audit document overwritten.
- No APK was deleted or modified.
- No `.env` file modified; no secrets printed or committed.
- Smart App Control was not disabled.
- No unrelated process was stopped. The isolated backend and two preview servers
  started for this verification were the only processes terminated.
- Operational databases (`resqnet-local.db`, `test.db`, `backend/test.db`,
  `.migration-check*.db`) were not migrated, seeded, or modified.
- No backend architecture change; no new provider integration; no browser call
  to GDACS, NASA EONET, or USGS.
- The rescue dashboard source was not modified.

## 3. Design system

Tokens live in `apps/main-web/src/styles/tokens.css`; layout and component
styles live in `apps/main-web/src/styles/shell.css`.

Palette:

- Charcoal/navy surfaces (`#080c12` app, `#0c121b` raised, `#0f1620` panels).
- Cold cyan accent (`#68c4e2`, strong `#8ad6ee`, soft/lines at low alpha).
- Desaturated semantic statuses: good `#5fb99c`, warn `#d3a04a`, bad `#cf7373`,
  neutral `#8f9eb0`.
- Fourteen hazard colours for earthquake, flood, urban flood, cyclone, tropical
  storm, wildfire, severe storm, extreme weather, tsunami, landslide, volcanic
  activity, drought, heatwave, and other.
- Text ramp from `#e4ebf3` to `#5f6e80`; inverse text for accent chips.

Typography and density:

- Inter/system sans stack; monospace for timestamps and versions.
- Eight-step text scale (0.66rem to 1.85rem), three line heights, wide tracking
  for uppercase micro-labels.
- Spacing scale 4–56px, radii 3–9px plus pill, one-pixel borders, layered
  shadows reserved for panels, overlays, and toasts.
- Layout tokens: 264px sidebar, 76px collapsed rail, 68px header, 1560px content
  maximum, 28px/16px gutters, 38px nav items.

Motion:

- 120ms/180ms/320ms durations with a single custom ease.
- `@media (prefers-reduced-motion: reduce)` disables animation, transitions, and
  smooth scrolling.

Breakpoints (literal values in media queries):

| Token | Value | Purpose |
| --- | --- | --- |
| `--rq-bp-wide` | 1280px | Compact multi-column overview |
| `--rq-bp-desktop` | 1100px | Stacked map/detail layouts |
| `--rq-bp-laptop` | 1024px | Reduced gutters |
| `--rq-bp-drawer` | 960px | Sidebar becomes a drawer |
| `--rq-bp-tablet` | 860px | Single-column content |
| `--rq-bp-mobile` | 640px | Compact header and filter panel |
| `--rq-bp-narrow` | 420px | Small-phone spacing |

## 4. Application architecture

- `RootApp.tsx` owns the hash route, drawer state, notices, and page selection.
- `components/AppShell.tsx` composes skip link, sidebar, header, main content,
  footer, scrim, and toast region.
- `lib/nav.ts` is the single ordered navigation model. It drives labels, icons,
  grouping, enabled state, active state, page titles, and the unavailable
  notice. The sidebar cannot drift from the route table.
- `lib/router.ts` parses and serializes hash URLs (`#/overview`, `#/map`,
  `#/events?q=…`, `#/sources`) so static hosting needs no rewrite rule.
- `data/AppDataContext.tsx` performs one coordinated load: health, hazard
  taxonomy, source registry, and a bounded event snapshot. Refresh aborts the
  previous controller, so stale responses cannot overwrite newer state.
- `data/useEventDetail.ts` renders the list payload immediately and revalidates
  `GET /events/{id}`; a failed revalidation keeps the record visible and says so.
- `lib/api.ts` owns base URL resolution, query serialization, timeouts, retries,
  error classification, envelope validation, in-flight de-duplication, and
  cancellation. Components do not build URLs or call `fetch`.
- `lib/viewModel.ts` contains pure filtering, sorting, pagination, freshness,
  hazard-count, source-summary, marker, and selection helpers.
- `lib/mapBounds.ts` is a pure bbox serializer with fixed precision and WGS84
  clamping, testable without a DOM.

The old incident-console source (`App.tsx`, `incidentState.ts`, `PointRiskCard.tsx`,
and related tests) remains in the repository and test suite, but it is no longer
routed in the website shell. This preserves prior work without presenting it as
a Phase 1C feature.

## 5. Navigation and routing

The sidebar implements the required groups and order:

- Overview: Overview.
- Monitoring & Intelligence: Global Disaster Map, Active Disasters, Weather
  Intelligence, Cyclone Monitoring, Earthquake Monitoring, Flood Intelligence,
  Wildfire Monitoring, Satellite Intelligence, AI Risk Analysis.
- Response & Coordination: Incident Management, Rescue Teams, Safe Route
  Planning, Hospitals & Medical, Shelters & Safe Zones, Emergency Resources.
- Analytics & System: Analytics & Insights, Reports & History, Data Sources,
  Audit Trail.

Only `/overview`, `/map`, `/events`, and `/sources` are navigable. The other 16
items have no `href`, expose `aria-disabled="true"`, show a "Planned" state, and
never change the hash. Activating one raises the exact notice
`<Module> — This module is planned but not yet available.` in the live region.
Unknown hashes render an honest "Page not found" panel with a route back to
Overview.

Header controls:

- Identity with a link back to Overview.
- Snapshot search: submits to Active Disasters with the query, searches only the
  loaded bounded snapshot, and states that limitation in its title.
- Last-ingestion freshness summary and connectivity indicator. At narrow widths
  the connectivity label collapses to a coloured dot with an accessible title.
- Showcase badge when the build is offline.
- Refresh, disabled in Showcase Mode because no backend request is permitted.
- No theme toggle or other decorative control was added.

Region selection is not implemented in Phase 1C. The Overview scope chip states
"Global · region filter not available" and explains this in its title rather
than showing a fake selector. Search is functional but snapshot-scoped.

## 6. Pages

### Overview

- Page head with explicit global scope and the region-selection limitation.
- Coverage metrics: loaded events (and total when the snapshot is capped),
  current, stale, unknown freshness, and providers with errors/unavailable.
- Hazard filter chips derived from loaded records, not a hardcoded list.
- Primary map panel with markers, reset view, full-map link, and the disclosed
  marker cap.
- Most-recent-events rail by provider occurrence time; selecting a row replaces
  the rail with the event detail and revalidates it.
- Freshness breakdown bars, provider health with detail links, and
  provider-signalled alerts that are explicitly labelled source severity, not a
  RESQNET risk score.
- Loading skeletons, an offline/showcase panel, a failed-load panel with retry,
  and a distinct empty-database panel that warns an empty database is not proof
  that no hazards exist.
- When markers are capped, the subtitle and stats state the exact plotted,
  mappable, and over-cap counts instead of implying every event is plotted.

### Global Disaster Map

- Reuses Leaflet 1.9.4 with react-leaflet 5; no second map library was added.
  MapLibre would have introduced a second rendering stack for no Phase 1C gain.
- World view (centre 18,8; zoom 2), minimum zoom 2, maximum 18, retina tiles,
  zoom controls, keyboard reachability, and OSM attribution.
- Hazard-toned circle markers, selected-marker styling, and dashed markers for
  stale or unknown freshness.
- Marker selection opens a detail panel and revalidates the event.
- "Query map view" enables backend bbox queries on `moveend`, debounced by
  420ms; a newer request aborts the older one. The bbox is serialized to five
  decimals and clamped to WGS84.
- Geographic hazard filters, a legend, plotted/total/unplottable/over-cap stats,
  viewport loading state, viewport query errors that keep the last good data,
  tile-error banner, empty-view panel, and reload/reset controls.
- Footer attribution: map tiles © OpenStreetMap contributors under the Open
  Database Licence; event data © GDACS, NASA EONET, and USGS as attributed in
  each record.

The map draws event points only. It does not invent polygons, cyclone tracks,
flood boundaries, or affected-area footprints, and the UI says so.

### Active Disasters

- Search over title, location, provider, and external ID in the loaded snapshot.
- Filters for hazard, provider, freshness (including a separate stale state),
  and provider-signalled severity only.
- Sorting by newest/oldest occurrence and most/least recently updated.
- Twelve-row client-side pagination over the bounded snapshot, with page count,
  previous/next buttons, and an explicit note when the snapshot is truncated.
- Row selection and detail revalidation; a failed detail refresh keeps the
  existing record visible with an error message.
- Honest loading, empty-registry, no-match, refresh-failure, and offline states.
  Stale records are labelled and never treated as current.

### Data Sources

- Registry summary derived from API records: registered, ever ingested, last
  error, stale/unknown, unavailable.
- Per-provider card: category, ingestion enabled state, data format, coverage,
  supported hazards, last attempt/success/fetch, expected cadence, last error
  category, authentication requirement, ingestion counters, documentation link,
  licence link (or an explicit "no confirmed licence URL" message), and
  attribution text.
- GDACS licence limitation is stated honestly: its aggregated feeds have
  different reuse terms per event type, and RESQNET does not guess a licence URL.
- A "How these records are produced" panel explains that ingestion is a
  server-side job and a page load does not contact providers.
- No hardcoded provider success, uptime, or licence claims.

## 7. API integration

Read-only endpoints used:

- `GET /api/v1/health`
- `GET /api/v1/hazards`
- `GET /api/v1/events?limit=200&offset=…` (bounded snapshot, at most three pages,
  600 records)
- `GET /api/v1/events/{id}` (detail revalidation)
- `GET /api/v1/events?bbox=…&limit=200` (map viewport when enabled)
- `GET /api/v1/sources?limit=200`

`GET /api/v1/sources/{id}` is not used yet because the registry list already
contains the rendered fields.

Behaviour:

- Base URL comes from `VITE_API_BASE_URL` through one resolver; no scattered
  localhost literals in components.
- Timeout 12s, two retries with exponential backoff for network failures,
  timeouts, HTTP 429, and 5xx; no retry for validation errors.
- Identical concurrent GETs are collapsed in flight.
- Every request accepts an abort signal; refresh and detail navigation abort
  obsolete work and ignore late responses.
- Envelopes are validated; malformed bodies produce errors instead of undefined
  rendering.
- HTTP 422 from invalid query parameters is surfaced as a request error, not
  treated as empty data.
- Pagination is bounded: event limit 1–200 and offset at most 100,000 on the
  backend; the website never requests unbounded pages.

### Freshness semantics

- Freshness comes from provider timestamps, not from RESQNET fetch time.
- `current`, `stale`, and `unknown` are counted and displayed separately.
- A stale record is never presented as an active/current disaster.
- A source with a failed attempt and no prior success is `unavailable`; a failed
  attempt with prior data is not described as success.
- Marker opacity/outline distinguishes stale or unknown records.
- An empty provider or database explicitly means "no records ingested", not
  "no hazard exists".

## 8. Showcase Mode

Enabled only by an explicit build flag: `VITE_SHOWCASE_MODE=true` at build time.
It is not a runtime toggle and cannot be confused with Live Mode.

- The app starts offline, performs no health or dataset requests, and renders no
  events, metrics, markers, providers, or simulated operations.
- The Overview, map, events, and sources pages show a clear "Offline showcase
  mode" panel with: "Offline showcase mode — the backend is disabled by build
  configuration. No event data is loaded or simulated."
- All 20 module labels remain visible; only the four implemented modules are
  navigable; disabled items still raise the planned-module notice.
- Header shows "Offline", an "Offline showcase" badge, and no false freshness
  numbers.
- Refresh is disabled with an explanatory label.
- Page-scope counts that would imply a real empty registry are omitted in
  showcase.
- The same source and routing code supports Live Mode; no sample data branch
  exists.

## 9. Responsive and accessibility verification

Observed in a production build:

- 1440×900: full sidebar, five-column coverage metrics, map plus recent-event
  rail, no horizontal overflow. The sidebar navigation scrolls inside the rail
  so its status footer never covers the last modules.
- 512×746: mobile header (menu, connectivity dot, showcase badge, refresh),
  full-width search, stacked metrics, wrapping hazard chips, map with controls,
  and compact filter panel. The earlier 240px vertical gap in the event filter
  panel was found and fixed.
- 378×665 in-app browser DOM checks: no horizontal overflow
  (`scrollWidth 363 < innerWidth 378`); drawer width 304px; nav scrolls
  (983px content in 496px); footer sits below the nav with no overlap; the last
  module is reachable above the footer.
- Desktop-only drawer controls are hidden by higher-specificity rules; earlier
  equal-specificity overrides were found and fixed before rebuilding.
- Drawer keyboard behaviour: opening moves focus to "Close navigation"; Tab
  cycles inside the drawer; Escape closes it and restores focus to the menu
  button; a closed drawer has `visibility: hidden` and its links cannot receive
  focus.
- Skip link, focus-visible outlines, semantic landmarks, `aria-current`,
  `aria-disabled`, `aria-pressed`, live regions for notices, and labelled form
  controls are present.
- Reduced motion disables transitions.
- Chrome enforces a minimum inner width of 512px in headless mode, so 390px
  captures were invalid crops; mobile layout was verified at 512px and page
  geometry at 378px in the in-app browser.

## 10. Automated tests

Test harness: Node 24 + esbuild bundles `src/test/entry.ts` for SSR rendering;
React is externalized. Node's built-in test runner is used. No vitest, jsdom,
Testing Library, or other large test framework was added.

Command: `npm test` in `apps/main-web`.

| File | Tests | Focus |
| --- | ---: | --- |
| `src/nav.test.mjs` | 7 | Required module order, enabled paths, unavailable message |
| `src/router.test.mjs` | 6 | Hash parsing, defaults, deep links, titles |
| `src/format.test.mjs` | 10 | UTC timestamps, relative time, labels |
| `src/viewModel.test.mjs` | 19 | Filters, staleness, sorting, pagination, markers, summaries |
| `src/mapBounds.test.mjs` | 2 | Fixed precision and WGS84 clamping |
| `src/showcase.test.mjs` | 4 | Explicit flag, honest copy, connection derivation |
| `src/api.test.mjs` | 14 | URLs, retries, timeouts, aborts, de-duplication, envelopes |
| `src/render.test.mjs` | 19 | Shell, nav, disabled items, pages, states, attribution |
| `src/incidentState.test.mjs` | 16 | Preserved incident-console state helpers |
| `src/pointRiskState.test.mjs` | 19 | Preserved point-risk state helpers |
| **Total** | **116** | **116 passed, 0 failed, 0 skipped** |

These are deterministic mocked UI/unit tests. They do not prove that a live
backend was reachable; that was verified separately in the browser against the
isolated service. A passing render test does not prove map markers from a live
provider, and was not treated as such.

## 11. Typecheck and builds

- `npm run typecheck` (inside `npm run build`): passed.
- Live build: passed, 100 modules.
  - `dist/assets/index-BWvcqmKf.css` — 67.47 kB (15.78 kB gzip)
  - `dist/assets/index-CgwCJhh2.js` — 458.10 kB (137.59 kB gzip)
- Showcase build: `VITE_SHOWCASE_MODE=true npx vite build --outDir dist-showcase --emptyOutDir`
  - `dist-showcase/assets/index-BWvcqmKf.css` — 67.47 kB (15.78 kB gzip)
  - `dist-showcase/assets/index-DqLl6KX4.js` — 458.12 kB (137.59 kB gzip)
  - `dist-showcase` is a verification artifact and is not covered by the
    existing `dist/` ignore rule. It was not deleted because untracked files are
    protected by the task constraints.
- Rescue dashboard: `npm run build` passed; output unchanged
  (`index-D8tIwvZa.js` 244.51 kB, CSS 12.15 kB). The rescue dashboard source was
  not modified.
- Backend: not modified and not re-run as a Phase 1C deliverable; the Phase 1B
  result (198 passed, 3 skipped) remains the backend evidence.

## 12. Live verification environment and evidence

- Backend: `.venv` uvicorn on `127.0.0.1:8000` using an isolated SQLite database
  under `%TEMP%\resqnet-phase1c-20261030073840\phase1c.db`, created for this
  verification.
- Ingestion: the Phase 1B CLI was run against that database, producing 410 real
  provider records (GDACS 20, NASA EONET 200, USGS 190) and three registry rows.
- Frontend previews: built live site on `127.0.0.1:5173`; showcase build on
  `127.0.0.1:5174`. Both were stopped after verification.
- Observed live data at verification time: 410 loaded records, 51 current, 359
  stale, 0 unknown, providers 3/3, 300 markers plotted, 0 unplottable, 110 over
  the marker display cap. These numbers are a snapshot; freshness changes with
  wall-clock time.
- Network evidence: initial load requested only `/health`, `/hazards`, `/sources`,
  and bounded `/events` pages. A deliberate offline reload produced three health
  attempts (initial request plus two configured retries), the offline panel, no
  metrics, no rows, no markers, and a retry action.
- Bbox evidence: direct API call `bbox=160,-25,175,-15` returned 6 records, all
  inside the bounds; malformed bbox input returned HTTP 422. The browser surface
  used for automation reports itself hidden, which froze Leaflet's animated
  move/zoom, so a pan-triggered bbox request could not be observed there. The
  bbox wiring, clamping, and URL construction are covered by code inspection and
  the `mapBounds` unit tests; this is recorded as a verification gap, not as a
  claim that panning was visually tested.
- Showcase evidence: 20 module labels, 4 enabled routes, 16 disabled items, zero
  `/api/` requests, banner present, disabled refresh, no counts, and the
  planned-module toast on activation.
- Screenshots were captured at 1440×900 and 512×746 for overview, map, events,
  sources, and showcase pages, plus the final 1440 showcase shell after the
  sidebar footer fix. They are stored in the temporary Phase 1C run directory,
  not in the repository.

## 13. Known limitations

1. Region selection is not implemented. The limitation is visible in the
   Overview scope chip and tooltip; no fake selector is shown.
2. Snapshot search and filtering are client-side over at most 600 loaded events.
   They are not a backend full-text index, and the UI says so.
3. Active Disasters paginates 12 rows per page over that snapshot; it does not
   request additional server pages while filtering.
4. The map plots at most 300 markers and discloses the cap and the over-cap
   count. It plots event points only, never footprints, tracks, or boundaries.
5. The viewport bbox path exists and is API-tested, but a pan-triggered request
   was not observed in the hidden automation surface. Map zoom interaction was
   likewise limited by that surface; this is an automation limitation, not a
   measured product success.
6. Freshness and provider counts move as time passes; the numbers above are not
   permanent statistics.
7. GDACS reuse terms remain unconfirmed per event type. The UI refuses to invent
   a licence URL and instructs users to verify with the originating provider.
8. Showcase Mode is a build-time configuration. There is no runtime mode switch,
   and no demo dataset exists.
9. `dist-showcase/` is a local build artifact not covered by the current ignore
   rule.
10. The dark theme is the only implemented theme. No theme control is shown.
11. The legacy incident console and point-risk card remain in source and tests
    but are not reachable from the Phase 1C navigation. They were preserved, not
    revalidated in a live workflow for this phase.

## 14. Phase 1D handoff

Recommended next steps, subject to explicit authorization:

1. Decide how region selection should work against real backend semantics
   (provider metadata, explicit region table, or bounding boxes), then implement
   it in the header with real filtering and tests. Do not add a decorative
   selector.
2. Add an initial viewport query when "Query map view" is already enabled, and
   verify pan/zoom bbox traffic in a visible browser session. Consider an
   integration test that asserts the bbox request without a second map library.
3. Move search and pagination server-side if the bounded snapshot becomes a
   usability limit; keep limits capped and documented.
4. Implement the next modules in the existing shell, replacing the disabled
   state in `lib/nav.ts` and the route table only when the page is real. Keep the
   other module names visible.
5. Confirm provider licence and attribution terms before any redistribution or
   production ingestion cadence.
6. Preserve the separation of predicted risk, observed incidents, and
   verification status, and keep source severity distinct from RESQNET risk.
7. Keep Showcase Mode build-time and data-free as new modules are added.
8. Re-run the frontend tests, typecheck, live/showcase builds, rescue dashboard
   build, and browser checks. Do not infer responsive success from CSS alone.

No Phase 1D work was started. Await explicit approval.
