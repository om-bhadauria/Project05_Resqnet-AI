# Citizen Mobile Runtime Test Report

Status: completed runtime-test milestone. This report records local test evidence only. It is **not** production-readiness validation, and it does not claim live dispatch, notification delivery, or release-build readiness.

Test date: 2026-10-28. Application: `apps/citizen-mobile` (debug build). Backend: local FastAPI on loopback with a temporary SQLite database.

All paths below are machine-specific local evidence for this run, not portable setup instructions.

## 1. Environment

- **Flutter 3.35.7 / Dart 3.9.2**, installed side-by-side at `C:\Users\ombha\develop\flutter-3.35.7` from a local clone of the official `3.35.7` tag. Dart 3.9.2 predates the Dart CLI/VM split and spawns no unsigned `dartvm.exe`, so the toolchain runs with Windows Smart App Control still enabled. Flutter 3.47.8 at `C:\Users\ombha\develop\flutter` was not modified and was not used for this test.
- **Eclipse Temurin JDK 21** at `C:\Users\ombha\develop\jdk-21`, configured only for the side-by-side SDK with `flutter.bat config --jdk-dir=...`. JDK 21 is required because the Kotlin 2.1.0 toolchain pinned by Flutter 3.35.7 cannot parse JDK 25. The system Java installation and global PATH were not changed.
- **Android emulator:** AVD `resqnet_api36`, Android 16 (API 36), x86_64, device serial `emulator-5554`. No physical device was used.
- **Backend:** FastAPI served on `127.0.0.1:8000` only, with `RESQNET_WEATHER_PROVIDER=disabled` so no outbound provider calls occurred. The emulator reached it through the host alias `10.0.2.2`.
- **Debug API address:** compiled with `--dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1` and displayed in the app as `Local API: http://10.0.2.2:8000/api/v1`.

## 2. Debug-only cleartext HTTP

The temporary project copy (`...\Temp\citizen-mobile-3357-20261028-025633`) has a debug-only manifest at `android/app/src/debug/AndroidManifest.xml` that adds `android:usesCleartextTraffic="true"` next to the existing INTERNET permission. The main manifest and the repository source were not changed.

This exception exists only in the debug build and permits plain HTTP solely for the local API. It must not ship in a release build; production traffic requires HTTPS.

## 3. Runtime checks

All nine checks passed on the emulator.

| # | Check | Evidence |
|---|---|---|
| 1 | App launches | Title, `DEMO / PROTOTYPE · NO LIVE EMERGENCY DISPATCH` banner, and report form rendered |
| 2 | API configuration displayed | `Local API: http://10.0.2.2:8000/api/v1` from the compiled `--dart-define` |
| 3 | Backend connectivity | Server log recorded login `200` and incident creation `201` |
| 4 | Valid login | `Signed in as citizen@demo.resqnet.local`; message "Local citizen session established. Reports remain demo data and start unverified." |
| 5 | Invalid login error | Red inline banner "Invalid email or password." after the server returned `401` |
| 6 | Synthetic incident submission | Success banner with reference `05c210f1-d52f-4b3a-9f3d-dc769d878ce3` |
| 7 | Unverified/demo marking | UI states the report is unverified and does not trigger emergency services; database row has `verification_status=unverified`, `is_demo=1`, `source=citizen_report_demo`, `observed_status=reported`, `estimated_risk=unknown`, timestamps in UTC |
| 8 | Network-failure handling | With airplane mode enabled, submission showed "Unable to reach the local demo API. Check the server address and connection."; network was then restored, `ping 10.0.2.2` succeeded, and `/health` returned `200` |
| 9 | No SMS/dispatch | APK declares `INTERNET` only; no SMS or telephony permissions; `app/notifications` contains no implementation; `rescue_tasks` and `rescue_task_assignments` are empty; the only audit event is `incident.created` |

Synthetic incident record: category `urban_waterlogging`, no GPS coordinates, `observed_status=reported`, `reported_at` 2026-10-28 17:54:50 UTC, reference `05c210f1-d52f-4b3a-9f3d-dc769d878ce3`.

## 4. Temporary database isolation

- Test database: `C:\Users\ombha\AppData\Local\Temp\resqnet-mobile-e2e-20261028-225237.db` (151,552 bytes), created fresh for this run and migrated with `alembic upgrade head` to schema `20261027_0001`.
- Contents after the run: 3 seeded demo users, 5 incidents (4 seeded demo fixtures plus the 1 synthetic test report), 0 non-demo incidents.
- Repository databases (`resqnet-local.db`, `test.db`, `.migration-check*.db`) retained 2026-10-27 modification times and were only inspected read-only. `backend/.env` remains absent.
- The server was bound to loopback and its access log contains only seven local requests (`/health`, three `/auth/login`, one `/incidents`).
- Demo credentials were read from `backend/.env.example` for the test and were never printed or stored in this report.

## 5. No SMS or dispatch

No SMS, external notification, real emergency alert, or dispatch request was sent. This is supported by the APK permission set (INTERNET only), the absence of notification or telephony code in the app and backend scope, an empty rescue-task state, and an audit log containing only `incident.created`. The UI states that submitted reports are unverified demo data and do not trigger emergency services.

## 6. Known limitations

- Debug build only. No release build, signing, code shrinking, or release-manifest review was performed.
- Emulator only (Android 16 x86_64 via the `10.0.2.2` host alias). No physical-device, USB/`adb reverse`, Wi-Fi, or iOS testing was performed.
- Cleartext HTTP is allowed by a debug-only manifest; the release/HTTPS path is unverified.
- The weather provider was disabled for offline isolation, so weather UI states were not exercised here.
- Session and token handling is in-memory and short-lived; persistence, refresh, and revocation were not tested.
- The emulator UI was slow at times; verification relied on screenshots cross-checked against server logs and database rows.
- This report validates the nine listed demo checks only. It does not establish production readiness, operational fitness, or live dispatch capability.

## 7. Evidence artifacts

Recorded at report time on this machine:

| Artifact | Location | Details |
|---|---|---|
| Debug APK | `C:\Users\ombha\AppData\Local\Temp\citizen-mobile-3357-20261028-025633\build\app\outputs\flutter-apk\app-debug.apk` | 141,174,979 bytes; SHA-256 `e80e12d34e12d29b5b20aad1c85a52ee43ea30c8ff2d3d906c3234e06b379a9c` |
| Test database | `C:\Users\ombha\AppData\Local\Temp\resqnet-mobile-e2e-20261028-225237.db` | 151,552 bytes |
| Server log | `C:\Users\ombha\AppData\Local\Temp\uvicorn-mobile-e2e.log` | 632 bytes |
| Source backup | `C:\Users\ombha\resqnet-backups\citizen-mobile-backup-20261028-020014.zip` | 7,271 bytes |

The backend and emulator were still running when this report was written and were not stopped:

- Backend: uvicorn (Python) process listening on `127.0.0.1:8000`.
- Emulator: `emulator.exe` and `qemu-system-x86_64.exe` for AVD `resqnet_api36`; `adb devices` listed `emulator-5554`.
- Smart App Control remained enabled.
