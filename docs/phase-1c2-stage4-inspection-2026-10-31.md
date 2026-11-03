# Phase 1C.2 Stage 4 — Disaster Intelligence & Data Quality Inspection

Date: 2026-10-31
Status: read-only inspection completed. No Stage 4 implementation approved or performed.
Scope: backend event/provider/ingestion stack, shared contracts, main website, tests, and migrations.

This document records what exists, what is genuinely missing, and what can be built safely on
top of the current Phase 1C / Phase 1C.2 baseline. No source, test, database, migration,
configuration, or artifact was modified during the inspection. The only file written is this
report.

---

## 1. Existing functionality inventory

### 1.1 Canonical disaster event model

`backend/app/core/models.py` defines `DisasterEventModel` (`disaster_events`):

- Hazard-neutral `hazard_category` string, `title`, `description`, `location_label`,
  `latitude`, `longitude`, optional GeoJSON `geometry`.
- `occurrence_at` (nullable; may be a future forecast time), `first_detected_at`,
  `last_updated_at`.
- `verification_status` (default `unverified`), `duplicate_status` (default `none`),
  `duplicate_of_event_id` (self-FK), `duplicate_reason`.
- `created_at`, `updated_at`.
- Indexes on `(hazard_category, occurrence_at)`, `(latitude, longitude)`, and
  `duplicate_of_event_id`.

There is no event revision table, no review-decision table, and no data-quality table.
`AuditEventModel` exists but is used by the incident/rescue domain, not by disaster events.

### 1.2 Event-source provenance model

`EventSourceRecordModel` (`event_source_records`) stores one provider record attached to an
event:

- `source_id`, `external_event_id`, `source_url`, `source_severity`, `source_status`.
- `retrieved_at` (when RESQNET fetched it), `source_updated_at` (provider-supplied update
  time), `ingested_at` (last RESQNET write/retrieval).
- `attribution`, `raw_reference`, `raw_payload_hash`, curated `source_attributes` (JSON),
  `is_primary`.
- Unique constraint `(source_id, external_event_id)`; indexes on `event_id` and `source_id`.

The raw payload is deliberately not stored. The hash is the latest normalized content hash
only; previous hashes are not retained.

In the current ingestion path each canonical event is created from exactly one provider
record. The API and contract can represent several source records on one event, but there is
no ingestion or review path that attaches a second provider record to an existing event, and
nothing merges events.

### 1.3 Provider registry and health snapshot

`DataSourceModel` (`data_sources`) stores provider metadata plus the **latest** ingestion
snapshot:

- Registry fields: name, category, documentation URL, format, coverage, supported hazards,
  authentication (boolean plus public note), attribution, licence, `enabled`,
  `expected_update_interval_minutes`.
- Health fields: `last_successful_update_at`, `last_attempted_update_at`,
  `last_ingestion_attempted_at`, `last_successful_ingestion_at`,
  `last_error_category`.
- Counters: `last_received_records`, `last_accepted_records`,
  `last_rejected_records`, `last_updated_records`, `last_duplicate_records`.

All counters are nullable, so "never attempted" remains distinguishable from a real zero.
Only the most recent run is stored. `backend/app/sources/repository.py` writes these fields;
`backend/app/sources/schemas.py` exposes them with a derived `freshness` value.

`_source_freshness` returns:

- `unavailable` when no successful fetch exists, an ingestion was attempted, and an error
  category is recorded;
- `unknown` when no successful fetch exists;
- otherwise `current`/`stale` based on `last_successful_update_at` and
  `source_stale_after_minutes()`.

Source staleness is `max(60, expected_update_interval_minutes * 2)` minutes, or 1440 minutes
when the interval is unstated (`backend/app/core/freshness.py`).

### 1.4 Ingestion service and adapters

`backend/app/ingestion/service.py` is the single ingestion path:

- Adapters (USGS, GDACS, NASA EONET) only fetch and normalize. The service owns registration,
  validation, hashing, upsert, deduplication, transactions, and health counters.
- Per-record savepoints isolate invalid rows; one provider failure never stops another.
- `upsert_event` is idempotent per `(source_id, external_event_id)`.
- `_event_hash` hashes the normalized event fields, including external ID, hazard, title,
  description, location, geometry, occurrence time, provider update time, severity, status,
  and provider attributes. It is a per-provider content hash, not a cross-provider identity.
- Unchanged hash: retrieval metadata (`retrieved_at`, `source_updated_at`, URLs, severity,
  status, attribution, reference, `ingested_at`) is refreshed and the record is counted as a
  duplicate; canonical content is not rewritten.
- Changed hash: provider fields are applied and the record is counted as updated.

Run status is `succeeded`, `partial`, or `failed`. `accepted = inserted + updated +
duplicates`. An empty provider payload is considered a **usable** response
(`usable = batch.received == 0 or accepted > 0`), so an empty successful feed updates
`last_successful_update_at` and `last_successful_ingestion_at`. That is correct for provider
health, but it is not evidence that no hazard exists.

Adapters expose provider-specific facts without inventing RESQNET values:

- USGS: magnitude, magnitude type, depth, significance, PAGER alert, review status, tsunami
  flag, felt/CDI/MMI, network/code; hazard is `earthquake` or `other`.
- GDACS: event type mapping, alert level/score, severity text/value, country, ISO3, bbox,
  GLIDE, episode information, current flag, `published_at` in attributes only when
  `datemodified` is absent.
- EONET: category, track geometry, first/last geometry date, closed time, primary source ID,
  magnitude when supplied; several categories map to `other`.

EONET sets `latitude`/`longitude` only when the chosen geometry is a `Point`. A chosen
`LineString` or `Polygon` is retained as geometry but has no comparable point coordinates.

### 1.5 Manual live refresh

`backend/app/ingestion/refresh.py` and `backend/app/api/routes/refresh.py` add operator-
triggered jobs:

- One active job at a time via a unique nullable `active_key`; database-enforced.
- Provider progress and counters are stored as JSON on `RefreshJobModel`.
- Job statuses `queued`, `running`, `succeeded`, `partial`, `failed`, `interrupted`.
- Post-run cooldown and a trigger rate limit; no scheduler, polling loop, or queue.
- Startup recovery marks orphaned jobs `interrupted`.
- Job rows are retained; no retention or cleanup method was found.

This is the only append-only history of ingestion runs that currently exists, and it starts
at Phase 1C.2 Stage 1. It stores per-provider counters for each job, but not per-event
observations.

### 1.6 Duplicate detection and content hashing

`backend/app/events/dedupe.py` implements creation-time candidate flagging only:

- Requires same hazard, known coordinates, known occurrence time, and a different provider.
- Candidate window: ≤ 50 km (`DUPLICATE_MAX_DISTANCE_KM = 50.0`) and ≤ 6 hours
  (`DUPLICATE_MAX_TIME_DELTA`).
- Candidates are ordered nearest first; only the nearest becomes the flag.
- Missing coordinates or occurrence time means the record is never flagged.
- The later-created event gets `duplicate_status = "suspected"` and
  `duplicate_of_event_id` pointing at the earlier event. The earlier event remains `none`.
- `confirmed` exists in the enum but no code path sets it.
- Nothing is merged, deleted, or re-parented.

`find_duplicate_candidates` is explicitly documented as a conservative minimum. Timeline-
aware clustering, shared identifiers, score thresholds, human review, and destructive merge
tooling were intentionally deferred (`backend/app/events/dedupe.py`, module docstring).

### 1.7 Verification and review state

`EventVerificationStatus` has six values: `unverified`, `under_review`, `corroborated`,
`verified`, `rejected`, `unknown`. New events may start only as `unverified` or `unknown`
(`_STARTABLE_VERIFICATION` in `backend/app/events/repository.py`). There is:

- no endpoint that changes an event's verification state;
- no reviewer identity, decision, reason, or timestamp;
- no event audit log;
- no conflict representation.

The existing incident verification workflow (`POST /api/v1/incidents/{id}/verification`,
role `verifier`, org-scoped, with audit events) applies to citizen incidents, not to
provider disaster events. It is a useful authorization/audit pattern but not a reusable
event verification implementation.

### 1.8 Timestamps and history currently available

| Fact | Field | Notes |
| --- | --- | --- |
| Hazard occurrence / forecast | `disaster_events.occurrence_at` | Provider-supplied; may be future |
| First RESQNET record | `disaster_events.first_detected_at`, `created_at` | Preserved on update |
| Latest RESQNET content update | `disaster_events.last_updated_at` | Advanced only when a newer provider/content timestamp exists |
| Database row update | `disaster_events.updated_at` | ORM on-update; changes on rewrites |
| Provider last update | `event_source_records.source_updated_at` | Latest only |
| RESQNET retrieval | `event_source_records.retrieved_at` | Latest only |
| RESQNET last write/retrieval | `event_source_records.ingested_at` | Overwritten on every retrieval, including unchanged content |
| Provider publication | Not first-class | GDACS may retain `published_at` in attributes when `datemodified` is absent; USGS/EONET do not supply one |
| Content identity | `event_source_records.raw_payload_hash` | Latest hash only |
| Ingestion run | `refresh_jobs.providers` JSON | Since Stage 1; no per-event linkage |

`EventDetail` already renders this honestly: `buildEventTimeline` in
`apps/main-web/src/lib/eventDetail.ts` shows "First reported by provider" as **missing** with
the explanation that RESQNET stores the latest provider update, not first publication.

### 1.9 APIs and contracts

Implemented read APIs (`backend/app/api/routes/events.py`,
`backend/app/api/routes/sources.py`):

- `GET /api/v1/events` — filters `hazard`, `bbox`, `occurred_from`, `occurred_to`,
  `verification_status`; limit 1–200; offset.
- `GET /api/v1/events/{event_id}`.
- `GET /api/v1/sources` and `GET /api/v1/sources/{source_id}`.
- Refresh endpoints under `/api/v1/ingestion/refresh`.

There is no duplicate-candidate endpoint, data-quality aggregate endpoint, event-history
endpoint, review endpoint, or provider-run-history endpoint. Event and source reads are
public; no authentication dependency is applied to them.

Shared contracts: `disaster_event.v1.json`, `provenance.v1.json`,
`source_registry.v1.json`, `data_freshness.v1.json`. They accurately state that source
existence is not verification and that `suspected` means separate retained records. There is
no contract for duplicate investigation, review decisions, provider run history, or data-
quality metrics.

### 1.10 Main website

- `OverviewPage`: freshness metrics, provider reporting/failing counts, map, current-event
  rail, timeline, freshness bars, provider health summary, provider-signalled alerts.
- `EventsPage`: filters/search over the loaded snapshot only; views `current`, `stale`,
  `all`; provider/hazard/freshness filters; sort; pagination. No duplicate or verification
  filter is exposed even though the API supports verification filtering.
- `EventDetail`: provenance list, duplicate badge, verification badge, provider
  attributes, provider-reported impact, and a derived timeline. It does not show candidate
  comparisons, revision history, conflicts, or review actions.
- `SourcesPage` / `DataSourceCard`: latest health snapshot, counters, freshness, licensing,
  per-provider manual refresh. Counters distinguish null ("no attempt") from zero. Inserted
  is derived in the UI as `accepted − updated − duplicates`.
- The data context loads at most 600 events (three pages of 200). Search and metrics on the
  frontend are snapshot-scoped, not whole-database metrics.

### 1.11 Tests and migrations

Existing backend tests already lock in the safety baseline:

- `test_events_phase1a.py`: provider-only freshness, timezone/UTC serialization, bounded
  pagination, cross-provider duplicates flagged and **not merged**, different hazard/time/
  distance/same-provider cases not flagged.
- `test_ingestion_service_phase1b.py`: identity retention, hash change detection, idempotency,
  per-record rejection, failure isolation, health counters, near-match flag without merge,
  USGS attribute preservation.
- `test_refresh_phase1c2.py`: single-flight, cooldown, recovery, failure isolation, no feed
  URLs/secrets in responses.
- Contract tests validate live event/source responses against the shared schemas.

Migrations `0002`–`0004` are additive. There is no Stage 4 migration. No existing tests cover
duplicate investigation, provider run history, event revisions, or data-quality aggregates
because those features do not exist.

---

## 2. Confirmed gaps

These are genuine absences, not duplicates of existing behavior. Items marked "reuse" must be
built on the existing components rather than reimplemented.

1. **No durable duplicate investigation.** Only a one-sided creation-time flag exists. There
   is no candidate list, score/components, reciprocal link, reviewer decision, dismissal,
   confirmation, or audit trail.
2. **No event review workflow.** The verification enum is present but unreachable after
   ingestion. There is no authenticated review action and no event audit history.
3. **No event revision history.** Provider content is overwritten in place. The previous
   hash, previous values, and the time/act of each change are lost. `ingested_at` is
   overwritten even when content is unchanged.
4. **No provider ingestion history.** `data_sources` holds only the latest snapshot.
   `refresh_jobs` preserves Stage 1+ manual jobs, but CLI/Phase 1B runs are not retained and
   there is no per-provider normalized run table for trends.
5. **No data-quality aggregates.** Missing coordinates, missing source URLs, missing
   provider timestamps, stale/unknown freshness, suspected duplicates, and rejected counts
   can be counted only by scanning the loaded frontend snapshot or writing ad-hoc SQL.
6. **No cross-provider identity field.** The only current identity is
   `(source_id, external_event_id)`. GDACS `glide` is an attribute, USGS `ids` is not parsed,
   and EONET exposes a primary source ID; there is no normalized shared identifier or
   identifier comparison.
7. **No provider publication timestamp.** GDACS may retain one in attributes; USGS and
   EONET do not supply one. Publication time cannot be reconstructed for most records.
8. **No conflict representation.** When providers disagree on location, time, severity, or
   status, only one canonical event value is shown; disagreements are not surfaced.
9. **No reverse duplicate view.** The earlier event does not know it is a candidate. A user
   inspecting the earlier event cannot see the later candidate without a global scan.
10. **No retention policy for new history.** `refresh_jobs` grows without cleanup; any new
    history tables need an explicit retention decision before implementation.
11. **No verification/duplicate filters in the UI.** The events API supports
    `verification_status`; the page does not use it. Duplicate state is only a badge.
12. **No provider reliability methodology.** One or two runs cannot justify a score; no
    per-run history exists to compute rates honestly.

---

## 3. Cross-provider matching feasibility

### 3.1 Available signals

| Signal | Availability | Strength / limitation |
| --- | --- | --- |
| Hazard taxonomy | All providers; normalized code | Strong filter but `other` is a broad bucket (USGS non-earthquake, several EONET categories) and can create false candidates |
| Coordinates | USGS/GDACS points; EONET only for Point geometry | Strong for point events; area/track events have null `latitude`/`longitude` and cannot be compared with the current model |
| Occurrence time | USGS `time`, GDACS `fromdate`, EONET earliest valid geometry date | Usually present; semantics differ (start vs first observation) and may be missing |
| Provider update time | USGS `updated`, GDACS `datemodified`, EONET latest geometry/closed | Useful for recency, not identity |
| Provider identifiers | `(source_id, external_event_id)` unique per provider; GDACS GLIDE in attributes; EONET primary source ID | No normalized cross-provider key. GDACS GLIDE is a potential future signal but not present on all records |
| Attributes | Magnitude/depth, alert level/score, country/ISO3, bbox, category | Can support explanation or ranking, not equality; values are not comparable across hazards/providers |
| Provenance URLs | Provider record links | Useful for human investigation only |

### 3.2 Feasibility conclusion

Deterministic candidate **generation** is feasible today: same hazard, comparable occurrence
time, and geographic distance. The existing `find_duplicate_candidates` already does this at
creation time and should be reused as the generator, not replaced.

Deterministic candidate **confirmation** is not feasible from current data. No shared
identifier, no provider-independent event key, and no authoritative ground truth exist.
Matching must remain a review aid, never an automatic merge or deletion.

### 3.3 False-positive risks

- **Aftershock sequences / earthquake swarms:** multiple real earthquakes can occur within
  50 km and 6 hours at the same epicenter. The current rule would flag them as candidates.
- **Repeat or expanding hazards:** flood zones, wildfire complexes, and drought areas recur
  in the same region; provider points may be near-identical.
- **Broad `other` hazard bucket:** unrelated EONET categories (dust, manmade, water color)
  and non-earthquake USGS records collapse to `other`, so hazard equality is weak.
- **Multiple distinct events in one region:** cross-border or multi-site events (e.g.,
  separate wildfires in one province) can be flagged merely for proximity.
- **Provider boundary differences:** one provider may report a point at the epicenter while
  another reports an administrative centroid; ≤ 50 km may be too tight or too loose
  depending on hazard.
- **Time semantics:** `occurrence_at` may mean start, observation, or first track point;
  a 6-hour window can both miss and falsely join events.
- **One-sided flagging:** the earlier event remains unflagged, which can make the data look
  cleaner than it is.

### 3.4 False-negative risks

- EONET LineString/Polygon events have no comparable point.
- Missing occurrence time or coordinates disables matching entirely.
- Same physical event reported under different hazard categories (e.g., earthquake and
  tsunami, storm and flood) never matches.
- Events more than 50 km or 6 hours apart never match.
- No shared identifier means some true matches simply cannot be detected.

A future matcher should display distance, time delta, hazard, identifiers, and field
differences as separate evidence. It should not collapse them into an unexplained "duplicate
score" with a merge action.

---

## 4. Duplicate investigation design

### 4.1 Principle

Persist **candidates and human decisions**, never automatic merges. An event remains a
separate row with its own provenance until an explicit, audited decision says otherwise. A
"confirmed duplicate" is still a reviewed relationship, not a deletion.

### 4.2 Minimal durable model (additive)

Proposed table `event_duplicate_candidates`:

- `id` (server-generated UUID/string).
- `left_event_id`, `right_event_id` — canonical order (`left < right` in application code)
  to prevent duplicate pair rows.
- Snapshot evidence at detection time: `hazard`, `distance_km`, `time_delta_seconds`,
  `occurrence_left`, `occurrence_right`, `provider_left`, `provider_right`,
  `external_id_left`, `external_id_right`.
- `score` and `score_components` (JSON) **only if** a documented formula is implemented;
  otherwise store the raw evidence and omit a score.
- `status`: `open`, `dismissed`, `confirmed_related` (or similarly explicit wording).
- `detected_at`, `detected_by` (`ingestion` or `operator_recompute`).
- `reviewed_at`, `reviewed_by`, `decision_reason`.
- `created_at`, `updated_at`.
- Unique constraint on `(left_event_id, right_event_id)`; indexes on each event ID and
  `status`.

Reuse existing `duplicate_status` / `duplicate_of_event_id` / `duplicate_reason` for the
legacy one-sided flag, or migrate their meaning carefully. Do not create a second dedupe
algorithm. `find_duplicate_candidates` supplies candidate evidence; a thin service persists
both directions as one pair row and updates the legacy flag only as a compatibility summary.

### 4.3 Lifecycle

1. Ingestion creates a normal event and calls the existing candidate finder.
2. Candidate pairs are persisted with evidence; no event content is changed.
3. Reviewers open either event and see all candidate pairs, from either side.
4. A reviewer can dismiss with a reason, or mark the pair `confirmed_related`. Both actions
   are audited. Neither deletes, merges, or re-parents source records.
5. Optional operator "recompute candidates" job is bounded and explicit; no background
   scanner.
6. If a true merge is ever authorized, it must be a separate, explicitly reviewed operation
   that re-parents provenance and preserves a tombstone/redirect. That is outside Stage 4.

### 4.4 API and UI

- `GET /api/v1/events/{event_id}/duplicate-candidates` (read).
- `GET /api/v1/data-quality/duplicates?status=&limit=&offset=` (read aggregate).
- `POST /api/v1/data-quality/duplicates/{candidate_id}/decision` (authenticated reviewer;
  reason required; audited).
- `EventDetail` adds a "Duplicate review" section with side-by-side provider facts and the
  decision controls.
- Events list adds a duplicate filter and links to the candidate queue.
- The existing `DuplicateBadge` remains a summary; the new section supplies evidence.

### 4.5 False-positive controls

- Do not auto-confirm based on distance/time alone.
- Show the evidence and provider identities next to the action.
- Require a reason for dismissal and confirmation.
- Never hide the candidate because a reviewer dismissed it; retain the record and decision.
- Keep the legacy one-sided `suspected` flag clearly labeled as "candidate, not merged".

---

## 5. Provider health and reliability design

### 5.1 What is calculable now

From `data_sources` (latest snapshot):

- Whether any ingestion has been attempted or has ever succeeded.
- Last attempt, last success, last provider fetch, last error category.
- Latest run's received/accepted/rejected/updated/duplicate counters.
- Derived freshness (`current`, `stale`, `unknown`, `unavailable`).
- Empty-feed success vs record-bearing success (by checking received/accepted).

From `refresh_jobs` (Stage 1 onward):

- Per-job, per-provider status and counters for manually triggered jobs.
- Job-level failures/partials and sanitized error categories.
- Cooldown and single-flight behavior.
- A bounded recent history (list endpoint default 20; no cleanup).

### 5.2 What is not calculable

- Success rate over time before Phase 1C.2 Stage 1 (CLI runs left only the latest snapshot).
- Per-provider error distribution/trend, mean time between failures, or recovery time.
- Whether a provider returned valid data but omitted fields (health counters do not measure
  record quality).
- Whether a provider was "reliable" in a statistical sense from one or two runs.
- Per-event ingestion history (which run inserted/updated which event).

### 5.3 Proposed history (additive)

`provider_ingestion_runs`:

- `id`, `provider_id`, `trigger` (`cli` / `manual_refresh` / future), `job_id` (nullable).
- `started_at`, `finished_at`, `status` (`succeeded`/`partial`/`failed`),
  `received`, `accepted`, `rejected`, `inserted`, `updated`, `duplicates`.
- `error_category` (sanitized enum), optional bounded `error_detail`.
- Indexes on `(provider_id, started_at)` and `(started_at)`.
- Bounded retention (e.g., keep N days or N runs per provider); document the policy.

Write one row per provider run from `IngestionService` (both CLI and refresh). Keep the
existing latest-snapshot fields on `data_sources` for fast reads; the new table is the history.

### 5.4 Reliability presentation without invented scores

If a reliability indicator is shown, define it explicitly and gate it on sample size:

- `success_rate = succeeded_runs / completed_runs` over a stated window.
- `content_rate = runs_with_accepted_records / completed_runs`.
- `rejection_rate = rejected / received` per run, with a note when `received = 0`.
- `freshness_lag = now − last_successful_update_at` compared with the declared interval.

Do not call a provider reliable from a single success. Show "insufficient history" below a
documented minimum (for example, five completed runs). Do not combine these into a composite
score unless a defensible weighting is documented and tested. Empty successful feeds count
as successful transport, not as evidence of hazard presence or absence.

---

## 6. Event history feasibility

### 6.1 Reconstructable from current data

- When RESQNET first recorded the event: `first_detected_at` / `created_at`.
- When RESQNET last retrieved/wrote it: `event_source_records.ingested_at` (latest only).
- The latest provider update time: `event_source_records.source_updated_at`.
- The latest normalized content hash: `raw_payload_hash`.
- Whether content changed since the previous ingestion **only while the current process has
  the previous hash in memory**; after the write, the previous hash is gone.
- Stage 1+ manual refresh job counters.

### 6.2 Not reconstructable

- Previous provider timestamps, previous titles/descriptions/locations/severity/status.
- The time and content of earlier revisions; only the current hash survives.
- First provider publication time for USGS and EONET; GDACS publication only when
  `datemodified` was absent and the attribute was retained.
- Provider values that were missing in an earlier run and supplied later (only the current
  value exists).
- Verification/duplicate review history (none exists).
- Per-event ingestion history (which job touched which event).
- Any history before Phase 1B/1C.2 for runs that were not persisted.

### 6.3 Proposed forward-only revision log

`event_revisions` (or `event_source_revisions`):

- `id`, `event_id`, `source_id` (nullable for canonical-level changes), `observed_at`.
- `provider_updated_at`, `content_hash` (previous and/or new), `change_kind`
  (`created`, `content_updated`, `metadata_only`, `review_changed`, `duplicate_decision`).
- `changed_fields` (JSON list of field names), optional bounded `summary`.
- `actor` (`ingestion` / user ID for review actions), `created_at`.
- Index on `(event_id, observed_at)`.

Write a row when `upsert_event` detects a changed hash, when a review/duplicate decision
changes state, and at creation. Do not backfill historical revisions: label all history as
starting at the Stage 4 deployment time. Do not invent earlier timestamps. The existing
`EventDetail` timeline can then add "Provider content changed" entries with honest gaps
before the capture date.

---

## 7. Data quality metrics

All metrics below are computable from the current schema with SQL, but only over the loaded
snapshot in the frontend. A backend aggregate endpoint is required for whole-database truth.

| Indicator | Definition | Current source | Caveat |
| --- | --- | --- | --- |
| Total events | Count of `disaster_events` | DB | Not a hazard count or safety signal |
| Events without coordinates | `latitude IS NULL OR longitude IS NULL` | DB | EONET area/track events legitimately have no point; not necessarily invalid |
| Events with geometry but no point | `geometry IS NOT NULL` and coordinates null | DB | Area footprint is not a map point |
| Missing title | `title IS NULL OR trim(title) = ''` | DB | Title is non-null and ingestion supplies a fallback; should normally be zero |
| Source records without URL | `source_url IS NULL` | `event_source_records` | Some providers may not supply one; not fabricated |
| Records without provider timestamp | `source_updated_at IS NULL` | `event_source_records` | Disables event freshness (`unknown`) and duplicate matching |
| Unknown freshness events | Derived from no usable provider timestamp | API | Not an error; not "no hazard" |
| Stale events | Latest provider timestamp older than 360 minutes | API | Historical, not proof of inactivity |
| Rejected records | Latest `last_rejected_records` per source | `data_sources` | Latest run only; not per event |
| Accepted/updated/duplicate counts | Latest counters | `data_sources` | `accepted` includes duplicates; `inserted` is derived |
| Suspected cross-provider duplicates | `duplicate_status != 'none'` | DB | One-sided legacy flag; current count may understate |
| Events under review / verified / rejected | `verification_status` counts | DB | No review workflow exists; most should be `unverified` |
| Multiple-source events | Count of events with >1 source record | DB | Current ingestion produces one source per event |
| Future occurrence times | `occurrence_at > now` | DB | Valid for forecasts; not an error |
| Invalid coordinates | Out-of-range or non-finite | Validation prevents ingestion | DB/manual edits still need a check |
| Provider run failures | Recent `provider_ingestion_runs` status | New history | Not available before Stage 4 history |

Rules for presentation:

- Null means "not recorded", zero means a measured zero. Never render null as zero.
- Stale or unknown data is never presented as currently active or as evidence that an area
  is safe.
- An empty provider feed is a successful transport event, not evidence of no hazard.
- Quality counts should show the denominator and the query time; avoid an unexplained
  composite "quality score".
- Snapshot-scoped counts in the browser must be labeled as such; whole-database metrics
  belong on the backend.

Suggested read endpoint: `GET /api/v1/data-quality/summary` returning counts, denominators,
freshness distribution, source-record completeness, duplicate-candidate counts, and the
computation timestamp. No writes.

---

## 8. Verification and conflicting-information workflow

### 8.1 Current truth

Provider-supplied existence is source reporting, not RESQNET verification. The existing
contract already says new events start `unverified` or `unknown`. No code promotes an event,
and there is no evidence review to justify promotion.

### 8.2 Safe vocabulary

Keep provider reporting distinct from RESQNET review:

- **Provider-reported**: the provider supplied a record. This is the default and is never
  called "officially verified".
- **Unverified**: RESQNET has not reviewed it. This is the current default state.
- **Under review**: a named reviewer has opened a review; no conclusion yet.
- **Corroborated**: more than one independent source record reports compatible facts. If this
  is derived automatically, the rule (for example, "two independent providers, same hazard,
  compatible time and place") must be documented and shown; it is still not "verified".
- **Conflicting**: attached records disagree on a material field (location, occurrence,
  severity, status, or identity). Each provider value remains visible; no silent winner.
- **Reviewed**: a human reviewed the evidence and recorded a decision/reason. This is not a
  claim of ground truth unless the decision explicitly says so.
- **Rejected**: reviewed and determined not to represent a valid event; retain provenance and
  the decision.

The current enum lacks `conflicting`. Adding it is a string-value/contract change, not a
database type change, but it must be accompanied by contract, UI, and test updates. Do not
reuse `verified` for provider data.

### 8.3 Conflicting information representation

- Keep one primary record for display, but show every attached source record.
- Compare fields side by side: location, occurrence time, hazard, severity, status, provider
  identifiers.
- Mark disagreements explicitly as "providers disagree"; do not average coordinates or pick
  the most severe value silently.
- If a canonical value is chosen, record the rule and the reviewer.
- Do not invent an independent verification process or claim an official confirmation that
  did not occur.

### 8.4 Authorization and audit

Event review is a sensitive state change. Reuse the existing authentication/role pattern
(`require_roles`) and append audit rows (actor, action, entity, reason, timestamp). Do not
reuse incident verification semantics wholesale; events need their own review decisions.
Public read routes may remain public; review routes must be authenticated and org-scoped or
explicitly scoped to an authorized operations role. That scoping decision remains open.

---

## 9. UI integration proposal

### 9.1 Existing surfaces to extend (preferred)

- **Data Sources**: add a reliability/history block only after `provider_ingestion_runs`
  exists. Keep the existing latest-snapshot cards. Link each provider to quality-filtered
  events. Do not replace the licensing/attribution content.
- **Disaster Events**: add filters for duplicate state and verification state. Add a compact
  quality summary strip above the list (missing coordinates, unknown freshness, suspected
  duplicates, open review candidates) computed by the backend, not by the 600-record
  snapshot. Keep the existing snapshot warning.
- **EventDetail**: add "Provenance and conflicts" (all provider values, disagreements),
  "Duplicate review" (candidate evidence and decisions), and "Record history" (revisions
  captured after Stage 4). Keep the existing timeline and badges; do not remove the
  "source-reported existence is not verification" language.
- **Overview**: add one compact "Data quality and integrity" panel below the existing
  freshness/provider panels, with links to the detailed surfaces. Do not displace the map or
  current-event rail.

### 9.2 Is a separate page justified?

Yes, as a **read-only cross-cutting summary**, because duplicate review, coverage
completeness, provider run history, and event revision history do not belong on a single
provider card or event detail. Proposed route: `/data-quality` ("Data Quality &
Integrity"), under Monitoring & Intelligence, enabled in `NAV_GROUPS` and routed in
`RootApp`. It should contain:

1. Coverage and completeness counts (whole database).
2. Duplicate candidate queue with filters and review links.
3. Provider reliability history (only when history exists).
4. Event revision/audit feed (only after capture begins).
5. Definitions, denominators, and limitations.

The page must not become a second source registry. Provider metadata and refresh controls
stay on Data Sources. Duplicate decisions are reached from both the queue and EventDetail.
In showcase mode, the page must show the existing "no backend data" state, not fabricated
metrics.

### 9.3 Responsive behavior

Reuse the current page, panel, badge, table, and map design tokens. On mobile, the data
quality page should stack summary cards and use the existing scrollable table/list patterns;
duplicate comparison should stack provider facts rather than forcing a side-by-side grid.
Do not redesign unrelated pages.

---

## 10. Migration and testing requirements

### 10.1 Schema sufficiency

Current schema is sufficient for:

- Existing event/source reads, freshness, provenance, and manual refresh.
- A read-only data-quality summary computed from existing columns.
- The legacy one-sided duplicate flag.

Current schema is not sufficient for:

- Candidate evidence, reciprocal links, reviewer decisions, and decision audit.
- Provider run history suitable for reliability trends.
- Event revision history.
- Conflict records (unless computed on read from source records).

### 10.2 Proposed additive migrations

`0005` (duplicate investigation):

- New `event_duplicate_candidates` table with evidence, status, review fields, unique pair
  constraint, and indexes.
- Backfill is optional and deterministic: derive candidate pairs from existing
  `duplicate_of_event_id` rows. Do not recompute old candidate sets as if they had been
  observed at the time.

`0006` (provider history):

- New `provider_ingestion_runs` table; write from ingestion/refresh.
- No backfill of prior CLI runs; start recording forward.

`0007` (event revisions):

- New `event_revisions` table; write on creation/content change/review decision.
- No backfill; label history as starting at deployment.

Review/conflict tables may be folded into `0005` or a later migration depending on the
approved Stage 4 scope. Avoid altering existing columns unless a proven need exists.

### 10.3 SQLite/PostgreSQL compatibility

- Use `String` for status values, not database enums.
- Use `DateTime(timezone=True)` for all timestamps; the code already normalizes UTC.
- Use JSON for evidence/components; keep values small, bounded, and schema-validated.
- Use portable unique constraints and ordinary indexes. Avoid partial indexes, expression
  indexes, and PostgreSQL-only types.
- Use `op.batch_alter_table` for any SQLite column changes, as migration `0003` already does.
- Avoid server defaults that differ between engines; generate IDs/timestamps in Python.
- Test on an isolated SQLite database; a PostgreSQL run remains a deployment prerequisite
  that has not been verified in this workspace.

### 10.4 Isolated testing approach

- Backend: temp SQLite databases via the existing fixtures; deterministic `now_factory`;
  fake adapters/HTTP responses; no live provider calls.
- Duplicate candidates: boundary tests at 50 km / 6 h, missing coords/time, same provider,
  `other` hazard, one-sided legacy compatibility, reciprocal display, dismissal/confirmation,
  audit rows, authorization denial.
- History: creation row, unchanged-hash metadata-only row (if recorded), changed-hash row,
  missing timestamps not fabricated, retention behavior, no backfill claims.
- Metrics: null-vs-zero, empty feed success, stale vs unknown, denominator correctness,
  pagination.
- Contract tests: update `shared/contracts` and live-response validation together.
- Frontend: pure view-model tests plus SSR render tests; browser verification against an
  isolated backend with seeded events covering each quality state.
- Migrations: upgrade/downgrade on a throwaway SQLite database; verify existing Phase 1A/1B/
  1C data still reads.
- Performance: aggregate queries should use existing indexes; avoid per-event N+1 queries;
  bound candidate recomputation and history reads.

No migration or database operation was executed during this inspection.

---

## 11. Prioritized implementation stages

The ordering below separates low-risk read-only value from state-changing work.

### Stage 4A — Read-only quality summary (no schema change)

- Add a backend aggregation service and `GET /api/v1/data-quality/summary`.
- Count missing coordinates/source URLs/provider timestamps, stale/unknown freshness,
  suspected duplicates, verification states, and latest run counters.
- Add contract, tests, and a compact Overview/Disaster Events strip plus the Data Quality
  page shell.
- Risk: low. No writes, no migration.

### Stage 4B — Durable duplicate investigation

- Add `event_duplicate_candidates` and a thin persistence/review service reusing
  `find_duplicate_candidates`.
- Add reciprocal candidate reads, decision endpoint, reason, and audit.
- Add EventDetail duplicate comparison and Events filter.
- Risk: medium. Requires authorization/audit decisions and careful no-merge semantics.

### Stage 4C — Provider run history and reliability presentation

- Add `provider_ingestion_runs`, write one row per provider run, define retention.
- Add explicit, sample-gated rates to Data Sources/Data Quality.
- Risk: medium. Backfill is impossible; do not imply historical reliability.

### Stage 4D — Event revision history

- Add `event_revisions`, write on content change/review, display forward-only history.
- Risk: medium. Existing history cannot be reconstructed; labels must say so.

### Stage 4E — Review and conflict workflow

- Add an authenticated event review transition with audit, plus material-field conflict
  display.
- Decide whether `conflicting` is a new status value and how `corroborated` is derived.
- Risk: high. Requires authorization scope, audit, and careful language.

### Stage 4F — Data Quality page assembly and documentation

- Assemble the cross-cutting page, navigation entry, responsive layout, and definitions.
- Update `docs/architecture.md`, `docs/api-contracts.md`, `docs/security.md`, and shared
  contracts.
- Run backend/frontend tests, typecheck, build, isolated browser checks, and migration
  round-trips.

Each stage should be approved separately. No stage may merge or delete events automatically.

---

## 12. Risks and unresolved questions

1. **False-positive matching is the largest risk.** Hazard + 50 km + 6 h is insufficient to
   distinguish aftershocks, recurring floods, wildfire complexes, or multiple same-type
   events in one region. Human review and explicit evidence are mandatory.
2. **Area events cannot be matched with the current point model.** EONET LineString/Polygon
   records have null point coordinates. A future geometry-aware matcher is a separate
   decision; do not invent centroids.
3. **`other` is a weak hazard bucket.** USGS non-earthquakes and several EONET categories
   collapse into it, so hazard equality alone is not meaningful there.
4. **Historical provenance cannot be recovered.** Revision and provider-run history must be
   labeled forward-only. Do not backdate or manufacture timestamps.
5. **Publication time is not universally available.** GDACS sometimes retains it as an
   attribute; USGS/EONET do not. The UI must keep using "provider last update" and mark
   publication as unavailable.
6. **Verification semantics are unresolved.** Whether `corroborated` is automatic or
   reviewer-set, and whether `verified` is ever appropriate for provider data, must be
   decided before implementation. Provider data must never be called officially verified.
7. **Authorization scope for event review is unresolved.** Events are currently public and
   not organization-scoped. Reusing incident roles without defining event scope would be a
   security/audit gap.
8. **No merge path exists.** If reviewed confirmation is ever expected to collapse records,
   re-parenting source records and preserving provenance is a destructive operation that
   needs a separate design. Stage 4 should not implement it.
9. **Retention is undecided.** New history tables and the existing `refresh_jobs` table need
   a bounded retention policy; otherwise they grow without limit.
10. **Frontend snapshot limits.** The browser loads at most 600 events; quality metrics must
    come from the backend or be clearly labeled snapshot-scoped.
11. **PostgreSQL is unverified here.** Migrations are written to be portable, but no
    PostgreSQL execution was performed in this inspection.
12. **Showcase mode.** New pages and metrics must degrade to the existing offline state and
    must never substitute demo numbers for missing live data.
13. **Provider GLIDE/identifier extraction is incomplete.** USGS `ids` is not parsed; EONET
    primary source IDs are provider-specific. A future identifier comparison needs a
    documented, provider-by-provider mapping and must not assume universal availability.
14. **Quality terminology.** "Missing", "unknown", "stale", "unavailable", and "rejected"
    must remain distinct. Stale data is not proof of inactivity, and an empty feed is not
    proof that no hazard exists.

---

## Concise implementation plan (pending approval)

1. **4A — Read-only data-quality summary** (no migration): backend aggregate endpoint,
   contract, tests, Overview/Events strip, Data Quality page shell.
2. **4B — Duplicate investigation persistence** (additive migration): candidate pairs,
   reciprocal reads, reviewed dismissal/confirmation with reason and audit; reuse
   `find_duplicate_candidates`; no merge.
3. **4C — Provider run history** (additive migration): per-provider run rows, retention,
   sample-gated reliability presentation; no backfilled claims.
4. **4D — Event revision history** (additive migration): write on content/review change,
   forward-only timeline with explicit "not recorded before" labels.
5. **4E — Event review and conflict representation** (authenticated, audited): decide
   `corroborated`/`conflicting` semantics first; never call provider data officially verified.
6. **4F — Data Quality page, docs, and full verification**: isolated migrations, backend/
   frontend tests, typecheck, build, browser checks, contract and security docs.

Recommended first approval: **4A only**, because it adds value without changing data or
semantics and produces the evidence needed to size the later stages.
