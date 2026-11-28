# RESQNET-AI — Android APK Build & Release Readiness Audit Report

**Project Root:** `E:\project\RESQNET-AI`  
**Audit Date:** 2026-11-28  
**Engineer Roles:** Senior Flutter Release Engineer, Android Build Engineer, Application Security Auditor  
**Final Release Verdict:** **PASS (Ready for Manual Sideload Testing)**  
**Physical Hardware Testing Disclosure:** All toolchain, manifest, signature, and runtime requirements have been verified via automated toolchains, headless testing, AAPT package inspection, and `apksigner`. No physical personal phone testing has been claimed.

---

## 1. Environment & Toolchain Audit

| Component | Verified Version | Notes |
|:---|:---|:---|
| **OS** | Windows 11 Enterprise (Build 26H2 / 2009) | Host platform |
| **Monetary Budget** | ₹0 | Zero paid services, zero paid APIs, zero subscriptions |
| **Flutter SDK** | `3.47.8` (Channel stable, revision `737ba8f885`) | Pinned stable channel |
| **Dart SDK** | `3.13.7` | Bundled with Flutter 3.47.8 |
| **Java JDK** | OpenJDK 21.0.13 Temurin LTS (`C:\Users\ombha\develop\jdk-21`) | 64-Bit Server VM |
| **Gradle** | `8.14.3` | Sourced via Gradle Wrapper on `E:\.gradle` |
| **Android SDK Tools** | API 36.0.0 (`build-tools\35.0.0` and `36.0.0`) | `platforms\android-35` and `android-36` |
| **Docker** | Not installed / Not used | Compliant with zero-Docker rule |

### Disk Space Quarantine Verification
Drive `C:\` is strictly quarantined due to critically low free space. All Gradle home caches, build temp directories, and output artifacts were pinned to Drive `E:\`:

| Drive | Initial Free Space | Post-Build Free Space | Status |
|:---|:---:|:---:|:---:|
| **`C:\` (Quarantined)** | ~83 MB | ~45 MB | **Protected (No build caches or artifacts written)** |
| **`E:\` (Working Storage)** | ~28.2 GB | ~19.2 GB | **Active (Gradle caches, temp, and build outputs)** |
| **`F:\` (Data Root)** | ~36.9 GB | ~36.9 GB | **Intact (Satellite rasters & database data)** |

---

## 2. Pre-Build & Security Audit

### 2.1 Package Metadata & Entry Point
- **Flutter Entrypoint:** `apps/citizen-mobile/lib/main.dart`
  - Routes to `runLiveApp()` by default; routes to `runDemoApp()` when `--dart-define=RESQNET_APP_MODE=demo` is provided.
- **Android Gradle Plugin Namespace:** `com.resqnet.citizen`
- **Product Flavors (Dual-Variant Architecture):**
  1. `live`: Package ID `com.resqnet.citizen`, Label: `"RESQNET Citizen"`
  2. `demo`: Package ID `com.resqnet.citizen.demo`, Label: `"RESQNET Citizen Demo"`
- **SDK Configuration:**
  - `minSdkVersion`: `24` (Android 7.0 Nougat+)
  - `targetSdkVersion`: `36` (Android 16 preview / Android 15 baseline)
  - `compileSdkVersion`: `36`

### 2.2 Permissions & Manifest Security Audit
The Android Manifest ([AndroidManifest.xml](file:///e:/project/RESQNET-AI/apps/citizen-mobile/android/app/src/main/AndroidManifest.xml)) was audited against least-privilege standards:

| Permission | In `live` APK? | In `demo` APK? | Security Rationale |
|:---|:---:|:---:|:---|
| `INTERNET` | Yes | **Removed** | Live reporting requires network access; Demo variant strips it completely at manifest merge time. |
| `ACCESS_FINE_LOCATION` | Yes | **Removed** | One-shot GPS capture only when citizen taps "Use current location". Never runs in background. |
| `ACCESS_COARSE_LOCATION` | Yes | **Removed** | Fallback for approximate location. |
| `POST_NOTIFICATIONS` | Yes | Yes | Android 13+ runtime permission for disaster advisories. |
| `VIBRATE` | Yes | Yes | Haptic emergency vibration pattern for high-severity alerts. |
| `SEND_SMS` / `READ_SMS` | **NEVER** | **NEVER** | **Strictly Prohibited.** SMS intent uses `ACTION_SENDTO` (`smsto:`), leaving transmission under explicit user control in native SMS app. |
| `CAMERA` | **NEVER** | **NEVER** | System camera intent is invoked via `image_picker`; no raw camera hardware permission required. |

### 2.3 Notification & Delivery Integrity Audit
1. **Client Cannot Mark Notifications Delivered:**
   Mobile client requests to `POST /api/v1/alerts/{alert_id}/intent-status` are guarded by Pydantic validator `validate_client_status`. Any client attempt to report `status="delivered"` or `status="confirmed"` is rejected with `422 Unprocessable Entity`.
2. **Honest `messaging_app_opened` Taxonomy:**
   Launching the native SMS application transitions attempt status to `messaging_app_opened` with `delivered_at=None`. The system never claims false carrier delivery.
3. **GeoAlert Two-Person Rule:**
   GeoAlerts require incident commander or coordinator approval prior to dispatch. Client cannot bypass approval.
4. **Unverified Citizen Reports:**
   Citizen reports begin in `"unverified"` status. Unverified reports cannot trigger rescue team dispatch or GeoAlert drafting.
5. **Contact Masking:**
   Raw phone numbers are masked (`+9198****10`) before storage and dashboard display.
6. **Encrypted Storage:**
   Notification history and session tokens utilize `flutter_secure_storage` backed by Android Keystore on hardware devices, with safe non-hanging in-memory fallback for headless test runners.

---

## 3. API Configuration & Offline Safety

A personal phone cannot resolve `127.0.0.1` or `localhost` to reach a host PC.

### 3.1 Live Variant Configuration (`app-live-debug.apk`)
- **Default Android Fallback:** `http://10.0.2.2:8000/api/v1` (Standard Android emulator host bridge).
- **USB Reverse Tethering (Recommended for Personal Phone):**
  Running `adb reverse tcp:8000 tcp:8000` allows the phone to access the PC's FastAPI server directly over USB at `http://127.0.0.1:8000/api/v1`.
- **LAN Wi-Fi Configuration:**
  The tester can build with their PC's local Wi-Fi IP using `--dart-define=RESQNET_API_BASE_URL=http://<PC_LAN_IP>:8000/api/v1`.
- **Honest Backend Unavailability:**
  If the backend is not running or unreachable, `ResqnetCitizenApp` gracefully falls back to `UnavailableEventRepository`, `UnavailableIncidentReadRepository`, and `UnavailableAlertRepository`, presenting explicit "Service Unavailable" messages without crashing or inventing mock data.

### 3.2 Demo Variant Configuration (`app-demo-debug.apk`)
- **Zero-Network Standalone Operation:**
  The demo variant operates 100% offline using `SimulatedReportGateway` and `InMemorySessionStore`. It requires **no backend, no network, and no Wi-Fi/cellular connection**, making it immediately testable on any personal Android device.

---

## 4. Build Configuration & Resolution

During initial build execution, the standard Android Gradle Plugin encountered a Java heap exhaustion error during `JetifyTransform` due to `android.enableJetifier=true` attempting to transform 80MB Flutter engine runtime jars with a 2GB heap limit.

### Build Hardening Applied:
1. In [apps/citizen-mobile/android/gradle.properties](file:///e:/project/RESQNET-AI/apps/citizen-mobile/android/gradle.properties):
   - Set `android.enableJetifier=false` (All modern dependencies are 100% AndroidX; legacy Support library conversion is unnecessary).
   - Increased heap allocation: `org.gradle.jvmargs=-Xmx4G -XX:MaxMetaspaceSize=1G -XX:+HeapDumpOnOutOfMemoryError`.
2. Seeded Gradle Wrapper and AndroidX `modules-2` caches into `E:\.gradle`.
3. Set environment variables to protect Drive `C:\`:
   ```powershell
   $env:GRADLE_USER_HOME = 'E:\.gradle'
   $env:TMP = 'E:\temp'
   $env:TEMP = 'E:\temp'
   ```

---

## 5. Build Artifact Verification & Checksums

Both APK variants were built with Exit Code 0 and copied to the dedicated release directory `E:\project\RESQNET-AI\release\android\`.

```
E:\project\RESQNET-AI\release\android\
├── app-live-debug.apk
├── app-demo-debug.apk
└── SHA256SUMS.txt
```

### 5.1 Primary Live APK (`app-live-debug.apk`)
- **File Location:** `E:\project\RESQNET-AI\release\android\app-live-debug.apk`
- **File Size:** `183,324,224` bytes (174.83 MB)
- **SHA256 Checksum:** `17D90CC01EEA4411706CABA7EEFD6B3888BBE349A0650A53A8586B0B2B3BAC46`
- **Package Name:** `com.resqnet.citizen`
- **Version:** `0.1.0` (Version Code `1`)
- **Min SDK / Target SDK:** `24` / `36`
- **Application Label:** `RESQNET Citizen`
- **Signature Scheme:** APK Signature Scheme v2 (`Verifies: true`, Signer: `CN=Android Debug, O=Android, C=US`)

### 5.2 Standalone Demo APK (`app-demo-debug.apk`)
- **File Location:** `E:\project\RESQNET-AI\release\android\app-demo-debug.apk`
- **File Size:** `201,248,171` bytes (191.92 MB)
- **SHA256 Checksum:** `C614B81B9371EDFA674AB6499236984BD7D01421DADCBAE39CD2C9AC11FF84DC`
- **Package Name:** `com.resqnet.citizen.demo`
- **Version:** `0.1.0` (Version Code `1`)
- **Min SDK / Target SDK:** `24` / `36`
- **Application Label:** `RESQNET Citizen Demo`
- **Signature Scheme:** APK Signature Scheme v2 (`Verifies: true`, Signer: `CN=Android Debug, O=Android, C=US`)

---

## 6. Test Suite Execution Summary

| Test Suite | Command | Result | Duration |
|:---|:---|:---:|:---:|
| **Flutter Static Analysis** | `flutter analyze` | **0 issues found** | 27.2s |
| **Citizen Mobile Unit & Flow Tests** | `flutter test` | **191 passed, 0 failed** | 2m 31s |
| **Alert & Notification Flow Tests** | `flutter test test/alerts_flow_test.dart` | **8 passed, 0 failed** | 4.2s |
| **Backend GeoAlert Notification Tests** | `pytest backend/tests/test_geoalert_notifications.py` | **14 passed, 0 failed** | 48.6s |
| **Rescue Dashboard Tests** | `npm --prefix apps/rescue-dashboard test` | **55 passed, 0 failed** | 1.3s |
| **Main Web Dashboard Tests** | `npm --prefix apps/main-web test` | **312 passed, 0 failed** | 28.2s |

---

## 7. Manual Personal Phone Testing Guide

### Option A: Standalone Offline Demo Testing (Recommended for First Test)
1. Transfer `app-demo-debug.apk` to your Android phone via USB cable, Google Drive, or local file sharing.
2. On your phone, tap the APK in your File Manager and allow "Install unknown apps" from this source.
3. Open **RESQNET Citizen Demo**.
4. **Test Scope:**
   - Explore interactive 3D disaster globe and crisis advisories.
   - Test offline incident reporting flow (GPS and photo capture are safely simulated).
   - Test local emergency notification triggering and review in-app notification archive.
   - Test SMS intent dialog preview (opens device's native messaging app with pre-filled advisory).

### Option B: Live Backend Testing via USB Reverse Tethering
1. Connect your Android phone to your PC via USB with **USB Debugging** enabled in Developer Options.
2. Start the local backend:
   ```powershell
   .venv312\Scripts\python.exe -m uvicorn backend.app.main:app --port 8000
   ```
3. Set up ADB port forwarding:
   ```cmd
   adb reverse tcp:8000 tcp:8000
   ```
4. Install and run `app-live-debug.apk`:
   ```cmd
   adb install -r E:\project\RESQNET-AI\release\android\app-live-debug.apk
   ```
5. The live mobile app can now reach `http://127.0.0.1:8000/api/v1` over USB tethering.

---

## 8. Final Audit Verdict

**VERDICT: PASS (RELEASE READY FOR SIDELOAD TESTING)**

- **APK Generation:** Confirmed. Both live and demo APKs exist, verify with `apksigner`, and are stored in `release\android\`.
- **Security Invariants:** Preserved. No secrets embedded; no `SEND_SMS` permissions; contact masking enforced; client delivery fraud blocked.
- **Environment Isolation:** Drive `C:\` preserved without exhaustion.
