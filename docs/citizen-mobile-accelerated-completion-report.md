# Citizen Mobile App — Accelerated Completion Report

Date: 2026-11-03
Scope: `apps/citizen-mobile`, the evidence endpoints it depends on, and verification of the bundled globe module
Build under test: Flutter 3.35.7 / Dart 3.9.2, app version 0.1.0+1

This report records only what was inspected, changed, run, or observed. Physical-device
acceptance testing was **not** performed because no Android device or emulator was attached.

---

## 1. Summary

| Area | State |
| --- | --- |
| Stage 3 migration `20261103_0007` | Applied to the local database after a verified backup and isolated round-trip; revision and integrity re-checked |
| Evidence privacy/ownership/retry gaps | Closed; malware scanning and retention remain documented limitations |
| Globe interactions | Verified in source and widget tests; bundled assets byte-identical to the globe build |
| Quality pass | All named screens audited; two verified defects fixed and covered by a regression test |
| Final APK | Live debug testing APK produced and verified; release signing is still absent |
| Tests | Flutter 164 passed; backend 460 passed / 3 skipped / 2 pre-existing unrelated failures; main web 246 passed |
| Device acceptance | Not performed — no device/emulator attached |
| Backend runtime | Running process predates the Stage 3 routes; it must be restarted before device acceptance |

---

## 2. Task 1 — Stage 3 closure and database migration

### 2.1 Pre-migration checks

| Check | Result |
| --- | --- |
| Database path | `E:\project\RESQNET-AI\resqnet-local.db` |
| Revision before | `20261101_0006` |
| Backup | `F:\RESQNET-DATA\backups\resqnet-local-20261102T222115Z-rev-20261101_0006-pre-0007.db` |
| Backup size | 1,945,600 bytes |
| Backup SHA-256 | `c74bac4eed577360d19be839b960ffa23edc66915f4efac80be3dff8cb376e82` |
| Backup revision / integrity | `20261101_0006` / `ok` |
| Backup lacks `incident_evidence` | Confirmed (table count 0) |
| Backup content | 4 incidents, 3 users |
| Isolated upgrade + downgrade | Round-tripped on a copy before the live apply; no schema divergence or data loss |
| Evidence storage root | `F:\RESQNET-DATA`, private, no static serving |
| Storage quota | 20 GiB application quota / 10 GiB reserve; `evidence/` counted lazily |
| F: headroom at verification | 40 GiB volume, ~89 MB used (1%), `RESQNET-DATA` 3.9 MB |
| Per-photo limit | 5 MiB default (`RESQNET_EVIDENCE_MAX_BYTES`), 20 MiB startup maximum |
| Upload rate limit | 12 requests / 60 s (`incident_evidence` bucket) |

Earlier backups were preserved, including
`resqnet-local-20261102T213217Z-rev-20261101_0006.db` and
`resqnet-local-20261101T135124Z-rev-20261027_0001.db`.

### 2.2 Migration applied

The user explicitly approved applying migration `20261103_0007` with the absolute database
URL. After applying:

| Check | Result |
| --- | --- |
| Live revision | `20261103_0007` |
| `PRAGMA integrity_check` | `ok` |
| `incident_evidence` columns | `id`, `incident_id`, `organization_id`, `uploaded_by_user_id`, `media_type`, `byte_size`, `sha256`, `storage_locator`, `created_at` |
| Evidence rows | 0 (no synthetic or fabricated evidence) |
| Existing data | Not reset, rewritten, or deleted |
| Backup retained | Yes, at the path above; not deleted |

### 2.3 Remaining Stage 3 items closed

- **Image validation and limits** — format detected from bytes (JPEG SOI/EOI/SOF, PNG
  signature/IHDR/IEND); declared `Content-Type` must match; 5 MiB default cap; dedicated
  413/422 mapping; upload body has its own cap separate from JSON routes.
- **EXIF privacy and metadata stripping** — JPEG removes APP1/APP3–APP13/APP15 and COM
  segments; PNG removes `eXIf`, `tEXt`, `zTXt`, `iTXt`, `tIME`; stripping happens before
  the atomic write, and integrity is verified on read.
- **Owner-scoped authenticated access** — access requires the citizen role plus ownership
  (organization + reporter); unowned and unknown IDs both return 404; no public evidence
  route; responses omit storage locator, root, filename, metadata, and checksum.
- **Upload-only retry** — a failed photo upload keeps the accepted report and retries only
  the upload; a duplicate submission (409) reuses the existing incident reference; a queued
  photo blocks submission of a second incident until resolved.
- **GPS/camera permissions** — location and camera are requested only on explicit capture;
  denied, permanently denied, disabled-service, and timeout states each have a manual path
  or clear message; Demo hides location and camera capture.
- **Profile copy** — removed the stale statement that location/camera/photo upload were out
  of scope; the privacy bullet now describes the implemented Stage 3 behavior.

### 2.4 Documented limitations (not claimed as implemented)

- No malware or anti-virus scanning of uploaded images. Structural validation and metadata
  stripping are not a malware control.
- No evidence retention or deletion policy; evidence bytes grow with reports and count
  against the shared application quota.
- No per-user or per-organization evidence quota.
- Uploads are one photo per incident; replacement is not supported.

---

## 3. Task 2 — Globe verification and completion

The Flutter app owns navigation, authentication, API access, and the native detail screens.
The WebView renders the globe only.

Verified in source and widget tests:

- Globe loads from bundled local assets (`apps/citizen-mobile/assets/globe`), never from a
  remote URL, with a 25 s readiness timeout, failure state, and retry.
- Public official events and operational incidents are distinct: separate data channels,
  marker identity/status derived from the public snapshot, and no merge of the two.
- Selecting an official event opens the native event detail; selecting an operational
  incident opens the supported native public status detail.
- "Use this location" closes the sheet and opens the Report tab with validated prefill.
- Loading, empty, network-error, and retry states are present, plus a status strip showing
  readiness and data freshness.
- Bridge messages are strictly validated; credential-shaped keys are rejected in both
  directions; only public snapshot data crosses into JavaScript. No bearer token, private
  contact, or precise private location is sent to the WebView.
- Demo mode shows an explicit unavailable state instead of a globe.
- No disaster, hospital, shelter, route, or rescue-team data was invented.

Verification evidence: existing globe widget/protocol tests, `flutter analyze` clean,
`npm run build:globe` success, and byte comparison of all four vendored files against
`apps/main-web/dist-globe` (`cmp` MATCH for `index-*.js`, `index-*.css`,
`maplibre-gl-worker-*.mjs`, `index.html`).

The Main Website globe was not modified.

**Runtime caveat:** the globe was not re-exercised inside an Android WebView on this build
because no device or emulator was attached. Prior emulator evidence exists for earlier
builds; it is not evidence for this APK.

---

## 4. Task 3 — Quality pass

Screens reviewed: Home, Globe, Events, Event detail, Report, My Reports, My Report detail,
Incident status, Nearby incidents, Profile, Login.

Checked: navigation/back behavior, loading/empty/error/retry, auth expiry, form validation,
submission, evidence upload, pagination/details, GPS/camera permissions, UI consistency, and
small-screen overflow.

Two verified defects were fixed:

1. **Dead "Take photo" after a successful submission** (`incident_report_screen.dart`).
   The button silently did nothing because of a stale `_reference != null` guard. It now
   works for the next report, hides retake/remove while busy or after a failed upload, and
   states that a photo captured after submission is held in memory and uploaded only with
   the next report.
2. **Stale Profile privacy claim** (`profile_screen.dart`) — replaced with accurate
   location/camera/evidence statements.

A regression widget test was added to `test/stage3_evidence_flow_test.dart` covering
post-submission capture, the explanatory copy, and removal.

No new SOS, push notification, offline queue, background tracking, or out-of-scope feature
was added.

---

## 5. Task 4 — Verification results

### 5.1 Flutter

| Check | Result |
| --- | --- |
| `flutter analyze` | No issues found |
| `flutter test` | **164 passed** |

### 5.2 Backend

Command (from the repository root):

```bash
PYTHONPATH=backend .venv/Scripts/python.exe -m pytest backend/tests -q
```

Result: **460 passed, 3 skipped, 2 failed in 114.85 s** (465 collected).

Both failures are pre-existing, offline, deterministic MPC STAC unit tests. They are
unrelated to this sprint and were neither skipped nor deleted:

1. `test_satellite_mpc_stac.py::test_mpc_search_rejects_unsupported_collections_and_invalid_inputs`
   - The test expects `ValueError` for a 2024-01-01 → 2024-03-31 window (90 days).
   - The adapter allows up to the documented **120-day** window
     (`backend/app/satellite/planetary_computer.py:52`, `:319-320`), consistent with
     `backend/app/satellite/schemas.py:207`, `backend/app/satellite/asf.py:250`, and
     `docs/api-contracts.md:557`.
   - Conclusion: stale test assertion against the current documented contract.
2. `test_satellite_mpc_stac.py::test_mpc_missing_timing_or_platform_yields_an_incomplete_identity`
   - The test expects both `start` and `end` in `identity.missing` when only a STAC midpoint
     exists.
   - `identity_from_product` falls back to `acquisition_start or acquired_at`
     (`backend/app/satellite/identity.py:234`), so the midpoint is reported as `start`.
   - Conclusion: test/implementation mismatch inside the in-progress MPC work.

Neither failure touches citizen mobile, evidence, the database, or any changed file. They
belong to tasks 224–227, which are outside this sprint's authorization.

### 5.3 Main web and globe module

| Check | Result |
| --- | --- |
| `npm test` (main web) | **246 passed, 0 failed** |
| `npm run build` | Success; only the pre-existing chunk-size warning |
| `npm run build:globe` | Success |
| Vendored globe parity | `cmp` MATCH for all four files |

The main web build was rebuilt but not deployed, and the rescue dashboard was not started
(not authorized by this task).

### 5.4 Android manifest and permission audit

| Build | Manifest permissions |
| --- | --- |
| `main` | `INTERNET`, `ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION` |
| `debug` | Adds `INTERNET`; `usesCleartextTraffic="true"` for local HTTP only |
| `live` | `INTERNET` |
| `demoDebug` | Removes `INTERNET` and both location permissions; cleartext disabled |

No `CAMERA`, `RECORD_AUDIO`, SMS, notification, background-location, or storage permission
is declared. Camera capture uses the system camera intent. The merged APK contains only
`INTERNET`, `ACCESS_COARSE_LOCATION`, `ACCESS_FINE_LOCATION`, plus the AndroidX-generated
signature-level `DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`.

### 5.5 Backend runtime state

The dev backend on `127.0.0.1:8000` was started at 2026-11-02 22:45, before the Stage 3
routes existed. Its OpenAPI document contains neither `/api/v1/incidents/mine` nor the
evidence routes; requests return 404 and `GET /api/v1/incidents/mine` is interpreted as an
invalid incident ID (422). `/api/v1/health` returns 200.

Consequence: **restart the backend before device acceptance testing**. The user's approval
note anticipated this ("it may need a restart to use evidence routes"). The shared process
was intentionally left running and was not restarted by this sprint.

---

## 6. Task 5 — Final APK

### 6.1 Artifact

| Field | Value |
| --- | --- |
| Path | `artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk` |
| Size | 178,665,440 bytes (about 170.4 MiB) |
| SHA-256 | `f1c52e9929b5822e482a76ae10bd0c1ef84afab662c61794cbb6d14323580122` |
| Package / application ID | `com.resqnet.citizen` |
| Version | `0.1.0` (versionCode 1) |
| minSdk / targetSdk / compileSdk | 24 / 36 / 36 |
| ABIs | `arm64-v8a`, `armeabi-v7a`, `x86_64` |
| Signer | Android Debug certificate, SHA-256 `16ca42334286e9af06307b050d0ed44f9b980785029a353904b36dc5f7736e50` |
| Baked API URL | `http://127.0.0.1:8000/api/v1` |
| Build command | `flutter build apk --debug --flavor live --dart-define=RESQNET_API_BASE_URL=http://127.0.0.1:8000/api/v1` |

This is a **debug testing APK**, not a production release. The file name and signer make
that explicit.

### 6.2 Packaging decisions

- One package identity: `com.resqnet.citizen`. Live is the default behavior.
- Demo remains opt-in at build time via `--dart-define=RESQNET_APP_MODE=demo` (plus the
  `demoDebug` flavor, which removes network and location). It is visibly labelled in-app.
  The existing `artifacts/mobile/RESQNET-Citizen-Demo-0.1.0-debug.apk` was preserved and
  not overwritten.
- Previous Live artifact `artifacts/mobile/RESQNET-Citizen-Live-P4-8104-debug.apk` was
  preserved unchanged.

### 6.3 Why no release APK

`apps/citizen-mobile/android/app/build.gradle.kts:50-56` still uses the Flutter template's
release block, which signs release builds with the **debug** key. Producing a file called
"release" from that configuration would be misleading, and no signing credentials may be
invented. The debug testing APK is therefore the correct deliverable for this sprint.

Exact requirements to produce a proper release APK later:

1. Create a private keystore outside the repository, for example:
   `keytool -genkeypair -v -keystore resqnet-release.jks -keyalg RSA -keysize 4096 -validity 10000 -alias resqnet`
2. Create `apps/citizen-mobile/android/key.properties` (never commit) with
   `storePassword`, `keyPassword`, `keyAlias`, and `storeFile`.
3. In `build.gradle.kts`, load `key.properties`, create a `release` signing config, set
   `buildTypes.release.signingConfig` to it, and remove the debug-key fallback.
4. Add both the keystore and `key.properties` to `.gitignore`.
5. Build with an HTTPS API URL:
   `flutter build apk --release --flavor live --dart-define=RESQNET_API_BASE_URL=https://<host>/api/v1`
   Release builds refuse to start without an explicit URL.

No keystore, password, or secret was generated or committed by this sprint.

### 6.4 Accepted network configuration

The APK is compiled against loopback. For a USB device:

```bash
adb reverse tcp:8000 tcp:8000
adb install -r artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk
```

For Wi-Fi or any device without reverse forwarding, rebuild with the development machine's
LAN address. `10.0.2.2` is only valid inside the Android emulator.

---

## 7. Security review

- **Authentication** — bearer HMAC tokens; 401 clears the local session; tokens are never
  logged or included in surfaced errors.
- **Evidence** — private storage with server-generated UUID paths; structural validation;
  metadata stripping; owner (organization + reporter) scope; indistinguishable 404 for
  unowned/unknown IDs; size + SHA-256 re-verified on read; audit event
  `incident.evidence_uploaded`; no locator, filename, checksum, or storage root in responses.
- **Public projections** — incident status omits private fields; the globe receives only a
  public snapshot and rejects credential-shaped keys; no bearer or private contact reaches
  JavaScript.
- **Globe** — bundled local assets only; no remote code loading; WebView is renderer-only.
- **Demo** — `NetworkGuard` blocks every request at the transport boundary; simulated
  gateway and in-memory session store; the optional demo flavor removes `INTERNET` and
  location at manifest merge time.
- **Secrets** — `.env` was not read or printed; no credential, token, or signing material
  was added to the repository.
- **Residual risks** — debug signing and cleartext HTTP are acceptable only for testing;
  images are not malware-scanned; evidence has no retention policy or per-user quota; the
  backend is running over local HTTP.

---

## 8. Remaining blockers and limitations

1. **Backend restart required** for `/api/v1/incidents/mine` and the evidence routes to
   exist in the running process.
2. **No release signing**, so only a debug testing APK can be produced today.
3. **No physical-device or emulator acceptance run** for this APK; `adb devices` was empty.
4. **Two pre-existing MPC STAC test failures** remain in out-of-scope satellite work
   (tasks 224–227); they were investigated, not hidden or deleted.
5. **Evidence malware scanning and retention** are not implemented; this is documented, not
   claimed.
6. **Debug-only cleartext and loopback URL** mean the APK cannot talk to a remote HTTPS
   deployment as built.

---

## 9. Exact remaining user actions

1. Restart the backend so the new routes load (stop the current process first):

   ```bash
   cd E:\project\RESQNET-AI
   .venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```

   Confirm `GET /api/v1/health` returns 200 and `GET /api/v1/incidents/mine` returns 401
   without a token.

2. Connect a device or start an emulator. For USB use `adb reverse tcp:8000 tcp:8000`;
   otherwise rebuild with the LAN address shown in section 6.4.

3. Install `artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk` and
   run acceptance checks:
   - login, session restore, sign-out, expired-session handling;
   - Home and Events loading/empty/error/retry and pagination;
   - globe ready, marker selection, event and incident detail, location → Report prefill;
   - report validation, duplicate handling, GPS permission paths, camera capture;
   - evidence upload progress, success, upload-only retry, and My Reports evidence display;
   - Profile privacy text and small-screen layout.

4. Before production, supply release signing per section 6.3, rebuild with an HTTPS URL, and
   configure the backend for the target environment.

5. Decide and document the evidence retention, deletion, and malware-scanning policy before
   handling real citizen evidence at scale.

6. Resolve the two MPC STAC failures only in a separately authorized satellite task.

---

## 10. Change inventory for this sprint

| File | Change |
| --- | --- |
| `apps/citizen-mobile/lib/features/profile/profile_screen.dart` | Corrected location/camera/evidence privacy statements |
| `apps/citizen-mobile/lib/features/reporting/incident_report_screen.dart` | Post-submission capture works for the next report; busy/failed states hide edit controls; accurate copy |
| `apps/citizen-mobile/test/stage3_evidence_flow_test.dart` | Regression test for post-submission photo capture |
| `artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk` | New final Live debug testing APK |
| `docs/citizen-mobile-accelerated-completion-report.md` | This report |

The Stage 3 backend evidence implementation and migration described in
`docs/phase-m2-unified-citizen-stage-3-report.md` were completed earlier in this sprint.
Existing APKs, databases, backups, and unrelated project files were preserved. The
repository has no initial commit, so no git commit was created; all work remains in the
working tree.

---

## 11. Reproduction commands

```bash
# Flutter
cd apps/citizen-mobile
C:/Users/ombha/develop/flutter-3.35.7/bin/flutter.bat analyze
C:/Users/ombha/develop/flutter-3.35.7/bin/flutter.bat test

# Backend (from repository root)
PYTHONPATH=backend .venv/Scripts/python.exe -m pytest backend/tests -q

# Main web
cd apps/main-web
npm test
npm run build
npm run build:globe

# APK verification
"C:/Users/ombha/AppData/Local/Android/Sdk/build-tools/35.0.0/aapt2.exe" dump badging \
  artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk
"C:/Users/ombha/AppData/Local/Android/Sdk/build-tools/35.0.0/apksigner.bat" verify --print-certs \
  artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk
sha256sum artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk
```
