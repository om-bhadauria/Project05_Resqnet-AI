# Phase M1 — Citizen Flutter App Audit & UI Readiness Assessment

- **Date:** 2026-11-02
- **Scope:** `apps/citizen-mobile` (Flutter/Android), citizen-facing parts of `backend/`, and the existing evidence in `docs/`
- **Mode:** Audit only. No source, configuration, contract, database, credential, or artifact was modified. No APK was built. No device action, location request, photo capture, upload, SOS message, or notification was performed.
- **Baseline references:** `docs/architecture.md`, `docs/security.md`, `docs/api-contracts.md`, `docs/citizen-mobile-delivery-2026-10-30.md`, `docs/citizen-mobile-installation.md`, `docs/runtime-test-citizen-mobile.md`, `docs/integrated-rehearsal-2026-10-30.md`

## Finding labels used in this report

| Label | Meaning |
| --- | --- |
| **VERIFIED** | Source exists, is exercised by an executed check (static analysis, unit/widget test, or prior recorded device/API run against this code), and behaves as described. |
| **PARTIAL** | Some implementation exists and works, but material behavior, persistence, error handling, or a required sub-feature is absent. |
| **MISSING** | No implementation on the relevant side, or only documentation/placeholder text. |
| **REQUIRES DEVICE** | Cannot be settled without a running emulator/phone; source alone is insufficient. |
| **REQUIRES OPERATOR ACTION** | Cannot be settled by code or device alone; needs a human operator, deployment decision, or credential-holding owner. |

**Important distinction.** Everything marked VERIFIED in this report is verified at one of three levels: static analysis, automated test, or a **prior recorded run on 2026-10-28/2026-10-30**. During Phase M1 **no Android device or emulator was attached** (`adb devices` returned an empty list; `flutter doctor -v` reported no connected Android device). Therefore no **fresh** on-device launch, visual, permission-dialog, or network-path observation was made today. Device-dependent claims are explicitly labelled REQUIRES DEVICE.

---

## 1. Executive summary

The citizen application is **not a multi-screen consumer app**. It is a **single-screen reporting prototype** with inline authentication. The complete Flutter source is 14 files in `lib/` plus 3 test files; it has one route (`MaterialApp.home`), one screen (`IncidentReportScreen`), two functional incident categories, and one backend write path (`POST /api/v1/incidents`).

What genuinely exists and is exercised:

- Live/Demo flavor split with separate application IDs.
- Email/password sign-in against `POST /api/v1/auth/login` for the Live variant.
- Category + description + optional text location + optional manual latitude/longitude.
- Client-side validation mirrored by server validation.
- Incident submission to FastAPI with bearer token; one-shot success reference or human-readable error.
- Demo variant that never opens an HTTP connection and labels every submission `SIMULATION — NOT SENT`.

What does **not** exist in Flutter at all:

- Home/dashboard, disaster alerts, nearby-incident list, navigation shell, profile.
- GPS permission, location plugin, map, or coordinate acquisition.
- Camera, gallery, photo compression, evidence attachment, or upload.
- Push/local notifications, permission flow, status updates.
- SOS, emergency contacts, location sharing, alert confirmation.
- Registration, forgot-password, token refresh, token persistence, own-report history.

What the **backend already offers but the app does not consume**: public incident list/detail (with reduced coordinate precision), public event feed/detail, and verification status in the public projection. These are read surfaces that a Phase M2 shell can use without new contracts.

**Overall implementation estimate: approximately 30%** of a usable citizen emergency-reporting product, using the weighted capability model in §18. This is a source-completeness estimate, not a device-verification rate.

**Verdict:** the app is a credible, honest, well-labelled **prototype slice**, not a usable citizen product and not a releasable build. It can be built and launched as a debug APK based on prior evidence and today's clean analysis/tests, but it cannot be safely released (debug signing, no release networking validation, no product breadth).

---

## 2. Existing architecture

### 2.1 Shape

| Layer | Actual implementation | Evidence |
| --- | --- | --- |
| Entry points | `main.dart` → `runLiveApp()`; `main_live.dart` and `main_demo.dart` are one-line flavor entrypoints | `lib/main.dart:11-21` |
| UI framework | Flutter 3.35.7 / Dart 3.9.2, Material 3 components, custom dark `ThemeData` | `lib/app.dart:15-35`; `flutter --version` |
| Navigation | None. `MaterialApp.home` only; no `routes`, `onGenerateRoute`, Navigator calls, or router package | `lib/app.dart:34`; no router dependency in `pubspec.yaml:9-16` |
| State management | `StatefulWidget` + `setState`; no Provider/Riverpod/Bloc/GetX | `lib/report_screen.dart:19-565` |
| Screens | One: `IncidentReportScreen` | `lib/report_screen.dart:5` |
| Gateway abstraction | `ReportGateway` interface with `mode`, `requiresAuthentication`, `login`, `submit` | `lib/report_gateway.dart:64-75` |
| Live transport | `HttpReportGateway` over `ApiTransport` | `lib/http_report_gateway.dart:24-170` |
| Demo transport | `SimulatedReportGateway`, incrementing `DEMO-000N` | `lib/simulated_report_gateway.dart` |
| HTTP layer | `HttpClientTransport.postJson` with 10 s connection timeout and one-shot `HttpClient` | `lib/api_transport.dart` |
| Configuration | Compile-time `String.fromEnvironment("RESQNET_API_BASE_URL")`; Android emulator fallback `http://10.0.2.2:8000/api/v1`; else `http://127.0.0.1:8000/api/v1` | `lib/app_config.dart:5-26` |
| Assets | Only Material icons; **no `assets/` directory and no assets block** | `pubspec.yaml:19`; directory check |
| Platforms | Android only. No `ios/`, `web/`, `macos/`, `linux/`, `windows/` project directories | `.metadata`; directory check |
| Android flavors | `live` (`com.resqnet.citizen`) and `demo` (`com.resqnet.citizen.demo`) | `android/app/build.gradle.kts:38-46` |
| Persistence | None. Token, email, expiry held in widget state only | `lib/report_screen.dart:27-33` |

### 2.2 Dependency reality

`pubspec.yaml` declares **only** the Flutter SDK plus `flutter_lints` (dev). There is no `geolocator`, `google_maps_flutter`, `camera`, `image_picker`, `flutter_image_compress`, `firebase_messaging`, `flutter_local_notifications`, `flutter_secure_storage`, `shared_preferences`, `dio`, or `go_router`. This is direct evidence that GPS, camera, push, secure storage, routing, and persistence are not merely unwired — their libraries are absent.

### 2.3 Backend shape relevant to citizens

FastAPI modular monolith. Citizen-relevant routes: `POST /api/v1/auth/login`, `POST /api/v1/incidents`, public `GET /api/v1/incidents`, `GET /api/v1/incidents/{id}`, public `GET /api/v1/events`, `GET /api/v1/events/{id}`. Operator/verifier routes exist for review queue, timeline, verification transitions, audit, and rescue tasks. No media/upload, notification, or SOS route exists anywhere in `backend/app`.

---

## 3. Screen-by-screen inventory

The requested screen groups do not exist as screens. The table therefore inventories every requested **feature** and records where it actually lives.

| # | Screen/feature | Actual location | Status | Evidence |
| --- | --- | --- | --- | --- |
| 1 | Splash screen | Android launch theme only, plain white background | **MISSING** (branded splash); platform splash **VERIFIED** | `res/drawable/launch_background.xml:4`; `res/values/styles.xml` |
| 2 | Login | Inline card on the only screen, Live variant | **VERIFIED** | `report_screen.dart:187-241, 300-382`; `widget_test.dart` |
| 3 | Registration | — | **MISSING** | No route in `backend/app/api/routes/auth.py:14`; no UI |
| 4 | Forgot password | — | **MISSING** | No route; no UI |
| 5 | Session handling | In-memory token/email/expiry; no splash/bootstrap; no persistence | **PARTIAL** | `report_screen.dart:27-33, 187-241` |
| 6 | Logout | Clears in-memory state only | **PARTIAL** | `report_screen.dart:173-185` |
| 7 | Citizen home/dashboard | — | **MISSING** | No home widget or route |
| 8 | Disaster alerts (official events) | — | **MISSING** | `GET /events` exists; app has no client call |
| 9 | Nearby incidents | — | **MISSING** | `GET /incidents` exists; app has no client call |
| 10 | Emergency action entry point | — | **MISSING** | No button/flow |
| 11 | Navigation / profile | — | **MISSING** | No nav shell; no profile |
| 12 | Incident category | Dropdown, two categories | **VERIFIED** | `report_screen.dart:383-406`; `report_gateway.dart:1-9` |
| 13 | Description | Multiline field, 10–1000 chars | **VERIFIED** | `report_screen.dart:408-426`; server `schemas.py:66` |
| 14 | GPS capture | — | **MISSING** | No permission, plugin, or API call |
| 15 | Manual location | Free-text field + numeric lat/lon fields | **PARTIAL** | `report_screen.dart:428-514` |
| 16 | Photo capture | — | **MISSING** | No camera plugin or control |
| 17 | Evidence attachment | — | **MISSING** | No UI, no endpoint, no model |
| 18 | Validation (client) | Form + range/finite checks | **VERIFIED** | `report_screen.dart:51-118`; tests |
| 19 | Backend submission | POST `/incidents` with bearer | **VERIFIED** (prior device/API run; today: source + tests) | `http_report_gateway.dart:67-119`; `docs/runtime-test-citizen-mobile.md` |
| 20 | Submission status | One-shot reference text; no tracking screen | **PARTIAL** | `report_screen.dart:121-165, 530-556` |
| 21 | SOS | — | **MISSING** | No UI, no endpoint, no SMS provider |
| 22 | Emergency contacts | — | **MISSING** | No model/UI |
| 23 | Location sharing | — | **MISSING** | No UI/endpoint |
| 24 | Alert confirmation | — | **MISSING** | No alerting path exists |
| 25 | Emergency failure handling | Submission errors only; no emergency flow | **MISSING** (for emergency path) | `http_report_gateway.dart:140-165` covers reports only |
| 26 | Notification: disaster alerts | — | **MISSING** | No push/local notification code |
| 27 | Notification: status updates | — | **MISSING** | No polling or push |
| 28 | Notification permission flow | — | **MISSING** | No POST_NOTIFICATIONS in manifests |
| 29 | Push token registration | — | **MISSING** | No FCM/APNs dependency or endpoint |

**Count: 29 features — 5 VERIFIED, 4 PARTIAL, 20 MISSING, 0 UI-ONLY.** There are no dead or decorative controls pretending to be features; the app's honesty is one of its strengths.

---

## 4. UI implementation status

### 4.1 What the single screen actually renders

Top to bottom (`lib/report_screen.dart:257-563`):

1. `SafeArea` → centered `ConstrainedBox(maxWidth: 620)` → `ListView(padding: 24)`.
2. Wordmark "RESQNET AI".
3. Mode banner chip, key `modeBanner`:
   - Demo: `STANDALONE DEMO · SIMULATION ONLY · NOTHING IS SENT`
   - Live: `DEMO / PROTOTYPE · NO LIVE EMERGENCY DISPATCH`
4. API target line (Live) or "Local simulation mode" (Demo).
5. Heading "Report an observed incident".
6. Live-only sign-in card: email, password, sign-in button; when signed in, email + "Sign out".
7. Report form: category dropdown, description, location text, latitude, longitude, helper text, submit button.
8. Feedback panel (success/error) with `Semantics(liveRegion: true)`.

### 4.2 Implementation-status classification

| UI area | Status | Notes |
| --- | --- | --- |
| Authentication panel | **VERIFIED** (source + widget tests + prior API run) | Inline, not a dedicated screen. Rejects non-citizen roles. |
| Report form | **VERIFIED** | Fully wired for the two categories. |
| Loading states | **PARTIAL** | Button disables and label changes to "Submitting report…"/"Simulating report…"; no spinner, no progress, no cancellation. |
| Empty states | **MISSING** | No list surfaces, so no empty-state design exists. |
| Error states | **PARTIAL** | Inline text for validation, 401, timeout, socket, format, duplicate; no retry action, no offline banner, no field-level server error mapping. |
| Offline state | **PARTIAL** | Socket errors produce a message; there is no connectivity indicator or queued submission. |
| Visual design | **PARTIAL** | Coherent dark palette and readable contrast (see §12), but default launcher icon, white splash, no brand assets, no responsive verification at 360/390 dp. |
| Navigation consistency | **MISSING** | No navigation exists. Back exits the app and discards form state without confirmation (`PopScope` absent). |
| Accessibility | **PARTIAL** | `SafeArea`, labelled fields, live-region feedback, standard Material controls; no explicit semantics for the mode chip, no text-scale audit, no focus-order test. |
| Photo/evidence UI | **MISSING** | None. |
| Notification UI | **MISSING** | None. |
| SOS UI | **MISSING** | None. |

### 4.3 Placeholder audit

No buttons, screens, tabs, or cards are stubbed. The only "demo" elements are intentional: the Demo gateway and the banner text. **No UI-ONLY features were found.**

---

## 5. Backend API mapping

### 5.1 Citizen-facing contracts

| Capability | Endpoint | Flutter status | Classification |
| --- | --- | --- | --- |
| Sign in | `POST /api/v1/auth/login` | Called; parses `access_token`, `expires_in`, `user.role`, `user.email` | **CONNECTED AND VERIFIED** (source, tests, prior API run) |
| Submit report | `POST /api/v1/incidents` | Called with bearer; sends category, description, optional location/coords | **CONNECTED AND VERIFIED** (source, tests, prior API/device run) |
| Error envelope handling | Any 4xx/5xx | Reads `error.message`; maps 401/timeout/socket/format | **CONNECTED AND VERIFIED** at message level; `error.code` and `error.details` are ignored → **PARTIAL** behavior |
| Report detail/status | `GET /api/v1/incidents/{id}` | Not called | **IMPLEMENTED IN BACKEND ONLY** |
| Public incident list | `GET /api/v1/incidents` | Not called | **IMPLEMENTED IN BACKEND ONLY** |
| Official disaster events | `GET /api/v1/events`, `GET /api/v1/events/{id}` | Not called | **IMPLEMENTED IN BACKEND ONLY** |
| Incident timeline | `GET /api/v1/incidents/{id}/timeline` | Not called; endpoint is analyst-only | **IMPLEMENTED IN BACKEND ONLY** (not citizen-accessible by design) |
| Own-report history | — | — | **NOT IMPLEMENTED** both sides |
| Registration | — | — | **NOT IMPLEMENTED** both sides |
| Password reset | — | — | **NOT IMPLEMENTED** both sides |
| Token refresh | — | — | **NOT IMPLEMENTED** both sides |
| Logout/revocation | — | Client clears memory only | **IMPLEMENTED IN FLUTTER ONLY** (partial) |
| Photo/evidence upload | — | — | **NOT IMPLEMENTED** both sides |
| SOS / location share | — | — | **NOT IMPLEMENTED** both sides |
| Push registration / delivery | — | — | **NOT IMPLEMENTED** both sides |
| Profile | — | — | **NOT IMPLEMENTED** both sides |

### 5.2 Contract alignment details

- Login request is `{email, password}`; response envelope `{data: {access_token, token_type, expires_in, user:{...}}, meta}` — matches `backend/app/api/routes/auth.py:14-25` and `backend/app/auth/schemas.py`.
- Incident request uses `category`, `description`, optional `location_text`, `latitude`, `longitude`; `observed_at` is optional server-side (`backend/app/incidents/schemas.py:63-70`), so the app's omission is valid.
- Server rejects extra fields (`extra="forbid"`), requires both-or-neither coordinates, finite values, and ranges (`schemas.py:88-97`). Client mirrors these checks (`report_screen.dart:76-114`).
- Duplicate protection: identical submission within 5 minutes returns **409 `duplicate_submission`** with `incident_id` in `details` (`backend/app/incidents/repository.py:64`; `backend/app/main.py:369-371`). The app displays the message but discards the incident ID, so a user cannot navigate to the existing report.
- No idempotency key is sent despite CORS allowing `Idempotency-Key` (`backend/app/main.py:273`) and the duplicate window being time-based.
- Public projections reduce coordinates to 2 decimals/≈1.1 km (unverified) or 3 decimals/≈110 m (verified) and hide description/reporter/organization (`backend/app/incidents/public_view.py:58-79`). These read surfaces are ready for a future citizen home/status view.
- **No endpoint exists** for multipart upload, evidence, notifications, SOS, contacts, or push tokens. A repository-wide search found no `UploadFile`, `multipart`, `evidence`, `photo`, `SOS`, `FCM`, `Firebase`, `Twilio`, or `SMS` route. The request-body middleware explicitly buffers bodies and notes that future binary uploads require streaming (`backend/app/api/middleware.py:141-215`).

---

## 6. Authentication readiness

| Item | Status | Evidence / risk |
| --- | --- | --- |
| Login UI | **VERIFIED** | `report_screen.dart:300-382`; inline card |
| Login API | **VERIFIED** | `POST /auth/login`; `auth.py:14-25` |
| Password policy (client) | **VERIFIED** (minimum 12 chars) | `report_screen.dart:187-200`; server `LoginRequest` 12–256 |
| Role restriction | **VERIFIED** | Client rejects role ≠ `citizen` (`report_screen.dart:210-218`); server enforces `require_roles("citizen")` on create |
| Token type | Opaque HMAC-signed token, **not JWT** | `backend/app/auth/security.py:28-47` |
| Token expiry | Server `exp`; default 60 min; client tracks `expires_in` and clears stale session | `config.py:321`; `report_screen.dart:64-73, 187-241` |
| Token persistence | **MISSING** | In-memory only; process death = sign-out; no `flutter_secure_storage` |
| Refresh | **MISSING** | No endpoint, no client logic; user must sign in again after expiry |
| Logout | **PARTIAL** | Clears local fields only (`report_screen.dart:173-185`); token remains valid server-side until expiry |
| Registration | **MISSING** | No endpoint or UI; accounts are seed/ops provisioned |
| Forgot password | **MISSING** | No endpoint or UI |
| Session bootstrap/splash | **MISSING** | App opens directly on the report screen |
| Auth error UX | **PARTIAL** | 401 clears session and shows a message; no distinction between bad credentials, inactive account, rate limit, server error beyond message text |
| Credential handling | **VERIFIED** | Password cleared after sign-in (`report_screen.dart:230-239`); not logged by app code |
| Prior device evidence | **VERIFIED (historical)** | Login 200 / incident 201 recorded in `docs/runtime-test-citizen-mobile.md`; current M1: no device |

**Readiness:** sufficient for a supervised pilot with seeded accounts on a trusted network. Not sufficient for public onboarding (no registration/reset/refresh/revocation/persistence).

---

## 7. GPS readiness

| Check | Finding | Status |
| --- | --- | --- |
| Location permission in manifest | None (`android/app/src/main/AndroidManifest.xml` has no permissions; `live` adds only INTERNET) | **MISSING** |
| Location plugin | Absent from `pubspec.yaml` | **MISSING** |
| Runtime permission flow | None | **MISSING** |
| Foreground location service | None | **MISSING** |
| Background location | None (and none should be added without a privacy decision) | **MISSING** |
| Coordinate acquisition | None; user may type latitude/longitude manually | **MISSING** (acquisition) / **PARTIAL** (manual entry) |
| Coordinate validation | Both-or-neither, finite, lat ±90, lon ±180, signed decimals | **VERIFIED** |
| Manual fallback | Text location + numeric coordinate fields | **PARTIAL** |
| Map integration | None; no map plugin, no map widget | **MISSING** |
| Server coordinate handling | WGS84 `[lon, lat]` stored as WKT `POINT(lon lat)`; org-scoped | **VERIFIED** |
| iOS location usage strings | Not applicable; no `ios/` project | **MISSING** (by platform absence) |
| Accuracy/uncertainty surfaced to citizen | No; helper text says "Optional GPS point" only | **MISSING** |
| Location privacy | Public projection reduces precision; audit details retain exact submitted coordinates | **PARTIAL** (see §10) |

**Answer to "genuine implementation vs UI-only":** GPS is **not implemented at all**. What exists is manual coordinate entry with validation, which is a legitimate fallback but is not device location. No permission was requested during this audit.

**Readiness:** Phase M3 work. Before adding GPS, decide permission wording, accuracy display, whether location is required for flood reports, and whether precise coordinates should be trimmed in audit storage or access-restricted.

---

## 8. Photo evidence readiness

| Check | Finding | Status |
| --- | --- | --- |
| Camera capture | No plugin, no control, no permission | **MISSING** |
| Gallery pick | No plugin, no control | **MISSING** |
| Compression/resizing | No image library | **MISSING** |
| Size/type validation | None | **MISSING** |
| Local preview/persistence | None | **MISSING** |
| Upload transport | `ApiTransport.postJson` only; no multipart, no streaming | **MISSING** |
| Backend upload endpoint | None | **MISSING** |
| Evidence storage model | No evidence/attachment table (`backend/app/core/models.py`) | **MISSING** |
| Authorization for evidence | None | **MISSING** |
| Error/retry | None | **MISSING** |
| EXIF/metadata handling | None | **MISSING** |

**Can photos reach the backend today?** **No.** There is no path in either direction. This is not a hidden or disabled feature; the contracts, storage model, middleware, and Flutter dependencies all lack it. The backend's 1 MiB buffered body cap would also reject typical photos unless uploads are streamed or the limit is revisited.

**Readiness:** a separate, security-heavy phase. Treat uploads as untrusted: validate type/size, scan, strip/handle EXIF, control access, use storage references, and keep evidence out of public projections. No real image was captured or uploaded in this audit.

---

## 9. SOS / notification readiness

| Capability | Flutter | Backend | Status |
| --- | --- | --- | --- |
| SOS button and confirmation | Absent | No endpoint | **MISSING** |
| Emergency contacts | Absent | No model/endpoint | **MISSING** |
| Location sharing link/live share | Absent | No endpoint | **MISSING** |
| Alert approval/delivery | Absent | No notification provider | **MISSING** |
| Disaster alert feed | Absent | `GET /events` exists | **IMPLEMENTED IN BACKEND ONLY** |
| Status update notifications | Absent | Public detail reflects status; no push | **MISSING** |
| Local notifications | No dependency | N/A | **MISSING** |
| Push (FCM/APNs) | No dependency | No token endpoint | **MISSING** |
| `POST_NOTIFICATIONS` permission | Absent from manifests | N/A | **MISSING** |
| Failure handling for emergency actions | N/A | N/A | **MISSING** |

The Live banner says `DEMO / PROTOTYPE · NO LIVE EMERGENCY DISPATCH`, and the README describes a reporting prototype. That labelling is accurate and should be preserved until an authorized notification phase exists. **Do not add SOS/notification UI without a real, approved delivery path**; a non-functional SOS button is a safety hazard.

**Readiness:** Phase M4, gated on operational approval, provider selection, credentials kept server-side, delivery audit, and explicit test-recipient policy. The repository already blocks real SMS for demo/test incidents at the contract level, but no SMS path exists yet.

---

## 10. Security / privacy findings

No secret was printed, read into logs, or modified. No credential files were created. The app contains no embedded secrets or API keys.

| ID | Severity | Finding | Evidence | Recommendation |
| --- | --- | --- | --- | --- |
| S-01 | **Critical (release)** | Release build is signed with the **debug keystore** | `android/app/build.gradle.kts:50-55` | Create a protected release keystore via operator action before any distribution; never commit it. |
| S-02 | **High** | No HTTPS enforcement or scheme validation in app config; release URL could be `http://` and fail late (Android blocks cleartext by default at target 36, so this is a misconfiguration/late-failure risk, not silent plaintext) | `lib/app_config.dart:5-26`; no `usesCleartextTraffic` in `main`/`live` release config | Reject non-HTTPS in release mode at startup; keep cleartext debug-only. |
| S-03 | **Medium** | Logout is client-side only; no token revocation; a captured token stays valid until `exp` (default 60 min) | `report_screen.dart:173-185`; no logout route in `auth.py` | Add server-side revocation or short TTL plus refresh, when auth is expanded. |
| S-04 | **Medium** | No token persistence means no secure-storage design yet; future persistence must not fall back to plain SharedPreferences | `pubspec.yaml`; state-only token | Use platform keystore-backed storage when persistence is introduced. |
| S-05 | **Medium** | Exact submitted coordinates are written into audit details for operator visibility, while public projections are reduced | `backend/app/incidents/repository.py:295-296`; `public_view.py:58-79` | Confirm operational need, restrict audit access/retention, and document it in `security.md`. |
| S-06 | **Medium** | Error text displays server `error.message` verbatim; `code`/`details` ignored, so duplicate/validation semantics are lost to the UI | `http_report_gateway.dart:124-138` | Map stable error codes to citizen-safe copy; use `incident_id` for duplicate recovery. |
| S-07 | **Medium** | No idempotency key; retry after an ambiguous timeout can hit the 5-minute duplicate window and produce a confusing 409 | `http_report_gateway.dart:67-119`; `repository.py:64` | Send `Idempotency-Key` or treat duplicate `incident_id` as success-with-existing-report. |
| S-08 | **Low** | Default Flutter launcher icon and white splash; no branded assets | `res/mipmap-*/ic_launcher.png`; `launch_background.xml:4` | Replace before any pilot distribution. |
| S-09 | **Low** | No `FLAG_SECURE`; report content can be screenshotted | Android config | Decide based on privacy policy; likely acceptable for a report form. |
| S-10 | **Low** | Session-expiry handling is UX-level; server expiry is authoritative and returns 401 | `report_screen.dart:64-73`; `dependencies.py:21-34` | Keep server enforcement; add refresh later. |
| S-11 | **Positive** | Least-privilege manifests: main has no permissions, Live adds INTERNET, Demo removes INTERNET; cleartext forced off in Demo | `src/live/AndroidManifest.xml:3`; `src/demoDebug/AndroidManifest.xml:6-12` | Preserve. |
| S-12 | **Positive** | Server enforces role, organization scope, validation, rate limits, body cap, CORS allow-list, and structured 500 without logging bodies/credentials | `dependencies.py:37-42`; `middleware.py:87-215`; `main.py:264-274` | Preserve. |
| S-13 | **Deployment** | Rate limiting and duplicate checks are in-process; multi-worker/proxied deployments need shared state and trusted client identity | README note; `middleware.py` | Address in deployment hardening, not in the citizen UI. |
| S-14 | **Deployment** | Production requires explicit DB URL and token secret, and forbids demo seeding; dev uses a random per-process token secret | `config.py:214-224` | Keep the production guard; document secret custody. |
| S-15 | **Info** | No frontend secrets, no provider keys, no credentials in the app; `.env.example` is documentation only | repository check | Preserve. |

**Privacy posture:** the app collects only what the citizen types. There is no background location, no contact access, no photo access, no analytics SDK, and no advertising identifier. That is unusually clean for an emergency app, and it should remain a design constraint.

---

## 11. Toolchain / build readiness

| Check | Result | Status |
| --- | --- | --- |
| Flutter | **3.35.7** (stable), side-by-side install | **VERIFIED** |
| Dart | **3.9.2** | **VERIFIED** |
| `pubspec` SDK constraint | `>=3.9.0 <4.0.0` | **VERIFIED** |
| Dependency resolution | No network fetch performed (`--no-pub`); lockfile present and prior builds succeeded | **VERIFIED (offline)** |
| `flutter analyze --no-pub` | **No issues found!** (2.9 s) | **VERIFIED** |
| `flutter test --no-pub` | **20/20 passed** (5 widget, 12 gateway/simulated, 3 demo widget) | **VERIFIED** |
| Backend focused tests | **16 passed** in 8.12 s (`test_api.py`, repo-root cwd, project venv) | **VERIFIED** |
| Android SDK | SDK 36, build-tools 36, licenses accepted | **VERIFIED** |
| JDK | Temurin 21.0.12.1 | **VERIFIED** |
| Gradle / AGP / Kotlin | 8.12 / 8.9.1 / 2.1.0 | **VERIFIED** |
| `flutter doctor` | Android toolchain OK; **no Android device connected**; Android Studio absent (not required for CLI builds) | **VERIFIED / REQUIRES DEVICE** |
| `adb devices` | Empty list | **REQUIRES DEVICE** |
| Emulator availability | Prior emulator `resqnet_api36` existed; not running today | **REQUIRES DEVICE** |
| Debug APK build feasibility | Prior builds exist; Gradle config intact; 8 GB host tuning present (`-Xmx2G`) | **VERIFIED (historical)**; not rebuilt in M1 |
| Release build feasibility | Blocked by S-01 and S-02 | **MISSING** (release readiness) |
| Existing artifacts | `app-demo-debug.apk` 141,172,202 B; `app-live-debug.apk` 155,098,204 B; archived copies with SHA-256 recorded in `artifacts/mobile` | **VERIFIED (read-only)** |
| Smart App Control / newer Flutter | Newer Flutter CLI blocked by Windows SAC; 3.35.7 works | **REQUIRES OPERATOR ACTION** |

**No APK was generated during M1** because the phase prohibits it and no device was present. Build feasibility is inferred from intact configuration, clean analysis/tests, and prior successful builds recorded in `docs/citizen-mobile-delivery-2026-10-30.md`.

---

## 12. Mobile UI quality

| Dimension | Finding | Status |
| --- | --- | --- |
| 360/390 dp layout | `ListView` + 24 dp padding inside `SafeArea`, max width 620. Content should fit, but the 11 px all-caps mode chip is long and may wrap or clip on 360 dp. No responsive tests exist. | **REQUIRES DEVICE** |
| Small-screen scrolling | `ListView` scrolls; form is reachable; keyboard insets rely on `adjustResize` in the manifest | **PARTIAL** |
| Touch targets | Material `FilledButton` with 16 dp vertical padding, `TextButton`, `DropdownButtonFormField`; likely ≥48 dp, not measured | **REQUIRES DEVICE** |
| Readability | Contrast ratios computed from theme colors: body `#88A2B8` 6.69:1 on `#101827`; `#B8CAD9` 10.57:1; accent `#60D6FF` 10.63:1; error `#FF5B65` 5.87:1; demo `#FFD18A` 12.47:1; primary button text `#101827` on `#60D6FF` 10.63:1; banner `#FFD18A` on `#172438` 10.95:1 | **VERIFIED (calculation)** |
| Font scaling | No text-scale test; 30 px title + fixed spacing may clip at 200% scale | **REQUIRES DEVICE** |
| Loading feedback | Button label changes and disables; no spinner/progress | **PARTIAL** |
| Empty states | N/A today; required for M2 lists | **MISSING** |
| Error states | Inline panel, live-region announced; no retry, no per-field server errors, no offline banner | **PARTIAL** |
| Offline state | Socket error message only; no detection/queue | **PARTIAL** |
| Accessibility semantics | Field labels and live region present; mode chip semantics not explicit; logical focus order untested | **PARTIAL** |
| Android back | Exits app; unsaved form discarded with no confirmation (`PopScope` absent) | **PARTIAL** (data-loss risk) |
| Navigation consistency | No navigation; consistency not assessable | **MISSING** |
| Visual verification | No emulator/phone today; no new screenshots were created (prohibited) | **REQUIRES DEVICE** |

**Conclusion:** the single screen is visually coherent on paper and has credible contrast, but **no current-device visual verification was possible**. Claims about wrapping, keyboard behavior, touch size, and font scaling are unverified.

---

## 13. End-to-end workflow assessment

| Step | Actual state | Status |
| --- | --- | --- |
| 1. Open app | Debug APK launches directly to the report screen; platform splash is a blank white window | **VERIFIED (historical)** / **REQUIRES DEVICE (fresh)** |
| 2. Authenticate | Live inline sign-in; Demo skips auth | **VERIFIED (source + tests + prior run)** |
| 3. View disaster information | No disaster/alert screen; backend `GET /events` unused | **MISSING** |
| 4. Create report | Category, description, optional location/coords, validation, submit | **VERIFIED** |
| 5. Share location / evidence | Manual coords only; no GPS, no photo | **PARTIAL** (location) / **MISSING** (evidence) |
| 6. Backend validation | Pydantic ranges/pair/finite checks; rate limit; duplicate guard; org scope; server timestamps | **VERIFIED** |
| 7. Operator verification | Backend transitions + rescue dashboard exist; prior rehearsal passed | **VERIFIED (backend/dashboard, prior run)** |
| 8. Rescue task creation | Operator-only, only corroborated/verified incidents eligible; prior rehearsal passed | **VERIFIED (backend, prior run)** |
| 9. Citizen sees status updates | No citizen status/history screen; public detail exists but is unused | **MISSING** |

**Does the full workflow work end-to-end today?** **No.** The citizen half works from sign-in through submission, and the operator half exists, but the citizen cannot see alerts, track the report, or receive updates. The prior `docs/integrated-rehearsal-2026-10-30.md` verified citizen→verifier→operator lifecycle **through APIs and dashboards**, with the Live app submitting a report that matched the database. That is strong evidence for the submission slice, not for a citizen-visible closed loop.

---

## 14. Critical blockers

| ID | Severity | Blocker | Impact | Fix phase |
| --- | --- | --- | --- | --- |
| B-01 | **Critical (product)** | No home, disaster alerts, nearby incidents, or report status/history | Citizens have no reason to open the app except to file one report; no return loop | M2 |
| B-02 | **Critical (evidence)** | No photo/evidence capture or upload on either side | Flood reports lack the evidence operators need; cannot meet the product's verification premise | M3 |
| B-03 | **Critical (safety expectation)** | No SOS/emergency contacts/notifications | Correctly labelled as absent, but the app cannot serve an emergency use case | M4 (authorized) |
| B-04 | **High** | No GPS or map; only manual coordinates | Poor usability and lower location quality in the field | M3 |
| B-05 | **High** | No registration, password reset, refresh, or revocation | Cannot onboard real citizens or run a durable session | M2/M5 |
| B-06 | **High** | No token persistence or secure storage | Session lost on process death; no persistent signed-in experience | M2 |
| B-07 | **High** | No own-report history or status tracking (`GET /incidents/{id}` unused) | Citizen cannot confirm receipt or follow verification | M2 |
| B-08 | **Critical (release)** | Debug keystore used for release signing | Cannot distribute; insecure provenance | M5 (operator) |
| B-09 | **High (release)** | No HTTPS enforcement in app config; release network path unverified | Late failure or misconfiguration at release | M5 |
| B-10 | **Operational** | No device/emulator attached; prior physical-phone test blocked by USB MIDI-only host | Fresh launch, permissions, keyboard, and visual checks cannot be completed now | M2 verification gate |
| B-11 | **Medium** | Duplicate 409 loses `incident_id`; no idempotency key | Confusing retry UX, possible perceived failure after success | M2 |
| B-12 | **Medium** | Exact coordinates in audit details; public precision reduction not explained to citizen | Privacy expectations and operator access need a documented decision | M2/M3 |
| B-13 | **Low** | Default icon, blank splash, no brand assets | Unpolished first impression | M2 |
| B-14 | **Low** | Back button discards unsaved form without confirmation | Minor data-loss risk | M2 |

---

## 15. Recommended roadmap

The next phase should be **Phase M2 — Citizen App Shell, Session & Read Surfaces**, because the backend already exposes the data and the current app has no place to put it. Do not start GPS/evidence (M3) or SOS/notifications (M4) before M2 establishes navigation, session, and read paths.

**Phase M2 (recommended next):**

1. Introduce routing and a small navigation shell (splash/bootstrap → auth gate → home).
2. Add secure session persistence and a real logout lifecycle (still no refresh until backend supports it).
3. Build Home with official disaster events from `GET /events` and nearby public incidents from `GET /incidents`, with source/freshness/uncertainty labels and explicit "not a safety guarantee" copy.
4. Build "My reports" using `GET /incidents/{id}` where the ID is retained locally, plus status display that keeps verification/observed/risk separate.
5. Add empty/loading/error/offline states, retry, duplicate recovery using `incident_id`, and a back-navigation guard for unsaved reports.
6. Add device verification gate: launch, sign-in, submit, view status, airplane-mode error, 360/390 dp layout, font scale.

**Phase M3:** GPS permission and acquisition with accuracy/freshness display, map picker, manual fallback, and a full evidence pipeline (capture, compress, validate, stream upload, store reference, authorize reads, strip/handle EXIF). Requires backend contract + storage work and explicit approval.

**Phase M4:** SOS/emergency contacts/location sharing/notifications, only with an approved provider, server-side credentials, delivery audit, test recipients, and preserved simulation blocking.

**Phase M5:** Release hardening — release keystore, HTTPS enforcement, network security config, privacy policy, store assets, crash reporting decision, and operator runbook.

---

## 16. Exact file references and line numbers

### Flutter

| File | Key lines | What they prove |
| --- | --- | --- |
| `apps/citizen-mobile/pubspec.yaml` | 1, 4, 7, 9-16, 19 | App name/version; SDK; **only Flutter + lints**; no assets |
| `lib/main.dart` | 11-21 | Live entrypoint; gateway construction |
| `lib/main_live.dart`, `lib/main_demo.dart` | 1-3 | Flavor entrypoints |
| `lib/app.dart` | 15-35 | `MaterialApp`, dark theme, `home` only — no routes |
| `lib/app_config.dart` | 5, 19-26 | Compile-time URL; release requires URL; emulator/local fallbacks; no HTTPS check |
| `lib/api_transport.dart` | 1-54 | JSON-only POST transport; 10 s connect timeout; one-shot client |
| `lib/report_gateway.dart` | 1-9, 11, 13-31, 38-62, 64-75 | Two categories; modes; draft/result models; gateway interface |
| `lib/http_report_gateway.dart` | 12, 24-65, 67-119, 124-165 | 15 s timeout; login parsing; submit payload/bearer; error mapping; no code/details/idempotency |
| `lib/report_screen.dart` | 5, 19-49, 51-118, 121-165, 173-185, 187-241, 257-563 | Single screen; state; validation; submit; session clear; sign-in/out; full UI |
| `lib/simulated_report_gateway.dart` | 1-40 | No HTTP; `DEMO-000N` |
| `lib/demo_app.dart` | 1-16 | Demo gateway factory |
| `test/widget_test.dart` | 1-201 | 5 Live widget tests |
| `test/report_gateway_test.dart` | 1-299 | 9 gateway + 3 simulated tests |
| `test/demo_widget_test.dart` | 1-83 | 3 Demo tests incl. no HttpClient |
| `android/app/build.gradle.kts` | 9, 23, 26-27, 38-46, 50-55 | Namespace/IDs; flavors; **debug signing for release** |
| `android/app/src/main/AndroidManifest.xml` | 1-45 | No permissions; single activity |
| `android/app/src/live/AndroidManifest.xml` | 3 | INTERNET only |
| `android/app/src/debug/AndroidManifest.xml` | 9-10 | INTERNET + cleartext (debug only) |
| `android/app/src/demoDebug/AndroidManifest.xml` | 6-12 | Removes INTERNET; cleartext false |
| `android/app/src/main/res/drawable/launch_background.xml` | 4 | Plain white launch background |
| `android/app/src/main/res/mipmap-*/ic_launcher.png` | — | Default Flutter icon |
| `android/gradle.properties` | — | `-Xmx2G`, metaspace 1G for 8 GB host |
| `android/local.properties` | — | SDK and Flutter 3.35.7 paths |

### Backend

| File | Key lines | What they prove |
| --- | --- | --- |
| `backend/app/api/routes/auth.py` | 11, 14-25 | Only login; no register/refresh/logout |
| `backend/app/auth/security.py` | 11-25, 28-47 | scrypt; HMAC token with `exp`; signature/expiry checks |
| `backend/app/auth/schemas.py` | — | Email 3–320; password 12–256; token/user response |
| `backend/app/api/dependencies.py` | 21-34, 37-42 | 401 for missing/bad/expired/inactive; 403 role check |
| `backend/app/api/routes/incidents.py` | 33-42, 45-68, 71-76, 79-89, 92-105, 108-148 | Public list/detail; analyst queue/timeline; citizen create; verification/status/audit |
| `backend/app/incidents/schemas.py` | 63-70, 72-97, 114-130, 158-181 | Create validation; pair/finite; response fields; public projection |
| `backend/app/incidents/repository.py` | 64, 234-298 | 5-min duplicate window; org-scoped create; audit with coordinates |
| `backend/app/incidents/public_view.py` | 30-55, 58-79 | Public labels; 2-dp/1.1 km unverified, 3-dp/110 m verified |
| `backend/app/api/routes/events.py` | 18, 59 | Public event list/detail |
| `backend/app/api/routes/rescue_tasks.py` | 24-71 | Operator-only rescue endpoints |
| `backend/app/rescue_coordination/repository.py` | 62-65 | Only corroborated/verified incidents eligible |
| `backend/app/core/models.py` | 43-52, 55-73 | User/incident models; **no evidence table** |
| `backend/app/main.py` | 264-274, 361-372, 619-637 | Middleware stack; duplicate 409 + incident_id; validation 422 |
| `backend/app/api/middleware.py` | 87-98, 141-215 | Rate buckets; 1 MiB buffered body cap; no streaming upload |
| `backend/app/core/config.py` | 130-134, 214-224, 321, 324 | Rate limits; body cap; production secret/DB guards; demo seed guard; TTL; demo password |
| `backend/app/incidents/seed.py` | 10, 24-30 | Demo org and citizen/verifier/operator accounts |

---

## 17. Tests executed and results

All commands were read-only or wrote only disposable test caches. No application data, database, contract, or source was changed.

| # | Command | Result |
| --- | --- | --- |
| 1 | `flutter --version` | Flutter 3.35.7 (stable), Dart 3.9.2 |
| 2 | `flutter analyze --no-pub` | **No issues found!** (2.9 s) |
| 3 | `flutter test --no-pub --reporter expanded` | **All tests passed** — 20 tests (5 widget, 9 gateway + 3 simulated, 3 demo widget) |
| 4 | `flutter doctor -v` | Android toolchain OK (SDK 36, JDK 21); **no Android device**; no Android Studio |
| 5 | `adb devices` | Empty device list |
| 6 | `PYTHONPATH=... .venv/Scripts/python.exe -m pytest backend/tests/test_api.py -q -c backend/pyproject.toml` | **16 passed** in 8.12 s |
| 7 | Read-only APK size/hash + merged manifest inspection | Matches prior records; Live INTERNET, Demo no INTERNET, cleartext false |
| 8 | Active database mtime check | Unchanged (2026-11-02 00:55); no `backend/.env` present |

**Not executed, by design:** APK build, device install/launch, screenshot/visual capture, GPS request, camera/photo capture, upload, SOS, notification, push, live provider call, dependency install/upgrade, database migration.

**Verification gaps:**

- No fresh on-device launch today (no emulator/phone).
- No 360/390 dp visual measurement, keyboard behavior, or font-scale check today.
- No live release-mode HTTPS behavior check (release build not made).
- Prior device evidence is from 2026-10-28/2026-10-30 and should be re-run as the M2 acceptance gate.

---

## 18. Final readiness verdict

| Question | Answer |
| --- | --- |
| Is the app a complete citizen emergency app? | **No.** It is a single-screen reporting prototype. |
| Is the implemented slice real or mocked? | **Real.** Live calls the FastAPI backend; Demo is explicitly simulated and cannot reach the network. |
| Can the app launch today? | **Yes, with high confidence for debug** — clean analysis, 20/20 tests, intact Android config, and prior emulator launches. **Not re-verified today** because no device is attached. |
| Can an APK be generated safely? | **A debug APK, yes** (and existing ones are archived), subject to authorization. **A release APK, no** — debug signing and missing HTTPS enforcement block it. |
| Is it production-ready? | **No.** No home/alerts/status, no GPS, no evidence upload, no notifications/SOS, no registration/reset/refresh, no secure session persistence, no release signing. |
| Is it honest about its limits? | **Yes.** Banners, README, and docs state prototype/no-dispatch/simulation clearly; Demo cannot send. |
| Overall completion | **~30%** — weighted capability estimate (below), not a line-of-code or device metric. |
| Next phase | **Phase M2 — Citizen App Shell, Session & Read Surfaces**, then M3 GPS/evidence, M4 SOS/notifications, M5 release hardening. |

### Completion methodology

Weights reflect citizen value for an emergency-reporting product; scores are source-completeness, capped by absent backend contracts.

| Capability | Weight | Score | Contribution |
| --- | --- | --- | --- |
| Auth foundation (login, token use, role check) | 15% | 70% | 10.5% |
| Onboarding (splash, register, reset, bootstrap) | 5% | 0% | 0% |
| Home / disaster alerts | 15% | 0% | 0% |
| Nearby incidents / map | 5% | 0% | 0% |
| Report form + validation + submission | 20% | 90% | 18.0% |
| GPS / location UX | 10% | 10% | 1.0% |
| Photo / evidence | 10% | 0% | 0% |
| Status tracking / history | 10% | 0% | 0% |
| SOS / emergency actions | 5% | 0% | 0% |
| Notifications | 5% | 0% | 0% |
| **Total** | **100%** | | **29.5% ≈ 30%** |

### Status of this phase

Phase M1 is complete with the creation of this report. No implementation began. **Await explicit approval before Phase M2.**
