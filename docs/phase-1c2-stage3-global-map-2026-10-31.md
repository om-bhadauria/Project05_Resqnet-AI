# Phase 1C.2 Stage 3 — Global Disaster Map Intelligence and UX Refinement

Date: 2026-10-31
Status: implemented and browser-verified against the running Stage 1 preview
Scope: the Global Disaster Map page in `apps/main-web`. No backend schema, ingestion, refresh, authentication, notification, or rescue-dispatch changes. Stage 4 was not started.

## 1. Summary

Stage 3 turns the Global Disaster Map into a map-first intelligence view while keeping the Stage 1 refresh behaviour and Stage 2 event detail experience intact. The work stays inside the existing Leaflet/react-leaflet stack and OSM raster tiles; no second map library, geocoding provider, boundary dataset, or new runtime dependency was added.

Approved decisions implemented:

1. **Location search uses loaded records only.** It searches the region envelopes and the country/place attributes already present on loaded events plus the eight existing regional shortcuts. It is labelled in the UI as "Loaded records only · no external geocoder" and is not presented as a global gazetteer.
2. **OSM raster tiles remain the boundary/label source.** Contrast and readability were improved with a CSS filter on the tile pane; no new boundary data was introduced.

## 2. What changed

### 2.1 Map stage and responsive layout

- The stage is now a fixed-height, full-bleed canvas: `clamp(560px, calc(100vh - 250px), 860px)` and up to `900px` on wide screens. The map element fills the stage.
- Desktop at 1280px and above uses a two-column grid: map column plus a docked detail column (`min(390px, 34%)`). The detail column is flush with the stage, uses a left border instead of an overlay card, and scrolls independently.
- 1024–1279px keeps the detail as an overlay card (`min(370px, 36%)`) so the map keeps usable width.
- At 860px and below the stage becomes a vertical flow: map first, then stats/legend, then the detail as a sheet in normal flow with a drag-handle affordance, top border, and large top radii. At 640px and below the map height drops to `44vh` (`34vh` with detail) to keep the sheet reachable.
- Overlay controls (search, scope line, legend) stay inside the map column on desktop and wrap cleanly on mobile. `document.documentElement.scrollWidth` equals the viewport width at 390px, so there is no horizontal page overflow.

### 2.2 Loaded-records location and event search

New `MapSearch` combobox:

- Searches the eight regional shortcuts, loaded country attributes, loaded place attributes, and loaded disaster event titles.
- Groups results as "Regions and loaded places" and "Disaster events", with per-result context (envelope description, country/place record count, event hazard and freshness).
- Selecting a region or place changes the scope; selecting an event selects it and writes the shareable `event` query parameter.
- Keyboard semantics: `role="combobox"`, `aria-expanded`, `aria-controls`, listbox/option roles, Escape/arrow handling in the component, and an explicit scope note under the field.
- The search never invents a location: empty state text says no loaded record matches and reminds the user that the search is limited to loaded records.

### 2.3 Multi-hazard layers

`MapLayers` replaces the previous single-hazard chips with a multi-select disclosure:

- Options are built from hazard categories present in the current scope, plus an active category that has just dropped to zero so it can be switched off.
- Each option shows a hazard chip, a count, and an On/Off state. Zero-count options that are not active are disabled with an explanatory title.
- "All hazards" resets the selection. The summary reads "All hazards" or "N of M layers".
- Counts ignore the layer selection itself (the same semantics as the previous hazard chips); freshness filters still apply to what is drawn.
- The disclosure starts collapsed and opens after mount only when `matchMedia("(min-width: 641px)")` matches. The body is always in the DOM (hidden with `display: none`) so SSR tests can assert counts; the root exposes `data-open` and the summary exposes `aria-expanded`.
- Scope line reports how many records are outside the selected hazard layers.

### 2.4 Hazard identity versus provider severity

- Marker hue and shape encode **hazard category** (colour plus a second, non-colour channel: diamond, drop, hex, triangle, square). Shapes never encode severity or magnitude.
- A small amber dot on the marker encodes **provider-reported severity**, labelled in the legend as "Provider severity reported" and described in the detail as a provider label, never a RESQNET risk score.
- The legend now explains current, stale/unknown, nearby loaded record, selected-outside-filters, cluster count, and provider severity separately.

### 2.5 Selected, nearby, and context markers

- `partitionMarkers` keeps the selected marker and all nearby markers out of the supercluster index, so a cluster click can never hide the record the detail panel is describing. They are rendered once, not duplicated.
- Selected markers scale up and get a bright ring; nearby markers get a green ring; selected events hidden by the current filters get an amber dashed "context" treatment and are not counted as plotted.
- The scope line adds: "The selected event is outside the current filters. Its point is shown for context and is not counted as plotted."
- Selecting a nearby row that the filters hide updates the URL and shows that event with the context marker; this was verified in the browser.

### 2.6 Nearby loaded records

- `NearbyEvents` sits in the detail panel (and therefore on desktop and mobile) and lists straight-line distances from the selected event point.
- Radius options are 50, 100, 250, and 500 km; default is 100 km. Up to eight closest rows are shown, with a note when more loaded records fall inside the radius.
- Distances use the WGS84 great-circle approximation with a 6371.0088 km mean radius, formatted to one decimal place under 10 km and whole kilometres above that.
- Rows hidden by freshness or hazard filters are still listed, carry a "Not in current filters" tag, and remain clickable.
- Empty states explicitly avoid safety claims: a lack of loaded neighbours is "not evidence that the surrounding area is safe", and records without usable coordinates are reported rather than invented.
- The panel footer states the list only covers records already loaded in the map scope and that distances are not routes or hazard footprints.

### 2.7 Preserved Stage 1 and Stage 2 behaviour

- The header still shows connection state, last ingestion, and the Refresh control. Refresh was not triggered during Stage 3 verification to avoid new provider traffic; its code path and tests were not modified.
- Stage 2 event detail is reused unchanged inside the new map detail panel: identity, location, event information, timeline, provider impact, provenance, provider attributes, and the action row (Search on Google, Related news, View official source, Copy report link, Copy event details, Copy coordinates, Share).
- External links keep `target="_blank"` and `rel="noopener noreferrer"`.
- Shareable `#/map?event=<id>` URLs still load the detail panel; the nearby-row check confirmed the URL updates to the newly selected event id.

## 3. Files

Created:

- `apps/main-web/src/components/MapSearch.tsx`
- `apps/main-web/src/components/MapLayers.tsx`
- `apps/main-web/src/components/MapDetailPanel.tsx`
- `apps/main-web/src/components/NearbyEvents.tsx`
- `apps/main-web/src/lib/mapSearch.ts`
- `apps/main-web/src/lib/mapSearch.test.mjs`
- `apps/main-web/src/mapUi.test.mjs`
- `docs/phase-1c2-stage3-global-map-2026-10-31.md`
- `artifacts/phase-1c2-stage3/*.png` (six screenshots)

Modified:

- `apps/main-web/src/pages/MapPage.tsx`
- `apps/main-web/src/components/MapCanvas.tsx`
- `apps/main-web/src/lib/hazards.ts`
- `apps/main-web/src/lib/clusters.ts`
- `apps/main-web/src/lib/viewModel.ts`
- `apps/main-web/src/styles/shell.css`
- `apps/main-web/src/test/entry.ts`
- `apps/main-web/src/lib/hazards.test.mjs`
- `apps/main-web/src/lib/clusters.test.mjs`
- `apps/main-web/src/viewModel.test.mjs`
- `apps/main-web/package.json` (test script now includes `src/lib/hazards.test.mjs`, `src/lib/mapSearch.test.mjs`, and `src/mapUi.test.mjs`, which were previously missing from the runner)

No backend file, shared contract, migration, or database was changed.

## 4. Data semantics and safety

- Search, nearby distances, and location attributes are all derived from loaded records. The UI states this repeatedly rather than implying global coverage.
- Hazard layer selection, freshness filters, and scope selection compose; the scope line explains exclusions instead of silently dropping records.
- Provider severity remains a source label. It is never converted into a RESQNET risk score, and missing severity renders as "Not reported by provider".
- Event points are points, not affected-area polygons. The UI says heatmaps and affected-area polygons are not drawn.
- No new data is fabricated: empty search, empty nearby, unmappable records, and missing attributes all have explicit, non-reassuring copy.
- No notification, SMS, rescue, or verification action was added or executed.

## 5. Verification

Environment: local preview only. Backend FastAPI at `http://127.0.0.1:8123/api/v1` against the Stage 1 temporary preview database; Vite dev server at `http://127.0.0.1:5174`. Services were already running and were not stopped. No migrations, database writes, ingestion runs, Git staging, commits, or destructive Git commands were performed.

### 5.1 Static and automated checks

| Check | Command | Result |
| --- | --- | --- |
| TypeScript | `cd apps/main-web && npm run typecheck` | passed, no output |
| Frontend tests | `cd apps/main-web && npm test` | 202 tests, 202 passed, 0 failed, 0 skipped |
| Production build | `cd apps/main-web && npm run build` | succeeded; `dist/assets/index-C0Q5yQw1.js` 538.88 kB (162.08 kB gzip), CSS 93.62 kB (19.73 kB gzip); Vite emitted the pre-existing >500 kB chunk-size warning only |
| Backend tests | from repo root, `.venv/Scripts/python.exe -m pytest backend -q` | 215 passed, 3 skipped, 1 failed — the known time-dependent `test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` (`'stale' == 'current'`), unchanged from the Phase 4/Stage 2 baseline |

New frontend coverage:

- `src/lib/mapSearch.test.mjs`: haversine distances, radius filtering, coordinate-less records, loaded-location indexing, grouped search, event search, focus bounds, distance formatting.
- `src/mapUi.test.mjs`: hazard layer options/counts/disabled zero categories, empty scope, search hints and combobox attributes, nearby row distance/tag/scope text, nearby empty-safety copy, coordinate-less message, and detail-panel composition.
- Existing suites extended for marker shapes (`hazards.test.mjs`), selected/nearby partition without cluster duplication (`clusters.test.mjs`), and provider severity in marker models (`viewModel.test.mjs`).

### 5.2 Browser verification

Viewports: 1440×1100 and 1440×1400 desktop; 390×1000 and 390×1600 mobile. Screenshots were captured through an isolated headless Chrome CDP session on a private debug port with exact device metrics. The in-app browser surface (372×665) was also used for interaction checks.

| Evidence | Observation |
| --- | --- |
| `artifacts/phase-1c2-stage3/desktop-map.png` | 1440px stage, map 880px tall, layer disclosure open after mount (`aria-expanded="true"`, body `display:block`), four loaded layer options |
| `artifacts/phase-1c2-stage3/desktop-map-detail.png` | `has-detail` two-column grid, map 738px and detail 380px wide, one selected marker, eight nearby rows |
| `artifacts/phase-1c2-stage3/desktop-map-search.png` | "India" query grouped as Region, Loaded country, Loaded place, then two Disaster events, with the loaded-records-only hint |
| `artifacts/phase-1c2-stage3/desktop-map-layer.png` | Earthquake layer active: "1 of 4 layers", 88 ON, other layers OFF, 88 matching, "104 records are outside the selected hazard layers" |
| `artifacts/phase-1c2-stage3/mobile-map.png` | 390px viewport, `scrollWidth` 390, layer disclosure collapsed (`aria-expanded="false"`, body hidden), map 440px, controls wrap without clipping |
| `artifacts/phase-1c2-stage3/mobile-map-detail.png` | 390px detail route: map, stats, legend, then the sheet with drag handle and title; `scrollWidth` 390 |

Interaction and data checks:

- Selected marker verified with class `rq-marker--earthquake rq-marker--shape-diamond is-selected`; exactly one selected marker was rendered. `clusters.test.mjs` asserts that selected and nearby records are excluded from the cluster index and never duplicated.
- Nearby distances were recomputed independently from API coordinates with the same haversine formula: 0.26, 0.33, 0.35, 0.41, 0.47, 0.67, and 0.90 km rendered as 0.3, 0.3, 0.4, 0.4, 0.5, 0.7, and 0.9 km.
- Clicking the stale nearby row "M 1.0 - 8 km WNW of Cobb, CA" (tagged "Not in current filters") produced a single `is-selected is-context` marker, updated the URL to `#/map?event=d8164601-8b9f-41ca-882d-96d95aa8621a`, and added the "selected event is outside the current filters" scope warning.
- Search selection: typing "India" and choosing the Region result switched the scope to India (`68°E–98°E, 6°N–36°N`), reported 1 of 3 loaded records matching and 1 plotted, cleared the input, and left the route at `#/map`.
- Stage 2 actions and links present in the map detail: Copy report link, Copy event details, Copy coordinates, Share, and external Google/news/official-source/licence links with `target="_blank"` and `rel="noopener noreferrer"`. The "Event timeline" section is present.
- Stage 1 header controls (Connected, Last ingestion, Refresh) render on the map page.

Verification note: during mobile screenshots an earlier headless Chrome instance from a previous verification run was still holding the debug port, so a new probe attached to that stale page and reported the layer panel as open. The app was not at fault. After stopping only that stray headless process (no project service) and moving the probe to a private port, a fresh load at 390px reported `aria-expanded="false"` and a hidden body, matching the in-app browser result at 372px. All screenshots in `artifacts/phase-1c2-stage3/` were recaptured after this correction.

## 6. Known limitations

- Location search is a loaded-record index, not a gazetteer. It cannot find places that are absent from the loaded events and says so.
- Nearby lists cover only loaded records in the current map scope and use point-to-point distances; they are not routes, service areas, or completeness guarantees.
- OSM tiles are an external dependency of the browser; no tile proxy or offline fallback was added. The CSS filter improves contrast but does not add boundary detail beyond OSM.
- Heatmaps and affected-area polygons are not drawn. Markers are event points.
- Provider severity is frequently absent; the UI reports it as unreported rather than inferring a level.
- The layer disclosure opens only at mount at ≥641px. Resizing a desktop window down to mobile width keeps it in its current state rather than collapsing automatically.
- The production bundle remains above Vite's 500 kB warning threshold; this was already true before Stage 3.
- Browser checks used Chromium-based surfaces. No Firefox or Safari run was performed, and no physical-device map run was performed in this stage.
- No production readiness is claimed. The preview uses temporary local data; provider ingestion was not re-run for this report.

## 7. Next authorized step

Stop here. Stage 4 was not started. No Git staging, commit, push, migration, database change, or service stop was performed.
