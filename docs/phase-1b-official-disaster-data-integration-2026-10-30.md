# Phase 1B — Official Disaster Data Integration

Status: implemented and verified on 2026-10-30. Phase 1C has not started.

Scope: connect GDACS, NASA EONET, and the USGS Earthquake Hazards Program to the
Phase 1A hazard-neutral event model through a manually triggered backend
ingestion pipeline. No website, dashboard, map, or mobile UI was changed. No
FIRMS, IMD, CWC, Bhuvan, satellite processing, ML, alerts, SMS, rescue dispatch,
or production deployment work is included.

## 1. Provider endpoints and metadata

| Provider id | Feed | Format | Documented cadence | Attribution / licence |
|---|---|---|---|---|
| `gdacs` | `https://www.gdacs.org/xml/rss_24h.xml` | RSS 2.0 XML | 6 minutes (feed reference) | GDACS / European Commission JRC in cooperation with the UN; JRC disclaimer retained. No explicit dataset licence URL was found on the public feed reference page, so `license_url` is `null` rather than invented. |
| `eonet` | `https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=200` | EONET v3 JSON | Not stated in the public API documentation; `expected_update_interval_minutes` is `null` | NASA Earth Observatory Natural Event Tracker; each event's upstream source URL and id are retained. No dataset licence URL was stated, so it is `null`. |
| `usgs` | `https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/all_day.geojson` | GeoJSON FeatureCollection | 1 minute (GeoJSON summary feed documentation) | USGS Earthquake Hazards Program; USGS-authored data are public domain and no attribution is required. Licence URL: USGS copyrights and credits page. |

All three feeds are public and require no credentials. The registry therefore
stores `authentication.required = false` and no note. No rate limit, quota, or
SLA is claimed beyond what the provider documents.

## 2. Read APIs (existing Phase 1A surface)

No new public write or ingestion endpoint exists. Provider data is exposed
through the existing APIs:

- `GET /api/v1/events` — hazard, bbox, occurrence range, verification filter,
  bounded `limit`/`offset`.
- `GET /api/v1/events/{event_id}` — canonical event with all source records.
- `GET /api/v1/sources` and `GET /api/v1/sources/{source_id}` — registry and
  provider health.
- `GET /api/v1/hazards` — code-defined taxonomy.

Two additive response changes were required:

1. `SourceResponse` gained `last_ingestion_attempted_at`,
   `last_successful_ingestion_at`, `last_received_records`,
   `last_accepted_records`, `last_rejected_records`,
   `last_updated_records`, and `last_duplicate_records`.
2. `EventSourceResponse` gained `attributes`, a bounded scalar map of curated
   provider fields.

`source_registry.v1.json`, `provenance.v1.json`, and `data_freshness.v1.json`
were updated together with the code. `data_freshness.v1.json` now allows
`unavailable` for source health; canonical events never use that value.

## 3. Adapter architecture

```
backend/app/ingestion/
  adapter.py       ProviderAdapter protocol: fetch + parse only
  registry.py      fixed Phase 1B provider allow-list
  http.py          bounded httpx client, timeout, retry, size ceiling
  parsing.py       conservative scalar, timestamp, coordinate, hash helpers
  models.py        ProviderMetadata, NormalizedEvent, RejectedRecord, ProviderBatch
  errors.py        sanitized fetch/parse/configuration errors
  providers/
    gdacs.py       GDACS RSS adapter
    eonet.py       NASA EONET v3 adapter
    usgs.py        USGS GeoJSON adapter
  service.py       registration, validation, upsert, health, transactions
  cli.py           explicit manual ingestion command
```

Adapters own provider request construction and parsing. They never write to the
database and cannot bypass canonical validation. The shared service converts
`NormalizedEvent` values into Phase 1A `EventCreate` / `SourceRecordInput`
payloads, applies the unique identity rule, updates health, and owns
transaction boundaries.

Deterministic tests inject a fake `HttpClient`; no test in the default suite
performs network access.

## 4. Hazard mappings

GDACS event type to canonical hazard:

| GDACS | Canonical |
|---|---|
| `EQ` | `earthquake` |
| `TC` | `cyclone` |
| `FL` | `flood` |
| `VO` | `volcanic_activity` |
| `WF` | `wildfire` |
| `DR` | `drought` |
| `TS` | `tsunami` |
| other / unknown | `other` (raw type kept in `provider_event_type`) |

EONET category id to canonical hazard:

| EONET | Canonical |
|---|---|
| `earthquakes` | `earthquake` |
| `floods` | `flood` |
| `landslides` | `landslide` |
| `severeStorms` | `severe_storm` |
| `snow`, `tempExtremes` | `extreme_weather` |
| `volcanoes` | `volcanic_activity` |
| `wildfires` | `wildfire` |
| `drought` | `drought` |
| `dustHaze`, `manmade`, `seaLakeIce`, `waterColor`, unknown | `other` (raw category kept) |

USGS GeoJSON features with `properties.type == "earthquake"` map to
`earthquake`; every other USGS event type maps to `other` with
`usgs_event_type` preserved. Magnitude is never converted into a RESQNET risk
score or disaster class.

GDACS `severeStorms` (EONET) and `TC` (GDACS) intentionally do not use the same
canonical id above (`severe_storm` versus `cyclone`); this limits automatic
cross-provider cyclone candidate flags and is recorded as a Phase 1C
reconciliation question rather than silently re-mapped.

## 5. Normalization and provenance

Each provider record becomes one canonical event and one primary source record:

| Canonical field | GDACS | EONET | USGS |
|---|---|---|---|
| `external_event_id` | `eventtype + eventid`, else guid | event `id` | feature `id`, else `net + code` |
| `title` | item title / GDACS title | event title | USGS `title` |
| `description` | item or GDACS description | event description | not supplied (`null`) |
| coordinates / geometry | `georss:point` or `geo:lat`/`geo:long` | newest valid geometry | GeoJSON Point `[lon, lat, depth]` |
| `occurrence_at` | `fromdate` | earliest valid geometry date | `properties.time` |
| `source_updated_at` | `datemodified` | chosen geometry date, or close date if later | `properties.updated` |
| `source_url` | item link | first upstream source URL, else EONET link | USGS event page URL |
| `source_severity` | provider `alertlevel` (else severity text) | `null` (not supplied) | `PAGER <alert>` only when USGS supplies green/yellow/orange/red |
| `source_status` | `iscurrent` → `current` / `not_current` | supplied status, else `open` / `closed` derived from `closed` date | USGS `status` (`automatic` / `reviewed`) |
| retrieval / ingestion time | HTTP retrieval boundary | HTTP retrieval boundary | HTTP retrieval boundary |

Curated scalar attributes (maximum 32 keys, key pattern `^[a-z0-9_]{1,64}$`,
values bounded scalars) preserve useful provider detail without storing raw
payloads:

- GDACS: event type, episode, alert and episode alert levels/scores, severity
  text/value/unit, country, ISO3, bbox, GLIDE, calculation type, current flag,
  occurrence end, publication time, population.
- EONET: category ids/titles, close time, geometry counts, rejected-geometry
  flag, first/latest geometry dates, magnitude value/unit, primary source id,
  source count, EONET link.
- USGS: magnitude, magnitude type, depth km, place, significance, PAGER alert,
  review status, event type, network, code, tsunami flag, felt reports, CDI,
  MMI, station count, Dmin, RMS, gap, detail URL.

The source record also retains provider id/name, provider event id, source URL,
provider timestamps, RESQNET retrieval and ingestion times, attribution,
licence URL, a public-safe raw reference, and a SHA-256 hash of the normalized
provider content. No credentials, private paths, or raw payloads are stored.

Missing values remain missing. An invalid coordinate pair, geometry, or
timestamp becomes `null`; it is never replaced by a centroid, bounding box,
current time, or guessed severity. Invalid EONET geometry is flagged in
attributes while the event itself is retained.

## 6. Freshness and provider health

Two different signals are exposed and must not be conflated:

- **Event freshness** (`current`, `stale`, `unknown`) is computed only from
  provider-supplied `source_updated_at` timestamps across attached records.
  The Phase 1A window is 360 minutes. If no provider timestamp exists, freshness
  is `unknown`. A just-fetched record with an old provider timestamp is `stale`.
  Phase 1B tightened the Phase 1A rule that used retrieval time as a fallback;
  the Phase 1A test was updated to assert `unknown` for a retrieval-only record.
- **Source health freshness** (`current`, `stale`, `unknown`, `unavailable`)
  describes whether the provider is responding. `unavailable` means no
  successful fetch has ever completed and the latest ingestion attempt failed.
  A later failure after a successful fetch leaves freshness based on the last
  success and sets `last_error_category`; the failure is not hidden.

Health fields are updated only after an explicit ingestion run:

- `last_attempted_update_at` — last attempt of any kind.
- `last_ingestion_attempted_at` — last Phase 1B ingestion attempt.
- `last_successful_update_at` — last run that produced a usable provider
  document (not HTTP 200 alone).
- `last_successful_ingestion_at` — last run that persisted records or observed a
  valid empty feed.
- `last_received_records`, `last_accepted_records`, `last_rejected_records`,
  `last_updated_records`, `last_duplicate_records`.
- `last_error_category` — sanitized timeout, unavailable, rate_limited,
  invalid_response, unauthorized, configuration, or unknown.

An HTTP 200 response with malformed JSON/XML/GeoJSON, no expected document
shape, or zero valid records is not healthy. One invalid record is rejected
without losing valid records from the same batch.

## 7. Idempotency and duplicate handling

- Identity is `(source_id, external_event_id)`. A repeat of the same provider
  record returns the existing canonical event and counts as a duplicate.
- Identical normalized content refreshes retrieval metadata but does not rewrite
  canonical content.
- Changed provider content updates the source record and canonical event.
  Verification state, first detection time, duplicate flags, and any known field
  not supplied by the newer record are preserved.
- The Phase 1A unique constraint remains the final guard. A unique conflict
  inside the per-record savepoint is retried once so a concurrent insert is
  treated as an idempotent duplicate.
- Cross-provider near-matches (same canonical hazard, at most 50 km apart, within
  6 hours, different provider) are retained as separate events and flagged
  `suspected`. Nothing is merged and no event is auto-confirmed. Events without
  coordinates or occurrence time are never flagged.
- A citizen incident is never converted into an event, and a provider event is
  never treated as a verified citizen report.

## 8. Controlled ingestion command

From `backend/`:

```bash
python -m app.ingestion.cli --provider all
python -m app.ingestion.cli --provider gdacs
python -m app.ingestion.cli --provider usgs --max-records 25 --json
```

Options: `--provider {all,gdacs,eonet,usgs}`, `--database-url`,
`--timeout-seconds` (default 20), `--max-retries` (0–5, default 2),
`--max-records`, `--json`.

`all` runs providers whose registry row is enabled. An explicitly named provider
runs even if its registry row is disabled. The command first registers or
refreshes the three code-owned provider metadata rows without fetching them.
It requires an already-migrated database (`alembic upgrade head`) and never
creates or alters schema. Exit code `0` means no selected run failed; `1` means
at least one failed; `2` means an unusable invocation or database.

There is no public ingestion route, and normal application startup performs no
provider polling. Requests are bounded by a per-request timeout, a response-size
ceiling (5 MiB), and 0–5 transient retries with exponential backoff. Transient
conditions retried: timeouts, connection errors, HTTP 408/425/429 and 5xx.
Non-retryable 4xx responses are classified immediately.

## 9. Database migration

`backend/migrations/versions/20261030_0003_ingestion_health_and_attributes.py`
(revision `20261030_0003`, down revision `20261030_0002`) adds additively:

- `data_sources.last_ingestion_attempted_at`
- `data_sources.last_successful_ingestion_at`
- `data_sources.last_received_records`
- `data_sources.last_accepted_records`
- `data_sources.last_rejected_records`
- `data_sources.last_updated_records`
- `data_sources.last_duplicate_records`
- `event_source_records.source_attributes` (JSON)

The downgrade removes only these columns using batch alter table for SQLite.
No Phase 1A constraint, index, table, or existing column is changed.

## 10. Verification evidence

### Deterministic tests

New modules:

- `backend/tests/phase1b_support.py`
- `backend/tests/test_ingestion_providers_phase1b.py`
- `backend/tests/test_ingestion_http_phase1b.py`
- `backend/tests/test_ingestion_service_phase1b.py`
- `backend/tests/test_ingestion_api_phase1b.py`
- `backend/tests/test_real_connectivity_phase1b.py` (skipped unless
  `RESQNET_P1B_LIVE_DB` is set)

Coverage includes valid and missing provider fields, unknown categories,
invalid coordinates and timestamps, multi-geometry selection, malformed
XML/JSON/GeoJSON, HTTP timeout/connection/429/5xx/4xx/oversized responses and
retry backoff, per-record rejection, all-records-rejected health, partial
provider failure, commit rollback, idempotent repeats, provider updates,
non-erasure of known fields, unique-conflict retry, cross-provider duplicate
flags, multi-source rendering, event and source freshness, API filters, bbox,
pagination, detail, 404/422 behavior, contracts, and absence of a public
ingestion route.

Command (external basetemp, not the repository `backend/.test-tmp`):

```bash
python -m pytest -q --basetemp=<temporary-directory-outside-repository>
```

Result: **198 passed, 3 skipped** in 39.11 s. The 3 skipped tests are the
optional real-data read checks. The Phase 1A suite remains included; no test was
skipped or weakened. One Phase 1A freshness assertion was tightened from
`current` to `unknown` for a record that has only retrieval time, matching the
Phase 1B safety rule described above.

### Migration verification (isolated temporary database)

Database:
`C:/Users/ombha/AppData/Local/Temp/resqnet-p1b-migration-20261030-1/migration.db`

1. `alembic upgrade head` → `20261030_0003 (head)`.
2. Schema inspection: 10 application tables plus `alembic_version`; all seven
   ingestion-health columns and `source_attributes` present.
3. `alembic check` → `No new upgrade operations detected.`
4. `alembic downgrade 20261030_0002` → the seven columns and
   `source_attributes` were absent; Phase 1A columns remained.
5. `alembic upgrade head` → `20261030_0003 (head)`.

No existing operational database was opened or migrated.

### Real connectivity (manual, isolated database)

Database:
`C:/Users/ombha/AppData/Local/Temp/resqnet-p1b-live-20261030-1/live.db`
(fresh database, `alembic upgrade head`, then the CLI).

First run, `--provider all --timeout-seconds 20 --max-retries 2`:

| Provider | Received | Accepted | Rejected | Inserted | Updated | Duplicates | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| GDACS | 20 | 20 | 0 | 20 | 0 | 0 | succeeded |
| NASA EONET | 200 | 200 | 0 | 200 | 0 | 0 | succeeded |
| USGS | 189 | 189 | 0 | 189 | 0 | 0 | succeeded |

Second identical run:

| Provider | Received | Accepted | Rejected | Inserted | Updated | Duplicates | Status |
|---|---:|---:|---:|---:|---:|---:|---|
| GDACS | 20 | 20 | 0 | 0 | 0 | 20 | succeeded |
| NASA EONET | 200 | 200 | 0 | 0 | 0 | 200 | succeeded |
| USGS | 189 | 189 | 0 | 0 | 0 | 189 | succeeded |

Total persisted: **409 canonical events** (GDACS 20, EONET 200, USGS 189). The
second run inserted nothing, proving provider-id + external-id idempotency on
live data.

Read-only API verification against that database
(`RESQNET_P1B_LIVE_DB=... pytest tests/test_real_connectivity_phase1b.py -q -s`):
**3 passed**.

Observed through the APIs:

- 409 events; providers `{"eonet": 200, "gdacs": 20, "usgs": 189}`.
- Hazards: earthquake 205, wildfire 194, severe_storm 5, other 3, cyclone 2.
- Duplicate status: 391 `none`, 18 `suspected`, 0 `confirmed`. All 18 were USGS
  earthquakes near matching GDACS earthquake records; both records were
  retained. No merge occurred.
- Event freshness: 52 `current`, 357 `stale`, 0 `unknown` in that snapshot.
  Stale provider records were not presented as current.
- Source health: all three had a successful update and ingestion timestamp and
  no error category; counters matched the second run.
- Hazard filtering: earthquake 205, wildfire 194, flood 0 (no flood in the
  current 24-hour feeds, returned as a valid empty result).
- Bbox and pagination returned consistent totals; detail and provenance
  contracts validated; missing event returned 404; invalid hazard returned 422
  `validation_error`.

These counts are a point-in-time snapshot of live provider feeds, not a
guarantee of future volume.

## 11. Limitations and unresolved items

- GDACS: no explicit dataset licence URL was found on the public feed reference
  page. Attribution and the JRC disclaimer are stored; commercial reuse terms
  remain unresolved. Hazards outside the documented event-type set become
  `other`.
- NASA EONET: the public documentation does not state an update cadence, quota,
  or dataset licence. `expected_update_interval_minutes` and `license_url` are
  `null`. Request volume is bounded by the explicit `limit` and manual runs.
  Status is derived from the `closed` date when no explicit status exists.
  Only the first category is used for the canonical hazard; multiple categories
  are preserved in attributes.
- USGS: magnitude, depth, significance, and PAGER alert are retained, but
  magnitude is not a disaster-severity scale and is never converted into one.
  `source_severity` is `null` unless USGS supplies a PAGER alert. USGS supplies
  no description, so `description` is `null`.
- Cross-provider duplicate detection is heuristic and non-destructive. EONET
  `severeStorms` and GDACS cyclones use different canonical hazards, so some
  cyclone near-matches are not flagged.
- Source freshness is provider-health freshness, not event-data freshness. A
  provider can be `current` while its latest event data is `stale`.
- Only SQLite was exercised. No PostgreSQL/PostGIS claim is made. GeoJSON is
  stored as JSON without spatial indexing.
- No authenticated ingestion service exists; the CLI is an operator command.
  There is no scheduler, queue, or background polling.
- Live connectivity depends on the external providers; this document records
  the observed 2026-10-30 snapshot, not an uptime guarantee.
- No website, dashboard, map, or mobile consumption of these events was added.

## 12. Phase 1C handoff (not started)

Phase 1C may consider, only after explicit approval:

- authenticated operational ingestion scheduling and run history;
- timeline-aware cross-provider reconciliation and a review workflow for
  `suspected` duplicates;
- provider-specific licence review and approval for GDACS/EONET reuse;
- PostgreSQL/PostGIS evaluation with a tested migration path;
- UI consumption of event freshness, provenance, and provider health;
- additional providers (FIRMS, IMD, CWC, Bhuvan) under separate authorization.

Phase 1C must preserve the separation between provider severity, RESQNET risk,
verification status, citizen incidents, and operational incident state.
