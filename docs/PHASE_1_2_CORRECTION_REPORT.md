# RESQNET-AI — Phase 1.2 Correction Report

**Date:** 2026-11-06
**Scope:** Documentation-only corrections to the four Phase 1 documents, applying only P0-1 through P0-8 from `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md`.
**Status:** Complete for the authorized scope. No application source, database, migration, configuration, environment, credential, dependency, or deployment change was made.

---

## 1. Summary

Eight Priority 0 findings from the Phase 1.1 review were applied across four documents:

| Document | Changed |
|---|---|
| `docs/PHASE_1_STABILIZATION_REPORT.md` | Yes |
| `docs/GEOSPATIAL_3D_ARCHITECTURE.md` | Yes |
| `docs/SHARED_DESIGN_SYSTEM.md` | Yes |
| `docs/IMPLEMENTATION_ROADMAP.md` | Yes |
| `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md` | No — read-only, preserved verbatim |

The review document intentionally keeps its original pre-correction line references and findings. It is a point-in-time record and must not be reconciled against the corrected documents.

The correction pass removed four classes of inaccuracy: a contradictory phase sequence that put deployment next, an inverted middleware description, a misattributed stylesheet, and a capability claim ("3D globe") that overstated what the map engine does. It also split the satellite phase into independently gated capabilities, separated three semantic token axes, and replaced a vague "shared renderer" claim with the two artifacts that actually exist.

---

## 2. P0 checklist

| ID | Required correction | State | Where applied |
|---|---|---|---|
| P0-1 | One phase numbering scheme; explicit Phase 1.1; rewritten Phase 1 exit | Applied | `IMPLEMENTATION_ROADMAP.md:4`, `:20-35`, `:530-538` |
| P0-2 | Explicit deployment hold; deployment marked blocked pending written authorization | Applied | `IMPLEMENTATION_ROADMAP.md:18`, `:28`, `:98`, `:107`, `:255-261`, `:480-494`, `:502` |
| P0-3 | Correct effective middleware order and explain the reversal | Applied | `PHASE_1_STABILIZATION_REPORT.md:75` |
| P0-4 | Describe `styles.css` as orphaned; correct Leaflet theme attribution | Applied | `PHASE_1_STABILIZATION_REPORT.md:142`, `:204`, `:219`; `SHARED_DESIGN_SYSTEM.md:15`, `:72`, `:475`; `IMPLEMENTATION_ROADMAP.md:82`, `:312`, `:512` |
| P0-5 | Rename "3D globe" to "globe projection (not full 3D)" and standardize | Applied | `PHASE_1_STABILIZATION_REPORT.md:282`; `GEOSPATIAL_3D_ARCHITECTURE.md:12`, `:32`, `:129`, `:422`; `IMPLEMENTATION_ROADMAP.md:519-526` |
| P0-6 | Split satellite into 4A/4B/4C/4D with separate exits; remove provider preference | Applied | `IMPLEMENTATION_ROADMAP.md:65-69`, `:130-133`, `:318-395` |
| P0-7 | Separate verification status, hazard severity, and operational state | Applied | `SHARED_DESIGN_SYSTEM.md:119`, `:125-149`, `:154`, `:336-339` |
| P0-8 | Workspace/package creation, mobile rebuild/sync, and worker preservation explicit | Applied | `IMPLEMENTATION_ROADMAP.md:297`, `:301`; `GEOSPATIAL_3D_ARCHITECTURE.md:72-73`, `:304`, `:324-325`; `PHASE_1_STABILIZATION_REPORT.md:186` |

---

## 3. Correction detail

### P0-1 — Phase numbering

The roadmap now carries a single scheme in a status table (`IMPLEMENTATION_ROADMAP.md:20-35`):

| Phase | Name | State |
|---|---|---|
| Phase 1 | Stabilization and design foundation | Complete |
| Phase 1.1 | Documentation consistency review | Complete |
| Phase 1.2 | Critical documentation corrections | Complete |
| Phase 2 | Validation baseline and CI | Next |
| Deployment Phase | Production baseline deployment | Blocked; requires separate written authorization |
| Phase 3 | Canonical map extraction and rescue migration | Requires Phase 2 |
| Phase 4 | Satellite vertical slice | Gated sub-phases 4A–4D |
| Phase 5 | 3D data foundation | Requires Phase 3 and licensed data |
| Phase 6 | Field communications and offline resilience | Requires policy and hardware decisions |
| Phase 7 | Hardening and scale | Continuous |

Deployment is deliberately unnumbered so it cannot be read as the next implementation step (`:35`). Phase numbering no longer collides with the satellite gate labels 4A–4D. The 3D sub-roadmap identifiers `3D-0` through `3D-6` in the geospatial document remain sub-identifiers, not roadmap phases; that is stated in the note at `GEOSPATIAL_3D_ARCHITECTURE.md:350`, and `3D-0` is scheduled after Phase 3 (`:352`).

Exit definitions were rewritten at `IMPLEMENTATION_ROADMAP.md:530-538` and a matching phase-status line added to `PHASE_1_STABILIZATION_REPORT.md:5`.

### P0-2 — Deployment hold

A planning rule now states the hold in absolute terms (`IMPLEMENTATION_ROADMAP.md:18`):

> No Render/Vercel provisioning, database migration, DNS change, secret creation, or public exposure without separate written authorization. Deployment is a blocked phase, not a default next step.

Supporting statements:

- Status table marks the Deployment Phase blocked (`:28`).
- Ledger row `Deployment authorization` records that no authorization exists (`:98`).
- Deployment note states no public deployment exists and nothing in the roadmap authorizes provisioning, migration, DNS, secrets, or public exposure (`:107`).
- The Deployment Phase section repeats the authorization requirement and states it is not a prerequisite for Phase 2, Phase 3, or Phase 4A (`:255-261`).
- The "must not be claimed" list forbids reporting a live deployment or an authorization that has no written record (`:522-523`).
- The stabilization report marks production deployment **Blocked** and names the hold (`PHASE_1_STABILIZATION_REPORT.md:289`), adds a deployment-hold-bypass risk (`:306`), and states that a local build or preview server is not a public deployment.

### P0-3 — Middleware order

`PHASE_1_STABILIZATION_REPORT.md:75` now reads:

> The effective request order is **request ID → CORS → structured server error → request body limit → rate limit**. This is the reverse of the `add_middleware` registration order in `backend/app/main.py:270-292`. Starlette wraps middleware so the last registered middleware is outermost; the request-ID function middleware is registered last and therefore runs first.

Verified against source: `backend/app/main.py:270` registers rate limiting first, `:271` body limit, `:276` structured server error, `:278` CORS, and `:286` the `@app.middleware("http")` request-ID function. Reversal is correct, and the in-source comment at `:268-269` ("Added first so they end up inside CORS and request-id in the final stack") confirms the intent.

### P0-4 — Orphaned stylesheet

`apps/main-web/src/styles.css` is now described everywhere as orphaned CSS with no importer, and explicitly **not** the Leaflet stylesheet:

- `PHASE_1_STABILIZATION_REPORT.md:142`, `:219`
- `SHARED_DESIGN_SYSTEM.md:15`, `:72`
- `IMPLEMENTATION_ROADMAP.md:82`, `:512`

Corrections also state that `App.tsx` imports `leaflet/dist/leaflet.css` (`PHASE_1_STABILIZATION_REPORT.md:219`) and that retiring `styles.css` requires a separate import/build audit rather than being a byproduct of Leaflet removal (`:204`; `SHARED_DESIGN_SYSTEM.md:475`; `IMPLEMENTATION_ROADMAP.md:312`).

Evidence: `apps/main-web/src/main.tsx:4-6` imports only `RootApp`, `tokens.css`, and `shell.css`; no file under `apps/main-web/src` imports `./styles.css`.

### P0-5 — 3D terminology

Terminology is now "MapLibre globe projection (not full 3D)" throughout, with the limitation stated wherever the capability appears:

- `GEOSPATIAL_3D_ARCHITECTURE.md:12`, `:32`, `:129`, `:422`
- `PHASE_1_STABILIZATION_REPORT.md:282` — "no geocentric scene graph, buildings, 3D Tiles, or volumetric depth"
- `IMPLEMENTATION_ROADMAP.md:519-526` — the "must not be claimed" list now forbids describing the projection as a full 3D scene or a geocentric engine

No document claims full 3D scene visualization as existing capability.

### P0-6 — Satellite gates

The satellite phase is split into four independently gated sub-phases with separate work, exit evidence, and blockers (`IMPLEMENTATION_ROADMAP.md:318-395`):

| Gate | Scope | Exit |
|---|---|---|
| 4A | Provider authentication and catalog verification, metadata only | Verified auth and catalog response recorded; no download |
| 4B | Authorized download and verified storage | Real product downloaded, checksum verified, quota and retention applied |
| 4C | Processing for one AOI | One AOI processed with a validated method and recorded uncertainty |
| 4D | Satellite UI and provenance | Product visible end-to-end from catalog metadata through result, with provenance |

Sequencing is stated at `:158`: 4A before 4B, 4B before 4C, 4A–4C before 4D.

The unsupported provider preference was removed. `:324` now reads: select a provider based on demonstrated download capability, not catalog coverage alone, and do not prefer CDSE or any other provider until download transport is demonstrated. Ledger rows map each capability to its gate (`:65-69`).

Evidence for the blocked state: `backend/app/main.py:228` sets `satellite_download_transport = None` and `:232` sets `satellite_processing_engine = None`; `backend/app/satellite/registry.py` reports `configured_not_verified` with `authentication_verified=False`.

### P0-7 — Semantic token axes

`SHARED_DESIGN_SYSTEM.md` §4.4 now defines three separate tables instead of one shared status palette:

| Axis | Tokens |
|---|---|
| Verification status (`:125-129`) | `--rq-verify-verified`, `--rq-verify-review`, `--rq-verify-rejected`, `--rq-verify-unverified`, `--rq-verify-unknown` |
| Hazard severity (`:135-139`) | `--rq-hazard-extreme`, `--rq-hazard-high`, `--rq-hazard-moderate`, `--rq-hazard-low`, `--rq-hazard-unknown` |
| Operational state (`:145-149`) | `--rq-op-assigned`, `--rq-op-active`, `--rq-op-complete`, `--rq-op-cancelled`, `--rq-op-blocked` |

Rules added:

- Axes may share base palette colors but must never share semantic tokens, labels, or icons (`:119`).
- Never reuse a verification token as a hazard-severity or operational-state token, even when the base color matches (`:154`).
- The rescue dashboard palette mappings are migration aids, not semantic permission; `--critical` → `--rq-bad` does not mean rejected verification and high hazard share a token.
- Chips are specified per axis (`:336-339`), and an assessed-risk chip uses the risk module's own token, never a verification or hazard token.
- The aliases are marked as proposed and not yet in `tokens.css`; they may map only to states the backend exposes.

### P0-8 — Shared map artifacts, worker, mobile sync

The single "shared renderer" claim was replaced with the two artifacts that exist:

- Tier 1 code block lists a shared desktop React map package for Main Website and Rescue Dashboard, and a separate mobile renderer bundle for the Citizen App WebView (`GEOSPATIAL_3D_ARCHITECTURE.md:72-73`).
- `PHASE_1_STABILIZATION_REPORT.md:186` states the Citizen App does not import the desktop package; it consumes the renderer-only globe bundle built by `npm run build:globe`, copied by `apps/citizen-mobile/tool/sync_globe_assets.sh`, and loaded through a WebView.
- The same paragraph states a desktop package release must never be described as updating mobile by itself.

Acceptance criteria added:

- Preserve the Vite worker `?url` import and `setWorkerUrl` call in `GeospatialMap.tsx`, and verify the production build resolves the worker (`IMPLEMENTATION_ROADMAP.md:297`; `GEOSPATIAL_3D_ARCHITECTURE.md:304`, `:325`; `PHASE_1_STABILIZATION_REPORT.md:186`).
- Keep the mobile globe path separate: build `dist-globe`, sync with `sync_globe_assets.sh`, run Flutter analysis/tests, and rebuild the APK whenever the renderer changes (`IMPLEMENTATION_ROADMAP.md:301`).
- Rescue reuse is scoped to desktop only in the decision summary (`GEOSPATIAL_3D_ARCHITECTURE.md:428`).

Evidence: `apps/main-web/src/components/GeospatialMap.tsx:11` imports the worker with `?url` and `:56` calls `setWorkerUrl`; `apps/citizen-mobile/tool/sync_globe_assets.sh:11-12` copies `dist-globe` to `assets/globe`; `apps/citizen-mobile/pubspec.yaml:31-35` bundles those assets.

---

## 4. Validation performed

All checks were run read-only against the four corrected documents. No tests, builds, migrations, network calls, or deployments were executed.

| # | Check | Result |
|---|---|---|
| 1 | All eight P0 findings present in revised documents | Pass — see §2 and §3 |
| 2 | Contradictory phase numbering | Pass — no "Phase 0 validation", no stale "Phase 1 validation baseline" |
| 3 | Deployment-first recommendations | Pass — no occurrence of "deployment-first", "deploy first", or "start with deploy" in any of the four documents |
| 4 | Incorrect middleware order | Pass — single statement, matching source, with reversal explained |
| 5 | "3D globe Verified" terminology | Pass — no verified-3D-globe claim; the only remaining full-3D phrasing is inside the prohibited-claims list |
| 6 | Satellite sub-phase gates | Pass — 4A/4B/4C/4D defined with separate exits; no provider preference remains |
| 7 | Separation of verification, hazard, operational tokens | Pass — three tables, three prefixes, explicit no-reuse rule |
| 8 | Mobile renderer synchronization and worker requirements | Pass — `build:globe`, `sync_globe_assets.sh`, Flutter analyze/tests, APK rebuild, `?url`/`setWorkerUrl` present in three documents |

Additional consistency checks:

- Evidence lines cited in the documents were re-verified against source: `backend/app/main.py:270-292`, `apps/main-web/src/components/GeospatialMap.tsx:11` and `:56`, `apps/main-web/src/lib/nav.ts:76-89`, `apps/citizen-mobile/tool/sync_globe_assets.sh:11-12`, `apps/citizen-mobile/pubspec.yaml:31-35`.
- The satellite fail-closed state was re-verified: `backend/app/main.py:228` and `:232`.

---

## 5. Scope compliance

| Restriction | Compliance |
|---|---|
| Modify only the four existing Phase 1 documents | Complied — only those four were edited; this report is the fifth, explicitly requested artifact |
| Do not modify the Phase 1.1 review | Complied — `docs/PHASE_1_1_DOCUMENTATION_REVIEW.md` untouched |
| Do not modify application source code | Complied — no file under `apps/`, `backend/`, or `shared/` was written |
| Do not delete, move, or rename files | Complied |
| Do not modify database, migrations, configuration, or environment files | Complied |
| Do not install dependencies | Complied |
| Do not run deployments or external API calls | Complied |
| Preserve existing accurate technical detail | Complied — counts, route lists, table inventories, and evidence citations were retained |
| Do not invent decisions or capabilities | Complied — proposed tokens are labeled proposed; satellite capabilities are labeled blocked; 3D is labeled projection-only |

Working-tree state: the four documents plus the Phase 1.1 review are untracked new files in this repository snapshot, so `git diff` shows no modifications; `git status --porcelain docs/` lists them as `??`. No tracked file was altered.

---

## 6. Unresolved issues and deliberate deferrals

1. **User-facing 3D label remains in source.** `apps/main-web/src/pages/OverviewPage.tsx:443` still has the aria-label `Interactive 3D globe, ... basemap, Asia and India facing the camera`. This is a source change and was out of scope for Phase 1.2. It should be corrected in the Phase 2 or Phase 3 code change, after which the label should read "globe projection".
2. **P1 corrections were not applied.** The following remain open from the Phase 1.1 review and are deferred to the validation baseline: measurable performance/accessibility/mobile exit thresholds (P1-12), test counts relabeled as static manifest counts (P1-13), Inter font loading decision (P1-6), GIBS native zoom 8 disclosure (P1-5), 1080px breakpoint (P1-1), contradictory radius mapping (P1-2), translucency in surface mapping (P1-3), contrast ratios unmeasured (P1-4), and missing dependency/risk rows (P1-14). Two adjacent P1 items required by corrected P0 text were applied because the corrected sentences would otherwise contradict themselves: "separate deployment targets" wording and the official-event ledger qualifier were reviewed, and the route-wording item (P1-9) was left for Phase 2 so the diff stays within P0 scope.
3. **Phase 2 has no approved CI policy.** The roadmap makes Phase 2 next, but repository administration (branch protection, required checks) and a contract-drift check do not exist yet.
4. **Workspace/package strategy is still undecided.** Phase 3 acceptance depends on a root workspace decision, which this correction pass did not make.
5. **No 3D performance budget exists.** The roadmap requires one before Phase 5 exit but defines no values; it must be set with measured baseline data.
6. **Deployment remains blocked.** Nothing in these documents authorizes provisioning, migration, DNS, secrets, or public exposure.

---

## 7. Next authorized step

Phase 2 — validation baseline and CI — requires separate approval. It should record actual test pass/fail output, name the known time-dependent backend test, add cross-application contract validation, and establish the CI policy that the roadmap currently assumes.

No implementation step should begin from this report alone.
