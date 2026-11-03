# Physical phone and production-build web validation — 2026-10-30

Phase 4 attempted the last pre-deadline gates: a physical OnePlus Nord CE 3 Lite,
fresh Live/Demo device tests, and real-browser smoke tests against the
**production builds** of both websites. This document records only observed
evidence. It does not claim a step passed because an APK exists or an app opened.

**Run directory (outside the repository):**
`C:\Users\ombha\AppData\Local\Temp\resqnet-phase4-20261030-042523`

The run directory holds `apks/`, `db/`, `evidence/`, `logs/`, `screenshots/`,
`web-builds/`, and `config/`. Nothing in this phase was staged, committed,
pushed, uploaded, or published.

## 1. Result summary

| Area | Result |
| --- | --- |
| Physical OnePlus Nord CE 3 Lite detection | **BLOCKED** — Windows sees a composite USB device with only a MIDI interface; `adb devices` never lists it. |
| Physical-phone Live/Demo tests | **NOT RUN** — blocked by detection. |
| Emulator Live/Demo regression | **PASS** — Live submit/failure/retry and Demo offline submit. |
| Production main site (built assets, real browser) | **PASS** — feed, privacy projection, backend-down, recovery. |
| Production rescue site (built assets, real browser) | **PASS** — sign-in, verifier transitions, refresh persistence, operator tasks, timeline. |
| Live persistence exactly once | **PASS** — one row per successful request; failed request wrote nothing. |
| Demo creates no backend record | **PASS** — `6 → 6` rows with the backend stopped. |
| APK copy to a writable SD card | **BLOCKED** — no removable volume and the phone did not enumerate. Host copies preserved. |
| Automated regressions | **PASS** — backend 96, main-web 35, Flutter 20; typecheck/build/analyze clean. |
| Documentation updates | Completed from this evidence; see §10. |

## 2. Isolation and environment

| Item | Value |
| --- | --- |
| Backend | `uvicorn app.main:app --host 127.0.0.1 --port 8104` from `E:\project\RESQNET-AI\backend` |
| Database | `…\resqnet-phase4-20261030-042523\db\validation-042523.db` (SQLite, 151,552 B) |
| Environment marker | `RESQNET_ENV=validation`; demo seed enabled; weather provider disabled |
| CORS allow-list | `http://127.0.0.1:5186`, `http://127.0.0.1:5187` only |
| Token secret | Regenerated for this run; the demo password was reused from the documented local demo config and never printed |
| Web build variable | `VITE_API_BASE_URL=http://127.0.0.1:8104/api/v1` |
| Static servers | `python -m http.server 5186/5187 --bind 127.0.0.1` serving the two production build folders |
| Emulator | Existing `resqnet_api36` (Android 16 / API 36, x86_64), software rendering; no wipe, no reset |

The backend and both static servers were new processes owned by this phase. The
pre-existing services on other ports were left untouched.

## 3. Physical phone: BLOCKED

Observed on 2026-10-30 (UTC 23:18, local 04:48):

```
adb devices
List of devices attached
emulator-5554   device
```

Windows PnP shows the phone's USB device but only a MIDI function:

```
Status Class FriendlyName         InstanceId
OK     MEDIA MIDI function        USB\VID_18D1&PID_4EE8&MI_00\...
OK     USB   USB Composite Device USB\VID_18D1&PID_4EE8\26ABC612
```

There is no ADB interface and no serial in `adb`. One `adb kill-server` /
`start-server` cycle was tried; nothing else on the phone was changed. No
security setting, firewall rule, or driver was modified.

**Conclusion:** install, Live submission, Demo submission, and SD-card copy on
the physical phone are **NOT RUN**, blocked at USB debugging/authorization.
Evidence: `evidence/physical-phone-connectivity.txt`.

### Steps required to unblock (user action on the phone)

1. Settings → About device → tap **Build number** seven times to enable Developer options.
2. Settings → System → Developer options → enable **USB debugging**.
3. Connect USB and choose **File transfer / Android Auto** (not "Charging only");
   the OnePlus USB preference dialog may need "USB controlled by: This device".
4. Accept the **Allow USB debugging?** RSA prompt on the phone.
5. Re-run `adb devices -l`; a serial other than `emulator-5554` must appear.

Do not weaken Smart App Control, Windows Firewall, or Android security to force
enumeration.

## 4. Production web builds

Built with no dev server in the path:

| Site | Build output | Entry asset | API literal |
| --- | --- | --- | --- |
| main-web | `web-builds/main-web/` | `assets/index-DpfBMPKD.js` (427,660 B) | `http://127.0.0.1:8104/api/v1` |
| rescue | `web-builds/rescue/` | `assets/index-Bviw2rKL.js` (244,558 B) | `http://127.0.0.1:8104/api/v1` |

SHA-256:

- `index-DpfBMPKD.js` — `74728b3c…c2b2`
- `index-D8jga3pX.css` — `7f2a6e70…a0cc`
- `index-Bviw2rKL.js` — `ebfc35be…0c39`
- `index-DZTiQZ1K.css` — `b8ae4e9a…f853`
- `validation-042523.db` — `de6705d7…c2b7`

Both bundles still contain the documented fallback literal
`http://localhost:8000/api/v1` as compiled source; runtime traffic went to 8104
because `VITE_API_BASE_URL` was set at build time. This is a build-time
configuration, not a runtime setting.

## 5. Scenario table

`<RUN>` = `C:\Users\ombha\AppData\Local\Temp\resqnet-phase4-20261030-042523`.

| # | Scenario | Device / environment | Expected | Actual | Result | Evidence | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Detect physical OnePlus Nord CE 3 Lite | Windows 11 USB, phone connected | Serial appears in `adb devices` | Only `emulator-5554`; PnP exposes MIDI only | **BLOCKED** | `evidence/physical-phone-connectivity.txt` | No ADB interface; user must enable USB debugging/authorize |
| S02 | Install/test Live on phone | Physical phone | Login, submit, reference matches DB | Not attempted | **NOT RUN** | — | Blocked by S01 |
| S03 | Install/test Demo on phone | Physical phone | `DEMO-0001`, no record | Not attempted | **NOT RUN** | — | Blocked by S01 |
| S04 | USB `adb reverse` for Live | Emulator + host 8104 | Device loopback reaches host | `host-17 tcp:8104 tcp:8104` | **PASS** | `evidence/adb-reverse-list.txt` | Same mechanism documented for the phone |
| S05 | Build/install/launch Live P4 | Emulator API 36 | App starts, shows API target | Banner `Local API: http://127.0.0.1:8104/api/v1` | **PASS** | `screenshots/emu-live-launch.png`, `emu-live-signedin.png` | Package `com.resqnet.citizen` |
| S06 | Sign in as citizen | Emulator Live | Session accepted | Report form shown, "Signed in as citizen@…" | **PASS** | `screenshots/emu-live-form-desc.png` | Password never captured |
| S07 | Submit Live report | Emulator Live + isolated API | 201, one row | Row `e0901fbc-b7c5-48e1-a170-be092b8f49f6`; count `4 → 5` | **PASS** | `screenshots/emu-live-success-scrolled.png`; `evidence/db-count-before-emulator-submit.txt`, `latest-incident-rows.json` | Reference matched DB |
| S08 | Submit with backend stopped | Emulator Live, API process stopped | Explicit error, form retained, no row | "Unable to reach the local demo API…"; count stayed `5` | **PASS** | `screenshots/emu-live-failure-result.png`; `evidence/db-count-after-failed-submit.txt` | Failed request wrote nothing |
| S09 | Retry after restart | Emulator Live, API restarted | Exactly one new row | Row `1b936b0d-7616-4df2-abaa-52c9f5124d59`; count `5 → 6` | **PASS** | `screenshots/emu-live-retry-success-scrolled.png`; `evidence/db-count-after-retry.txt` | One row per successful request |
| S10 | Public projection after verification | Built main site, API | Coarse coordinates, private fields hidden | `12.935, 77.624`, precision 110 m; no description, reporter, source, geometry | **PASS** | `evidence/public-verified-incident.json`; `screenshots/prod-main-web-verified.png` | Reduced precision, not anonymization |
| S11 | Main site feed from built assets | Edge headless, `127.0.0.1:5186` | 6 reports with labels | 6 reports; verified/unverified badges; demo banner | **PASS** | `screenshots/prod-main-web-recovered.png` | Served from `web-builds/main-web` |
| S12 | Backend-down state | Built main site, API stopped | Explicit failure, no stale data | "Backend unavailable / Failed to fetch"; weather unavailable; point risk `UNAVAILABLE` + retry | **PASS** | `screenshots/prod-main-web-backend-down.png` | Waited for the point-risk request to settle |
| S13 | Recovery after restart | Built main site, API restarted | Feed returns, banner clears | Feed reloaded with 6 reports | **PASS** | `screenshots/prod-main-web-recovered.png`; `evidence/backend-recovery.txt` | Weather stays "provider disabled" by config |
| S14 | Rescue sign-in and queue | Built rescue site, `127.0.0.1:5187` | Role-aware queue | Verifier sees 6 organization records | **PASS** | `evidence/rescue-verifier-flow.json` | Demo environment |
| S15 | Verifier transition + refresh | Built rescue site | `unverified → under_review → verified`; persists | Both transitions persisted; queue still shows Verified after refresh; audit events written | **PASS** | `evidence/rescue-verifier-flow.json`; `screenshots/prod-rescue-verifier-verified.png` | Reason recorded |
| S16 | Operator assignment/status | Built rescue site | Task created, assigned, started, completed | All four actions persisted; 7 events for the verified incident/task (8 total with the retry's creation) | **PASS** | `evidence/rescue-operator-flow.json`, `prod-rescue-audit.json`; `screenshots/prod-rescue-operator-completed.png` | Task `563e960d-…3738a`; simulated only |
| S17 | CORS allow/deny | API, HTTP requests | Allowed origin gets ACAO; other origin rejected | 5186 → 200 + `access-control-allow-origin`; `evil.example` → 400, no ACAO | **PASS** | `evidence/cors-check.txt` | Not a browser preflight test |
| S18 | Demo submit with API stopped | Emulator Demo, no INTERNET permission | Local reference, no network error, no row | `SIMULATION — NOT SENT · DEMO-0001`; DB `6 → 6` | **PASS** | `screenshots/emu-demo-ready.png`, `emu-demo-success.png`; `evidence/demo-submission-check.txt` | Stronger than airplane mode because the process cannot use INTERNET |
| S19 | Demo merged manifest | APK inspection | No `android.permission.INTERNET` | Only `…DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`; installed hash matches phase-2 APK | **PASS** | `evidence/demo-manifest-and-offline-proof.txt` | Label `RESQNET Citizen Demo` |
| S20 | APK preservation | Host filesystem | Both APKs kept with hashes | Live P4 and Demo in `<RUN>/apks/` | **PASS** | §7 | No overwrite of earlier copies |
| S21 | SD-card delivery | Host volumes + phone | Copy to a real removable volume | No removable volume; phone not enumerated | **BLOCKED** | §8 | Host preservation is the fallback |
| S22 | Backend regression | Repo `.venv` | Suite passes | 96 passed in 34.51 s | **PASS** | `logs/tests/backend-pytest.log` | External basetemp `<RUN>\pytest-tmp` |
| S23 | main-web regression | Node 22 | Tests + typecheck + build | 35 tests pass; both builds rc 0 | **PASS** | `logs/tests/main-web-*.log` | `node --test` helpers |
| S24 | Rescue regression | Node 22 | Typecheck + build | Both rc 0 | **PASS** | `logs/tests/rescue-*.log` | Vite production build |
| S25 | Flutter regression | Flutter 3.35.7 / Dart 3.9.2 | Analyze + widget tests | "No issues found"; 20 tests pass | **PASS** | `logs/tests/flutter-analyze.log`, `flutter-test.log` | 2026-10-30 |

## 6. Live persistence detail

Sequence in the isolated database:

1. Seed only: **4** incidents.
2. Live submit `e0901fbc-…49f6` → **5**. Audit `incident.created` at
   `2026-10-29 23:05:50Z`, actor `40000000-…0001`.
3. API stopped; submit fails with a visible error; count stays **5**.
4. API restarted; retry creates `1b936b0d-…4d59` → **6**.

Each successful HTTP submission produced exactly one row. The failed request
produced none. This is stronger than "the app showed a success banner": the
references printed by the app match the stored rows, and the counts were read
before and after each step.

The verifier action on `e0901fbc` then produced:

- `incident.verification_changed` `unverified → under_review` (reason recorded),
- `incident.verification_changed` `under_review → verified`,
- public detail at 3-decimal coordinates / 110 m precision with narrative,
  reporter, source, and geometry withheld.

The operator workflow added a simulated task (`563e960d-…3738a`) with
`created → assigned → in_progress → completed` audit events. No SMS, dispatch,
or external notification was configured or invoked.

## 7. APK artifacts (host-preserved)

| Variant | File | Size (bytes) | SHA-256 | Package | Label | Version | Permissions |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Live P4 | `<RUN>\apks\RESQNET-Citizen-Live-P4-8104-debug.apk` | 155,098,204 | `59ad9b94b9d481d90a63b8be1e556500e70a2e6e22f87ec118c4e5f0ecf66ada` | `com.resqnet.citizen` | RESQNET Citizen Live | 0.1.0 (1) | `android.permission.INTERNET` |
| Demo | `<RUN>\apks\RESQNET-Citizen-Demo-0.1.0-debug.apk` | 141,172,202 | `f87dc1e884dd4312c5d1c230c1a2a26d8984ec9620ac31d1130eebd641b25317` | `com.resqnet.citizen.demo` | RESQNET Citizen Demo | 0.1.0 (1) | no INTERNET |

The Demo APK is byte-identical to the phase-2 artifact and to the installed
`base.apk` on the emulator (hash rechecked). The Live APK was rebuilt for
`http://127.0.0.1:8104/api/v1` with:

```powershell
& "C:\Users\ombha\develop\flutter-3.35.7\bin\flutter" build apk --debug `
  --flavor live --target lib/main_live.dart `
  --dart-define=RESQNET_API_BASE_URL=http://127.0.0.1:8104/api/v1
```

Both are **debug-signed**; neither is a release build.

## 8. SD card: BLOCKED

`Get-CimInstance Win32_LogicalDisk` lists only the internal NVMe partitions
(C:, D:, E:; drive type 3 = fixed). There is no removable volume, and the phone
is not mounted, so no genuinely writable SD card path exists in this session.
No copy was attempted to `/storage/XXXX-XXXX/` and no assumption was made about
a card path.

**Fallback in place:** both APKs are preserved in `<RUN>/apks/` and their hashes
are recorded above. When the phone enumerates, copy with
`adb push <apk> /sdcard/Download/`, then verify with `adb shell ls -l` and a
SHA-256 comparison. Do not claim SD delivery until that succeeds.

## 9. Regressions and exact commands

| Check | Command | Result |
| --- | --- | --- |
| Backend | `.\.venv\Scripts\python.exe -m pytest backend/tests -q --basetemp="<RUN>\pytest-tmp"` | **96 passed**, rc 0, 34.51 s |
| main-web tests | `npm test` in `apps/main-web` | **35 passed**, 0 failed |
| main-web typecheck | `npm run typecheck` | rc 0 |
| main-web build | `npm run build` | rc 0 (77 modules) |
| rescue typecheck | `npm run typecheck` | rc 0 |
| rescue build | `npm run build` | rc 0 (29 modules) |
| Flutter analyze | `flutter analyze` (3.35.7) | "No issues found" |
| Flutter tests | `flutter test` | **20 passed** |

The regression `npm run build` regenerated `apps/*/dist`. The served copies in
`<RUN>/web-builds/` were not touched and still target 8104.

## 10. Documentation changes

- This document.
- `docs/demo-day-runbook.md` — emulator artifact/port updated to P4/8104 with
  `adb reverse`; physical-phone section marked blocked with unblock steps.
- `docs/release-readiness-checklist.md` — local demo gate notes for built-site
  browser tests, Demo offline proof, physical-phone/SD blockers, and sign-off row.
- `docs/citizen-mobile-installation.md` — Phase 4 artifacts, Demo-offline proof,
  and phone blocker.
- `docs/feature-status-matrix-2026-10-30.md` — added `P4` evidence code and
  links for the built-site, Live, Demo, and mobile rows.

No status was raised without runtime evidence. The physical-phone and SD-card
items remain BLOCKED/NOT RUN.

## 11. Deviations and limits

- The "production build" means an optimized Vite bundle of the SPA served over
  plain HTTP by `python -m http.server`; there is no HTTPS, CDN, or release
  signing. The site is functional but not a deployable production service.
- Browser checks were headless Edge (CDP/CLI). No visible viewport was used; the
  screenshots are full-page captures.
- CORS was verified with HTTP requests, not a browser preflight trace.
- The API log file was recreated when the backend restarted, so it covers only
  post-restart traffic; DB rows, audit events, and screenshots cover the earlier
  steps.
- Airplane mode was not toggled on the emulator for the Demo test. The installed
  Demo package has no INTERNET permission and the backend was stopped, which
  rules out network submission by construction.
- The public feed still contains the compiled fallback `localhost:8000` literal;
  runtime behavior used the build-time 8104 URL.
- Physical-phone results must be recorded only after `adb devices` shows the
  phone. This phase stopped at that gate.

## 12. Cleanup

Phase-owned services are stopped at the end of the phase: the uvicorn process on
8104, the static servers on 5186/5187, and `emulator-5554`. The database, logs,
screenshots, APKs, and build copies are preserved in the run directory. No
pre-existing service, database, APK, or evidence was deleted, moved, or
overwritten; nothing was staged or committed.
