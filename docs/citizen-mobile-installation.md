# RESQNET Citizen Mobile — Build and Installation Guide

This guide builds and installs the two Android variants of `apps/citizen-mobile`:

| Variant | Application ID | Label | Backend |
| --- | --- | --- | --- |
| Live | `com.resqnet.citizen` | RESQNET Citizen Live | Required for sign-in and submission |
| Demo | `com.resqnet.citizen.demo` | RESQNET Citizen Demo | None; local simulation only |

Both are debug APKs for local demonstration. Neither is a production release.

## 1. Windows prerequisites

Verified working set on 2026-10-30:

| Tool | Version | Location used |
| --- | --- | --- |
| Flutter | 3.35.7 (Dart 3.9.2) | `C:\Users\ombha\develop\flutter-3.35.7` |
| JDK | Temurin 21.0.12.1+1 | `C:\Users\ombha\develop\jdk-21` |
| Android SDK | platform 36, build-tools 35.0.0/36.0.0, platform-tools | `C:\Users\ombha\AppData\Local\Android\Sdk` |
| Gradle | 8.12 (wrapper) | downloaded by the wrapper |
| AGP / Kotlin | 8.9.1 / 2.1.0 | `android/settings.gradle.kts` |

Do not upgrade Flutter, Dart, Java, Gradle, AGP, or project dependencies for this build. If the machine has a newer Flutter on `PATH` whose `dartvm.exe` is blocked by Windows Smart App Control, call the 3.35.7 binary explicitly as shown below. Do not disable Smart App Control.

`android/local.properties` is machine-specific and git-ignored. It must point at the Android SDK and the Flutter SDK that is being used:

```properties
sdk.dir=C:\\Users\\ombha\\AppData\\Local\\Android\\Sdk
flutter.sdk=C:\\Users\\ombha\\develop\\flutter-3.35.7
```

If it is missing, run `flutter create --platforms=android .` **only in a copy**, or recreate the two lines above. `flutter build` regenerates `gradlew`, `gradlew.bat`, and `gradle-wrapper.jar` when they are absent; they are intentionally git-ignored by the Flutter template.

Known machine traps from the earlier build:

- `android/gradle.properties` must not use the template default `-Xmx8G` on an 8 GB host. The repository uses `-Xmx2G -XX:MaxMetaspaceSize=1G`.
- JDK 25/26 breaks Kotlin 2.1.0. Use JDK 21.
- The Gradle wrapper download sometimes times out. If so, fetch `gradle-8.12-all.zip` with `curl`, verify its published SHA-256, and place it in `%USERPROFILE%\.gradle\wrapper\dists\gradle-8.12-all\<hash>\` with an empty `.ok` marker.
- Gradle may install NDK 27.0.12077973 and build-tools 35 on first use; allow this only if the SDK is writable.

## 2. Prepare the project

```powershell
cd E:\project\RESQNET-AI\apps\citizen-mobile

$env:JAVA_HOME = "C:\Users\ombha\develop\jdk-21"
$env:PATH = "C:\Users\ombha\develop\jdk-21\bin;" + $env:PATH

& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" --version
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" pub get
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" analyze
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" test
```

Expected: no analyzer issues and all tests passing (162 as of Stage M2.3).

## 3. Build the Live APK

The Live API URL is compiled in with `--dart-define`. Without it, debug builds fall back to `http://10.0.2.2:8000/api/v1`; release builds refuse to start without an explicit URL.

Emulator build:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1
```

Physical phone on the same trusted Wi-Fi (replace with the laptop’s LAN address):

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://192.168.1.50:8000/api/v1
```

Output: `build\app\outputs\flutter-apk\app-live-debug.apk`.

The resolved URL appears in the app under the banner (`Local API: …`). If it is wrong, rebuild; there is no runtime setting.

## 4. Build the Demo APK

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor demo --target lib/main_demo.dart
```

Output: `build\app\outputs\flutter-apk\app-demo-debug.apk`.

The Demo flavor has no INTERNET permission and no API URL. Do not add `--dart-define`; it is unused. The merged manifest should show no `android.permission.INTERNET` (verify with `apkanalyzer manifest permissions`).

## 5. Verify the artifacts

```powershell
$sdk = "C:\Users\ombha\AppData\Local\Android\Sdk"
& "$sdk\cmdline-tools\latest\bin\apkanalyzer.bat" manifest application-id `
  build\app\outputs\flutter-apk\app-live-debug.apk
& "$sdk\cmdline-tools\latest\bin\apkanalyzer.bat" manifest permissions `
  build\app\outputs\flutter-apk\app-live-debug.apk
& "$sdk\cmdline-tools\latest\bin\apkanalyzer.bat" manifest permissions `
  build\app\outputs\flutter-apk\app-demo-debug.apk
& "$sdk\build-tools\36.0.0\aapt2.exe" dump badging `
  build\app\outputs\flutter-apk\app-demo-debug.apk | Select-String "application-label"
Get-FileHash build\app\outputs\flutter-apk\*.apk -Algorithm SHA256
```

Expected:

- Live ID `com.resqnet.citizen`, label `RESQNET Citizen Live`, INTERNET present.
- Demo ID `com.resqnet.citizen.demo`, label `RESQNET Citizen Demo`, no INTERNET.

## 6. Install on a phone

Requirements: USB debugging enabled, the phone unlocked, and `adb devices` showing exactly one authorized device.

```powershell
$adb = "C:\Users\ombha\AppData\Local\Android\Sdk\platform-tools\adb.exe"

& $adb devices
& $adb install -r build\app\outputs\flutter-apk\app-live-debug.apk
& $adb install -r build\app\outputs\flutter-apk\app-demo-debug.apk

& $adb shell pm list packages | Select-String "resqnet"
```

Both installs must succeed. The package IDs are different, so the apps coexist with separate icons and labels:

- **RESQNET Citizen Live** — requires the backend.
- **RESQNET Citizen Demo** — works with no backend.

Installing or uninstalling one does not affect the other. Do not uninstall an older `com.example.resqnet_citizen` build unless you intend to remove it.

If the phone reports `INSTALL_FAILED_UPDATE_INCOMPATIBLE` for `com.resqnet.citizen`, an older build with a different signing key may be installed. Removing only that package is a deliberate user action; the Demo package is unaffected.

## 7. Live networking

### Emulator

The Android emulator maps the host loopback to `10.0.2.2`. Start the API on the host at port 8000 bound to `127.0.0.1` or `0.0.0.0`, and build with:

```
http://10.0.2.2:8000/api/v1
```

### Physical phone on trusted Wi-Fi

1. Find the laptop’s LAN IPv4 address (`ipconfig`).
2. Start the API bound to the LAN interface, for example `uvicorn app.main:app --host 0.0.0.0 --port 8000` from `backend/` with the project’s documented environment.
3. Allow inbound TCP 8000 in Windows Firewall for the private network only.
4. Build the Live APK with `http://<laptop-ip>:8000/api/v1`.
5. Keep the phone and laptop on the same network without client isolation.

Cleartext HTTP is allowed **only in debug builds** (`android/app/src/debug/AndroidManifest.xml`). A release build has no cleartext exception; use HTTPS for anything else.

### USB alternative (`adb reverse`)

```powershell
& $adb reverse tcp:8000 tcp:8000
```

Build the Live APK with `http://127.0.0.1:8000/api/v1`. `adb reverse` makes the phone’s loopback reach the host. Re-run the command after reconnecting the cable. This avoids Wi-Fi and firewall issues.

The app uses a 15 s request timeout and 10 s connection timeout. Failures show readable messages; credentials and response bodies are not logged.

## 8. Demo verification without a backend

1. Stop or do not start the API. Confirm nothing is listening on the configured port.
2. Launch **RESQNET Citizen Demo**.
3. Confirm the banner reads `STANDALONE DEMO · SIMULATION ONLY · NOTHING IS SENT` and the screen says `Local simulation mode: no backend connection.`
4. Enter at least 10 characters, optionally a location and a valid WGS84 pair, and tap **Simulate report submission**.
5. Confirm the result contains `SIMULATION — NOT SENT`, a reference such as `DEMO-0001`, and the statement that nothing was sent and no emergency service was contacted.

The Demo package has no INTERNET permission, so it cannot submit even by mistake. On debug builds logcat may show `Failed to create server socket … Operation not permitted` when the Dart VM service tries to start; that is expected and does not affect the UI.

## 9. Troubleshooting

| Symptom | Check |
| --- | --- |
| `adb` shows no device | Unlock the phone, accept the USB debugging prompt, try another cable/port, `adb kill-server` then `adb devices` |
| `unauthorized` | Revoke USB debugging authorizations on the phone and re-authorize |
| `INSTALL_FAILED_INSUFFICIENT_STORAGE` | Free space on the phone; each debug APK is ~141 MB |
| Live shows “Unable to reach the local demo API” | API running, correct host/port, firewall, same network, or use `adb reverse` |
| Live shows “did not respond in time” | Backend slow or unreachable; check server logs and network |
| Sign-in says not authorized | The account role must be `citizen`; verifier/operator accounts are rejected by design |
| Session expired / 401 | Sign in again; tokens are short-lived and held in memory only |
| Demo looks like Live | Check the launcher label and banner; Demo has no sign-in and no API URL |
| Black screen on an emulator screenshot | Emulator GPU compositing issue; relaunch with `--ez enable-software-rendering true --ez enable-impeller false` for evidence capture |
| Gradle fails on memory | Keep `-Xmx2G` in `android/gradle.properties`; stop other Gradle daemons |
| Kotlin/JDK error | Use JDK 21, not 25/26 |
| Wrapper download timeout | Pre-fetch `gradle-8.12-all.zip` as described in section 1 |

## 10. Evidence from the 2026-10-30 build

| Item | Value |
| --- | --- |
| Live APK | `C:\Users\ombha\AppData\Local\Temp\resqnet-mobile-phase2-20261030-023528\apks\RESQNET-Citizen-Live-0.1.0-debug.apk` — 141,178,566 bytes — `7137ef5ec0e990494b1519f98282e4356d15497b487ae657c90f45909f193dfb` |
| Demo APK | `C:\Users\ombha\AppData\Local\Temp\resqnet-mobile-phase2-20261030-023528\apks\RESQNET-Citizen-Demo-0.1.0-debug.apk` — 141,172,202 bytes — `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317` |
| Device | `resqnet_api36`, Android 16 / API 36, x86_64 |
| Toolchain | Flutter 3.35.7, Dart 3.9.2, JDK 21.0.12.1, AGP 8.9.1, Gradle 8.12, Kotlin 2.1.0 |

These are debug APKs. They were installed together successfully; at the time of that build, Live and Demo submission on the device were not completed because the emulator became unstable under host memory pressure. See [citizen-mobile-delivery-2026-10-30.md](citizen-mobile-delivery-2026-10-30.md) for the full evidence and limitations.

## 11. Phase 3 rehearsal notes (2026-10-30)

The integrated rehearsal completed the device submission tests that the Phase 2 build left open. It reused the Demo APK from section 4 unchanged and rebuilt Live against an isolated backend on port 8103:

| Item | Value |
| --- | --- |
| Live build define | `RESQNET_API_BASE_URL=http://10.0.2.2:8103/api/v1` |
| Live APK | `C:\Users\ombha\AppData\Local\Temp\resqnet-phase3-20261030-031558\apks\RESQNET-Citizen-Live-P3-8103-debug.apk` — 155,098,208 bytes — `99a090cc9814d4ce408021e2607addf5b0333d7ec78b675b37163ee10cfb9b48` |
| Demo APK (unchanged) | 141,172,202 bytes — `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317` |
| Device | `resqnet_api36` emulator; physical phone NOT RUN |

On the emulator, Live signed in as the seeded citizen, submitted twice with one deliberate network failure (no row written) and one success (exactly one new row), and Demo submitted with `DEMO-0001` while the backend record count stayed unchanged. A physical phone still requires the build command in section 3 with the laptop's LAN address, or the section 7 `adb reverse` path. Use port 8103 in place of 8000 if you follow the rehearsal runbook. Full evidence, including the UTC timestamp defect fixed during that rehearsal, is in [integrated-rehearsal-2026-10-30.md](integrated-rehearsal-2026-10-30.md); the demo script is in [demo-day-runbook.md](demo-day-runbook.md).

## 12. Phase 4 validation notes (2026-10-30)

Phase 4 rebuilt Live once more for an isolated API on port 8104, served the
production web builds, and retried the physical phone. Results:

| Item | Value |
| --- | --- |
| Live build define | `RESQNET_API_BASE_URL=http://127.0.0.1:8104/api/v1` |
| Live APK | `C:\Users\ombha\AppData\Local\Temp\resqnet-phase4-20261030-042523\apks\RESQNET-Citizen-Live-P4-8104-debug.apk` — 155,098,204 bytes — `59ad9b94b9d481d90a63b8be1e556500e70a2e6e22f87ec118c4e5f0ecf66ada` |
| Demo APK (unchanged) | `…\resqnet-phase4-20261030-042523\apks\RESQNET-Citizen-Demo-0.1.0-debug.apk` — 141,172,202 bytes — `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317` |
| Emulator | `emulator-5554`; Live and Demo both passed |
| Physical phone | **BLOCKED** — no ADB interface (see below) |
| SD card | **BLOCKED** — no removable volume and the phone did not enumerate |

Because this Live build targets device loopback, map the port before launching
on any device, including the emulator:

```powershell
adb -s emulator-5554 reverse tcp:8104 tcp:8104
adb -s emulator-5554 reverse --list
```

The app banner showed `Local API: http://127.0.0.1:8104/api/v1`. Submissions:

- `e0901fbc-b7c5-48e1-a170-be092b8f49f6` — one row (count `4 → 5`); later
  verified through the production rescue build.
- Failed attempt with the API stopped — error shown, count stayed `5`.
- Retry `1b936b0d-7616-4df2-abaa-52c9f5124d59` — exactly one new row (`5 → 6`).

Demo was submitted with the API stopped: `SIMULATION — NOT SENT` with
`DEMO-0001`, and the database stayed at 6 rows. The installed Demo APK hash
matched the phase-2 artifact, and its merged manifest contains no
`android.permission.INTERNET`.

### Physical phone blocker

The OnePlus Nord CE 3 Lite exposed only a USB MIDI function
(`USB\VID_18D1&PID_4EE8`) to Windows; `adb devices` listed only the emulator.
No security setting was changed. To retry: enable Developer options and USB
debugging, choose **File transfer**, accept the RSA prompt, then confirm the
serial with `adb devices -l`. Full evidence and step-by-step instructions are in
[physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md).

## 13. Stage M2.3: GPS, camera, and photo evidence

Stage M2.3 adds one-shot current-location capture and camera-only photo
evidence to the Live reporting form. Nothing is uploaded until the citizen taps
Submit, and the incident is created before its photo is uploaded.

### Added dependencies

| Package | Version | Purpose |
| --- | --- | --- |
| `geolocator` | 14.0.2 | One-shot current position; no position stream |
| `image_picker` | 1.2.2 | System camera capture; the gallery is never opened |

These are pinned in `apps/citizen-mobile/pubspec.yaml`. Do not upgrade or add
gallery/camera plugins for this feature.

### Android permissions and behaviour

- The main Live manifest declares `android.permission.INTERNET`,
  `android.permission.ACCESS_COARSE_LOCATION`, and
  `android.permission.ACCESS_FINE_LOCATION`.
- There is **no** `android.permission.CAMERA`. Capture launches the system
  camera intent through `image_picker`, so the app never holds a camera
  permission itself. If a device reports a camera permission error, the form
  shows a bounded message and allows submitting without a photo.
- The geolocator plugin merges a foreground location service into the manifest
  during build. The app never starts it: no background or continuous tracking
  exists, and the permission is requested only when the citizen taps **Use my
  current location**.
- The Demo flavor keeps its manifest restrictions and calls off both features:
  the report form shows that current-location capture and photo evidence are
  disabled, and no location or camera permission is requested.

### Live reporting flow

1. **Current location** — permission is requested only on an explicit tap. A
   valid WGS84 fix fills the latitude/longitude fields and shows accuracy. A
   denied, permanently denied, disabled, timed-out, or invalid fix shows a
   readable message with a retry path; manual entry always remains available.
   Coordinates prefilled from the 3D globe are preserved: if a different pair
   is already present, the app asks before replacing it.
2. **Photo** — **Take photo** opens the camera, then shows a preview with
   **Retake** and **Remove photo**. Capture is optional; cancel, denial, an
   empty file, an unsupported format, or a file above 5 MiB is reported without
   blocking submission without a photo.
3. **Submit** — the report is submitted through the existing authenticated
   endpoint. Only after the incident is accepted does the app upload the photo
   to `POST /api/v1/incidents/{id}/evidence` with progress. If the upload fails,
   the form states that the report exists and that the photo was not uploaded,
   with **Retry photo upload** and **Discard photo**. Retrying uploads only the
   photo and never resubmits the incident.

Photos are held in memory as bytes; no local file path or gallery entry is
retained, and the globe WebView never receives photo data. The server re-reads
the role and ownership for both upload and read.

### My Reports

The own-report detail screen loads evidence metadata and bytes only through the
authenticated, owner-scoped evidence routes. An incident with no evidence shows
an empty state; a failed load shows a retry action; a 401 clears the session and
returns to sign-in. Demo mode does not fetch or display evidence.

### Verification limits

The Stage M2.3 checks cover the Flutter widget/transport tests and backend API
tests in this repository. No physical Android device is currently attached, so
runtime GPS and camera behaviour on hardware was **not** verified. No new APK
was built for this stage. See
[phase-m2-unified-citizen-stage-3-report.md](phase-m2-unified-citizen-stage-3-report.md).
