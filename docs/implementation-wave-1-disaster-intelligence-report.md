# Implementation Wave 1 — Disaster Intelligence Modules

Date: 2026-11-03

Scope: Weather Intelligence, Earthquake Monitoring, Cyclone Monitoring, and
Wildfire Monitoring in the Main Website (`apps/main-web`).

Wave 2 has not been started. This report records what was implemented, which
data sources were exercised, what the live verification showed, and what
remains incomplete.

## Outcome summary

| Module | Sidebar entry | PLANNED label | Data source exercised | Result |
| --- | --- | --- | --- | --- |
| Weather Intelligence | `#/weather` | Removed | Backend weather adapter → Open-Meteo | Live current conditions, provider forecast window, provenance, failure state |
| Earthquake Monitoring | `#/earthquake` | Removed | Ingested USGS records (+ GDACS records in the same taxonomy) | 582 records, magnitude/depth filters, map points, preserved review state |
| Cyclone Monitoring | `#/cyclone` | Removed | Ingested GDACS cyclone records | 2 records, alert filters, point geometry only, no invented track |
| Wildfire Monitoring | `#/wildfire` | Removed | Ingested NASA EONET and GDACS fire records | 327 records, alert filters, point geometry only, no hotspot claim |

The four nav entries were converted from disabled "Planned" buttons to enabled
links in `src/lib/nav.ts`. The other 11 planned modules remain disabled and
labelled `Planned`.

## Shared architecture

The implementation reuses the existing stack rather than adding parallel
clients or map engines:

- Existing events API client and `events` endpoint (hazard, pagination,
  bounded reads); no second HTTP layer.
- Existing `GeospatialMap` MapLibre component and OpenStreetMap basemap.
- Existing `EventRow`, `EventDetail`, `ConnectionPanel`, `StatePanel`,
  `EventUnavailable`, badges, formatters and freshness helpers.
- Existing `useEventDetail` for the shared detail column.
- New small data hooks only where a page needs a bounded multi-hazard read:
  `useHazardEvents` (existing endpoint, ≤3 × 200 records, client dedupe) and
  the existing `useWeatherContext`.
- One new stylesheet, `src/styles/intelligence.css`, built on the existing
  tokens and responsive shell.

New files:

- `apps/main-web/src/pages/WeatherPage.tsx`
- `apps/main-web/src/pages/HazardMonitoringPage.tsx`
- `apps/main-web/src/styles/intelligence.css`
- `apps/main-web/src/lib/weather.ts` and `src/data/useWeatherContext.ts`
- `apps/main-web/src/lib/hazardMonitoring.ts` and `src/data/useHazardEvents.ts`
- pure helper tests `src/weather.test.mjs` and `src/hazardMonitoring.test.mjs`

Modified files:

- `apps/main-web/src/RootApp.tsx` — lazy routes for the four modules; hazard
  page remounts per module (`key`) so filters cannot leak across hazards.
- `apps/main-web/src/lib/nav.ts` — four enabled paths, titles, descriptions.
- `apps/main-web/src/components/EventRow.tsx` — optional provider metric line.
- `apps/main-web/src/test/entry.ts`, `src/nav.test.mjs`, `src/router.test.mjs`,
  `src/render.test.mjs`, `package.json` — test coverage for the new routes.

## Weather Intelligence

### Implemented

- Point target selection from a loaded event, map marker, right-click /
  long-press, or manual latitude/longitude, with query-string persistence and
  validation (±90 / ±180).
- Current conditions: temperature, apparent temperature, relative humidity,
  precipitation, rain, showers, wind speed, gusts, direction, cloud cover, WMO
  condition code, with provider notes on every model-derived field.
- Provider forecast window when returned: start/end, precipitation sum,
  maximum probability, minimum/maximum temperature, maximum wind speed.
- Missing provider fields render as "Not reported by provider"; no value is
  estimated or defaulted.
- Source block: provider, retrieval mode, attribution, licence, retrieval time,
  freshness/staleness window, cache status and TTL.
- Loading, error, unavailable and offline states; failed requests do not
  substitute values or a forecast.

### Data source

`GET /api/v1/weather/context?latitude=…&longitude=…` served by the backend
weather adapter (`open_meteo`, keyless), with a 60-second cache TTL and a
60-minute stale window. The page never calls the provider directly.

### Live verification

- API (`15.1, 80.5`): status `available`, temperature 27.4 °C, apparent
  27.7 °C, humidity 77 %, wind 35.4 km/h, gusts 55.4 km/h, direction 199°,
  precipitation 0.2 mm, 6-hour forecast window, freshness `current`,
  provenance `open_meteo`, licence CC BY 4.0.
- Browser (`32.95, -115.55`, target from a loaded event): temperature 18.8 °C,
  feels like 16.8 °C, humidity 46 %, wind 8.4 km/h, gusts 11.2 km/h,
  direction WSW 239°, cloud 3 %, clear sky; forecast 04:00→10:00 UTC with
  14.3–18.8 °C and 0.0 mm/0 %; freshness current; cache miss with 60 s TTL;
  attribution "Weather data by Open-Meteo.com"; all five provider limitations
  shown.
- Offline/failure state observed with the backend stopped: the page states
  that weather is not requested offline and does not substitute a demo
  forecast. Retry recovered after the backend restarted.

### Limitations and gaps

- Values are provider model data for a point, not rain-gauge observations.
- Only the provider-returned forecast window is shown; there is no historical
  weather archive or multi-day forecast UI.
- The request requires the configured backend and provider network access at
  query time; cached responses are server-side only.
- Weather context is not joined to incident verification or risk scoring.

## Earthquake Monitoring

### Implemented

- Bounded load of ingested `earthquake` records from the existing events
  endpoint, with reported-vs-loaded totals and explicit truncation handling.
- Loaded-record statistics: current/stale/unknown freshness, largest provider
  magnitude, depth coverage.
- Provider field coverage for magnitude, magnitude type, depth, PAGER alert,
  tsunami flag, USGS significance, MMI, CDI and station count.
- Search, freshness, magnitude-band filters (M ≥ 4.5, M 2.5–4.49, below
  M 2.5, not reported), and four sort orders.
- Map with provider event points, selected-record focus, coordinate counts and
  an explicit statement that a marker is not a footprint or affected area.
- Detail column with provider metrics, full shared `EventDetail` (timestamps,
  provenance, official source, review state) and preserved
  `verification_status`.

### Data source

Records already ingested into RESQNET from the USGS Earthquake Hazards Program
(GDACS earthquake records also fall in the same taxonomy and are labelled as
their own provider). The page makes no direct provider request.

### Live verification (isolated snapshot of ingested data)

- 582 loaded / 582 reported; 43 current, 539 stale, 0 unknown.
- Largest provider magnitude M 6; depth reported for 542 / 582.
- Providers: USGS Earthquake Hazards Program (542), GDACS (40).
- Magnitude ≥ 4.5 filter returned 39 matching records.
- Selected record M 4.6, 226 km NW of Port-Olry, Vanuatu: type `mb`, depth
  10 km, tsunami flag No, USGS significance 326, 29 stations, review state
  `Unverified`, USGS attribution and external ID shown.

### Limitations and gaps

- No provider archive search; filters apply only to the bounded records loaded
  by this page.
- Magnitude/depth are shown as supplied; missing fields are never estimated.
- No shake maps, intensity contours, damage or casualty estimates.
- Verification status is preserved and never upgraded by the page.

## Cyclone Monitoring

### Implemented

- Loads `cyclone` and `tropical_storm` records from the existing events
  endpoint.
- Provider alert filters (red, orange, green, other/unmapped, not reported),
  freshness, search and alert-aware sorting.
- Provider alert statistics and field coverage (alert level, severity value,
  provider event type, episode alert, country, ISO3).
- Map points only; coordinates counted and displayed without implying a
  footprint.
- Detail column shows a capability banner: a track is shown only when stored
  line geometry or an authoritative track attribute exists. Otherwise it
  states that no track/cone/wind-radii/intensity history is stored and that
  RESQNET does not draw or predict a path.

### Data source

Ingested GDACS cyclone records. Current official coverage was verified before
building the filters; the page does not add a provider.

### Live verification

- 2 loaded / 2 reported; 1 current, 1 stale; red 1, green 1; both records
  carry coordinates.
- "Red notification for tropical cyclone MURASU-26" (India, GDACS, 01 Nov
  2026 00:00 UTC): provider alert Red, severity value 157.4, event type `TC`,
  episode alert Red, ISO3 IND, review state `Unverified`.
- Detail state for this record: "No authoritative track for this record — no
  track, forecast cone, wind radii, or intensity history is stored… RESQNET
  does not draw or predict a cyclone path."
- "Official source link unavailable" is shown when the provider record has no
  URL; no link is invented.
- Moving from Earthquake (with an M ≥ 4.5 filter) to Cyclone originally kept
  the incompatible filter state and produced zero matches. This was fixed by
  remounting the workspace per module; the regression was re-tested and
  Cyclone now loads its 2 records with default filters.

### Limitations and gaps

- Only the current provider point is available for these records; no track,
  forecast, cone, wind radii or landfall time.
- The alert level is a provider label, not a RESQNET risk score, and does not
  predict movement.
- No intensity history or multi-agency consensus track.
- Provider archive search is not implemented.

## Wildfire Monitoring

### Implemented

- Loads ingested `wildfire` records (NASA EONET and GDACS) from the existing
  events endpoint.
- Provider alert filters (green observed, not reported observed, red/orange
  shown even at zero), freshness, search and alert-aware sorting.
- Alert statistics and provider field coverage; provider attribution per
  record and in aggregate.
- Map points only, with coordinate coverage stated.
- Detail capability banner: "Provider event point only" unless the provider
  stored a polygon or footprint attribute; the page explicitly does not claim
  satellite hotspot detection, perimeter, containment or burned area.

### Data source

Injected records already present from NASA EONET (199) and GDACS (128). No
satellite hotspot or perimeter provider is called.

### Live verification

- 327 loaded / 327 reported; 0 current, 327 stale; 128 with a provider alert,
  199 without; all 327 carry coordinates.
- Alert filter: green → 128 matching; not reported → 199 matching.
- Selected record "Green forest fire notification in Botswana" (GDACS):
  coordinates 21.72° S, 23.85° E, alert Green, severity value 6,266, event
  type `WF`, ISO3 BWA, review state `Unverified`.
- Detail state: "Provider event point only — no satellite hotspot layer, fire
  perimeter, or containment product is integrated or inferred."
- Empty state verified: a search with no matches produced "No records match
  these filters" with a working Clear filters action; no sample rows were
  substituted.

### Limitations and gaps

- EONET records in this scope carry no alert level; they remain visible as
  "Level not reported" rather than being assigned a severity.
- No satellite hotspot layer, fire perimeter, containment percentage or
  burned-area estimate.
- All loaded wildfire records were stale relative to the freshness window at
  verification time; freshness is provider-based, not fire-behaviour based.
- Provider archive search is not implemented.

## Failure, empty and regression verification

- Failure state: with the isolated backend stopped, all four pages render the
  shared connection panel and an offline/unavailable state naming the failure.
  No sample events, statistics, markers or forecasts are substituted. Retry
  recovered after the backend restarted.
- Empty state: verified on Wildfire with a no-match search; the state explains
  that the loaded scope has records but none match, and offers Clear filters.
- Regression: `#/events`, `#/incidents`, `#/sources`, `#/overview` and
  `#/geospatial` all loaded with live data and no offline banner after the
  changes.
- Navigation: at a 476 × 665 viewport the drawer lists the four modules as
  links and keeps the other 11 modules as disabled `Planned` buttons.
- Rescue Dashboard was not modified in this wave.

## Automated checks

| Check | Command | Result |
| --- | --- | --- |
| TypeScript | `apps/main-web: npm run typecheck` | Passed |
| Main Website tests | `apps/main-web: npm test` | 274 passed, 0 failed |
| Production build | `apps/main-web: npm run build` | Passed; emits lazy `WeatherPage` and `HazardMonitoringPage` chunks |
| Backend weather tests | `.venv/Scripts/python.exe -m pytest backend/tests/test_weather_context.py -q` | 27 passed |

## Security and data-integrity compliance

- No invented data or statistics: every displayed value comes from an ingested
  provider record or the weather adapter; missing values stay missing.
- No fabricated cyclone track or forecast path; no satellite hotspot claim.
- Verification status remains the provider/RESQNET review state and is never
  changed by these pages.
- No authentication or authorization code was modified or weakened.
- No production database reset or migration was performed. Verification used
  an isolated SQLite snapshot of already-ingested data on port 8110.
- No secrets, tokens or credentials were added or exposed. Open-Meteo requires
  no key; the backend weather configuration is unchanged.
- The Main Website and Rescue Dashboard were preserved; regression pages were
  re-checked.

## Remaining gaps / recommended next steps

1. Review this wave and the four module acceptance criteria; Wave 2 must not
   start before that review.
2. Decide whether authoritative cyclone track geometry (for example a
   provider that publishes track history) is authorized; only then extend the
   cyclone map beyond points.
3. Decide whether a fire-perimeter or satellite-hotspot provider is
   authorized; only then add footprint layers with explicit provenance.
4. Consider server-side hazard-scoped queries if record counts exceed the
   bounded client load; the UI already reports truncation.
5. Keep provider source URLs honest: several GDACS records have no URL and
   correctly show "Official source link unavailable".
