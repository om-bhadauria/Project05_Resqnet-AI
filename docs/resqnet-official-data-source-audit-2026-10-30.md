# RESQNET AI — Official Disaster Data Source Audit (2026-10-30)

**Phase:** 0 — research and feasibility only. No feed was ingested, no key was requested, no credential was used.
**Scope:** official/public disaster data relevant to a global multi-hazard platform, with an India-specific access assessment.
**Companion documents:** [master product audit](resqnet-master-product-audit-2026-10-30.md) · [feature completion matrix](resqnet-feature-completion-matrix-2026-10-30.md) · [website/mobile architecture](resqnet-website-mobile-architecture-2026-10-30.md) · [phase roadmap](resqnet-phase-roadmap-2026-10-30.md)

---

## 1. Method and evidence standard

- Official provider documentation and portals were fetched directly where possible.
- No government registration, key request, or terms acceptance was performed.
- Where a page was blocked, redirected, or silent, the finding says so and the source is marked **Unverified**. No endpoint, field, limit, or licence is invented.
- Rate limits and update cadences are quoted only when an official page stated them. "Not documented" means exactly that.
- External aggregators (GDACS, EONET) are treated as **official aggregator feeds**, not as the original seismic/hydrological authority. Their provenance must remain visible downstream.

Research date: 2026-10-30.

---

## 2. Summary verdict

| Source | Access | Auth | Formats | Global | Key hazards | Cadence | Rate limit | Feasibility | Confidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **GDACS** | Public | None documented | JSON/XML (quickstart); RSS advertised | Yes | EQ, TC, FL, VO, DR, WF | Site states feeds update each minute | Not documented | **High** | Medium-high |
| **NASA EONET v3** | Public | None | JSON/GeoJSON; RSS/ATOM | Yes | Storms, fire, volcanoes, quakes, floods, landslides, drought, dust, snow, temp extremes | Not documented | Not documented | **High** | High |
| **USGS Earthquake** | Public | None | GeoJSON; FDSN XML/GeoJSON/CSV/QuakeML | Yes | Earthquake | Feeds update every minute | Not documented | **High** | High |
| **NASA FIRMS** | Public with free MAP_KEY | MAP_KEY | CSV (area API) | Yes | Wildfire / thermal anomalies | URT < 60 s; RT < 60 min | **5,000 transactions / 10-minute interval** | **High** (key required) | High |
| **IMD (India)** | Portal exists; API portal linked | Unverified | Unknown | India | Weather, cyclone, heat, rain | Unknown | Unknown | **Low / blocked** | Low |
| **CWC / FFS (India)** | Web + app | Unverified | Unknown | India | Flood | Unknown | Unknown | **Low / blocked** | Low |
| **ISRO Bhuvan** | Portal exists; redirects | Unverified | Unknown (OGC possible) | India/regional | Cyclone, drought, EQ, flood, fire, landslide | Unknown | Unknown | **Low / blocked** | Low |
| **Open-Meteo** (already integrated) | Public | None | JSON | Yes | Rainfall context | Model updates; adapter caches | Provider policy applies | Already working | High |

**Conclusion:** a meaningful multi-hazard global MVP can be built with **GDACS + EONET + USGS** without any key or registration, and **FIRMS** with a free key. India-specific official feeds cannot be planned as dependencies until access is confirmed in writing.

---

## 3. Source-by-source findings

### 3.1 GDACS — Global Disaster Alert and Coordination System

| Item | Finding |
| --- | --- |
| Operator | European Commission JRC / UN OCHA partnership |
| Base URL | `https://www.gdacs.org` |
| API root | `https://www.gdacs.org/gdacsapi/api` |
| Event list example | `https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH` |
| Documentation | GDACS API quickstart PDF (v1, 2025): `https://www.gdacs.org/Documents/2025/GDACS_API_quickstart_v1.pdf` |
| Interactive docs | `https://www.gdacs.org/gdacsapi/swagger/index.html` (JS-rendered; no text content retrievable) |
| Authentication | None documented in the quickstart |
| Formats | JSON/XML per quickstart; RSS/GeoJSON/KML are advertised by GDACS properties but the full matrix was not re-confirmed in this audit |
| Hazards | Earthquakes and tsunamis, tropical cyclones, floods, volcanoes, drought, wildfire |
| Coverage | Global, event-level with alert levels (Green/Orange/Red) |
| Cadence | Public site states feeds update **each 1 minute**; quickstart does not state a formal cadence |
| Rate limit | Not documented |
| Terms | Free use under JRC disclaimer; no liability for damage arising from use |
| Backend feasibility | **High.** Poll event list by hazard/date, store source record, map to internal event model. |
| Main limitations | Aggregated/secondary source; alert level is not a local risk assessment; exact field schema must be captured from a real response before coding; no documented SLA; no formal rate limit means polite polling is our responsibility. |
| Confidence | Medium-high |

Verification notes:

- The quickstart was retrievable and confirmed base URL, event-list path, and no documented auth/rate limit.
- `https://www.gdacs.org/gdacsapi/swagger/v1/swagger.json` was blocked by the audit environment classifier, so the OpenAPI schema could not be read.
- `https://www.gdacs.org/about.aspx` returned 404; the site root supplied the "each 1 minute" and free-use statements.
- No live API call was made; response shape beyond documentation is unconfirmed.

### 3.2 NASA EONET v3 — Earth Observatory Natural Event Tracker

| Item | Finding |
| --- | --- |
| Operator | NASA Earth Observatory |
| Documentation | `https://eonet.gsfc.nasa.gov/docs/v3` |
| Base URL | `https://eonet.gsfc.nasa.gov/api/v3` |
| Authentication | None |
| Formats | JSON and GeoJSON; RSS/ATOM also offered by the service |
| Parameters | `source`, `category`, `status`, `limit`, `days`, `start`, `end`, `magID`, `magMin`, `magMax`, `bbox` |
| Categories (documented) | Severe storms, wildfires, volcanoes, sea/lake ice, earthquakes, floods, landslides, drought, dust/haze, snow, temperature extremes, manmade, water color |
| Coverage | Global, event-based with geometries and source links |
| Cadence | **Not documented** |
| Rate limit | **Not documented** |
| Terms | NASA open data; attribution expected; exact terms not restated on the docs page |
| Backend feasibility | **High.** Category filter maps cleanly to a hazard taxonomy; event geometry and source URLs are directly usable. |
| Main limitations | Not a warning service; some categories are not disasters (ice, water color); event granularity varies; update latency and completeness differ per upstream source; no rate-limit guidance means conservative polling. |
| Confidence | High for API shape; low for cadence/quota |

### 3.3 USGS Earthquake Hazards Program

| Item | Finding |
| --- | --- |
| Documentation | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php` |
| Real-time feeds | GeoJSON summary feeds (past hour/day/week/month; magnitude filters) |
| Query API | FDSN event service: `https://earthquake.usgs.gov/fdsnws/event/1/` |
| Authentication | None |
| Formats | GeoJSON; FDSN supports XML, GeoJSON, CSV, QuakeML |
| Coverage | Global seismic network |
| Cadence | Official feed page states updates **every minute** |
| Rate limit | Not documented |
| Guidance | Official FDSN page states automated applications should use the real-time GeoJSON feeds because they have the best performance |
| Backend feasibility | **High.** Poll summary feed, map magnitude/depth/place/time, keep USGS event ID for idempotency. |
| Main limitations | Earthquakes only; magnitude revisions occur (same ID, updated values); "did you feel it" and ShakeMap are separate products; no tsunami warning status in the event feed. |
| Confidence | High |

### 3.4 NASA FIRMS — Fire Information for Resource Management System

| Item | Finding |
| --- | --- |
| Documentation | `https://firms.modaps.eosdis.nasa.gov/api/area/` |
| Area endpoint pattern | `/api/area/csv/[MAP_KEY]/[SOURCE]/[AREA]/[DAYS]` |
| Authentication | Free **MAP_KEY** registration |
| Format | CSV |
| Coverage | Global thermal anomaly / active fire detections (MODIS, VIIRS) |
| Latency | Ultra real-time **< 60 seconds**; real-time **< 60 minutes** (per official page) |
| Rate limit | **5,000 transactions per 10-minute interval**; larger transactions may count as multiple |
| Terms | NASA open data; attribution and usage guidance apply |
| Backend feasibility | **High**, with server-side key storage and quota-aware polling. |
| Main limitations | Detections are not confirmed wildfires; false positives from industry/heat; clustering required; CSV parsing and source/version metadata; key must never reach a browser; global polling can burn quota quickly; historical archive is a separate product. |
| Confidence | High |

### 3.5 India Meteorological Department (IMD)

| Item | Finding |
| --- | --- |
| Portal | `https://mausam.imd.gov.in/` |
| API reference on portal | Links to `https://api.imd.gov.in` (IMD API) |
| Public documentation | **None retrieved.** The portal does not publish endpoints, key policy, formats, limits, or SLA. |
| Authentication | **Unverified**; likely registration/key-based, but not confirmed |
| Coverage | India: weather forecasts, warnings, cyclones, heat, rainfall |
| Backend feasibility | **Low until access is confirmed.** Do not design a dependency on undocumented access. |
| Attempts | `https://api.imd.gov.in` fetch was blocked by the environment classifier; earlier web searches for IMD were also blocked. |
| Confidence | Low |

What would change the verdict: a written data-sharing/API agreement, published endpoint documentation, a sandbox key, and explicit redistribution terms.

### 3.6 Central Water Commission (CWC) and Flood Forecasting (FFS)

| Item | Finding |
| --- | --- |
| Portal | `https://cwc.gov.in/` (fetch blocked) |
| Flood forecast portal | `https://ffs.india-water.gov.in/` (page shows a QR code for an app and visitor statistics; no documented API or data format) |
| Public documentation | **None retrieved** |
| Authentication | **Unverified** |
| Coverage | India river basins and forecast stations |
| Backend feasibility | **Low until access is confirmed.** |
| Confidence | Low |

The FFS portal is usable by a human in a browser/app; that is not the same as a machine-readable public API. No scraping strategy should be assumed without terms review.

### 3.7 ISRO Bhuvan — disaster services

| Item | Finding |
| --- | --- |
| Portal | `https://bhuvan.nrsc.gov.in/disaster/disaster.php` |
| Observed redirect | 301 to `https://bhuvan-app1.nrsc.gov.in/disaster/disaster.php/disaster.php` |
| Content retrieval | Redirected page was blocked by the audit environment classifier |
| Hazards advertised (prior retrieval) | Cyclone, drought, earthquake, flood, forest fire, landslide |
| Services | OGC WMS/OGC services are commonly associated with Bhuvan, but **no service URL or licence was verified in this audit** |
| Authentication | **Unverified**; registration likely for some layers |
| Backend feasibility | **Unverified.** |
| Confidence | Low |

No WMS URL, layer name, key policy, or update cadence is asserted here. A future phase must confirm them with NRSC before use.

### 3.8 Open-Meteo (existing dependency)

| Item | Finding |
| --- | --- |
| Role today | Read-only rainfall context for the point-risk heuristic |
| Key | None |
| Adapter | `backend/app/weather/provider.py`, 5 s timeout, 12 hourly values, UTC |
| Cache | Bounded TTL/LRU, successes only |
| Limitations | Model output, not gauge observation; single provider; no official warnings; no multi-day series; provider rate policy must be respected at scale |
| Verdict | Suitable for context, not for disaster detection |

---

## 4. Hazard-to-source coverage matrix

Legend: **P** primary practical source for MVP, **S** supporting, **—** no public source identified in this audit.

| Hazard | GDACS | EONET | USGS | FIRMS | IMD | CWC/FFS | Bhuvan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Earthquake | P | S | P | — | — | — | S |
| Tsunami | P (as part of EQ/TC alerts) | — | — | — | U | — | U |
| Tropical cyclone | P | S (severe storms) | — | — | U | — | U |
| Flood | P | S | — | — | U | U | U |
| Wildfire | P | S | — | P | — | — | U |
| Landslide | — | S | — | — | U | — | U |
| Volcano | P | S | — | — | — | — | — |
| Drought | P | S | — | — | U | — | U |
| Heatwave | — | S (temperature extremes) | — | — | U | — | — |
| Severe storm | S | P | — | — | U | — | — |
| Urban waterlogging | — | — | — | — | U | U | U |

MVP implication: GDACS + EONET + USGS gives event-level coverage for eight of the ten required hazards; wildfire detection improves materially with FIRMS; heatwave and urban waterlogging remain weak without India-specific access or a numerical weather model.

---

## 5. Recommended ingestion architecture (design only)

```
Source registry (metadata: owner, licence, cadence, auth, attribution, health)
        │
        ├── Adapter: GDACS      (public, poll)
        ├── Adapter: EONET      (public, poll)
        ├── Adapter: USGS       (public, poll)
        ├── Adapter: FIRMS      (MAP_KEY, quota-aware)
        └── Adapter: IMD/CWC/Bhuvan (disabled until access confirmed)
        │
        ▼
Raw source record store (payload reference, fetched_at, hash, parser_version)
        │
        ▼
Normalizer → Hazard taxonomy mapping → Event candidate
        │
        ▼
Dedupe/cluster (source IDs, geometry/time proximity, title similarity)
        │
        ▼
Disaster event store (hazard, geometry, severity, time window, status, confidence)
        │
        ├── Read API → map, lists, detail, analytics
        └── Provenance → every UI element shows source + timestamp + licence
```

Design rules:

1. **Source records are immutable.** Re-fetch creates a new record; derived events reference the records used.
2. **No silent merging.** Cross-source dedupe produces a link with a confidence and can be reviewed; original events remain queryable.
3. **Freshness is a first-class field.** Each source has last success, last attempt, error count, and a staleness threshold.
4. **Quota budgets are enforced in code.** FIRMS polling must be planned against 5,000 transactions / 10 minutes and never polled per user.
5. **Attribution is contractual.** Every event carries source name, source URL, licence, and retrieval time; the UI renders them.
6. **Kill switches per source.** A failing or non-compliant source can be disabled without redeploying the product.
7. **No citizen data in source records.** Incident reports remain a separate evidence stream.

Implementation constraints:

- Prefer scheduled server-side polling over per-request calls; cache reads.
- Store geometry in a way that supports both SQLite (development) and PostGIS (target). The current `location_wkt` string is not sufficient for spatial queries at global scale.
- Use provider IDs for idempotency; hash payloads to detect revisions.
- Keep raw payload retention bounded and compliant with each licence.

---

## 6. What can be built without any registration

| Capability | Sources | Caveat |
| --- | --- | --- |
| Global earthquake layer | USGS real-time GeoJSON | Revisions and magnitude updates |
| Global cyclone/flood/volcano/drought/wildfire event layer | GDACS | Aggregated alert levels, not local truth |
| Broader natural-event layer | EONET | Includes non-disaster categories; cadence undocumented |
| Rainfall context | Open-Meteo (existing) | Model data, not observations |
| Wildfire detections | FIRMS | **Requires free MAP_KEY** (not zero-registration) |

This is enough to make Phase 1 genuinely global and real, with honest provenance, without pretending to have official Indian government feeds.

---

## 7. What must not be claimed

- Do not claim IMD, CWC, or Bhuvan integration until access is documented and tested.
- Do not present GDACS alert colours as RESQNET risk levels; they are different scales with different meanings.
- Do not present EONET categories as disaster severity.
- Do not present FIRMS detections as confirmed fires.
- Do not present Open-Meteo model rainfall as gauge observations.
- Do not imply that absence of an event means safety.
- Do not call an aggregated feed "official government data" without naming the originating authority.

---

## 8. Licensing and attribution checklist (before ingestion)

For each source, record in the registry:

1. Owner/operator and canonical URL.
2. Licence or terms URL and the date reviewed.
3. Redistribution and caching permissions.
4. Required attribution text and logo rules.
5. Commercial-use restrictions.
6. Rate/quota limits and backoff policy.
7. Retention limits for raw payloads.
8. Contact/escalation for access issues.
9. Whether derived products may be published.
10. Whether the source asserts fitness for emergency use (most do not).

No source in this audit stated fitness for life-safety decisions. The product must carry that disclaimer independently.

---

## 9. Unresolved research items

| # | Item | Status | Next action |
| --- | --- | --- | --- |
| 1 | IMD API documentation, key policy, formats, limits | Unresolved (blocked) | Request official documentation/access through IMD |
| 2 | CWC/FFS machine-readable access | Unresolved (blocked) | Confirm with CWC; do not scrape |
| 3 | Bhuvan OGC endpoints, layer names, licence | Unresolved (blocked) | Confirm with NRSC/Bhuvan |
| 4 | GDACS exact rate limit and SLA | Not documented | Capture from a real response and operationally self-limit |
| 5 | GDACS full format matrix (RSS/GeoJSON/KML) | Partial | Verify against live endpoints in a sandbox |
| 6 | EONET update cadence and quota | Not documented | Measure over a trial period; poll conservatively |
| 7 | USGS revision semantics | Partially documented | Handle same-ID updates idempotently |
| 8 | FIRMS terms for derived public maps | Not reviewed in detail | Read NASA data policy before publishing |
| 9 | Tsunami-specific authoritative feed | Not identified | Evaluate PTWC/NTWC/NOAA later; not researched here |
| 10 | Heatwave official global feed | Not identified | Consider numerical weather model thresholds with explicit method labelling |

---

## 10. Audit tool errors (verbatim)

| Target | Error |
| --- | --- |
| `https://www.gdacs.org/gdacsapi/swagger/v1/swagger.json` | `Error: Auto mode: action blocked by classifier — Stage 2 classifier error — blocking based on stage 1 assessment` |
| `https://api.imd.gov.in` | Same classifier block |
| `https://cwc.gov.in/` | Same classifier block |
| `https://indiawris.gov.in/` | Same classifier block |
| `https://bhuvan-app1.nrsc.gov.in/disaster/disaster.php/disaster.php` | Same classifier block |
| `https://www.gdacs.org/about.aspx` | `HTTP ERROR: Fetching ... returned 404 Not Found.` |
| IMD/CWC web searches (earlier attempt) | `Error: Auto mode: action blocked by classifier — Stage 2 classifier error — blocking based on stage 1 assessment` |

These errors affected only the depth of documentation review. They do not change the conservative verdicts above.

---

## 11. Recommendation for Phase 1

1. Implement the **source registry and event model** first; adapters second.
2. Ship **GDACS + EONET + USGS** as the first three adapters; they need no keys and together cover the core hazard set.
3. Add **FIRMS** only after server-side key storage and a quota budget are in place.
4. Keep **IMD/CWC/Bhuvan** in the registry as `unavailable` with a visible reason; never fake their data.
5. Surface **source health, last sync, and attribution** on the Data Sources page from day one.
6. Do not build alert delivery until governance (approval, suppression, audit) exists.
