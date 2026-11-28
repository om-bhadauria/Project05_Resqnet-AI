# RESQNET-AI — Citizen Mobile Android Release Guide
**Milestone:** M8 Production Release Engineering  
**Version:** 1.0.0-rc1  
**Target:** Google Play Console & Enterprise Android Distribution  
**Date:** November 2026

---

## 1. Application Variants & Product Flavors

`apps/citizen-mobile` defines two distinct installable Android product flavors:

| Flavor | Application ID | Entry Point | Target Audience | Network Behavior |
|---|---|---|---|---|
| **`live`** | `com.resqnet.citizen` | `lib/main_live.dart` | General Public, Emergency Citizens | Real-time reporting, live API connection, offline sync |
| **`demo`** | `com.resqnet.citizen.demo` | `lib/main_demo.dart` | Field Exercises, Drills, Demonstrations | Pure local simulation; 100% blocked from hitting live APIs |

---

## 2. Release Signing & Keystore Setup

### 2.1 Generate Production Keystore
Generate a cryptographically strong 2048-bit RSA signing key:

```bash
keytool -genkey -v \
    -keystore resqnet-release-key.jks \
    -keyalg RSA \
    -keysize 2048 \
    -validity 10000 \
    -alias resqnet-release
```
*Store `resqnet-release-key.jks` in a secure credential vault or encrypted CI/CD secret store. Never commit `.jks` files.*

### 2.2 Configure `key.properties`
In `apps/citizen-mobile/android/`:

1. Copy the example configuration template:
   ```bash
   cp key.properties.example key.properties
   ```
2. Populate the parameters:
   ```properties
   storePassword=YOUR_SECURE_STORE_PASSWORD
   keyPassword=YOUR_SECURE_KEY_PASSWORD
   keyAlias=resqnet-release
   storeFile=../resqnet-release-key.jks
   ```
3. `android/app/build.gradle.kts` automatically loads `key.properties` when building `release`. If `key.properties` is omitted (e.g. in development or CI test environments), the build gracefully falls back to the debug keystore.

---

## 3. Building Release Artifacts

Navigate to `apps/citizen-mobile`:

### 3.1 Android App Bundle (AAB for Google Play Store)
```bash
# Build Live Production App Bundle
flutter build appbundle --flavor live -t lib/main_live.dart --release

# Build Demo Simulation App Bundle
flutter build appbundle --flavor demo -t lib/main_demo.dart --release
```
*Output location:* `build/app/outputs/bundle/liveRelease/app-live-release.aab`

### 3.2 Universal & Split APKs (Direct Distribution / Field Sideloading)
```bash
# Split-per-ABI APKs (reduces download size for arm64-v8a, armeabi-v7a, x86_64)
flutter build apk --flavor live -t lib/main_live.dart --release --split-per-abi

# Universal APK
flutter build apk --flavor live -t lib/main_live.dart --release
```
*Output location:* `build/app/outputs/flutter-apk/app-live-release.apk`

---

## 4. Code Signing & Alignment Verification

Verify that the produced APK is correctly aligned and signed using Google Android SDK build tools:

```bash
# 1. Verify alignment (4-byte boundary)
zipalign -c -v 4 build/app/outputs/flutter-apk/app-live-release.apk

# 2. Verify cryptographic signature (v2 / v3 scheme)
apksigner verify --verbose --print-certs build/app/outputs/flutter-apk/app-live-release.apk
```

**Expected Verification Output:**
```
Verifies
Verified using v1 scheme (JAR signing): true
Verified using v2 scheme (APK Signature Scheme v2): true
Verified using v3 scheme (APK Signature Scheme v3): true
Signer #1 certificate DN: CN=RESQNET-AI Emergency Response ...
```

---

## 5. Pre-Release Quality & Safety Checklist

Before submitting to Google Play Console:
1. **Analyze & Test Validation:**
   ```bash
   flutter analyze --no-fatal-infos
   flutter test
   ```
   *Baseline:* 186 unit/widget tests must pass with 0 failures.
2. **Permission Disclosures:**
   - `ACCESS_FINE_LOCATION` & `ACCESS_COARSE_LOCATION`: Runtime permission prompt must explain that GPS is used solely to tag emergency reports with exact coordinates.
   - `CAMERA`: Runtime prompt clarifies that photo captures provide ground-truth evidence to rescue dispatchers.
3. **Offline Mode Verification:**
   - In airplane mode, submit an incident report. Verify that the draft is persisted locally in Hive/SQLite storage and dispatches automatically upon network restoration.
4. **Demo Mode Integrity:**
   - Launch `com.resqnet.citizen.demo`. Verify that the top app bar displays the orange `DEMO SIMULATION` pill and that no real HTTP packets exit the device.
