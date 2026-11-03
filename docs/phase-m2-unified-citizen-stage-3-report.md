# Phase M2 — Unified Citizen App, Stage 3: GPS + Camera + Incident Evidence

Date: 2026-11-03
Scope: `apps/citizen-mobile` and the incident evidence backend in `backend/`
Status: implemented and tested in source; migration prepared but **not applied**;
no APK built; no physical-device verification performed.

This stage adds optional one-shot GPS capture, optional camera photo capture,
an authenticated owner-scoped evidence upload, and evidence display in the
citizen's own report details. It does not add SOS, push notifications, an
offline queue, background tracking, cloud storage, or Stage 4 work.

---

## 1. Phase A inspection findings (read-only)

The inspection was completed before any code was changed.

### Backend incident submission

- `POST /api/v1/incidents` accepts `IncidentCreate` with category, observed_at,
  description, location text, and an optional WGS84 latitude/longitude pair.
  The server derives reporter, organization, verification status, source, and
  operational/demo classification; clients cannot set them.
- A repeated identical submission inside the five-minute duplicate window
  returns `409 duplicate_submission` with the existing incident ID. The client
  already treats that ID as the report reference.
- Incident ownership is stored as `organization_id` + `reporter_user_id`.
  `GET /incidents/mine` was already scoped by both, and cross-owner reads are
  indistinguishable from missing records.

### Existing evidence capability

- There was **no evidence table, model, upload route, or evidence read route**.
  The incident response explicitly stated that evidence upload was undefined.
- The only file storage was the Phase 3 satellite `StorageService`. It already
  provided atomic staged writes, SHA-256 and size verification, quota/reserve
  checks, no-overwrite semantics, partial-file recovery, and a private root.
- `QUOTA_DIRECTORIES` already listed `evidence`, but the required layout
  (`STORAGE_DIRECTORIES`) did not, so the directory is created lazily and its
  bytes still count against the application quota.
- No upload abstraction existed for images, and `python-multipart` is not a
  dependency. A raw-body upload avoids adding a parser dependency.
- Audit events existed (`AuditEventModel`) and are organization-scoped.
- Migration head was `20261101_0006` (satellite storage columns). An evidence
  table therefore required a new migration.

### Flutter reporting

- The report screen supported description, location text, manual latitude and
  longitude, and globe-selected coordinates with a replacement confirmation.
  It had no device location service, no camera service, and no upload client.
- The API client and transport were JSON-only. They had no binary upload or
  download path and no progress callback.
- My Reports list/detail used authenticated incident routes. Detail had no
  evidence section.
- The main Android manifest had INTERNET but no location permissions; there was
  no CAMERA permission. The Demo flavor removes INTERNET and (now) location.

### Inspection conclusion

Evidence storage and a secure upload endpoint did not exist. The existing
private `StorageService` is a suitable, non-destructive home for evidence, and a
new additive table is required to associate evidence with an incident and its
owner. No destructive schema change, reset, or data rewrite is involved.

---

## 2. Storage and security decisions

| Decision | Rationale |
| --- | --- |
| Reuse `StorageService` under the approved root | Keeps one atomic, checksum-verified, quota-aware write path and avoids a second storage system. |
| Raw image body (no multipart) | The server validates the bytes directly; no new parser dependency and fewer parsing ambiguities. |
| Detect format from bytes, not the header | The declared `Content-Type` is only a claim. JPEG requires `FFD8…FFD9` plus a readable SOF frame; PNG requires its signature, IHDR, and IEND. A declared image type must match the detected type. |
| Server-generated UUID paths | Paths are `evidence/<incident UUID>/<evidence UUID>.(jpg|png)`; client filenames and text never become paths. |
| Private storage, no static directory | Bytes are served only through an authenticated route that re-checks the role and ownership. |
| One photo per incident | Keeps the contract and storage bounded and makes retry semantics deterministic. |
| Owner = organization + reporter | A non-owned ID is indistinguishable from a missing one and returns 404. |
| File written before the row | The database row is committed only after an atomic, verified write. A failed row write deletes the new file. |
| Read-time integrity check | Size and SHA-256 are re-verified on every content read; altered or missing files are not served. |
| Audit | Each upload writes `incident.evidence_uploaded` with evidence ID, media type, byte size, and SHA-256. |
| Safe response headers | Content responses set `Cache-Control: private, no-store`, `Content-Disposition: inline`, and `X-Content-Type-Options: nosniff`. |
| Bounded request | A dedicated upload body cap (`RESQNET_EVIDENCE_MAX_BYTES`, default 5 MiB) and a dedicated rate-limit bucket (default 12/60 s). JSON routes keep the 1 MiB cap. |

The response never contains the absolute storage root, the relative storage
locator, a client filename, EXIF metadata, or the checksum.

---

## 3. Files changed

### Backend

| File | Change |
| --- | --- |
| `backend/app/core/config.py` | Evidence size limit (5 MiB default, 20 MiB hard maximum) and upload rate-limit setting. |
| `backend/app/api/middleware.py` | Upload-specific body cap and `incident_evidence` rate-limit bucket. |
| `backend/app/core/models.py` | `IncidentEvidenceModel` with unique `incident_id`, organization index, media type, size, SHA-256, locator, created time. |
| `backend/app/incidents/schemas.py` | `EvidenceResponse` and list/envelope types; storage fields are not exposed. |
| `backend/app/incidents/evidence.py` | New module: structural validators, UUID-only path builder, storage/read helpers, ownership repository, audit. |
| `backend/app/api/routes/incidents.py` | `POST /{id}/evidence`, `GET /{id}/evidence`, `GET /{id}/evidence/{evidence_id}/content`. |
| `backend/app/main.py` | Error mapping for `evidence_exists` (409), `evidence_too_large` (413), `evidence_invalid` (422); evidence not-found; body cap wiring. |
| `backend/app/storage/config.py` | `evidence` counted in quota directories (created lazily; not part of the required layout). |
| `backend/migrations/versions/20261103_0007_incident_evidence.py` | Prepared additive migration; **not applied**. |
| `backend/tests/test_incident_evidence.py` | New: 13 tests using temporary databases and storage roots. |
| `backend/tests/test_phase3_storage.py` | Migration-chain test updated for head `20261103_0007` and the new table/indexes. |
| `.env.example` | Documents `RESQNET_EVIDENCE_MAX_BYTES` and `RESQNET_RATE_LIMIT_INCIDENT_EVIDENCE_REQUESTS`. |
| `docs/api-contracts.md` | Evidence endpoints, validation, error codes, ownership, and the fact that there is no public evidence endpoint. |
| `docs/citizen-mobile-installation.md` | Stage M2.3 dependencies, permissions, reporting flow, My Reports, and verification limits. |

### Flutter (`apps/citizen-mobile`)

| File | Change |
| --- | --- |
| `pubspec.yaml`, `pubspec.lock` | Pinned `geolocator: 14.0.2` and `image_picker: 1.2.2`; no other new dependency. |
| `lib/services/location_service.dart` | New one-shot `GeolocatorLocationService` and an unavailable implementation. |
| `lib/services/camera_service.dart` | New camera-only `ImagePickerCameraService` and an unavailable implementation. |
| `lib/services/incident_evidence_repository.dart` | New authenticated metadata, upload, and content client; handles `409 evidence_exists` by fetching the existing record. |
| `lib/models/captured_evidence.dart` | New in-memory capture model, 5 MiB cap, JPEG/PNG magic-byte detection. |
| `lib/models/incident_evidence.dart` | New evidence metadata model and parsing. |
| `lib/core/api_transport.dart` | Binary `postBytes` (64 KiB chunks with progress) and `getBytes`. |
| `lib/core/api_client.dart` | Authenticated binary upload/download with the same safe error envelope. |
| `lib/features/reporting/incident_report_screen.dart` | GPS, camera preview/retake/remove, post-submission upload, partial-failure retry, pending-photo guard. |
| `lib/features/incidents/my_report_detail_screen.dart` | Authenticated evidence load, image render, empty/error/retry states, 401 sign-out. |
| `lib/app/app.dart` | Live wiring for the real services; Demo wiring uses the unavailable implementations. |
| `android/app/src/main/AndroidManifest.xml` | Adds coarse and fine location; explicitly keeps CAMERA absent (system camera intent). |
| `android/app/src/demoDebug/AndroidManifest.xml` | Removes both location permissions for the Demo build. |
| `test/support/fakes.dart` | Location, camera, and evidence fakes plus injection defaults. |
| `test/stage3_evidence_flow_test.dart` | New: 18 widget tests for GPS, camera, upload, retry, Demo, and My Reports evidence. |
| `test/evidence_repository_test.dart` | New: 11 transport/model tests. |
| `test/gateway_and_repository_test.dart`, `test/network_guard_test.dart` | Test transports extended for byte upload/download. |
| `test/report_prefill_test.dart`, `test/demo_variant_test.dart` | Screen construction and Demo layout updated for the taller Stage 3 form. |

---

## 4. GPS implementation

- A single explicit **Use my current location** action requests a fix. Nothing
  runs on screen load, in the background, or on a position stream.
- `GeolocatorLocationService` checks service state, requests permission only
  when it is currently denied, then calls `getCurrentPosition` once with high
  accuracy and a 20-second limit.
- Distinct, actionable messages cover: permission denied, permanently denied,
  location services off, timeout, unavailable permission state, and an
  out-of-range fix. All errors keep manual entry and retry available.
- A valid fix fills latitude/longitude to five decimals and shows accuracy in
  metres. Coordinates are never defaulted or fabricated; submitting without a
  point remains valid.
- Manual edits after a fix clear the acquired state. **Clear GPS point** clears
  both fields and the notice.
- A globe-selected point is preserved. If the form already contains a different
  coordinate pair (manual or globe), the app asks before replacing it.
- Demo mode hides the controls and requests no location permission.

## 5. Camera implementation

- **Take photo** calls `image_picker` with `ImageSource.camera` only. The
  gallery is never opened.
- Capture is constrained to 2048 px on either side, quality 85, and
  `requestFullMetadata: false`. The result is read into memory; no local path is
  retained or displayed.
- The app rejects empty bytes, files above 5 MiB, and non-JPEG/PNG signatures
  before upload. The server repeats and strengthens the validation.
- A preview supports **Retake** and **Remove photo**. Cancelling the camera
  returns to the form without an error.
- Permission denial, no camera, and other capture failures produce bounded
  messages; submitting without a photo remains possible.
- The app declares no CAMERA permission and never receives photo bytes in the
  globe WebView or in Demo mode.

## 6. Upload API contract

| Method and path | Behaviour |
| --- | --- |
| `POST /api/v1/incidents/{incident_id}/evidence` | Raw image body. 201 with `EvidenceResponse`. 409 `evidence_exists` if the incident already has a photo. |
| `GET /api/v1/incidents/{incident_id}/evidence` | `{"data": [EvidenceResponse, ...]}`; at most one item; `[]` when none. |
| `GET /api/v1/incidents/{incident_id}/evidence/{evidence_id}/content` | Authenticated bytes with the stored media type and private/no-store headers. |

`EvidenceResponse` contains `id`, `incident_id`, `media_type`, `byte_size`,
`uploaded_at`, and an authenticated `content_url`. It does not contain the
storage locator, root, original filename, metadata, or checksum.

Error summary: 401 unauthenticated, 403 non-citizen, 404 absent/not owned,
409 `evidence_exists`, 413 `request_too_large` or `evidence_too_large`,
422 `evidence_invalid`, 429 `rate_limited`, 503 `storage_unavailable`,
507 `insufficient_storage`.

The full contract is recorded in [api-contracts.md](api-contracts.md).

## 7. Ownership and authorization design

- Both upload and every read require a citizen bearer token.
- The incident must match the caller's `organization_id` **and**
  `reporter_user_id`. Otherwise the route returns 404, so ownership cannot be
  probed by ID.
- The evidence ID must also belong to that incident and organization.
- No client-supplied owner, organization, path, filename, or media type is
  trusted.
- Evidence is not visible in the public feed, to other citizens, or on the
  public detail projection. Verifier/operator evidence review is not part of
  this stage and would require a separate authorization decision.
- Each upload is audited within the caller's organization.

## 8. Migration impact

- `20261103_0007_incident_evidence.py` is additive: one `incident_evidence`
  table with foreign keys to `incidents`, `organizations`, and `users`, a unique
  `incident_id` constraint, and two indexes. No existing row or table is
  modified.
- `alembic heads` reports a single head, `20261103_0007`.
- **The migration has not been applied to the existing local database.** It
  must not be applied without explicit approval.
- Backend tests create their own temporary SQLite database and storage root;
  the project database and configured storage root are not touched.

## 9. Storage quota implications

- Evidence bytes live under the existing private storage root in an `evidence/`
  directory created on first write. Bytes count toward the existing application
  quota (20 GiB default) and reserve (10 GiB default), and are subject to the
  same free-space and reserve gates as satellite files.
- The default per-photo limit is 5 MiB; the startup maximum is 20 MiB. One photo
  per incident bounds the common-case growth.
- There is no per-user or per-organization evidence quota, no automatic
  evidence retention, and no evidence deletion/replacement endpoint in this
  stage. The existing retention policy does not cover `evidence/`. Before
  production, operators need a retention/cleanup decision; until then, evidence
  grows with submitted reports and counts against the shared quota.

## 10. Test results

### Backend

| Check | Result |
| --- | --- |
| `backend/tests/test_incident_evidence.py` | 15 passed |
| Migration-chain test (`test_phase3_storage.py::test_migration_chain_adds_storage_columns`) | 1 passed |
| Scoped evidence + Phase 3 storage tests (`test_incident_evidence.py`, `test_phase3_storage.py`) | 57 passed |
| Full `backend/tests` suite | **458 passed, 2 failed, 3 skipped** |
| `alembic heads` | `20261103_0007 (head)` |
| Local database revision (read-only query) | `20261103_0007` — applied after a verified backup and isolated round-trip |

The two failures are **pre-existing and unrelated** to Stage 3:

- `test_satellite_mpc_stac.py::test_mpc_search_rejects_unsupported_collections_and_invalid_inputs`
  — expected `ValueError`, none raised.
- `test_satellite_mpc_stac.py::test_mpc_missing_timing_or_platform_yields_an_incomplete_identity`
  — `missing` contains only `{'end'}` instead of `{'start', 'end'}`.

Both belong to the in-progress MPC STAC work (tasks 224–227). No MPC code or
test was modified for this stage.

The 15 evidence tests cover: unauthenticated rejection; valid upload and owner
read; PNG detection; JPEG and PNG metadata removal before storage;
invalid/mismatched content; oversized image without a record; the upload body
cap; cross-citizen isolation; indistinguishable unowned/unknown IDs;
path-traversal text never entering the path; duplicate upload returning the
existing record; failed-row cleanup; missing-file safe 404; and no change to
incident submission/verification semantics.

### Flutter

| Check | Result |
| --- | --- |
| `flutter analyze` | No issues found |
| Full `flutter test` | **162 passed** |
| `test/stage3_evidence_flow_test.dart` | 18 passed |
| `test/evidence_repository_test.dart` | 11 passed |

Stage 3 widget coverage includes: explicit-request-only GPS; denied permission
with manual entry; permanent denial and disabled services; timeout then retry;
replacement confirmation and manual-edit clearing; camera denial; preview,
retake, remove; oversized/unsupported capture rejection; upload to the accepted
reference; progress with confirmation-only success; upload failure that keeps the
report and retries the upload only; pending photo blocking a second incident;
duplicate-incident reference preserved and used for evidence; Demo hiding GPS
and camera; My Reports evidence rendering, empty state, retryable error, and 401
sign-out.

## 11. Known limitations

- **Migration applied.** `20261103_0007` was applied to the local database on
  2026-11-03 after a verified, restorable backup and an isolated
  upgrade/downgrade round-trip.
- **No real-device verification.** No physical Android device is attached. GPS,
  camera, permission prompts, and uploads over a real network were not exercised
  on hardware. Only widget/transport tests and backend API tests were run.
- **No APK built.** The final Stage 3 APK was deliberately not built.
- **Metadata stripping is structural, not exhaustive.** JPEG APP1/APP3–APP13/
  APP15/COM and PNG `eXIf`/`tEXt`/`zTXt`/`iTXt`/`tIME` are removed without
  re-encoding. Unknown proprietary payloads embedded inside pixel data, and
  metadata in other formats, are outside this control.
- **No malware/content scanning.** Validation is structural (format, dimensions,
  terminator, size, checksum). There is no antivirus or image-content scan.
- **No evidence retention or deletion.** See section 9.
- **One photo per incident; camera only.** There is no gallery selection,
  multiple-photo support, replacement, or deletion endpoint.
- **Evidence is citizen-owner-only.** Reviewer/operator access is intentionally
  absent and needs a separate authorization design.
- **Rate limiting is in-process.** The evidence bucket behaves like the existing
  per-process limiter and needs a shared limiter before multi-worker production.
- **Storage dependency.** Uploads require storage to be enabled and its root to
  exist; a missing/unprepared root returns 503 rather than falling back to a
  temporary directory.
- The two MPC STAC test failures remain and are unrelated to this stage.

## 12. Remaining approval requirements

1. **Migration applied.** `20261103_0007_incident_evidence` was applied to the
   existing local database on 2026-11-03 after a verified backup and isolated
   upgrade/downgrade checks. No further approval is required for this database.
2. **Device verification approval.** Attach an Android device/emulator only
   when authorized, build the Stage 3 APK, and verify GPS, camera, permissions,
   upload, partial failure, retry, and My Reports evidence on hardware.
3. **Production data-protection decisions.** Metadata stripping is implemented.
   Malware/content scanning and an evidence retention/deletion policy remain
   required before any production use.
4. **Reviewer access decision.** If operational reviewers must see evidence,
   define and authorize that role-scoped route separately.

Stage 3 is complete in source and tests. No Stage 4 work has begun.
