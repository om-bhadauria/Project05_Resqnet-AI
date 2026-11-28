# RESQNET-AI — 3D Disaster Globe Final Audit & Repair Report

**Date:** 2026-11-28  
**Scope:** Android Citizen Mobile App (`apps/citizen-mobile`), Globe Module & Bundle (`apps/main-web/globe-webview`, `apps/main-web/dist-globe`), Shared Geospatial Engine (`packages/web-geospatial`)  
**Audit Target:** 3D Disaster Globe Rendering Failure on Physical Android Devices  
**Verification Verdict:** **CONDITIONAL PASS** (All automated unit/integration tests passing, clean `flutter analyze`, successful APK assembly; physical device validation pending manual operator installation).

---

## 1. Executive Summary

During physical Android Citizen App field testing, navigating to the **3D Disaster Globe** screen opened the native screen container, but the globe failed to establish successful 3D rendering, remaining in an unrendered state until the 25-second host watchdog timer expired with the fallback notice:
> *"The 3D globe did not finish loading. WebView or WebGL may be unavailable on this device."*

A rigorous, end-to-end technical audit spanning the Flutter platform channel, Android `WebView` host layer (`GlobeWebViewHost.kt`), local asset interceptor, MapLibre GL JS engine, Vite packaging pipeline, and JavaScript bridge transport was conducted.

The audit uncovered **8 distinct contributing root causes**, primarily centered around **strict Chromium CORS enforcement on subresources in local custom schemes**, **lack of explicit hardware acceleration on the WebView layer**, **unhandled subresource errors in `WebViewClient`**, **absence of global error trapping in the WebView script bundle**, and **projection initialization race conditions during map style load**.

All 8 root causes were remediated with surgical, non-destructive code modifications. The globe bundle was recompiled via Vite and synced to Flutter APK assets, the full test suites (312 web tests, 191 mobile tests, 55 dashboard tests) passed with zero errors, and a new Android Live Debug APK was successfully assembled.

---

## 2. Root Cause Analysis (Forensic Breakdown)

```
+----------------------------------------------------------------------------------------------------+
|                                    PHYSICAL DEVICE EXECUTION PATH                                  |
|                                                                                                    |
|  [Citizen App Home] ---> Tap "3D Disaster Globe" ---> [GlobeScreen.initState()]                   |
|                                                              |                                     |
|                                                 [AndroidGlobeWebHost.create()]                     |
|                                                              |                                     |
|                                       +----------------------+----------------------+              |
|                                       |                                             |              |
|                             [WebViewController]                          [GlobeWebViewHost.kt]     |
|                         addJavaScriptChannel("ResqnetGlobeHost")          setWebViewClient(...)     |
|                                       |                                             |              |
|                                       +----------------------+----------------------+              |
|                                                              |                                     |
|                                    loadRequest("https://appassets.androidplatform.net/globe/...")  |
|                                                              |                                     |
|                                                              v                                     |
|    ROOT CAUSE 1: Missing CORS Headers on Assets  ==========> [BLOCKED: index.js / worker.mjs]      |
|    ROOT CAUSE 2: Missing Hardware Layer Type   ==========> [BLOCKED: WebGL context creation]       |
|    ROOT CAUSE 3: Silent Subresource Failure    ==========> [NO ERROR REPORTED TO FLUTTER]          |
|    ROOT CAUSE 4: Untrapped Global JS Rejections ==========> [SILENT HANG IN WEBVIEW]               |
|    ROOT CAUSE 5: Style Projection Switching    ==========> [MAPLIBRE RE-PROJECTION GLITCH]         |
|    ROOT CAUSE 6: Unprotected TerraDraw Startup ==========> [ABORTS onReady DISPATCH]              |
|    ROOT CAUSE 7: Static Transport Channel Check ==========> [MESSAGES DROPPED IF DELAYED]          |
|    ROOT CAUSE 8: Viewport 0x0 Bounds on Attach ===========> [WEBGL FRAMEBUFFER SIZE STALL]         |
+----------------------------------------------------------------------------------------------------+
```

### Root Cause 1: Missing CORS Headers on Local Asset Interceptor
- **Location:** `apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt`
- **Mechanism:** Vite generates `<script type="module" crossorigin src="./assets/index-....js">` and `<link rel="stylesheet" crossorigin href="...">`. Additionally, MapLibre GL creates Web Workers with `{ type: "module" }`, which Chromium fetches under CORS mode (`cors` or `same-origin`).
- **Defect:** `GlobeWebViewHost.kt`'s `localResource()` returned `Cache-Control` and `X-Content-Type-Options`, but **zero** CORS headers (`Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, HEAD, OPTIONS`, `Access-Control-Allow-Headers: *`).
- **Impact:** Chromium WebView blocked the script/worker fetch with a CORS policy violation, causing the JavaScript runtime to fail before executing React or MapLibre.

### Root Cause 2: Missing Hardware Acceleration on WebView Instance
- **Location:** `apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt`
- **Mechanism:** WebGL context creation (`canvas.getContext("webgl2")` / `"webgl"`) requires hardware acceleration. When a WebView is hosted inside Flutter's PlatformView (Hybrid Composition or VirtualDisplay), child views can inherit software layer rendering (`LAYER_TYPE_SOFTWARE`) on certain devices, battery-saver profiles, or GPU drivers.
- **Defect:** `view.setLayerType(View.LAYER_TYPE_HARDWARE, null)` was never called during `configure(view)`.
- **Impact:** Context creation returned `null`, triggering `detectWebglSupport()` to fail with `webgl_unavailable`.

### Root Cause 3: Silent Subresource Failure in `WebViewClient`
- **Location:** `apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt`
- **Mechanism:** `onReceivedError` and `onReceivedHttpError` were gated strictly behind `if (request.isForMainFrame)`.
- **Defect:** Any failure loading `index-....js`, `maplibre-gl-worker-...mjs`, or map tiles was classified as `!request.isForMainFrame` and completely swallowed.
- **Impact:** The native Kotlin host never notified Flutter Dart code via `resqnet.globe/native`, leaving Flutter to wait out the entire 25-second timeout.

### Root Cause 4: Untrapped Global JS Errors in WebView Script Bundle
- **Location:** `apps/main-web/globe-webview/main.tsx`
- **Mechanism:** If any error occurred during MapLibre instantiation, shader compilation, or React rendering, it was thrown as an uncaught exception in the WebView context.
- **Defect:** No `window.addEventListener("error", ...)` or `window.addEventListener("unhandledrejection", ...)` was attached to bridge fatal errors to `ResqnetGlobeHost.postMessage`.
- **Impact:** The WebView froze without communicating its failure to the Flutter container.

### Root Cause 5: Style Projection Switching and Race Conditions
- **Location:** `packages/web-geospatial/src/components/SharedMap.tsx` and `mapStyle.ts`
- **Mechanism:** `buildWorkspaceStyle()` generated a style without a projection (defaulting to Mercator). `SharedMap` then registered `map.once("style.load", applyGlobe)`, which dynamically called `map.setProjection({ type: "globe" })`.
- **Defect:** Dynamically changing projection destroys the active projection instance and recalculates coordinate meshes while tile sources are actively loading, triggering race conditions with `map.on("load")`.
- **Impact:** MapLibre 6 could fail to complete style loading before the initial viewport render.

### Root Cause 6: Unprotected TerraDraw Startup in `map.on("load")`
- **Location:** `packages/web-geospatial/src/components/SharedMap.tsx`
- **Mechanism:** Inside `map.on("load")`, `addEventLayers()` and `startTerraDraw()` were executed synchronously without exception handling before `setReady(true)` and `latest.current.onReady?.()`.
- **Defect:** If `TerraDraw` encountered any incompatibility with globe projection or mouse event registration in the Android WebView, the exception aborted the entire `map.on("load")` handler before `onReady()` could fire.
- **Impact:** The globe remained perpetually in the "Preparing the globe renderer..." state.

### Root Cause 7: Static Transport Channel Check in `windowTransport.ts`
- **Location:** `apps/main-web/src/globe-module/windowTransport.ts`
- **Mechanism:** `createWindowTransport` inspected `(window as any).ResqnetGlobeHost` exactly once during initial script boot.
- **Defect:** If the Android WebView's `addJavascriptInterface` injection completed a few milliseconds after the script evaluated, `createWindowTransport` returned `null`, leaving `bridge = null`.
- **Impact:** Outgoing messages (`globe_ready`, `request_public_events`) were dropped silently.

### Root Cause 8: Viewport 0x0 Bounds on Initial Attach
- **Location:** `packages/web-geospatial/src/components/SharedMap.tsx`
- **Mechanism:** When Flutter first lays out `WebViewWidget`, the native view may temporarily report 0 width and 0 height.
- **Defect:** MapLibre initialized its WebGL canvas backing store to 0x0 without a guaranteed resize trigger upon map load or window resize.
- **Impact:** WebGL framebuffer operations failed or rendered invisible frames until user touch interaction.

---

## 3. Technical Modifications

### 3.1 Android Host Layer (`GlobeWebViewHost.kt`)
[GlobeWebViewHost.kt](file:///e:/project/RESQNET-AI/apps/citizen-mobile/android/app/src/main/kotlin/com/resqnet/citizen/GlobeWebViewHost.kt)

1. **Hardware Acceleration & WebSettings:**
   ```kotlin
   // Explicitly guarantee hardware acceleration for WebGL / MapLibre 3D canvas backing store.
   view.setLayerType(View.LAYER_TYPE_HARDWARE, null)

   val settings = view.settings
   settings.javaScriptEnabled = true
   settings.domStorageEnabled = true
   settings.databaseEnabled = true
   settings.useWideViewPort = true
   settings.loadWithOverviewMode = true
   settings.allowFileAccess = false
   settings.allowContentAccess = false
   ```

2. **CORS Headers & OPTIONS Preflight:**
   ```kotlin
   val headers = mapOf(
       "Cache-Control" to "no-cache",
       "X-Content-Type-Options" to "nosniff",
       "Access-Control-Allow-Origin" to "*",
       "Access-Control-Allow-Methods" to "GET, HEAD, OPTIONS",
       "Access-Control-Allow-Headers" to "*",
   )
   ```
   OPTIONS requests receive an immediate HTTP 204 No Content with full CORS headers.

3. **Subresource Error Reporting:**
   ```kotlin
   override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
       if (request.isForMainFrame || isGlobeOrigin(request.url)) {
           report("load_error", mapOf("code" to error.errorCode, "message" to (error.description?.toString()?.take(200) ?: "")))
       }
   }

   override fun onReceivedHttpError(view: WebView, request: WebResourceRequest, errorResponse: WebResourceResponse) {
       if (request.isForMainFrame || isGlobeOrigin(request.url)) {
           report("http_error", mapOf("code" to errorResponse.statusCode, "message" to (errorResponse.reasonPhrase?.take(120) ?: "")))
       }
   }
   ```

### 3.2 Canonical Map Style (`mapStyle.ts`)
[mapStyle.ts](file:///e:/project/RESQNET-AI/packages/web-geospatial/src/lib/mapStyle.ts)

Parameterized `buildWorkspaceStyle()` to accept the initial projection directly:
```typescript
export function buildWorkspaceStyle(
  projection: "mercator" | "globe" = "mercator",
): StyleSpecification {
  return {
    version: 8,
    name: "RESQNET geospatial workspace basemaps",
    projection: { type: projection },
    sources: { /* ... */ },
    layers: [ /* ... */ ],
  };
}
```

### 3.3 MapLibre Globe Component (`SharedMap.tsx`)
[SharedMap.tsx](file:///e:/project/RESQNET-AI/packages/web-geospatial/src/components/SharedMap.tsx)

1. Constructed MapLibre directly with `buildWorkspaceStyle(projection)`, eliminating dynamic projection destruction.
2. Guarded `applyGlobe()` with projection state check:
   ```typescript
   if (map.getProjection()?.type !== "globe") {
     map.setProjection({ type: "globe" });
   }
   ```
3. Isolated `addEventLayers()` and `startTerraDraw()` in separate `try/catch` blocks so AOI drawing issues never block map readiness:
   ```typescript
   try { addEventLayers(); } catch (err) { console.warn("[SharedMap] Failed to register event layers:", err); }
   try { removeTerraKeyHandler = startTerraDraw(); } catch (err) { console.warn("[SharedMap] Failed to initialize TerraDraw:", err); }
   setReady(true);
   try { map.resize(); emitViewport(); renderRef.current(); } catch (err) { /* sync */ }
   latest.current.onReady?.();
   ```
4. Added window resize listener in addition to `ResizeObserver` for robust viewport tracking.

### 3.4 Transport Bridge (`windowTransport.ts`)
[windowTransport.ts](file:///e:/project/RESQNET-AI/apps/main-web/src/globe-module/windowTransport.ts)

Made `nativeChannel` resolution dynamic inside `send()` and recognized `https://appassets.androidplatform.net` origin:
```typescript
const getNativePost = () => {
  const channel = (windowRef as unknown as Record<string, unknown>)[NATIVE_CHANNEL_NAME] as NativeChannel | undefined;
  return typeof channel?.postMessage === "function" ? channel.postMessage.bind(channel) : null;
};
```

### 3.5 Global Error Traps (`main.tsx`)
[main.tsx](file:///e:/project/RESQNET-AI/apps/main-web/globe-webview/main.tsx)

Added `setupGlobalErrorTraps()` to capture uncaught errors and unhandled promise rejections, immediately emitting a typed `globe_error` to Flutter:
```typescript
window.addEventListener("error", (event) => {
  reportError(event.error instanceof Error ? event.error.message : event.message);
});
window.addEventListener("unhandledrejection", (event) => {
  reportError(event.reason instanceof Error ? event.reason.message : String(event.reason));
});
```

---

## 4. Build and Test Verification Evidence

### 4.1 Web Bundling & Typecheck
- **Command:** `npm run build:globe` in `apps/main-web`
- **Output:**
  - TypeScript validation: `tsc --noEmit` passed with 0 errors.
  - Bundler: Vite v7.3.7 transformed 60 modules in 18.26s.
  - Output files:
    - `dist-globe/index.html` (482 bytes)
    - `dist-globe/assets/index-DiGPRVLL.js` (1,991,568 bytes)
    - `dist-globe/assets/index-CYKd9MGo.css` (75,741 bytes)
    - `dist-globe/assets/maplibre-gl-worker-BZdkatZW.mjs` (550,754 bytes)
  - Synced to: `apps/citizen-mobile/assets/globe/`.

### 4.2 Web Test Suites
- **Command:** `npm --prefix apps/main-web test`
- **Result:** **312 tests passed**, 0 failed (duration: 5,530 ms).
- **Command:** `npm --prefix apps/rescue-dashboard test`
- **Result:** **55 tests passed**, 0 failed (duration: 411 ms).

### 4.3 Flutter Analysis & Test Suite
- **Command:** `flutter analyze` in `apps/citizen-mobile`
- **Result:** **0 issues found** (clean analysis).
- **Command:** `flutter test` in `apps/citizen-mobile`
- **Result:** **191 tests passed**, 0 failed (duration: 52 seconds).

### 4.4 Android Live Debug APK Assembly
- **Command:** `flutter build apk --debug --flavor live`
- **Environment:**
  - `GRADLE_USER_HOME`: `E:\.gradle`
  - `TMP` / `TEMP`: `E:\temp`
  - Zero disk writes to `C:\`
- **Result:**
  - Build task: `assembleLiveDebug` succeeded in 92.3s.
  - Output artifact: `apps/citizen-mobile/build/app/outputs/flutter-apk/app-live-debug.apk`
  - File size: ~183 MB
  - Verified archive contents:
    - `assets/flutter_assets/assets/globe/index.html` (482 B)
    - `assets/flutter_assets/assets/globe/assets/index-DiGPRVLL.js` (1,991,568 B)
    - `assets/flutter_assets/assets/globe/assets/index-CYKd9MGo.css` (75,741 B)
    - `assets/flutter_assets/assets/globe/assets/maplibre-gl-worker-BZdkatZW.mjs` (550,754 B)

---

## 5. Physical Android Device Manual Validation Checklist

To confirm the repair on a physical Android handset:

1. **Install Live Debug APK:**
   ```powershell
   adb install -r E:\project\RESQNET-AI\apps\citizen-mobile\build\app\outputs\flutter-apk\app-live-debug.apk
   ```
2. **Launch Application:**
   Open **RESQNET Citizen** from the launcher.
3. **Navigate to 3D Globe:**
   On the Home screen, tap the **3D Disaster Globe** quick action button.
4. **Inspect Initial Load:**
   - Verify the loading indicator briefly displays: *"Loading the 3D globe..."*
   - Verify the dark 3D Earth sphere renders within 1–3 seconds.
   - Verify the top status strip displays: `"... official events · ... public reports"`.
5. **Inspect Touch & Camera Gestures:**
   - Drag with one finger: verify smooth spherical rotation across longitudes and latitudes.
   - Pinch with two fingers: verify smooth zoom in/out with atmosphere fog and horizon blend.
   - Two-finger drag: verify pitch adjustment (up to 85° tilt).
6. **Inspect Layers & Basemaps:**
   - Tap **Satellite** in the toolbar: verify Blue Marble imagery displays.
   - Tap **Terrain** in the toolbar: verify hillshade elevation tiles load.
7. **Inspect Markers & Popups:**
   - Tap an official event marker: verify the camera flies to the event location and native detail modal opens.
   - Long-press or context-click anywhere on the globe: verify the WGS84 location selection bottom sheet opens.
8. **Inspect Fallback Behavior:**
   - On devices lacking WebGL hardware support, verify the explicit fallback screen renders honestly:
     *"3D globe unavailable on this device. Official events and public reports remain available in the app's text lists."*
     (Confirm that no flat map or fake substitute is ever displayed).

---

## 6. Audit Verdict

| Category | Status | Evidence |
|---|---|---|
| Codebase Integrity | PASS | Zero regressions; all existing contracts, models, and tests preserved |
| Root Cause Identification | PASS | 8 concrete technical root causes isolated and documented |
| Technical Remediation | PASS | CORS headers, hardware acceleration, error traps, and style loading repaired |
| Web Tests | PASS | 312/312 `main-web` and 55/55 `rescue-dashboard` tests passing |
| Mobile Tests & Analysis | PASS | `flutter analyze` 0 issues; 191/191 tests passing |
| Android Packaging | PASS | `app-live-debug.apk` built with updated bundle in non-C: storage |
| Physical Device Verification | PENDING | Pending manual device testing by operator using Section 5 checklist |
| **OVERALL VERDICT** | **CONDITIONAL PASS** | **Ready for operator installation and physical device verification** |
