# RESQNET-AI — Phase 1.1 Documentation Consistency Review

**Date:** 2026-11-06  
**Status:** Review only. No application source, existing document, database, configuration, environment file, dependency, migration, or deployment was changed.  
**Scope:** `docs/PHASE_1_STABILIZATION_REPORT.md`, `docs/GEOSPATIAL_3D_ARCHITECTURE.md`, `docs/SHARED_DESIGN_SYSTEM.md`, `docs/IMPLEMENTATION_ROADMAP.md`.  
**Method:** Full read of all four documents, then static cross-checks against current source, manifests, styles, and routing. No tests were executed, no providers were contacted, and no runtime behavior was re-verified. Findings below distinguish source evidence from claims that remain documented only.

---

## 1. Verdict

**READY WITH CONDITIONS.**

The four documents are evidence-led, unusually careful about capability claims, and directionally correct about the canonical map, the 3D boundary, and the absence of offline/SOS/mesh features. They are suitable as a **design baseline**.

They are **not yet suitable as an implementation authorization**. Seven material issues must be corrected first:

1. The roadmap contradicts itself on phase numbering and on what "Phase 1" means.
2. The roadmap recommends deployment as the immediate next step, while the current authorization explicitly pauses deployment.
3. The documented middleware order is the reverse of the effective request order.
4. `apps/main-web/src/styles.css` is described as part of the legacy Leaflet path; it is actually orphaned.
5. "3D globe" is marked **Verified** while the 3D document correctly says it is a projection mode, not full 3D.
6. The satellite "vertical slice" bundles discovery, download, storage, processing, and UI into one phase with one exit criterion, despite five different blockers.
7. The design system merges verification status and hazard severity into one semantic token, which conflicts with the repository's safety rule that predicted risk, observed incidents, and verification status remain separate.

**Recommended next phase:** **Validation baseline and CI**, not deployment. Deployment must remain paused until a separate written authorization.

---

## 2. Review matrix against the ten requested checks

| # | Review requirement | Result | Basis |
|---|---|---|---|
| 1 | Cross-check major architecture claims against source | **Partial** | Most claims match; middleware order, `styles.css`, "3D globe Verified", and route enablement do not. |
| 2 | MapLibre recommendation accounts for Main Web, Rescue Dashboard, Citizen App differences | **Partial** | All three are discussed, but the mobile path is a separately built WebView bundle, not the proposed React package, and the roadmap omits the rebuild/sync step. |
| 3 | Shared-map packaging does not assume existing shared infrastructure | **Partial** | The stabilization report is explicit that no workspace exists; the roadmap's Phase 3 work item does not make package creation a named deliverable or exit condition. |
| 4 | Globe projection, 2.5D terrain, and full 3D are distinguished | **Partial** | The 3D document is correct and consistent; the stabilization ledger labels "3D globe" as verified, contradicting it. |
| 5 | Satellite discovery, acquisition, download, processing, visualization are separate capabilities | **Partial** | The capability ledger separates them; the roadmap's Phase 4 collapses them into one phase and one exit test. |
| 6 | Official events, operational incidents, and demo records remain distinct | **Pass with wording conditions** | Separation is generally correct; "Official event ingestion | Verified by DB records" can be misread as content verification. |
| 7 | Roadmap dependency order and blockers | **Partial** | Order is mostly sound, but deployment-first sequencing, Phase 4 bundling, and unspecified data-license ownership weaken it. |
| 8 | Offline SOS, MANET/ad-hoc, LoRa, store-and-forward not presented as existing | **Pass** | Consistently listed as absent/blocked in the ledger and Phase 6. |
| 9 | Contradictions, unsupported claims, missing risks, unrealistic exit criteria | **Partial** | Several are identified in this review; not all are recorded in the source documents. |
| 10 | Roadmap respects the requirement to pause deployment | **Fail** | `IMPLEMENTATION_ROADMAP.md:349-361` recommends deployment first; no deployment-hold rule exists. |

---

## 3. Critical inconsistencies

### C-01. The roadmap contradicts itself on phase numbering and the Phase 1 exit definition

**Evidence**

- `docs/IMPLEMENTATION_ROADMAP.md:138` labels stabilization as **"Phase 0 — Stabilization (this phase)"**.
- `docs/IMPLEMENTATION_ROADMAP.md:161` labels validation and CI as **"Phase 1 — Validation baseline and CI"**.
- `docs/IMPLEMENTATION_ROADMAP.md:393` then says **"Exit definition for Phase 1"** is that the four documents exist and no implementation occurred — which describes the document set, not validation/CI.
- `docs/PHASE_1_STABILIZATION_REPORT.md:1` and `:11` call the documentation work **Phase 1**, and the current task is **Phase 1.1**.

**Impact**

There are two incompatible definitions of Phase 1 inside one roadmap. A reader cannot tell whether Phase 1 is complete, whether Phase 1.1 belongs before or after validation, or which exit criteria gate the next phase. This is a gating defect, not a cosmetic naming issue.

**Required correction**

Adopt one explicit sequence and use it in every document, the dependency graph, the recommended sequence, and the exit definition. Suggested scheme:

| Phase | Name | State |
|---|---|---|
| Phase 1 | Stabilization and design foundation | Complete (four documents) |
| Phase 1.1 | Documentation consistency review | This document |
| Phase 2 | Validation baseline and CI | Next, subject to corrections below |
| Phase 3 | Production baseline deployment | Blocked pending explicit authorization |
| Phase 4 | Canonical map extraction and rescue migration | Blocked on workspace decision |
| Phase 5 | Satellite vertical slice | Split into sub-gates |
| Phase 6 | 3D data foundation | Blocked on licensed data |
| Phase 7 | Field communications and offline resilience | Blocked on policy/hardware |
| Phase 8 | Hardening and scale | Continuous |

Then rewrite `IMPLEMENTATION_ROADMAP.md:393-395` so the Phase 1 exit definition refers to stabilization, and add a separate Phase 2 exit definition for validation/CI.

---

### C-02. The roadmap recommends deployment first, but deployment is paused

**Evidence**

- `docs/IMPLEMENTATION_ROADMAP.md:186-210` defines **Phase 2 — Production baseline deployment** with Render/Vercel provisioning, migrations, secrets, public URLs, and a backup restore drill.
- `docs/IMPLEMENTATION_ROADMAP.md:349-361` recommends the next implementation cycle as: validation/CI, then **production baseline**, then map extraction. Line 361 says: **"This order is intentionally deployment-first."**
- The planning rules at `docs/IMPLEMENTATION_ROADMAP.md:9-18` contain no deployment hold.
- The Phase 1 and Phase 1.1 instructions explicitly prohibit deployment.

**Impact**

The roadmap's immediate recommendation conflicts with the authorization under which it was produced. A reader following the document could start provisioning infrastructure or applying migrations without a new approval.

**Required correction**

- Add a planning rule: **"Deployment hold. No Render/Vercel provisioning, database migration, DNS change, secret creation, or public exposure until a separate written deployment authorization is granted."**
- Mark the deployment phase **BLOCKED — not authorized** and add an explicit **Deployment authorization** gate before it.
- Replace "intentionally deployment-first" with "validation-first; deployment is gated."
- Keep the deployment work described, but make clear it is a future, separately approved phase.

---

### C-03. The documented middleware order is reversed

**Evidence**

- `docs/PHASE_1_STABILIZATION_REPORT.md:74` states: **"Middleware order: rate limit → request body limit → structured server error → CORS → request ID."**
- `backend/app/main.py:270-292` registers middleware in that order, but the code comment at `:268-269` explains the actual intent: **"Added first so they end up inside CORS and request-id in the final stack."**
- Starlette wraps middleware in reverse registration order. The effective request path is therefore:
  **request ID → CORS → structured server error → request body limit → rate limit.**
- The request-ID function middleware is registered last at `:286-292`, so it is outermost.

**Impact**

The report describes registration order as runtime order. That inverts the security reasoning: it implies rate limiting sees requests before CORS and request ID, when in fact rejected requests still receive CORS headers and a request identifier because rate limiting is innermost.

**Required correction**

Rewrite `PHASE_1_STABILIZATION_REPORT.md:74` to state both orders explicitly, or state only the effective order and note that `add_middleware` registration is reversed. Preserve the design rationale: rate-limit rejections still pass through CORS and request-ID handling.

---

### C-04. `styles.css` is orphaned, not part of the legacy Leaflet path

**Evidence**

- `docs/PHASE_1_STABILIZATION_REPORT.md:141` says `styles.css` "belongs to the legacy Leaflet path"; `:216` says it "is tied to the unmounted Leaflet app."
- `docs/SHARED_DESIGN_SYSTEM.md:15` and `:70` repeat that it is the legacy Leaflet theme.
- `apps/main-web/src/main.tsx:4-6` imports only `RootApp`, `./styles/tokens.css`, and `./styles/shell.css`.
- `apps/main-web/src/App.tsx:2-3` imports `leaflet` and `leaflet/dist/leaflet.css`; `:4-13` imports React-Leaflet. It does **not** import `src/styles.css`.
- A source-wide search for `styles.css` under `apps/main-web/src` returned **no matches**.
- `apps/main-web/src/styles.css:1-5` contains a separate theme, but nothing loads it.

**Impact**

The legacy-cleanup plan is inaccurate. A future change could either delete an orphan without understanding it, or assume removing `App.tsx` automatically removes the stylesheet. The design system also misidentifies which stylesheet is the legacy reference.

**Required correction**

Describe `apps/main-web/src/styles.css` as **orphaned CSS with no importer**. State that `App.tsx` imports `leaflet/dist/leaflet.css`, not `styles.css`. Removal should be a separate, approved cleanup after an import/build audit, not a by-product of Leaflet parity removal.

---

### C-05. "3D globe" is marked Verified while the 3D document says it is not full 3D

**Evidence**

- `docs/PHASE_1_STABILIZATION_REPORT.md:279` lists **"3D globe | Verified | MapLibre globe projection, sky, pitch."**
- `docs/GEOSPATIAL_3D_ARCHITECTURE.md:22` states that globe projection, terrain, and extrusion are **not** a full 3D geospatial simulation.
- `docs/GEOSPATIAL_3D_ARCHITECTURE.md:49-52` and `:140` say the globe is a projected sphere surface, not a geocentric scene graph.
- `docs/GEOSPATIAL_3D_ARCHITECTURE.md:405` repeats: MapLibre's globe is not a full geocentric 3D engine.
- `apps/main-web/src/pages/OverviewPage.tsx:443` uses the aria-label **"Interactive 3D globe"**, showing the same terminology drift in user-facing code.

**Impact**

Two documents disagree on a headline capability. "3D globe" invites the interpretation that the product has 3D content, buildings, or a scene graph, when it has a globe projection and 2.5D terrain.

**Required correction**

- Rename the ledger row to **"Globe projection (verified; not full 3D)"**.
- Standardize on "globe projection" in all four documents.
- In a later approved code change, align user-facing labels such as `OverviewPage.tsx:443` with the same wording.

---

### C-06. Satellite Phase 4 bundles five capabilities with different blockers and one exit criterion

**Evidence**

- `docs/IMPLEMENTATION_ROADMAP.md:240-264` defines Phase 4 as a single vertical slice: provider selection, authentication, discovery, authorized download, storage, checksum, processing, and UI.
- `docs/IMPLEMENTATION_ROADMAP.md:256-262` uses one main exit test: **"One real product is visible from discovery to result."**
- `docs/IMPLEMENTATION_ROADMAP.md:248` says **"CDSE preferred for Sentinel-1 GRD"** before any download transport exists.
- `backend/app/main.py:228` sets `app.state.satellite_download_transport = None`.
- `backend/app/main.py:232` sets `app.state.satellite_processing_engine = None`.
- `backend/app/satellite/registry.py:11` and `:108` return `configured_not_verified`; `:91`, `:191`, and `:237` keep `authentication_verified=False`.
- `docs/PHASE_1_STABILIZATION_REPORT.md:275-277` correctly separates discovery, download, and processing as different states.

**Impact**

The phase cannot exit on a single criterion because discovery, download, storage, processing, and UI have independent prerequisites. "CDSE preferred" is also unsupported by download evidence: CDSE currently has catalog/OAuth discovery, not a verified download path.

**Required correction**

Split Phase 4 into independently gated sub-phases:

| Sub-phase | Scope | Exit evidence |
|---|---|---|
| 4A | Provider authentication and catalog verification | Authenticated metadata query; no download; secrets server-side only |
| 4B | Authorized download and storage | One product downloaded, checksum verified, quota/retention enforced, fail-closed when unconfigured |
| 4C | Processing for one AOI | One job with method version, inputs, confidence, and limitations |
| 4D | Satellite UI and provenance | Catalog/acquisition metadata visible; no signed URLs; demo polygons remain separate |

Choose the provider based on **proven download capability**, not catalog coverage. Keep one provider until 4B exits. Remove "preferred" until transport and licensing are verified.

---

### C-07. Verification status and hazard severity share one semantic token

**Evidence**

- `docs/SHARED_DESIGN_SYSTEM.md:109-127` defines status semantics.
- `:115` maps **"Success / verified"** to one token.
- `:117` maps **"Danger / rejected / high"** to `--rq-bad`, merging verification rejection, hazard severity, and danger into one semantic slot.
- `:123` says verification and risk must not be encoded by color alone, but the token table still merges the axes.
- `AGENTS.md` requires predicted risk, observed incidents, and verification status to remain separate in storage, APIs, labels, and UI.

**Impact**

A rejected citizen report and a high-hazard event could receive the same visual treatment. That is a safety-critical semantic collapse, even if the text label differs.

**Required correction**

Define separate semantic families and tokens, for example:

- verification: `verified`, `under_review`, `rejected`, `unverified`, `unknown`
- hazard severity: `extreme`, `high`, `moderate`, `low`, `unknown`
- operational state: `assigned`, `in_progress`, `complete`, `cancelled`

Color families may overlap, but each state must have a distinct label, icon, and token name. Add a rule that a verification token must never be reused for a hazard or risk value.

---

### C-08. Phase 3 can exit without updating the mobile renderer

**Evidence**

- `docs/IMPLEMENTATION_ROADMAP.md:218-236` makes map extraction depend on an approved workspace strategy and ends with both web apps using the same map engine.
- The Citizen App does not import the React `GeospatialMap`. It loads a renderer-only bundle from `apps/main-web/dist-globe`, copied by `apps/citizen-mobile/tool/sync_globe_assets.sh:11-12` and bundled through `apps/citizen-mobile/pubspec.yaml:31-35`.
- `apps/main-web/src/components/GeospatialMap.tsx:11` imports the MapLibre worker with `?url`, and `:56` calls `setWorkerUrl(maplibreWorkerUrl)`.
- `docs/PHASE_1_STABILIZATION_REPORT.md:152` correctly says mobile uses the globe module, but the roadmap does not require rebuilding or syncing it.

**Impact**

A shared React package can be "complete" while the mobile app still ships the old renderer. Extracting the map can also break the Vite worker URL if the `?url` import is not preserved in the package build.

**Required correction**

Add to the map phase:

- Create the workspace/package as a named deliverable, not only a prerequisite.
- Define package exports and the Vite worker strategy; preserve `setWorkerUrl` and the `?url` import.
- Add `npm run build:globe`, `bash tool/sync_globe_assets.sh`, Flutter analyze/test, and APK rebuild to the exit evidence whenever the shared renderer changes.
- State explicitly that the React package serves the two desktop apps, while mobile consumes the separately built WebView bundle.

---

## 4. Technical inaccuracies and weaknesses

### T-01. The canonical breakpoint list omits an existing 1080px breakpoint

**Evidence:** `docs/SHARED_DESIGN_SYSTEM.md:342-352` lists 1280, 1100, 1024, 960, 860, 640, and 420. `apps/main-web/src/styles/shell.css:5300` also contains `@media (max-width: 1080px)`.

**Correction:** Add 1080px and state whether it is a legacy one-off or a canonical tier. If it is a one-off, document its scope rather than silently omitting it.

### T-02. The rescue radius mapping is undecided

**Evidence:** `docs/SHARED_DESIGN_SYSTEM.md:64` maps rescue `--radius: 14px` to **"`--rq-radius-lg` (9px) or `--rq-radius-md` (7px)."**

**Correction:** Pick one value per component class. For example, panels use `--rq-radius-lg`, controls use `--rq-radius-md`, and pills use `--rq-radius-pill`. An "or" mapping cannot be implemented or tested.

### T-03. Translucent panels are mapped to an opaque token without preserving translucency

**Evidence:** `docs/SHARED_DESIGN_SYSTEM.md:53-54` maps `rgba(15, 27, 44, 0.82)` and `rgba(18, 33, 53, 0.94)` to opaque `--rq-surface` and `--rq-surface-2`.

**Correction:** Either preserve a translucent surface token for map overlays and drawers, or state that translucency is intentionally removed and define which components need it. The rescue dashboard uses translucency against a map; replacing it with an opaque surface changes legibility and layering.

### T-04. Contrast is asserted but not measured

**Evidence:** `docs/SHARED_DESIGN_SYSTEM.md:367` says primary text has "strong contrast"; `:368-369` says secondary, muted, and accent colors "must be checked" and "without checking."

**Correction:** Record measured contrast ratios for the core pairs (primary, secondary, muted, accent, each status color on each surface) or mark them explicitly as "not yet measured." Do not mix an assertion with a to-do in the same section.

### T-05. NASA GIBS is described as imagery without its zoom and static-composite limits

**Evidence:** `docs/GEOSPATIAL_3D_ARCHITECTURE.md:34-36` describes NASA GIBS Blue Marble as satellite/reference imagery. `apps/main-web/src/lib/geospatialStyle.ts:32` sets `GIBS_MAX_NATIVE_ZOOM = 8`; `:37` sets terrain native zoom 15. The composite is static, not a current acquisition.

**Correction:** State that GIBS Blue Marble is a static reference composite with native zoom 8 and will overzoom at city scales. It must not be presented as current event imagery. Keep the distinction between reference imagery and acquisition imagery explicit in both the architecture and UI copy.

### T-06. "Use Inter" is not backed by a font asset or loading strategy

**Evidence:** `docs/SHARED_DESIGN_SYSTEM.md:145` says "Use Inter for all interface text." `apps/main-web/src/styles/tokens.css:65` references `Inter` in the font stack, but no `@font-face`, Google Fonts import, or bundled font was found under `apps/main-web` outside `node_modules`.

**Correction:** Decide whether Inter is bundled, loaded from a hosted service, or treated as an optional system font. If it is optional, say that the fallback stack is the actual default and test metrics against it.

### T-07. "Official event ingestion — Verified by DB records" can be read as content verification

**Evidence:** `docs/PHASE_1_STABILIZATION_REPORT.md:271` uses that phrase for 920 rows. `docs/IMPLEMENTATION_ROADMAP.md:42` correctly adds "all unverified," and `docs/PHASE_1_STABILIZATION_REPORT.md:290` has a data-honesty note.

**Correction:** Use **"Verified as stored official-provider catalogue records; content not independently verified"** in the ledger row itself. Do not rely on a later note to qualify the table.

### T-08. "Separate deployments" implies live deployments that do not exist

**Evidence:** `docs/PHASE_1_STABILIZATION_REPORT.md:68` says the two web apps have "separate deployments." `docs/IMPLEMENTATION_ROADMAP.md:80-83` correctly says production backend/web/database are blocked and no public URL exists.

**Correction:** Say **"separate deployment targets and build outputs"** and reserve "deployment" for verified public environments.

### T-09. "Enabled routes: map/geospatial" is imprecise

**Evidence:** `docs/PHASE_1_STABILIZATION_REPORT.md:214` lists "map/geospatial" as enabled. `apps/main-web/src/lib/nav.ts:76-89` includes `/map` but not `/geospatial` in `ENABLED_PATHS`. `/geospatial` is a valid `PagePath` at `:47` and has a title at `:306`. `apps/main-web/src/RootApp.tsx:232-241` still routes `/geospatial` to a "legacy" workspace variant.

**Correction:** Distinguish **route-handled** (`/geospatial` and `/map`) from **navigation-enabled** (`/map` only). State that `/geospatial` is a compatibility path not exposed in navigation, and decide whether it should remain reachable.

### T-10. "Shared desktop/mobile renderer" needs a precise boundary

**Evidence:** `docs/GEOSPATIAL_3D_ARCHITECTURE.md:72` lists a "shared desktop/mobile renderer"; `:416` recommends a shared **React** geospatial package for rescue reuse. Mobile does not consume that React package; it consumes `dist-globe` through the Flutter WebView (`apps/citizen-mobile/tool/sync_globe_assets.sh:11-12`).

**Correction:** Define two artifacts: a shared React package for the two desktop apps, and a renderer-only globe bundle for mobile. State which logic is shared, which is duplicated by the bridge, and how version skew is detected.

### T-11. Worker bundling is not recorded as an extraction hazard

**Evidence:** `apps/main-web/src/components/GeospatialMap.tsx:11` and `:56` use a Vite `?url` import and `setWorkerUrl`.

**Correction:** Add this to the shared-package acceptance criteria. A package build that resolves the worker incorrectly can produce a map that loads in development and fails in production.

### T-12. Several exit criteria are not measurable as written

**Evidence**

- `docs/IMPLEMENTATION_ROADMAP.md:256-262` (satellite) uses one end-to-end test for five independent capabilities.
- `docs/IMPLEMENTATION_ROADMAP.md:283-289` (3D) requires performance budgets "measured on desktop and mobile," but no budget values or mobile-device availability are defined.
- `docs/IMPLEMENTATION_ROADMAP.md:338-343` (hardening) requires accessibility and performance budgets to pass, but no thresholds exist.
- `docs/IMPLEMENTATION_ROADMAP.md:177` requires CI "for merges," which depends on repository policy not yet stated.

**Correction:** Define numeric thresholds or a named baseline artifact before each phase. For mobile, state whether an emulator is acceptable or a physical device is required.

### T-13. Test counts are documented but not re-verified in this review

**Evidence:** `docs/PHASE_1_STABILIZATION_REPORT.md:240-250` lists 31 backend test modules, 27 main-web modules, 2 rescue modules, and 17 Flutter test files. This review did not execute or re-count them.

**Correction:** Keep the counts but label them **"static manifest count, not a current pass result."** The validation phase must record actual pass/fail output.

---

## 5. Missing dependencies and risks

| Dependency or risk | Why it is missing or material | Blocks |
|---|---|---|
| Root workspace or package strategy | No root `package.json`, `pnpm-workspace.yaml`, or `turbo.json` exists; the two web apps are independent npm projects. `shared/web-geospatial` cannot be imported until a strategy exists. | Map extraction (Phase 4) |
| CI policy and runner | No `.github` or GitLab CI exists. "CI required for merges" requires repository administration, not only workflow files. | Validation phase exit |
| Cross-app contract validation | `tests/` contains only `.gitkeep`; the 16 JSON contracts are not checked for drift. | Validation phase exit |
| Flutter toolchain provisioning | `apps/citizen-mobile/pubspec.yaml:7` requires Dart `>=3.9.0 <4.0.0`; no CI runner or pinned SDK is defined. The roadmap lists "Flutter toolchain" as a blocker without a provisioning step. | Validation and mobile phases |
| Physical-device or emulator validation | The 3D document requires desktop and mobile performance budgets, but no device matrix or acceptance method is defined. | 3D phase exit, mobile performance claims |
| Mobile globe rebuild/sync | `sync_globe_assets.sh` copies `dist-globe` into Flutter assets; no roadmap step requires this after renderer changes. | Map extraction, globe changes |
| MapLibre worker bundling | The `?url` worker import is build-tool specific and is not mentioned in extraction criteria. | Map extraction |
| OSM tile policy and attribution | Public OSM tiles are not a production tile service. The documents mention attribution but not rate limits, usage policy, or a contracted provider. | Production map use |
| NASA GIBS and terrain availability/attribution | GIBS native zoom 8 and Terrarium/AWS Terrain availability are not recorded as operational dependencies. | 3D terrain and reference imagery |
| Satellite provider authorization | CDSE credentials, ASF Earthdata Login, and MPC asset signing have different requirements. Readiness is `configured_not_verified`. | Satellite 4A/4B |
| Satellite download transport | `satellite_download_transport = None`; no implementation exists. | Satellite 4B |
| Satellite storage and quota | Tables are empty; production storage, retention, and quota behavior are unverified. | Satellite 4B |
| Satellite processing engine | `satellite_processing_engine = None`; no validated flood method exists. | Satellite 4C |
| Satellite data-use/licensing review | Provider terms, redistribution, and derived-product policy are not assigned to an owner. | Satellite 4B/4D |
| Licensed building footprints/heights | No dataset, budget, license, or acquisition owner is defined. | 3D buildings |
| Authoritative flood extent/depth data | Only four synthetic `DEMO_RISK_POLYGONS` exist; no extent or depth product is licensed. | 3D flood layers |
| Persistent PostgreSQL and hosting accounts | Render/Vercel access, a paid persistent database, domain/TLS, and secrets are not in place. | Deployment phase (paused) |
| Observability and backup/restore | No production monitoring or restore drill exists. | Deployment exit |
| Inter font decision | No bundled font or hosted-font import was found. | Design-system adoption |
| Production demo auto-login policy | `apps/rescue-dashboard/src/App.tsx:62` defaults to demo auto-login unless `VITE_DISABLE_DEMO_AUTOLOGIN=true`; production build policy must be explicit. | Deployment |
| Shared-package data ownership | The documents do not say whether the package fetches events/incidents or only renders them. Coupling it to `AppDataContext` or rescue state would prevent reuse. | Map extraction |
| Shared-package security boundary | The package must not receive credentials, signed satellite URLs, or unrestricted evidence; this is stated for the map, but not as an API contract for the package. | Map extraction |
| Performance/accessibility budgets | No thresholds exist for map load, marker counts, terrain, mobile WebView memory, or keyboard access. | 3D and hardening exits |
| Test nondeterminism | The roadmap mentions known time-dependent tests but does not name or quarantine them. The validation baseline must record them rather than hide them. | Validation phase |

---

## 6. Recommended corrections

### 6.1 Priority 0 — required before any implementation

| ID | Correction | Documents to edit |
|---|---|---|
| P0-1 | Adopt one phase numbering scheme and rewrite the Phase 1 exit definition; insert Phase 1.1 explicitly. | `IMPLEMENTATION_ROADMAP.md:138-182`, `:349-361`, `:393-395`; cross-references in the other three |
| P0-2 | Add an explicit deployment hold and mark the deployment phase blocked pending written authorization. | `IMPLEMENTATION_ROADMAP.md:9-18`, `:186-210`, `:349-361` |
| P0-3 | Correct the middleware order to the effective request order and explain the reversal. | `PHASE_1_STABILIZATION_REPORT.md:74` |
| P0-4 | Describe `styles.css` as orphaned; correct the Leaflet theme attribution. | `PHASE_1_STABILIZATION_REPORT.md:141`, `:216`; `SHARED_DESIGN_SYSTEM.md:15`, `:70` |
| P0-5 | Rename "3D globe" to "globe projection (not full 3D)" and standardize terminology. | `PHASE_1_STABILIZATION_REPORT.md:279`; later code label at `OverviewPage.tsx:443` |
| P0-6 | Split the satellite phase into 4A/4B/4C/4D with separate exits; remove the unsupported provider preference. | `IMPLEMENTATION_ROADMAP.md:240-264` |
| P0-7 | Separate verification-status semantics from hazard-severity semantics. | `SHARED_DESIGN_SYSTEM.md:109-127` |
| P0-8 | Make workspace/package creation, mobile rebuild/sync, and worker preservation explicit in the map phase. | `IMPLEMENTATION_ROADMAP.md:214-236`; `GEOSPATIAL_3D_ARCHITECTURE.md:72`, `:416` |

### 6.2 Priority 1 — required before the validation baseline is declared complete

| ID | Correction | Documents to edit |
|---|---|---|
| P1-1 | Add the 1080px breakpoint or document it as a one-off. | `SHARED_DESIGN_SYSTEM.md:342-352` |
| P1-2 | Resolve radius mapping to one value per component class. | `SHARED_DESIGN_SYSTEM.md:64` |
| P1-3 | Preserve or explicitly remove translucency in surface mapping. | `SHARED_DESIGN_SYSTEM.md:53-54` |
| P1-4 | Record measured contrast ratios or mark them unmeasured. | `SHARED_DESIGN_SYSTEM.md:365-370` |
| P1-5 | Disclose GIBS native zoom 8 and its static-composite nature. | `GEOSPATIAL_3D_ARCHITECTURE.md:34-36`; `PHASE_1_STABILIZATION_REPORT.md:137`, `:279` |
| P1-6 | Decide how Inter is loaded or state that the fallback stack is the default. | `SHARED_DESIGN_SYSTEM.md:145` |
| P1-7 | Reword "Verified by DB records" to distinguish storage from content verification. | `PHASE_1_STABILIZATION_REPORT.md:271` |
| P1-8 | Replace "separate deployments" with "separate deployment targets." | `PHASE_1_STABILIZATION_REPORT.md:68` |
| P1-9 | Distinguish route-handled `/geospatial` from navigation-enabled `/map`. | `PHASE_1_STABILIZATION_REPORT.md:214` |
| P1-10 | Define the two shared artifacts: desktop React package and mobile globe bundle. | `GEOSPATIAL_3D_ARCHITECTURE.md:72`, `:416`; `IMPLEMENTATION_ROADMAP.md:214-236` |
| P1-11 | Add worker-bundling acceptance criteria. | `IMPLEMENTATION_ROADMAP.md:214-236` |
| P1-12 | Define measurable performance, accessibility, and mobile-device exit criteria. | `IMPLEMENTATION_ROADMAP.md:229-236`, `:283-289`, `:338-343` |
| P1-13 | Label test counts as static manifest counts, not pass results. | `PHASE_1_STABILIZATION_REPORT.md:236-250` |
| P1-14 | Add the missing dependency/risk rows from Section 5 to the roadmap ledger or risks section. | `IMPLEMENTATION_ROADMAP.md:21-86`; `PHASE_1_STABILIZATION_REPORT.md:294-302` |

### 6.3 Suggested replacement wording for the highest-risk statements

- **Middleware:** "Effective request order is request ID, CORS, structured server error, request-body limit, then rate limit. This is the reverse of `add_middleware` registration order; the current order ensures rate-limit rejections still receive CORS headers and a request ID."
- **Deployment:** "Deployment is paused. No infrastructure provisioning, migration, secret creation, DNS change, or public exposure is authorized by this roadmap. A separate written deployment authorization is required."
- **3D:** "Verified: MapLibre globe projection with atmosphere and pitch. This is not a geocentric 3D engine and does not include buildings, 3D Tiles, LiDAR, or volumetric flood depth."
- **Satellite:** "Discovery is metadata-only. Download, storage, processing, and visualization are separate gated capabilities; none is currently available."
- **Events:** "920 official-provider catalogue records are stored. Their content is not independently verified and they are not operational truth."

---

## 7. Areas that passed review

These areas are consistent with source and safe to carry into implementation after the P0 corrections:

1. **3D boundary in the architecture document.** `GEOSPATIAL_3D_ARCHITECTURE.md:22`, `:47-54`, and `:398-407` correctly separate globe projection, 2.5D terrain, extruded buildings, flood extent, and volumetric depth.
2. **MapLibre recommendation.** The mounted main-web path is MapLibre (`apps/main-web/src/components/GeospatialMap.tsx`), the legacy Leaflet path is unmounted (`apps/main-web/src/main.tsx:4-11`), and mobile already uses a MapLibre-based renderer bundle.
3. **Offline/SOS/MANET/LoRa honesty.** The ledger and Phase 6 consistently state that offline queues, SMS, push, SOS, BLE, Wi-Fi Direct, LoRa, and mesh are absent or planned, not existing.
4. **Incident/demo separation.** The documents state that the four incidents are seeded demos and that demo records retain labels; the rescue dashboard also labels demo fixtures (`apps/rescue-dashboard/src/App.tsx:749-805`).
5. **Satellite fail-closed behavior.** The documents correctly state that download and processing fail closed because their transports are `None` (`backend/app/main.py:228`, `:232`).
6. **No completion percentages.** The roadmap uses capability states rather than invented progress numbers.
7. **Security and privacy rules.** The map, satellite, and incident sections preserve precision reduction, server-side authorization, credential exclusion, and signed-URL exclusion.
8. **Mobile-first separation.** The design system explicitly does not impose the desktop shell on Flutter and keeps Material 3, touch targets, and bottom navigation.
9. **Legacy removal restraint.** The roadmap keeps Leaflet unmounted and requires parity plus approval before removal; no deletion is authorized.
10. **No deployment claims.** Apart from the "separate deployments" wording, the documents correctly state that no public deployment exists.

---

## 8. Final readiness verdict

**READY WITH CONDITIONS.**

The documents are a credible, evidence-based design baseline. They should not be treated as an implementation plan until P0-1 through P0-8 are corrected in the source documents and re-reviewed. In particular:

- Do not start deployment. The roadmap currently recommends it first; that recommendation is not authorized.
- Do not start shared-map extraction until the workspace/package strategy and mobile sync/worker acceptance criteria are written.
- Do not start satellite work until the provider is selected on download evidence and 4A/4B/4C/4D exits are defined.
- Do not start 3D content work until building and flood datasets have an identified license, owner, and provenance path.

If the P0 corrections are applied, the documents move to **READY** for the validation baseline. If they are not applied, the correct verdict is **NOT READY** for implementation, because the phase gates and deployment boundary are ambiguous.

---

## 9. Recommended next implementation phase and prerequisites

### Recommended phase

**Validation baseline and CI** (renumbered Phase 2; not deployment).

**Why this phase first**

- It requires no new credentials, datasets, or infrastructure.
- It makes current behavior measurable before any refactor.
- It respects the deployment pause.
- It produces the evidence needed to decide whether the map extraction and satellite work are safe to start.

### Prerequisites

1. Apply P0-1 through P0-8 and re-review the affected sections.
2. Record the deployment hold in the roadmap and obtain explicit acknowledgment that no provisioning or migration will occur.
3. Prepare an isolated test environment that does not touch the active development database.
4. Run the commands listed in `PHASE_1_STABILIZATION_REPORT.md:236-251` and record exact pass/fail output, including the known time-dependent/nondeterministic backend test.
5. Establish CI policy and a runner for backend, main-web, rescue dashboard, and Flutter.
6. Add contract validation against `shared/contracts` and a failure mode for drift.
7. Capture baseline screenshots at the canonical breakpoints for both web apps.
8. Decide how Flutter will be provisioned in CI and whether an emulator is sufficient for the baseline; record any physical-device gap.
9. Confirm that demo auto-login remains development-only and is not enabled by the baseline environment.

### Exit evidence

- A committed baseline report with commands, versions, and pass/fail counts.
- CI required for merges, or a documented repository-policy blocker.
- Contract drift detectable in CI.
- Screenshot baseline for main-web and rescue-dashboard.
- Known failures listed, not suppressed.
- No deployment, migration, dependency upgrade, or secret change performed.

### What must not start yet

| Work | Gate |
|---|---|
| Production deployment | Separate written authorization |
| Shared map extraction | Workspace/package decision and mobile sync plan |
| Satellite download | Provider auth plus 4A exit |
| Satellite processing | 4B exit plus validated method |
| 3D buildings | Licensed footprints/heights and ingestion owner |
| Flood extent/depth | Authoritative data contract and validation |
| Field communications/SOS | Safety policy, provider approval, hardware decision |

---

## 10. Scope confirmation

This review created only `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md`. It did not modify the four Phase 1 documents, application source, database, configuration, environment files, dependencies, migrations, or deployments. No external calls were made and no tests were run. Findings are based on static inspection and the line references cited above.
