# Phase 3A.1 — Provider Ingestion Reliability Harness

- **Date:** 2026-11-06
- **Scope:** Backend only (`backend/tests`). Main Website, Rescue Dashboard and
  Citizen App untouched.
- **Input:** `docs/PHASE_3A_0_DISASTER_INTELLIGENCE_ASSESSMENT.md` (slice 3A.1).
- **Status:** Complete. 30 new deterministic tests; focused suites and the full
  backend suite pass offline. No production code, schema, migration or
  dependency was changed.

## 1. Objective

Provide a deterministic, offline harness for GDACS, NASA EONET and USGS
ingestion that covers the reliability behaviours the Phase 1B suites did not
exercise, and prove the following invariants:

1. One provider failure never stops the remaining providers.
2. Re-ingestion never creates duplicate source records.
3. Invalid coordinates and timestamps are never replaced by fabricated values.
4. Suspected cross-provider duplicates remain unmerged.
5. Existing operational/demo incident classification is unchanged by ingestion.

## 2. Inspected before writing tests

| Area | Files |
| --- | --- |
| Existing provider tests | `backend/tests/test_ingestion_providers_phase1b.py` |
| Existing service tests | `backend/tests/test_ingestion_service_phase1b.py` |
| Existing API/transport tests | `backend/tests/test_ingestion_api_phase1b.py`, `backend/tests/test_ingestion_http_phase1b.py` |
| Fixtures | `backend/tests/phase1b_support.py`, `backend/tests/conftest.py` |
| Adapters | `backend/app/ingestion/providers/{gdacs,eonet,usgs}.py` |
| Service | `backend/app/ingestion/service.py` |
| Parsing/validation | `backend/app/ingestion/parsing.py`, `backend/app/ingestion/models.py`, `backend/app/ingestion/http.py` |
| Persistence | `backend/app/events/repository.py`, `backend/app/sources/repository.py`, `backend/app/core/freshness.py` |

`HttpxHttpClient` itself was not modified or invoked; the harness substitutes
the existing `FakeHttpClient` at the `HttpClient` protocol boundary, so the
real transport remains fully bypassed.

## 3. Files created

| File | Purpose |
| --- | --- |
| `backend/tests/ingestion_reliability_support.py` | Provider URL map, per-provider zero-record and malformed documents, `build_adapter()` and `build_service()` helpers. All documents are literals or built by `phase1b_support`; the service is always backed by `FakeHttpClient`. |
| `backend/tests/test_provider_reliability_phase3a1.py` | 30 additive tests covering only the gaps listed in §4. |

No existing file was modified. `git status` shows only these two new files from
this task; the pre-existing modified/untracked files listed by Git were left
untouched.

## 4. Existing versus added coverage

| Required behaviour | Already covered (Phase 1B, retained) | Added in 3A.1 |
| --- | --- | --- |
| Valid payload parsing | GDACS field mapping, hazard map, comma-separated point; EONET latest/earliest geometry; USGS earthquake mapping, PAGER, network fallback | Not duplicated. Added zero-record parsing for all three providers (`test_zero_record_document_parses_to_an_empty_batch`). |
| Malformed / incomplete payloads | Malformed XML/JSON per provider; missing categories, PAGER, magnitude, place | USGS non-object feature; USGS feature with `properties: null`; EONET event with no geometry; malformed versus zero-record distinction at the service boundary. |
| Missing external event IDs | GDACS, EONET, USGS parser tests | Not duplicated. |
| Invalid coordinates and timestamps | GDACS invalid point and timestamps; EONET invalid geometry; USGS invalid coordinates and timestamps | GDACS non-numeric / `NaN` / three-value points; EONET malformed, naive and empty geometry dates; USGS overflowing epoch and boolean epoch; persistence-level assertion that these remain `null`/`unknown`. |
| Duplicate IDs inside a provider response | EONET only | USGS parser rejection (`duplicate_in_payload`); GDACS service-level outcome (one source record, no duplicate row). |
| Exact re-ingestion idempotency | Repeated GDACS ingestion; upsert `created_at` retention; `IntegrityError` retry | All three providers in one run and again identically: zero inserts, one duplicate each, one source record each. |
| Changed-content updates | GDACS and USGS | EONET changed title updates the existing event without a second row. |
| Per-record savepoint rollback | Whole-batch commit failure; parser-level rejection of one record | A persistence exception on the middle of three records yields `partial`, commits the other two, and reports accepted/rejected counters. |
| Provider failure isolation | Timeout isolation; two-provider failure; malformed document unhealthy | Three-provider run with a parse failure in the middle; the third provider still succeeds. |
| Zero-record versus malformed response | Malformed document is unhealthy with HTTP 200 | Zero-record is `succeeded`/`current`; malformed is `failed`/`unavailable`, for every provider, at parser and service level. |
| Cross-provider duplicates not merged | Existing near-match test asserts `suspected` and separate rows | The same flag, target event and row count are unchanged after re-ingesting both providers. |
| No fabricated values | Event-without-provider-timestamp freshness | Service-level GDACS test: invalid point and both dates persist as `null`, freshness `unknown`, retrieval time retained separately, `coordinates_rejected` attribute set. |
| Demo/operational classification unchanged | — | Public incident snapshot before/after ingestion: same IDs and same classification counts. |

## 5. Added test inventory (30 cases)

**Parsers (`build_adapter` + `http_response`, no service):**

1. `test_zero_record_document_parses_to_an_empty_batch[gdacs|eonet|usgs]` (3)
2. `test_eonet_geometry_with_invalid_date_is_not_timestamped[3 date forms]` (3)
3. `test_eonet_event_without_geometry_keeps_unknown_location`
4. `test_eonet_record_limit_is_respected`
5. `test_usgs_duplicate_identifier_in_payload_is_rejected`
6. `test_usgs_record_limit_is_respected`
7. `test_usgs_non_object_feature_is_rejected_but_others_parse`
8. `test_usgs_feature_without_properties_keeps_unknown_values`
9. `test_usgs_invalid_epoch_values_are_not_timestamped`
10. `test_gdacs_non_numeric_coordinates_are_rejected[3 forms]` (3)

**Service and read API (`build_service` over `FakeHttpClient`):**

11. `test_zero_record_feed_is_successful_not_failed[gdacs|eonet|usgs]` (3)
12. `test_malformed_document_is_failed_and_unavailable_for_every_provider[3]` (3)
13. `test_gdacs_duplicate_identifier_inside_payload_yields_one_source_record`
14. `test_record_failure_rolls_back_only_that_record`
15. `test_middle_provider_parse_failure_does_not_stop_the_third_provider`
16. `test_reingesting_every_provider_keeps_one_source_record_each`
17. `test_eonet_changed_content_updates_the_existing_event`
18. `test_suspected_cross_provider_duplicate_stays_unmerged_after_reingestion`
19. `test_invalid_provider_values_are_persisted_as_unknown_not_defaults`
20. `test_ingestion_does_not_add_or_reclassify_public_incidents`

No test performs network I/O. The three opt-in live connectivity tests remain
skipped because their environment flag is not set.

## 6. Commands and results

Working directory: `E:\project\RESQNET-AI\backend`; interpreter
`../.venv/Scripts/python.exe`. `--basetemp` was always outside the repository.

| # | Command | Result |
| --- | --- | --- |
| 1 | `python -m pytest tests/test_provider_reliability_phase3a1.py -q --basetemp="$TEMP/resqnet-phase3a1-newmodule"` | 30 passed in 8.22 s |
| 2 | `python -m pytest tests/test_ingestion_providers_phase1b.py tests/test_ingestion_service_phase1b.py tests/test_ingestion_api_phase1b.py tests/test_ingestion_http_phase1b.py tests/test_provider_reliability_phase3a1.py -q --basetemp="$TEMP/resqnet-phase3a1-focused"` | 102 passed in 23.87 s |
| 3 | `python -m pytest -q --basetemp="$TEMP/resqnet-phase3a1-full"` (TEMP on C:) | 10 failed, 486 passed, 3 skipped in 146.81 s — all failures were evidence uploads returning HTTP 507 (`insufficient_volume_space`); see finding F-3A1-02. |
| 4 | Same full command with `--basetemp=E:/resqnet-test-tmp/phase3a1-full` before the parent directory existed | 326 errors at fixture setup (`FileNotFoundError` creating the basetemp root) — harness setup issue only. |
| 5 | After creating `E:/resqnet-test-tmp`, same full command | **496 passed, 3 skipped in 116.42 s** |

The 3 skips are the pre-existing opt-in live connectivity tests in
`backend/tests/test_real_connectivity_phase1b.py`; they were not enabled or
modified.

## 7. Discovered findings

### F-3A1-01 — GDACS adapter lacks `duplicate_in_payload` parity (low severity)

- **Evidence:** `backend/app/ingestion/providers/gdacs.py:181-208` iterates RSS
  items without an identifier `seen` set. EONET and USGS both reject repeated
  identifiers with category `duplicate_in_payload`
  (`backend/app/ingestion/providers/usgs.py:115-148`).
- **Observed behaviour:** a GDACS document containing the same event twice
  produces `received=2, inserted=1, duplicates=1, rejected=0` and exactly one
  canonical event plus one source record. The service-level upsert prevents any
  duplicate row; only the provider health counters overstate the number of
  distinct records received, and the duplicate is counted as content-identical
  rather than as a malformed payload.
- **Impact:** no data corruption and no duplicate source records. Reporting
  precision only.
- **Action:** not changed, per the restriction against modifying production
  provider behaviour without prior separate approval. Recommended as a small,
  separately authorized follow-up.

### F-3A1-02 — Full suite requires a volume with `storage_reserve_bytes` free (test environment)

- **Evidence:** `backend/app/storage/service.py:365-368` rejects an allocation
  when `free - required < reserve_bytes`; the default reserve is 10 GiB
  (`backend/app/core/config.py:202`). The C: volume had 9.3 GiB free, so every
  evidence upload in `backend/tests/test_incident_evidence.py` returned 507.
- **Impact:** an environment prerequisite, not an ingestion or application
  defect. The guard behaved as designed.
- **Action:** none. Full-suite runs must use a temp volume with at least the
  configured reserve free; E: (31 GiB free) was used and the suite passed.

No other defect was exposed. In particular, no invalid coordinate or timestamp
was fabricated, no source record was duplicated by re-ingestion, and the
suspected cross-provider duplicate kept its identity and flag.

## 8. Remaining gaps

- **Live smoke:** intentionally absent. The harness is fully offline, so it
  cannot detect provider schema drift or real feed changes.
- **True concurrency:** the existing `IntegrityError` retry test simulates a
  conflicting insert in-process. Multi-process concurrency against a shared
  database is not covered.
- **Scheduling and refresh trigger:** out of scope for 3A.1 and still tracked as
  P0-1/P0-2 in the Phase 3A.0 register.
- **GDACS duplicate parity:** F-3A1-01 remains open pending separate
  authorization.
- **Transport retries/backoff:** covered only with mocked transport in
  `test_ingestion_http_phase1b.py`; no live endpoint is exercised.

## 9. Safety and scope compliance

- No live provider call was made; all documents are fixtures served by
  `FakeHttpClient`.
- The active database was not opened or modified; every test used its own
  `tmp_path` SQLite database.
- No schema, migration, dependency, provider, service or frontend change.
- Only additive files were created under `backend/tests` and this report under
  `docs`.
- Pre-existing worktree changes were preserved.
- No deployment or publication occurred.

## 10. Next authorized step

Phase 3A.1 is complete and this task stops here. A separately authorized
follow-up could (a) add GDACS `duplicate_in_payload` parity and (b) define an
opt-in, read-only live smoke run per the Phase 3A.0 acceptance criteria.
