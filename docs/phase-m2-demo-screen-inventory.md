# Phase M2 Citizen Mobile — Screen-by-Screen Demo Inventory

Date: 2026-11-02
Scope: `apps/citizen-mobile` Phase M2 (Live and Demo debug variants)
Purpose: local hackathon demonstration. Nothing is deployed publicly.

This document describes only behaviour that exists in the current source. It does not add features, and it does not claim device verification. No Android device or emulator was attached while this inventory was prepared:

```text
adb devices -l
List of devices attached
```

## 1. Status vocabulary and evidence

Because no device is attached, no screen is reported as fully "Implemented and working" in the device-verified sense. Implemented screens are reported as **Implemented but not device-verified**, with their automated evidence stated separately. The other two requested classes are used where they apply:

- **Implemented but not device-verified** — the screen, actions and states exist in Dart source and are covered by widget/unit tests where noted, but the M2 APK has not been installed or exercised on a device.
- **Partially implemented** — the screen exists, but a requested capability is deliberately unavailable or limited.
- **Not implemented** — no screen or working feature exists; the UI may show an unavailable label or a snackbar instead.

Evidence available for this inventory:

| Check | Result | Scope |
| --- | --- | --- |
| Source inspection | Complete for every screen listed below | Live and Demo |
| `flutter analyze` | No issues (last M2 run) | `apps/citizen-mobile` |
| `flutter test` | 76 tests passed (last M2 run) | Widget, unit, navigation, Demo isolation |
| Backend contract tests | 39 passed (last M2 run) | Auth, incidents, public projection, events |
| Android debug builds | Both flavors built | Live and Demo |
| Merged manifest checks | Live has INTERNET; Demo does not; Demo cleartext `false` | Both APKs |
| Device install / launch | **Not performed** | No device attached |
| Screenshots from M2 | **None** | No device attached |

These results are recorded in [phase-m2-citizen-app-shell-report.md](phase-m2-citizen-app-shell-report.md). Older emulator runs in earlier phases used older APKs and do not verify the M2 build.

## 2. Archived artifacts

| Variant | File | Application ID | Launcher label | Size | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| Live | `artifacts/phase-m2/RESQNET-Citizen-Live-M2-debug.apk` | `com.resqnet.citizen` | RESQNET Citizen Live | 178,662,147 B | `45200fd56bae6da827297b51acf1d11a8e24a36737ecaf280a8efefd0ff45e21` |
| Demo | `artifacts/phase-m2/RESQNET-Citizen-Demo-M2-debug.apk` | `com.resqnet.citizen.demo` | RESQNET Citizen Demo | 178,662,147 B | `5489f853dae0af691ab21de6d26543b5a7bf4bbeaa2c51b6cd58ae4f8d91e673` |

The archived Live build was compiled with:

```text
RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

That address is the Android emulator's alias for the host machine. It is not usable from a physical phone without a rebuild or port forwarding (see §8).

Both packages are debug APKs, are signed with the debug key, and can be installed side by side because their application IDs differ.

## 3. Navigation shell

Classification: **Implemented but not device-verified**.

- Five bottom tabs: Home, Events, Report, My Reports, Profile.
- Tabs are built on first visit and kept alive in an `IndexedStack`; read tabs do not re-fetch just because the tab is revisited.
- System back on any root tab returns to Home; system back on Home exits the app.
- Nearby incidents, report status and emergency information are pushed routes with a visible app-bar back button.
- Rapid double-taps on pushed-route actions are guarded while the route transition is running.
- No deep links, no router package, no in-app flavor switch.

## 4. Screen-by-screen inventory

Summary:

| Screen | Classification | Backend required |
| --- | --- | --- |
| Splash / session restore | Implemented but not device-verified | No (local storage) |
| Sign-in | Implemented but not device-verified | Yes |
| Home dashboard | Implemented but not device-verified | Yes for Live data |
| Official disaster events | Implemented but not device-verified | Yes |
| Nearby incidents | Implemented but not device-verified | Yes |
| Incident report form | Implemented but not device-verified | Yes (Live); no (Demo) |
| Duplicate 409 handling | Implemented but not device-verified | Yes |
| Public report status | Implemented but not device-verified | Yes |
| My Reports | **Partially implemented** | Yes, but endpoint absent |
| Profile / sign-out | Implemented but not device-verified | Only for session data |
| Emergency information | Implemented but not device-verified | No |
| Notifications | **Not implemented** | — |

### 4.1 Splash and session restore — Live

Classification: **Implemented but not device-verified**.

What exists:

- On app start the Live app shows a splash screen with the RESQNET AI mark, "Restoring secure session…" and "Prototype · no live emergency dispatch" while the saved session is read.
- The session is stored under one key, `resqnet.citizen.session.v1`, in Android Keystore-backed encrypted storage through `flutter_secure_storage` 10.3.4.
- Only the session record (access token, email, role, expiry) is stored. No password is written.
- Restore paths:
  - No saved record → sign-in screen.
  - Saved record with role other than `citizen` → record cleared, sign-in screen with a notice.
  - Saved record past its locally computed expiry → record cleared, sign-in screen with "Your saved session expired. Sign in again."
  - Storage read failure (including Keystore/platform failure) → fail closed with a generic notice; internals are not shown.
  - Valid record → signed-in shell.
- If secure storage is writable but a later write fails, the session remains usable for the current process, the Profile screen shows a memory-only warning, and no plaintext fallback is used.
- On app resume, an expired token is cleared and sign-in is requested.
- Restore checks only the local expiry clock. It does not validate the token with the server; the first API call may return 401, which also clears the session.

What is absent:

- No refresh token, no token renewal, no server-side session validation at startup.
- No biometric unlock.
- Device verification of the real Android Keystore round-trip has not been performed.

### 4.2 Sign-in — Live

Classification: **Implemented but not device-verified**.

What exists:

- Email and password form.
- Email validation requires an `@` that is not the first or last character.
- Password validation requires at least 12 characters.
- Submit button is disabled while a sign-in request is in flight; pressing Enter in the password field also submits.
- Calls `POST /api/v1/auth/login` through the Live gateway.
- Rejects non-`citizen` roles with "This account is not authorized to submit citizen reports."
- Stores the returned token, email, role and computed expiry; clears the password field after success.
- Safe error text for rejected credentials and network failure; no token or response body is logged.
- Shows warning notices for an expired or rejected saved session.

What is absent:

- No registration.
- No "forgot password" / password reset.
- No social or SSO login.
- No server-side token revocation on sign-out.

### 4.3 Home dashboard

Classification: **Implemented but not device-verified**. Live data content depends on the backend.

Visible elements and actions:

| Element | Action | Live | Demo |
| --- | --- | --- | --- |
| Notification bell (`homeNotificationsButton`) | Shows a snackbar: "Notifications are not available in this phase. They are a future capability." | Snackbar only; no notification screen | Same snackbar |
| Profile icon (`homeProfileButton`) | Opens the Profile tab | Works | Works |
| "Refresh" beside Emergency status (`homeEventsRefresh`) | Re-fetches official events and public reports together | Works; hidden in Demo | Absent |
| Pull-to-refresh on the dashboard | Same refresh as above | Works | Returns immediately; no network |
| Official event previews (up to 3) | None; preview cards are not tappable | Read-only | Section shows "unavailable" |
| "View all official events" (`homeViewAllEvents`) | Opens the Events tab | Shown when events exist | Not shown |
| Quick action: Report an incident (`quickReport`) | Opens the Report tab | Works | Works |
| Quick action: Nearby incidents (`quickNearby`) | Pushes Nearby incidents | Works; backend required | Opens the same screen, which shows unavailable |
| Quick action: Disaster events (`quickEvents`) | Opens the Events tab | Works | Works |
| Quick action: My reports (`quickMyReports`) | Opens the My Reports tab | Works | Works |
| Quick action: Emergency info (`quickEmergencyInfo`) | Pushes the static Emergency information screen | Works | Works |
| Public report previews (up to 3) | None; preview cards are not tappable on Home | Read-only | Section shows "unavailable" |
| "View all public reports" (`homeViewAllIncidents`) | Pushes Nearby incidents | Shown when reports exist | Not shown |
| Last-report card (`homeLastReport`) | "View public status" opens that reference's public status | Shown only after a Live submission/409 in this session | Never shown; Demo submissions are not recorded as references |
| Footer | Static text: public reads only, empty feed is not a safety signal | Static | Static |

States:

- Events and incidents each have loading, error-with-retry, empty, and loaded states.
- Empty states explicitly say an empty feed is not a safety signal.
- In Demo, both read sections are replaced by "unavailable in Demo mode" cards; no request is attempted.
- The Demo banner reads "DEMO MODE · NO SIGN-IN REQUIRED" and explains that nothing is sent.

Important limitations:

- Home previews are informational only. To open a public report's status, use Nearby incidents or the last-report card.
- The greeting is always "Hello, citizen"; there is no personalized display name.
- No map, weather, risk card, or proximity feed on Home.

### 4.4 Official disaster events

Classification: **Implemented but not device-verified**. Requires a working backend for data.

What exists:

- First page: 20 events from `GET /api/v1/events?limit=20&offset=0`.
- Each card shows hazard badge, verification badge, freshness badge, title, optional 3-line description, optional location label, event time, last-updated time, severity label, and source attribution when the backend supplies it.
- "Load more (N of M)" fetches the next page and appends; the button is disabled while loading.
- When all records are loaded, the screen shows "Showing N of M official events."
- Pull-to-refresh and the app-bar refresh action both reset to the first page.
- First-load error shows a retry state; a load-more error shows a snackbar and keeps existing events.
- Empty state says no events have been ingested and that this does not mean conditions are safe.
- Demo: disabled refresh and an "Events unavailable in Demo mode" card. No network request.

What is absent:

- Event cards are not tappable; there is no mobile event detail screen.
- No filtering, search, sorting, map view, or source management.
- No scheduling or automatic polling; refresh is user-driven only.
- There is no "live refresh provider ingestion" trigger in the mobile app; it only re-reads already-ingested events.

### 4.5 Nearby incidents

Classification: **Implemented but not device-verified**. Requires a working backend for data.

What exists:

- Pushed route with an app bar titled "Nearby incidents" and a standard back button.
- Fetches `GET /api/v1/incidents` and displays up to 30 records.
- Explains that proximity filtering is not enabled and that locations are approximate.
- Each card shows category, demo marker when applicable, verification status, observed status, summary, public location summary, estimated risk, observed time, and a reminder that estimated risk is separate from verification.
- Tapping a card opens its public status screen.
- Pull-to-refresh and app-bar refresh re-fetch; both are disabled or inert in Demo.
- Loading, error-with-retry, empty, and loaded states exist.
- Demo shows "Public reports unavailable in Demo mode" and makes no request.

What the name does not mean:

- There is no GPS permission, device location, distance calculation, sorting by distance, map, or radius filter. "Nearby" is a label for the public feed, not proximity functionality.

### 4.6 Incident reporting form

Classification: **Implemented but not device-verified**. Live submission requires a working backend and a citizen session.

What exists:

- Incident type dropdown with exactly two values: Flood and Urban waterlogging.
- Description field: required, 10–1000 characters.
- Location text: optional, maximum 200 characters.
- Optional latitude and longitude fields:
  - Must be supplied together.
  - Must be finite numbers.
  - Latitude must be within −90 to 90; longitude within −180 to 180.
  - The form rejects one-sided or out-of-range input before any request.
- Live auth checks before submission:
  - No token → "Sign in with a citizen account before submitting a report."
  - Locally expired/invalid session → session is cleared and sign-in is requested.
- Submit button is disabled while submitting.
- Live banner says "PROTOTYPE · NO LIVE EMERGENCY DISPATCH"; the API URL and signed-in email are displayed on the Report screen.
- Successful Live submission:
  - Sends `POST /api/v1/incidents` with the bearer token.
  - Shows the reference.
  - States that the report is recorded as unverified and does not trigger emergency services.
  - Clears the form.
  - Records the reference in memory for My Reports and the Home last-report card.
  - Offers "View public status".
- HTTP 401 during submission clears the session and returns to sign-in.
- Network/timeout/structured errors show readable messages and re-enable the button.
- Demo submission:
  - Button label is "Simulate report submission" ("Simulating report…" while running).
  - Runs the same client validation.
  - Returns a local reference `DEMO-0001`, `DEMO-0002`, … ; the sequence restarts when the Demo app process restarts.
  - Shows "SIMULATION — NOT SENT. Local demonstration reference: … Nothing was sent to a server and no emergency service was contacted."
  - Does not record the reference, does not show a status button, and does not contact any backend.

What is absent:

- No automatic GPS capture or "use my location".
- No camera, photo, video, or evidence upload.
- No severity, people-affected, or contact fields.
- No draft saving.
- No queueing or retry after connectivity loss.
- No offline submission.
- No server-side validation bypass: the backend remains authoritative.

### 4.7 Duplicate submission handling (409)

Classification: **Implemented but not device-verified**. Requires the backend duplicate check.

What exists:

- When the API returns HTTP 409 with `code = duplicate_submission`:
  - If `details[field=incident_id].reason` contains the existing reference, the app preserves it, records it in session memory, shows "This report matches an existing report submitted recently. Its reference has been preserved: … No second report was created.", and offers "View public status".
  - If no reference is returned, the app explains that an identical report exists but the reference was not returned, offers no status link, and asks the user to submit a new report only if it is different.
- No second report is created by the app; duplicate detection is server-side.
- This path has automated test coverage with a fake gateway. It has not been exercised against a device or a live local backend in this inventory.

### 4.8 Public report status

Classification: **Implemented but not device-verified**. Requires a working backend.

What exists:

- Pushed route titled "Report status" with back and refresh actions.
- States clearly that this is public status only: reporter identity, private description, internal notes and exact coordinates are withheld.
- Fetches `GET /api/v1/incidents/{id}`.
- Loaded view shows category, demo marker, verification status, observed status, public summary, estimated risk, reference, category, public location, observed time, reported time, verification label, observation label, risk label, and record type.
- A separate card explains what the public record does not show and that missing/unverified status is not a safety signal.
- 404 shows "No public status for this reference" with a "Check again" action.
- Other errors show retry.
- Loading state exists.
- Refresh action works in Live and is disabled in Demo.
- Demo shows "Status unavailable in Demo mode" and makes no request.

Entry points in Live:

- After a successful report submission.
- After a duplicate 409 that returns a reference.
- From the Home last-report card.
- From My Reports.
- From a Nearby incident card.

### 4.9 My Reports

Classification: **Partially implemented** — the screen exists, but account-level history is not implemented.

What exists:

- App bar tab titled "My reports".
- Explains that the backend exposes no secure citizen-scoped report-history endpoint.
- Refuses to download the public feed and filter it on the device, because that could expose other citizens' reports.
- Shows "Account report history is not available yet" with the backend requirement in Live.
- Shows only the last reference retained in memory for the current session:
  - "View public status" opens that reference.
  - The text states that the reference is memory-only, cleared on sign-out, session rejection, or app close.
- "Report an incident" button opens the Report tab.
- Demo shows a demo-mode notice instead of the Live unavailable card. Demo submissions are not recorded, so this screen normally has no reference in Demo.

What is absent:

- No list of the citizen's past reports.
- No filtering, status timeline, evidence, or edit/withdraw actions.
- No persistence of the reference across app restarts.
- A server-side, ownership-checked read endpoint is required before history can be shown.

### 4.10 Profile and sign-out

Classification: **Implemented but not device-verified**. Server-side sign-out is **not implemented**.

What exists:

- Live profile card:
  - Email from the session.
  - Role "Citizen".
  - Session expiry timestamp derived from the login response.
  - Storage label: "Android Keystore-backed encrypted storage", or a memory-only warning if secure storage failed.
- Demo profile card:
  - "Standalone Demo", "Not signed in (Demo)", "Demo visitor", expiry "Not applicable", storage "Demo mode · no persisted credentials".
- Security and privacy bullets: token never shown/logged; reports start unverified; public reads are privacy-reduced; location/camera/photo/push/SOS are not in this phase.
- Session card explains local sign-out and the absence of a server revocation route.
- Live-only "Sign out on this device" button opens a confirmation dialog:
  - Cancel closes the dialog.
  - Sign out clears the local session, clears the in-memory report reference, clears secure storage, and returns to the sign-in screen.
  - The token is **not revoked on the server** and remains valid until it expires.
- Demo has no sign-out button and explains that there is no session to clear.

What is absent:

- No profile editing, name/phone/address fields, avatar upload, or account deletion.
- No change-password flow.
- No server token revocation.
- No session/device management list.

### 4.11 Emergency information

Classification: **Implemented but not device-verified** (static screen).

What exists:

- Pushed static screen titled "Emergency information".
- Warning that the app does not dispatch emergency services and that immediate danger requires contacting local emergency services directly.
- Static cards for flood safety, urban waterlogging, safe reporting, and the limits of the information.
- Explicit statements that this is general guidance, not an official alert or evacuation order, and that an empty feed is not a safety signal.

What is absent:

- No emergency phone numbers.
- No dialer/SOS button.
- No live alerts, shelter map, or dispatch.
- No location-aware guidance.

### 4.12 Notifications

Classification: **Not implemented**.

- The Home notification bell only shows a snackbar stating that notifications are a future capability.
- No notification permission request, registration, inbox, push provider, local notification, or alert subscription exists.

## 5. Actions that are inert or show unavailable states

| Action / element | Behavior |
| --- | --- |
| Home notification bell | Snackbar only; no notifications screen |
| Demo: Home Emergency status "Refresh" | Not rendered |
| Demo: Events refresh button | Disabled |
| Demo: Nearby refresh button | Disabled |
| Demo: pull-to-refresh on Home / Events / Nearby | No network; Home refresh returns immediately |
| Demo: Events section / Events tab | "Events unavailable in Demo mode" |
| Demo: public reports on Home / Nearby | "Public reports unavailable in Demo mode" |
| Demo: public status screen | "Status unavailable in Demo mode" |
| Demo: sign-out | Not rendered; demo has no session |
| Demo: report status button | Not rendered after a simulated submission |
| Live: Home event and incident preview cards | Read-only; not tappable |
| Live: Events cards | Read-only; no detail screen |
| Live: My Reports history | "Account report history is not available yet" |
| Live: notification bell | Future-feature snackbar |
| Live: Report form | Disabled while submitting; validation blocks incomplete input |
| Live: Load more | Disabled while the next page is loading |
| Login | No registration or password-reset action |
| Profile | No edit/profile-management action |
| Report screen | No GPS auto-fill, camera, photo, or evidence action |
| All variants | No SOS, dispatch, call-authority, or alert-delivery action |

## 6. Backend dependency

| Capability | Backend required | Endpoint / mechanism | If backend is unavailable |
| --- | --- | --- | --- |
| Sign-in | Yes | `POST /api/v1/auth/login` | Sign-in error; stays on login |
| Session restore | No (local storage) | Encrypted local record; local expiry clock | Falls back to sign-in with notice |
| Home events preview | Yes | `GET /api/v1/events` | Error with retry or empty state |
| Events tab | Yes | `GET /api/v1/events?limit&offset` | Error with retry or empty state |
| Home public reports preview | Yes | `GET /api/v1/incidents` | Error with retry or empty state |
| Nearby incidents | Yes | `GET /api/v1/incidents` | Error with retry or empty state |
| Report submission | Yes | `POST /api/v1/incidents` with bearer token | Readable error; no local fallback |
| Duplicate 409 handling | Yes | Same endpoint; server duplicate check | Error path only |
| Public report status | Yes | `GET /api/v1/incidents/{id}` | 404 / error with retry |
| My Reports history | Yes, but endpoint does not exist | No citizen-scoped history API | Screen stays unavailable |
| My Reports last reference | No | In-memory session reference | Empty reference state |
| Profile display | Only for the session data | Login response | Requires prior successful login |
| Sign-out | No | Local storage clear | Works without backend |
| Emergency information | No | Static content | Always available |
| Demo: all implemented flows | No | Local simulation and unavailable read surfaces | Fully functional as a demo |
| Notifications / push | No implementation | — | Snackbar / unavailable |

The Live backend connection is configured at compile time (§8). There is no in-app server URL setting.

## 7. Can the Demo APK be demonstrated completely offline?

**Yes, for everything the Demo variant implements.** The Demo APK:

- Has **no `android.permission.INTERNET`** in its merged manifest.
- Sets cleartext traffic to `false`.
- Uses `SimulatedReportGateway` (no HTTP client) and unavailable read repositories.
- Opens directly into the signed-in shell with no sign-in gate and an in-memory session store.
- Can complete the full form-validation flow and produce `DEMO-0001`, `DEMO-0002`, … with the explicit "SIMULATION — NOT SENT" message.
- Can show the static Emergency information screen.
- Can show the honest Demo unavailable states for events, public reports and status.
- Makes no API call; tests assert zero `HttpClient` creation for the Demo flow.

It **cannot** demonstrate offline: official events, public incidents, public status, sign-in/session persistence, duplicate 409 handling, or any server-side record. Those are deliberately unavailable in Demo.

A debug Flutter build may log Dart VM service socket warnings on a device with no network permission; this is expected and does not affect the UI. To show the read surfaces, use Live against a local backend.

## 8. Does the Live APK need a physical-device API URL configuration?

**Yes, unless you run it on an Android emulator.** The API URL is compiled in with `--dart-define`; there is no runtime setting.

- The archived Live APK uses `http://10.0.2.2:8000/api/v1`. `10.0.2.2` is the emulator's alias for the host, so the archive is emulator-only.
- A physical phone needs either:
  - a rebuild with the laptop's LAN address and the API bound to `0.0.0.0`, or
  - `adb reverse tcp:8000 tcp:8000` plus a rebuild with `http://127.0.0.1:8000/api/v1`.
- Without an explicit `--dart-define`, a debug build falls back to `10.0.2.2` on Android; a release build refuses to start.
- The resolved URL is shown on the Report screen as `API: …`. There is no Home banner URL in the current M2 source.
- Cleartext HTTP is enabled only in the debug manifest. A release build would require HTTPS.
- The phone and laptop must be on the same trusted local network, with TCP 8000 allowed through the host firewall for the private network only. Do not expose the prototype to the public internet.

## 9. Live versus Demo

| Aspect | Live | Demo |
| --- | --- | --- |
| Application ID | `com.resqnet.citizen` | `com.resqnet.citizen.demo` |
| Launcher label | RESQNET Citizen Live | RESQNET Citizen Demo |
| Entry point | `lib/main_live.dart` → `runLiveApp()` | `lib/main_demo.dart` → `runDemoApp()` |
| Sign-in gate | Yes | No; opens directly into the shell |
| Session storage | Android Keystore-backed encrypted storage | In-memory only |
| INTERNET permission | Yes | **No** |
| Cleartext traffic | `true` (debug only) | `false` |
| API base URL | Compiled in; required for data | None |
| Report submission | `POST /incidents`, real local backend record | Local `DEMO-000N`; nothing sent |
| Submission label | "Submit report" | "Simulate report submission" |
| Success message | Operational report recorded as unverified | "SIMULATION — NOT SENT" |
| Reference recorded for status | Yes, in memory | No |
| Official events | Read from backend | Unavailable |
| Public incidents / Nearby | Read from backend | Unavailable |
| Public status | Read from backend | Unavailable |
| Sign-out | Local only; confirmation dialog | No sign-out |
| My Reports | Honest "history unavailable" + session reference | Demo notice; no reference |
| Notification bell | Future-feature snackbar | Same |
| Emergency info | Static | Static |

## 10. Exact local run commands

Run these in PowerShell from `E:\project\RESQNET-AI` unless a step says otherwise.

### 10.1 Start the local backend

First-time setup:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }
.\.venv\Scripts\alembic -c backend\alembic.ini upgrade head
```

Start the API for an emulator (host loopback is enough):

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

For a physical phone on Wi-Fi, bind to all interfaces instead:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000
```

Health check in a second terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

The seeded citizen account is `citizen@demo.resqnet.local`. Its password is the development-only value of `RESQNET_DEMO_PASSWORD` in `backend\.env`; this document does not print it. Verifier and operator accounts are rejected by the citizen app by design.

### 10.2 Prepare Flutter

```powershell
cd E:\project\RESQNET-AI\apps\citizen-mobile
$env:JAVA_HOME = "C:\Users\ombha\develop\jdk-21"
$env:PATH = "C:\Users\ombha\develop\jdk-21\bin;" + $env:PATH
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" pub get
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" analyze
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" test
```

Expected: no analyzer issues and 76 passing tests. Use the pinned Flutter 3.35.7 SDK; do not upgrade it.

### 10.3 Run Live on an Android emulator

Start an emulator, confirm it is visible, then:

```powershell
& "C:\Users\ombha\AppData\Local\Android\Sdk\platform-tools\adb.exe" devices -l
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" run `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

The emulator reaches the host API through `10.0.2.2`.

### 10.4 Run Live on a USB phone with `adb reverse`

```powershell
& "C:\Users\ombha\AppData\Local\Android\Sdk\platform-tools\adb.exe" reverse tcp:8000 tcp:8000
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" run `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://127.0.0.1:8000/api/v1
```

Re-run `adb reverse` after reconnecting the cable. This avoids Wi-Fi and firewall issues.

### 10.5 Run Live on a phone over Wi-Fi

Start the API with `--host 0.0.0.0`, find the laptop's LAN IPv4 address with `ipconfig`, then:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" run `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://192.168.1.50:8000/api/v1
```

Replace `192.168.1.50` with the actual laptop address. Allow inbound TCP 8000 on the private network only.

### 10.6 Run Demo with no backend

Stop the API or leave it stopped, then:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" run `
  --flavor demo --target lib/main_demo.dart
```

Do not pass `--dart-define`; Demo has no API URL.

## 11. Build the APKs

From `E:\project\RESQNET-AI\apps\citizen-mobile` with the JDK/Flutter paths from §10.2.

Live for emulator:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

Live for a physical phone on Wi-Fi:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://192.168.1.50:8000/api/v1
```

Demo:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor demo --target lib/main_demo.dart
```

Outputs:

```text
build\app\outputs\flutter-apk\app-live-debug.apk
build\app\outputs\flutter-apk\app-demo-debug.apk
```

## 12. Install and launch the archived APKs

Requirements: USB debugging enabled, phone unlocked, and exactly one authorized device.

```powershell
$adb = "C:\Users\ombha\AppData\Local\Android\Sdk\platform-tools\adb.exe"

& $adb devices -l
& $adb install -r E:\project\RESQNET-AI\artifacts\phase-m2\RESQNET-Citizen-Live-M2-debug.apk
& $adb install -r E:\project\RESQNET-AI\artifacts\phase-m2\RESQNET-Citizen-Demo-M2-debug.apk
& $adb shell pm list packages | Select-String "resqnet"
```

Launch:

```powershell
& $adb shell am start -n com.resqnet.citizen/com.resqnet.citizen.MainActivity
& $adb shell am start -n com.resqnet.citizen.demo/com.resqnet.citizen.MainActivity
```

The package IDs differ, so both icons coexist. Installing or removing one does not affect the other.

Remember: the archived Live APK targets `10.0.2.2:8000`, so it is suitable for an emulator only. On a phone, rebuild Live with the LAN address or with `127.0.0.1` plus `adb reverse`.

Optional artifact checks:

```powershell
$sdk = "C:\Users\ombha\AppData\Local\Android\Sdk"
& "$sdk\cmdline-tools\latest\bin\apkanalyzer.bat" manifest application-id `
  E:\project\RESQNET-AI\artifacts\phase-m2\RESQNET-Citizen-Live-M2-debug.apk
& "$sdk\cmdline-tools\latest\bin\apkanalyzer.bat" manifest permissions `
  E:\project\RESQNET-AI\artifacts\phase-m2\RESQNET-Citizen-Demo-M2-debug.apk
Get-FileHash E:\project\RESQNET-AI\artifacts\phase-m2\*.apk -Algorithm SHA256
```

The Demo permissions output must contain no `android.permission.INTERNET`.

## 13. Suggested local demonstration flow

Live (requires backend, emulator or correctly rebuilt phone APK):

1. Show the splash and sign-in. Sign in with the seeded citizen account.
2. Show Home: official events, public reports, quick actions. Use Refresh to show a real read.
3. Open Events and load a second page if the dataset is large enough.
4. Open Nearby incidents and a public status, pointing out the privacy-reduced projection.
5. Submit a valid flood/waterlogging report with a location and optional coordinate pair. Show the reference, the unverified wording, and "View public status".
6. Optionally submit the same report again to demonstrate the duplicate 409 path (only if the backend returns `duplicate_submission`).
7. Open My Reports and show the honest history limitation plus the session reference.
8. Open Profile and show the local-only sign-out dialog. If you sign out, sign in again for the rest of the demo.

Demo (no backend, no network):

1. Launch RESQNET Citizen Demo; point out the demo banner.
2. Walk through Home and show the unavailable read surfaces and disabled refresh.
3. Validate the report form with a short description, then one coordinate only, then an out-of-range value.
4. Submit a valid simulation; show `SIMULATION — NOT SENT`, `DEMO-000N`, and the absence of a status link.
5. Open My Reports, Profile and Emergency information to show the static and unavailable states.

Do not describe either variant as a live emergency service. Submission is not confirmation, and nothing in this phase dispatches help.

## 14. Limitations and claims to avoid

1. **No M2 device verification.** `adb devices` was empty on 2026-11-02. The APKs are built and archived but not installed or launched in this inventory.
2. **No automated UI screenshots from M2.** Visual layout at 360/390 px is covered only by widget tests, not by a device or emulator.
3. **My Reports history is not implemented.** No citizen-scoped history endpoint exists, and the app deliberately refuses to filter the public feed client-side.
4. **Sign-out is local only.** The backend has no token revocation route in this phase; a signed-out token remains valid until expiry.
5. **Session restore is local-only validation.** The token is not checked with the server until an API call is made.
6. **The Demo cannot show read surfaces.** Events, incidents, status and history are intentionally unavailable offline.
7. **The archived Live APK is emulator-only** because it embeds `10.0.2.2:8000`.
8. **No GPS, camera, evidence upload, push notifications, SOS, dispatch, registration, password reset, token refresh, or revocation.**
9. **No map, proximity filtering, weather, or risk assessment on mobile.** Those exist elsewhere in the repository and are not part of this app.
10. **Live data quality depends on the local backend and its ingestion state.** An empty feed is not a safety signal, and the UI says so.

Do not claim, in a demo or in a report, that the app contacts emergency services, verifies reports, dispatches rescue teams, sends notifications, or is production-ready. None of those are implemented here.
