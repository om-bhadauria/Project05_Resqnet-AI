# RESQNET-AI — Geospatial and 3D Architecture

**Date:** 2026-11-05  
**Status:** Architecture proposal only. No implementation, dependency, data, or deployment change was made.

---

## 1. Purpose and scope

This document defines a realistic geospatial architecture for RESQNET-AI across desktop and mobile, and separates what already exists from what is proposed. It covers:

1. MapLibre globe projection (not full 3D scene visualization).
2. Terrain elevation.
3. Building visualization where reliable data exists.
4. Flood extent and depth visualization where actual data supports it.
5. Disaster event and incident layers.
6. AOI selection and analysis.
7. Satellite imagery visualization.

It also compares MapLibre GL JS with CesiumJS and other options, and recommends one approach with technical reasons, performance implications, and integration cost.

**Terminology rule:** “globe projection,” “terrain,” and “extruded buildings” are not the same as a full 3D geospatial simulation. The current product has a globe camera and 2.5D terrain. It does not have 3D Tiles, volumetric flood depth, or a validated 3D disaster model.

---

## 2. Current capability baseline

### 2.1 What exists

| Capability | Current implementation | Evidence |
|---|---|---|
| MapLibre globe projection (not full 3D) | `setProjection({ type: "globe" })`, sky atmosphere, high pitch; projection mode, not a geocentric scene graph | `apps/main-web/src/components/GeospatialMap.tsx` |
| Mercator workspace | The same engine in Mercator mode for the advanced map workspace | `GeospatialMap.tsx` `projection` prop |
| Basemaps | Raster OSM, NASA GIBS Blue Marble, background color | `apps/main-web/src/lib/geospatialStyle.ts` |
| Terrain elevation | Terrarium `raster-dem` source, hillshade layer, exaggeration 0.45 | `geospatialStyle.ts` |
| Satellite/reference imagery | NASA GIBS static Blue Marble composite; OSM raster | `GIBS_TILE_URL`, `OSM_TILE_URL` |
| Event layers | GeoJSON event source, cluster source, icon layers, selection halo | `GeospatialMap.tsx` layer constants |
| Incident layers | Separate privacy-reduced incident source and cluster/icon layers | `GeospatialMap.tsx` |
| AOI selection | Terra Draw polygon, rectangle, select modes; GeoJSON conversion and validation | `GeospatialMap.tsx`, `lib/geospatial.ts` |
| Camera controls | Zoom, reset north, reset landing view, fly to bounds/event | `GeospatialMapApi` |
| Mobile globe | Renderer-only web module in a Flutter WebView | `apps/main-web/src/globe-module/*`, `apps/citizen-mobile/lib` |
| Building geometry | **None** | No building source or extrusion layer |
| Flood extent raster/vector | **None** | No flood product; only four synthetic risk polygons |
| Flood depth | **None** | No depth dataset or model |
| 3D Tiles / glTF | **None** | No Cesium or 3D Tiles dependency |

### 2.2 What is 2.5D, not full 3D

- The globe is a projected sphere surface with a camera; it is not a geocentric 3D scene graph.
- Terrain uses a height field and hillshade. It can tilt and drape raster layers, but it cannot answer volumetric questions.
- A future `fill-extrusion` building layer would be 3D geometry on a 2.5D surface; it would still lack interiors, physics, and city-scale simulation.
- Flood depth shown as colored polygons or extruded prisms is a **visualization of a depth attribute**, not a hydrodynamic volume.

These distinctions must remain explicit in UI labels, documentation, and demonstrations.

---

## 3. Recommended architecture

### 3.1 Decision

**Use MapLibre GL JS as the canonical map and near-term 3D visualization foundation.** Add CesiumJS only if a later requirement demands native 3D Tiles, LiDAR point clouds, clipping planes, or true geocentric analysis that MapLibre cannot reasonably provide.

This is a deliberate two-tier strategy:

```text
Tier 1 (now): MapLibre GL JS
  globe projection + raster basemaps + raster DEM + hillshade
  GeoJSON event/incident/flood-extent layers
  fill-extrusion buildings (when footprints/heights exist)
  Terra Draw AOIs
  shared desktop React map package (Main Website + Rescue Dashboard)
  separate mobile renderer bundle for the Citizen App WebView

Tier 2 (only if justified): CesiumJS analysis view
  3D Tiles, LiDAR, clipping, terrain sampling, time-dynamic scenes
  separate route or embedded analysis workspace
```

The canonical engine remains one. A Tier 2 viewer, if ever added, is an additional analysis surface, not a replacement for the operational map.

### 3.2 Why MapLibre is the right canonical base

1. **Existing investment and live path.** The main website already renders MapLibre; the legacy Leaflet path is unmounted. See `PHASE_1_STABILIZATION_REPORT.md`.
2. **Required near-term layers are supported.** Raster imagery, DEM terrain, hillshade, GeoJSON sources, clustering, and fill-extrusion cover events, incidents, flood extents, AOIs, and simple buildings.
3. **Existing mobile renderer contract.** `globe-module/contract.ts` already defines a validated, credential-free message protocol with a 500-event and 500-incident cap. Replacing the engine would require rebuilding that bridge.
4. **No mandatory platform token.** Current sources (OSM, NASA GIBS, AWS Terrain Tiles) are keyless. Cesium ion assets would introduce a credential and quota dependency.
5. **Smaller operational surface.** One camera model, one style system, one marker/cluster model, one AOI implementation.

### 3.3 Why not Cesium as the default

- It is a second geospatial runtime with a different scene graph, camera, layer model, and asset pipeline.
- It increases bundle size, GPU memory, and mobile WebView cost.
- It requires new UI, testing, and data plumbing even before any 3D data exists.
- The repository currently has **no 3D Tiles, building, terrain-analysis, or flood-volume data** to justify it.
- It does not solve the hard problem: authoritative data and a validated flood method.

Cesium remains the correct escalation path if the product later requires native 3D Tiles or LiDAR analysis. It should not be adopted merely to call the map “3D.”

---

## 4. Layer architecture

### 4.1 Layer stack

Recommended ordering, bottom to top:

```text
1. Background / atmosphere
2. Satellite or reference raster basemap
3. Terrain (raster-dem) + hillshade
4. Flood extent polygons / raster overlay
5. Building extrusions (where data exists)
6. AOI fill and outline
7. Event markers and clusters
8. Incident markers and clusters (privacy-reduced)
9. Selection halo / highlight
10. Labels, map chrome, legends, attribution
```

Operational rules:

- Event and incident layers must never be visually merged into one “confirmed disaster” layer.
- Incident markers use the public projection only; exact reporter coordinates must never reach the map.
- Demo/simulation features retain a visible marker and cannot be styled as verified truth.
- Satellite imagery must carry acquisition time, provider, cloud cover (if known), and processing level.
- Flood extents must carry method version, source, timestamp, confidence, and “not a safety guarantee” language.

### 4.2 MapLibre globe projection (not full 3D)

**Existing:** MapLibre globe projection, atmosphere, pitch, zoom, reset and fly-to controls.

**Proposed:**

- Keep globe as an overview mode, not the default editing/analysis mode.
- Use Mercator for AOI editing and precise layer inspection.
- Provide a single camera API shared by both modes.
- Clamp pitch and zoom for mobile performance.
- Disable expensive effects on low-power devices and when `prefers-reduced-motion` is set.

**Limitations:** MapLibre’s globe is a projection switch. It does not provide a geocentric scene graph, occlusion queries, or 3D Tiles.

### 4.3 Terrain elevation

**Existing:** Terrarium DEM at native zoom up to 15, hillshade with exaggeration 0.45, raster basemap.

**Proposed:**

- Keep Terrarium for visualization.
- Add a documented terrain source with licensing and attribution.
- Add a user-controlled exaggeration slider with a conservative default.
- Add slope/hillshade display for situational context only.
- If analysis is required, compute slope/elevation server-side from a documented DEM, not from rendered tiles.

**Limitations:** Terrarium is a visualization DEM, not a survey-grade elevation product. It must not be used for engineering, evacuation routing, or depth calculations without validation.

### 4.4 Buildings

**Existing:** none.

**Proposed data path:**

1. Acquire licensed building footprints with height or levels attributes (for example, an open footprint dataset with documented coverage).
2. Ingest to a versioned table or static vector tiles with source, license, and update time.
3. Render with MapLibre `fill-extrusion`:
   - height from `height` or `levels × assumed floor height`,
   - minimum height for missing values,
   - color by occupancy/type only if the attribute is reliable,
   - opacity low enough to keep incident/event layers readable.
4. Label uncertain heights explicitly; do not present estimated heights as measured.

**Limitations:** footprint coverage and height accuracy vary by city. Missing buildings must remain missing, not invented. Building interiors, floors, and occupancy are out of scope.

### 4.5 Flood extent and depth

**Existing:** four synthetic `DEMO_RISK_POLYGONS` in `backend/app/risk_engine/service.py`; a rule-based point score. Neither is an observed flood extent or depth measurement.

**Proposed data contract (must be satisfied before visualization):**

```text
flood_extent
  extent_id
  geometry (Polygon/MultiPolygon, WGS84)
  observed_at / valid_from / valid_to
  source (satellite product, model, or field report)
  method_version
  confidence
  depth_cm (optional, only if a validated depth product exists)
  depth_uncertainty_cm (optional)
  is_demo / is_simulated
  provenance_url or provider reference
```

Visualization rules:

- **Extent only:** semi-transparent fill plus outline; never imply depth.
- **Depth attribute:** color ramp and optional extrusion whose height equals `depth_cm`; label as modeled/observed and state uncertainty.
- **No data:** show “no flood extent available,” never a default safe/unsafe color.
- **Demo:** visibly badge synthetic polygons and never mix them with observed extents.

**Limitations:** without a validated flood product, the product must not render volumetric water, depth animation, or “flooded building” counts.

### 4.6 Disaster event and incident layers

**Existing:** event and incident GeoJSON sources, clusters, icon layers, selection halos, privacy-reduced incident coordinates.

**Proposed:**

- Keep separate sources and layer groups.
- Use deterministic icon and color semantics from the shared design system.
- Cluster at low zoom; expand at high zoom.
- Cap the mobile globe snapshot at the existing 500/500 limits.
- Preserve `verification_status`, `is_demo`, and freshness in the feature properties.
- Provide a “why am I seeing this?” provenance panel for every selected feature.

### 4.7 AOI selection and analysis

**Existing:** Terra Draw polygon/rectangle/select modes; `validateAoi`, `aoiFromGeoJson`; AOI command token; backend AOI tables and routes.

**Proposed:**

- Keep Terra Draw for drawing and editing.
- Store AOIs in WGS84 and validate area, self-intersection, and coordinate range.
- Send AOI geometry to the backend for server-side analysis; never trust client-computed risk.
- Return analysis with method version, inputs, freshness, and uncertainty.
- Support polygon, rectangle, and later circle/buffer; do not add freehand without simplification limits.

**Satellite analysis flow (future):**

```text
AOI drawn → backend validates → satellite discovery → authorized download
→ processing job → result (flood extent / change) → map layer + provenance
```

Each step must fail closed when credentials, storage, or processing are unavailable.

### 4.8 Satellite imagery visualization

**Existing:** NASA GIBS static Blue Marble composite as a reference basemap; no Sentinel/real acquisition visualization.

**Proposed:**

- Display only products that exist in the catalog and are authorized for the organization.
- Use raster tiles or COGs with a documented tile endpoint; never expose signed URLs to the client.
- Show acquisition time, provider, collection, cloud cover, and processing level.
- Provide a before/after or swipe comparison only when two real acquisitions exist.
- Keep “reference imagery” and “event imagery” visually and textually distinct.

**Limitations:** no satellite imagery is currently stored. Satellite tables are empty and `satellite_download_transport` / `satellite_processing_engine` are `None`.

---

## 5. Technology comparison

| Criterion | MapLibre GL JS | CesiumJS | deck.gl | Three.js |
|---|---|---|---|---|
| Globe / Earth | Globe projection mode | True 3D geocentric globe | Overlay on a base map, not a globe by itself | Custom implementation |
| Terrain | Raster DEM + hillshade | Quantized-mesh terrain, sampling, exaggeration | Terrain layer via base map | Custom mesh pipeline |
| 3D buildings | `fill-extrusion` from footprints | 3D Tiles / batched models / extrusions | Extruded polygon layers | Fully custom |
| 3D Tiles / LiDAR | No native support; custom layer possible | Native | Some loaders, not a full globe | Custom loaders |
| Flood extent | GeoJSON fill/line, raster overlay | GeoJSON/imagery/clipping | Polygon/raster layers | Custom |
| Flood volume | No | Possible with custom geometry/clipping | Possible with custom layers | Possible, high effort |
| AOI editing | Terra Draw (existing) | Custom drawing | Custom drawing | Custom |
| Existing integration | **High** (main web + mobile module) | None | None | None |
| Bundle / GPU cost | Moderate | High | Moderate–high | Depends on scene |
| Mobile WebView | Workable | Heavy | Workable | Heavy |
| Credentials | Current sources keyless | Some assets require ion token | Depends on layers | None |
| License / ecosystem | Open source, broad | Open source, geospatial standard | Open source, visualization-focused | Open source, general 3D |
| Best role | Operational map + near-term 3D | Dedicated 3D analysis | Data-dense overlays | Bespoke 3D experience |

### 5.1 Recommendation

**Primary:** MapLibre GL JS for the canonical operational map and all near-term 3D visualization.

**Escalation criteria for CesiumJS:** adopt it only if at least one of these becomes a funded requirement:

- native 3D Tiles or point-cloud ingestion,
- terrain sampling/clipping for analysis,
- time-dynamic 3D scenes,
- city-scale models with interiors or physics,
- a contractual need for a geocentric scene graph.

If adopted, isolate Cesium in a separate analysis route or lazy-loaded workspace. Do not fork the operational map into two engines.

---

## 6. Performance implications

### 6.1 Desktop

- Raster basemaps and DEM tiles are network- and GPU-intensive at high pitch. Cap device pixel ratio where possible.
- Cluster events and incidents at low zoom; do not render every marker.
- Use GeoJSON sources with `promoteId` and layer filters rather than rebuilding layers on every selection.
- Load 3D buildings only at city-scale zooms and only where data exists.
- Lazy-load any Cesium/Tier 2 workspace.

### 6.2 Mobile

- The Flutter app hosts the globe in a WebView. Memory and GPU limits are stricter than desktop.
- Keep the 500/500 event/incident caps from `globe-module/contract.ts`.
- Reduce terrain exaggeration/quality and disable atmospheric effects on low-end devices.
- Avoid large GeoJSON payloads; use tiled or paginated data.
- Do not run a second 3D engine inside the WebView.
- Mobile consumes the separately built renderer bundle, not the desktop React package. After any renderer change, run `npm run build:globe`, `bash tool/sync_globe_assets.sh`, Flutter analyze/tests, and rebuild the APK. Preserve the Vite worker `?url` import and `setWorkerUrl` call in `GeospatialMap.tsx`.

### 6.3 Data and analysis

- Flood extents should be vector tiles or simplified GeoJSON; do not ship full-resolution polygons to the client.
- Satellite products should be served as tiles/COGs through the backend or a controlled tile service.
- Depth rasters must be converted to a display product; raw rasters should not be sent to the browser.
- Every layer needs a maximum feature/vertex budget and a documented fallback.

### 6.4 Honest capacity statement

The current architecture has no measured performance budget for buildings, flood rasters, or 3D Tiles. Those budgets must be established with real data in a later phase, not inferred from the existing marker demo.

---

## 7. Integration cost

| Work item | Cost | Reason |
|---|---|---|
| Keep MapLibre as canonical | Low | Already implemented and mounted. |
| Extract shared desktop React map package for Main Website and Rescue Dashboard | Medium | Requires a workspace/package decision, generic marker adapters, and style extraction. Desktop only. |
| Keep mobile globe bundle build/sync in acceptance | Low–medium | `build:globe`, `sync_globe_assets.sh`, Flutter analyze/tests, APK rebuild, and preserved worker `?url` handling. |
| Add building extrusions | Medium | Needs licensed footprints/heights, ingestion, styling, and performance testing. |
| Add observed flood extents | Medium–high | Needs an authoritative flood product, contract, storage, and provenance. |
| Add flood depth visualization | High | Needs a validated depth dataset/model and uncertainty handling. |
| Add satellite imagery display | High | Needs provider auth, download, storage, processing, tile serving, and UI. |
| Add CesiumJS Tier 2 | High | New engine, assets, UI, tests, bundle, and operational cost. |

No completion percentages are assigned; these are qualitative cost bands.

---

## 8. Security, privacy, and labeling

- The map must never receive credentials, signed satellite URLs, or unrestricted evidence.
- Public incident coordinates remain precision-reduced.
- AOI analysis runs server-side; client geometry is untrusted input.
- Satellite products are organization-scoped and access-controlled.
- Every layer carries provenance, freshness, and uncertainty.
- Demo, simulated, modeled, and observed data must be visually and textually distinct.
- Low risk or missing data must never be described as “safe.”

---

## 9. Phased 3D roadmap

These are 3D sub-roadmap identifiers (`3D-0` through `3D-6`), not the numbered phases in `IMPLEMENTATION_ROADMAP.md`. The canonical map extraction they depend on is Phase 3 in that roadmap.

### Phase 3D-0 — Foundation (after Phase 3 canonical map extraction)

- Confirm MapLibre as the single engine on desktop.
- Add a documented terrain/attribution policy.
- Define generic layer and marker contracts.
- Add performance budgets and low-power fallbacks.
- **Exit:** one engine, one AOI implementation, one camera API, parity tests.

### Phase 3D-1 — Terrain and reference globe

- Refine globe/terrain controls and accessibility.
- Add terrain exaggeration control and attribution.
- Add a “2.5D terrain, not 3D analysis” label.
- **Exit:** desktop and mobile render the same globe/terrain behavior with measured budgets.

### Phase 3D-2 — Buildings (data-gated)

- Acquire licensed footprints/heights for a defined pilot area.
- Ingest with source, license, and update time.
- Render `fill-extrusion` at city zooms.
- **Exit:** buildings visible only where data exists; no fabricated heights.

### Phase 3D-3 — Flood extent (data-gated)

- Define and validate the flood extent contract.
- Ingest one authoritative product for a pilot AOI.
- Render extent with provenance and confidence.
- **Exit:** observed extent is distinguishable from demo polygons; no depth claim.

### Phase 3D-4 — Flood depth (model-gated)

- Validate a depth product/model and uncertainty.
- Render depth as a color ramp or extrusion with explicit modeled/observed labeling.
- **Exit:** depth displayed only with uncertainty and method version.

### Phase 3D-5 — Satellite imagery (credential-gated; roadmap Phase 4A–4D)

- Consume only products that have passed roadmap gates 4A (authentication/catalog), 4B (authorized download/storage), and 4C (processing).
- Serve authorized imagery through a controlled tile endpoint.
- Add acquisition metadata and before/after comparison only when two real acquisitions exist.
- **Exit:** one real product visible end-to-end after 4A–4C; no signed URL exposure.

### Phase 3D-6 — Optional Cesium Tier 2

- Adopt only if the escalation criteria are met.
- Lazy-load a separate analysis workspace.
- Keep the operational MapLibre map canonical.
- **Exit:** 3D Tiles/analysis requirement satisfied without duplicating the operational map.

---

## 10. Explicit limitations

1. The current product does **not** have 3D buildings, 3D Tiles, LiDAR, or volumetric flood depth.
2. Terrain is a 2.5D visualization surface, not a survey or engineering model.
3. Satellite metadata discovery is not downloaded imagery.
4. Flood extents require an authoritative product; synthetic risk polygons are demos.
5. Building heights require licensed data; estimated heights must be labeled.
6. MapLibre’s globe is not a full geocentric 3D engine.
7. No 3D performance budget has been measured with real buildings or flood rasters.
8. A 3D redesign does not remove the need for deployment, credentials, and validated data.

---

## 11. Decision summary

| Question | Decision |
|---|---|
| Canonical map | MapLibre GL JS |
| Legacy Leaflet | Keep unmounted for one stabilization cycle; remove only after parity approval |
| Near-term 3D | MapLibre globe projection (not full 3D) + 2.5D terrain + data-gated extrusions |
| CesiumJS | Optional Tier 2 analysis only, gated by native 3D Tiles/LiDAR/clipping requirements |
| Buildings | Only with licensed footprints/heights |
| Flood extent | Only with an authoritative product and provenance |
| Flood depth | Only with a validated depth model and uncertainty |
| Satellite imagery | Only after roadmap gates 4A–4C and controlled tile serving exist |
| Rescue dashboard reuse | Yes for desktop, through a shared React geospatial package and generic marker adapters; mobile uses a separately built renderer bundle |
