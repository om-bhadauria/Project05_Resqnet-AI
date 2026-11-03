# Phase M2 · Unified Citizen App · Stage 1 Report
## Flutter 3D Globe WebView Integration

Date: 2026-11-03
Status: implementation complete; **runtime Android verification not performed** (no Android device or emulator available).
Scope: Stage 1 only. Stage 2 was not started.

---

## 1. Summary

The renderer-only MapLibre globe module (Stage 0) is now embedded in the unified
Citizen App (`com.resqnet.citizen`) through a locked-down Android WebView.
Flutter keeps authentication, API access, secure session storage, navigation
and reporting. The WebView renders the globe and emits validated contract
messages only.

Implemented:

- pinned `webview_flutter` integration with a native asset interceptor;
- strict, bidirectional Stage 0 protocol v1 bridge;
- public event/incident snapshot delivery from existing backend endpoints;
- official event selection → native event detail;
- public incident selection → existing native public status screen;
- location selection → confirmation sheet → report-form prefill (no automatic
  submission);
- native renderer failure/retry state, readiness timeout and honest fallbacks.

No backend, database schema, shared contract or Main Website source was changed.
Live and Demo flavor configuration is unchanged. No GPS, camera, SOS, push
notification or offline queue was added.

---

## 2. Dependency and toolchain

| Item | Value |
| --- | --- |
| Flutter | 3.35.7 (Dart 3.9.2) at `C:\Users\ombha\develop\flutter-3.35.7` |
| `webview_flutter` | **4.13.1** (direct, approved; requires Flutter ≥ 3.32) |
| `webview_flutter_android` | **4.12.0** (direct; requires Flutter ≥ 3.35) |
| `webview_flutter_platform_interface` | 2.15.1 (transitive) |
| `webview_flutter_wkwebview` | 3.25.0 (transitive; iOS not supported by this host) |

Only the two approved direct dependencies were added. Nothing else was upgraded.
No dependency was added for asset loading; no `androidx.webkit` or
`WebViewAssetLoader` dependency is used.

Flutter 3.47.8 remains blocked by Windows Smart App Control; the side-by-side
3.35.7 SDK is the working toolchain.

---

## 3. Files changed or created (Stage 1)

Flutter — new:

- `apps/citizen-mobile/lib/globe/globe_contract.dart`
- `apps/citizen-mobile/lib/globe/globe_bridge.dart`
- `apps/citizen-mobile/lib/globe/globe_snapshot.dart`
- `apps/citizen-mobile/lib/globe/globe_location.dart`
- `apps/citizen-mobile/lib/globe/globe_session.dart`
- `apps/citizen-mobile/lib/globe/globe_web_host.dart`
- `apps/citizen-mobile/lib/features/globe/globe_screen.dart`
- `apps/citizen-mobile/lib/features/events/event_detail_screen.dart`

Flutter — modified:

- `apps/citizen-mobile/lib/app/app.dart` — injectable `GlobeWebHostFactory`
  (defaults to the Android implementation).
- `apps/citizen-mobile/lib/app/app_shell.dart` — globe route, pending report
  location notifier, event-detail navigation, host-factory forwarding.
- `apps/citizen-mobile/lib/features/home/home_screen.dart` — globe quick action.
- `apps/citizen-mobile/lib/features/reporting/incident_report_screen.dart` —
  validated coordinate prefill, replacement confirmation, notice clearing.
- `apps/citizen-mobile/pubspec.yaml`, `pubspec.lock` — pinned WebView packages
  and bundled globe assets.
- `apps/citizen-mobile/analysis_options.yaml` — analyzer excludes `build/**`
  and `android/**` (Android/Kotlin is therefore not checked by `flutter analyze`).

Android — new:

- `apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt`
- `apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/MainActivity.kt`
  (modified: creates/attaches/detaches the host)

Assets and tooling — new:

- `apps/citizen-mobile/assets/globe/index.html`
- `apps/citizen-mobile/assets/globe/assets/index-_oDj8sp4.js`
- `apps/citizen-mobile/assets/globe/assets/index-CYKd9MGo.css`
- `apps/citizen-mobile/assets/globe/assets/maplibre-gl-worker-CMkqA50c.mjs`
- `apps/citizen-mobile/tool/sync_globe_assets.sh` (vendors `dist-globe` into the
  APK asset bundle; refuses unexpected destinations)

Tests — new:

- `apps/citizen-mobile/test/globe_contract_test.dart`
- `apps/citizen-mobile/test/globe_bridge_test.dart`
- `apps/citizen-mobile/test/globe_session_test.dart`
- `apps/citizen-mobile/test/globe_screen_test.dart`
- `apps/citizen-mobile/test/event_detail_test.dart`
- `apps/citizen-mobile/test/report_prefill_test.dart`

Tests — modified:

- `apps/citizen-mobile/test/app_shell_test.dart` (globe E2E flows)
- `apps/citizen-mobile/test/support/fakes.dart` (event detail fake, shared
  globe host fake, host-factory seam)

---

## 4. Asset loading and WebView security design

### 4.1 Local asset origin without `file://`

The page is served from `https://appassets.androidplatform.net/globe/index.html`.
`GlobeWebViewHost` installs a custom `WebViewClient.shouldInterceptRequest` that
maps only `/globe/...` to `flutter_assets/assets/globe/...` inside the APK and
returns the bytes with an explicit MIME type. ES modules and the MapLibre
worker therefore load under a normal secure HTTPS-style origin; `file://` is
never used.

Why not `WebViewAssetLoader`: the requirement allows a compatible supported
approach. `androidx.webkit` is not merged into this app, and adding it was not
approved. The custom interceptor uses only public `android.webkit` APIs and
performs the same origin mapping.

Rejections in the interceptor:

- any `https://appassets.androidplatform.net` path outside `/globe/` → 404;
- path traversal (`..`), backslashes, leading `/`, unsafe characters, or paths
  over 200 characters → 404;
- missing asset → 404 with no-store;
- cache headers `no-cache` and `X-Content-Type-Options: nosniff`;
- non-globe documents are blocked from becoming the main frame.

### 4.2 Locked-down WebView settings

`configure()` runs after the plugin creates the controller and sets:

- JavaScript enabled (required by MapLibre) and DOM storage enabled;
- file access, content access and file-URL access disabled;
- geolocation disabled;
- popups / multiple windows disabled; `onCreateWindow` returns false and is
  reported;
- permission requests denied and reported;
- mixed content never allowed;
- downloads ignored; no file chooser;
- cookies and third-party cookies disabled;
- fixed dark background, no scrollbars.

Navigation policy: only the globe document on the asset origin may occupy the
main frame. Every other main-frame navigation is blocked. External tile and
imagery requests remain ordinary subresources and cannot script the page.

### 4.3 Plugin interaction boundary

The host attaches to the plugin-created `WebView` through the public
`WebViewFlutterAndroidExternalApi.getWebView(FlutterEngine, long)` API and the
controller's `webViewIdentifier`. `setPlatformNavigationDelegate` is never
called, so the plugin does not replace our `WebViewClient`. The plugin's
`WebChromeClient` and its window-opening flags are set during controller
creation and are deliberately overridden afterwards by `configure()`.

This is verified against the pinned plugin sources, but it is an internal
plugin ordering dependency: upgrading `webview_flutter_android` requires
re-checking that `configure()` still runs last.

### 4.4 Data boundary

- The JavaScript channel `ResqnetGlobeHost` is page-wide and accepts only
  strings; every inbound string is validated by the Flutter contract parser.
- The host sends to `window.__resqnetGlobeReceiveV1(serialized)` via
  `runJavaScript`, after the Flutter side has serialized a validated snapshot.
- No bearer token, authorization header, email, password, private incident
  field, reporter identity or exact citizen location is ever sent into the
  WebView. Only the public snapshot (official events + public incidents) is
  sent.
- Because the document is static, local and navigation-locked, the page-wide
  channel is acceptable in this stage. A hostile script would still have to
  pass contract validation, and it has no credential to steal.

---

## 5. Message flow (protocol v1)

Module → host (validated in Flutter):

| Type | Handling |
| --- | --- |
| `globe_ready` | marks readiness (version `6.16.0`, `webgl` flag); no data assumed |
| `request_public_events` | fetches `GET /events` and `GET /incidents`, builds snapshot |
| `select_event` | opens native event detail for the official event ID |
| `select_incident` | opens the existing native public incident status screen |
| `select_location` | confirmation sheet, then report-tab prefill |
| `globe_error` | shows a native, non-destructive error notice |

Host → module:

| Type | Content |
| --- | --- |
| `public_events_snapshot` | revision-guarded, capped public snapshot: official events and public incidents only |

Validation rules: strict envelope (type, `protocolVersion: 1`, object payload),
per-type required fields, ID/coordinate/text caps, 500 events / 500 incidents,
credential-like key rejection (`token`, `authorization`, `password`, `secret`,
`cookie`, `api_key`, `access_token`, `refresh_token`, `bearer`, email shapes),
and rejection of unknown/malformed messages with a safe notice.

The snapshot is only sent after a valid request and only with data the existing
public API already exposes. Official events and operational incidents remain
separate lists and separate selection paths.

---

## 6. Implemented interactions

1. **Load and readiness** — globe page loads from the asset origin; the ready
   badge appears only after a valid `globe_ready`; a 25 s timeout produces an
   honest failure with retry.
2. **Public data request** — `request_public_events` triggers the existing
   event and incident repositories (no new endpoints).
3. **Snapshot delivery** — validated, capped public snapshot sent to the
   module; partial failures send only available data with an explicit notice;
   both feeds failing sends nothing and shows a notice.
4. **Official event selection** — opens native `EventDetailScreen`, which shows
   provenance, freshness, coordinates, source attribution and the
   not-an-evacuation-order disclaimer.
5. **Public incident selection** — opens the existing native public status
   screen (the supported detail experience).
6. **Location selection** — bottom-sheet confirmation, then prefill of the
   existing report form at 5 decimal places. Existing coordinates are never
   overwritten silently; a keep/replace dialog is shown. Prefill never submits.
7. **Renderer errors** — native load/HTTP/renderer-crash events show a native
   fallback with retry; retry disposes the failed host and rebuilds it.

Preserved: authentication gate, secure session storage, citizen submission and
duplicate handling, Events screen, My Reports limitations (still no
user-history endpoint), Profile/navigation, Live default and labelled Demo.
The globe is Live-only in this stage; Demo shows a labelled unavailable state
and creates no WebView.

---

## 7. Verification results (run separately)

### 7.1 `flutter analyze`

Command (in `apps/citizen-mobile`):

```
flutter analyze
```

Result: **No issues found!** (5.6 s)

Note: `analysis_options.yaml` excludes `android/**`, so Kotlin code is not
covered by this command; it is compiled by Gradle in the APK builds.

### 7.2 Full Flutter test suite

Command:

```
flutter test
```

Result: **126 tests passed, 0 failed** (22 s).

Coverage added for: load and readiness, strict contract validation, malformed
and credential-bearing rejection, snapshot delivery and caps, event/incident
selection routing, location confirmation, report prefill, renderer error and
retry, readiness timeout, Demo unavailability, event detail provenance/404/
retry, and shell-level globe → event / globe → report flows. No existing test
was removed.

### 7.3 Globe module tests

Command (in `apps/main-web`):

```
npm run test:globe
```

Result: **11 tests passed, 0 failed** (322 ms).

### 7.4 Main Website normal build

Command:

```
npm run build
```

Result: **success** — typecheck clean; 83 modules transformed; `dist/`
written. Main Website route/source behaviour was not changed.

### 7.5 Globe module build

Command:

```
npm run build:globe
```

Result: **success** — typecheck clean; 47 modules transformed; `dist-globe/`
rewritten with relative asset URLs.

Bundled Flutter assets were compared byte-for-byte against the fresh build:

```
96c8b47fa020dbbcb90c9b0920613b74a019d06d98204c9f2e3ac48a7f1660ec  index.html
aff28ce5c8caf28f52a1ea42bbb38f06b54e4f6dddc94a71e4511ae482c18e16  assets/index-CYKd9MGo.css
38b05b24220e597f6c0e6a31fce828897a7e791e638d6d8bb44719176fc2add3  assets/index-_oDj8sp4.js
0bf06492bdb7ba3d4132b78e435621bfba60d5250967991c02b1a73affea8cd5  assets/maplibre-gl-worker-CMkqA50c.mjs
```

`cmp` reported all four files identical between `apps/main-web/dist-globe` and
`apps/citizen-mobile/assets/globe`.

### 7.6 APK builds (final source state)

```
flutter build apk --debug --flavor live    -> success (122 s)
flutter build apk --debug --flavor demo    -> success (27 s)
```

| APK | Size | SHA-256 |
| --- | --- | --- |
| `apps/citizen-mobile/build/app/outputs/flutter-apk/app-live-debug.apk` | 178,662,895 B | `a4db69301e4858144f183243a887b53937a43757e3da078c7fe68a83ee538770` |
| `apps/citizen-mobile/build/app/outputs/flutter-apk/app-demo-debug.apk` | 178,662,895 B | `c2581644181a67dc03e7211ef4041ec5e993ebff1fd04eb37b0594fd97421724` |

The Live APK contains the four globe assets under
`assets/flutter_assets/assets/globe/` and 11 dex entries. Existing
`artifacts/mobile` APKs were not deleted or replaced.

An earlier Stage 1 Live build also logged non-fatal Gradle/Kotlin
incremental-cache closing warnings (`source-to-output.tab`, differing base
roots) while still producing a valid APK; the final rebuilds above completed
with exit success.

---

## 8. Android WebView / WebGL verification

**Not verified on a device or emulator.**

`flutter devices` reports only Windows, Chrome and Edge. There is no connected
Android device or running emulator, so this report does not claim that
MapLibre rendered, that WebGL initialised, that tiles loaded, or that the
gestures worked on Android. What is proven is: the Kotlin client compiles into
the APK, the security configuration is exercised by unit/widget tests against
the bridge and screen contracts, and the bundle is packaged correctly.

---

## 9. Known limitations

- Runtime WebView/WebGL behaviour and real globe interaction remain unverified
  until an Android device or emulator is available.
- The globe is Android-only; other platforms show a native "Android only"
  message rather than a blank view.
- The globe is disabled in Demo mode (labelled); it creates no WebView.
- Map tiles and imagery require network access; no offline map is included
  (out of scope for this stage).
- `WebViewAssetLoader` was not used; asset serving relies on the custom
  interceptor described above.
- The JS message channel is page-wide. Security depends on the navigation
  lockdown and the fact that the document is a static, reviewed local bundle.
- `configure()` depends on running after the plugin's controller setup; plugin
  upgrades must re-verify that ordering.
- Kotlin is not covered by `flutter analyze` because `android/**` is excluded.
- Public incidents intentionally open the existing public status screen, not a
  new incident detail experience.
- My Reports remains explicitly not user-history-backed (no backend endpoint).

---

## 10. Remaining work before final APK testing

1. Install the Live debug APK on a real Android device or emulator with WebView
   and hardware acceleration.
2. Verify the page loads from the asset origin (no `file://`, no external main
   frame), MapLibre/WebGL initialises, and basemap tiles render.
3. Verify `globe_ready`, public snapshot delivery against a live or isolated
   backend, event detail, incident status, and location → report prefill,
   including cancellation and replacement confirmation.
4. Verify renderer failure and retry (including airplane-mode / offline), the
   25 s readiness timeout, and back navigation without losing session state.
5. Verify the Demo APK still shows the labelled Demo banner and the labelled
   globe-unavailable state.
6. Inspect the WebView (e.g. remote debugging) to confirm no token, session or
   private record is present in JavaScript.
7. Only after those checks, proceed to final APK acceptance testing.

---

## 11. Scope confirmation

- Backend APIs and database schema: unchanged.
- Main Website existing globe behaviour: unchanged.
- Live/Demo flavor configuration: retained.
- GPS, camera, SOS, push notifications, offline queue: not added.
- Existing tests: none removed.
- APKs, artifacts, reports and user data: not deleted.
- Secrets: no environment file was read, printed or copied.
- Stage 2: not started.

Awaiting review before any further stage.
