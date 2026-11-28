# Phase 3A.5C — GDACS Parse Error Observability

- **Date:** 2026-11-06
- **Repository:** `E:\project\RESQNET-AI`
- **Inputs:** `docs/PHASE_3A_5A_OPERATOR_E2E_VERIFICATION_REPORT.md`,
  `docs/PHASE_3A_5B_GDACS_FAILURE_DIAGNOSIS.md`,
  `docs/PHASE_3A_1_PROVIDER_RELIABILITY_REPORT.md`
- **Status:** Implemented, offline-tested, and reported. No live provider
  request, refresh job, scheduler change, migration, dependency change, or
  deployment was performed. Live verification is **not** started.

## 1. Files changed

| File | Change |
| --- | --- |
| `backend/app/ingestion/providers/gdacs.py` | Added `_parse_failure_detail()` plus three module constants; replaced the fixed detail string in the `ET.ParseError` handler. +24 / −1 lines. |
| `backend/tests/test_gdacs_observability_phase3a5c.py` | New module with 15 offline tests (7 parametrized malformed bodies + 8 targeted cases). |
| `docs/PHASE_3A_5C_GDACS_OBSERVABILITY_REPORT.md` | This report. |

No other production file was touched. `backend/app/ingestion/refresh.py` and
`backend/tests/test_refresh_phase1c2.py` already had uncommitted changes before
this phase; they were read, not modified, and are untouched by this work.

## 2. Exact behavior

### Before

`GdacsAdapter.parse` caught `ET.ParseError` and raised:

```text
GDACS RSS document could not be parsed
```

The exception was chained (`from exc`) but `__cause__` was never read by the
service, the job store, or any logger, so the parser reason and position were
discarded.

### After

The same prefix is retained, followed by a sanitized parser reason and
position, bounded to the 200-character storage limit:

| Synthetic 2xx body | Stored detail (length) |
| --- | --- |
| empty | `GDACS RSS document could not be parsed: no element found: line 1, column 0` (74) |
| whitespace only | `GDACS RSS document could not be parsed: no element found: line 2, column 1` (74) |
| undefined entity | `GDACS RSS document could not be parsed: undefined entity: line 1, column 54` (75) |
| bare `&` | `GDACS RSS document could not be parsed: not well-formed (invalid token): line 1, column 55` (90) |
| truncated | `GDACS RSS document could not be parsed: no element found: line 1, column 41` (75) |
| UTF-16 bytes, UTF-8 declaration | `GDACS RSS document could not be parsed: encoding specified in XML declaration is incorrect: line 1, column 31` (109) |
| leading whitespace before declaration | `GDACS RSS document could not be parsed: XML or text declaration not at start of entity: line 2, column 1` (104) |

Implementation detail (`backend/app/ingestion/providers/gdacs.py`):

- `_PARSE_DETAIL_PREFIX` keeps the recognizable text.
- `_UNSAFE_REASON_CHAR = re.compile(r"[^A-Za-z0-9 ():,.-]")` replaces every
  character outside the expat message vocabulary with a space, so markup
  delimiters (`<`, `>`, `&`), quotes, slashes, query separators, and control
  characters cannot survive. This is defence in depth; expat messages do not
  normally echo body content.
- `_WHITESPACE_RUN` collapses runs of whitespace.
- The reason is truncated to `200 − len(prefix) − 2`, so the returned string is
  never longer than 200 characters.
- The original exception remains chained via `from exc`.
- The `has no channel` branch is unchanged and still emits
  `GDACS RSS document has no channel` for well-formed non-RSS XML.

Unchanged: successful parsing, item mapping, source IDs, deduplication,
persistence, retry behavior, and the error category (`invalid_response`).

## 3. Propagation verified

The detail reaches, without further loss:

1. `ProviderParseError.detail` (adapter).
2. `ProviderRunSummary.error_detail` (service; `_record_failure` truncates to
   200, which the new value already satisfies).
3. Source health `last_error_category` (category only; no new field added).
4. Refresh job provider entry `error_detail` (`_safe_detail` collapses
   whitespace and truncates to 200; the new value is already collapsed).

Both downstream bounds are 200 characters and are not more restrictive than the
adapter's own bound, so no information is added downstream and none is lost
beyond the documented cap.

## 4. Tests added

`backend/tests/test_gdacs_observability_phase3a5c.py` (15 tests, all offline via
`FakeHttpClient` / synthetic `HttpResponse`):

- empty and whitespace-only bodies;
- undefined entity and bare ampersand;
- truncated document;
- encoding declaration mismatch and leading whitespace before the declaration;
- valid RSS with a misleading `text/html` content type still parses unchanged;
- well-formed non-RSS XML keeps the distinct `has no channel` detail;
- adapter detail does not contain body markers, markup, URL separators, or `http`;
- long synthetic message is capped at exactly 200 characters and loses
  out-of-vocabulary characters;
- `IngestionService` summary and source health keep the reason and position;
- service summary does not leak a body marker;
- a real `RefreshService` job (recording executor, isolated SQLite) keeps
  `undefined entity` + line/column in the provider payload;
- the refresh job payload does not persist body content.

## 5. Commands and results

All commands run from `E:\project\RESQNET-AI\backend` with
`E:/project/RESQNET-AI/.venv/Scripts/python.exe -m pytest -o addopts=""`.

| # | Scope | Command suffix | Result |
| --- | --- | --- | --- |
| 1 | New focused tests | `tests/test_gdacs_observability_phase3a5c.py -q` | **15 passed** in 2.60 s |
| 2 | GDACS, ingestion, refresh regression | the eight files listed below `-q` | **158 passed** in 49.39 s |
| 3 | Full backend suite, default C: temp | `-q` | 10 failed, 524 passed, 3 skipped in 153.57 s — see §6 |
| 4 | Full backend suite, E: temp | `--basetemp=E:/Temp/resqnet-3a5c-pytest -q` | **534 passed, 3 skipped** in 120.90 s |

Command 2 file list: `test_ingestion_providers_phase1b.py`,
`test_ingestion_service_phase1b.py`, `test_ingestion_api_phase1b.py`,
`test_ingestion_http_phase1b.py`, `test_provider_reliability_phase3a1.py`,
`test_refresh_phase1c2.py`, `test_refresh_security_phase3a2.py`,
`test_gdacs_observability_phase3a5c.py`.

Totals are consistent across runs: 537 collected (15 new + 522 pre-existing),
3 skipped, 534 passed on the E: run.

## 6. The 10 C:-drive failures are environmental

All ten failures were in `tests/test_incident_evidence.py` and asserted an
upload status of `201` but received `507 Insufficient Storage`, with the logged
reason `insufficient_volume_space`. The C: volume has 9.3 GiB free while E: has
31 GiB; the evidence tests write to `tmp_path` on C: and are rejected by the
storage guard. The same suite passed on E: with no code change between runs, so
these failures are unrelated to the GDACS adapter work and to this phase. E:
was used for the authoritative full-suite run, as the task instructed.

## 7. Remaining risks

1. **Unknown declared encoding still bypasses this path.** Offline probing
   confirmed that `ET.fromstring` raises `LookupError` (not `ET.ParseError`) for
   a body declaring an unrecognized encoding, e.g.
   `<?xml version="1.0" encoding="XXXX"?>` → `LookupError: unknown encoding:
   XXXX`. That case still falls through `IngestionService.run`'s generic handler
   as category `unknown`, detail `unexpected provider error`, with the cause
   lost. It was intentionally not changed because the authorized scope is the
   `ET.ParseError` branch; adding it would also change the recorded category.
2. **Sanitization may split unusual future messages.** A future expat message
   using a character outside `A-Za-z0-9 ():,.-` will have that character
   replaced by a space. The reason remains readable but not verbatim. This is
   the intended trade-off for never storing provider-controlled fragments.
3. **The 200-character cap can truncate a long future message** mid-token. The
   prefix, the reason category, and at least part of the position remain. Tested
   at the boundary.
4. **The original Phase 3A.5A input cause is still unknown.** This change makes
   the next failure self-diagnosing; it does not retroactively recover the
   discarded 2026-11-06 payload.
5. **Transport metadata is still not recorded** (status is implicitly 2xx,
   content type and body length are not stored). Not required by this task and
   not changed.
6. **No retry, category, or semantic change** was introduced, so an unparseable
   feed is still one visible failure rather than a partially guessed success.

## 8. Readiness for live verification

The implementation is ready for a **separately authorized** live verification:
it is a localized, bounded, character-sanitized change with no schema,
configuration, dependency, or deployment impact, and the offline suite covers
the adapter, service, source-health, and refresh-job boundaries.

A live check would consist of exactly one authorized manual refresh in the
development environment, then reading the GDACS entry's `error_detail` from the
resulting job. If GDACS parses, the change is a no-op for that run; if it fails,
the recorded detail will name the parser reason and position and will confirm or
reject the ranked hypotheses in `PHASE_3A_5B`. This report does not start that
step.

## 9. Boundary compliance

- No live GDACS (or other provider) request.
- No ingestion refresh job and no scheduler.
- No database migration; the development database was not modified or reset.
- No dependency change and no deployment.
- No unrelated refactoring; the adapter diff is 24 added lines and 1 changed
  line.
- Scratch test output was placed under `E:/Temp/resqnet-3a5c-pytest`; no
  repository data was deleted.
