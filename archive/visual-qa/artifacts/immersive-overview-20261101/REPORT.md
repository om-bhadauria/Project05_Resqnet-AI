# Immersive Overview Redesign — implementation and verification

Date: 2026-11-01
Workspace: `E:\project\RESQNET-AI`
Scope: replace the KPI-card Overview with a map-first 3D globe landing experience
shared with the advanced Global Disaster Map.

## Result

The Overview is now a single full-viewport MapLibre globe. The old sidebar,
KPI cards, embedded mini-map, and permanent events panel are no longer rendered
on `/overview`.

## Root-cause audit: stale Overview screenshot

A screenshot showing the old sidebar/KPI/embedded-map Overview was traced to a
browser document loaded before the preview switched builds, not to the current
source, build, route, or server.

- Port 5190 is PID 16576: `vite preview --outDir dist-immersive --host
  127.0.0.1 --port 5190 --strictPort`, launched from
  `E:\project\RESQNET-AI\apps\main-web`.
- The served `/` bytes are identical to
  `apps/main-web/dist-immersive/index.html` (SHA-256
  `ce3b3710f7f5a2d2429058c2f95af9aba62d52bcd2b58bf2572ae2e7cda79c1f`), and the
  served entry bundle is byte-identical to
  `dist-immersive/assets/index-DSiFrhMZ.js`.
- That bundle contains `rq-ov-immersive` and `setProjection`, and contains no
  `rq-ov-kpi` or KPI-card classes. `dist/index.html` also already points at an
  immersive build; no current build contains the old KPI Overview.
- `/overview` is a hash route handled client-side; `RootApp.tsx` imports
  `pages/OverviewPage` and passes `immersive={route.path === "/overview"}`.
- A long-lived Chrome target observed earlier in this session was still
  executing the pre-switch bundle (`assets/index-C5B5M8g2.js`) with
  `sidebar: true` and `toolbar: false` while the server was returning the new
  bundle. That is the exact stale-document condition behind the reported
  screenshot. A fresh target immediately rendered the globe.
- The same plain URL was then loaded in a brand-new Chrome process with an
  empty profile and in the interactive in-app browser. Both render the
  immersive globe. No service worker is registered
  (`navigator.serviceWorker.controller === "none"`), and the source contains no
  service-worker registration.
- `Cache-Control: no-cache` on `/` means a reload revalidates the HTML, but an
  already-running document does not reload on hash-only navigation, so the tab
  can keep showing the old bundle indefinitely.

No source or preview-configuration change was required. The safe, verified
fix is to open a new document URL (or hard-reload the old tab):

- `http://localhost:5190/?build=DSiFrhMZ#/overview` (distinct origin, already
  allowed by backend CORS, verified live with 600 matching records)
- `http://127.0.0.1:5190/?build=DSiFrhMZ#/overview`

Evidence files: `00-exact-url-clean-profile.png`,
`00-cachebusted-5190.png`, `00-localhost-5190-live.png`,
`00-exact-url-in-app-browser.png`.

Evidence captured in this directory:

- `01-desktop-1440-initial-clean-globe.png` — landing state, zero markers
- `02-toolbar-detail.png` — floating left rail
- `03-dock-detail.png` — floating bottom dock
- `04-desktop-1440-zoomed-records.png` — clusters after zoom, real records
- `05-desktop-1440-panel-open-event.png` — selected record in context panel
- `06-desktop-1440-panel-closed.png` — panel dismissed
- `07-desktop-1440-search-flyout.png` — search over loaded records
- `08-desktop-1440-global-disaster-map.png` — advanced map, same engine
- `09-desktop-1440-legacy-alias.png` — `/geospatial` compatibility alias
- `10-tablet-1024-overview.png` — 1024×768
- `11-mobile-390-overview.png` — 390×844
- `12-mobile-390-toolbar-flyout.png` — mobile AOI/panel flyout
- `13-showcase-1440-offline-overview.png` — offline showcase guard
- `14-showcase-1440-offline-global-map.png` — offline advanced map
- `verification.json` — measured DOM/network state for every capture

## Visual refinement: larger globe, centered rail (2026-11-01)

This refinement only changes the landing camera zoom and the position of the
existing floating rail. It does not touch routes, providers, event data,
backend APIs, marker thresholds, the dock, or the shared map engine.

### Camera

- `OVERVIEW_ZOOM` changed from `1.35` to `1.98` (desktop/tablet landing).
- `overviewLandingZoom(width, height)` in `src/lib/overview.ts` converts a
  viewport-fitting globe diameter back to zoom using the measured MapLibre
  curve (387 px at z1.35, 693 px at z2.35, ~1.79x per zoom):
  - width ≤ 860: target diameter = `width - 24`, height cap `0.55*h`
  - width 861–1199: height cap `0.66*h`
  - width ≥ 1200: height cap `0.62*h`
  - clamped to `0.9 … 2.13`, always below the `2.35` marker threshold.
- `OverviewPage` computes this once from `window.innerWidth/innerHeight` and
  passes it as `initialZoom`; the landing center, pitch, and bearing are
  unchanged, so Asia/India still faces the camera.
- Measured rendered disc at 1440×900: **387 → 563 px (+45.5%)**; the sphere is
  fully visible (top 167, bottom 729). At 1024×768: 380 → 496 px (+30.5%,
  height-constrained). At 768×1024: 575 px. At 390×844 the disc is 360 px
  instead of 382 px: the previous phone globe already filled 98% of the width,
  so a further increase would clip; the responsive width cap keeps it fully
  visible with margins.

### Rail CSS

```css
@media (min-width: 861px) {
  .rq-ov-toolbar {
    top: 50%;
    transform: translateY(-50%);
    min-height: min(72vh, 760px);
    max-height: calc(100% - 128px);
    justify-content: space-between;
  }
}
```

- 1440×900: rail is 46×648 at y=126 → **14.0%** top and bottom breathing room.
- 1024×768: rail is 46×553 at y=108 → **14.1%** top and bottom.
- Below 861 px the rail stays the compact top-anchored version (42×331 at
  390×844) so it does not sit over the globe and flyouts keep their room.
- The bottom dock is unchanged: 762×42 at y=844 on desktop, 195×131 on mobile.

### Clearance (desktop, 1440×900)

- Globe bounds 437…999 × 167…729; rail right edge 60; dock top 844; open
  contextual panel left edge 1042 → 43 px gap to the globe.
- No horizontal overflow; no sidebar, header, footer, or KPI nodes.
- Landing telemetry `z 2.0 · 600 matching`, `markersVisible=false`.
- Dock zoom-in → `z 3.0` with markers enabled; reset → `z 2.0`, markers hidden.
- Search flyout 340×135 at (68,127), fully on screen; drag rotates the globe.
- Zero console errors, zero failed requests.

### Evidence

Before: `refine-20261101/before-desktop-1440x900.png`,
`before-desktop-1440x900-panel-open.png`, `before-tablet-1024x768.png`,
`before-mobile-390x844.png`.

After: `refine-20261101/after-desktop-1440x900.png`,
`after-desktop-1440x900-panel-open.png`, `after-desktop-zoomed.png`,
`after-desktop-reset.png`, `after-desktop-search.png`,
`after-desktop-rotated.png`, `after-tablet-1024x768.png`,
`after-tablet-768x1024.png`, `after-mobile-390x844.png`, and
`after-showcase-offline-1440x900.png`.

- Live preview `http://localhost:5190/?build=JVMWd1cR#/overview` serves
  `dist-immersive` (`index-JVMWd1cR.js`, index.html SHA-256
  `494ab22d…ef97a`).
- Showcase rebuild `dist-immersive-showcase` (`index-C-kTtzeQ.js`) still
  renders 0 canvases, 0 `/api/` requests, and 0 tile requests.
- `npm test`: 224 passed. `npm run typecheck`: passed.

Limitations of this refinement: the landing zoom is computed at mount, so a
live viewport resize does not re-fit the camera; portrait tablets and phones
intentionally keep the compact top-anchored rail; and on ≤1024 px the
contextual panel (an overlay) can cover the globe's right edge when opened,
while at 1440×900 it clears the globe completely.

## Source changes

New:

- `apps/main-web/src/pages/OverviewPage.tsx` — immersive Overview page
- `apps/main-web/src/styles/overview.css` — floating chrome, globe stage,
  panel, responsive rules
- `apps/main-web/src/lib/overview.ts` — landing camera constants, UTC date
  options, marker/filter helpers
- `apps/main-web/src/overview.test.mjs` — landing camera, date option, filter
  tests

Modified:

- `apps/main-web/src/components/GeospatialMap.tsx`
  - opt-in `projection`, `initialCenter/Zoom/Pitch/Bearing`, `markerMinZoom`,
    `showBuiltinControls`, `apiRef`
  - real `map.setProjection({ type: "globe" })` and `setSky()` applied after
    `style.load`; failure is surfaced through `data-projection-error`
  - marker threshold hides clusters/individual records below zoom 2.35 while
    keeping selected/context highlights visible
  - fixed duplicated highlight rows when nearby records were also selected
- `apps/main-web/src/components/AppShell.tsx` — `immersive` mode that omits
  sidebar/header/footer and keeps skip link + toast
- `apps/main-web/src/styles/shell.css` — single-column 100dvh immersive shell
- `apps/main-web/src/RootApp.tsx` — `/map` and `/geospatial` both render the
  shared engine; `/geospatial` passes `variant="legacy"`; `/overview` uses the
  immersive shell; offline/not-found copy updated
- `apps/main-web/src/pages/GeospatialPage.tsx` — global vs legacy variant,
  "Globe view" links back to `/overview`, B1 panel copy retained
- `apps/main-web/src/lib/nav.ts` — `/geospatial` removed from primary nav;
  enabled paths narrowed to `/overview`, `/map`, `/events`, `/sources`
- `apps/main-web/src/components/ConnectionPanel.tsx` — offline copy no longer
  presents the B1 workspace as a primary page
- `apps/main-web/src/test/entry.ts` — exports the overview helpers
- `apps/main-web/src/nav.test.mjs` — updated nav/routing expectations
- `apps/main-web/package.json` — runs `overview.test.mjs`

Generated build output (not source):

- `apps/main-web/dist-immersive/` — live build against
  `http://127.0.0.1:8130/api/v1`
- `apps/main-web/dist-immersive-showcase/` — offline showcase build

## Delivered behavior

- Landing is an actual MapLibre globe (`data-projection-active="globe"`), with
  the Asia/India face toward the camera, not a flat map styled as a sphere.
- Satellite is the default basemap; Default (OSM) and Terrain remain available.
- Zero disaster markers at landing (`data-markers-visible="false"`, z 1.4).
  Clusters appear at regional zoom (z 2.4), individual records deeper.
- No sidebar, no header, no footer, no KPI cards (`kpiCards: 0` on all sizes).
- Left rail is 46×358 px at 1440×900, 42×331 px at 390×844 — never full height.
  It groups navigation, search, AOI/panel tools, and the module list, with
  tooltips and `aria-expanded`/`aria-controls`.
- Bottom dock is a floating pill (762×42 px desktop) with basemap segmented
  control, hazard filter, UTC date, layer visibility, AOI rectangle/polygon/
  clear, zoom, bearing/pitch reset, and globe reset.
- Context panel starts closed. It opens on record selection with provider,
  timestamps, freshness, verification state, and impact context; it closes
  without losing the selected record.
- Search focuses a loaded region/country/place and reveals its records
  (verified: z 4.1 after choosing India; markers visible).
- Hazard and date filters operate on loaded provider occurrence timestamps and
  never relabel stale records as current.
- `/map` keeps the advanced exploration workspace on the same `GeospatialMap`
  engine with its AOI, filters, detail panel, and legend. `/geospatial` still
  resolves as a compatibility alias titled "Reference map workspace".
- Live and Showcase build modes are preserved. Showcase starts no MapLibre
  canvas, requests no `/api/` or tile URLs, and states that no imagery or
  records are simulated.
- All controls now retain accessible names on mobile, where dock labels are
  visually hidden.

## Verification

- `npm test` (apps/main-web): 222 passed, 0 failed.
- `npm run typecheck`: passed.
- Live build: passed; Showcase build: passed.
- Backend regression: 215 passed, 1 failed, 3 skipped. The single failure is
  the known time-dependent freshness assertion in
  `backend/tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health`
  (`stale` vs `current`); no backend code was changed.
- Browser run (isolated headless Chrome context, 1440×900 / 1024×768 / 390×844):
  - zero console errors and zero failed requests at every step
  - no horizontal overflow on desktop, tablet, or mobile
  - no `sidebar`, `header`, `footer`, or KPI nodes on `/overview`
  - projection active: `globe`; advanced map: `mercator`
  - Showcase: 0 canvas, 0 API requests, 0 tile requests

## Runtime used for inspection

- Backend: `http://127.0.0.1:8130` (PID 12920, pre-existing isolated instance)
- Live preview: `http://127.0.0.1:5190` (PID 16576, `dist-immersive`)
- Showcase preview: `http://127.0.0.1:5193` (PID 20652,
  `dist-immersive-showcase`)

These previews were started for this task and left running for inspection.

## Known limitations

- Satellite is the keyless NASA GIBS Blue Marble shaded-relief mosaic (z8).
  It is genuinely global and licensed for this use, but it is static and
  visibly soft above roughly z5; it is not live imagery and does not support
  street-level inspection.
- MapTiler imagery is still not integrated: no API key is configured and its
  pricing/licensing/usage terms have not been approved. The UI does not imply
  otherwise.
- OSM streets (z19) and AWS Terrarium terrain (z15) are keyless community
  services without an SLA.
- The globe is locked while below the marker threshold, so a selected or
  searched record is always shown with its highlight even when general markers
  are hidden; no records are fabricated at landing.
- The legacy `/geospatial` route remains reachable but is no longer a primary
  navigation entry, as requested.
- The production bundle warns about a >500 kB chunk; this is the shared
  MapLibre/React bundle, not a correctness failure.

## Preservation

No database schema or records, existing screenshots, reports, APKs, contracts,
or backend code were modified or deleted. No Git staging, commit, push, reset,
or checkout was performed. Generated evidence was written additively to
`artifacts/immersive-overview-20261101/`.
