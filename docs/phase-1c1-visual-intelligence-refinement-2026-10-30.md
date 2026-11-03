# Phase 1C.1 — Visual Intelligence Refinement

Date: 2026-10-30
Status: Complete (Phase 1D not started)
Scope: `apps/main-web` only. Backend, `apps/rescue-dashboard`, `apps/citizen-mobile`, contracts, and all databases were left unchanged.

## 1. What this phase is

Phase 1C delivered a working four-page command center. Phase 1C.1 refines the same shell, dark/cyan identity, hash routing, and backend integration into a denser, more honest intelligence surface. It is a refinement, not a redesign: no new providers, no AI/ML claims, no satellite processing, no new mobile screens, no production deployment, and no enabled placeholder modules.

The guiding rule throughout: **every number shown must be traceable to a loaded record, and every exclusion must be visible.**

## 2. Data source and environment used for verification

- Frontend dev server: Vite on `127.0.0.1:5173` (live phase 1C build).
- Backend read API: FastAPI on `127.0.0.1:8000`, seed disabled.
- Database: an isolated copy of the Phase 1C preview database at
  `C:\Users\ombha\AppData\Local\Temp\resqnet-phase1c-preview-20261030\phase1c-preview.db`.
- The operational databases (`resqnet-local.db`, `test.db`, `backend/test.db`, `.migration-check*.db`) were not opened for writes. The original preview DB hash before/after this phase is unchanged: `d1c17db438b3172ecdf187953f9ef3b00ab45130d6e0a5471addbedc0f486bf7`.
- Snapshot at `2026-10-30T04:46:44.559Z`: 410 records total, 31 current, 379 stale, 0 unknown, 410 with valid coordinates. Hazards: earthquake 206, wildfire 194, severe_storm 5, cyclone 2, other 3. Provenance: USGS 190, GDACS 20, EONET 200.
- These are live third-party records, so freshness counts drift as provider timestamps age between captures. Any screenshot pair may differ by a few records for that reason alone; nothing in the UI freezes a number.

No mock or fabricated events were added to the running site. Fixtures exist only inside the test harness.

## 3. Consistency model

Three states are kept separate in storage, API, and UI:

| State | Meaning |
| --- | --- |
| `predicted_risk` | Never displayed as an observed event. |
| `observed_incident` | Provider-reported event record. |
| `verification_status` | Always unverified for a citizen report; provider records are not verification. |

Freshness (`current` / `stale` / `unknown`) is derived from provider update time. **Stale is not inactive.** The Events page therefore separates "Current", "Stale & Historical", and "All records" instead of treating anything without a recent timestamp as closed or over.

Count hierarchy is now explicit in the UI:

1. Total records loaded in the snapshot.
2. Records with valid coordinates (mappable).
3. Records inside the active region/bbox.
4. Records visible in the current viewport.
5. Records filtered out by the active hazard/freshness filters.

The map scope chip, overview secondary metrics, Events tabs, and detail panel all draw from the same view-model functions in `src/lib/viewModel.ts`, so a filtered total and its list cannot disagree by construction. Cluster numbers are the summed member counts of the clusters actually drawn, not an independent estimate.

The snapshot is bounded: up to 3 pages × 200 = 600 records. When the backend reports more, `eventsTruncated` is surfaced rather than hidden. Search is labelled as searching **the loaded snapshot**, never "global".

## 4. Page changes

### Overview (`#/overview`)

- Primary metrics are current / stale / unknown plus provider count. Total records is demoted to a secondary metric.
- A prominent "Current events" section leads the page, with a "Recent event timeline" grouped by UTC occurrence day (newest first, newest occurrence within each day).
- Each timeline row carries its real occurrence time and provider attribution.
- Provider health is present but visually secondary, below the event intelligence.
- Fixture snapshot measured: 22 clusters summing 401 members + 9 single markers = 410 plotted records, and the timeline footer reads "40 of 410 matching records".

### Global Map (`#/map`)

- Leaflet + react-leaflet only; `supercluster` 9.1.0 is the single clustering library (pinned). No second map library was introduced.
- Cluster counts equal the actual number of displayed records inside each cluster; zooming in expands clusters; clicking a cluster flies to its expansion zoom; markers are never drawn on top of the cluster that contains them.
- Freshness filter: Current (default) / Stale / All. Hazard filter values come from the backend hazard taxonomy, not a hardcoded list.
- Current vs stale is not encoded by colour alone: each marker carries a status class plus a text/shape cue, and the detail panel states freshness in words.
- Selection is accessible: markers and clusters are focusable, and Enter/Space opens the cluster or event. Leaflet's `keyboard` option alone only adds `tabindex`/`role` and does not activate on Enter, so a native `keydown` listener was added in `MapCanvas.tsx`.
- Controls verified working: zoom in/out, reset world, freshness, hazard, and regional shortcuts.
- The overlay legend is wrapped and kept clear of the stats row at narrow widths.
- Detail panel: title, hazard, location, occurrence, last provider update, provider, external ID, source status, freshness, provider severity, provenance, official source link, and explicit `Unknown` fields where the provider gave nothing. A standing note says markers are source-reported points, not verified hazard footprints.
- At ≤640 px the map uses zoom 1 instead of zoom 2 (`COMPACT_ZOOM`) so the world view is not empty on a phone; `minZoom` is 1 there.

### Regional navigation

Global, Asia, India, Europe, North America, South America, Africa, Oceania. Selecting a region flies the viewport, applies the bbox to the backend query where the API supports it, preserves the active hazard and freshness filters, and updates totals from the same filtered set. A reset-to-global control restores the unbounded snapshot.

Bounds are approximate **API rectangles**, documented in `src/lib/regions.ts` and shown as a description/title. They are not political borders and not hazard footprints. Adjacent envelopes overlap where the rectangles do (Asia/Europe, Asia/Oceania, North America/South America edges), and the UI says so.

| Region | bbox (W, S, E, N) |
| --- | --- |
| Global | none (bounded snapshot) |
| Asia | 25°E, 11°S, 150°E, 82°N |
| India | 68°E, 6°N, 98°E, 36°N |
| Europe | 25°W, 34°N, 60°E, 72°N |
| North America | 170°W, 5°N, 50°W, 75°N |
| South America | 82°W, 56°S, 34°W, 13°N |
| Africa | 20°W, 36°S, 52°E, 38°N |
| Oceania | 110°E, 50°S, 180°E, 0° |

Documented bbox limitations: the API takes `min_lon,min_lat,max_lon,max_lat`, rejects reversed/out-of-range rectangles, and cannot express an antimeridian-crossing region. Oceania therefore stops at 180° and Pacific islands east of it are outside the envelope. Places inside a rectangle but outside the intended landmass (seas, neighbouring countries) are included by design.

India was verified end to end: 3 records in the envelope at probe time, 1 current and 2 stale; the stale records were excluded from the default view with an explicit warning rather than silently dropped; 1 record was plotted and matched.

### Disaster Events (`#/events`)

- Navigation label and page title are "Disaster Events"; the route stays `#/events`.
- Tabs: Current / Stale & Historical / All records, with counts computed by the same predicates as the lists.
- Search, hazard/provider/freshness/provider-severity filters, sorting, pagination, detail expansion, and provenance are preserved.
- "Open" from a provider is never translated into "active" in the UI. Labels describe what the provider said.
- Probe at capture time: Current 29, Stale & Historical 381, All 410; pager "Page 1 of 35".

### Data Sources (`#/sources`)

- Registry preserved; each card shows received / accepted / rejected / inserted / updated / duplicates, freshness, documentation, attribution, and licence.
- Inserted is derived only when all ingestion counters exist; it is never invented.
- No licence text was added by guesswork. GDACS redistribution restrictions are stated explicitly, and the licensing note wraps cleanly at narrow widths (the timestamp is forced onto its own line ≤860 px instead of squeezing the licence into a one-word column).
- Provider health here is operational context, not evidence that any alert was delivered.

### Event detail (shared)

One `EventDetail` component is used by Overview, Global Map, and Disaster Events. No duplicated detail markup; desktop drawer and mobile layout share it. It states unknown values honestly instead of filling fields.

## 5. Search and URL state

Search matches only fields actually loaded: title, location, provider, external ID. Filter/search/tab/page state stays in the URL hash so a reload reproduces the view. Search runs against the in-memory snapshot and does not issue a new API request per keystroke; the UI says the scope is the loaded snapshot. It is never called global search.

## 6. Accessibility

- Keyboard: skip/link order intact, sidebar and drawer focusable, map markers and clusters reachable by Tab and activated by Enter/Space, detail panel reachable and dismissible.
- Visible focus rings retained on interactive controls.
- Semantic headings on each page and within the detail panel; cluster and marker buttons carry provider/hazard/freshness labels for screen readers.
- Filter controls have visible labels and disabled modules carry a description rather than being silently inert.
- Contrast checked against the existing dark tokens; reduced-motion media query still suppresses map fly/zoom animation (durations collapse when `prefers-reduced-motion` is set).
- No existing accessibility support was removed.

## 7. Responsive verification

Measured with headless Chrome over CDP by growing the emulated viewport (not `captureBeyondViewport`), comparing `document.scrollWidth` against the viewport. Full-page screenshots alone were treated as insufficient, so each capture also recorded document width, overflow offenders, marker/cluster counts, title, hash, active element, and a SHA-256 hash.

| Width | Pages checked | Document width | Horizontal overflow | Offenders |
| --- | --- | --- | --- | --- |
| 1440 | overview, map, map+detail, map (India), events, sources | 1425 | none | none |
| 1280 | map | 1265 | none | none |
| 1024 | overview, map | 1009 | none | none |
| 768 | overview, map, events, sources | 753 | none | none |
| 390 | overview, map, map+detail, events, sources, drawer | 390 | none | none |
| 360 | overview, map, events, sources | 360 | none | none |

Fixes made during this verification:

- The sources licensing note collapsed into a narrow column at 390 px; the timestamp now takes a full line at ≤860 px.
- The region bar hid regions behind horizontal scroll at 390 px; it wraps at ≤640 px so every region stays visible.
- The map was empty at 390 px (zoom 2 spans ~131° on a 374 px map); compact zoom 1 restored a usable world view (20 records in view at probe time).
- The map stats row was clipped by the legend at 1024/1280; the overlay wraps and the legend drops below the stats.

Raw numbers and hashes: `artifacts/phase-1c1/responsive-metrics.json`.

## 8. Testing and build evidence

Commands run from `apps/main-web`:

- `npm test` → **139 tests, 139 pass, 0 fail**. Suites cover navigation/routing, formatting, view-model count consistency, map bounds, region math (`regions.test.mjs`), clustering (`clusters.test.mjs`), showcase static mode, API client behavior, server-rendered route output (`render.test.mjs`), incident state, and point-risk state. Deterministic tests cover cluster counts, zoom expansion, current/stale/all, hazard filtering, regional selection, bbox consistency, combined filters, map/list totals, detail fields, search scope, pagination, URL state, responsive navigation, empty/error states, and the disabled-module messaging. No tests were weakened or skipped.
- `npm run typecheck` → clean (strict TypeScript).
- `npm run build` → live CSS 75.00 kB (16.84 kB gzip), JS 487.77 kB (147.50 kB gzip). Showcase build JS 487.80 kB.
- `apps/rescue-dashboard` production build → succeeds unmodified: CSS 12.15 kB, JS 244.51 kB.
- Production smoke test: the built `dist` served on `127.0.0.1:5174` (an origin the preview backend allows) loaded real data end to end — 5 primary metrics, 40 timeline rows, 22 clusters + 9 singles, zero horizontal overflow, only a favicon 404 in the console. A build served from a non-allowed origin (e.g. 5180) is CORS-blocked by design; that is a configuration boundary, not a frontend bug.

What was real vs mocked: browser runs used the live local API against the isolated preview DB. Test fixtures were used only inside the automated suites. No live provider was contacted by the frontend directly, and no alert, SMS, or dispatch was triggered.

## 9. Screenshots

In `artifacts/phase-1c1/` (PNG with a JSON sidecar each):

- Overview: `overview-1440.png`, `overview-1024.png`, `overview-768.png`, `overview-390.png`, `overview-360.png`
- Global Map: `map-1440.png`, `map-1280.png`, `map-1024.png`, `map-768.png`, `map-390.png`, `map-360.png`
- Selected event detail: `map-detail-1440.png`, `map-detail-390.png`
- Regional example (India): `map-india-1440.png`
- Disaster Events: `events-1440.png`, `events-768.png`, `events-390.png`, `events-360.png`
- Data Sources: `sources-1440.png`, `sources-768.png`, `sources-390.png`, `sources-360.png`
- Mobile navigation drawer: `drawer-390.png`
- Production build smoke: `production-overview-1440.png`

## 10. Known limitations (honest list)

1. Freshness totals drift with wall-clock time; screenshots taken minutes apart can legitimately differ.
2. The phone global map at zoom 1 still cannot show every plotted marker at once. The "in view" count is honest, and pan plus regional shortcuts reach the rest; the map does not pretend to show the whole world at phone width.
3. At 1440 the map legend can sit partly under the open detail panel. Controls remain usable, but the legend is not fully readable until the panel closes.
4. Sidebar labels ellipsize when the navigation list needs a scrollbar (roughly ≤900 px viewport height).
5. Region envelopes are approximate rectangles with documented overlaps and no antimeridian support; they are not borders.
6. Search and all counts are limited to the loaded snapshot (max 600 records); truncation is surfaced, not hidden.
7. Production smoke test was run from an allowed CORS origin only.
8. Provider status shows last-ingestion evidence; it is not proof that provider infrastructure is healthy or that any alert reached anyone.

## 11. Out of scope / not claimed

Phase 1D, new providers (FIRMS, IMD, CWC, Bhuvan), satellite processing, AI/ML, risk prediction, hospitals, shelters, safe routes, rescue-team expansion, emergency SMS, real dispatch, new mobile screens, and production deployment were not started. Placeholder sidebar modules remain disabled. No claim is made that the site is production-ready.

## 12. Backend status

The backend was **not modified** in this phase. No API limitation blocked a required feature; regional filtering uses the existing `bbox` query support, and all other counts are derived client-side from the same snapshot. No operational database was modified. Preview services on 5173 (Vite) and 8000 (FastAPI) were left running against the isolated DB copy.

## 13. Next step

Await explicit approval before Phase 1D.
