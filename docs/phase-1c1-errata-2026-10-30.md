# Phase 1C.1 — Errata and Supplemental Evidence

Date: 2026-10-30
Status: Documentation-and-evidence correction only. Phase 1D was not started.
Original completion report: `docs/phase-1c1-visual-intelligence-refinement-2026-10-30.md`
Original report SHA-256 before this pass: `747ab50d98ca19092c58fedfe14af090b084019e9dfa727554249efefe62e739`

This errata does not replace or overwrite the original completion report. It records four claims that the recovery audit found inaccurate or unverified, and it adds twelve previously undelivered responsive captures to `artifacts/phase-1c1/`.

No source code, backend code, database, APK, or environment file was changed in this pass. No ingestion or migration was run. No existing artifact was overwritten or deleted. No process was stopped or restarted. No git staging, commit, push, reset, clean, or checkout was performed.

## 1. Corrections

### 1.1 Events page URL state persistence

**Original claim (report §5):** "Filter/search/tab/page state stays in the URL hash so a reload reproduces the view."

**Actual behavior:** Only part of the Events page state is serialized.

- A tab change writes `view` and, if present, the current `q`; it also resets the local page to 1.
- The header search writes `q` and preserves the active `view`.
- The hazard filter, provider filter, freshness filter, "significant only" toggle, sort order, page number, and search text typed directly into the Events page are local component state.
- Typing in the Events page search box alone does not update the URL. A later tab change or header search can commit the current `q`, but reloading the hash resets the uncommitted filters, sort, and page.
- `initialQuery` and `initialView` are read from the hash on mount and synchronized when those hash values change, but there is no general URL-state synchronization for the remaining controls.

**Evidence:**

- `apps/main-web/src/pages/EventsPage.tsx:48-55` — local state for search, view, hazard, provider, freshness, sort, page, and significance.
- `apps/main-web/src/pages/EventsPage.tsx:60-70` — effects synchronize `initialQuery`/`initialView` and reset page on filter changes.
- `apps/main-web/src/pages/EventsPage.tsx:184-196` — `handleViewChange` serializes only `view` and `q`.
- `apps/main-web/src/pages/EventsPage.tsx:271-283` — search input updates local state only.
- `apps/main-web/src/RootApp.tsx:150-197` — header search writes `q` and preserves `view`; `initialQuery`/`initialView` are passed into the page.

**Impact:** A reload or shared URL reproduces the selected view tab and a committed `q`, but not the full filtered/sorted/paginated view. This does not affect count correctness or data provenance; it affects reproducibility of the UI state. The report's blanket statement is corrected here.

### 1.2 Actual search matching fields

**Original claim (report §5):** "Search matches only fields actually loaded: title, location, provider, external ID."

**Actual behavior:** Search still runs only against the loaded in-memory snapshot and never issues a provider/archive search, but the implemented search corpus is broader than the four-field list. `eventSearchText` concatenates:

- `event.title`
- `event.hazard`
- `event.hazard_label`
- `event.location.label`
- `event.source_severity`
- `event.source_status`
- for each source: `provider_name`, `provider_id`, `external_event_id`, `source_severity`, `source_status`

The search input placeholder lists only title, location, provider, and external ID. Its tooltip adds hazard and provider status. Neither enumerates every field in the implementation.

**Evidence:** `apps/main-web/src/lib/viewModel.ts:130-149` (`eventSearchText`), used by `filterEvents` at `src/lib/viewModel.ts:173`.

**Impact:** The report understated the searchable fields. The safety-relevant scope statement remains true: search is bounded to loaded records and is never described as global or provider-archive search.

### 1.3 Accessibility contrast verification

**Original claim (report §6):** "Contrast checked against the existing dark tokens."

**Actual status:** Unverified. No measured contrast ratios, automated accessibility report, Lighthouse/axe output, or dedicated contrast artifact exists in `artifacts/phase-1c1/` or the temporary verification directory. The only `contrast` occurrences found in the frontend styles are CSS filter functions, not measurements:

- `apps/main-web/src/styles.css:272` — `contrast(2.4)` inside a filter chain.
- `apps/main-web/src/styles/shell.css:2716` — `contrast(0.92)` inside a filter chain.

No WCAG conformance level should be claimed from this phase. The keyboard, focus-ring, semantic-heading, reduced-motion, and focus-trap behaviors are separately supported by source inspection and the browser keyboard probes; that is not a contrast measurement.

The report's related statement that "no existing accessibility support was removed" is also not provable against a baseline in this repository state (see §4).

### 1.4 Production `dist` freshness

**Original claim (report §8):** The production smoke test used "the built `dist`" and the build produced CSS 75.00 kB / JS 487.77 kB.

**Actual status:** The repository `dist` is stale and does not correspond to the build sizes cited in the report. A fresh temporary build at 10:13 matches the reported sizes; `dist` predates the latest source edits and was not rebuilt in this pass.

| Location | File | Modified | Bytes | SHA-256 |
| --- | --- | --- | ---: | --- |
| `apps/main-web/dist/` | `index.html` | 2026-10-30 08:07 | 635 | `cd420bed12bd83c7dfc829c6e4e54651a3ef91c138cdaacda29e9b097e4002ac` |
| `apps/main-web/dist/assets/` | `index-BWvcqmKf.css` | 2026-10-30 08:07 | 67,470 | `c2eac69ecfa94511b93d04ac5b69e35d1e5b6c428db61c88379d80298fe68183` |
| `apps/main-web/dist/assets/` | `index-CgwCJhh2.js` | 2026-10-30 08:07 | 458,096 | `f6b57c41fcfa5fade0b7166e72d50ef921e187deafc616593093ea09c83baa9f` |
| Temp `build-live/` | `index.html` | 2026-10-30 10:13 | 635 | `b43d48369f5c5240e2fe4486bcd0c550cb79b7aecaf43fc85d930233cb8100e7` |
| Temp `build-live/assets/` | `index-DG3eZQvi.css` | 2026-10-30 10:13 | 75,000 | `691c65df9d4a26aa9a05adabc3c6c9e2476629703a319922e64744fc96b2cda7` |
| Temp `build-live/assets/` | `index-DQncyiaj.js` | 2026-10-30 10:13 | 487,772 | `1a2f5ecfe2265d48b5ed7342d951d452abee1b8cd2bdb830de2215902e7d01c6` |

The latest source mtimes used to check this were 10:03 (`MapCanvas.tsx`, `MapPage.tsx`) and 09:56 (`shell.css`), both after the 08:07 `dist` build. The temporary build sizes match report §8; the repository `dist` hashes and sizes do not.

**Impact:** The production smoke evidence should not be cited as evidence that the repository `dist` is current. `dist` remains stale by instruction and was not rebuilt or replaced in this pass. The smoke screenshot's single console 404 also remains unidentified in its sidecar; it is not proven to be a favicon request.

## 2. Supplemental responsive evidence

Twelve existing captures were found in the temporary verification directory:

`C:\Users\ombha\AppData\Local\Temp\resqnet-phase1c1-verify\`

They were validated before copying and then copied additively with a `responsive-` prefix. The prefix avoids collisions with the already-delivered `<page>-<width>.png` names. No existing file was overwritten.

### 2.1 Validation performed

For each of the twelve PNGs:

- Verified the 8-byte PNG signature.
- Walked every PNG chunk and verified its CRC.
- Decompressed the IDAT payload and checked the scanline byte length against the IHDR width, height, bit depth, and color type.
- Confirmed IHDR width equals the sidecar `innerWidth`.
- Confirmed IHDR height equals the sidecar `screenshotHeight`.
- Confirmed sidecar `horizontalOverflow` is `false` and `offenders` is empty.
- Computed SHA-256 before and after copying; hashes match.

The sidecars do not contain a SHA-256 field for their own PNG. The hashes below were computed during this pass and are recorded here so the copies can be checked later.

### 2.2 Copied files

| Source (temp) | Added as (artifact) | Viewport | Document width | Overflow | Relationship to existing artifact |
| --- | --- | ---: | ---: | --- | --- |
| `r-overview-1280.png` | `responsive-overview-1280.png` | 1280×3950 | 1265 | none | New width |
| `r-overview-1024.png` | `responsive-overview-1024.png` | 1024×5491 | 1009 | none | Byte-identical to `overview-1024.png` |
| `r-overview-768.png` | `responsive-overview-768.png` | 768×7618 | 753 | none | Byte-identical to `overview-768.png` |
| `r-events-1280.png` | `responsive-events-1280.png` | 1280×2207 | 1265 | none | New width |
| `r-events-1024.png` | `responsive-events-1024.png` | 1024×2456 | 1009 | none | New width |
| `r-events-768.png` | `responsive-events-768.png` | 768×2516 | 753 | none | Byte-identical to `events-768.png` |
| `r-sources-1280.png` | `responsive-sources-1280.png` | 1280×1998 | 1265 | none | New width |
| `r-sources-1024.png` | `responsive-sources-1024.png` | 1024×2352 | 1009 | none | New width |
| `r-sources-768.png` | `responsive-sources-768.png` | 768×2681 | 753 | none | Distinct capture; differs from `sources-768.png` |
| `r-map-1280.png` | `responsive-map-1280.png` | 1280×1210 | 1265 | none | Byte-identical to `map-1280.png` |
| `r-map-1024.png` | `responsive-map-1024.png` | 1024×1310 | 1009 | none | Byte-identical to `map-1024.png` |
| `r-map-768.png` | `responsive-map-768.png` | 768×1373 | 753 | none | Byte-identical to `map-768.png` |

Each PNG also has its original `.json` sidecar copied beside it. The sidecars were copied byte-identically; they were not edited to add hashes.

### 2.3 SHA-256 of copied screenshots

```text
5b5b9699b5b9ae0a005d463f6faf7643a5e6d8fe56fae98105e592e39864f95f  responsive-overview-1280.png
91ae8f44572237ad6b4c80139ab2221c8b207db541ccd846aa8ba4b515768cac  responsive-overview-1024.png
ed114bf20ad952e073c858177c97eb0edc154b11564f7061862ad377d8cc83f4  responsive-overview-768.png
ccc97d11e3b052eecc31a489aad97225213b890a4f6c1843bf0f775f5a7dcb1b  responsive-events-1280.png
df184bee399a20408657e6c046416e83353b91f71a2fede7d6a70882d5b433c8  responsive-events-1024.png
04eecb1af76a0f44173d9c96c8aee4df6e2ad7122f4acab07326211da739a41c  responsive-events-768.png
568a8a1e3cb633f380ca6ccf1135a9f9b1e786d0b9ee332ffea112b956bebdc8  responsive-sources-1280.png
69a176e4a96de0170ce1d7992c3a8401c856c1b820884b7497531db11c265246  responsive-sources-1024.png
286cf220e250012147693cedb0520c0cdb49439a89f75f4cbc5406d952f451f0  responsive-sources-768.png
b2edf91fca2ee42a1f60cd18c6f0a0b6aa053eff58fe3824295cb76e1f875db8  responsive-map-1280.png
d9beea1b7f3b56ea159c0be32ad7a0ded4e7406cd8ba45f602bf121d86e44c74  responsive-map-1024.png
1dba7d2f24c007d2df95b00f748cb5427d1569fca4e3dcc5862734f46e7a3f36  responsive-map-768.png
```

### 2.4 Delivery effect

- Five previously undelivered page/width combinations are now present: overview-1280, events-1280, events-1024, sources-1280, and sources-1024.
- One distinct alternate Sources capture at 768 is now present. It differs from the already-delivered `sources-768.png`; both are preserved, and no attempt was made to decide which reflects a more desirable state.
- Six captures are byte-identical duplicates of already-delivered artifacts. They were copied because the approved pass requested all twelve; the duplicates are called out here so they are not mistaken for new independent evidence.
- The original 24 artifact PNGs were re-hashed after the copy against `responsive-metrics.json`: 24 entries checked, 0 mismatches.

## 3. Verification and constraints observed

- Original completion report remained unchanged; its SHA-256 is rechecked after this errata was written and recorded in the final delivery report.
- No source, backend, database, APK, or environment file was written.
- No operational database was opened for writes; the isolated preview DB hash remains `d1c17db438b3172ecdf187953f9ef3b00ab45130d6e0a5471addbedc0f486bf7`.
- Existing running processes on 5173, 8000, and 9333 were left running; 5174 remained stopped. No process was started or stopped.
- No git index, commit, branch, or working-tree state was intentionally changed.
- `apps/main-web/dist` was not rebuilt, replaced, or deleted.

## 4. Remaining gaps and unverified claims

1. **Contrast:** no measured ratios or WCAG compliance claim exists. This remains unverified.
2. **URL-state automation:** there is no automated test that reloads an Events URL and asserts that all filter/sort/page state is reproduced, because that behavior is not implemented.
3. **Page-level responsive/keyboard automation:** the responsive and marker-keyboard checks are browser probes and manual captures, not automated regression tests.
4. **Git baseline:** the repository has no tracked `HEAD` baseline in the audited state, so "no existing accessibility support was removed" and "no tests weakened" cannot be proven by diff.
5. **Stale `dist`:** the repository `dist` remains from 08:07 and does not match the 10:13 temporary build. It was deliberately not rebuilt in this documentation-only pass.
6. **Sidecar hash coverage:** the twelve copied sidecars do not carry their PNG SHA-256; the verified hashes are recorded in §2.3 instead.
7. **Production smoke 404:** the console 404 in the production smoke sidecar is still not identified with certainty as a favicon request.
8. **Historical captures:** the twelve captures are existing evidence from 2026-10-30 09:30–09:59. They were not regenerated, and live freshness has drifted since capture time.

Phase 1D was not started.
