# Citizen Mobile — Direct Dashboard Launch and Emulator Preview Report

Date: 2026-11-03
Scope: `apps/citizen-mobile` — startup flow, guest navigation, mobile dashboard, and on-device
preview of the primary Live variant
Build under test: Flutter 3.35.7 / Dart 3.9.2, app version 0.1.0+1, flavor `live`,
package `com.resqnet.citizen`

This report records only what was inspected, changed, run, or observed on the emulator.
Items that were verified only by automated tests are marked as such.

---

## 1. Summary

| Area | State |
| --- | --- |
| Startup | Main Citizen dashboard opens directly; no login wall |
| Guest access | Home, globe, official events, public incidents, Profile are usable without an account |
| Protected features | Report and My Reports render an in-feature sign-in prompt; backend authorization unchanged |
| Dashboard | Mobile-first layout with branding, globe hero, public summary, event feed, quick actions |
| Event filters | Server-side hazard filters on the Events screen |
| Integrations | Stage 1 WebView globe, Stage 2 My Reports endpoint, Stage 3 GPS/camera/evidence, Live/Demo modes all preserved |
| Emulator preview | Performed on `resqnet_api36`; dashboard, globe, events, filters, and auth prompts verified visually |
| Defect found and fixed | The globe screen crashed on Android (`SecureWebChromeClient` assertion); fixed and re-verified on device |
| APK | New debug testing APK produced, hashed, copied to `artifacts/mobile`; release signing is still absent |
| Flutter checks | `flutter analyze` clean; 168 tests passed |
| Backend checks | 98 focused regression tests passed; no backend source changes in this task |
| Database | Untouched — no migrations, no schema or data changes |

---

## 2. Objective 1 — Remove mandatory login from startup

### 2.1 Startup flow

`AuthGate` no longer blocks the shell while a stored session is restored.

- [apps/citizen-mobile/lib/app/auth_gate.dart:12](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/app/auth_gate.dart#L12) restores the session asynchronously and
  renders the child immediately. There is no redirect to a login route.
- Expired or invalid sessions are cleared post-frame; the user remains on the guest dashboard
  instead of being pushed to a login screen.
- Secure token storage and the existing expiry handling are unchanged.

### 2.2 Per-feature authentication instead of a global redirect

[apps/citizen-mobile/lib/app/app_shell.dart:185](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/app/app_shell.dart#L185) wraps only the protected tabs:

| Tab | Guest behaviour |
| --- | --- |
| Home | Open |
| Globe (from Home hero) | Open, public data only |
| Events | Open |
| Report | In-feature prompt `reportAuthPrompt` |
| My Reports | In-feature prompt `myReportsAuthPrompt` |
| Profile | Always open; shows guest status plus a compact sign-in form |

While a session is still restoring, the protected tabs show `_SessionRestoringView`
([app_shell.dart:352](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/app/app_shell.dart#L352)) rather than a login form.

The prompt component is [apps/citizen-mobile/lib/features/auth/login_screen.dart:182](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/features/auth/login_screen.dart#L182)
(`signInPrompt`). It states which public capabilities remain available and provides
`browsePublicButton` to return to Home. After a successful sign-in the shell stays on the tab
that requested authentication, so the user lands in the feature they asked for.

Backend protection was not altered: report submission, `GET /api/v1/incidents/mine`, evidence
upload/read, and account operations still require a valid bearer token. Guest mode only uses
public read endpoints.

---

## 3. Objective 2 — Mobile-first dashboard

[apps/citizen-mobile/lib/features/home/home_screen.dart:12](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/features/home/home_screen.dart#L12)

| Element | Detail |
| --- | --- |
| Branding | RESQNET AI · CITIZEN mark and account chip (`GUEST` / `SIGNED IN` / `DEMO`) |
| Greeting | "Welcome to RESQNET AI" for guests, with an explicit "sign in only when you need to report" note |
| Prototype notice | Reports are unverified and never trigger emergency dispatch |
| Globe hero | `homeGlobeHero` with a prominent `quickGlobe` button and a note that no bearer token is shared with the map |
| Public summary | `homeSummaryCard` with official-event and public-report counts read from the public API, plus a note that counts are not a risk score and an empty feed is not a safety signal |
| Event feed | Official events with source, freshness, verification chips, refresh action, and empty/error states |
| Quick actions | Report, My Reports, Globe, Profile |
| Incidents preview | Public, privacy-reduced incident cards |
| Disclaimers | Placeholder/demo labelling and "not an evacuation order" language retained |

No statistics, nearby facilities, or emergency-service data were invented. The Main Website and
Rescue Dashboard were not modified.

Events filters are implemented in [apps/citizen-mobile/lib/features/events/events_screen.dart:189](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/features/events/events_screen.dart#L189)
as Live-only hazard chips (`eventFilter-all`, `eventFilter-flood`, `eventFilter-urban_flood`,
`eventFilter-cyclone`, …). Selecting a chip refetches the server feed with the `hazard`
parameter rather than filtering client-side, so counts and pagination stay authoritative.

---

## 4. Objective 3 — Preserved integrations

| Integration | Status |
| --- | --- |
| Stage 1 WebView globe | Preserved; renders bundled MapLibre assets from the local asset origin |
| Native Flutter navigation | Preserved; the globe is a Flutter screen around a restricted WebView |
| Globe public snapshot bridge | Preserved; upstream event limit stays 100 ([globe_session.dart:30](file:///E:/project/RESQNET-AI/apps/citizen-mobile/lib/globe/globe_session.dart#L30)) |
| Stage 2 My Reports | Preserved behind authentication |
| Stage 3 GPS/camera/evidence | Preserved; not exercised on the emulator in this task |
| Backend auth/authorization | Unchanged |
| Live default / opt-in Demo | Preserved |
| Token isolation | No bearer token is passed to the WebView |

### 4.1 Globe crash found during emulator preview

The first emulator run crashed as soon as the globe screen opened:

```
java.lang.AssertionError: Client must be a SecureWebChromeClient.
  at android.webkit.WebView.setWebChromeClient
  at com.resqnet.citizen.GlobeWebViewHost.configure(GlobeWebViewHost.kt:126)
```

The custom `GlobeChromeClient` in
[apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt:95](file:///E:/project/RESQNET-AI/apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt#L95)
replaced the chrome client that the `webview_flutter` plugin installs, and the plugin rejects
any replacement that is not its own secure client.

Fix applied: the custom chrome client and its inner class were removed. The plugin now owns the
chrome client, whose default denies permission requests. Popups remain blocked at the WebSettings
level (`setSupportMultipleWindows(false)`, `javaScriptCanOpenWindowsAutomatically=false`), file and
content access stay disabled, cookies stay rejected, and mixed content stays disallowed. No
security control was relaxed.

Consequence to note: the native bridge no longer emits the `popup_blocked` / `permission_denied`
events that the removed client produced. `globe_web_host.dart` and `globe_screen.dart` still
understand those event types, but on Android they will not fire; the restrictions themselves are
still enforced, just silently. No test depended on those events.

---

## 5. Objective 4 — Android emulator preview

### 5.1 Environment

| Item | Value |
| --- | --- |
| AVD | `resqnet_api36` (Pixel 6, API 36, x86_64, `google_apis`) |
| Device | `emulator-5554`, physical size 1080x2400 |
| `ANDROID_HOME` | `C:\Users\ombha\AppData\Local\Android\Sdk` |
| Flutter | `C:\Users\ombha\develop\flutter-3.35.7` (Dart 3.9.2) |
| Backend | Existing project backend on `127.0.0.1:8000`, `GET /api/v1/health` returned 200 |
| Database | `resqnet-local.db`, revision `20261103_0007`, read-only for this task |
| API base URL | Debug Live default `http://10.0.2.2:8000/api/v1` |

No SDK components were installed and no AVD was created for this task.

### 5.2 Steps and observations

| Step | Result |
| --- | --- |
| `flutter build apk --debug --flavor live` | Built successfully |
| `adb install -r app-live-debug.apk` | Success |
| Cold start | Dashboard opens directly as a guest; no login screen |
| Dashboard content | Live counts 890 official events / 4 public reports from the public API |
| Open 3D globe | Renders; banner "3D GLOBE READY · 100 official events · 4 public reports" |
| Globe interaction surface | Basemap switcher and area-of-interest tools visible; public marker rendered |
| Events tab | Official event list with hazard chips and source attribution |
| Flood filter | Server-refetched; honest empty state "No events match this filter" |
| Report tab as guest | "Sign in to report an incident" prompt with form and public-browse link |
| My Reports tab as guest | "Sign in to view My Reports" prompt with form and public-browse link |
| Profile tab as guest | Guest access explanation, sign-in form, security notes |
| Crash buffer | Empty after all steps; same process (PID 4597) throughout |
| Final state | App left on the Home dashboard; emulator left running and visible |

Evidence screenshots were preserved in
`artifacts/citizen-mobile-direct-dashboard-20261103/` (dashboard, globe, events, filtered
empty state, both auth prompts, profile, final state).

### 5.3 Not verified on the emulator

- Signing in, submitting a report, and opening My Reports with real data were not exercised on
  the device. No test credentials were entered. Those flows remain covered by widget tests.
- Session restore and expiry behaviour was verified by widget tests only.
- GPS, camera, and evidence upload were not exercised on this build.
- The emulator has no `curl`, so backend reachability was confirmed from the host (HTTP 200) and
  indirectly by live counts rendered in the app.
- No physical Android device was available; nothing here is physical-device acceptance evidence.

---

## 6. Objective 5 — Final APK

| Field | Value |
| --- | --- |
| Path | `E:\project\RESQNET-AI\artifacts\mobile\RESQNET-Citizen-Live-DashboardDirect-2026-11-03-debug.apk` |
| Size | 178,665,440 bytes |
| SHA-256 | `1f937f130512080e39aaa31129f8461e7a2c89b918aa35f1afed0f0a508e7b12` |
| Package | `com.resqnet.citizen` |
| Version | 0.1.0 (versionCode 1) |
| SDK | min 24, target 36 |
| Signing | Debug certificate (`CN=Android Debug`) — **not a release build** |
| Build command | `flutter build apk --debug --flavor live` |

The file was copied from `apps/citizen-mobile/build/app/outputs/flutter-apk/app-live-debug.apk`
and verified byte-identical with `cmp` plus an independent SHA-256 of source and destination.

Existing artifacts were preserved, including:

- `artifacts/mobile/RESQNET-Citizen-Live-P4-8104-debug.apk` (155,098,204 bytes,
  SHA-256 `59ad9b94…f66ada`)
- `artifacts/mobile/RESQNET-Citizen-Demo-0.1.0-debug.apk` (141,172,202 bytes,
  SHA-256 `f87dc1e8…b25317`)
- `artifacts/mobile/RESQNET-Citizen-Live-0.1.0-debug-testing-2026-11-03.apk` (178,665,440 bytes,
  SHA-256 `f1c52e99…580122`)

**Important:** the `…-debug-testing-2026-11-03.apk` build predates the chrome-client fix and
crashes when the globe is opened. It was kept, not deleted, but it is superseded by
`RESQNET-Citizen-Live-DashboardDirect-2026-11-03-debug.apk` for any demo or installation.

No release signing credentials exist in the repository, and none were invented.

---

## 7. Verification runs

| Check | Command | Result |
| --- | --- | --- |
| Static analysis | `flutter analyze` (3.35.7) | `No issues found!` |
| Full Flutter suite | `flutter test` (3.35.7) | 168 passed |
| Backend regression, focus set | events, api, incidents_mine, incident_evidence, public_projection, incident_compat | 61 passed |
| Backend regression, hardening set | hardening, demo_session, transaction_reliability | 37 passed |
| Live APK build | `flutter build apk --debug --flavor live` | Success |
| Install | `adb install -r` | Success |
| Emulator walkthrough | Manual taps + screenshots | All steps above observed |
| Crash log | `adb logcat -b crash -d` | Empty |

The Flutter suite includes the guest-access group added for this task: guest browsing of
dashboard/events/globe, the Report prompt followed by sign-in that returns the user to the
requested tab, the public-browse link, and hazard-filter behaviour with its empty state.

### 7.1 Test-harness note

Widget tests use the Ahem test font, which is much wider than real fonts, so dashboard sections
below the fold are reported as offstage even though they exist in the element tree. Tests scroll
to the target before asserting or tapping. This is a test-metric artifact; on the emulator the
sections are visible and tappable as expected.

---

## 8. Constraints respected

| Constraint | Status |
| --- | --- |
| No database reset or record modification | Respected — read-only use of the public API |
| No migrations reapplied | Respected |
| Backend security unchanged | Respected |
| Authentication kept on protected APIs | Respected |
| No existing artifacts deleted | Respected — new APK and screenshot directory only |
| No secrets exposed | Respected — no credentials entered or logged |
| No unrelated applications modified | Respected — Main Website and Rescue Dashboard untouched |
| Analyze and full test suite run | Respected |
| Relevant backend tests run | Respected |
| Unverified behaviour reported | See §5.3 |

---

## 9. Remaining limitations

1. The APK is debug-signed; release signing is still not configured.
2. Signed-in flows (report submission, My Reports, evidence) were not executed on the emulator.
3. The globe snapshot is capped at 100 official events by design; the dashboard summary shows the
   full public count. The globe banner states the capped number, not a total.
4. The removed chrome client means blocked-popup and denied-permission notices are no longer
   surfaced on Android; enforcement is unchanged.
5. Physical-device installation and acceptance testing remain impossible with the hardware
   available in this environment.
6. No live provider data was fabricated; all counts shown came from the running backend.

---

## 10. Next steps

1. Use `RESQNET-Citizen-Live-DashboardDirect-2026-11-03-debug.apk` for demos; retire the earlier
   `…-debug-testing-2026-11-03.apk` from demo use.
2. If signed-in acceptance is required, run it with a dedicated test account against a disposable
   database rather than the shared local database.
3. Configure release signing outside the repository before producing any distribution build.
