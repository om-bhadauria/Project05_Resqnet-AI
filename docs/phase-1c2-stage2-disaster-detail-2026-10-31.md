# Phase 1C.2 Stage 2 — Enhanced Disaster Detail Experience

Date: 2026-10-31
Status: implemented and verified against the running Phase 1C.2 Stage 1 preview
Scope: shared event detail experience on Overview, Global Disaster Map, and Disaster Events. No backend schema, ingestion, refresh, authentication, SMS, or rescue-dispatch changes.

## 1. What changed

The existing detail panel was extended rather than replaced. `EventDetail` remains the single component used by all three pages, and the existing list/map selection state continues to drive it. The event id already accepted by `GET /api/v1/events/{id}` is now also the shareable route parameter.

Added details:

- Identity: title, hazard, stable event id, provider status/severity with explicit "not a RESQNET risk score" wording, RESQNET review state.
- Location: provider location description, provider country/ISO3 when present, coordinates in WGS84, precise copyable coordinates, point-only note.
- Event information: occurrence, provider last update, RESQNET first ingestion, RESQNET last ingestion, freshness, primary provider/external id, attribution.
- Provider-reported impact: hazard-aware fields only when the provider supplied them; missing values are omitted, never rendered as zero.
- Timeline: chronological provider-occurrence, RESQNET first ingestion, provider last update, and RESQNET last ingestion. Provider first-publication time is shown as unavailable because it is not stored.
- Actions: Search on Google, Related news, View official source, Copy report link, Copy event details, Copy coordinates, Share.
- Provenance: one block per source record with external id, timestamps, safe official link(s), attribution, and licence.
- Provider attributes: merged, capped list for traceability.
- Unavailable state: shared links to missing/deleted records show an explicit unavailable panel with the requested id and no substitute record.

## 2. Files

Created:

- `apps/main-web/src/lib/eventDetail.ts`
- `apps/main-web/src/eventDetail.test.mjs`
- `apps/main-web/src/components/EventDetailActions.tsx`
- `apps/main-web/src/components/EventUnavailable.tsx`
- `docs/phase-1c2-stage2-disaster-detail-2026-10-31.md`
- `artifacts/phase-1c2-stage2/*.png` (browser evidence)

Modified:

- `apps/main-web/src/components/EventDetail.tsx`
- `apps/main-web/src/components/MapCanvas.tsx`
- `apps/main-web/src/components/Icon.tsx`
- `apps/main-web/src/data/useEventDetail.ts`
- `apps/main-web/src/lib/format.ts`
- `apps/main-web/src/lib/nav.ts`
- `apps/main-web/src/pages/EventsPage.tsx`
- `apps/main-web/src/pages/MapPage.tsx`
- `apps/main-web/src/pages/OverviewPage.tsx`
- `apps/main-web/src/RootApp.tsx`
- `apps/main-web/src/styles/shell.css`
- `apps/main-web/src/test/entry.ts`
- `apps/main-web/src/render.test.mjs`

No backend file, contract, migration, or database was changed.

## 3. Event detail architecture

`RootApp` derives `selectedEventId` from the `event` query parameter with the same parser used for links. It passes that id and an `onEventSelect` callback to `MapPage`, `EventsPage`, and `OverviewPage`. Each page keeps its existing local selection state in sync with the URL value; selecting a row or marker calls the shared callback, which updates the current route's query string without dropping unrelated parameters.

`useEventDetail` continues to render the list snapshot immediately and revalidate with `GET /api/v1/events/{id}`. A failed revalidation keeps the list snapshot visible with an error state; it does not blank the panel. A missing record renders `EventUnavailable` only when there is no snapshot.

`EventDetail` renders:

1. identity header (hazard, freshness, verification, close control, title, description);
2. action row and external-search disclaimer;
3. Event identity;
4. Location;
5. Event information;
6. Provider-reported impact;
7. Event timeline;
8. Provenance (per source);
9. Provider attributes;
10. footer disclaimer.

The layout reuses the existing detail rail and CSS variables. No second detail component, mapping library, or modal stack was introduced.

### Map selection

The selected event is now excluded from clustering and rendered as its own marker with the existing `is-selected` halo. Before this change, a shared link to an event inside a cluster showed the detail panel but no visibly selected point at the global zoom. Cluster counts exclude the separately rendered selected point; every record still appears exactly once. Clicking a region or Reset to world clears selection as before.

## 4. Search and news URL generation

`eventQuery(event)` builds a query from:

- event title;
- hazard label;
- location label;
- occurrence date (`YYYY-MM-DD`).

Empty parts are skipped. A hazard or location string already contained in the title is not repeated. The query is capped at 300 characters, and the event id is used only if every other field is empty.

Example observed for the live USGS event:

`M 4.4 - 14 km SE of Eureka Roadhouse, Alaska Earthquake 2026-10-30`

Search:

`https://www.google.com/search?q=<URL-encoded query>`

News:

`https://news.google.com/search?q=<URL-encoded query>&hl=en-US&gl=US&ceid=US%3Aen`

Both links use `target="_blank"` and `rel="noopener noreferrer"`. The panel states that Google results are external and are not verified official information or a RESQNET assessment. No Google result is scraped, embedded, or presented as a headline.

## 5. Official source implementation

`officialSourceLinks(source)` considers, in order:

1. `source.source_url` — "Open official source record";
2. `attributes.detail_url` — "Open provider detail page";
3. `attributes.eonet_link` — "Open EONET event page";
4. `source.raw_reference` — "Open provider reference".

Only trimmed `https:` URLs with a hostname, without embedded credentials, and at most 1000 characters are rendered. Duplicate URLs are collapsed. If a candidate exists but is rejected, the provenance block says the stored link was withheld. URLs are never guessed from event ids. Each source record renders its own links, so a multi-source event cannot imply that one provider's link covers another provider's record.

## 6. Timeline mapping

| Timeline row | Source field | Meaning |
| --- | --- | --- |
| Occurred (provider-reported) | `event.occurrence_at` | Provider event time |
| First reported by provider | none | Always unavailable with explanation |
| Provider last updated | newest `source.source_updated_at` | Latest provider-supplied update; never `retrieved_at` |
| RESQNET first ingested | `event.created_at` | Canonical record creation/first ingestion |
| RESQNET last ingested | newest `source.ingested_at` | Latest successful ingestion of provenance |

Available rows are sorted ascending by timestamp; unavailable rows are appended and visually marked with a hollow dot. Each row shows UTC first and a secondary local-time line. Occurrence, provider update, and ingestion remain separate labels and are never conflated. No synthetic updates are inserted.

## 7. Shareable report URL

Canonical in-app route:

`#/events?event=<event-id>`

`eventReportUrl` prefixes the current origin and pathname when available, so Copy report link returns an absolute URL; otherwise it returns the hash route. The report deliberately opens on Disaster Events, not on local map bounds or filters, so it does not depend on browser-local state.

Behavior:

- Direct load selects the requested event after the snapshot/detail request resolves.
- Refresh preserves the event parameter.
- Back/forward update the selection with the hash.
- Closing the detail, pressing Back to a URL without `event`, or clicking Clear selection removes only `event`; `q`, `view`, and other parameters are preserved.
- Missing/deleted records show "This event record is unavailable", the requested id, "No substitute event is shown", and Clear selection.
- Copy report link copies the absolute report URL. Copy event details copies the plain-text report. Share uses `navigator.share` when available, treats user cancellation as cancellation, and otherwise copies the report with the URL.
- Copy coordinates copies precise WGS84 values.

No login is required and no server record is created for sharing.

## 8. Live and Showcase behavior

Live mode uses the loaded provider snapshot and the detail endpoint. Search/news/official links are real URLs from stored fields or generated query parameters; timestamps are real stored timestamps.

Showcase mode:

- no event data, statistics, or markers are simulated;
- refresh remains disabled and explains why;
- the offline showcase panel replaces event content;
- shared `?event=` links no longer call the backend in showcase builds. `useEventDetail` now returns an explicit "records are not loaded in offline showcase mode" state without making a request. Browser resource timing after the fix showed zero fetch/XHR entries for the showcase page.

There are no demo event records in the showcase build, so a shared event link does not resolve there. That is intentional: the build does not fabricate a detail record.

## 9. Responsive, visual, and accessibility checks

- No horizontal overflow was measured at the 372px in-app browser width; the Events detail page reported `scrollWidth 357` against `innerWidth 372`.
- Desktop screenshots at 1440×1000 show the list/detail split and the map/detail overlay intact, with actions wrapping in two rows on the narrower map overlay.
- Mobile action buttons wrap into full-width rows; the timeline uses a vertical rule, hollow dots for unavailable entries, and both UTC and local time.
- Detail action links/buttons are real `<a>`/`<button>` elements. External links have discernible labels and `rel="noopener noreferrer"`; the close control has an accessible label; copy feedback uses `role="status"` and `aria-live="polite"`.
- The unavailable state uses the existing error panel (`role="alert"`) and a real Clear selection button.

Screenshots (captured from the running preview):

- `artifacts/phase-1c2-stage2/events-detail-1440.png` — desktop list + detail
- `artifacts/phase-1c2-stage2/map-detail-1440.png` — desktop map + detail overlay + selected marker
- `artifacts/phase-1c2-stage2/events-detail-372.png` — mobile detail header and actions
- `artifacts/phase-1c2-stage2/map-selected-372.png` — mobile map with separately rendered selected marker
- `artifacts/phase-1c2-stage2/map-detail-panel-372.png` — mobile map detail panel
- `artifacts/phase-1c2-stage2/events-impact-timeline-372.png` — provider-reported impact values
- `artifacts/phase-1c2-stage2/events-timeline-372.png` — chronological timeline and missing first-report row
- `artifacts/phase-1c2-stage2/events-missing-372.png` — missing-event state with requested id
- `artifacts/phase-1c2-stage2/showcase-372.png` — offline showcase without fabricated data

## 10. Verification results

Environment:

- Preview backend: `http://127.0.0.1:8123` (PID 8924), health `200`
- Preview web: `http://127.0.0.1:5174` (PID 23300), page `200`
- Preview DB: `C:/Users/ombha/AppData/Local/Temp/resqnet-1c2-preview-20261031/preview.db`
- The pre-existing services on other ports were not stopped or restarted.

Browser checks performed on the live preview:

- Row selection wrote `event=<id>` to `#/events`; the selected row and detail rendered.
- Direct load of `#/map?event=<id>` and `#/overview?event=<id>` opened the correct detail and close removed only `event`.
- Closing on the map removed the detail, selection halo, and `event` parameter.
- Missing id showed the unavailable panel, requested id, no substitute record, and Clear selection.
- With `q=zzz-no-match&view=current&event=<missing>`, Clear selection produced `#/events?q=zzz-no-match&view=current`.
- Refresh preserved the event link; Back/forward switched between two event records with the correct selected row; reload preserved the detail.
- Country/region was corrected to use only the provider `country` attribute; the USGS event no longer duplicates its place string as a country.
- Copy report link with a trusted click reported success; Share fell back to clipboard because `navigator.share` is undefined in the in-app browser.
- Google search/news and official-source links had the expected event-specific hrefs, opened with `_blank`, and the official source was `https://earthquake.usgs.gov/earthquakes/eventpage/aka2026vngzyw`.
- Showcase mode: refresh disabled, no events or markers, no API reads after the fix, and no substitute detail.

Automated checks:

- `npm test` in `apps/main-web`: 182 tests, 182 pass, 0 fail.
- `npm run typecheck`: pass.
- `npx vite build --outDir <system temp> --emptyOutDir`: success; CSS 82.76 kB, JS 521.04 kB; only the existing chunk-size warning.
- Backend: `.venv/Scripts/python.exe -m pytest --basetemp=<system temp> -q`: 215 passed, 3 skipped, 1 failed.
  - The failure is the pre-existing time-dependent test `tests/test_ingestion_service_phase1b.py::test_ingestion_inserts_canonical_event_and_updates_health` (`assert 'stale' == 'current'` against a fixed GDACS fixture). It is unrelated to Stage 2 and was not modified.

## 11. Limitations and honest gaps

- RESQNET does not store a provider first-publication timestamp. The timeline shows "First reported by provider: Not available" rather than deriving one from ingestion time.
- Impact values are limited to provider attributes. There are no RESQNET casualty, damage, or population estimates; missing values are omitted and the panel says so.
- Official links are only offered when a stored candidate is valid HTTPS. A legacy HTTP or malformed provider URL is withheld rather than rewritten.
- Country/region is shown only when a provider supplies a `country` attribute. The USGS `place` string is not relabelled as a country.
- The in-app browser has no `navigator.share`, so only the clipboard fallback could be exercised there. Clipboard writes require a trusted user click; programmatic clicks are rejected by the browser and are not an application defect.
- Desktop rendering was checked with headless Chrome at 1440×1000; mobile rendering was checked at 372×665 in the in-app browser. No physical-device browser pass was performed in this stage.
- Showcase contains no demo events. Shared event links intentionally do not resolve to fabricated records.
- Pre-existing stale empty-state copy on the Events page was observed but not changed in this stage.

## 12. Manual verification

1. Open `http://127.0.0.1:5174/#/events`.
2. Select a row; confirm the URL gains `?event=<id>` and the detail shows identity, location, information, impact, timeline, provenance, and attributes.
3. Reload; confirm the same event remains selected.
4. Use Back/Forward between two selected events; confirm row and detail follow.
5. Click Search on Google and Related news; confirm a new tab opens an event-specific Google query.
6. For a USGS event, click View official source; confirm an `https://earthquake.usgs.gov/...` page.
7. Click Copy report link, Copy event details, and Copy coordinates with real mouse clicks; confirm the feedback line.
8. Click Share; in a browser without Web Share, confirm the clipboard fallback message.
9. Close the detail; confirm only `event` disappears from the URL.
10. Open `#/events?q=test&view=current&event=<id>`, close, and confirm `q` and `view` remain.
11. Open `#/events?event=00000000-0000-0000-0000-000000000000`; confirm the unavailable state and Clear selection.
12. Open `#/map?event=<id>` and `#/overview?event=<id>`; confirm direct selection and close behavior.
13. Start a showcase build with `VITE_SHOWCASE_MODE=true`; confirm the offline panel, disabled refresh, no events, and no API requests.

Stage 3 was not started.
