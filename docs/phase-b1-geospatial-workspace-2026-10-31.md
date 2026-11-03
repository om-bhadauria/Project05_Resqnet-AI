# Phase B1 — Geospatial Workspace Foundation

Date: 2026-10-31
Status: implemented and browser-verified against an isolated backend and production build
Scope: the new `#/geospatial` workspace in `apps/main-web`. The existing `#/map` route remains in place and unchanged apart from a shared copy correction. No backend schema, ingestion, refresh, notification, database, or rescue-dispatch changes. Flood detection and later phases were not started.

## 1. Summary

Phase B1 adds a second, MapLibre-based geospatial workspace without replacing the existing Leaflet Global Disaster Map. The new route implements the approved TerraQuery-inspired layout, three keyless basemaps, event rendering and clustering, AOI rectangle/polygon drawing, hazard and freshness filtering, loaded-record search, selected-event detail, and responsive panel behaviour.

Approved decisions implemented:

1. **MapLibre GL JS** renders the new workspace (`maplibre-gl@6.16.0`).
2. **`#/geospatial` is a new route.** `#/map` is still the classic Leaflet map and remains linked from both navigation and the workspace header ("Classic map").
3. **NASA GIBS** is available as a development/demo satellite option and is labelled as a static Blue Marble reference composite, not live or event imagery. It is not presented as a high-resolution commercial basemap.
4. **MapTiler Satellite is not integrated.** No API key, plan, pricing, licensing, attribution or usage-limit approval exists, so the workspace states that explicitly instead of showing a mocked provider.
5. **Copernicus Data Space is not used in B1.** No frontend credential or endpoint was added; future Sentinel work remains server-side.
6. **Layout** is a compact left rail, maximum-space map, collapsible right intelligence panel, minimal top telemetry, and a horizontal bottom dock.
7. **Default, Satellite and Terrain** styles, AOI rectangle/polygon drawing, and existing event-map functionality are implemented.
8. **Existing behaviour and contracts are preserved**: Live/Showcase separation, event scope queries, search, hazard filters, clustering, detail, shareable links, and nearby records.

No fabricated imagery, analysis, confidence score, telemetry, or flood result is rendered in B1. Every basemap carries source, freshness, and limitation copy.

## 2. What changed

### 2.1 Workspace shell and routing

- `RootApp.tsx` lazily loads `GeospatialPage`, parses `event`, `basemap`, and `panel` query parameters, and keeps the existing route handling for every other page.
- `nav.ts` adds "Geospatial Workspace" as a top-level Monitoring & Intelligence destination; "Global Disaster Map" keeps the classic map.
- The header switches between "Show panel" and "Hide panel", links to "Classic map", and reflects Live/Showcase connection state.
- Panel open/closed state is URL-backed. Reloading a closed-panel URL keeps the panel closed, and the state survives navigation within the hash router.
- Basemap selection is also URL-backed (`basemap=satellite|terrain`); an unknown value falls back to `default`.

### 2.2 Basemaps

One MapLibre style contains every B1 source; switching styles toggles layer visibility instead of replacing the style. Event layers and AOI drawing state therefore survive a basemap switch.

| Basemap | Source | Native zoom | Label in the product |
| --- | --- | --- | --- |
| Default | OpenStreetMap raster tiles | z19 | "Reference street tiles" |
| Satellite | NASA GIBS Blue Marble Shaded Relief and Bathymetry | z8 | "Static NASA Blue Marble reference composite" |
| Terrain | OSM raster + AWS Terrain Tiles (Mapzen Terrarium) hillshade | z15 | "Relief shading is derived from elevation tiles" |

- All three sources are keyless. No secret, token, or provider account is required by the build.
- Attribution is rendered by MapLibre and repeated in a bottom-left honesty strip.
- Zooming past a source's native zoom stretches the reference image; the panel says so instead of implying added detail.
- The MapTiler candidate is described in the panel as not integrated, with the missing pricing/licensing/attribution/quota approval called out.

### 2.3 Event layers and clustering

- Events come from the existing `GET /api/v1/events` contract with the same bbox/limit queries used by the classic map.
- Markers are rendered as MapLibre GeoJSON layers with a Supercluster source (`rq-geospatial-clusters`), preserving counts, expansion zoom, hazard shapes, selected/highlight state, and context markers.
- Cluster bubbles show counts and expand on click; individual markers show hazard and freshness in a tooltip.
- Selecting a marker writes the shareable `event` query parameter and opens the intelligence panel.
- The panel shows plotted/in-view/matching/unplottable/in-scope counters derived from response metadata and the rendered result set; a zero is only shown when the server reported zero.
- Hazard filters and the Current/Stale/All freshness filter operate on the loaded scope. Excluded counts and descriptions are computed from the active filter, not hardcoded to stale records.
- The selected event can be outside the current filters; it is then marked as a context marker and labelled as outside the filters rather than silently added to counts.
- An empty result state explains that no loaded record matches the filters; it does not substitute a sample event.

### 2.4 AOI drawing and editing

- Terra Draw (`terra-draw@1.39.0`) with the MapLibre adapter (`terra-draw-maplibre-gl-adapter@1.5.0`).
- Rectangle is click–move–click; polygon is click vertices and finish with Enter. Escape cancels drawing and returns to select mode. Map drag/rotate is disabled only while a draw mode is active.
- Validation rejects malformed rings, unclosed rings, self-intersections, too many vertices (`AOI_MAX_VERTICES = 500`), antimeridian crossings, out-of-range coordinates, and degenerate area (`< 0.0001 km²`).
- The AOI summary reports shape, geodesic area, corner count, bounds, and centre. The area is a spherical geodesic estimate, not an official area measurement.
- Session-only by design: the AOI is never sent to the backend, never saved, and never presented as an analysis result, flood extent, or evidence.
- Polygons support corner drag, midpoint insertion, and coordinate deletion in select mode.
- Rectangles support whole-shape drag ("Move area"). Corner handles were deliberately not enabled: Terra Draw's rectangle select flags would allow arbitrary geometry that could no longer honestly be labelled a rectangle. The button and tooltip now say "Move area" instead of "Edit corners".
- A drawing that fails validation is removed, the previous AOI is cleared, and a specific reason is shown.

### 2.5 Intelligence panel, search, and detail

- Right panel sections: loaded-record scope, active basemap, area of interest, hazard layers, legend, selected event, and a footer of B1 limitations.
- Search remains loaded-record only: regions, loaded country/place attributes, and loaded event titles. It is explicitly not a gazetteer and performs no external geocoding.
- Selecting a search result fits the documented region bbox (maximum zoom 8 for the workspace) or focuses the selected event. The Asia envelope is tall (11°S–82°N), so its fitted zoom is low by design; the panel describes the envelope rather than implying a political border.
- Selected-event detail reuses the Stage 2 `MapDetailPanel`/`EventDetail` components: provider status, verification state, hazard category, coordinates, provider links, nearby loaded records, share actions, and the stable event id.
- The nearby list is distance-sorted from the selected point, labelled as loaded records only, and marks records hidden by the current filters instead of implying they do not exist.
- Legend and keyboard note state plainly that canvas markers are not individually tabbable in B1; search is the keyboard path.

### 2.6 Responsive layout

- At 1440×900 the map occupies the full space between the left rail and the open panel; telemetry remains compact.
- At 1024×768 the panel narrows and the map remains usable with no horizontal page overflow.
- At 390×844 the panel becomes a full overlay, the dock wraps, and the rail stays 40px wide per tool. Closing the panel restores the map width.
- The bottom dock keeps the region shortcuts, search, freshness chips, reload, and world reset. Its popup is not clipped by the dock.

### 2.7 Live and Showcase

- Live mode loads the same API data as the classic map and labels each record with source, freshness, and verification status.
- Showcase mode renders an offline guard instead of a canvas: no MapLibre instance, no tiles, no backend requests, no simulated event markers. Copy explains that nothing is loaded or simulated.
- The showcase build was verified separately on port 5181 while the Live build ran on 5180.

## 3. Files

New:

- `apps/main-web/src/pages/GeospatialPage.tsx` — workspace shell, scope queries, filters, search, panel, detail, AOI state.
- `apps/main-web/src/components/GeospatialMap.tsx` — MapLibre init, layers, clustering, Terra Draw, basemap switching, telemetry, map events.
- `apps/main-web/src/components/geospatialMapIcons.ts` — hazard glyph and marker image generation.
- `apps/main-web/src/lib/geospatial.ts` — basemap and AOI types, validation, geodesic area, bounds, formatting, URL state.
- `apps/main-web/src/lib/geospatialStyle.ts` — single MapLibre style with toggleable basemap layers and attribution.
- `apps/main-web/src/styles/geospatial.css` — workspace layout, rail, panel, dock, telemetry, responsive rules.
- `apps/main-web/src/geospatial.test.mjs` — 12 deterministic tests for basemaps, AOI, URL state, formatting, style sources, and layer toggling.
- `docs/phase-b1-geospatial-workspace-2026-10-31.md` — this report.

Modified:

- `apps/main-web/src/RootApp.tsx` — lazy route, query parsing, workspace navigation callback.
- `apps/main-web/src/lib/nav.ts` — workspace destination and title.
- `apps/main-web/src/lib/viewModel.ts` — `describeExcludedFreshness` helper.
- `apps/main-web/src/viewModel.test.mjs` — filter-aware exclusion copy test.
- `apps/main-web/src/pages/MapPage.tsx` — uses the same exclusion helper; no layout or map-stack change.
- `apps/main-web/package.json`, `apps/main-web/package-lock.json` — pinned MapLibre, Terra Draw, and adapter dependencies.

No backend, migration, shared contract, ingestion, or Flutter files were changed in B1.

## 4. Data semantics and safety

- Basemaps are reference context. Satellite and terrain are never described as current conditions, flood extent, damage assessment, or analysis output.
- Events remain provider-reported **point** records; the UI repeats that they are not affected-area footprints.
- Verification status, freshness, and hazard category stay separate. No confidence score or risk prediction is added.
- The AOI is drawing context only. It does not filter the event query, score risk, or claim an area is safe or affected.
- No provider key or credential exists in the frontend. MapTiler and Copernicus remain unimplemented and unconfigured.
- No record is invented to fill an empty map, search, or detail panel.
- No database was migrated, seeded, or modified by this phase. Verification used a temporary SQLite file in the OS temp directory.

## 5. Verification

### 5.1 Static and automated checks

Run in `apps/main-web`:

| Command | Result |
| --- | --- |
| `npm test` | 217 tests, 217 pass, 0 fail, 0 skipped (`duration_ms` ≈ 2.8s) |
| `npm run typecheck` | clean (`tsc --noEmit`, strict config) |
| `VITE_API_BASE_URL=http://127.0.0.1:8120/api/v1 npm run build` | success in 4.23s |

Production build output:

```text
dist/index.html                                  0.64 kB │ gzip:   0.38 kB
dist/assets/maplibre-gl-worker-CMkqA50c.mjs    519.37 kB
dist/assets/GeospatialPage-DScl8tgn.css         88.50 kB │ gzip:  13.56 kB
dist/assets/index-ChAT3WlF.css                  95.45 kB │ gzip:  20.03 kB
dist/assets/index-CI2WyVSW.js                  547.90 kB │ gzip: 165.41 kB
dist/assets/GeospatialPage-DZ9_CszB.js       1,257.29 kB │ gzip: 338.92 kB
```

Vite warns that chunks exceed 500 kB. The workspace is a lazy route, so this cost is not paid by other pages; no manual chunk split was added in B1.

New tests cover:

- Three keyless basemaps in stable order and the static-composite description.
- Unknown `basemap` fallback and validated `panel` state with unrelated query keys preserved.
- Rectangle and polygon construction, closure, geodesic area, bounds, corner count.
- Rejection of unclosed, self-intersecting, tiny, antimeridian-crossing, and out-of-range AOIs.
- GeoJSON conversion without altitude and rejection of malformed shapes.
- Telemetry formatting for coordinates, zoom, area, and bounds.
- Style sources contain only the three keyless basemaps.
- Layer toggling changes visibility without replacing the style.

Also added: excluded-freshness copy follows the active filter on both `/geospatial` and `/map`.

### 5.2 Isolated environment

- Temporary SQLite database: `%TEMP%\resqnet-b1-20261031\resqnet-b1.db`.
- Backend: `127.0.0.1:8120` (uvicorn, isolated DB).
- Production preview: `127.0.0.1:5180` (built with `VITE_API_BASE_URL=http://127.0.0.1:8120/api/v1`).
- Showcase preview: `127.0.0.1:5181` (offline build).
- Headless Chrome with CDP on `127.0.0.1:9333`, viewport set per capture session.

No existing service was stopped or restarted. All ports above were started for this phase.

### 5.3 Browser verification

Verified at 1440×900 unless stated otherwise:

- **Default workspace:** MapLibre canvas, 90 plotted / 35 in view / 90 matching / 8 unplottable / 446 in scope at capture time; panel and dock render without overflow.
- **Basemaps:** satellite composite and terrain hillshade render, attribution swaps, event and AOI layers stay intact; explanatory copy matches the active basemap.
- **Cluster:** clicking a 16-record cluster at global zoom expands to smaller clusters; sidebar and telemetry update; no console errors.
- **Search:** typing "Alaska" lists loaded places/events only; selecting a place fits the documented bbox; the panel says it is not a gazetteer result and no new area was queried.
- **Deep link:** `#/geospatial?event=<uuid>` opens the selected event detail with stable id, provider status, coordinates, and nearby loaded records.
- **Marker interaction:** hovering/clicking a plotted marker shows hazard/freshness and can open detail; the classic map marker click is covered separately below.
- **Region scope:** Asia requests `bbox=25.00000,-11.00000,150.00000,82.00000&limit=200`; the panel reports 9 plotted / 24 in scope / 9 current / 15 stale at capture time. The tall envelope explains the low fitted zoom.
- **Freshness filter:** Stale shows only stale records. The warning now reads "9 current records are excluded by the stale filter. Choose All to include them." — not the previous, incorrect "15 stale excluded".
- **Hazard filter:** selecting a hazard category plots only that hazard; counts and legend update; categories with no loaded records are not offered as if available.
- **AOI rectangle:** 1,609,334 km², bounds 12.93°N–22.48°N, 5.17°W–9.16°E; 4 corners; buttons "Move area" / "Clear area".
- **AOI rectangle move:** drag retains `SHAPE Rectangle`, area 1,652,051 km² and new bounds; no reclassification to polygon.
- **AOI polygon:** 1,294,072 km², 4 corners; button "Edit corners" / "Clear area"; corner and midpoint handles visible in select mode.
- **AOI validation:** degenerate/self-intersecting/invalid draws are removed with a reason; Clear removes geometry and summary.
- **Panel state:** closing the panel hides it and resizes the map; reloading keeps it closed (`panel=closed`); "Show panel" restores it.
- **1024×768:** panel and map fit; no horizontal page overflow.
- **390×844:** panel is a full overlay, dock wraps to two rows, rail tools remain 40px tall; no horizontal overflow.
- **Classic map regression (`#/map`):** Leaflet canvas, 13 markers, scope/stat copy, marker click opens detail, hash becomes `#/map?event=5dd163e6-6567-4495-a03a-be0c5e7a029f`, no console errors, no horizontal overflow.
- **Showcase:** no MapLibre canvas, no Leaflet, no backend or tile requests; offline copy states that no event data is loaded or simulated.
- **Console/network:** final Live sweeps recorded zero console errors/exceptions and zero non-canceled failed requests on both `#/geospatial` and `#/map`.

### 5.4 Defects found and fixed during B1 verification

1. **Freshness exclusion copy was wrong under the Stale filter.** The UI hardcoded stale + unknown as excluded even when stale records were the ones included. Replaced with `describeExcludedFreshness()` and tests; applied to both routes.
2. **Moving a rectangle changed its label to "Polygon".** Terra Draw emits `finish` for select-mode edits; the handler reclassified the feature. Fixed by ignoring any `finish` whose `context.action !== "draw"`. Verified: move retains `Rectangle` and updates area/bounds.
3. **Rectangle "Edit corners" promised handles that do not exist.** Select-mode rectangle flags are move-only. UI copy and rail tooltip now say "Move area" / explain whole-shape drag, rather than enabling geometry that would be mislabelled.

### 5.5 Screenshots

All are in [`artifacts/phase-b1/`](../artifacts/phase-b1/). Final captures are 1440×900 unless noted.

| File | Evidence |
| --- | --- |
| `01-geospatial-1440-default.png` | Default workspace, panel open, dock, telemetry |
| `02-geospatial-1440-satellite.png` | NASA GIBS satellite reference + limitation copy |
| `03-geospatial-1440-terrain.png` | Terrain hillshade + limitation copy |
| `04-geospatial-1440-aoi-rectangle.png` | Valid rectangle AOI, area/bounds/corners |
| `05-geospatial-1440-aoi-edit.png` | Rectangle moved; shape and area updated |
| `06-geospatial-1440-aoi-polygon.png` | Polygon AOI and summary |
| `06b-polygon-edit.png` | Polygon select mode with corner/midpoint handles |
| `07-geospatial-1440-event-detail.png` | Deep-linked event detail, identity, location, nearby records |
| `08-geospatial-1440-cluster-zoom.png` | Cluster expanded after click |
| `09-geospatial-1440-search.png` | Loaded-record search results |
| `10-geospatial-1440-search-focus.png` | Search focus on Alaska with "2 in view" and honest note |
| `11-geospatial-1440-alaska-marker.png` | Alaska extent after focus |
| `12-geospatial-1440-marker-click.png` | Marker hover/selection tooltip |
| `13-geospatial-1440-panel-closed.png` | Panel closed, full-width map |
| `14-geospatial-1440-panel-closed-persisted.png` | Closed state retained after reload |
| `15-geospatial-1440-asia-scope.png` | Asia bbox scope and counts |
| `16-geospatial-1440-freshness-stale.png` | Stale filter and corrected exclusion copy |
| `17-geospatial-1440-hazard-filter.png` | Hazard-filtered events |
| `18-geospatial-1024-panel-open.png` | 1024×768 layout |
| `19-geospatial-390-panel-open.png` | 390×844 panel overlay |
| `20-geospatial-390-panel-closed.png` | 390×844 panel closed |
| `21-classic-map-regression.png` | Retained Leaflet `#/map` with detail open |
| `22-showcase-geospatial-offline.png` | Showcase offline guard, no canvas |

Debug captures from the AOI investigation (`04b`, `05a`–`05e`) are retained but are not part of the final evidence set.

## 6. Route parity

| Capability | `#/map` (classic) | `#/geospatial` (B1) |
| --- | --- | --- |
| Retained and reachable | Yes | Yes |
| Renderer | Leaflet + react-leaflet | MapLibre GL JS |
| Basemap | OSM raster | OSM / GIBS satellite / terrain hillshade |
| Event points, clustering | Yes | Yes |
| Region scope and counts | Yes | Yes |
| Hazard and freshness filters | Yes | Yes |
| Loaded-record search | Yes | Yes |
| Selected detail, nearby records, share links | Yes | Yes |
| AOI drawing | No | Rectangle and polygon |
| URL-backed panel state | No | Yes |
| Showcase offline guard | Yes | Yes |

The classic route is intentionally not removed. B1 does not claim that the new workspace has replaced it for all production uses.

## 7. Provider limitations and unresolved prerequisites

- **MapTiler Satellite not integrated.** Requires a restricted public key, agreed plan, quota, pricing, attribution, and key-ownership review before production use. The UI states this rather than showing a disabled fake control.
- **NASA GIBS is a static reference composite.** Native level 8; zooming beyond it stretches pixels. It is not daily imagery, Sentinel-1/2, flood extent, or damage assessment.
- **OSM public tile server is a development/demo dependency.** It has no production SLA. A contracted raster/vector provider is required before production traffic.
- **AWS Terrarium terrain tiles** are keyless and capped at z15. Hillshade is visual context, not elevation analysis.
- **Copernicus Data Space** remains server-side and unused in B1. No credentials or calls exist in the frontend.
- **No imagery licensing review** has been completed for any production basemap.
- AOI area is a spherical estimate for drawing context, not an official measurement.
- Canvas markers are not individually tabbable. Keyboard access is through loaded-record search in B1.

## 8. Known limitations and unfinished work

- Rectangle AOI is move-only; corner resizing is not exposed because Terra Draw's rectangle select flags would allow non-rectangular geometry that the UI could not honestly call a rectangle.
- A deep-linked `?event=` selection opens detail but does not auto-pan the map to the point. Search selection does focus the map.
- No real mobile hardware or touch-device test was performed; responsive evidence is Chromium device emulation at 1024×768 and 390×844.
- No automated end-to-end suite was committed. Browser verification used temporary CDP scripts outside the repository.
- The MapLibre workspace chunk is 1.26 MB (338.92 kB gzip) plus a 519 kB worker. The lazy route isolates the cost, but further splitting or a production tile/style strategy is not done.
- The AOI does not filter events, query the backend, or produce analysis. Later-phase hazard footprints, Sentinel analysis, and flood detection were intentionally not started.
- No production basemap key management, rate limiting for third-party tiles, or offline tile cache exists.
- The classic `/map` remains the fallback and was only regression-tested, not extended.

## 9. Next authorized step

Await approval for a later phase before changing providers, adding analysis, or retiring the classic map. The natural B2 follow-ups are a production basemap decision (provider, key ownership, quota, attribution, licensing), rectangle corner editing with an honest shape model, and AOI-to-event filtering — none of which are implemented here.
