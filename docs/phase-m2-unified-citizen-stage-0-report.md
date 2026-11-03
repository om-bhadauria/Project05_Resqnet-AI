# Phase M2 — Unified Citizen App, Stage 0 Report

Status: **Stage 0 complete. Stage 1 not started.** Awaiting explicit approval.

- Date: 2026-11-03
- Repository: `E:\project\RESQNET-AI`
- Input baseline: `docs/phase-m2-unified-citizen-globe-integration-audit.md`
- Approved architecture: **Approach B** — reuse the existing MapLibre GL JS 6.16.0 globe as a renderer-only web module, embedded by the Flutter Citizen app through a WebView.
- Toolchain used: Flutter 3.35.7 / Dart 3.9.2 at `C:\Users\ombha\develop\flutter-3.35.7`; Node/Vite in `apps/main-web`.

This report records only what was built and verified in this stage. Statements about Android/WebView
runtime behavior, device performance, or visual appearance are explicitly **not** made: no Android
device was connected and the in-app browser had no visible viewport for screenshots.

---

## 1. Outcome

Stage 0 delivered three separable results:

1. **One primary Citizen application entrypoint** (`lib/main.dart`, package `com.resqnet.citizen`) that
   selects Live or Demo at build time, sharing the existing session manager, five-tab shell, event and
   incident reads, and report submission. Demo is opt-in, visibly labelled, network-blocked in Dart, and
   removable at manifest level by the `demoDebug` flavor.
2. **A renderer-only globe module** extracted from the existing Main Website MapLibre implementation and
   independently buildable as `apps/main-web/dist-globe/` (`npm run build:globe`).
3. **A typed, validated, versioned bridge** implemented on both sides (TypeScript module and Dart host),
   carrying public event/incident data and user interaction events only — never credentials and never an
   authenticated endpoint.

Nothing was wired into the Flutter UI yet. That is Stage 1 and requires a new WebView dependency
(see §9), which has **not** been installed.

---

## 2. Architecture changes

### 2.1 Unified application foundation

| Concern | Stage 0 state |
|---|---|
| Primary package | `com.resqnet.citizen` (Live), `android/app/build.gradle.kts` |
| Demo package | `com.resqnet.citizen.demo`, secondary flavor only |
| Entry points | `lib/main.dart` (unified), `lib/main_live.dart` and `lib/main_demo.dart` are thin wrappers kept for the existing flavors |
| Mode selection | `--dart-define=RESQNET_APP_MODE=demo`; default is `live`; unknown values throw instead of silently falling back |
| Authenticated path | Live still wraps the shell in `AuthGate`; secure storage, expiry, and 401 clearing are unchanged |
| Demo path | `runDemoApp()` uses `SimulatedReportGateway` + `InMemorySessionStore`, entering `NetworkGuard` demo mode and showing a persistent “DEMO MODE — NOT LIVE” banner above every tab |
| Network safety | `NetworkGuard.assertNetworkAllowed()` is checked inside `ApiClient` before the transport; the optional `demoDebug` manifest removes `INTERNET` and forces cleartext off |
| Navigation | Five existing destinations unchanged: Home, Events, Report, My Reports, Profile (lazy `IndexedStack`) |
| Reporting | Existing form, validation, submission, duplicate/reference handling, and status navigation unchanged |

Demo is therefore preserved as an **explicit in-app simulation/QA mode**, not deleted and not copied over
the Live entrypoint.

### 2.2 Globe extraction

The module reuses the real implementation rather than reimplementing it:

- `GeospatialMap` (MapLibre GL JS, `projection="globe"`, `setProjection({type:"globe"})`).
- Basemaps from `src/lib/geospatial.ts`: OSM streets, NASA GIBS Blue Marble reference composite, and
  OSM + AWS Terrain (Mapzen Terrarium) relief shading.
- TerraDraw AOI tools (rectangle, polygon, edit, clear) with the existing AOI scope disclaimer.
- The existing marker, cluster, incident-icon, selection, and map-failure paths.
- `onReady` / `onFailure` / `onSelect` / `onSelectIncident` / `onLocationPick` callbacks.

Separation is enforced by construction: the module has no `fetch`, no API client, no router, no session,
no auth, and no submission code. It owns rendering, basemap/AOI controls, and interaction callbacks only.
Main Website pages do not pass the additive `incidents`, `onSelectIncident`, or `onLocationPick` props, so
their behavior is unchanged (context menu/long-press has no effect when no handler is supplied).

AOI remains local rendering context. The six approved Stage 0 message types have no AOI message, so AOI
geometry is deliberately **not** sent to the host yet; the module keeps the existing disclaimer that AOI is
not saved, sent, or treated as analysis.

### 2.3 Communication topology

```
Flutter (auth, API, session)  --public_events_snapshot-->  Globe module (render, AOI, selection)
Flutter (native channel)      <--globe_ready / request_public_events /
                                 select_event / select_incident /
                                 select_location / globe_error--
```

- Transport on Android is intended to be a named JavaScript channel; the module calls
  `window.ResqnetGlobeHost.postMessage(raw)` and exposes `window.__resqnetGlobeReceiveV1(raw)`.
- A trusted-parent-iframe transport exists for desktop/testing and accepts only a concrete HTTPS origin
  (rejects `*`, `null`, `http:`, opaque origins, and source mismatches).
- Flutter remains the only component that talks to the backend.

---

## 3. Files created or modified

The repository has no commit baseline, so this list reflects Stage 0 work rather than a `git diff`.

### Web — created

| File | Purpose |
|---|---|
| `apps/main-web/src/globe-module/contract.ts` | Protocol v1 types, strict parsers, limits, credential scan, coordinate/enum/ID validation, duplicate rejection |
| `apps/main-web/src/globe-module/mapping.ts` | Pure mapping of validated records to existing marker models; rejected reports excluded |
| `apps/main-web/src/globe-module/webgl.ts` | Honest WebGL capability detection; no flat-map fallback |
| `apps/main-web/src/globe-module/bridge.ts` | Validating bridge: emits only contract-valid messages, dispatches only valid inbound messages, `dispose` |
| `apps/main-web/src/globe-module/windowTransport.ts` | Native-channel path and exact-HTTPS-origin parent-frame path |
| `apps/main-web/src/globe-module/GlobeModule.tsx` | Renderer-only React surface: globe, basemaps, AOI toolbar, legend/counts, disclaimers, ready/error emission, one-shot `request_public_events`, selection fly-to |
| `apps/main-web/src/globe-module/globe-module.css` | Self-contained tokens, full-bleed map, toolbar, legend, popup |
| `apps/main-web/src/globe-module/index.ts` | Public re-exports |
| `apps/main-web/globe-webview/index.html` | Standalone document root, `viewport-fit=cover`, module script |
| `apps/main-web/globe-webview/main.tsx` | Standalone boot: transport, bridge in state, revision guard, global receiver, cleanup |
| `apps/main-web/vite.globe.config.ts` | Independent build: root `globe-webview`, `base: "./"`, ES2020, outDir `dist-globe` |
| `apps/main-web/src/globe-module.test.mjs` | 11 contract/mapping/bridge/transport/WebGL tests |

### Web — modified

| File | Change |
|---|---|
| `apps/main-web/src/components/GeospatialMap.tsx` | Additive incident layer/selection, optional location pick, ready/failure callbacks; existing props and Main Website call sites unchanged |
| `apps/main-web/src/components/geospatialMapIcons.ts` | Restored the referenced `clusterSize` helper and added incident marker/icon factory |
| `apps/main-web/src/test/entry.ts` | Export the new pure modules for the Node test suite |
| `apps/main-web/package.json` | Added `dev:globe`, `test:globe`, `build:globe`; included the globe test in `test`. **No dependency added or changed.** |
| `apps/main-web/tsconfig.json` | Include `globe-webview` in typecheck |

### Flutter — created

| File | Purpose |
|---|---|
| `apps/citizen-mobile/lib/globe/globe_contract.dart` | Dart mirror of the protocol: sealed module messages, host snapshot, strict key/credential/value validation |
| `apps/citizen-mobile/lib/globe/globe_snapshot.dart` | Builds a capped, normalized public snapshot from existing models; skips unusable/rejected records instead of inventing locations |
| `apps/citizen-mobile/lib/globe/globe_bridge.dart` | Validating inbound dispatch, outbound serialization, rejection callback, dispose |
| `apps/citizen-mobile/test/globe_contract_test.dart` | Contract, coordinate, credential, snapshot, duplicate, and serialization tests |
| `apps/citizen-mobile/test/globe_bridge_test.dart` | Dispatch/rejection, credential-free output, malformed input, dispose tests |

### Flutter — modified (Task 1 foundation)

| File | Change |
|---|---|
| `lib/core/app_mode.dart` | Strict `live`/`demo` mode resolution |
| `lib/core/network_guard.dart` | Process-wide demo network block, fail-closed at the API client boundary |
| `lib/main.dart` | Unified entrypoint (`runLiveApp` / `runDemoApp`) |
| `lib/main_live.dart`, `lib/main_demo.dart` | Thin wrappers for the existing flavor entrypoints |
| `lib/demo_app.dart` | `SimulatedReportGateway` factory and in-memory session for Demo |
| `lib/app/app.dart` | Mode-aware wiring, `NetworkGuard`, Demo bypass of `AuthGate`, repositories unchanged |
| `lib/app/app_shell.dart` | Persistent Demo banner above all tabs |
| `lib/core/api_client.dart` | Guard check before transport |
| `android/app/build.gradle.kts` | `mode` flavor dimension, Live/Demo IDs and labels |
| `android/app/src/main/AndroidManifest.xml` | INTERNET only; no location/camera/SMS/notification permissions |
| `android/app/src/debug/AndroidManifest.xml` | Debug-only cleartext for a local API |
| `android/app/src/live/AndroidManifest.xml` | Live variant INTERNET |
| `android/app/src/demoDebug/AndroidManifest.xml` | Removes INTERNET; cleartext false |
| `android/app/src/main/res/values/strings.xml` | App name |
| `test/app_mode_test.dart`, `test/network_guard_test.dart`, `test/demo_variant_test.dart` | Mode parsing, network guard, and Demo no-HTTP regression tests |

No backend, database, migration, shared contract, rescue-dashboard, or artifact file was changed. No
dependency was added to `pubspec.yaml` or `package.json`. No APK was published or installed in this stage;
`artifacts/mobile/` still contains the previously approved Live and Demo APKs.

---

## 4. Bridge contract (protocol version 1)

Envelope for every message:

```json
{ "type": "<string>", "protocolVersion": 1, "payload": { } }
```

Strict rules, applied on both sides:

- Unknown message types, wrong versions, and unknown envelope/payload fields are rejected.
- Any key matching a credential-like name is rejected anywhere in the tree (`token`, `accessToken`,
  `refreshToken`, `idToken`, `authToken`, `bearerToken`, `authorization`, `authHeader`, `password`,
  `passwd`, `secret`, `clientSecret`, `apiKey`, `bearer`, `session`, `sessionId`, `sessionToken`, `cookie`,
  `credential(s)`, `jwt`, `privateKey`).
- IDs: 1–64 chars, `^[A-Za-z0-9][A-Za-z0-9._:-]*$`.
- Text: hazard/labels/provider/severity/risk ≤ 120, title ≤ 300, summary ≤ 500, error message ≤ 300.
- Coordinates: finite numbers, latitude ∈ [-90, 90], longitude ∈ [-180, 180]; WGS84 ordering is
  `[longitude, latitude]` inside MapLibre, but the bridge fields are explicitly named.
- Enums: freshness `current|stale|unknown`; verification
  `unverified|under_review|corroborated|verified|rejected|unknown`; error code
  `webgl_unavailable|renderer_failure|invalid_message|invalid_snapshot|assets_unavailable`.
- Limits: ≤ 500 events, ≤ 500 incidents; duplicate IDs rejected; `revision` integer 1..1,000,000,000.
- Revision guard: a snapshot whose revision is not newer than the current view is ignored.

### Module → host (exactly six types)

| Type | Payload | Emitted when |
|---|---|---|
| `globe_ready` | `{ mapLibreVersion: string ≤ 40, webgl: true }` | MapLibre reports ready |
| `request_public_events` | `{ reason: "ready" \| "refresh" }` | Once on mount; host may refresh |
| `select_event` | `{ eventId }` | Official event marker tapped |
| `select_incident` | `{ incidentId }` | Public report marker tapped |
| `select_location` | `{ latitude, longitude }` | Map context menu / long-press pick |
| `globe_error` | `{ code, message ≤ 300 }` | WebGL unavailable, renderer failure, asset failure |

### Host → module (one minimal type)

| Type | Payload | Notes |
|---|---|---|
| `public_events_snapshot` | `{ revision, events[], incidents[] }` | Public data only; no token, no URL, no endpoint, no headers |

The audit’s richer proposed contract (`init`, `setBasemaps`, `setOnline`, `viewportChanged`, `aoiChanged`,
etc.) was deliberately **not** implemented because the approved Stage 0 list is the six types above plus a
minimal data reply. Extending it is a later-stage decision, not an accidental omission.

Flutter’s snapshot builder additionally:

- skips events/incidents with missing, non-finite, or out-of-range coordinates;
- drops `rejected` reports (matching the public feed) and invalid IDs;
- normalizes unknown freshness/verification values to `unknown`;
- bounds text by runes and caps list lengths;
- preserves `isDemo` so simulated records stay labelled downstream.

---

## 5. Security assessment

### Controls implemented

| Threat | Control | Evidence |
|---|---|---|
| Credential leakage into the WebView | Credential-key rejection at every depth on both sides; the bridge has no token field; Flutter sends only public snapshot data; no token in URL, DOM, localStorage, or channel message | `contract.ts`, `globe_contract.dart`, `globe_bridge_test.dart` |
| Authenticated endpoint exposure | The module has no API client and no network calls; the host owns auth/fetch | `GlobeModule.tsx`, `main.tsx`, module tests |
| Forgery / injection via bridge | Strict type + version + key whitelist; no `eval`, no generic “invoke any method”; payloads are parsed, never executed | both contract parsers, 11 web + 15 Flutter tests |
| Invalid coordinates / numeric abuse | Finite + range checks; NaN, Infinity, strings, and out-of-range values rejected | contract tests both sides |
| Oversized or duplicate data | 500/500 caps, duplicate-ID rejection, revision bound | contract tests |
| Untrusted origin | Parent-frame transport accepts only an exact concrete HTTPS origin and matching source; rejects wildcard/opaque/http | `windowTransport` tests |
| Rejected data echoing | The module logs only the error code and JSON path, never the payload content | browser console observed 3 rejection warnings without values |
| Honest failure | No WebGL → explicit unavailable state; no flat-map masquerade; no fabricated data | `webgl.ts`, `GlobeModule` |
| Demo contacting a server | `NetworkGuard` fails closed inside `ApiClient`; Demo uses a simulated gateway; test asserts zero `HttpClient` creation; `demoDebug` removes INTERNET | `demo_variant_test.dart` |
| Permissions | No location, camera, SMS, or notification permission requested or implemented | manifests |

### Residual risks / Stage 1 requirements

- **WebView runtime hardening is not done yet.** Stage 1 must load only bundled assets from a controlled
  HTTPS origin, disable file access, block remote navigation, keep mixed content off, and avoid enabling
  JavaScript bridges on any page other than the bundled globe document.
- **`file://` is expected to fail** for ES modules and the MapLibre module worker on Android; the build uses
  relative asset URLs (`base: "./"`) so it can be served by `WebViewAssetLoader`. This has **not** been
  tested on a device.
- The standalone bundle currently carries no Content-Security-Policy header; the embedding stage should add
  an equivalent restriction appropriate to the loader.
- WebGL availability, memory use, cold-start time, and touch latency on real devices are **unmeasured**.
  The bundle is dominated by MapLibre (≈1.5 MB JS + ≈519 kB worker before gzip); no performance claim is made.
- The bridge protects message shape, not host policy. Flutter must still decide what is public, apply
  authorization, and never forward operational data that the public contract withholds.

---

## 6. Verification results

All commands were run on 2026-11-03 against the final working tree.

| Check | Command | Result |
|---|---|---|
| Flutter analyze | `flutter analyze` (in `apps/citizen-mobile`) | `No issues found!` |
| Flutter tests | `flutter test` | **96 passed**, 0 failed (includes 15 globe contract/bridge tests) |
| Globe tests only | `flutter test test/globe_contract_test.dart test/globe_bridge_test.dart` | **15 passed** |
| Main Website tests | `npm test` (in `apps/main-web`) | **246 passed**, 0 failed (includes 11 globe tests) |
| Globe module tests | `npm run test:globe` | **11 passed** |
| Main Website build | `npm run build` | typecheck clean; Vite build succeeded |
| Globe module build | `npm run build:globe` | typecheck clean; `dist-globe/index.html` + 3 assets produced |
| Browser smoke test | served `dist-globe` over `127.0.0.1:8137`, injected native channel | see below |

Final globe bundle: `dist-globe/index.html`, `assets/index-_oDj8sp4.js` (1,498.97 kB), 
`assets/index-CYKd9MGo.css` (75.74 kB), `assets/maplibre-gl-worker-CMkqA50c.mjs` (519.37 kB).

Browser evidence (no screenshot: the in-app browser had no visible viewport):

- MapLibre canvas present; globe controls, basemap toolbar, AOI toolbar, legend, and disclaimers rendered.
- No console errors or warnings before interaction.
- On boot the module emitted
  `{"type":"request_public_events","protocolVersion":1,"payload":{"reason":"ready"}}`.
- A valid snapshot (2 events, 2 incidents) was accepted; legend showed **2** official events and **2**
  public reports, with correct singular wording for one unverified / one demo record.
- The following were rejected (`false`) and the legend did not change:
  unknown type, credential field (`token`), out-of-range latitude (91), and non-JSON input.
- Console contained exactly the expected rejection warnings with code + path only (no payload echo).
- A snapshot with an older revision was ignored; the displayed counts remained unchanged.

Deterministic unit tests also cover Flutter navigation regression, report submission, duplicate handling,
session expiry/401, Demo no-network behavior, and mode parsing.

---

## 7. Preserved functionality (Live)

- Home, Events, Report, My Reports, Profile, and the five-tab navigation model.
- Existing login, splash, `AuthGate`, secure session storage, expiry, and 401 handling.
- Existing incident form, validation, submission, duplicate/reference handling, and status navigation.
- Existing API base URL resolution and debug-only cleartext allowance.
- Existing Live/Demo flavors, package IDs, and Android hardening.
- Existing APKs in `artifacts/mobile/` were not deleted or overwritten; no new APK was published.

Main Website behavior is preserved: the globe module is a separate entrypoint, and additive renderer props
are unused by existing pages. The full 246-test suite and production build are green.

---

## 8. Boundaries honored

- No backend API contract, database, migration, or shared-contract change.
- No Main Website behavior change; existing pages were not rewired.
- No GPS, camera, SOS, push notification, or evidence-upload implementation.
- No invented My Reports endpoint or screen behavior.
- No dependency added to `pubspec.yaml` or `package.json`.
- No new secret, provider, or production workflow enabled.
- No APK/artifact deletion, no installation, no deployment.
- No claim of physical-device, WebView-runtime, performance, or screenshot verification.

---

## 9. Remaining blockers and exact next stage

### Blockers

1. **No connected Android device** (`adb devices` returned an empty list), so WebView loading, WebGL,
   touch interaction, and performance are unverified on hardware.
2. **No WebView package is installed.** `webview_flutter` is absent from `pubspec.yaml`. Stage 1 requires
   one because Flutter cannot embed the module without a WebView host. This needs explicit approval before
   installation, including the exact pinned version chosen for Dart 3.9.2.
3. **Asset delivery strategy must be proven on device.** The expected approach is to ship `dist-globe` as
   bundled Flutter assets and load it through `WebViewAssetLoader` (HTTPS origin) so ES modules and the
   MapLibre worker load; direct `file://` loading is not expected to work.

### Exact Stage 1 scope (not started)

1. Obtain approval for the WebView dependency (and only the minimal transitive platform package required
   for `WebViewAssetLoader`), pinned and justified; verify `flutter analyze`/tests after adding it.
2. Bundle the built globe into the app as assets and load it from a controlled HTTPS origin with file
   access disabled, remote navigation blocked, mixed content off, and JavaScript enabled only for that
   document.
3. Add the Globe surface to the existing navigation without changing the five-tab model until approved;
   Live fetches public events/incidents natively and sends snapshots; Demo sends only simulated, labelled
   data and remains network-blocked.
4. Wire the six module messages: `globe_ready` → ready state; `request_public_events` → native refresh;
   `select_event` / `select_incident` → native detail; `select_location` → pending report prefill (no
   auto-submit); `globe_error` → honest UI state.
5. Add tests for the platform glue with an injected channel abstraction, plus device/emulator verification
   of asset loading, bridge round-trip, WebGL failure state, and navigation lockdown.

No Stage 1 code or dependency has been started. Stop here pending explicit approval.
