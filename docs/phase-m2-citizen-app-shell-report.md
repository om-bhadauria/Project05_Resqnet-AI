# Phase M2 — Citizen App Shell, Session Management and Read Surfaces

Date: 2026-11-02
Application: `apps/citizen-mobile`
Status: **source implemented; automated-test verified; both debug APKs built; device verification not performed (no device attached)**

This report does not replace or modify `docs/phase-m1-citizen-mobile-audit-report.md`.

Verification labels used below:

- **Source implemented** — code exists and is reachable from a real entrypoint.
- **Automated test verified** — covered by `flutter test` or backend `pytest` runs recorded in §14.
- **Built** — a signed debug APK exists with a recorded hash and merged-manifest inspection.
- **Device verified** — observed on a running Android device or emulator. **None of the new M2 UI is in this category.**
- **Not verified** — no execution evidence.

Android SDK Platform 35 was installed with explicit approval (it is required by the transitive `jni 1.1.1` module of `flutter_secure_storage 10.3.4`). No other SDK component, Flutter/Dart version, Gradle version, dependency or project configuration was changed. Both debug flavors then built successfully. `adb devices` listed no attached device, so installation, launch and visual verification were not performed, and no screenshots were produced. Details are in §13–§15.

---

## 1. Executive summary

Phase M2 replaced the single-screen reporting prototype with a structured, mobile-first citizen application:

- A branded splash screen and an authentication gate that restores a persisted citizen session or shows login.
- A five-tab navigation shell (Home, Events, Report, My Reports, Profile) that keeps tab state, returns to Home on system back, and never pushes the same screen twice from a double tap.
- Password login through the existing `POST /auth/login` contract, with loading, duplicate-submit prevention, safe error messages, role restriction to `citizen`, and navigation into the shell on success.
- Session persistence in Android Keystore-backed encrypted storage (`flutter_secure_storage 10.3.4`), expiry enforcement, rejected-token handling, and local-only sign-out. The app never claims server-side revocation.
- A Home dashboard that shows real official events and privacy-reduced public reports from the existing backend, with honest empty/error/demo states, a notifications entry clearly labelled as a future capability, and working quick actions.
- Official Events and Nearby Incidents read surfaces fed only by existing public endpoints, with refresh, pagination, loading, empty, failure and retry states, and no GPS or location permission.
- A public report-status screen reachable from the preserved reporting flow, including the existing-reference behaviour of the duplicate `409` response.
- An honest My Reports screen: the backend has no citizen-scoped history endpoint, so the app does not download and filter the public feed, and says so.
- A fully isolated Demo variant that keeps the `SIMULATION — NOT SENT` label and makes no network requests.

Verification completed in this phase:

| Check | Result | Level |
| --- | --- | --- |
| `flutter analyze` | No issues found | Automated |
| `flutter test` | 76 tests passed | Automated |
| Backend auth/incident/events contract tests | 39 tests passed | Automated |
| 360 px and 390 px layouts | Widget tests pass without overflow | Automated |
| Demo network isolation | `HttpOverrides` test records zero client creations | Automated |
| Android SDK Platform 35 | Installed with approval; no other SDK update | Automated |
| Live debug APK | Built, merged manifest inspected | Built |
| Demo debug APK | Built, no INTERNET permission, cleartext false | Built |
| On-device launch, visual check, screenshots | `adb devices` empty; not performed | Not verified |

---

## 2. Architecture changes

The pre-M2 app was flat (`lib/app.dart`, `lib/report_screen.dart`, gateway files at the root of `lib/`). M2 reorganized it into responsibility-based folders while carrying the reporting gateway and transport forward:

```text
lib/
  main.dart                 Live entrypoint (default)
  main_live.dart            one-line Live flavor entrypoint
  main_demo.dart            one-line Demo entrypoint -> demo_app.dart
  demo_app.dart             Demo-only composition (SimulatedReportGateway, in-memory store)
  app/
    app.dart                MaterialApp + dependency composition
    auth_gate.dart          restore -> splash | login | signed-in shell
    app_shell.dart          bottom navigation, tab lifetime, pushed routes
    theme.dart              dark navy/charcoal Material 3 theme
  core/
    api_client.dart         JSON client, error envelope, timeout, safe errors
    api_transport.dart      HTTP transport
    app_config.dart         compile-time API base URL + emulator fallback
    formatters.dart         timestamp/token label formatting
  models/
    report.dart             IncidentType, ReportDraft, LoginResult, SubmissionResult, gateway contract
    session.dart            CitizenSession (token excluded from toString)
    disaster_event.dart     official event projection
    public_incident.dart    privacy-reduced public incident projection
  services/
    report_gateway.dart     ReportGateway boundary
    http_report_gateway.dart Live login/submission
    simulated_report_gateway.dart Demo simulation
    event_repository.dart   GET /events
    incident_repository.dart GET /incidents and /incidents/{id}
    session_manager.dart    session lifecycle (ChangeNotifier)
    session_store.dart      encrypted store + in-memory test/demo store
  features/
    auth/                   splash_screen, login_screen
    home/                   home_screen, emergency_info_screen
    events/                 events_screen
    incidents/              nearby_incidents_screen, incident_status_screen, my_reports_screen
    reporting/              incident_report_screen (preserved form)
    profile/                profile_screen
  shared/
    badges.dart             status/verification/risk/freshness/demo badges
    state_views.dart        cards, loading, empty, error, unavailable, notices, layout helpers
```

Design decisions:

- No router package was added. The shell uses `IndexedStack` + `NavigationBar`, and secondary screens are `MaterialPageRoute` pushes.
- State is `StatefulWidget`/`setState` plus two `ChangeNotifier`-style boundaries (`SessionManager`). No provider/riverpod/bloc dependency.
- Application composition lives in `ResqnetCitizenApp`. Repositories, the session store and the clock are injectable, which is what makes the tests deterministic and offline.
- Read repositories are separate from the write gateway, so read surfaces cannot accidentally submit.
- Demo is a composition choice, not a remote flag: `createDemoGateway()` returns `SimulatedReportGateway`, and `ResqnetCitizenApp` derives `isDemo` from `gateway.mode`.

---

## 3. Screens implemented

| Screen | File | Behaviour |
| --- | --- | --- |
| Splash | `features/auth/splash_screen.dart` | RESQNET AI branding, session-restoration indicator, “Prototype · no live emergency dispatch”. |
| Login | `features/auth/login_screen.dart` | Email/password form, client validation, submit guard, loading label, safe invalid-credential/network messages, session notice area. No registration or password reset. |
| Home | `features/home/home_screen.dart` | Header with profile and notifications entry, greeting, demo banner or unverified-report notice, official events preview, quick actions, nearby public reports preview, last-report card, footer disclaimer. |
| Events | `features/events/events_screen.dart` | Official event list with source, severity, freshness, verification badges, load-more pagination, refresh, empty/failure/retry. |
| Nearby incidents | `features/incidents/nearby_incidents_screen.dart` | Pushed screen with AppBar/back; public incident cards with category, summary, approximate location, verification, observed status, estimated risk, time; refresh; empty/failure/demo states. |
| Report status | `features/incidents/incident_status_screen.dart` | Pushed screen with AppBar/back and refresh; loads the public detail projection; explicit public-only notice; 404 and failure states; demo-unavailable state. |
| My Reports | `features/incidents/my_reports_screen.dart` | Honest account-history unavailability; session-local last reference with “View public status”; explanation of what this phase supports. |
| Profile | `features/profile/profile_screen.dart` | Account email/role, storage mechanism label, session-expiry label, local sign-out with confirmation dialog explaining non-revocation, prototype limitations. |
| Emergency information | `features/home/emergency_info_screen.dart` | Static, non-operational safety guidance with an explicit no-dispatch notice. |
| Report | `features/reporting/incident_report_screen.dart` | The preserved reporting form; see §11. |
| Demo shell | `demo_app.dart` + the same screens | No auth gate, demo banners, simulated submissions, read surfaces honestly unavailable. |

Every interactive element listed above is implemented; no screen is a screenshot or a static mock.

---

## 4. Navigation structure

- Bottom `NavigationBar` with five destinations: Home, Events, Report, My Reports, Profile.
- Tabs are created on first visit and kept alive in an `IndexedStack` (`_visited` list). This prevents duplicate startup requests and preserves scroll/form state when switching tabs.
- System back on a non-home tab returns to Home through `PopScope` rather than leaving the app. On Home, system back uses the platform default.
- Secondary screens (Nearby incidents, Report status, Emergency information) are pushed routes with their own `Scaffold` and `AppBar`, so they always expose a visible back button in addition to the system gesture.
- `_push` ignores a second tap while a push transition is in flight, then re-enables itself when the route animation completes. A nested push (Nearby → public status) is still allowed once the first transition has completed. This was verified by the navigation test in §14.
- Home quick actions and section actions are wired: Report, Nearby incidents, Disaster events, My reports, Emergency info, View all public reports, View status.
- No duplicate navigation bar is inserted inside pushed screens; each pushed screen owns only its AppBar.

Navigation tests cover the auth gate, all five tabs, system back to Home, pushed-screen back navigation, and the notifications future-capability label.

---

## 5. Authentication and session lifecycle

Live sign-in:

1. The login form validates the email shape and password length, then calls `SessionManager.signIn`.
2. `SessionManager` calls `POST /auth/login` through `ReportGateway.login`; both the screen and the manager guard against duplicate submission.
3. The response must contain `data.access_token`, `data.expires_in`, and `data.user.email`/`data.user.role`.
4. A role other than `citizen` is rejected before any session is stored.
5. The session expiry is computed from the injected clock (`now + expires_in`), and the session is stored as one encrypted record.

Startup:

1. `AuthGate` calls `SessionManager.restore()` once (idempotent).
2. While restoring, the splash screen is shown.
3. A stored session is usable only if it parses, has a non-empty token and email, has role `citizen`, and is not expired. Otherwise the store is cleared and login is shown with a safe notice.
4. Any storage failure — including platform/Keystore failures, which are Dart `Error`s rather than `Exception`s — fails closed: no session, login shown, no storage internals surfaced.

While signed in:

- `AuthGate` observes app resume and re-checks expiry; an expired session is cleared after the current frame.
- The report form relies on `SessionManager.isAuthenticated` (the manager's clock) rather than a second `DateTime.now()` source, so tests and production agree.
- A `401` from submission clears the session and returns to login with a safe message.

Sign-out:

- Profile shows a confirmation dialog that states the truth: the saved session is cleared on this device, and the server exposes no revocation route, so the token remains valid until it expires.
- `signOut()` clears memory, secure storage and the session-local report reference.
- The signed-out notice repeats “The server session was not revoked.” The app never claims revocation.

No refresh token is invented; there is no refresh flow in M2.

---

## 6. Secure storage approach

- Dependency: `flutter_secure_storage: 10.3.4`, pinned in `pubspec.yaml` after explicit approval. Version 11 was not used because it requires Dart 3.10; the project stays on Flutter 3.35.7 / Dart 3.9.2. `pubspec.lock` resolves `flutter_secure_storage 10.3.4`.
- One key: `resqnet.citizen.session.v1`.
- One encrypted JSON value: `access_token`, `email`, `role`, `expires_at` (UTC ISO 8601).
- Passwords are never written to storage. The password controller is cleared after a successful sign-in.
- There is no plaintext fallback. If the write fails, the in-memory session remains usable for the process, `storageWarning` is set, and Profile displays “Session held in memory only · secure storage unavailable”.
- A malformed stored record is treated as absent and cleared, never surfaced.
- Demo and tests use `InMemorySessionStore`; the Live app uses `SecureSessionStore`.
- `CitizenSession.toString()` omits the token, and no code logs tokens, request headers or response bodies.

Android prerequisite: `flutter_secure_storage 10.3.4` pulls the transitive `jni 1.1.1` package, whose Android module declares `compileSdk = 35`. Android SDK Platform 35 was therefore installed with explicit approval (`sdkmanager --install "platforms;android-35"` only). Platform 36, Flutter, Dart, Gradle, dependencies and project configuration were left unchanged. Both debug flavors build against it.

---

## 7. Backend endpoint mapping

No backend file, route, schema, database model, migration or `.env` file was changed in Phase M2. The client uses only these existing endpoints:

| App capability | Endpoint | Authorization | Notes |
| --- | --- | --- | --- |
| Sign in | `POST /api/v1/auth/login` | None | Body `{email, password}`; response `data.access_token`, `data.expires_in`, `data.user.{email,role}`. HMAC bearer token, server-defined expiry. |
| Submit report | `POST /api/v1/incidents` | Citizen bearer | `{category, description, location_text?, latitude?, longitude?}`; server sets unverified status, risk, classification and timestamps. |
| Home events / Events tab | `GET /api/v1/events?limit&offset` | Public | Existing feed; `meta.total` drives pagination. |
| Nearby incidents / Home preview | `GET /api/v1/incidents` | Public | Public projection only; no bbox or proximity query is sent. |
| Report status | `GET /api/v1/incidents/{id}` | Public | Public projection; rejected/withheld records return 404. |

Deliberately unused: `GET /incidents/review-queue`, incident timeline/audit, verification, rescue tasks, alerts. Those are operational routes and outside the citizen phase.

The client never sends user, role, organization, verification, risk or demo/classification fields; `ResqnetCitizenApp` does not parse any of them from the submission response beyond the returned reference.

---

## 8. Home dashboard behaviour

- Header: RESQNET branding, notification button, profile shortcut. The notification button opens a dialog saying notifications are a future capability; nothing is requested from the OS.
- Greeting and a short description that distinguishes official disaster activity from public reports.
- Live variant shows “Prototype · reports start unverified and never trigger emergency dispatch.” Demo shows the standalone-demo banner instead.
- Emergency status section: official events from the real repository, with source attribution, severity, freshness and verification badges. The subtitle states this is not an evacuation order. Refresh re-queries both read surfaces.
- Quick actions: Report an incident, Nearby incidents, Disaster events, My reports, Emergency info — all open implemented screens.
- Nearby public reports section: up to three previews from the public feed, each separating estimated risk, verification status and observed status. Subtitle states that GPS/proximity filtering is not enabled. Empty and failure states are honest, including “an empty feed is not a safety signal”.
- Last-report card appears only when a reference is held for the current session, with a direct link to public status.
- Demo: events and incidents sections show “unavailable in Demo mode”; refresh is disabled/no-op. No fake events or incidents are injected.

All states are rendered by widget tests with fake repositories, including loaded, empty, events failure, incidents failure and refresh behaviour.

---

## 9. Events and incident read surfaces

Official Events:

- Only fields the backend exposes are shown: category/hazard labels, title/summary, source name and attribution, source severity when present, freshness badge, verification badge, timestamps.
- A missing severity is shown as “Severity not reported”; the client does not invent one.
- Pagination uses `limit=20` and `offset`, with “Load more (n of total)” and a “Showing n of total” footer. The repository clamps limit to 1–200 and offset to ≥0.
- Refresh resets to the first page. Loading, empty, failure and retry states are implemented.

Nearby incidents and public status:

- Only the public projection is consumed: id, category, server-generated summary, server-generated approximate location label, precision, observed/reported times, observed status, estimated risk, verification status, demo/classification marker.
- Description, reporter identity, organization, source, exact coordinates and internal notes are never requested, displayed or inferred.
- The list is citywide; the screen states that proximity filtering is not enabled. No location permission is requested anywhere in the app.
- Estimated risk and verification status are displayed as separate badges. The card also says “Estimated risk is separate from verification status.”
- The status screen repeats that reporter identity, the private description, internal notes and exact coordinates are not exposed by the public API.
- Refresh is available on both surfaces; 404 is distinguished from other failures on the status screen.

Backend read tests confirm the feed shape, pagination metadata, encoded detail lookup and 404 behaviour; public-projection backend tests confirm what the server withholds.

---

## 10. My Reports authorization assessment

No citizen- or user-scoped report-history endpoint exists in the backend. The public feed is citywide and not organization-scoped, and the review queue requires verifier/operator roles.

M2 therefore did **not**:

- request every public incident and filter it on the device,
- infer ownership from public records,
- call operational routes with the citizen token,
- create a new endpoint.

Instead, My Reports shows:

- a clear “Account report history is not available yet” explanation with the reason;
- the last operational report reference retained in memory for the current session, with “View public status”;
- the statement that the reference is session-only and cleared on sign-out or app close;
- the duplicate-submission explanation: a `409` preserves the existing reference instead of creating a second report.

Adding a secure user-scoped history endpoint requires an authorized backend phase; it is not a client workaround.

---

## 11. Existing reporting functionality preserved

The report form remains functionally the same and keeps its test keys: `modeBanner`, `descriptionField`, `locationField`, `latitudeField`, `longitudeField`, `submitButton`, `reportFeedback`, `viewStatusButton`.

Preserved:

- Flood and urban waterlogging categories (default urban waterlogging).
- Description validation: 10–1000 characters.
- Optional location text.
- Optional manual latitude/longitude; both-or-neither enforcement and range validation.
- Citizen authentication required for Live submission; token attached as a bearer header.
- Payload contains only `category`, `description`, optional `location_text`, optional coordinates.
- Server validation remains compatible; no new required field was introduced.
- Successful submission retains the reference and offers “View status”.
- A duplicate `409 duplicate_submission` reads `details[field=incident_id].reason`, preserves the existing reference and offers status when present.
- Demo simulation still returns `DEMO-000N`, displays `SIMULATION — NOT SENT`, records no submission reference, offers no status link, and never uses the HTTP gateway.

Changes made in M2:

- The form moved to `features/reporting/incident_report_screen.dart` and now lives in the Report tab of the shell.
- Expiry is decided by `SessionManager` instead of a second `DateTime.now()` source, so an expired session returns to login consistently.
- The category dropdown uses `isExpanded: true`, which removes a 0.7 px overflow at 390 px and a larger overflow at 360 px.
- Successful and duplicate outcomes can open the public status screen.
- The screen no longer owns login; login is the auth gate’s responsibility.

The submission unit tests and widget tests in §14 cover validation, success, 409 with and without reference, token rejection, and Demo isolation.

---

## 12. Security and privacy decisions

- Tokens live only in memory and in Keystore-backed encrypted storage; they are excluded from `toString`, logs, and error text.
- API errors are converted to safe messages. `ApiException` deliberately omits URLs, headers, response bodies and credentials.
- Login errors do not reveal whether an email exists (the backend equalizes login timing; the client maps 400/401 to one message).
- The public projection boundary is respected: no private description, reporter, organization, source, internal notes or exact coordinates.
- Public status is public detail only; access to it is not treated as access to a private case file.
- No GPS, camera, photo, push, SMS, or emergency-dispatch capability was added; no permission was requested.
- Demo builds remove INTERNET in `src/demoDebug/AndroidManifest.xml` and set cleartext off. Demo code paths also avoid constructing `ApiClient`, and the Demo test fails if any `HttpClient` is created.
- Demo labels remain explicit: `SIMULATION — NOT SENT`, `STANDALONE DEMO`, demo banners, “Demo mode · no persisted credentials”.
- Logout is local and documented as non-revoking.
- No backend contract, credential, `.env` file, database model or migration was changed.
- No release signing was changed; the debug-keystore release issue remains deferred to M5.

---

## 13. Screenshots captured

None.

Reasons:

- Both debug APKs now build, but `adb devices` returned no attached device or emulator, so neither APK could be installed or launched.
- Widget-test rendering was used for layout verification at 360 px and 390 px, but widget tests are not screenshots and are not presented as visual proof of the finished app.

Screenshots were not used as substitutes for working UI. When a device is attached, the remaining verification step is to install both APKs and capture: splash, login, home loaded/empty/error, events loaded/empty/error, nearby list, public status, report form and success/409, my reports, profile, and the Demo variants of each.

---

## 14. Tests executed and actual results

Environment: Flutter 3.35.7 / Dart 3.9.2 at `C:\Users\ombha\develop\flutter-3.35.7`; JDK 21; Android SDK at `C:\Users\ombha\AppData\Local\Android\Sdk`.

### Flutter static analysis

```text
flutter analyze
Analyzing citizen-mobile...
No issues found! (ran in 7.1s)
```

### Flutter tests

```text
flutter test
00:26 +76: All tests passed!
```

All tests use fake gateways/repositories, an in-memory session store, an injected fixed clock, and mocked transport. No live external request is made.

Coverage highlights:

- Authentication gate: splash/restore, valid restore, expired restore clears storage, successful sign-in stores the session, invalid credentials, network failure, pending sign-in cannot double-submit, client validation prevents a request.
- Session manager: restore, idempotent restore, missing session, expired session, storage read failure fails closed, sign-in persistence, non-citizen rejection, invalid credentials, storage-write warning, local sign-out cleanup, rejected token clears session, malformed/non-citizen record not restored.
- Navigation: tabs and quick actions, system back to Home, Nearby → public status → back, pushed back navigation, notifications future label.
- Home/read surfaces: loaded events and incidents, honest empty states, events failure, incidents failure, events refresh/source data, empty/failure events screen, refresh re-queries both, layouts at 360 and 390 px.
- Reporting: client validation, one-sided coordinates rejected, successful submission retains reference and opens status, 409 with reference, 409 without reference, rejected token returns to login.
- Demo: opens without sign-in, every simulated surface labelled, two simulated submissions, no status link, read surfaces unavailable, zero `HttpClient` creations.
- Models/repositories: session JSON/expiry, public projection parsing, event severity omission, pagination metadata, gateway login/submission payloads, duplicate details, 404 handling, Demo gateway determinism.

### Backend contract tests (read-only; no backend changes)

```text
.venv/Scripts/python.exe -m pytest \
  backend/tests/test_api.py \
  backend/tests/test_public_projection.py \
  backend/tests/test_incident_compat_phase1a.py \
  backend/tests/test_events_phase1a.py -q
39 passed in 31.89s
```

### Android SDK Platform 35 installation

```text
sdkmanager.bat --install "platforms;android-35"
...
[=======================================] 100% Unzipping... android-35/templates
```

Verified afterward: `platforms/` contains `android-35` and the pre-existing `android-36`; no other SDK package was requested or updated.

### Android debug builds

Live:

```text
flutter build apk --debug --flavor live --target lib/main_live.dart \
  --dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1
Running Gradle task 'assembleLiveDebug'... 91.8s
√ Built build\app\outputs\flutter-apk\app-live-debug.apk
```

Demo:

```text
flutter build apk --debug --flavor demo --target lib/main_demo.dart
Running Gradle task 'assembleDemoDebug'... 27.8s
√ Built build\app\outputs\flutter-apk\app-demo-debug.apk
```

Artifacts copied to `artifacts/phase-m2/` (byte-compared with `cmp` after copying):

| File | Size (bytes) | SHA-256 |
| --- | --- | --- |
| `artifacts/phase-m2/RESQNET-Citizen-Live-M2-debug.apk` | 178,662,147 | `45200fd56bae6da827297b51acf1d11a8e24a36737ecaf280a8efefd0ff45e21` |
| `artifacts/phase-m2/RESQNET-Citizen-Demo-M2-debug.apk` | 178,662,147 | `5489f853dae0af691ab21de6d26543b5a7bf4bbeaa2c51b6cd58ae4f8d91e673` |

Hashes are also stored in `artifacts/phase-m2/SHA256SUMS.txt`. Both APKs happen to have the same byte size; they are different builds (different hashes, application IDs and Dart entrypoints).

Merged-manifest and entrypoint checks:

| Check | Live APK | Demo APK |
| --- | --- | --- |
| Application ID | `com.resqnet.citizen` | `com.resqnet.citizen.demo` |
| INTERNET permission | Present (Live requires API access) | **Absent** |
| `usesCleartextTraffic` | `true` (debug only) | **`false`** |
| Dart kernel contains `runDemoApp` / `createDemoGateway` | No | Yes |

### Device verification

```text
adb devices -l
List of devices attached
```

No device or emulator is attached. Neither APK was installed or launched; basic-flow verification on a device remains **not performed**.

### Repository scope

No backend source, database, migration, `.env`, main-web or rescue-dashboard file was modified in Phase M2. The only generated Android artifact touched was `android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java`, regenerated by the Flutter tool to register the new plugin.

---

## 15. Remaining limitations

1. **No device verification for M2**: `adb devices` is empty. Splash, transitions, keyboard behaviour, secure-storage round-trip on a real Keystore, and the 360/390 visual result are covered only by source review, widget tests and merged-manifest inspection. Both APKs are ready for installation.
2. **No screenshots** for the reason above.
3. **No server-side logout revocation**: the backend exposes no revocation route; sign-out is local and labelled as such everywhere it is mentioned.
4. **No citizen-scoped report history**: My Reports is intentionally limited to the session reference until an authorized backend endpoint exists.
5. **Public-only status**: exact coordinates, private description, internal notes and reporter identity are never available to the citizen app, by design of the public projection. Public location precision is approximate, not anonymous; repeated observations may remain linkable.
6. **No proximity filtering**: Nearby is the citywide public feed. No GPS permission or distance sorting was added in M2.
7. **No notifications/push**: the entry point exists and is labelled as future capability only.
8. **No camera, photo evidence, SOS, or dispatch**: excluded from M2; evidence upload remains an untrusted-input problem for a later phase.
9. **No token refresh**: the session simply expires and the user signs in again.
10. **Release signing unchanged**: release builds still use debug signing; this known M1 issue must be fixed in M5.
11. **Existing delivery/installation docs describe the pre-M2 single-screen app** and were not rewritten in this phase; the M2 report is the current technical description.
12. **Debug APKs are large** (about 178.7 MB each) because they carry the Dart debug kernel; this is expected for debug artifacts and is not a release measurement.
13. **Demo isolation was verified in the built artifact** (no INTERNET permission, cleartext false, Demo entrypoint present only in the Demo APK), but still not observed at runtime on a device.

---

## 16. Exact files created and modified

Created in `apps/citizen-mobile`:

```text
lib/app/app.dart
lib/app/app_shell.dart
lib/app/auth_gate.dart
lib/app/theme.dart
lib/core/api_client.dart
lib/core/formatters.dart
lib/demo_app.dart
lib/features/auth/login_screen.dart
lib/features/auth/splash_screen.dart
lib/features/events/events_screen.dart
lib/features/home/emergency_info_screen.dart
lib/features/home/home_screen.dart
lib/features/incidents/incident_status_screen.dart
lib/features/incidents/my_reports_screen.dart
lib/features/incidents/nearby_incidents_screen.dart
lib/features/profile/profile_screen.dart
lib/models/disaster_event.dart
lib/models/public_incident.dart
lib/models/session.dart
lib/services/event_repository.dart
lib/services/incident_repository.dart
lib/services/session_manager.dart
lib/services/session_store.dart
lib/shared/badges.dart
lib/shared/state_views.dart
test/app_shell_test.dart
test/demo_variant_test.dart
test/gateway_and_repository_test.dart
test/models_test.dart
test/session_manager_test.dart
test/support/fakes.dart
```

Modified or relocated in `apps/citizen-mobile`:

```text
lib/main.dart                         now composes ResqnetCitizenApp with the Live gateway
lib/main_live.dart                    unchanged one-line Live entrypoint
lib/main_demo.dart                    unchanged one-line Demo entrypoint
lib/core/api_transport.dart           moved into core/; GET support retained/used
lib/core/app_config.dart              moved into core/; base-URL resolution preserved
lib/models/report.dart                gateway contract, duplicate reference field
lib/services/report_gateway.dart      moved into services/
lib/services/http_report_gateway.dart retained Live login/submission behaviour
lib/services/simulated_report_gateway.dart retained DEMO-000N simulation
lib/features/reporting/incident_report_screen.dart preserved form, shell integration, isExpanded, manager clock
test/reporting_flow_test.dart         supersedes pre-M2 widget_test.dart, expanded cases
pubspec.yaml                          flutter_secure_storage 10.3.4 (approved)
pubspec.lock                          resolved 10.3.4 and transitive dependencies
android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java
                                      regenerated by the Flutter tool
```

Replaced pre-M2 flat paths (functionality moved into the structure above):

```text
lib/app.dart
lib/report_screen.dart
lib/report_gateway.dart
lib/http_report_gateway.dart
lib/simulated_report_gateway.dart
lib/api_transport.dart
lib/app_config.dart
```

Documentation and build artifacts:

```text
docs/phase-m2-citizen-app-shell-report.md   created (this report)
docs/phase-m1-citizen-mobile-audit-report.md  left unchanged
artifacts/phase-m2/RESQNET-Citizen-Live-M2-debug.apk
artifacts/phase-m2/RESQNET-Citizen-Demo-M2-debug.apk
artifacts/phase-m2/SHA256SUMS.txt
```

Not modified: backend source, database models, migrations, `.env` files, shared contracts, `apps/main-web`, `apps/rescue-dashboard`, release signing configuration.

---

## 17. Next recommended phase

Phase M2 is complete at source, automated-test and debug-build level and stops here. Phase M3 is not started.

Recommended next steps, in order:

1. **Complete device verification when a device is available**: install `artifacts/phase-m2/RESQNET-Citizen-Live-M2-debug.apk` and `artifacts/phase-m2/RESQNET-Citizen-Demo-M2-debug.apk`, launch both, and verify session restore/expiry, read surfaces, reporting, Demo isolation, and 360/390 layouts. Capture the screenshots listed in §13. Android SDK Platform 35 is already installed; no further environment change is expected.
2. **Decide the backend history design** if My Reports is to grow: a citizen-scoped, authorized, rate-limited endpoint with audit context. This needs its own authorized backend phase; the client must not filter the public feed.
3. **Plan M3** only after explicit approval, building on the verified M2 baseline.
4. **Keep M5 release-signing remediation separate**; do not ship a release build with debug signing in the meantime.
