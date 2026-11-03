# RESQNET AI — Phase 1A Hazard-Neutral Foundation (2026-10-30)

**Phase:** 1A — architecture and shared contracts only.
**Status:** implemented and verified on SQLite against isolated temporary databases.
**Not started:** external ingestion, website, mobile, dashboards, alerts, deployment, Phase 1B.
**Baseline preserved:** the five Phase 0 audit documents and the original feature matrix are unchanged. The updated matrix is a new dated copy: [resqnet-feature-completion-matrix-2026-10-30-phase1a.md](resqnet-feature-completion-matrix-2026-10-30-phase1a.md).

---

## 1. Scope and outcome

Phase 1A adds a reusable, hazard-neutral backend foundation for a global multi-hazard platform while preserving the existing flood/urban-waterlogging product.

What now exists:

- A versioned, code-defined hazard taxonomy with 14 identifiers and a documented legacy incident mapping.
- A canonical disaster event entity with optional geometry and explicit provenance.
- A source registry that stores provider metadata and sanitized health, never credentials.
- A per-source provenance record store.
- Computed freshness and explicit separation of hazard type, source status, source severity, verification, freshness, and operational incident status.
- A conservative, non-destructive duplicate strategy.
- Read-only APIs for hazards, events, and sources.
- Five new shared JSON contracts.
- An additive Alembic migration.
- Focused and full backend tests, contract validation, and migration verification.

What does not exist yet:

- Any external provider connection or scheduled ingestion.
- Any event write API. Events can only be created through the internal repository used by tests and future adapters.
- Any real event data. The event API correctly returns an empty page.
- Any website, dashboard, mobile, map, alert, or notification change.
- PostgreSQL or PostGIS verification.

---

## 2. Architecture

### 2.1 New backend modules

| Module | Responsibility |
| --- | --- |
| `backend/app/hazards/taxonomy.py` | Hazard identifiers, labels, descriptions, legacy mapping, validation, serialization. |
| `backend/app/hazards/schemas.py` | API schemas for the taxonomy. |
| `backend/app/events/schemas.py` | Event write shape, verification/freshness/duplicate enums, GeoJSON validation, read schemas, pagination envelopes. |
| `backend/app/events/repository.py` | Event creation (internal only), retrieval, filtering, pagination, response assembly. |
| `backend/app/events/dedupe.py` | Same-source idempotency support and cross-provider suspected-duplicate detection. |
| `backend/app/sources/schemas.py` | Source registry write/read shapes and sanitized error categories. |
| `backend/app/sources/repository.py` | Source registration, health recording without external calls, listing, freshness. |
| `backend/app/core/geo.py` | Shared bounding-box parsing and haversine distance. |
| `backend/app/core/timeutil.py` | Timezone enforcement, UTC normalization, RFC 3339 `Z` serialization. |
| `backend/app/core/freshness.py` | Documented freshness policy and thresholds. |
| `backend/app/api/routes/hazards.py` | `GET /api/v1/hazards`. |
| `backend/app/api/routes/events.py` | `GET /api/v1/events`, `GET /api/v1/events/{event_id}`. |
| `backend/app/api/routes/sources.py` | `GET /api/v1/sources`, `GET /api/v1/sources/{source_id}`. |

### 2.2 Domain boundaries

- Existing incidents, rescue coordination, risk, weather, auth, and audit code is untouched except for additive model and router wiring.
- Citizen incidents remain in `incidents`; disaster events live in `disaster_events`.
- There is no automatic conversion in either direction.
- An external source record is provenance, not verification.
- A provider's severity is not a RESQNET risk score.
- The existing rule-based point risk and Open-Meteo weather adapter are unchanged.

---

## 3. Hazard taxonomy

### 3.1 Identifiers

The taxonomy is code-defined and versioned (`TAXONOMY_VERSION = "1.0"`). Hazard values are stored as strings, not a database enum, so a future hazard can be added without rewriting rows. Unknown values are rejected at validation boundaries; no aliases are invented.

| ID | Label | Legacy incident category |
| --- | --- | --- |
| `cyclone` | Cyclone | — |
| `tropical_storm` | Tropical storm | — |
| `flood` | Flood | `flood` |
| `urban_flood` | Urban flood | `urban_waterlogging` |
| `earthquake` | Earthquake | — |
| `wildfire` | Wildfire | — |
| `tsunami` | Tsunami | — |
| `landslide` | Landslide | — |
| `volcanic_activity` | Volcanic activity | — |
| `drought` | Drought | — |
| `heatwave` | Heatwave | — |
| `severe_storm` | Severe storm | — |
| `extreme_weather` | Extreme weather | — |
| `other` | Other | — |

### 3.2 Legacy mapping

`LEGACY_INCIDENT_CATEGORY_MAPPING` is one-way:

- `flood` → `flood`
- `urban_waterlogging` → `urban_flood`

The legacy incident enum, citizen submission payload, public incident contract, persisted values, and endpoints are unchanged. The mapping exists for future event/incident correlation, not for mutation of incidents.

Normalization trims whitespace and lowercases, then requires an exact member of the taxonomy. `"flooding"` and `"meteor_strike"` are rejected rather than mapped. Case-insensitive acceptance is a transport convenience, not an alias system.

---

## 4. Event model

Table: `disaster_events`.

| Field | Meaning | Notes |
| --- | --- | --- |
| `id` | Internal canonical event ID | UUID; never a provider ID. |
| `hazard_category` | Hazard type | Validated taxonomy ID. |
| `title`, `description` | Event text | Provider-derived; no citizen free text. |
| `location_label`, `latitude`, `longitude` | Optional location | WGS84; coordinates may be absent. |
| `geometry` | Optional GeoJSON | `Point`, `LineString`, `Polygon`, `MultiPolygon`; only `type` and `coordinates`; no PostGIS. |
| `occurrence_at` | When the hazard occurred or is expected | Nullable; may be in the future for forecasts. |
| `first_detected_at` | When RESQNET first recorded the event | Non-null. |
| `last_updated_at` | Last refresh of canonical content | Non-null; not a freshness substitute. |
| `verification_status` | RESQNET review state | Starts `unverified` or `unknown`. |
| `duplicate_status` | `none`, `suspected`, `confirmed` | `confirmed` is reserved; Phase 1A never sets it. |
| `duplicate_of_event_id`, `duplicate_reason` | Non-destructive suspected-duplicate pointer | No merge. |
| `created_at`, `updated_at` | Internal row timestamps | UTC serialization. |

Provider-specific values live in `event_source_records`; the event response promotes the primary record's severity and status while listing every record. External event ID, provider ID, source URL, retrieval time, source update time, attribution, and raw reference are per source record rather than single event columns, because one canonical event may aggregate several providers without losing any provider's identity.

### 4.1 Concept separation

| Concept | Where it lives | Must not be confused with |
| --- | --- | --- |
| Hazard type | `hazard_category` | Severity, status, verification. |
| Event status | Only as provider `source_status` in Phase 1A | RESQNET operational incident status. |
| Source severity | `event_source_records.source_severity` | Rule-based or AI risk. |
| Verification | `verification_status` | Provider reporting or source existence. |
| Freshness | Computed `freshness` | Whether the hazard is active or dangerous. |
| Operational incident status | Existing `incidents.observed_status` | Event status, verification, or freshness. |

A new event cannot start as `corroborated`, `verified`, or `rejected` through the repository; it raises `ValueError`. Promotion requires the future review workflow. `unknown` remains available for records whose review state is genuinely unavailable.

Missing severity, status, description, coordinates, geometry, and occurrence time remain `null`. Nothing is inferred. A provider literal such as `"Unknown"` is preserved exactly.

---

## 5. Source registry

Table: `data_sources`.

Stored metadata: provider ID, name, category, documentation URL, data format, geographic coverage, supported hazards, authentication requirement flag, public authentication note, attribution, license URL, enabled flag, expected update interval, last successful update, last attempted update, sanitized last error category, created/updated timestamps.

Security rules:

- No API key, token, password, account name, or secret value is stored in this table.
- `authentication_required` plus a public `authentication_note` describe the requirement only.
- Error categories are limited to `timeout`, `unavailable`, `rate_limited`, `invalid_response`, `unauthorized`, `configuration`, `unknown`.
- The registry starts empty. No provider is registered by the migration or seed path.
- `enabled=false` is the default and does not imply a connection. Phase 1A performs no polling.

`record_sync_attempt` updates health without any external call and is the shared path future adapters should use. It never fabricates success: a failed attempt records only a sanitized category and leaves `last_successful_update_at` unchanged.

---

## 6. Provenance model

Table: `event_source_records`.

Each row binds one provider record to one canonical event:

- `source_id` and `external_event_id` are unique together (`uq_event_source_provider_event`).
- `source_url` is the original provider link.
- `source_severity` and `source_status` are provider values.
- `retrieved_at` is when RESQNET fetched the record.
- `source_updated_at` is the provider's update time, when supplied.
- `ingested_at` is when RESQNET stored it; this is not provider freshness.
- `attribution` falls back to the registry attribution when the record has none.
- `raw_reference` is a public-safe locator, not a raw payload.
- `raw_payload_hash` is an optional SHA-256 hex digest for revision detection.
- `is_primary` marks the record whose severity/status is promoted; at most one primary per event is enforced by the response schema and creation path.

Raw provider payloads are not stored. There is no parser-version or confidence field; neither is invented.

---

## 7. Freshness semantics

`freshness_from_timestamps` returns `current`, `stale`, or `unknown`.

- Only provider-supplied timestamps are used: `source_updated_at` and `retrieved_at`.
- If none exist, the result is `unknown`, even if `ingested_at` is seconds old.
- The newest usable timestamp decides the state.
- Future timestamps caused by clock skew are treated as `current`.
- Naive SQLite datetimes are normalized as UTC for display, matching the existing backend convention.

Thresholds:

- Event: 360 minutes (`EVENT_STALE_AFTER_MINUTES`).
- Source: `max(60, expected_update_interval_minutes × 2)`, or 1440 minutes when no interval is declared.

Source freshness uses only `last_successful_update_at`. An attempt that failed does not refresh freshness.

`stale` is not "inactive", and `unknown` is not "safe". The API returns the state; it does not make a safety claim.

---

## 8. Deduplication strategy

### 8.1 Implemented safe minimum

1. **Same provider record:** `(source_id, external_event_id)` is idempotent. A retry returns the existing event unchanged. A unique constraint backs the lookup.
2. **Cross-provider near-match:** a new event is compared only with events that have:
   - the same hazard category,
   - known latitude/longitude,
   - known occurrence times,
   - a source record from a different provider.
3. A candidate within 50 km and 6 hours is flagged `suspected` with `duplicate_of_event_id` and a reason string.
4. The candidate is **not merged**. Both events and both source records remain. The event list returns both.
5. If coordinates or occurrence time are missing, no candidate is flagged. Location alone never triggers anything.
6. `confirmed` unmerged/merged states are reserved for a future reviewed process.

### 8.2 Documented future algorithm (not implemented)

Phase 1B/1C should add:

- Provider-specific identifier crosswalks and shared event signatures.
- Timeline-aware matching instead of a single occurrence point.
- Hazard-aware distance and time windows (for example, wildfire spread vs. earthquake epicenter).
- Multi-factor scoring with an explicit threshold and an audit trail.
- Human review for merges, with reversible merge records.
- Preservation of every source record and URL through a merge.
- Duplicate clusters, not pairwise chains.
- Confidence only when a real model and validation data exist.

Until then, separate rows plus `suspected` flags are the correct conservative behaviour.

---

## 9. APIs

All routes are under `/api/v1` and are read-only.

### 9.1 `GET /api/v1/hazards`

Returns taxonomy version, hazard definitions, and the legacy mapping. No authentication; contains no sensitive data.

### 9.2 `GET /api/v1/events`

Query parameters:

| Parameter | Validation | Behaviour |
| --- | --- | --- |
| `hazard` | Known taxonomy ID; case-insensitive; max 64 | Exact hazard filter. Unknown → 422. |
| `bbox` | `min_lon,min_lat,max_lon,max_lat`, finite, valid ranges, not reversed | Includes events with coordinates inside the box. Dateline-crossing boxes are not supported. |
| `occurred_from` | RFC 3339 with timezone; max bounds | Filters on `coalesce(occurrence_at, first_detected_at)`. Naive input → 422. |
| `occurred_to` | Same | `occurred_from > occurred_to` → 422. |
| `verification_status` | One of the six event verification values | Exact filter. |
| `limit` | 1–200, default 50 | Bounded page size. |
| `offset` | 0–100000, default 0 | Bounded offset. |

Ordering is deterministic: event time descending, then event ID ascending. The response meta contains `request_id`, `limit`, `offset`, `count`, and `total`.

An empty `data` array with `total: 0` is the correct result before ingestion. It is not an error and not evidence that no hazard exists.

### 9.3 `GET /api/v1/events/{event_id}`

Returns one event with all source records, or `404` with the standard error envelope. A malformed UUID is a `422` validation error.

### 9.4 `GET /api/v1/sources`

Optional `enabled` boolean filter; `limit` 1–200 default 100; `offset` 0–10000. Returns sanitized registry metadata and computed freshness.

### 9.5 `GET /api/v1/sources/{source_id}`

Returns one source or `404`.

### 9.6 Boundaries

- New read endpoints are public, consistent with the existing public incident list/detail and weather context.
- They expose no reporter, organization, user, secret, or raw payload.
- Unverified citizen reports are never returned as events.
- No event write endpoint exists, so there is no public path to create an event.
- Existing authentication and role enforcement are unchanged; no existing route was loosened.

---

## 10. Shared contracts

Added under `shared/contracts`:

| File | Validates |
| --- | --- |
| `hazard_taxonomy.v1.json` | `GET /hazards` envelope; `$defs.hazardId` is reused by other contracts. |
| `disaster_event.v1.json` | Event object returned in `data`; includes `sources` referencing provenance and `freshness` referencing the freshness contract. |
| `source_registry.v1.json` | Source object returned in `data`. |
| `data_freshness.v1.json` | The shared `current/stale/unknown` string. |
| `provenance.v1.json` | One source record, including attribution, provider timestamps, and hash. |

Design rules:

- Backend serialization matches the contracts; live API responses are validated in tests.
- Field names are stable and mirror the backend response.
- Nullable fields are explicitly typed as nullable.
- `hazard` is constrained to the taxonomy enum, so an unknown hazard cannot pass contract validation.
- `extra` fields are rejected, which caught a deliberate reporter-ID leak in the negative test.
- The five pre-existing contracts are untouched. No mobile or website contract was changed.

Contract versioning note: adding a hazard requires a taxonomy version decision and a contract update. The taxonomy is code-defined, but the shared enum deliberately makes additions visible rather than silent.

---

## 11. Database migration

Revision: `20261030_0002_hazard_neutral_events`
Parent: `20261027_0001`
Type: additive only.

Created tables:

1. `data_sources` — 18 columns; indexes on `category` and `enabled`.
2. `disaster_events` — 17 columns; composite index on `(hazard_category, occurrence_at)`, index on `(latitude, longitude)`, index on `duplicate_of_event_id`, self-FK `duplicate_of_event_id → disaster_events.id`.
3. `event_source_records` — 14 columns; unique constraint `(source_id, external_event_id)`, indexes on `event_id` and `source_id`, FKs to `disaster_events.id` and `data_sources.id`.

No existing table, column, index, or row is altered or dropped. `downgrade()` drops only the three new tables in reverse dependency order.

SQLite compatibility is verified. PostgreSQL readiness is considered in type choices and standard constraints, but **PostgreSQL execution is not verified**. No PostGIS type or extension is used.

---

## 12. Backward compatibility

Verified by the existing full backend suite plus focused Phase 1A compatibility tests:

- Citizen flood and urban-waterlogging creation still succeeds with the same request contract and returns the same unverified state.
- Incident persistence, public privacy projection, detail lookup, verification transitions, audit history, and role boundaries still pass.
- Citizen incidents are not converted into events; the event feed stays empty after incident creation.
- Existing public incident responses still exclude description, reporter, organization, and exact stored location data.
- Rescue, risk, weather, auth, and hardening suites pass unchanged.
- No existing endpoint, enum value, field name, contract, APK, `.env`, or database was modified.

---

## 13. Verification evidence

### 13.1 Focused Phase 1A tests

Command (from `backend/`):

```text
../.venv/Scripts/python.exe -m pytest tests/test_hazard_taxonomy_phase1a.py tests/test_events_phase1a.py tests/test_sources_phase1a.py tests/test_contracts_phase1a.py tests/test_incident_compat_phase1a.py --basetemp="C:\Users\ombha\AppData\Local\Temp\resqnet-phase1a-final-1793322187" -q
```

Result: **31 passed in 6.77s**.

Coverage includes taxonomy validation, unknown hazards, serialization, missing values, provider `"Unknown"` severity, timezone rejection and `Z` output, freshness current/stale/unknown, filtering, bbox, time filters, pagination, empty responses, retrieval errors, source registry, sanitized errors, source freshness, idempotency, suspected duplicates, same-provider and cross-provider safety, public/private boundaries, incident compatibility, and contract validation.

### 13.2 Full backend suite

Command (from `backend/`):

```text
../.venv/Scripts/python.exe -m pytest --basetemp="C:\Users\ombha\AppData\Local\Temp\resqnet-phase1a-final2-full-1793322309" -q
```

Result: **127 passed in 26.95s**.

The repository's `pyproject.toml` still specifies `--basetemp=backend/.test-tmp`; the command-line override was confirmed by the external basetemp contents. `backend/.test-tmp` was not used and its timestamp remained 2026-10-29.

### 13.3 Migration verification

Isolated database: `C:\Users\ombha\AppData\Local\Temp\resqnet-phase1a-migration-1793321922\resqnet-migrate.db`.

1. `alembic upgrade head` → revision `20261030_0002`.
2. Schema inspection confirmed all 10 application tables (plus `alembic_version`), new columns, indexes, unique constraint, and FKs.
3. `alembic check` → `No new upgrade operations detected.`
4. `alembic downgrade 20261027_0001` → only the seven pre-existing tables remained.
5. `alembic upgrade head` → `20261030_0002` again.
6. ORM smoke against the migrated database with `Base.metadata.create_all` disabled: source creation, event creation, `GET /events`, and `GET /sources` all returned 200; the event correctly reported `freshness: unknown` when the provider supplied no timestamp.

Migration limitation: this verifies upgrade/downgrade on an empty database, not an in-place upgrade of a populated production database. No existing database was migrated.

### 13.4 Existing database integrity

Hashes before and after verification:

| File | SHA-256 |
| --- | --- |
| `resqnet-local.db` | `ae5ba3185d0d84f8d604ac21a954fa2d71485e09dc68b4b32705a2e5e78c9999` |
| `test.db` | `434fcca60daf42fe1a4ee55edb73087b09681242a3892fa3933de828fd6bafae` |
| `backend/test.db` | `fbb3507e8ea300313329ae1ee0b5858f14332510f58b07629732555acc17a3fd` |

`backend/.migration-check*.db` files were not opened or modified. No service was started for application testing; TestClient ran in-process. No external API, SMS, dispatch, or notification call was made.

---

## 14. Files

### 14.1 Created

Backend:

- `backend/app/hazards/__init__.py`
- `backend/app/hazards/taxonomy.py`
- `backend/app/hazards/schemas.py`
- `backend/app/events/__init__.py`
- `backend/app/events/schemas.py`
- `backend/app/events/repository.py`
- `backend/app/events/dedupe.py`
- `backend/app/sources/__init__.py`
- `backend/app/sources/schemas.py`
- `backend/app/sources/repository.py`
- `backend/app/core/geo.py`
- `backend/app/core/timeutil.py`
- `backend/app/core/freshness.py`
- `backend/app/api/routes/hazards.py`
- `backend/app/api/routes/events.py`
- `backend/app/api/routes/sources.py`
- `backend/migrations/versions/20261030_0002_hazard_neutral_events.py`
- `backend/tests/phase1a_support.py`
- `backend/tests/contract_validation.py`
- `backend/tests/test_hazard_taxonomy_phase1a.py`
- `backend/tests/test_events_phase1a.py`
- `backend/tests/test_sources_phase1a.py`
- `backend/tests/test_contracts_phase1a.py`
- `backend/tests/test_incident_compat_phase1a.py`

Shared contracts:

- `shared/contracts/hazard_taxonomy.v1.json`
- `shared/contracts/disaster_event.v1.json`
- `shared/contracts/source_registry.v1.json`
- `shared/contracts/data_freshness.v1.json`
- `shared/contracts/provenance.v1.json`

Documentation:

- `docs/phase-1a-hazard-neutral-foundation-2026-10-30.md` (this file)
- `docs/resqnet-feature-completion-matrix-2026-10-30-phase1a.md` (new copy; original unchanged)

### 14.2 Modified

- `backend/app/core/models.py` — added `DataSourceModel`, `DisasterEventModel`, `EventSourceRecordModel`; imported `Index`, `Integer`.
- `backend/app/api/schemas.py` — added `PaginatedResponseMeta`.
- `backend/app/api/router.py` — mounted the three new routers.
- `backend/app/main.py` — imported and registered `EventNotFoundError`, `SourceNotFoundError`, `InvalidEventQueryError`, `InvalidSourceQueryError` handlers; no existing handler behaviour changed.

No other source, contract, documentation, configuration, APK, database, or `.env` file was modified.

---

## 15. Known limitations

1. **No ingestion.** The event and source tables are empty unless an internal caller creates rows. The API correctly returns empty pages.
2. **No write API.** `create_event` and `create_source` are repository functions for future adapters and tests, not HTTP endpoints.
3. **No UI.** No website, dashboard, mobile, map, sidebar, or notification screen consumes the new APIs.
4. **No PostgreSQL/PostGIS verification.** SQLite is verified. Types and constraints are portable in intent; that is not a compatibility claim.
5. **SQLite timestamp storage and foreign keys.** SQLite returns naive datetimes; the shared helper treats them as UTC on serialization, consistent with the existing project. This is not proof of correctness for all time zones. The new tables declare foreign keys, but SQLite foreign-key enforcement still depends on connection PRAGMA settings; no PRAGMA change was introduced in Phase 1A.
6. **Dedupe is intentionally shallow.** Two events in the same place and time from different providers are kept separately and flagged. There is no clustering, confidence score, review queue, or merge.
7. **Same-provider, different external ID** records are not reconciled by the matching heuristic; they may still be flagged if they match another provider's event.
8. **Missing occurrence or coordinates** disable duplicate detection for that record.
9. **No antimeridian bbox support.** A box must have `min_longitude <= max_longitude`.
10. **No parser version, raw payload, or confidence field.** These are deferred rather than fabricated.
11. **No concurrency stress test.** The unique constraint is the final guard for same-provider concurrent inserts, but a race returns a database error rather than a friendly idempotent response.
12. **No CI.** Contract validation and tests ran locally, not in a pipeline.
13. **Migration is empty-database verified only.** Applying it to a populated operational database requires a separate reviewed run.
14. **Source registry owner field is absent.** The registry has name/category/attribution/license but no distinct owning organization field.

---

## 16. Phase 1B handoff

Phase 1B may begin only after explicit approval. Recommended order:

1. **Adapter boundary first.** Define a provider adapter protocol that emits `SourceRecordInput`/`EventCreate` and never bypasses `create_event`.
2. **Register providers before polling.** Insert registry rows with disabled defaults, documented auth requirements, attribution, license, and expected cadence. Store keys only in server-side secret storage.
3. **One provider at a time.** Validate parsing, timestamps, severity vocabulary, and error sanitization against fixtures before scheduling.
4. **Preserve provider time semantics.** Map provider update times explicitly; never substitute fetch time for update time.
5. **Health path.** Use `record_sync_attempt` for success/failure so source freshness and sanitized errors stay consistent.
6. **Idempotency tests.** Replay the same provider payload and assert one event and one source record.
7. **Duplicate policy.** Keep suspected flags non-destructive; add a review/merge design only with audit and reversibility.
8. **Contract updates.** If a provider exposes new hazard or severity vocabulary, update the taxonomy/contracts deliberately; do not silently coerce.
9. **PostgreSQL gate.** If PostgreSQL is required, run migrations, the full suite, and ORM smoke on PostgreSQL before claiming support.
10. **UI is a later phase.** Do not add maps, pages, or mobile screens under the ingestion phase without separate authorization.

Phase 1A is ready to support those steps. It does not claim that any of them are done.
