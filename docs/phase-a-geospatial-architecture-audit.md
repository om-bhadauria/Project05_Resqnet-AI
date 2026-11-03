# RESQNET-AI — Phase A: Geospatial Architecture Audit

**Date:** 2026-10-31  
**Status:** Read-only audit and implementation planning. No application source, tests, database, migration, configuration or dependency was modified.  
**Scope:** Existing map and application architecture; renderer comparison; satellite basemap strategy; TerraQuery-inspired workspace design; satellite imagery pipeline; first flood-intelligence pipeline; required API/backend changes; licensing and technical risks; phased roadmap.

---

## 1. Executive summary

RESQNET-AI today is a working disaster-event ingestion and presentation product, not yet a geospatial intelligence platform. Its strongest assets are the provider-isolated ingestion pipeline, canonical event/provenance model, freshness handling, and a functional Leaflet map with clustering, filters, shareable event detail, and Live/Showcase separation. Its map is nevertheless a raster OpenStreetMap view inside a page layout. It has no satellite basemap, terrain, imagery catalog, AOI workflow, imagery comparison, flood extent, exposure analysis, or analysis-job infrastructure.

The recommended target is **Option B: migrate the map rendering layer to MapLibre GL JS**, staged behind a separate workspace route so the current map remains available until parity is proven. MapLibre is the better fit for the stated product direction because the requirements are not merely "more basemaps"; they are a map-first workspace with style switching, GPU-rendered raster/vector layers, terrain, dual-view imagery, large event datasets, and custom analysis overlays. Leaflet can approximate several of these with plugins and custom code, but it would accumulate plugin coupling and DOM-marker limits while still lacking native terrain and a first-class style/layer model.

The recommended satellite strategy is provider-agnostic:

- **Development and offline-safe fallback:** NASA GIBS WMTS, which is keyless and public, with explicit coarse-resolution and latency labeling.
- **Production satellite basemap (subject to plan and legal review):** MapTiler Satellite, built from Sentinel-2 at 10 m, accessible with a domain-restricted public key; the free tier is limited and requires attribution/logo, and paid plans should be budgeted.
- **Analysis imagery:** Copernicus Data Space Ecosystem (CDSE) Sentinel-1 and Sentinel-2, accessed **server-side only** with OAuth2 and quotas.
- **Esri World Imagery and EOX Sentinel-2 cloudless are not assumed to be free production sources.** Esri's public tile endpoint is license-constrained, and EOX cloudless is non-commercial without a commercial license. Both require a license decision before use.
- **Never place CDSE credentials or other server secrets in the frontend.** A MapTiler public key is acceptable only as a restricted, non-secret client key.

The **exact first implementation stage** recommended for approval is:

> **Phase B1 — Geospatial Workspace Foundation:** add MapLibre GL JS, a full-bleed five-region workspace at a new `/geospatial` route, default/satellite/terrain basemap switching, AOI draw/edit/clear, event-layer parity with the existing map, a collapsible contextual panel, a bottom control dock, real telemetry, responsive/accessibility behavior, and tests. **No imagery catalog, flood processing, analysis jobs, backend migration, alerting, or mobile work in B1.** Keep the existing `/map` untouched until parity is verified.

A rough planning estimate is 10–15 engineering days for B1 and 58–87 engineering days for the full flood-intelligence sequence B1–B5, excluding legal review, provider onboarding, and validation data acquisition. These are estimates, not commitments.

---

## 2. Method, evidence and limits

### 2.1 What was inspected

| Area | Evidence inspected |
|---|---|
| Web map | `apps/main-web/src/components/MapCanvas.tsx`, `MapPage.tsx`, `MapSearch.tsx`, `MapLayers.tsx`, `MapDetailPanel.tsx`, `MapLegend` |
| Web shell/routing | `AppShell.tsx`, `Header.tsx`, `Sidebar.tsx`, `RootApp.tsx`, `lib/nav.ts` |
| Web data modes | `lib/showcase.ts`, `data/AppDataContext.tsx`, `lib/types.ts` |
| Web styling | `styles/shell.css` application frame, map workspace, responsive breakpoints |
| Web dependencies | `apps/main-web/package.json` |
| Backend API | `backend/app/api/routes/` (`events`, `sources`, `refresh`, `risk`, `weather`, `hazards`, `health`, `incidents`, `rescue_tasks`, `auth`) |
| Backend data model | `backend/app/core/models.py`; migrations `20261027_0001` through `20261030_0004` |
| Ingestion | `backend/app/ingestion/` and providers `gdacs.py`, `eonet.py`, `usgs.py` |
| Risk and weather | `backend/app/risk_engine/`, `backend/app/weather/` |
| Contracts | `shared/contracts/*.json` |
| Mobile | `apps/citizen-mobile/lib/` Live/Demo entry points, gateway, transport |
| Documentation | `docs/roadmap.md`, `docs/completion-roadmap-2026-10-31.md` |

### 2.2 What was not done

- No application source, test, database, migration, configuration or dependency was changed.
- No ingestion, migration, or analysis job was run.
- No provider account was created, no credential was used, no imagery was downloaded.
- No service was stopped or restarted; no port was changed.
- No destructive Git operation, staging, commit, push or upload was performed.
- No secrets, tokens, credentials or `.env` values were read or exposed.

### 2.3 Confidence and caveats

Provider terms, quotas and capabilities change. The statements in this report reflect public documentation and search results available on 2026-10-31. **Before implementation, the selected provider's current terms, quotas, attribution requirements, and commercial-use conditions must be re-checked and, where appropriate, reviewed by legal counsel.** Where this report could not verify an exact quota or entitlement, it says so instead of inventing a number.

---

## 3. Existing architecture: what is actually built

### 3.1 Application boundaries

The repository follows a modular monolith pattern:

- `backend/app/api`: FastAPI transport and route composition.
- `backend/app/ingestion`: provider adapters and shared ingestion service.
- `backend/app/events`: event repository, schemas and duplicate candidate logic.
- `backend/app/risk_engine`: rule-based point risk.
- `backend/app/weather`: Open-Meteo adapter, cache and schemas.
- `apps/main-web`: public monitoring and intelligence website.
- `apps/rescue-dashboard`: verifier/operator console.
- `apps/citizen-mobile`: Flutter citizen reporting app (Live and Demo variants).
- `shared/contracts`: versioned JSON Schemas.
- `backend/tests`, `tests`: backend and cross-application tests.

There is no satellite, imagery, AOI, geospatial-analysis or exposure domain yet.

### 3.2 Web application shell and navigation

`AppShell.tsx` renders a persistent left `Sidebar`, a global `Header`, and a scrollable `main` content area inside `.rq-content`. `.rq-content` has `max-width: var(--rq-content-max)` and page padding; it is a document-style layout, not a full-bleed map workspace. The footer carries OSM attribution and data-source links.

`lib/nav.ts` enables exactly four paths: `/overview`, `/map`, `/events`, `/sources`. A disabled `satellite` nav entry and icon exist, but the path is empty and disabled; `nav.test.mjs` asserts that `/satellite` is not a resolved page. Weather, cyclone, earthquake, flood, wildfire, satellite and AI modules are disabled placeholders in navigation.

This matters for the TerraQuery-inspired design: the current shell cannot provide maximum map space while retaining a full sidebar, global header, page padding and footer. A full-bleed workspace needs a dedicated layout decision, not a CSS tweak.

### 3.3 Current map implementation

`MapCanvas.tsx` is a Leaflet 1.9.4 / react-leaflet 5 component:

- `MapContainer` center `[18, 8]`, world zoom 2 (compact zoom 1), max zoom 18.
- `WORLD_MAX_BOUNDS` clamps vertical travel to the Web Mercator limit and permits horizontal wrapping.
- One raster `TileLayer` from `https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`, with `detectRetina` and tile error/load callbacks.
- Custom `L.DivIcon` markers for hazard tone/shape, stale/selected/nearby/context/severity classes.
- `supercluster` clustering via `partitionMarkers`, `createClusterIndex`, and `clusterMapPoints`; selected and nearby markers are excluded from clustering.
- `MapAccessibility` sets `aria-label` directly on the Leaflet container because react-leaflet does not forward arbitrary ARIA attributes.
- `ResizeBridge` invalidates map size on container resize.
- `MapController` handles reset, focus bounds and selected-event fly-to.
- `ViewportBridge` emits viewport bounds on `moveend`.

There is no basemap switcher, satellite source, terrain, vector tile source, drawing tool, heatmap, imagery overlay, timeline, dual view, or custom WebGL layer.

### 3.4 Map page composition

`MapPage.tsx` composes:

1. Page header with eyebrow, title, lede and scope count.
2. Map toolbar with region shortcuts, loaded-record search, reset and reload.
3. Filter bar with freshness chips and hazard-layer multi-select.
4. Scope line with counts, truncation warnings, freshness exclusions, hazard exclusions, selected-context notice and search notice.
5. Map stage containing `MapCanvas`, stats overlay, legend, empty/error/busy states and an optional `MapDetailPanel`.
6. Footnotes about OSM attribution, provider data, bounding rectangles, unplottable records, stale semantics, loaded-scope search, and the absence of an external geocoder.

The map stage is `height: clamp(560px, calc(100vh - 250px), 860px)` and sits inside a bordered panel with toolbar/filterbar/footnotes. This is a strong monitoring page, but it is not a map-first analysis workspace.

### 3.5 Event data loading, freshness and Showcase

`AppDataContext.tsx` loads health, hazards, sources, an event snapshot and refresh status. The snapshot is bounded by `EVENTS_PAGE_SIZE = 200` and `EVENTS_MAX_PAGES = 3`, so at most 600 events are present in the web client. Per-dataset failures degrade the connection mode.

`MapPage.tsx` additionally queries a regional bounding box with `REGION_QUERY_LIMIT = 200`. Backend `GET /events` also caps `limit` at 200.

In Showcase mode (`VITE_SHOWCASE_MODE=true`), the app makes no backend requests, shows offline notices, and does not substitute sample events, statistics or markers. Imagery and analysis must preserve this rule: Showcase must not display invented satellite scenes or flood extents.

### 3.6 Backend API surface relevant to geospatial work

| Route | Current behavior | Geospatial relevance |
|---|---|---|
| `GET /api/v1/events` | Filters hazard, bbox, occurred_from/to, verification_status; limit 1–200 | Point/bbox event read; no geometry query, no imagery |
| `GET /api/v1/events/{id}` | Canonical event + sources + duplicate info | Event context for right panel |
| `GET /api/v1/hazards` | Hazard taxonomy | Layer/filter definitions |
| `GET /api/v1/sources` and `/{id}` | Provider registry, health and counters | Telemetry and attribution |
| `GET /api/v1/ingestion/refresh/*` | Manual refresh jobs, status, progress | Reusable job/progress pattern |
| `GET /api/v1/risk/assessments` | Synthetic demo polygons | Demo only; not a flood extent service |
| `GET /api/v1/risk/assessments/point` | Rule-based point risk from weather + incidents | Existing flood heuristic; point-only |
| `GET /api/v1/weather` | Open-Meteo point context | Rainfall context, no gridded raster |
| `GET /api/v1/incidents`, `/rescue-tasks` | Citizen/response workflows | Separate from disaster events |

There is no `/imagery`, `/aois`, `/analyses`, `/flood`, `/exposure` or `/geospatial` route.

### 3.7 Database and migration state

Current tables include organizations, users, incidents, rescue teams, rescue tasks, assignments, audit events, data sources, refresh jobs, disaster events and event source records.

`DisasterEventModel` stores a point (`latitude`, `longitude`) and an optional GeoJSON `geometry` JSON column. `EventSourceRecordModel` stores provider provenance, severity/status, timestamps, raw reference/hash, curated `source_attributes`, and primary flag. There is no PostGIS, no spatial geometry column, no satellite scene table, no AOI table, no analysis job table and no flood extent table.

Migrations are additive: `20261027_0001_initial_schema.py`, `20261030_0002_hazard_neutral_events.py`, `20261030_0003_ingestion_health_and_attributes.py`, `20261030_0004_refresh_jobs.py`. The next geospatial migration would be `0005` or later, only after approval.

The event bbox query uses scalar latitude/longitude comparisons, not a spatial index. Events without coordinates cannot be returned by a bounding-box query. This is consistent with the existing UI's warning that unplottable records are counted, never invented.

### 3.8 Ingestion and provenance

GDACS, NASA EONET and USGS adapters normalize into a shared ingestion service. The service isolates provider failures, uses per-record savepoints, performs idempotent upsert by `(source_id, external_event_id)`, hashes normalized content, and records per-provider counters and health. Refresh jobs are manual, single-active, cooldown-bound and recoverable after restart.

EONET can carry LineString and Polygon geometry. The adapter cleans and stores that geometry, but when no valid Point exists it leaves the point latitude/longitude null. The map therefore counts such events as unmapped. **The current map is point-only even though the data model can store line/polygon geometry.** This is an important gap for flood and wildfire footprints.

### 3.9 Existing flood and weather capability

`risk_engine/service.py` implements `flood-rules-v0.1`:

- Current rainfall weight 0.40, forecast rainfall 0.25, incident evidence 0.35.
- Rainfall saturation at 10 mm current and 30 mm forecast.
- Eligible incidents within 2 km and 180 minutes; unverified reports excluded.
- Renormalizes over usable inputs; if no usable input, risk is `unknown`, not low.
- Returns per-factor contributions, provenance, freshness, confidence and explicit uncertainty.
- `is_demo=True`; no depth estimate; no persistence; no notification.

`weather/service.py` uses Open-Meteo current precipitation and a 12-hour hourly forecast, with a bounded cache, point-based retrieval, stale handling and explicit limitations. It is model context, not a rain-gauge observation.

Neither component provides flood extent, depth, SAR/optical analysis, water-level observations, infrastructure exposure or an early-warning workflow. The synthetic `DEMO_RISK_POLYGONS` are demonstration data and must never be presented as observed flood zones.

### 3.10 Mobile and shared contracts

The Flutter app has Live and Demo entry points (`main_live.dart`, `main_demo.dart`) and a `ReportGateway` boundary. It supports citizen reporting for flood and urban waterlogging, with optional login in Live mode and local simulation in Demo mode. It does not consume the disaster-event map contracts and has no geospatial workspace.

Shared contracts currently include `disaster_event.v1`, `provenance.v1`, `source_registry.v1`, `data_freshness.v1`, `hazard_taxonomy.v1`, `risk_assessment.v1`, `weather_context.v1`, plus incident/rescue contracts. There is no AOI, imagery, analysis, flood-extent or exposure contract.

### 3.11 Capability matrix: current vs target

| Capability | Current | Target (Phase B/C) | Gap |
|---|---|---|---|
| Raster basemap | OSM raster only | Default, satellite, terrain | Provider + style system |
| Vector basemap | None | Optional vector styles | Renderer + style |
| Satellite basemap | None | Satellite-first workspace | Provider + renderer |
| Terrain / 3D | None | Hillshade and terrain | MapLibre raster-dem |
| Event points/clusters | Yes, point-only | Yes, plus geometry | Geometry rendering |
| Event polygons/tracks | Data stored, not rendered | Render event footprints/tracks | Geometry layer |
| AOI draw/edit | None | Polygon/rectangle edit | Drawing engine |
| Imagery catalog | None | Sentinel-1/2 scene search | STAC + backend |
| Pre/post imagery | None | Dual view and timeline | Imagery pipeline |
| Flood extent | None | SAR/optical-derived extent | Processing pipeline |
| Rainfall context | Point only | Point + gridded/accumulated | Provider expansion |
| Water level | None | Where provider available | Hydromet adapter |
| Exposure | None | Population/buildings/roads/facilities | Exposure datasets |
| Analysis report | None | Evidence report + review | Job + contract + UI |
| Early warnings | None | Decision support only | Separate approval |
| Mobile geospatial | None | Future | Not in B1 |

---

## 4. Current map limitations in detail

### 4.1 It is a raster-only, single-provider map

The only layer is OSM raster. Switching to satellite means replacing the tile source, handling attribution, zoom/resolution differences, tile errors and provider limits. There is no style abstraction, no fallback chain and no provider health/capability model.

### 4.2 It is point-only

`buildMarkers` filters events to those with numeric `location.latitude` and `location.longitude`. Events with only a LineString or Polygon are counted as unmapped. Flood extent, wildfire perimeter, cyclone track and storm surge polygons cannot be displayed as geometries today without a new layer and model path.

### 4.3 It is page-constrained, not workspace-scale

The map lives inside `.rq-content` with a max width, page header, toolbar, filter bar, scope line, footnotes and a details panel that reduces map width. The stage height is clamped. A TerraQuery-inspired workspace needs the map to own the viewport.

### 4.4 It has no selection/AOI model

There is no polygon drawing, vertex editing, area/perimeter calculation, bbox derivation, AOI validation, AOI persistence or analysis binding. Event selection is a point/record selection only.

### 4.5 It has no imagery, timeline or comparison model

There is no imagery scene, acquisition time, sensor, cloud cover, footprint, asset URL, license, pre/post pair or layer opacity. There is no dual view, swipe, timeline or date selection.

### 4.6 It has no analysis or exposure model

There is no analysis job, method version, evidence bundle, flood extent, confidence, exposure summary or report. The existing point risk is a separate heuristic and must not be repurposed as a flood extent or impact estimate.

### 4.7 Search is loaded-snapshot search

`MapSearch` searches regions, loaded countries/places and loaded events. It does not query a gazetteer or backend full-text index. This is honest and should remain labeled until a geocoder with clear licensing and rate limits is added.

### 4.8 OSM tile usage is a production risk

Direct use of `tile.openstreetmap.org` is appropriate for light development use but not a robust production tile strategy under the OSM Foundation tile usage policy. A production build should use a contracted tile provider, a self-hosted tile stack, or a provider with explicit terms. This risk exists today and should be resolved as part of the basemap provider abstraction.

### 4.9 The map is otherwise well engineered

The current implementation has good properties worth preserving: pure clustering helpers, selected/nearby exclusion from clusters, accessible marker labels, tile error handling, viewport reporting, reset/focus behavior, no fabricated points, explicit unplottable counts, and Live/Showcase separation. The migration should port these behaviors rather than discard them.

---

## 5. Renderer evaluation: Leaflet vs MapLibre GL JS

### 5.1 Evaluation criteria

The comparison is against the product requirements, not against generic map popularity:

1. Satellite basemap support.
2. Default/satellite/terrain style switching.
3. Raster and vector tile support.
4. AOI polygon drawing and editing.
5. Large disaster marker/feature counts.
6. Hazard overlays and heatmaps.
7. Optical and SAR imagery overlays.
8. Historical imagery comparison and dual view.
9. Timeline controls.
10. Performance and responsive behavior.
11. Terrain/3D and globe.
12. Licensing, attribution and provider coupling.
13. Migration effort and compatibility with React 19/Vite 7.
14. Testability and accessibility.

### 5.2 Comparison table

| Criterion | Leaflet 1.9.4 (current) | MapLibre GL JS | Assessment |
|---|---|---|---|
| Satellite raster basemap | Native `TileLayer`; easy | Native raster source; easy | Tie for static tiles |
| Default/satellite/terrain styles | Swap layers; terrain needs hillshade raster | Style JSON; raster-dem terrain, hillshade, sky | MapLibre stronger |
| Vector tiles | Plugin-dependent (`Leaflet.VectorGrid`, etc.) | Native vector source/layers | MapLibre |
| Raster tiles | Native | Native | Tie |
| AOI draw/edit | Plugin (Leaflet-Geoman/Leaflet.draw) or custom | No built-in; Terra Draw or custom | Both need work; Terra Draw is modern and MapLibre-native |
| Large marker counts | DOM markers; clustering required; degrades at scale | GeoJSON source + GPU; clustering/heatmap native | MapLibre |
| Heatmaps | Plugin (`leaflet.heat`) or canvas custom | Native heatmap layer | MapLibre |
| Optical/SAR overlays | `ImageOverlay`/WMS/raster tile; no custom GPU layer | Raster/image sources; custom WebGL layer API | MapLibre |
| Historical/dual view | Sync plugin or two maps + custom clip | Two maps + sync; custom clip; opacity | MapLibre, though app-level work remains |
| Timeline | App-level | App-level | Tie |
| Terrain/3D | Not native; no 3D terrain | Native raster-dem terrain and exaggeration | MapLibre |
| Globe projection | Not native | Native | MapLibre |
| Performance at high feature counts | Moderate; DOM-heavy | Strong; GPU | MapLibre |
| Mobile/responsive | Good, mature | Good; WebGL/device variability | Tie with caveats |
| Licensing | BSD-2-Clause | BSD-3-Clause | Both acceptable |
| Provider lock-in | None at renderer level | None at renderer level | Tie |
| React 19/Vite 7 | react-leaflet 5 works today | Direct `maplibre-gl` wrapper is safest; React wrapper compatibility must be verified | Leaflet lower risk |
| Migration effort | Zero for current map | Rewrite `MapCanvas`, layer model, marker/event rendering, map CSS, browser tests | Leaflet lower |
| Testability | DOM markers and Leaflet internals; existing tests | WebGL canvas; needs layer/style assertions and mocked GL where possible | Leaflet easier |
| Accessibility | DOM markers are accessible; map canvas still limited | HTML markers possible; canvas layers need accessible alternatives | Leaflet slightly easier |

### 5.3 Leaflet extension path (Option A)

Leaflet can satisfy a surprising amount of the visual requirement:

- Add a satellite `TileLayer` and a terrain/hillshade layer.
- Add `Leaflet-Geoman` for AOI drawing/editing.
- Add `leaflet.heat` for event-density heatmaps.
- Add a synchronized second map for dual view.
- Add GeoJSON layers for flood extents and event polygons.
- Keep `supercluster` for clustering.

The cost is a growing set of plugins with different maintenance levels, CSS, event models and accessibility behavior. Leaflet's DOM marker model remains a scaling constraint, and it has no native terrain/3D or style system. For a workspace whose primary differentiator is satellite/geospatial analysis, this becomes a long-term architectural drag.

### 5.4 MapLibre migration path (Option B)

MapLibre provides the needed rendering primitives directly:

- Raster sources for satellite/imagery and WMS/XYZ tiles.
- GeoJSON sources and clustered/heatmap/symbol layers for events.
- Raster-dem terrain and hillshade.
- Style JSON for default/satellite/terrain.
- Custom layer API for future raster/COG or derived overlays.
- Globe projection and smooth camera behavior.

The application-level work remains substantial: AOI drawing, imagery catalog, pre/post comparison, flood classification, exposure and reporting are not solved by the renderer. That is exactly why the renderer choice should not be confused with the flood pipeline. MapLibre reduces rendering friction; it does not create intelligence.

### 5.5 Hybrid path (Option C)

A hybrid could keep Leaflet for `/map` and use MapLibre only for the new `/geospatial` workspace. This is technically feasible and is a reasonable **migration bridge**, but it should not be the target architecture:

- Two map engines mean two interaction models, two marker systems, two CSS layers, two test strategies and duplicated legend/filter behavior.
- Users would see inconsistent map behavior between pages.
- Bundle size and maintenance cost increase.
- The existing `/map` is already the natural event map; duplicating it in a second engine is transitional, not strategic.

**Recommendation: Option B, staged.** Use a separate `/geospatial` route and a feature flag as the migration bridge. Keep `/map` untouched until the MapLibre event layer reaches parity, then either redirect `/map` to the workspace or keep a deliberately simplified "classic map" view. Do not maintain two engines indefinitely.

### 5.6 Why MapLibre is the better long-term choice

1. The product direction is a satellite-first geospatial workspace, not a static event map.
2. Terrain, vector styles, heatmaps, GPU layers and globe are native, not plugin approximations.
3. The existing map logic is small and largely renderer-agnostic: `MapCanvas.tsx` is about 500 lines, and clustering/viewport/marker models are pure helpers. The migration is bounded.
4. MapLibre is BSD-3-Clause and does not impose a map-provider key or proprietary style ecosystem.
5. A single engine avoids the duplicated UX and test surface of a hybrid.

### 5.7 Migration risks and mitigations

| Risk | Mitigation |
|---|---|
| Event-layer regression | Build a parity checklist: markers, clusters, selected/nearby/context, freshness, hazard filters, empty/error states, detail panel, viewport counts |
| WebGL/device support | Detect WebGL; show an explicit fallback state; test desktop Chrome/Firefox and a low-end Android browser |
| React wrapper incompatibility | Prefer a small direct `maplibre-gl` wrapper with explicit lifecycle instead of assuming a React wrapper supports React 19 |
| CSS/layout divergence | Build the workspace as a new full-bleed layout; do not retrofit Leaflet CSS assumptions |
| Browser test rewrite | Assert on map state and rendered HTML overlays where possible; use screenshots for visual checks; keep pure helper tests |
| Bundle growth | Measure minified/gzip size; lazy-load the workspace route and MapLibre |
| Provider key leakage | Use only a restricted public basemap key; keep CDSE credentials server-side |
| Scope creep | B1 stops at event parity + AOI + basemap; no imagery analysis |

---

## 6. Satellite basemap strategy

### 6.1 Requirements

- A credible satellite-first default view at global and regional scales.
- Default (dark/streets), satellite and terrain styles.
- Attribution and license display at all times, including exported reports.
- No secrets in the frontend.
- Graceful failure: no blank map without explanation; no fabricated imagery.
- Works in local development without a paid account where possible.
- A path to production traffic, caching and rate limits.

### 6.2 Provider matrix

| Provider | What it offers | Access / key | License / attribution | Limits and caveats | Recommended role |
|---|---|---|---|---|---|
| OpenStreetMap raster tiles | Streets/reference map | No key | ODbL; © OSM contributors; tile usage policy | Direct tile server not for heavy production; no satellite | Default streets / fallback |
| MapTiler Satellite | Sentinel-2-derived satellite, 10 m/px source; visual zoom can go higher but detail beyond native resolution is upsampled | Public API key | MapTiler terms; attribution; free tier requires logo; paid plans | Free tier around 5k sessions; satellite entitlement and session accounting must be verified; budget Flex/paid for production | Preferred production satellite basemap, subject to plan |
| NASA GIBS | Public WMTS imagery (true color, MODIS/VIIRS, imagery layers), daily/time-dimensioned | Keyless public WMTS | NASA Earthdata attribution; verify usage policy | Coarser than commercial high-res; daily/latency; layer/time selection complexity; not a seamless high-res basemap | Keyless development/demo fallback; satellite context layers |
| Esri World Imagery | High-resolution satellite/aerial imagery | ArcGIS account/license; a public tile endpoint exists but is not a free production license | Esri terms and imagery providers (Maxar, Earthstar, etc.); attribution required | Community guidance indicates licensed ArcGIS Online/Enterprise use; public endpoint use is not automatically permitted; rate/terms risk | Only with an explicit Esri license; not assumed |
| EOX Sentinel-2 cloudless | Global cloudless Sentinel-2 mosaic, 10 m | Public WMTS/TMS | CC BY-NC-SA 4.0 non-commercial; commercial license from EOX | Non-commercial restriction; annual mosaic, not event-time imagery | Demo only if non-commercial status is acceptable; otherwise license |
| Copernicus Data Space Ecosystem (CDSE) | Sentinel-1/2/3/5P data, STAC/OData, Sentinel Hub processing | OAuth2 account; client credentials | Copernicus open data policy; attribution; Sentinel Hub terms | Per-account quotas; general users have concurrent-request limits (reported as 4); monthly processing units; exact current quota must be checked in the portal; server-side only | Analysis imagery source |
| Sentinel Hub (commercial) | Managed Sentinel processing/tiles | OAuth2/plan | Commercial terms | Cost and plan limits | Alternative if CDSE quotas are insufficient |
| Maxar / Planet / commercial EO | Very high-resolution imagery | Commercial contract | Commercial | Cost, licensing, tasking latency | Future, only with contract |
| Google / Bing tiles | High-quality basemaps | API key/terms | Restrictive terms for use outside their SDKs | Not appropriate for this stack without a specific agreement | Avoid |

### 6.3 Recommended basemap architecture

Define a server-exposed `BasemapDefinition` contract rather than hard-coding URLs in components:

```json
{
  "id": "satellite",
  "label": "Satellite",
  "kind": "raster",
  "provider": "maptiler",
  "style_url": null,
  "tile_url_template": "https://api.maptiler.com/tiles/satellite-v2/{z}/{x}/{y}.jpg?key={key}",
  "attribution": "© MapTiler © Sentinel-2 contributors",
  "min_zoom": 0,
  "max_zoom": 19,
  "requires_key": true,
  "available": true,
  "limitations": "Sentinel-2 source; visual zoom above native resolution is upsampled."
}
```

The frontend should never receive CDSE client secrets. A public MapTiler key may be delivered at build time or through a runtime config, restricted by allowed origins and usage plan. The server should expose only basemap metadata and availability, not credentials.

Recommended style set:

- **Default:** dark reference style that matches the current RESQNET visual language; OSM/MapTiler vector or raster streets.
- **Satellite:** MapTiler Satellite in production; NASA GIBS in keyless development; labels optional as a separate overlay.
- **Terrain:** MapLibre raster-dem (for example AWS Terrain Tiles/Terrarium or a licensed terrain-RGB source) with hillshade and optional contours. Terrain is visualization context, not a flood model.

### 6.4 Showcase and offline behavior

In Showcase mode:

- Do not request MapTiler, GIBS, CDSE or any external imagery.
- Show a neutral grid/background with a clear "satellite imagery unavailable in offline showcase" notice.
- Do not bundle a fake satellite image and present it as live.
- Event markers must also remain absent in Showcase, consistent with the current rule.

### 6.5 Satellite basemap is not analysis imagery

A satellite basemap is a visual reference. It is not event-time imagery, not a flood extent, and not evidence. The UI must label the basemap source and date/season where known, and must never imply that the basemap shows the current flood.

---

## 7. TerraQuery-inspired workspace architecture

### 7.1 Design principles

1. **Map first:** the map owns the viewport; controls are compact and contextual.
2. **Context on demand:** the right panel is empty until an event, location or analysis is selected.
3. **No fake controls:** a control appears only when its capability is implemented and its data source is configured; otherwise it is absent or explicitly disabled with a reason.
4. **Evidence over decoration:** freshness, source, acquisition time, method version, confidence and limitations are visible.
5. **Progressive disclosure:** simple defaults; advanced imagery/timeline controls appear when an AOI and analysis exist.
6. **Separate concepts:** forecast, observed hydromet, satellite-derived inundation, exposure and risk are visually and semantically distinct.
7. **Accessible by default:** keyboard, focus, labels, contrast, reduced motion and screen-reader summaries.

### 7.2 Five-region layout

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ Top telemetry: brand/menu · search · provider freshness · connection · jobs │ 40–48 px
├──────┬───────────────────────────────────────────────────────────────┬───────┤
│ Left │                                                               │ Right │
│ tool │                  MapLibre map surface                         │ context│
│ rail │                  (maximum space)                              │ panel  │
│ 48–56│                                                               │ 360–420│
│ px   │                                                               │ px     │
├──────┴───────────────────────────────────────────────────────────────┴───────┤
│ Bottom dock: search · select/AOI · imagery mode · layers · timeline · run   │ 72–96 px
└──────────────────────────────────────────────────────────────────────────────┘
```

On mobile, the five regions collapse:

- Top telemetry becomes a compact 44–48 px bar with menu, title and status.
- Left rail becomes a horizontal tool strip or a bottom-sheet tool menu.
- Right panel becomes a bottom sheet with drag handle and snap points.
- Bottom dock becomes a horizontally scrollable control row, with the map still at least ~55–60% of the viewport.

### 7.3 Component tree

```
GeospatialWorkspacePage
├── WorkspaceTelemetryBar
│   ├── WorkspaceMenuButton
│   ├── WorkspaceBrand
│   ├── WorkspaceSearch
│   ├── ProviderFreshnessStrip
│   ├── ConnectionBadge
│   ├── ActiveJobIndicator
│   └── WorkspaceExitLink
├── WorkspaceBody
│   ├── WorkspaceToolRail
│   │   ├── ToolButton (select)
│   │   ├── ToolButton (pan)
│   │   ├── ToolButton (draw polygon)
│   │   ├── ToolButton (draw rectangle)
│   │   ├── ToolButton (edit vertices)
│   │   ├── ToolButton (clear selection)
│   │   ├── ToolButton (fit to AOI)
│   │   ├── ToolButton (legend)
│   │   └── ToolButton (help)
│   ├── MapSurface
│   │   ├── MapLibreCanvas
│   │   ├── BasemapLayer
│   │   ├── TerrainLayer
│   │   ├── EventLayer (clustered GeoJSON or HTML markers)
│   │   ├── EventGeometryLayer (future line/polygon events)
│   │   ├── AoiLayer
│   │   ├── FloodExtentLayer (future)
│   │   ├── RainfallContextLayer (point/area, future)
│   │   ├── DualViewOverlay (future)
│   │   ├── MapLegend
│   │   ├── MapStatusOverlay
│   │   ├── MapAttribution
│   │   └── MapErrorBanner
│   └── ContextPanel
│       ├── ContextEmptyState
│       ├── EventContext
│       ├── AoiContext
│       ├── AnalysisContext
│       └── LayerContext
└── GeospatialDock
    ├── DockSearch
    ├── SelectionTools
    ├── ImageryModeControl
    ├── LayerToggles
    ├── TimelineControl
    └── AnalysisAction
```

### 7.4 State model

Keep UI state small and serializable; keep server/job state in a query cache or dedicated hook.

```ts
type BasemapId = "default" | "satellite" | "terrain";
type ImageryMode = "optical" | "sar" | "dual";
type LayerId = "events" | "flood" | "fire" | "rainfall" | "terrain" | "supply";

interface WorkspaceState {
  view: { longitude: number; latitude: number; zoom: number; bearing: number; pitch: number };
  basemap: BasemapId;
  layers: Record<LayerId, boolean>;
  selectedEventId: string | null;
  aoi: GeoJsonPolygon | null;
  aoiStats: { areaKm2: number; bbox: [number, number, number, number] } | null;
  imageryMode: ImageryMode | null;
  timeline: { from: string; to: string; date: string | null } | null;
  panel: "closed" | "event" | "aoi" | "analysis";
  dockOpen: boolean;
  analysisJobId: string | null;
  notice: string | null;
}
```

Rules:

- URL serialization for `basemap`, `layers`, `event`, `aoi` (short server ID when persisted), `panel`, and `analysis` so a workspace state is shareable.
- AOI geometry should not be put wholesale in the URL once it can be large; persist it and use an ID.
- Server state (events, sources, imagery scenes, job status) is fetched, never duplicated into local state without invalidation.
- Do not store analysis results only in component state; a refresh must reload the job/result.

### 7.5 Bottom dock specification

| Group | Control | B1 behavior | Later behavior | Must not do |
|---|---|---|---|---|
| Search | Loaded event/place search | Works against loaded records; clear label | Optional gazetteer with license/rate limits | Imply global geocoding before it exists |
| Selection | Point select | Works | Works | — |
| Selection | Polygon draw | Works; edit/clear | Persist AOI | Invent AOI restrictions silently |
| Selection | Rectangle draw | Works | Works | — |
| Imagery | Optical / SAR / Dual | **Absent or explicitly disabled** with "requires imagery pipeline" | Enabled when CDSE catalog + rendering exist | Show toggles that display nothing |
| Layers | Events | Works | Works | — |
| Layers | Terrain | Works (hillshade/terrain) | Optional 3D | Call terrain a flood model |
| Layers | Fire | Filter existing wildfire events | Satellite fire detections later | Imply live fire perimeter from points |
| Layers | Flood | Existing flood events only | Satellite-derived extent + official warnings, separately labeled | Show synthetic demo polygons as observed |
| Layers | Rainfall | Selected-point weather context | Gridded/accumulated rainfall | Draw a global raster from one point |
| Layers | Supply | Absent/disabled | Only when a supply dataset is configured | Invent relief stock or routes |
| Timeline | Date/range/play | Absent/disabled | Works with imagery scenes | Fake a timeline with basemap dates |
| Analysis | Run analysis | Absent | Creates a persisted analysis job | Run an unvalidated model silently |

Dock layout:

- Desktop: one row with labeled groups, 72–96 px tall, horizontal overflow only on smaller widths.
- Tablet: two rows or a wrapping grid; preserve 44 px touch targets.
- Mobile: horizontally scrollable chips; the primary "Run analysis" action remains reachable; the dock must not cover the map attribution or the panel handle.
- Every control has an icon + text label on desktop; icon-only controls have tooltips and `aria-label`.

### 7.6 Right contextual panel specification

| State | Content | Data rules |
|---|---|---|
| Empty | "Select an event, draw an area, or run an analysis" plus a short explanation of what the panel will show | No fabricated statistics |
| Event | Title, hazard, source severity/status, freshness, occurrence time, provenance/source links, duplicate flag, location, weather context, nearby loaded events, share link | Reuse existing `EventDetail` semantics; do not merge source severity with RESQNET risk |
| AOI | Area, bbox, vertices, imagery availability summary, configured layers, "run analysis" action | Distinguish "no scenes found" from "not searched"; no fake availability |
| Analysis | Job status/progress, sensor(s), acquisition times, flood extent area, confidence, method version, evidence, rainfall/water-level context, exposure summary, limitations, report link | Separate forecast/observed/satellite/risk; show uncertainty and failures |
| Layer | Legend, source, attribution, freshness, limitations | No hidden data provenance |

Panel behavior:

- Desktop: 360–420 px, collapsible to a narrow rail; map resizes, not overlays permanently.
- Tablet: 340–380 px overlay with a scrim or collapsible sheet.
- Mobile: bottom sheet with 30%/60%/90% snap points; map remains interactive at the lowest snap.
- Focus moves into the panel when opened by a deliberate action; Escape closes; focus returns to the trigger.

### 7.7 Top telemetry specification

Show only real telemetry:

- Per-provider freshness/last success: GDACS, NASA EONET, USGS.
- Connection mode: checking/online/degraded/offline.
- Last manual ingestion and refresh job state.
- Active analysis jobs (when they exist).
- Current cursor coordinates and zoom; basemap/imagery source.
- Satellite/imagery provider availability, but not secrets or quota internals.

Do not show a fake "system health 100%" or a static "AI active" badge.

### 7.8 Layout integration with the existing application

Two options:

**Option 1 — Full-bleed workspace route (recommended).** `/geospatial` renders a dedicated `WorkspaceLayout` that owns the viewport. The global sidebar and document header are not rendered; a compact menu/exit returns to the existing app. This maximizes map space and matches the TerraQuery-inspired intent. Existing pages remain unchanged.

**Option 2 — Workspace inside the current content area.** Keeps the sidebar/header but loses 250+ px of width/height and contradicts "center maximum-space satellite map." Not recommended for the flagship workspace.

Recommendation: Option 1. Add `/geospatial` to navigation under Monitoring & Intelligence, replacing or supplementing the disabled satellite entry. Keep `/map` as the classic event map until parity and user acceptance; then decide whether to redirect or retain both.

### 7.9 Responsive behavior matrix

| Viewport | Layout | Right panel | Dock | Notes |
|---|---|---|---|---|
| ≥ 1440 px | Five regions; panel 400–420 px | Persistent, collapsible | Single row | Full labels and telemetry |
| 1024–1439 px | Five regions; panel 360–390 px | Collapsible overlay or docked | Single row, slight wrap | Reduce telemetry labels |
| 768–1023 px | Left rail + map + panel overlay | Overlay 340 px | Wrapping two-row dock | Touch targets ≥44 px |
| 480–767 px | Map + top bar + bottom sheet | Bottom sheet | Horizontal scroll | Hide nonessential telemetry |
| < 480 px | Map + compact top bar | Bottom sheet | Horizontal scroll, primary action fixed | Map ≥55vh; no hover-only controls |

### 7.10 Accessibility requirements

- Map container has an accessible name and a text summary of the current scope, selected event, AOI and layer state.
- HTML marker elements (not canvas-only) for events where feasible; canvas layers have a parallel list/summary in the panel.
- All controls keyboard reachable; focus visible on satellite imagery (outline/halo).
- AOI drawing has a keyboard-operable alternative (coordinate input or vertex table) if the drawing engine is pointer-only.
- `aria-live="polite"` for job status, layer changes and analysis completion; no noisy announcements during pan/zoom.
- Color is never the only encoding: hazard shape/icon + label + legend.
- Reduced-motion preference disables fly-to animations and timeline autoplay.
- Contrast checks for labels over satellite imagery; use text halos and solid chips.
- Legend is a disclosure with an accessible name and keyboard toggle.

---

## 8. Satellite imagery pipeline

### 8.1 Sensor roles

| Sensor | Type | Native detail | Revisit | Strengths | Constraints |
|---|---|---|---|---|---|
| Sentinel-1 C-band SAR | Active radar | 10 m pixel spacing (GRD); swath ~250 km | 6-day exact repeat at equator for the two-satellite constellation; actual revisit varies | Cloud/weather independent; flood mapping; change detection | Speckle; terrain/urban shadow; smooth-surface false positives; not a simple optical picture |
| Sentinel-2 MSI | Optical | 10/20/60 m; 290 km swath | ~5-day at equator with two satellites | True color, water indices, validation, infrastructure context | Clouds/shadows; no night; not all floods visible |
| Landsat 8/9 | Optical | 30 m | ~16 days | Long archive; validation | Coarser; clouds |
| MODIS/VIIRS | Optical/thermal | 250 m–1 km | Daily | Fire/thermal anomalies, broad context | Too coarse for local flood extent |
| Commercial high-res | Optical/SAR | submeter–3 m | Tasked | Detailed damage/validation | Cost, licensing, tasking latency |

### 8.2 Discovery and catalog

Use a STAC catalog (CDSE exposes STAC/OData; Sentinel Hub offers processing APIs) to discover scenes without downloading them:

Inputs:

- AOI geometry and bbox.
- Datetime range (pre-event baseline and post-event window).
- Collection: `sentinel-1-grd` / `sentinel-2-l2a`.
- For Sentinel-2: maximum cloud cover.
- For Sentinel-1: polarization (VV/VH), orbit direction, resolution.
- Limit and pagination.

Outputs per scene:

- Provider, collection, scene ID, acquisition time, platform, instrument.
- Footprint/bbox, cloud cover, polarization/orbit.
- Asset references (metadata only; signed URLs only when needed).
- License/attribution, preview URL.
- Content hash and retrieval timestamp.

Persist scene metadata in `imagery_scenes` only when an analysis references it; do not mirror the entire catalog.

### 8.3 Scene selection and pre/post pairing

1. Rank post-event scenes by acquisition time nearest the event window, then cloud/quality, then sensor suitability.
2. Prefer Sentinel-1 for flood extent; prefer Sentinel-2 for visual validation and water indices.
3. Choose a pre-event baseline from a dry/low-flow period (for example 30–60 days before, with user override).
4. Show the selected pair and the gap explicitly; if no suitable pair exists, fail with a reason, not a fabricated extent.
5. Allow the analyst to override the pair; record the choice and rationale in the analysis evidence.

### 8.4 Processing pipeline

```
AOI + event/time window
        │
        ▼
STAC search (CDSE) ──► scene candidates + metadata
        │
        ▼
Pair selection (pre/post, sensor, cloud, orbit)
        │
        ▼
Download/subset (server-side, OAuth2, quotas)
        │
        ├── Sentinel-1: calibration → dB → speckle filter → co-registration → change detection → threshold/classification → morphology → vectorize
        └── Sentinel-2: L2A → cloud/shadow mask → NDWI/MNDWI → threshold → morphology → vectorize
        │
        ▼
Permanent-water / terrain / urban-shadow exclusion
        │
        ▼
Flood extent + confidence + evidence
        │
        ▼
Hydromet context + exposure intersection
        │
        ▼
Analysis report + optional human review
```

### 8.5 Storage and serving

- **Metadata:** relational tables in the existing database.
- **AOI/scene/result geometry:** GeoJSON JSON initially; PostGIS later when spatial query volume justifies it.
- **Rasters:** object storage in production; local filesystem in development. Do not store rasters in SQLite.
- **Serving:** vector tiles or GeoJSON for flood extents; pre-rendered PNG/COG tiles or a controlled WMS proxy for imagery previews. Never send multi-gigabyte GeoTIFFs to the browser.
- **Caching:** cache tiles and scene metadata with explicit TTL; obey provider cache/attribution terms.
- **Retention:** define retention for downloaded scenes and derived results; avoid indefinite accumulation of licensed imagery.
- **Integrity:** store content hashes and processing versions so a report can be reproduced.

### 8.6 Job orchestration and failure modes

Reuse the existing refresh-job pattern (persisted status, progress, recovery) but create an `analysis_jobs` table with explicit phases:

`queued → discovering → downloading → preprocessing → classifying → vectorizing → exposing → completed` or `failed/cancelled`.

Failure categories to surface honestly:

- Provider unavailable / rate limited / quota exceeded.
- No scenes in the window.
- Cloud cover too high (optical).
- AOI too large / too many vertices.
- Download/processing timeout.
- Insufficient valid pixels / classification confidence too low.
- Exposure dataset unavailable.

No partial result should be presented as complete. If a job fails, show the failure category and what was attempted.

### 8.7 Security and privacy

- CDSE OAuth2 client credentials only on the server.
- Signed, time-limited URLs for any imagery preview.
- Authorization for AOI creation, analysis execution, result reads and report export.
- Audit analysis creation, completion, failure, review and export.
- AOI geometry can reveal sensitive locations; do not expose private/user AOIs publicly without explicit publication.
- Imagery may show sensitive sites; do not add face/vehicle detection or personal tracking.
- No credentials, tokens, raw private contacts or precise personal locations in logs.

### 8.8 Quotas and cost

CDSE applies per-account quotas (reported general-user concurrency of 4 requests; monthly processing units vary by account type). Exact current limits must be checked before committing to a processing design. MapTiler has session-based plans (free tier plus paid Flex/enterprise). Storage and egress costs for rasters and tiles must be estimated separately. The design should cap AOI area, scene count, concurrent jobs and retained results.

### 8.9 Hydrometeorological provider options

Flood intelligence needs rainfall and water-level context that is clearly labeled as forecast, observation or model output.

| Need | Candidate | What it provides | Access / caveats | Role |
|---|---|---|---|---|
| Point rainfall/forecast | Open-Meteo | Current precipitation and short forecast; already integrated | Free endpoint; check current terms for commercial use; model data, not gauge observation | Existing point context |
| Satellite rainfall | NASA GPM IMERG | Half-hourly/daily precipitation estimates on a 0.1° grid; Early/Late/Final latency tiers | NASA Earthdata access; 0.1° is roughly 10 km, not street-level; latency varies by run | Regional rainfall accumulation context |
| River discharge/forecast | Copernicus GloFAS | Global hydrological forecast/reanalysis, discharge and return-period context | Copernicus EMS data access and terms; model/gridded, not a local gauge | Forecast/discharge context |
| Water level | National hydrological agencies / USGS NWIS / regional APIs | Gauge observations where published | Coverage is national/regional, formats and licenses vary; no single free global gauge API | Local observed water level where available |
| Water level archive | GRDC and similar | Global river discharge/level archives | Access/licensing restrictions; not a live operational feed | Historical baseline, not real-time warning |
| Satellite water extent | Copernicus GFM | Automated Sentinel-1-based global flood maps | Hours-scale latency, not real-time; use as cross-check/reference, not a substitute for local validation | Independent comparison/benchmark |

Water-level integration must be adapter-based and coverage-aware. A missing gauge is "unavailable," not zero, and a river discharge forecast is not a measured water level. No global free gauge API should be assumed.

---

## 9. Flood intelligence architecture

### 9.1 Separate the concepts

This separation is mandatory in storage, API fields, labels and UI:

| Concept | Meaning | Time | Source | Must not be confused with |
|---|---|---|---|---|
| Forecast | Model prediction of rainfall/river discharge/return period | Future | Open-Meteo, GloFAS, national forecast agencies | Observed flooding |
| Observed hydromet | Measured/estimated rainfall or water level | Past/current | Rain gauges, IMERG, river gauges | Flood extent |
| Satellite-derived inundation | Water/flood extent derived from imagery at acquisition time | Past acquisition | Sentinel-1/2 processing | Official warning or ground truth |
| Exposure/impact | Estimated people/assets intersecting the hazard | Current/baseline | Population/building/road datasets | Confirmed damage |
| Risk | Structured combination of hazard, exposure, vulnerability, confidence | Assessment time | RESQNET method | Safety guarantee |
| Verification | Human/official confirmation status | Workflow | Analyst/official source | Model output |

### 9.2 End-to-end pipeline

| Step | Input | Output | Failure behavior |
|---|---|---|---|
| 0. Define AOI and event/time window | User polygon/rectangle, event selection, date range | Validated AOI, bbox, area, pre/post windows | Reject invalid/oversized AOI with a clear reason |
| 1. Discover imagery | AOI, datetime, sensor, cloud max | Scene candidates + metadata | "No scenes" is a valid result, not an error and not a flood |
| 2. Select pre/post pair | Candidates, event time, quality | Selected pair + rationale | Ask analyst to choose or fail with reason |
| 3. Retrieve | Pair, AOI | Subsetted calibrated rasters | Retry with bounded attempts; surface quota/timeout |
| 4. Preprocess | Rasters | Analysis-ready bands/masks | Record processing version and failures |
| 5. Classify water/flood | Pre/post rasters, masks | Water/flood mask + confidence | If confidence too low, return "insufficient evidence" |
| 6. Exclude false positives | Permanent water, terrain shadow, urban shadow, wet soil | Cleaner flood mask | Do not silently drop large areas; record exclusions |
| 7. Vectorize and measure | Mask | Flood extent polygons, area, bbox, confidence | Minimum mapping unit; no invented polygons |
| 8. Hydromet context | Rainfall, discharge, water level | Context series + provenance | Mark unavailable, not zero |
| 9. Exposure | Flood extent + population/buildings/roads/facilities | Exposure summary + uncertainty | Mark dataset gaps; no false precision |
| 10. Report | All evidence | JSON/PDF report + method/version | Report states limitations and missing inputs |

### 9.3 Method v0: SAR-first, optical validation

A defensible first method is deliberately simple and auditable:

1. **SAR change detection.** Use Sentinel-1 GRD VV and/or VH, calibrated to dB. Compare post-event backscatter with a pre-event baseline. Low backscatter relative to baseline is a water candidate, but smooth surfaces, shadows and wet soil also produce low backscatter.
2. **Thresholding with per-scene calibration.** Do not hard-code a universal dB threshold as a validated constant. Use scene-specific statistics, a documented default range for the first prototype, and record the threshold in the evidence.
3. **Speckle filtering and morphology.** Apply a documented filter and minimum mapping unit; remove isolated pixels; fill small holes only with an explicit rule.
4. **Exclusion masks.** Remove permanent water (JRC Global Surface Water or equivalent), steep terrain/radar shadow, and known urban shadow where possible. Record each exclusion.
5. **Optical validation.** Where a cloud-free Sentinel-2 scene exists, compute NDWI/MNDWI and compare. Optical is validation/context, not a substitute when clouds obscure the AOI.
6. **Confidence tiers.** Combine sensor suitability, valid-pixel coverage, threshold separation, cross-sensor agreement and exclusion uncertainty into `low|medium|high`. Confidence is about the extent estimate, not about safety.
7. **Human review.** An analyst can accept, reject or annotate an extent; review status is separate from the derived result.

Known false positives to document: wet soil, smooth concrete/asphalt, calm water bodies, radar shadow, layover, dry sand, harvested fields, and flood-like seasonal water. Known false negatives: vegetation-obscured water, narrow streets, dense urban canyons, and acquisitions outside the flood peak.

### 9.4 What this pipeline will not claim

- It will not claim real-time flood monitoring. Sentinel revisit and processing latency mean hours to days, and some areas have no recent acquisition.
- It will not claim complete coverage. Clouds, orbits, terrain and sensor limits create gaps.
- It will not estimate flood depth from a binary extent without a validated terrain/hydraulic method.
- It will not estimate damage or casualties from an extent alone.
- It will not label an area safe because no flood pixels were detected.
- It will not present a forecast as an observation or a satellite extent as an official warning.
- It will not trigger alerts, dispatch or SMS in the flood MVP. Any alerting is a separate, explicitly authorized workflow with human approval.

### 9.5 Output contracts

`flood_extent.v1` (conceptual):

```json
{
  "analysis_id": "uuid",
  "aoi_id": "uuid",
  "event_id": "uuid-or-null",
  "geometry": { "type": "Polygon", "coordinates": [] },
  "area_km2": 12.4,
  "sensor": "sentinel-1",
  "collection": "sentinel-1-grd",
  "acquired_at": "2026-10-30T05:12:00Z",
  "baseline_acquired_at": "2026-09-18T05:10:00Z",
  "method_version": "flood-sar-v0.1",
  "confidence": "medium",
  "valid_pixel_ratio": 0.87,
  "exclusions": ["permanent_water", "terrain_shadow"],
  "limitations": ["Single post-event scene; no optical validation due to cloud cover."],
  "evidence": { "scene_ids": [], "threshold_db": -16.5, "processing_hash": "..." }
}
```

`analysis_report.v1` should include: AOI, event/time window, scene list and acquisition times, method/version, processing parameters, flood extent statistics, hydromet context, exposure summary, confidence, limitations, reviewer state, licenses/attributions, generation time, and a content hash.

### 9.6 Validation plan

1. Build deterministic fixtures for preprocessing and classification (small synthetic rasters with known water/land).
2. Back-test on documented historical flood events with independent reference data (Copernicus EMS Rapid Mapping, Copernicus GFM, official national mapping where available).
3. Compute precision/recall/IoU where reference masks exist; report them with sample sizes and limitations.
4. Compare SAR-only, optical-only and fused results.
5. Document failure cases and exclude overconfident claims.
6. Do not ship a "validated" label until the validation is reproducible and reviewed.

### 9.7 Exposure and decision support

Exposure is an estimate, not confirmed impact:

- Population: WorldPop/GHSL or equivalent, with resolution and year stated.
- Buildings: OSM/Microsoft/Google Open Buildings, with license and completeness caveats.
- Roads: OSM, with ODbL attribution and share-alike implications for derived databases.
- Critical facilities: OSM/HDX or official sources, with completeness caveats.
- Intersection method: area-weighted or zonal statistics; report the method and uncertainty.
- Do not expose individual addresses or personal data; aggregate to the AOI or grid.
- Reports should say "estimated exposure," never "confirmed affected" unless verified by an official source.

---

## 10. Required API, backend and data-model changes

### 10.1 New domains

Recommended domain ownership:

| Domain | Responsibility |
|---|---|
| `geospatial` | Basemap metadata, AOI validation/persistence, capabilities, workspace config |
| `imagery` | Scene discovery/catalog, provider adapters, asset metadata, licensing |
| `analysis` | Analysis job lifecycle, orchestration, progress, results, reports |
| `flood` | Flood extent method, confidence, evidence, validation metadata |
| `exposure` | Population/building/road/facility intersection and uncertainty |
| `hydromet` | Rainfall/discharge/water-level context and provenance |
| `risk_engine` | Existing point risk; later AOI risk if explicitly approved, kept separate from extent |

Transport stays in `backend/app/api`; domain logic stays in its owner, consistent with `AGENTS.md`.

### 10.2 Proposed routes

All routes are versioned under `/api/v1`. Exact auth/rate-limit values require approval.

| Method | Path | Purpose | Auth | Notes |
|---|---|---|---|---|
| GET | `/geospatial/basemaps` | List configured basemaps/styles and attribution | Public | No secrets; `available` flags |
| GET | `/geospatial/capabilities` | Enabled sensors, imagery providers, analysis methods, limits | Public | Lets the UI hide/disable unsupported controls honestly |
| POST | `/aois` | Create/validate an AOI | Analyst/authorized | GeoJSON validation, area/vertex limits, bbox, audit |
| GET | `/aois/{id}` | Read an AOI | Owner/authorized or public if published | Access control |
| GET | `/imagery/scenes` | Search scene metadata by AOI/datetime/sensor/cloud | Analyst/public read | No download; cache; provider quota guard |
| GET | `/imagery/scenes/{id}` | Scene detail and preview metadata | Analyst/public read | Signed preview URL if needed |
| POST | `/analyses` | Create an analysis job | Analyst/authorized | 202; idempotency key; bounded AOI/date; audit |
| GET | `/analyses/{id}` | Job status, phase, progress, error category | Owner/authorized | Polling; no secrets |
| POST | `/analyses/{id}/cancel` | Cancel a queued/running job | Owner/authorized | Best effort; audit |
| GET | `/analyses/{id}/layers` | Result layer metadata/URLs | Owner/authorized | Vector tiles/GeoJSON/PNG |
| GET | `/analyses/{id}/report` | Evidence report JSON/PDF | Owner/authorized | Versioned contract |
| GET | `/hydromet/context` | Rainfall/discharge/water-level context for AOI/time | Public/analyst | Availability and provenance per source |
| GET | `/flood/forecast` | Forecast context (future phase) | Public/analyst | Clearly labeled forecast |
| GET | `/exposure/summary` | Exposure for an analysis/AOI (future) | Analyst | Aggregated, no personal data |

Do not add a generic file-upload endpoint in B1.

### 10.3 Data model and migration

Additive migration after approval:

**`aois`**

- `id` (UUID/string PK)
- `name`
- `geometry` (JSON GeoJSON Polygon)
- `bbox_min_lon`, `bbox_min_lat`, `bbox_max_lon`, `bbox_max_lat`
- `area_km2`
- `vertex_count`
- `created_by` (FK users, nullable for public/demo)
- `created_at`, `updated_at`
- `is_demo`
- Indexes on bbox and created_at.

**`imagery_scenes`**

- `id`
- `provider`, `collection`, `provider_scene_id`
- unique `(provider, collection, provider_scene_id)`
- `acquired_at`, `cloud_cover`, `polarization`, `orbit_direction`
- `bbox_*`, `footprint` JSON
- `assets` JSON (metadata; no secrets)
- `license`, `attribution`, `preview_url`
- `raw_hash`, `retrieved_at`, `created_at`
- Index on `(collection, acquired_at)` and bbox.

**`analysis_jobs`**

- `id`
- `aoi_id` FK, `event_id` FK nullable
- `analysis_type` (`flood_extent_v0`)
- `status` (`queued|discovering|downloading|preprocessing|classifying|vectorizing|exposing|completed|failed|cancelled`)
- `phase`, `progress`, `parameters` JSON
- `method_version`
- `error_category`, `error_detail` (public-safe)
- `idempotency_key` unique nullable
- `created_by`, `created_at`, `started_at`, `finished_at`, `updated_at`

**`analysis_results`**

- `id`, `job_id` FK
- `layer_type` (`flood_extent`, `exclusion_mask`, `confidence`, ...)
- `geometry` JSON, `statistics` JSON
- `confidence`, `method_version`, `evidence` JSON
- `created_at`

**`analysis_reports`**

- `id`, `job_id` FK, `format` (`json|pdf`), `content` JSON or storage reference
- `version`, `generated_at`, `content_hash`

**`imagery_job_events`** (optional audit trail)

- `id`, `job_id`, `phase`, `message`, `created_at`; no secrets.

Do not put raw raster bytes in the relational database. Do not add a queue service in the first phase; use a persisted job table and an in-process worker for local development, with an explicit single-worker limitation. If production concurrency is needed, revisit the queue decision with evidence.

PostGIS is not required for the first AOI/flood MVP if geometry is stored as GeoJSON and queries are bbox-based. It becomes valuable for spatial joins, clipping and large AOI volumes. Plan a PostGIS evaluation after the MVP, not as a prerequisite.

### 10.4 Shared contracts

Add versioned JSON Schemas under `shared/contracts/`:

- `aoi.v1.json`
- `imagery_scene.v1.json`
- `analysis_job.v1.json`
- `flood_extent.v1.json`
- `exposure_summary.v1.json`
- `analysis_report.v1.json`
- `basemap.v1.json`
- `geospatial_capabilities.v1.json`

Reuse `data_freshness.v1` semantics. Do not overload `risk_assessment.v1` with flood extent or observation fields; if AOI risk is added, define a separate versioned contract.

### 10.5 Security and authorization

- AOI creation, analysis execution, report export and review require authenticated, authorized roles; public read only for explicitly published analyses.
- Rate-limit analysis creation and imagery search; cap AOI area, vertices, date range, scene count and concurrent jobs.
- Validate GeoJSON strictly: Polygon, closed rings, WGS84 ranges, no self-intersections, maximum vertices, maximum area, bbox limits.
- Prevent SSRF: do not accept arbitrary asset URLs from clients; resolve provider URLs server-side from allow-listed hosts.
- Sign preview/result URLs; expire them.
- Audit create/cancel/complete/fail/review/export events.
- Log provider errors without tokens, credentials or signed URLs.
- Do not expose CDSE credentials, raw provider payloads or internal storage paths.
- Do not treat an analysis result as an official warning or dispatch instruction.

### 10.6 Configuration

- Server-side environment: CDSE client ID/secret, provider base URLs, quotas, timeouts, storage path, max AOI, max scenes, feature flags.
- Frontend: only public basemap configuration and a restricted public MapTiler key if used.
- No keys in source, fixtures or documentation screenshots.
- Add `.env.example` entries with placeholders only after approval.

### 10.7 Observability

- Provider request counts, latency, error categories, quota exhaustion.
- Scene discovery counts, no-scene rate, cloud-rejection rate.
- Job phase durations, failure reasons, retry counts.
- Result coverage/confidence distributions.
- Tile error rate and basemap provider availability.
- No secrets or precise private AOIs in logs.

---

## 11. Licensing and technical risks

| Risk | Detail | Impact | Mitigation / decision |
|---|---|---|---|
| OSM tile policy | Direct `tile.openstreetmap.org` use is not a production tile strategy | Map outages or policy violation | Use a contracted provider or self-host; keep attribution |
| MapTiler plan/quota | Free tier is limited (reported 5k sessions, logo); satellite entitlement and production volume need verification | Unexpected cost or blocked tiles | Verify plan, budget Flex/paid, monitor sessions, cache within terms |
| Esri World Imagery | Public endpoint exists but is not a free production license; ArcGIS licensing applies | Legal/terms violation | Do not use without an Esri license; keep as optional licensed provider |
| EOX cloudless | CC BY-NC-SA 4.0 non-commercial | Cannot use in a commercial product without a license | License from EOX or avoid |
| CDSE quotas | Per-account processing units/concurrency; exact limits vary | Jobs fail or queue | Check current quotas, cap AOI/scenes, cache, request increase if justified |
| Sentinel data terms | Open data with attribution and Copernicus terms | Attribution/compliance failure | Display attribution, preserve metadata, legal review |
| Open-Meteo terms | Free tier/licensing may differ for commercial use | Service interruption/cost | Check current terms; budget provider plan if needed |
| NASA GIBS rate/availability | Public service, no SLA | Tile failures | Cache, fallback, explicit error state |
| Provider terms change | Basemap/imagery terms can change | Product breakage | Provider abstraction, config-driven, monitor announcements |
| OSM ODbL share-alike | Derived databases may trigger obligations | License compliance | Legal review for exposure/derived data; attribution |
| Population/building data | Different licenses and completeness | Misleading exposure | Document source/year/resolution; uncertainty; no personal data |
| SAR false positives/negatives | Wet soil, shadow, urban, vegetation | Wrong extent | Exclusions, confidence, validation, human review |
| Flood validation labels | Scarce independent reference masks | Unverified accuracy claims | Partner/reference data; report metrics with sample sizes |
| Imagery latency/coverage | Revisit, clouds, orbits | Gaps and stale results | Show acquisition time and gaps; never imply real-time |
| WebGL support | Old/low-end devices | Map fails | WebGL detection, fallback message, test devices |
| Migration regression | New renderer changes behavior | User-facing breakage | `/map` fallback, parity checklist, browser tests |
| Scope creep | Adding AI/alerts before data validation | Unsafe claims | Phase gates; explicit non-goals |
| Sensitive AOIs | AOIs may reveal vulnerable locations | Privacy/security | Access control, retention, aggregation, audit |
| Single-worker jobs | In-process job runner | Blocked requests/loss on restart | Persist jobs, recover, limit concurrency, document |
| PostGIS absent | Bbox JSON queries only | Performance limits at scale | Start bbox/JSON; evaluate PostGIS after MVP |

---

## 12. Phased roadmap

### Phase B0 — This audit

**Status:** complete (read-only).  
**Deliverable:** this document.  
**Exit:** approval of renderer, basemap strategy, workspace route and B1 scope.

### Phase B1 — Geospatial workspace foundation (recommended first implementation stage)

**Goal:** prove the MapLibre workspace and satellite-first layout without any imagery-analysis claims.

**Scope:**

1. Add `maplibre-gl` and an AOI drawing engine (prefer Terra Draw with a MapLibre adapter; verify React 19/Vite 7 compatibility and license).
2. Add a new `/geospatial` route with a full-bleed `WorkspaceLayout`; add it to navigation under Monitoring & Intelligence. Keep `/map` unchanged.
3. Implement default/satellite/terrain basemap switching:
   - Default: existing-style reference basemap.
   - Satellite: NASA GIBS keyless in development/demo; optional MapTiler via restricted public key.
   - Terrain: raster-dem/hillshade.
   - Explicit attribution, loading, error and unavailable states.
4. Port event-layer parity:
   - Fetch existing `/events` snapshot and regional bbox behavior.
   - Markers/clusters, selected/nearby/context handling, freshness and hazard filters.
   - Event detail in the right panel, shareable event URL, freshness/source/duplicate semantics.
   - No fabricated points; unplottable counts remain visible.
5. AOI:
   - Draw polygon and rectangle, edit vertices, clear, compute area/perimeter/bbox.
   - Client-side only in B1; validate size/vertices; no backend persistence.
   - AOI context panel with area, bbox and "imagery not yet configured" state.
6. Workspace chrome:
   - Top telemetry with real provider freshness, connection, active refresh, coordinates/zoom.
   - Left tool rail; collapsible right panel; bottom dock.
   - Bottom dock includes only working controls: search, selection, events/terrain layers, reset/fit. Do **not** include fake Optical/SAR/Dual, flood extent, rainfall raster, supply, timeline or analysis controls.
7. Responsive and accessibility:
   - Desktop 1440, laptop 1024, tablet 768, mobile 390.
   - Keyboard, focus, labels, aria-live job/status, reduced motion, contrast over imagery.
8. Tests and verification:
   - Unit tests for AOI validation/area/bbox, workspace state/URL serialization, basemap selection.
   - Browser verification in Live and Showcase; satellite tile load/error; no external requests in Showcase.
   - Typecheck, build, existing tests remain green.
   - Measure bundle size and map performance with the 600-event cap.
9. Documentation:
   - B1 implementation note, decisions, provider setup, limitations, screenshots.

**Explicit non-goals for B1:** imagery catalog, CDSE integration, scene download, flood classification, analysis jobs, exposure, reports, alerts, backend migrations, database writes, mobile changes, AI/ML, production basemap contract.

**Acceptance criteria:**

- `/map` behaves exactly as before; existing tests pass.
- `/geospatial` renders a usable map at 1440/1024/768/390 with no console errors.
- Basemap switch works; satellite failure is explained; no fabricated imagery.
- Event markers/clusters/filters/detail match existing semantics; unplottable records are counted.
- AOI draw/edit/clear works; area is plausible and validated; no persistence claims.
- Right panel is empty until a selection; no fake statistics.
- Dock contains only functional controls; hidden capabilities are not simulated.
- Showcase makes no external requests and displays honest unavailable states.
- Keyboard and screen-reader basics verified; focus is visible over imagery.
- Typecheck/build/tests pass; bundle impact documented.

**Estimate:** 10–15 engineering days for one senior full-stack engineer familiar with the codebase, including tests and responsive verification. Add time for provider account/legal review if MapTiler is enabled.

### Phase B2 — Imagery catalog (read-only discovery)

**Goal:** discover and display event-time imagery metadata without processing.

- CDSE OAuth2 server-side adapter; STAC/OData search.
- `POST /aois`, `GET /aois/{id}`, `GET /imagery/scenes`, `GET /imagery/scenes/{id}`.
- Persist AOIs and referenced scenes; no raster download.
- Right panel: scene list with acquisition time, sensor, cloud, footprint, preview, license.
- Dock: Optical/SAR/Dual controls enabled only when scenes exist; dual view shows previews/side-by-side metadata.
- No flood extent, no "flood detected" claim.
- **Estimate:** 8–12 days.

### Phase B3 — Flood extent MVP

**Goal:** produce a Sentinel-1-derived flood extent for a selected AOI and pre/post pair.

- Download/subset, calibration, threshold/change detection, morphology, exclusions, vectorization.
- `POST /analyses`, job status, `GET /analyses/{id}/layers`.
- Flood extent overlay + confidence + evidence panel.
- Report draft (JSON; PDF later).
- Validation fixtures and a documented accuracy/limitations section.
- Human review status separate from derived extent.
- **Estimate:** 15–25 days, plus validation data acquisition.

### Phase B4 — Hydromet and exposure context

**Goal:** add rainfall, discharge/water-level context and exposure estimates.

- Rainfall accumulation (IMERG or a licensed provider) and Open-Meteo point/area context.
- GloFAS discharge/return-period context if terms/API are suitable; national water-level adapters where available.
- Population/buildings/roads/facilities intersection with uncertainty and licenses.
- Report sections clearly labeled forecast/observed/satellite/exposure.
- **Estimate:** 10–15 days.

### Phase B5 — Review, publication and decision support

**Goal:** make analyses reviewable and publishable, without automatic alerting.

- Analyst review/accept/reject/annotate; audit trail.
- Published analysis pages with access control and share links.
- Report export and provenance/evidence bundle.
- Operational dashboards/queues if authorized.
- Any alerting/dispatch remains a separate, explicitly authorized phase with human approval and delivery controls.
- **Estimate:** 15–20 days.

### Phase C — Additional hazards

Wildfire (FIRMS/ Sentinel-2 burn scars), cyclone (tracks/wind/storm surge), landslide (rainfall + terrain + susceptibility) can reuse the AOI/catalog/job/report infrastructure. Each requires its own method validation and must not inherit flood claims.

### Total planning estimate

B1–B5: roughly 58–87 engineering days for one senior engineer, excluding legal review, provider onboarding, validation data, design review and operational hardening. Parallelizing frontend and geospatial backend work can shorten calendar time, but integration and validation remain sequential.

---

## 13. Component tree and data-flow diagrams

### 13.1 Runtime component/data flow

```
┌──────────────────────────────┐
│ Existing ingestion           │
│ GDACS / EONET / USGS         │
└──────────────┬───────────────┘
               │ normalized records, provenance
               ▼
┌──────────────────────────────┐
│ disaster_events              │
│ event_source_records         │
│ data_sources / refresh_jobs  │
└──────────────┬───────────────┘
               │ GET /events, /sources, /refresh/status
               ▼
┌──────────────────────────────┐        ┌──────────────────────────┐
│ Main web                     │        │ Basemap providers        │
│ AppDataContext               │        │ OSM / MapTiler / GIBS    │
│ Event snapshots              │        │ (public tiles)           │
└──────────────┬───────────────┘        └────────────┬─────────────┘
               │                                      │
               ▼                                      ▼
┌───────────────────────────────────────────────────────────────────┐
│ Geospatial workspace (MapLibre)                                   │
│ Telemetry · Tool rail · Map surface · Context panel · Dock        │
│ EventLayer · AoiLayer · BasemapLayer · TerrainLayer · future     │
│ FloodExtentLayer · DualView · Timeline                            │
└──────────────┬────────────────────────────────────────────────────┘
               │ AOI / analysis requests
               ▼
┌──────────────────────────────┐        ┌──────────────────────────┐
│ FastAPI geospatial domain    │───────►│ CDSE STAC / Sentinel Hub │
│ AOI validation               │        │ Sentinel-1/2 metadata    │
│ Imagery catalog              │        └──────────────────────────┘
│ Analysis jobs                │
└──────────────┬───────────────┘
               │ job/result metadata
               ▼
┌──────────────────────────────┐        ┌──────────────────────────┐
│ analysis_jobs                │───────►│ Raster storage / worker  │
│ analysis_results             │        │ download, calibrate,     │
│ analysis_reports             │        │ classify, vectorize      │
└──────────────┬───────────────┘        └──────────────────────────┘
               │ flood extent / confidence / evidence
               ▼
┌──────────────────────────────┐        ┌──────────────────────────┐
│ Hydromet context             │        │ Exposure datasets        │
│ Open-Meteo / IMERG / GloFAS  │        │ population/buildings/    │
│ water level (where available)│        │ roads/facilities         │
└──────────────┬───────────────┘        └────────────┬─────────────┘
               └──────────────────┬──────────────────┘
                                  ▼
                     ┌──────────────────────────┐
                     │ Evidence report + review │
                     │ JSON/PDF, no auto-alerts │
                     └──────────────────────────┘
```

### 13.2 Analysis state machine

```
queued
  │
  ├─► discovering ─► downloading ─► preprocessing ─► classifying
  │        │              │              │               │
  │        └──────────────┴──────────────┴───────────────┴─► failed(reason)
  │                                                              │
  └──────────────────────────────► cancelled ◄──────────────────┘
                                       │
                                       ▼
                                  vectorizing ─► exposing ─► completed
```

### 13.3 First flood report structure

1. Scope: AOI, area, event/time window, requester.
2. Inputs: scene IDs, sensors, acquisition times, cloud/orbit, baseline.
3. Method: version, thresholds, filters, exclusions.
4. Result: flood extent area, geometry stats, confidence, valid-pixel coverage.
5. Hydromet context: rainfall accumulation, discharge/return period, water level, each with source/time/latency.
6. Exposure: population/buildings/roads/facilities estimates, dataset years/licenses, uncertainty.
7. Limitations: no scenes, clouds, terrain shadow, single sensor, no depth, no damage, not an official warning.
8. Evidence: hashes, processing logs (public-safe), review status.
9. Attribution/licences.
10. Generation timestamp and method version.

---

## 14. Decisions required before implementation

1. **Approve MapLibre as the target renderer (Option B)** and B1 as a new `/geospatial` route, or choose the Leaflet extension path. Hybrid is acceptable only as a migration bridge.
2. **Approve the basemap plan:** NASA GIBS keyless for development/demo; MapTiler for production, with plan/budget and key ownership; Esri/EOX only with an explicit license.
3. **Approve the full-bleed workspace layout** at `/geospatial`, retaining `/map` until parity.
4. **Confirm whether AOIs are persisted in B2** and who may create/read them; confirm retention.
5. **Approve CDSE account setup and legal review** before any imagery download; confirm quotas.
6. **Decide the flood validation reference** (Copernicus EMS/GFM, official national data, or a labeled internal set) and the minimum acceptable metrics.
7. **Decide PostGIS timing.** Recommendation: defer; start with GeoJSON + bbox queries, revisit after the MVP.
8. **Confirm that no alerting, dispatch or SMS is in scope** for the flood MVP; any later alerting requires a separate authorization and human-approval workflow.
9. **Confirm the exposure datasets and licenses** before implementing exposure estimates.

---

## 15. Evidence appendix

### 15.1 Key code evidence

| Claim | Evidence |
|---|---|
| Web uses Leaflet + react-leaflet + supercluster only | `apps/main-web/package.json` dependencies |
| Only OSM raster tiles | `MapCanvas.tsx` `TileLayer` URL |
| Point-only marker construction | `lib/viewModel.ts` `buildMarkers` filters on `location.latitude/longitude` |
| Selected/nearby excluded from clusters | `MapCanvas.tsx` `partitionMarkers` usage |
| Map page is page-constrained | `MapPage.tsx` layout; `shell.css` `.rq-content` max-width and `.rq-map-stage` height clamp |
| Four enabled routes only | `lib/nav.ts` `ENABLED_PATHS` |
| Satellite nav entry is disabled | `lib/nav.ts`; `nav.test.mjs` asserts `/satellite` is not resolved |
| Event snapshot capped at 600 | `AppDataContext.tsx` `EVENTS_PAGE_SIZE`/`EVENTS_MAX_PAGES` |
| Backend event limit 200 | `backend/app/api/routes/events.py` `Query(le=200)` |
| Bbox query excludes null coordinates | `backend/app/events/repository.py` bbox filters |
| No satellite/AOI/analysis tables | `backend/app/core/models.py`; migrations 0001–0004 |
| Geometry is JSON, no PostGIS | `DisasterEventModel.geometry`; `backend/requirements.txt` |
| Risk is point-only and demo-labeled | `risk_engine/service.py` `flood-rules-v0.1`, `is_demo=True` |
| Weather is point/model context | `weather/service.py` limitations; `weather/provider.py` |
| No geospatial Python processing libs | `backend/requirements.txt` |
| Mobile is report-only | `apps/citizen-mobile/lib/report_gateway.dart`, `main_live.dart`, `main_demo.dart` |
| Satellite explicitly out of scope before 2026-10-31 | `docs/completion-roadmap-2026-10-31.md` line 16 |
| No satellite/imagery code today | repository search for `satellite|imagery|sentinel` returns only nav/icon references |

### 15.2 Provider references consulted

- [Esri World Imagery — Overview](https://www.arcgis.com/home/item.html?id=10df2279f9684e4a9f6a7f08febac2a9)
- [Esri community: World Imagery licensing](https://community.esri.com/en/discussion/1569266/inquiry-about-world-imagery)
- [MapTiler cloud pricing](https://www.maptiler.com/cloud/pricing/)
- [MapTiler map data licenses](https://www.maptiler.com/copyright/)
- [MapTiler satellite maps guide](https://docs.maptiler.com/guides/map-tiling-hosting/data-hosting/satellite-maps/)
- [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/)
- [Copernicus Data Space quotas](https://documentation.dataspace.copernicus.eu/Quotas.html)
- [Copernicus Data Space FAQ](https://documentation.dataspace.copernicus.eu/FAQ.html)
- [Copernicus Sentinel-2](https://dataspace.copernicus.eu/data-collections/copernicus-sentinel-missions/sentinel-2)
- [Copernicus GFM technical overview](https://extwiki.eodc.eu/GFM/PUM/TechnicalOverview)
- [Copernicus GloFAS/GFM](https://global-flood.emergency.copernicus.eu/technical-information/glofas-gfm/)
- [NASA GIBS access basics](https://nasa-gibs.github.io/gibs-api-docs/access-basics/)
- [NASA GIBS API](https://www.earthdata.nasa.gov/engage/open-data-services-software/earthdata-developer-portal/gibs-api)
- [NASA IMERG](https://gpm.nasa.gov/data/imerg)
- [EOX Cloudless non-commercial license](https://cloudless.eox.at/license-non-commercial)
- [EOX Cloudless on Make with MapLibre](https://makewithmaplibre.com/basemaps/styles/eox-cloudless/)

### 15.3 Verification commands used during the audit

These were read-only or inspection commands; no build, test, migration or ingestion was executed for this audit.

```bash
# Repository and dependency inspection
ls apps/main-web; cat apps/main-web/package.json
ls backend/app/risk_engine backend/app/weather backend/app/api/routes
cat backend/requirements.txt
find backend/app/risk_engine backend/app/weather -type f -name '*.py'

# Source inspection
rg -n "TileLayer|MapContainer|supercluster|partitionMarkers" apps/main-web/src/components/MapCanvas.tsx
rg -n "ENABLED_PATHS|satellite" apps/main-web/src/lib/nav.ts
rg -n "EVENTS_PAGE_SIZE|EVENTS_MAX_PAGES" apps/main-web/src/data/AppDataContext.tsx
rg -n "bbox|latitude|longitude" backend/app/events/repository.py
rg -n "class .*Model|__tablename__" backend/app/core/models.py

# Absence checks
rg -n "satellite|imagery|sentinel" apps/main-web/src backend/app shared/contracts
ls backend/alembic/versions
```

No command changed repository state. `git status` was not used to stage or commit anything; no destructive Git operation was performed.

### 15.4 Assumptions

- The existing Live/Showcase rules remain mandatory.
- The current `/map` is the baseline for event-map parity.
- No production provider account or credential is available or authorized yet.
- No satellite processing library or storage backend is installed.
- The first implementation will be local-development first, with no paid account required for the default path.
- Any provider-specific quota, license or commercial term is subject to re-verification before use.

---

## 16. Concise recommendation

**Build Phase B1 first, not the flood model.** Phase B1 proves the MapLibre workspace, satellite basemap abstraction, AOI interaction, event parity, and the five-region TerraQuery-inspired layout while keeping the existing map untouched. It creates the foundation that makes imagery catalog, flood extent, exposure and reporting implementable without rework.

**Do not** start with AI/ML flood detection, a global imagery download, or an alerting workflow. Those depend on validated scenes, a processing pipeline, and legal/provider decisions that B1 and B2 must establish first.

**Do not** present a satellite basemap as event imagery, a flood extent as an official warning, or a low-risk result as safety. The existing product's strongest property is that it refuses to fabricate data; the geospatial platform must preserve that property at every layer.
