# Phase 1C.2 Stage 3 — Global Map Visual Polish

Date: 2026-10-31
Scope: focused visual polish of the existing Global Disaster Map (`#/map`).
No redesign, no new dependencies, no backend/API/database changes, no Stage 4 work.

## 1. Summary

The map already had clustering, hazard layers, freshness filters, regional
shortcuts, loaded-records search, nearby distances, the detail drawer and the
shared event links. This pass changed presentation only:

- the legend is now a compact, collapsed-by-default control pinned to the
  top-right of the map;
- the world minimum zoom and map bounds now match the map viewport, which
  removes the empty horizontal bands that appeared when zooming all the way out;
- cluster circles are smaller with count-tiered type, keep readable numbers and
  keep the dashed "non-current" ring;
- the same behaviour holds at 1440 px and 390 px, with no horizontal overflow;
- a dormant `aria-label` on the map container is now actually applied
  (react-leaflet does not forward it to the DOM).

## 2. Root cause of the empty horizontal bands

This was inspected before changing anything; it was **not** a tile-loading
failure.

Measured on the old code at 1440 px:

- Leaflet container: 1118 × 880 px.
- Tile layer: OpenStreetMap raster tiles, 256 px tiles.
- `minZoom` was 1 (`COMPACT_ZOOM` for every viewport), so the map could be
  zoomed out to a world that is 256 × 2¹ = **512 px tall**.
- 24 tiles loaded successfully at that zoom; no tile errors and no failed
  requests.
- Because 512 px < 880 px, the world could not cover the container vertically.
  Leaflet repeats the world horizontally (`worldCopyJump`) but never vertically,
  and Web Mercator stops at approximately ±85.05°. The remaining area exposed
  the container background `#0a111a` — the dark bands.

Evidence: `artifacts/phase-1c2-stage3-polish/before-desktop-minzoom.png` shows
the map surface starting roughly 200 px below the top of the stage, with plain
background above it.

### Fix

- `minZoom` is now the same zoom used for the global view: zoom 2 on desktop
  (world 1024 px tall) and zoom 1 on compact viewports (world 512 px tall).
- Compact map height is capped at 500 px (`min(44vh, 500px)` and
  `min(34vh, 500px)` when the detail sheet is open), so the 512 px world always
  covers the 500 px maximum stage.
- `maxBounds` is set to the Web Mercator latitude limit (±85.0511°) and a wide
  ±540° longitude range, with `maxBoundsViscosity: 1`. Vertical panning is
  clamped at the poles; horizontal wrapping still works.
- The world centre and Reset behaviour are unchanged: centre `[18, 8]`, global
  zoom 2 (desktop) / 1 (compact); selecting a region still uses `flyToBounds`;
  selecting an event still uses `flyTo` at zoom ≥ 3.

Verified coverage (loaded tile extents relative to the map container):

| View | Map size | Tile zoom | Coverage top / bottom | Result |
| --- | --- | --- | --- | --- |
| Desktop 1440 min zoom | 1118 × 680 | 2 | −120 / 904 | fully covered |
| Desktop 1440 intermediate | 1118 × 680 | 5 | −12 / 756 | fully covered |
| Desktop 1440 max practical | 1118 × 680 | 18 | −172 / 852 | fully covered |
| Desktop region → reset | 1118 × 680 | 2 | −120 / 904 | fully covered |
| Mobile 390 default | 374 × 371 | 1 | −44 / 468 | fully covered |
| Mobile 390 detail open | 374 × 287 | 3 | −128 / 384 | fully covered |

Zoom-out is disabled at zoom 2 on desktop and zoom 1 on compact, so the band
condition cannot be reached through the zoom control.

Screenshots: `after/desktop/02-min-zoom.png`, `02b-min-zoom-bottom.png`,
`03-mid-zoom.png`, `04-max-zoom.png`, `06-reset-world.png`,
`after/mobile/02-min-zoom.png`.

## 3. Legend

New `MapLegend.tsx`; the old legend markup was removed from the map overlay so
the legend no longer participates in the bottom-left flex row (which had pushed
it toward the middle of the map).

- Pinned absolute top-right of the map stage, independent of the stats overlay.
- Collapsed by default: 127 × 33 px "Map legend" pill.
- Expanding opens a 300 px panel (desktop) / 272 px panel (mobile) with all
  previous content: hazard categories in scope, Current / Stale-unknown /
  Nearby / Selected-outside-filters keys, cluster count key, provider severity
  key and the explanatory note (colour+shape rule, severity is provider
  supplied, points are locations not footprints, keyboard instructions).
- The panel is always in the DOM and hidden with CSS when collapsed, so the
  content is available to tests and assistive technology; the toggle exposes
  `aria-expanded` and `aria-controls`.
- When the event detail is docked, the legend is offset by the detail width
  (`≥1280 px`: `detail width + 14 px`; `1024–1279 px`: `min(370px, 36%) + 14px`),
  so it stays over the map column and never covers the detail.
- Mobile: 10 px top/right inset, body capped at `min(220px, 36vh)`; the open
  panel stays inside the map area even when the detail sheet is open, and the
  page has no horizontal overflow.

Measured overlap checks:

- Desktop 1440 selected event: map column 293–1031, legend 717–1017,
  detail 1031–1411 → 14 px gap to the detail, no overlap.
- Desktop 1100 selected event: legend right edge 779, detail left edge 779 → no
  overlap.
- Zoom control remains at the top-left (x 303–333 desktop, 18–48 mobile) and is
  never covered by the legend.

## 4. Clusters

- Circle tiers reduced from 48/42/36 px to 44/38/32 px to cut overlap in dense
  areas while leaving room for three-digit counts.
- Counts keep the mono/tabular styling; tier classes adjust font size
  (`is-small` 0.62 rem, default 0.68 rem, `is-large` 0.74 rem).
- Clusters remain visually distinct: filled circular count badge with accent
  ring versus shaped hazard glyphs for individual points; a dashed ring still
  marks clusters that contain non-current records.
- A short `rq-cluster-pop` settle animation plays when clusters are rebuilt
  after a zoom change, and respects `prefers-reduced-motion` through the
  existing global override.
- Cluster activation still calls `flyTo` to the supercluster expansion zoom.
  Verified 3 → 7 on desktop and 1 → 2 on mobile.
- Selected markers and nearby markers are still partitioned out of clustering
  and keep their `is-selected` / `is-nearby` rings; the detail link continues to
  resolve the selected point.

## 5. Accessibility and keyboard

- Map container now receives `aria-label` ("Disaster event map, Global scope"
  etc.) via a `MapAccessibility` bridge. `react-leaflet` only forwards
  `className`, `id` and `style` to the container, so the previously passed
  attribute never reached the DOM.
- Legend toggle is a real button with a visible focus ring; markers and clusters
  remain keyboard-activatable (Enter/Space) as before.

## 6. Preserved behaviour

No logic changes to: hazard layer toggles, Current/Stale/All freshness filters,
regional shortcuts and bbox scope loading, loaded-records search, nearby
distance calculations, selected-event detail drawer, Stage 1 live refresh,
Stage 2 detail/source links/sharing, or Showcase restrictions.

Browser spot checks performed in the same session: region shortcut Asia loaded
its scope, `Reset to world` restored the global view and remains disabled while
already global (existing behaviour), the selected event opened the docked detail
with copy/share actions, and cluster expansion zoomed in.

## 7. Files changed

- `apps/main-web/src/components/MapLegend.tsx` (new)
- `apps/main-web/src/pages/MapPage.tsx`
- `apps/main-web/src/components/MapCanvas.tsx`
- `apps/main-web/src/styles/shell.css`
- `apps/main-web/src/test/entry.ts`
- `apps/main-web/src/mapUi.test.mjs`

No backend, shared contract, database, or other-page changes.

## 8. Verification

Commands (run from `apps/main-web`):

- `npm run typecheck` — passed.
- `npm test` — 204 tests passed, 0 failed (2 new SSR tests for the legend:
  collapsed default, full key content, empty-scope message).
- `npm run build` — passed; `dist/assets/index-ChAT3WlF.css` 95.45 kB,
  `dist/assets/index--bXHr5U-.js` 539.71 kB (existing >500 kB chunk warning,
  unrelated to this pass).

Browser verification: headless Chromium against the running preview stack
(Vite `127.0.0.1:5174`, FastAPI `127.0.0.1:8123`), exact device metrics, no
service restarts.

Scenarios covered at 1440×900:

1. Global default, legend collapsed.
2. Zoom out to minimum — zoom-out disabled, tiles cover the container, top and
   bottom of the stage checked.
3. Intermediate zoom (5).
4. Maximum practical zoom (18) — zoom-in disabled.
5. Region shortcut (Asia) then `Reset to world` — global zoom restored.
6. Legend open (300 × 325, top-right).
7. Selected event with legend open — legend inside the map column, detail
   docked separately.
8. Selected event with legend closed.
9. Cluster activation — expansion zoom applied.

Scenarios covered at 390×844:

1. Global default, legend collapsed, no horizontal overflow
   (`scrollWidth` 390).
2. Minimum zoom — zoom-out disabled, tiles cover the map.
3. Legend open (272 × 220 body, inside the map).
4. Cluster activation (1 → 2).
5. Selected event with the detail sheet and legend open — panel stays within
   the shortened map height.
6. Width 1100 and 1440 selected-event layout probes for the legend/detail
   offsets.

Screenshots are under `artifacts/phase-1c2-stage3-polish/`:

- `before-desktop.png`, `before-desktop-minzoom.png`, `before-mobile.png`
- `after/desktop/01-default.png` … `11-mid-desktop-selected.png`
- `after/mobile/01-default.png` … `05-selected-legend-open.png`

## 9. Limitations

- Verification was automated Chromium with emulated viewports; it is not a
  screen-reader or physical-device audit.
- Basemap imagery depends on OpenStreetMap network availability; no provider or
  cache behaviour changed.
- The display cap for plotted markers and the loaded-records-only search are
  unchanged.
- This is a demo-grade map surface; nothing here makes the application
  production-ready or validates provider data accuracy.
