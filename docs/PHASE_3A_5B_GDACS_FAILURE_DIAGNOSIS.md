# Phase 3A.5B — GDACS RSS Failure Diagnosis (Read-Only)

- **Date:** 2026-11-06
- **Repository:** `E:\project\RESQNET-AI`
- **Input:** `docs/PHASE_3A_5A_OPERATOR_E2E_VERIFICATION_REPORT.md`
- **Scope:** Read-only diagnosis of the GDACS parse failure observed in the
  Phase 3A.5A authorized refresh. No application source, test, configuration,
  dependency, database, or migration was modified. No refresh job was created
  and no external provider was called.
- **Outcome:** Failure class is confirmed. The **input-level root cause is still
  unknown**, because the underlying `xml.etree.ElementTree.ParseError` is
  discarded before it reaches any log, job record, or health row.

## 1. Symptom under investigation

The Phase 3A.5A refresh (job `899cebc0-b372-4985-8f7d-a4ad4aa4758d`,
2026-11-06 15:24, status `partial`) reported:

| Provider | Result |
| --- | --- |
| GDACS | failed — 0 received, `invalid_response`, detail `GDACS RSS document could not be parsed` |
| NASA EONET | succeeded — 200 received, 3 new, 2 updated, 195 duplicates |
| USGS | succeeded — 194 received, 194 new |

## 2. Files and functions inspected

| File | Functions / regions |
| --- | --- |
| `backend/app/ingestion/providers/gdacs.py` | `GdacsAdapter.parse` (l.164–208), `_parse_item` (l.210+), `NS` (l.41), `FEED_URL` (l.64), metadata (l.133–157) |
| `backend/app/ingestion/service.py` | `IngestionService.run` (l.144–179), `_record_failure` (l.314–363), `ProviderRunSummary` serialization (l.57–72) |
| `backend/app/ingestion/refresh.py` | worker `_execute` provider loop, `record_provider_result`, `record_provider_failure` |
| `backend/app/ingestion/http.py` | `HttpxHttpClient.get` (l.115–181), limits `DEFAULT_MAX_RESPONSE_BYTES` / `DEFAULT_TIMEOUT_SECONDS` / `DEFAULT_MAX_RETRIES` (l.26–28), `HttpResponse` (l.32–36), request headers (l.117–123) |
| `backend/app/ingestion/parsing.py` | timestamp/coordinate/text helpers used by `_parse_item` |
| `backend/app/ingestion/adapter.py` | `ProviderAdapter.fetch` |
| `backend/tests/test_ingestion_providers_phase1b.py` | GDACS adapter suite |
| `backend/tests/test_provider_reliability_phase3a1.py` | Phase 3A.1 reliability suite |
| `backend/tests/phase1b_support.py` | `gdacs_rss()`, `gdacs_item()`, `http_response()` fixtures |
| `backend/tests/ingestion_reliability_support.py` | `MALFORMED_DOCUMENTS`, `ZERO_RECORD_DOCUMENTS`, `build_adapter()`, `build_service()` |
| `backend/tests/test_ingestion_service_phase1b.py`, `test_ingestion_api_phase1b.py`, `test_ingestion_http_phase1b.py` | service, transport, API coverage |
| `backend/tests/test_real_connectivity_phase1b.py` | optional live-DB read-only checks |
| `docs/PHASE_3A_5A_OPERATOR_E2E_VERIFICATION_REPORT.md` | recorded run details |
| `docs/PHASE_3A_1_PROVIDER_RELIABILITY_REPORT.md`, `docs/PHASE_3A_2_REFRESH_API_SECURITY_REPORT.md` | confirm no production ingestion change in those phases |
| Uvicorn task output log for the 3A.5A session (`...\tasks\b7grylh11.output`) | runtime log evidence |
| `resqnet-local.db` | read-only SQL over `refresh_jobs` / source health history |

## 3. Exact exception flow

1. `GdacsAdapter.fetch()` calls `client.get(FEED_URL)`.
   `HttpxHttpClient.get` raises `ProviderFetchError` for transport failure,
   timeout, non-2xx status (`provider returned HTTP {status}`), or body larger
   than 5 MiB. None of those is the observed message.
2. A body therefore reached `GdacsAdapter.parse` successfully. At
   `gdacs.py:166–167`:

   ```python
   root = ET.fromstring(content)
   ```

   This is a strict, well-formedness check over the whole document.
3. On `ET.ParseError`, `gdacs.py:168–172` raises:

   ```python
   raise ProviderParseError(
       SourceErrorCategory.invalid_response,
       "GDACS RSS document could not be parsed",
   ) from exc
   ```

   The literal string is the only detail that survives. `exc` is attached as
   `__cause__` and is never read again.
4. `IngestionService.run` (l.163–172) catches `ProviderError` and calls
   `_record_failure(..., category=exc.category, detail=exc.detail)`.
   The `ProviderParseError` object, its `__cause__`, and its traceback are
   dropped at this boundary.
5. `_record_failure` writes `error_detail=detail[:200]` into
   `ProviderRunSummary` (l.360) and records source health with the category
   only (l.328–341).
6. `RefreshService` stores the summary in the job's JSON `providers` payload.
   The provider loop only logs unexpected exceptions (type name only); a
   returned failure summary is not logged, so nothing reached the uvicorn log.
7. The operator UI renders the summary detail verbatim, which is exactly the
   text recorded in Phase 3A.5A.

Only two adapter strings map to `invalid_response` here: `could not be parsed`
(XML not well-formed) and `has no channel` (well-formed XML, wrong root shape).
The observed message is unambiguously the former.

## 4. Why the cause is hidden

| Layer | What is retained | What is lost |
| --- | --- | --- |
| `GdacsAdapter.parse` | generic detail string | `ET.ParseError` type, message, line/column, offset |
| `IngestionService.run` | `category`, `detail` | exception object, `__cause__`, traceback |
| `_record_failure` | category, truncated detail | everything else |
| `refresh.py` | summary dict | no log line for returned failures |
| Job JSON | `error_category`, `error_detail` | no transport metadata, no body sample |
| Source health | category, counts, timestamps | no cause |

No response headers, status code, byte length, or checksum of the failing body
are persisted. The raw body is not retained anywhere; this was verified rather
than assumed (job JSON contains only the generic string, and the runtime log
contains only HTTP access lines).

## 5. What the failure can and cannot be

**Cannot be** (excluded by code path, not by guesswork):

- non-2xx HTTP status, DNS failure, connect/read timeout, redirect loop, or an
  oversized body — each produces a distinct `ProviderFetchError` detail;
- the `has no channel` branch — different literal string;
- a content-type or charset-header problem in itself — the adapter never reads
  `response.headers`, and valid XML labelled `text/html` still parses (tested
  offline, §7);
- a local code regression — `backend/app/ingestion/providers/gdacs.py` is
  unmodified relative to the committed snapshot (`git status` clean), its mtime
  is 2026-10-30 06:58:39, and Phase 3A.1/3A.2 changed no production ingestion
  code.

**Must be**: a 2xx response whose body is not a well-formed XML document as
`ET.fromstring` defines it.

## 6. Historical evidence (read-only DB query)

| Job (short) | UTC time | GDACS status | received | inserted |
| --- | --- | --- | --- | --- |
| `652940ee` | 2026-11-01 19:25 | succeeded | 78 | 78 |
| `a2f5ac57` | 2026-11-02 17:24 | succeeded | 102 | 64 |
| `4af2bbe3` | 2026-11-02 18:44 | succeeded | 100 | 2 |
| `e6462ccd` | 2026-11-02 20:13 | succeeded | 106 | 6 |
| `33e63444` | 2026-11-02 21:12 | succeeded | 124 | 18 |
| `4d69e54c` | 2026-11-02 22:03 | succeeded | 125 | 2 |
| `b3de7f75` | 2026-11-03 01:21 | succeeded | 16 | 0 |
| `73c8e212` | 2026-11-03 01:22 | succeeded | 16 | 0 |
| `899cebc0` | 2026-11-06 15:24 | failed | 0 | 0 |

Eight consecutive successes used the same adapter code, followed by one
failure about three days later. This points to a change on the delivery side
(feed content, feed encoding, or an intermediary response) rather than to the
parser configuration itself.

## 7. Offline characterization (adapter unchanged, no network)

The real `GdacsAdapter.parse` was exercised in-process against synthetic
`HttpResponse` bodies. No source file was edited and no provider was contacted.

| Synthetic 2xx body | Adapter detail | Hidden `ET.ParseError` cause |
| --- | --- | --- |
| empty body | could not be parsed | `no element found: line 1, column 0` |
| whitespace only | could not be parsed | `no element found: line 2, column 2` |
| HTML page, well-formed | **has no channel** | none |
| HTML without doctype, well-formed | **has no channel** | none |
| undefined entity `&nbsp;` | could not be parsed | `undefined entity: line 1, column 157` |
| bare `&` in text | could not be parsed | `not well-formed (invalid token): line 1, column 155` |
| truncated mid-tag | could not be parsed | `no element found: line 1, column 34` |
| leading whitespace before XML declaration | could not be parsed | `XML or text declaration not at start of entity: line 2, column 0` |
| UTF-16LE bytes with UTF-8 declaration | could not be parsed | `encoding specified in XML declaration is incorrect: line 1, column 31` |
| UTF-8 declaration + one invalid byte | could not be parsed | `not well-formed (invalid token): line 1, column 74` |
| valid XML, `content-type: text/html` | parsed (received=1) | none |
| UTF-8 BOM + valid XML | parsed (received=1) | none |

Two consequences:

- The observed message is produced by many distinct causes; it does not
  discriminate between them.
- Content-type mislabelling and a UTF-8 BOM are ruled out as sufficient causes.
  A well-formed HTML error page is also ruled out for this incident: it would
  have produced `GDACS RSS document has no channel`, not the recorded text.

## 8. Confirmed facts

1. GDACS returned a 2xx response in the Phase 3A.5A run; the failure happened at
   whole-document XML parsing, not at transport, status, or size handling.
2. `ET.fromstring` rejected the body on well-formedness/encoding grounds.
3. The adapter's item-level isolation (`invalid_event`, `missing_identifier`,
   `gdacs.py:186–205`) never ran, because it is downstream of the document
   parse; the failure is document-wide, not record-specific.
4. The exact `ParseError` (message, line, column) is discarded at
   `gdacs.py:168–172` and never logged, persisted, or surfaced.
5. The raw failing body, status code, response headers, and body length were
   not retained, so no offline replay of the actual payload is possible.
6. `GdacsAdapter` code has not changed since 2026-10-30; it parsed successfully
   in eight jobs through 2026-11-03 01:22 and failed once on 2026-11-06.
7. The adapter ignores response headers entirely; content-type is not validated
   and cannot by itself cause this message.
8. Current tests do not cover any of the body shapes that reproduce this
   message other than a single truncated-document case.

## 9. Hypotheses (unconfirmed, ranked by plausibility)

1. **Upstream malformed XML in the feed.** An unescaped `&` or an undeclared
   HTML entity in a GDACS description is the most common way for a
   previously valid RSS feed to break. Both reproduce the exact message.
2. **Encoding change or mixed-encoding bytes.** A declaration/byte mismatch, or
   a stray invalid byte introduced upstream, reproduces the message.
3. **Truncated or interrupted body with a 2xx status.** A proxy or CDN
   terminating the stream early would leave a valid status and an incomplete
   document. GDACS is behind an edge; this is plausible but unverified.
4. **Intermediary response instead of the feed.** A well-formed HTML/WAF page is
   ruled out (§7), but a *malformed* or binary intermediary body would produce
   the same message and cannot be excluded without the payload.

Nothing in the retained evidence distinguishes these. Selecting one now would
be speculation.

## 10. Current test coverage

| Case | Covered? | Where |
| --- | --- | --- |
| Valid GDACS RSS, full optional field set | yes | `phase1b_support.gdacs_rss()` + provider suite |
| All three namespaces (`gdacs`, `georss`, `geo`) | yes | fixture declares prefixes |
| Optional/missing fields | partially — individual field helpers | parsing tests |
| Malformed XML | yes, one case (`"<rss><channel>"`) | provider suite, 3A.1 reliability suite |
| Empty / whitespace body | no | — |
| Unexpected content-type with valid XML | no | — |
| HTML or intermediary body | no | — |
| Encoding variants, BOM, declaration mismatch | no | — |
| Undefined entity / bare ampersand | no | — |
| Truncated document | no (only the unterminated-tag case) | — |
| Missing identifier | yes | `missing_identifier` tests |
| Invalid identifier/fields | yes | `invalid_event` tests |
| Preservation of the underlying parse cause | no | — |

Note: existing malformed-XML tests assert only the category
(`invalid_response`) and the generic detail, so they would not detect a
regression that widens the cause-discarding behaviour.

## 11. Offline reproducibility

The **failure message** is fully reproducible offline, deterministically, with
the production adapter and no network access (§7). Any of the synthetic bodies
above yields the identical operator-visible string.

The **specific 3A.5A failure** is not reproducible offline, because the payload
was never retained. Reproducing the incident itself would require one
controlled live fetch, which this task explicitly forbids.

## 12. Recommended minimal fix (not implemented)

Ordered by value per line changed:

1. **Preserve a sanitized cause.** In `gdacs.py:168–172`, append the
   `ParseError` text (message + line/column) to the detail, bounded to the
   existing 200-character truncation. This is the single highest-value change:
   it converts every future occurrence of this class into a self-diagnosing
   event without storing any response body or provider content. Keep the
   existing category (`invalid_response`).
2. **Capture non-content response metadata on failure.** Status code, body byte
   length, and content-type are non-sensitive and would separate "truncated
   body" from "malformed feed". Optional, and second in priority.
3. **Harden document acceptance, not record acceptance.** Tolerate a UTF-16
   declaration/BOM combination and leading whitespace, and strip the BOM
   robustly. Do not add a lenient HTML-recovery parser: a feed that cannot be
   parsed should stay a visible failure rather than be partially guessed, per
   the project's no-fabrication rule.
4. **No retry-on-parse-failure change.** A parse failure is deterministic for a
   given body; adding retries would only multiply provider calls.

Deliberately **not** recommended: logging or persisting the raw feed body. It
contains third-party content and is unnecessary once the parse cause is kept.

## 13. Proposed regression tests

Additive, offline, using the existing `FakeHttpClient` boundary:

1. Parameterized malformed bodies — empty, whitespace, undefined entity, bare
   `&`, truncated, leading whitespace, declaration/encoding mismatch — each
   asserting `invalid_response` **and** that the detail now contains the
   underlying parse reason with a line/column.
2. A valid-RSS body served as `text/html` still parses, locking in
   that header handling is not the cause.
3. UTF-8 BOM and UTF-16LE-with-BOM documents parse once hardening (§12.3) is
   authorized.
4. A well-formed non-RSS body (HTML) asserts the distinct `has no channel`
   detail, keeping the two `invalid_response` paths separable.
5. A service-level test asserting the failure summary retains the cause text
   through `IngestionService.run` → `ProviderRunSummary`, and that the refresh
   job payload carries it unchanged.
6. A test asserting no response body bytes appear in the recorded failure
   detail.

## 14. Will controlled live verification be necessary?

Yes, but not as a reproduction attempt. Once the cause-capture change is
authorized and deployed to the development environment, **one** manual
authorized refresh is required to observe the actual GDACS parse reason. That
single observation converts the ranked hypotheses in §9 into a confirmed root
cause. Until then the input-level cause remains unknown, and this report should
not be read as blaming GDACS upstream.

No live call is justified before the fix, because the current code discards
exactly the information such a call would be made to obtain.

## 15. Boundary compliance

- No source, test, configuration, dependency, database, or migration file was
  created or modified; this report is the only artifact written.
- No refresh endpoint was called and no refresh job was created.
- No external provider was contacted; all characterization ran in-process
  against synthetic bodies.
- No credentials, tokens, or private configuration were read into or printed
  in this report.
- Read-only SQL was used against the local development database; nothing was
  reset, reseeded, or restored.

## 16. Conclusion

The failure is confirmed to be a whole-document XML well-formedness/encoding
rejection of a 2xx GDACS response, occurring in unchanged adapter code that had
succeeded eight times in the preceding days. The precise input-level root cause
is **unknown**, because the parser's actual `ParseError` is discarded at
`backend/app/ingestion/providers/gdacs.py:168` and never recorded. The minimal,
non-invasive path to a confirmed cause is to retain that sanitized error text,
then perform one authorized live refresh.
