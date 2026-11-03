# Demo-day runbook — RESQNET AI local rehearsal

Use this for the local October 31, 2026 walkthrough. It reproduces the isolated
environment rehearsed on 2026-10-30; it is not a production or dispatch
procedure. Never describe a simulated action as a real emergency response.

## 1. What is being demonstrated

1. A citizen report arrives unverified and is stored by the local API.
2. The public website shows only the privacy-reduced projection.
3. An authorized verifier reviews and verifies it.
4. An authorized operator creates, assigns, and drives a rescue task.
5. The audit timeline shows every action.
6. The Android Live app submits to the local API; the Demo app works offline and
   says `SIMULATION — NOT SENT`.

## 2. Identities

| Role | Email (demo) |
| --- | --- |
| Citizen | `citizen@demo.resqnet.local` |
| Verifier | `verifier@demo.resqnet.local` |
| Rescue operator | `operator@demo.resqnet.local` |

The development-only demo password lives in your local untracked configuration
(the rehearsal used `RESQNET_DEMO_PASSWORD` in the run directory). Never put it
in slides, chat, screenshots, or commits. Verify it by signing in, not by
printing it.

## 3. Preflight (10 minutes before)

- [ ] Ports 8104, 5186, 5187 are free:
      `Get-NetTCPConnection -State Listen -LocalPort 8104,5186,5187 -ErrorAction SilentlyContinue`
- [ ] No unrelated service was stopped to free them.
- [ ] A **new** SQLite file path is chosen outside the repository; no existing
      application database will be touched.
- [ ] `.venv` works and the backend tests passed on this host today.
- [ ] Flutter 3.35.7, JDK 21, and the Android SDK are present (see
      `citizen-mobile-installation.md`); do not upgrade anything today.
- [ ] The two APKs exist and their SHA-256 values match
      `apks/` (Live P4 `59ad9b94…` with API `http://127.0.0.1:8104/api/v1`,
      Demo `f87dc1e8…`).
- [ ] The emulator boots with `adb reverse tcp:8104 tcp:8104`, or a physical
      phone is attached and authorized (see the blocked-phone note in §6).
- [ ] The browser has no cached service worker from a previous port.
- [ ] Weather provider is intentionally **disabled** for the demo.
- [ ] You can explain that risk is a rule-based demo heuristic.

## 4. Start the backend (isolated)

From the repository root in PowerShell. Use a fresh database path and a fresh
token secret; keep values out of shell history where possible.

```powershell
$env:RESQNET_ENV = "development"
$env:RESQNET_DATABASE_URL = "sqlite:///C:/path/to/demo-day-<timestamp>.sqlite3"
$env:RESQNET_CORS_ORIGINS = "http://127.0.0.1:5186,http://127.0.0.1:5187"
$env:RESQNET_WEATHER_PROVIDER = "disabled"
$env:RESQNET_SEED_DEMO_DATA = "true"
$env:RESQNET_TOKEN_SECRET = "<generate-a-fresh-value>"
$env:RESQNET_DEMO_PASSWORD = "<development-only-value>"

.\.venv\Scripts\alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8104
```

Check `http://127.0.0.1:8104/api/v1/health` returns `status: ok` before opening
any client. The health payload reports demo mode, not production readiness.

## 5. Serve the built web clients (two more terminals)

Build once with the tested API URL, then serve the static output. This is the
path exercised in Phase 4 on 2026-10-30.

```powershell
cd apps\main-web
$env:VITE_API_BASE_URL = "http://127.0.0.1:8104/api/v1"
npm run build
..\..\.venv\Scripts\python -m http.server 5186 --bind 127.0.0.1 --directory dist
```

```powershell
cd apps\rescue-dashboard
$env:VITE_API_BASE_URL = "http://127.0.0.1:8104/api/v1"
npm run build
..\..\.venv\Scripts\python -m http.server 5187 --bind 127.0.0.1 --directory dist
```

Run the static server with the repository `.venv` Python or any Python 3 on the
PATH. Open `http://127.0.0.1:5186/` (public) and `http://127.0.0.1:5187/`
(rescue dashboard). If either shows "Backend unavailable", do not improvise
with cached data; fix the API first.

Alternative (not re-tested in Phase 4): `npm run dev -- --port 5186 --strictPort`
with the same `VITE_API_BASE_URL`; the CORS list above already allows those
origins. Prefer the built assets for the demo because they were browser-tested.

## 6. Android devices

### Emulator

1. Start the AVD and wait for boot: `adb devices -l` must list `emulator-5554`.
2. Install the Phase 4 Live APK and the Demo APK:
   `adb -s emulator-5554 install -r apks\RESQNET-Citizen-Live-P4-8104-debug.apk`
   `adb -s emulator-5554 install -r apks\RESQNET-Citizen-Demo-0.1.0-debug.apk`
3. The Phase 4 Live APK is built for `http://127.0.0.1:8104/api/v1`, which is
   device loopback. Map it to the host before launching:
   `adb -s emulator-5554 reverse tcp:8104 tcp:8104`
   `adb -s emulator-5554 reverse --list` must show `tcp:8104 tcp:8104`.
   Repeat the reverse after every emulator restart or cable reconnect.
4. The app banner must read `Local API: http://127.0.0.1:8104/api/v1`.
5. If the app shows a black screen, force-stop and relaunch with software
   rendering:
   `adb -s emulator-5554 shell am force-stop com.resqnet.citizen`
   `adb -s emulator-5554 shell am start -n com.resqnet.citizen/com.resqnet.citizen.MainActivity --ez enable-software-rendering true --ez enable-impeller false`

Verified 2026-10-30: Live submit `e0901fbc-…49f6` (`4 → 5` rows), failed
submit while the API was stopped (`5 → 5`), retry `1b936b0d-…4d59` (`5 → 6`).
See [physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md).

### Physical phone — BLOCKED on 2026-10-30

The connected OnePlus Nord CE 3 Lite exposed only a USB MIDI function to
Windows; `adb devices` listed the emulator only. Install, Live, Demo, and SD
card copy were therefore **not run**. No security setting was changed.

To unblock before the demo:

1. Settings → About device → tap **Build number** seven times.
2. Settings → System → Developer options → enable **USB debugging**.
3. Connect USB and choose **File transfer** (not "Charging only").
4. Accept the **Allow USB debugging?** RSA prompt on the phone.
5. `adb devices -l` must show the phone serial.

Then (same artifacts as the emulator):

1. `adb -s <serial> install -r apks\RESQNET-Citizen-Live-P4-8104-debug.apk`
2. `adb -s <serial> reverse tcp:8104 tcp:8104` (check with `adb reverse --list`).
3. Sign in and submit; confirm the reference appears in the isolated database.
4. Demo: install the Demo APK, submit, confirm `DEMO-0001` /
   `SIMULATION — NOT SENT` and an unchanged database. Airplane mode is optional
   because the Demo package has no INTERNET permission.

LAN fallback (untested): bind the API to `0.0.0.0`, allow TCP 8104 on the
private network only, rebuild Live with
`RESQNET_API_BASE_URL=http://<laptop-ip>:8104/api/v1`. Do not use a public
tunnel.

## 7. Walkthrough script (about 8 minutes)

1. **Public site** — show the feed, map, risk/verification legends, and the
   "weather provider is disabled" notice. Say plainly that precision is reduced
   for unverified reports and that lower risk is not safety.
2. **Live app** — sign in as the citizen, submit a report, read the success text:
   unverified, no emergency services. Show the reference.
3. **Public site** — refresh; the new report appears as unverified with coarse
   location and a withheld description.
4. **Rescue dashboard** — sign in as the verifier, open the review queue, set
   under review, then verify with a reason. Show the timeline entry.
5. **Dashboard as operator** — sign in as the operator, create a task for the
   incident, assign an available team, move it to in progress, then completed.
   Show the combined timeline and the team availability change.
6. **Public site** — refresh; the verified report now uses the finer precision.
7. **Demo app** — switch to the Demo APK, submit, show the "nothing is sent"
   statement, and confirm the database row count did not move.
8. **Failure drill (optional)** — stop the phase-owned API, try a submission,
   show the explicit error and retained form, restart the API, retry once, and
   show exactly one new report.

## 8. Failure handling

- **Backend unavailable** — the public site shows an error and a retry action,
  not stale records. Check the API process and port.
- **Map tiles unavailable** — incident pins and risk zones remain; the banner
  says so. Do not claim the basemap is live.
- **Submission fails** — keep the form, fix connectivity, retry. A failed
  attempt does not create a row; a retry creates one. Verify in the database
  before narrating success.
- **Wrong demo state** — restart with a fresh database; never edit or truncate
  an existing one under pressure.

## 9. Shutdown

Stop only the processes you started (backend, both static servers, emulator). Keep
the SQLite file, logs, screenshots, and APKs for review. Do not run
`git clean`, do not reset the worktree, and do not delete evidence.

## 10. Known gaps to state honestly

- The physical phone was **BLOCKED** on 2026-10-30: Windows saw only its MIDI
  USB function and `adb devices` listed no phone. Use the emulator for the
  October 31 demo unless the phone is unblocked and retested. LAN networking is
  still untested.
- APKs were not copied to an SD card: no removable volume was present and the
  phone did not enumerate. Host copies and hashes are preserved.
- The production builds are static Vite bundles served over HTTP; there is no
  HTTPS, CDN, or release-signed APK.
- Rescue-task timestamps still lack an explicit UTC suffix in JSON (not shown in
  the dashboard today).
- The map's risk-error banner can read "Incident reports remain active" even
  when the feed is empty; it refers to the risk layer only.
- Risk and flood polygons are demo heuristics; weather is disabled; no SMS,
  paging, or dispatch exists.
- The public projection reduces coordinate precision; it is not anonymization.
