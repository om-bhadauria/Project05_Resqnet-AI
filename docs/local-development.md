# RESQNET AI Local Development (Phase 2)

## Prototype boundary

Phase 2 is entirely local by default. The backend uses an explicit SQLite database file through SQLAlchemy, created by the Alembic migration. It seeds four demo incidents, three demo teams, and three local demo users on first API startup. New reports, verifications, tasks, assignments, and audit events persist across server restarts in that SQLite file.

The public situation view uses a decorative demo map, not a live GIS map. The rescue dashboard is role-aware: verifier sign-in opens an organization-scoped review queue with audited verification actions and a combined incident/rescue-task timeline, while rescue-operator sign-in opens the simulated task workflow. Neither can dispatch a real team, send a notification, or contact an external service.

The one optional outbound path is the read-only weather context adapter. When enabled, the backend requests a point forecast from Open-Meteo; the free endpoint needs no API key. Set `RESQNET_WEATHER_PROVIDER=disabled` to keep the whole demo offline. Weather context never changes incidents, verification, risk polygons, or alert state.

## Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer and npm
- Flutter SDK only for the citizen-mobile source scaffold

No external database, API key, paid account, map provider, or credential is required for SQLite offline development. The weather card works without a key when enabled and can be disabled entirely; it degrades to an unavailable state when the provider or network is unavailable.

## 1. Start the API

From the repository root in PowerShell:

    python -m venv .venv
    .\.venv\Scripts\python -m pip install --upgrade pip
    .\.venv\Scripts\python -m pip install -r backend\requirements.txt
    Copy-Item backend\.env.example backend\.env
    .\.venv\Scripts\alembic -c backend\alembic.ini upgrade head
    .\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --host 127.0.0.1 --port 8000

The API runs at http://127.0.0.1:8000. CORS allows the documented Vite origins on ports 5173 and 5174. To use different local origins, set RESQNET_CORS_ORIGINS to a comma-separated list of explicit `http`/`https` origins before starting Uvicorn. Wildcard origins and malformed values fail at startup, and production requires an explicit list.

The copied backend .env is ignored by Git. The supplied development values create a local SQLite database named resqnet-local.db in the working directory and seed only local demo accounts. Change RESQNET_DEMO_PASSWORD before sharing a development environment. In production, RESQNET_DATABASE_URL, RESQNET_TOKEN_SECRET, and RESQNET_SEED_DEMO_DATA=false are required; the application intentionally has no production SQLite or in-memory fallback.

Implemented endpoints:

- GET http://127.0.0.1:8000/api/v1/health
- GET http://127.0.0.1:8000/api/v1/incidents
- GET http://127.0.0.1:8000/api/v1/incidents/{incident_id}
- GET http://127.0.0.1:8000/api/v1/incidents/review-queue
- POST http://127.0.0.1:8000/api/v1/incidents
- POST http://127.0.0.1:8000/api/v1/auth/login
- POST http://127.0.0.1:8000/api/v1/incidents/{incident_id}/verification
- PATCH http://127.0.0.1:8000/api/v1/incidents/{incident_id}/observed-status
- GET http://127.0.0.1:8000/api/v1/incidents/{incident_id}/audit
- GET http://127.0.0.1:8000/api/v1/incidents/{incident_id}/timeline
- GET http://127.0.0.1:8000/api/v1/weather/context?latitude=12.975&longitude=77.598
- GET http://127.0.0.1:8000/api/v1/rescue-teams
- GET/POST http://127.0.0.1:8000/api/v1/rescue-tasks
- POST http://127.0.0.1:8000/api/v1/rescue-tasks/{task_id}/assignments
- GET http://127.0.0.1:8000/api/v1/rescue-tasks/{task_id}/assignments
- PATCH http://127.0.0.1:8000/api/v1/rescue-tasks/{task_id}/status
- GET http://127.0.0.1:8000/api/v1/rescue-tasks/{task_id}/audit

Interactive local API documentation is available at http://127.0.0.1:8000/docs.

Weather context configuration (server-side only):

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_WEATHER_PROVIDER | open_meteo | `open_meteo` enables the keyless adapter; `disabled` keeps the demo offline. |
| RESQNET_WEATHER_BASE_URL | https://api.open-meteo.com/v1/forecast | Provider endpoint; can point at a proxy or test double. |
| RESQNET_WEATHER_TIMEOUT_SECONDS | 5 | Outbound request timeout. |
| RESQNET_WEATHER_STALE_AFTER_MINUTES | 60 | Age after which returned provider data is marked stale. |
| RESQNET_WEATHER_CACHE_TTL_SECONDS | 60 | Successful response cache TTL; set 0 to disable caching. |
| RESQNET_WEATHER_CACHE_MAX_ENTRIES | 128 | Maximum cached points, evicted least-recently-used first. |

The backend caches successful weather responses for a short TTL, keyed by coordinates rounded to three decimal places (about 110 m), so nearby repeats and refresh clicks do not each invoke the provider. Responses report `cache.status`, `cached_at`, `ttl_seconds`, and `age_seconds`; cached entries keep their original `retrieved_at` and freshness is recomputed on each hit. Failures are not cached, so provider recovery is visible immediately. The cache is in-process and resets with the API.

Abuse and size controls are enabled by default:

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_RATE_LIMIT_ENABLED | true | Enable per-client sliding-window limiting. |
| RESQNET_RATE_LIMIT_WINDOW_SECONDS | 60 | Sliding window length. |
| RESQNET_RATE_LIMIT_DEFAULT_REQUESTS | 240 | General read bucket per window. |
| RESQNET_RATE_LIMIT_AUTH_REQUESTS | 10 | Login attempts per window. |
| RESQNET_RATE_LIMIT_INCIDENT_CREATE_REQUESTS | 20 | Citizen report creations per window. |
| RESQNET_RATE_LIMIT_WEATHER_REQUESTS | 30 | Weather context requests per window. |
| RESQNET_RATE_LIMIT_REFRESH_REQUESTS | 6 | Manual live-refresh triggers per window. |
| RESQNET_RATE_LIMIT_MAX_CLIENTS | 4096 | Bound on tracked client/bucket keys. |
| RESQNET_MAX_REQUEST_BYTES | 1048576 | Maximum accepted request body size. |

Exceeding a bucket returns 429 with `Retry-After`; an oversized body returns 413. The limiter is in-memory, per process, and keyed by the direct client address, so it resets on restart and all clients behind an unconfigured proxy may share one bucket. Wait for the window, raise the relevant limit for local testing, or set `RESQNET_RATE_LIMIT_ENABLED=false` only in a trusted local environment.

### Manual live refresh of official sources

Phase 1C.2 Stage 1 lets the website refresh the registered GDACS, NASA EONET, and USGS adapters on demand. The job table comes from migration `20261030_0004`; run `alembic upgrade head` before using the feature. A database without the table still boots, but refresh endpoints return `503 refresh_unavailable`.

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_REFRESH_COOLDOWN_SECONDS | 30 | Global cooldown after a completed job; 0 disables it. |
| RESQNET_INGESTION_TIMEOUT_SECONDS | 20 | Per-provider outbound request timeout. |
| RESQNET_INGESTION_MAX_RETRIES | 1 | Retries per provider request; 0–5. |
| RESQNET_RATE_LIMIT_REFRESH_REQUESTS | 6 | Refresh triggers per client per window. |

From the website Data Sources page, use the global Refresh button to refresh all providers or a provider card's Refresh action for one. The page posts once, polls every 1.5 s, shows per-provider progress and totals, and reloads events/sources when the job finishes. A second click during a run is ignored; the server also rejects a concurrent job with `409`.

From the shell:

```
curl -s http://127.0.0.1:8000/api/v1/ingestion/refresh/status
curl -s -X POST http://127.0.0.1:8000/api/v1/ingestion/refresh \
  -H "Content-Type: application/json" -d '{"providers":["usgs"]}'
curl -s http://127.0.0.1:8000/api/v1/ingestion/refresh/<job_id>
```

Omitting the body refreshes every provider. Unknown, duplicate, or empty provider lists return `422`; a concurrent job returns `409`; the post-run cooldown returns `429 refresh_cooldown`; the trigger rate limit returns `429 rate_limited`. There is no scheduler or background polling: nothing is fetched until you press Refresh or run `python -m app.ingestion.cli --provider all`. A failed provider does not delete earlier events, and a job that is interrupted by a restart is shown as `interrupted` and must be retriggered. The trigger is unauthenticated and the limiter/worker are per process; see `docs/security.md` before exposing it beyond local use.

The showcase build never calls these endpoints and labels live refresh unavailable.

### CDSE preflight and OAuth verification (Phase 2B.1A/2B.1B)

Run this from `backend` to inspect satellite configuration and storage readiness without making any external request:

    python -m app.satellite.preflight
    python -m app.satellite.preflight --json

It reports one of `NOT_CONFIGURED`, `CONFIGURED_NOT_VERIFIED`, `AUTHENTICATED_NOT_AUTHORIZED`, `READY_FOR_AUTHORIZED_DISCOVERY`, or `BLOCKED`. `CONFIGURED_NOT_VERIFIED` means the credential shape is complete but authentication was not verified in that run; the report never claims that CDSE login works. `READY_FOR_AUTHORIZED_DISCOVERY` requires both a verified authentication in the same run and `RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED=true`, so the flag alone is never treated as proof of login. The report shows only presence, shape, and outcome, never client IDs, secrets, tokens, authorization headers, or the absolute storage path.

To run the one authorized authentication test, set the auth flag for an approved window and add `--verify-auth`:

    python -m app.satellite.preflight --verify-auth --json

That makes exactly one OAuth2 `client_credentials` POST to the configured token endpoint and no catalog, OData, S3, or download request. Without `RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED=true` the command stays offline and reports `not_authorized`. A verification succeeds only when CDSE returns a usable access token; the token is held in process memory, never returned, logged, or persisted, and the result is not stored for later runs. A successful verification does not authorize discovery or downloads.

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED | false | Explicit operator authorization for one live OAuth authentication test. It makes no request by itself. |
| RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED | false | Explicit operator authorization for a later live catalog discovery. It makes no request by itself and does not verify authentication. |

Exit codes: `0` ready for authorized discovery, `1` blocked, `2` configured but not verified, `3` not configured, `4` configuration could not be loaded, `5` authenticated but discovery not authorized. Enabling Copernicus without both `RESQNET_COPERNICUS_CLIENT_ID` and `RESQNET_COPERNICUS_CLIENT_SECRET` still fails application startup; only the preflight command relaxes that check so it can diagnose the gap.

### ASF offline discovery (Phase 2B.2B)

`RESQNET_SATELLITE_PROVIDER=asf` selects the public ASF Sentinel-1 GRD catalog adapter. It needs no credential and makes no request until an analyst submits discovery. Optional configuration:

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_ASF_CATALOG_URL | https://api.daac.asf.alaska.edu/services/search/param | ASF Search API endpoint. |
| RESQNET_ASF_TIMEOUT_SECONDS | 20 | Per-request timeout. |

ASF discovery is bounded by `RESQNET_SATELLITE_MAX_RESULTS` and the analysis window. The API exposes no documented page token, so a result set at the limit is reported as `truncated` and is never described as exhaustive. ASF download requires NASA Earthdata Login and is not implemented; no credential is read or sent. `mpc` is registered as not implemented and cannot be selected. The offline test suite uses mocked ASF responses only.

### Satellite storage (Phase 3)

Storage is disabled from the client's perspective: no live transport is shipped, so `POST /api/v1/satellite/products/{id}/download` returns `503 download_unavailable`. The storage service, capacity checks, checksum/atomic-write path, manifests, recovery, and retention are implemented and tested.

The default root is `F:\RESQNET-DATA`. It must already exist, with these child directories:

    incoming raw work derived outputs manifests logs quarantine backups .trash

Create it once from an elevated PowerShell prompt, then restrict only the root:

    New-Item -ItemType Directory -Force 'F:\RESQNET-DATA\incoming','F:\RESQNET-DATA\raw','F:\RESQNET-DATA\work','F:\RESQNET-DATA\derived','F:\RESQNET-DATA\outputs','F:\RESQNET-DATA\manifests','F:\RESQNET-DATA\logs','F:\RESQNET-DATA\quarantine','F:\RESQNET-DATA\backups','F:\RESQNET-DATA\.trash'
    icacls 'F:\RESQNET-DATA' /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F" /grant:r 'SYSTEM:(OI)(CI)F' /grant:r 'BUILTIN\Administrators:(OI)(CI)F'

Do not apply that ACL to all of `F:\`, and do not use `D:` as a source, destination, backup, or temporary location. `E:` and `F:` are partitions on the same physical NVMe disk; the quota is logical, not a second physical device.

| Variable | Default | Purpose |
| --- | --- | --- |
| RESQNET_STORAGE_ENABLED | true | Enable the storage service and capacity endpoints. |
| RESQNET_STORAGE_ROOT | F:\RESQNET-DATA | Absolute storage root; must exist and be writable. |
| RESQNET_STORAGE_QUOTA_GIB | 20 | Logical quota across `incoming`, `raw`, `work`, `derived`, `outputs`, `manifests`, `logs`, `quarantine`, and `backups`; `.trash` is excluded. |
| RESQNET_STORAGE_RESERVE_GIB | 10 | Minimum actual free space the target volume must retain. |
| RESQNET_STORAGE_MAX_PRODUCT_GIB | 3 | Maximum size of one satellite product. |
| RESQNET_STORAGE_WORK_GIB | 12 | Maximum processing workspace usage. |
| RESQNET_STORAGE_MAX_CONCURRENT_DOWNLOADS | 1 | In-process download concurrency; values above 1 are rejected. |
| RESQNET_STORAGE_DOWNLOAD_STALE_AFTER_MINUTES | 60 | Age after which a `downloading`/`verifying` row is treated as interrupted. |
| RESQNET_STORAGE_INCOMING_RETENTION_HOURS | 24 | Retention for staged files. |
| RESQNET_STORAGE_RAW_RETENTION_HOURS | 168 | Retention for raw products. |
| RESQNET_STORAGE_DERIVED_RETENTION_DAYS | 30 | Retention for derived files. |
| RESQNET_STORAGE_OUTPUT_RETENTION_DAYS | 90 | Retention for outputs. |
| RESQNET_STORAGE_QUARANTINE_RETENTION_DAYS | 30 | Retention for quarantined files. |
| RESQNET_STORAGE_TRASH_RETENTION_DAYS | 7 | Trash purge age. |

Limits above the quota, a non-absolute or missing root, or concurrency above 1 fail validation instead of silently clamping. Each allocation checks actual volume free space, quota, per-product limit, workspace limit, and reserve; nothing is deleted to make room.

The quota plus reserve must also fit the actual capacity of the target volume. When the root already exists, startup reads the volume total and refuses an unsafe split with an error naming both byte values and the setting to lower. The default `20` GiB quota and `10` GiB reserve fit the 40 GiB `F:` volume and leave roughly 10 GiB of headroom; the previous `30` + `10` combination exceeded that volume by 4,096 bytes and is now rejected. Capacity failure never deletes or moves existing data.

`RESQNET_STORAGE_ROOT` and `RESQNET_DATA_ROOT` are both accepted; set one, or set both to the same directory. Differing values are rejected rather than resolved silently. The single-process lock file `<root>/.instance.lock` is never deleted automatically. Its payload records a format version, the holder PID, acquisition time, and an opaque process-start token; the operating-system byte lock, not the file, decides ownership. A lock left by a verified-dead process is recovered by rewriting the payload under the new lock. A live PID, a reused PID with a different start token, or an unverifiable owner is refused.

New routes (analyst token required):

- GET http://127.0.0.1:8000/api/v1/satellite/storage
- GET http://127.0.0.1:8000/api/v1/satellite/products/{product_id}/storage
- POST http://127.0.0.1:8000/api/v1/satellite/products/{product_id}/download

The last route requires a `reason` and is unavailable without an injected transport. It accepts no URL, path, credential, or byte range, verifies SHA-256 and size before an atomic finalize, never overwrites an existing target, and records an audit event on success.

Storage metadata was added by the additive migration `20261101_0006_satellite_storage`. Run `alembic upgrade head` before using the storage routes. Existing catalogue rows are preserved and default to `storage_status = not_stored`; the migration creates no files and changes no product records. A database that is not migrated still boots, but storage endpoints fail closed.

Alembic now checks its SQLite target before connecting. Run migration commands from the repository root, or pass an absolute `RESQNET_DATABASE_URL`; an implicit relative default that would resolve anywhere except the repository-root `resqnet-local.db` is refused. Commands that only inspect state (`current`, `check`) never create a missing database file.

Phase 3 tests use temporary directories and mocked disk capacity only:

    .\.venv\Scripts\python -m pytest backend\tests\test_phase3_storage.py

Do not point tests at the real storage root, and do not run destructive cleanup against user data.

Timeouts, rate limits, provider errors, and malformed payloads return a safe `status: "unavailable"` payload with a reason and no invented values. Open-Meteo data is attributed as "Weather data by Open-Meteo.com" under CC BY 4.0. Provider values are model data, not rain-gauge observations, and never alter incidents, verification, or risk polygons.

Run backend tests from the repository root:

    .\.venv\Scripts\python -m pytest backend\tests

## 2. Start the main web application

Open a new PowerShell terminal:

    Set-Location apps\main-web
    Copy-Item .env.example .env
    npm.cmd install
    npm.cmd run dev -- --port 5173

Open http://127.0.0.1:5173. The default public local API URL is http://localhost:8000/api/v1. Change VITE_API_BASE_URL in the local .env only if the API runs elsewhere. The value is public configuration, not a secret.

The map column includes a read-only weather context card for the selected incident coordinates, or the Bengaluru demo center when the selected incident has no coordinates. It shows current model precipitation, a forecast window, units, retrieval time, freshness, source attribution, and safety caveats. When the selected incident changes, the card clears the previous context immediately and ignores responses for superseded requests, so a slower earlier request cannot label old data with the new target. Cache hits are labelled with their age and TTL. To verify the failure state, set `RESQNET_WEATHER_PROVIDER=disabled`, restart the API, and reload: the card reports weather unavailable while incident pins and simulated risk polygons stay visible. A stale marker appears when provider data is older than `RESQNET_WEATHER_STALE_AFTER_MINUTES`.

Below the weather card, a separate point flood-risk card shows the rule-based assessment for the same target: risk level, heuristic score, freshness, confidence, assessment time, method version, per-factor raw/normalized values, effective weights, contributions, exclusion reasons, and uncertainty notes. Unknown input is labelled "Unknown risk / Not scored" and never as low risk; "lower" is never described as safe. Stale or unavailable weather excludes the rainfall factors and the card says so; incident-only scores are preserved. Failures offer a retry and do not clear weather, incidents, or the simulated risk polygons. This card is read-only, adds no map overlay or map-click behaviour, and is independent of the synthetic polygon layer and its toggle. It is a demo/exploratory heuristic, not a validated prediction or a safety guarantee.

Check it with:

    npm.cmd run typecheck
    npm.cmd run build

## 3. Start the rescue dashboard

Open another PowerShell terminal:

    Set-Location apps\rescue-dashboard
    Copy-Item .env.example .env
    npm.cmd install
    npm.cmd run dev -- --port 5174

Open http://127.0.0.1:5174. The dashboard loads its queue only after sign-in and selects the visible experience from the authenticated role:
- **Verifier email:** `verifier@demo.resqnet.local` opens the organization-scoped incident review queue. Select a record, enter a review note, and use only the actions shown for its current state: Under Review from unverified; Corroborate, Verify, or Reject from under review; Verify or Reject from corroborated. Terminal records show no actions. The incident/rescue-task audit timeline refreshes after each transition.
- **Operator email:** `operator@demo.resqnet.local` opens the simulated rescue coordination workflow with teams, tasks, and assignments.
- **Password:** The value set in `RESQNET_DEMO_PASSWORD` in your backend environment (default documented in `backend/.env.example`).
- **Autofill note:** If your browser or password manager autofills unrelated credentials on `127.0.0.1`, clear them and enter the intended demo email manually.
The dashboard holds the signed token only in browser memory. It reloads the organization queue and timeline after mutations, and reloads teams/tasks after operator mutations. Citizen accounts are rejected by this operational client.

Check it with:

    npm.cmd run typecheck
    npm.cmd run build

## 4. Prepare and run the citizen mobile application

A debug build of the citizen mobile app was validated on a test machine using a side-by-side Flutter 3.35.7 / Dart 3.9.2 SDK: it built and ran against the local API on an Android 16 (API 36) emulator, and all nine documented runtime checks passed. See [runtime-test-citizen-mobile.md](runtime-test-citizen-mobile.md) for the environment, checks, evidence, and limitations. That run validates the demo flows only; it is not production-readiness, release-build, or physical-device validation. The cleartext HTTP exception used during the test exists only in that temporary test copy and must not be copied into release configuration; production builds must use HTTPS. The setup steps below remain the way to prepare a development machine.

### Prerequisites

- Windows 10 or 11, 64-bit, with virtualization enabled for the Android emulator.
- Flutter 3.35 or newer with Dart 3.9 or newer (the app requires Dart `>=3.9.0 <4.0.0`). Flutter 3.47.0 was the current stable release when this was written; use the current stable from the [SDK archive](https://docs.flutter.dev/install/archive).
- Git for Windows.
- Android Studio with an Android SDK platform, build tools, command-line tools, platform tools, the emulator, and a virtual device. The current Flutter Android setup guide lists API level 36 and also asks for CMake and NDK.
- Several GB of free disk space for the Flutter SDK plus Android SDK and emulator images.
- The local API from section 1 running and reachable from that platform.

iOS builds require macOS with Xcode. A Windows machine can run the Android emulator or a USB-connected Android device, but it cannot build or run the iOS simulator. The iOS instructions below apply only on a Mac.

The app uses only the Flutter SDK; it adds no third-party packages. Do not add packages to work around an SDK or emulator configuration problem.

### Install Flutter and Android tooling on Windows

Run these in PowerShell. Install Git and Android Studio first, then download the current stable Windows zip from the [SDK archive](https://docs.flutter.dev/install/archive) and adjust the file name in `$zip` to the downloaded version:

    winget install --id Git.Git -e
    winget install --id Google.AndroidStudio -e

    $zip = "$env:USERPROFILE\Downloads\flutter_windows_stable.zip"
    $destination = "$env:USERPROFILE\develop"
    Expand-Archive -Path $zip -DestinationPath $destination

    $flutterBin = "$destination\flutter\bin"
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($userPath -notlike "*$flutterBin*") {
        [Environment]::SetEnvironmentVariable("Path", "$userPath;$flutterBin", "User")
    }

Open a new terminal, then verify the toolchain and accept the Android licenses:

    flutter --version
    dart --version
    flutter doctor -v
    flutter doctor --android-licenses
    flutter emulators
    flutter devices

In Android Studio, open **SDK Manager** and install the current Android SDK platform (API 36 at the time of writing), Android SDK Build-Tools, Android SDK Command-line Tools, Android Emulator, Android SDK Platform-Tools, CMake, and NDK. Create a virtual device with an x86_64 image on an Intel/AMD host or an arm64 image on an Arm host, and choose hardware graphics acceleration. `flutter doctor` must report no errors in the Flutter and Android toolchain sections before running the app.

`flutter create` skips existing files unless `--overwrite` is supplied, so never add `--overwrite` here. This repository currently has no commits, so make your own backup or initial commit before generating platform files; Git cannot restore an overwritten file until it has a baseline commit.

### Generate platform folders and check the source

The repository intentionally contains only `lib/`, `test/`, `pubspec.yaml`, and linter configuration. Run this once from the app directory so Flutter generates `android/`, `ios/`, `.metadata`, and a project `.gitignore`:

    Set-Location apps\citizen-mobile
    flutter create --project-name resqnet_citizen --platforms=android,ios .
    flutter pub get
    flutter analyze
    flutter test

The create command preserves existing `lib/main.dart`, `test/widget_test.dart`, `pubspec.yaml`, and `analysis_options.yaml` because `--overwrite` is not passed. It adds platform scaffolding and may add a README, so review the new files before staging them. `flutter analyze` reports a non-zero exit for any issue, including info-level deprecations; the dropdown API has already been migrated to the non-deprecated parameter, but confirm the result on the installed SDK.

### API address per target

The app reads `RESQNET_API_BASE_URL` as a Dart compile-time value. When it is unset, the app falls back at runtime to `10.0.2.2` on Android and `127.0.0.1` elsewhere. The resolved address is displayed under the demo banner so a misconfiguration is visible. Trailing slashes are trimmed.

| Target | API address | Command |
| --- | --- | --- |
| Android emulator | host alias `10.0.2.2` | `flutter run --dart-define=RESQNET_API_BASE_URL=http://10.0.2.2:8000/api/v1` |
| Android device over USB | forwarded loopback | `adb reverse tcp:8000 tcp:8000`, then `flutter run --dart-define=RESQNET_API_BASE_URL=http://127.0.0.1:8000/api/v1` |
| Android/iOS device over Wi-Fi | development machine LAN address | `flutter run --dart-define=RESQNET_API_BASE_URL=http://192.168.1.20:8000/api/v1` |
| iOS simulator (macOS only) | host loopback | `flutter run --dart-define=RESQNET_API_BASE_URL=http://127.0.0.1:8000/api/v1` |

For a physical device on Wi-Fi, start the API with `--host 0.0.0.0` instead of `127.0.0.1`, allow the port through the host firewall, and use only a trusted local network. Do not expose this prototype to the public internet. `adb reverse` avoids both the LAN address and the firewall for USB Android devices. Native mobile clients do not send browser CORS preflights, but the API's host binding and firewall still determine reachability.

The app's `.env.example` is documentation only. Flutter does not load `.env` files, so the value above must be passed with `--dart-define`; the same flag works with `flutter build apk` or `flutter build ios`.

### Local HTTP permissions

`flutter create` produces a debug Android manifest with the INTERNET permission, but Android 9 and newer block cleartext HTTP by default and iOS App Transport Security blocks plain HTTP. Local development therefore needs a development-only exception in the generated platform files:

- Android: add the INTERNET permission to `android/app/src/main/AndroidManifest.xml` for non-debug builds, and enable cleartext traffic for local testing in the generated debug manifest (`android/app/src/debug/AndroidManifest.xml`):

      <manifest xmlns:android="http://schemas.android.com/apk/res/android">
          <uses-permission android:name="android.permission.INTERNET"/>
          <application android:usesCleartextTraffic="true" />
      </manifest>

  If the main manifest later sets the same attribute, resolve the manifest merger conflict with an explicit `tools:replace` rather than deleting the permission.
- iOS: in `ios/Runner/Info.plist`, add a development-only local-networking exception:

      <key>NSAppTransportSecurity</key>
      <dict>
          <key>NSAllowsLocalNetworking</key>
          <true/>
      </dict>

  If a simulator/OS version still blocks the loopback address, use `NSAllowsArbitraryLoads` only while testing locally. Never ship either exception in production; use HTTPS there.

### What the app implements

- Sign-in against `POST /api/v1/auth/login`, with the returned role checked for `citizen` before the session is accepted. The backend still enforces the role and organization on every request.
- The bearer token and the demo password are held only in widget state; neither is written to storage, printed, or included in any log or URL. The password field is cleared after a successful sign-in, and sign-out clears the session.
- Token expiry is tracked from the login response's `expires_in`. An expired session or an HTTP 401 clears the token and asks the user to sign in again.
- Request timeouts (10 second connection, 15 second request/response limits), socket failures, malformed responses, and structured API errors surface as user-readable messages instead of hanging the form.
- Form validation mirrors the API contract: description 10–1000 characters, location text up to 200 characters, flood or urban-waterlogging category, and an optional latitude/longitude pair that must both be present, finite, and within WGS84 ranges.
- Successful submission (HTTP 201) shows the incident reference and states that the operational record starts unverified and does not trigger emergency services. The standalone Demo variant still labels its local simulation explicitly and sends nothing.

The app does not capture GPS automatically, refresh or revoke tokens, persist a session, or upload evidence. Those remain later work; the backend token has no refresh or revocation endpoint in this phase.

### Manual checks

With the API running and an emulator or simulator available:

1. Launch with the correct `--dart-define`; confirm the displayed local API address matches the intended host.
2. Sign in with a wrong password, then the seeded citizen email and `RESQNET_DEMO_PASSWORD`. Confirm the password field clears on success and the sign-in form is replaced by the signed-in state.
3. Submit with a too-short description, then with only one coordinate, then with a coordinate outside WGS84 ranges. Confirm each is blocked with a specific message and no request is sent.
4. Submit a valid report with no coordinates, then one with a coordinate pair. Confirm the reference appears and the API/database records the report as unverified.
5. Use the sign-out action; confirm the sign-in form returns and a later submit is blocked.
6. Stop the API and submit; confirm a connection or timeout message appears and the button re-enables. A refused connection usually fails immediately; a hung server can take up to the configured connection and request limits (10 and 15 seconds per phase).
7. Set `RESQNET_TOKEN_TTL_MINUTES=1` on the API, sign in, wait past expiry, and submit. Confirm the app asks for sign-in again instead of retrying with an expired token.
8. Trigger the login rate limit (more than 10 attempts in a minute) and confirm the API's 429 message is displayed.


## Local demo accounts

When RESQNET_SEED_DEMO_DATA=true, the API seeds these persisted accounts only in non-production environments:

| Role | Email |
| --- | --- |
| Citizen | citizen@demo.resqnet.local |
| Verifier | verifier@demo.resqnet.local |
| Rescue operator | operator@demo.resqnet.local |

They all use the development-only value of RESQNET_DEMO_PASSWORD. These are real persisted local user records authenticated with scrypt password hashes and short-lived HMAC-signed bearer tokens. They are not production identities.

## PostgreSQL and PostGIS preparation

The PostgreSQL driver is installed with the backend dependencies. To use an explicitly provisioned PostgreSQL database, set RESQNET_DATABASE_URL to a server-side value such as postgresql+psycopg://USER:PASSWORD@HOST:5432/DATABASE_NAME, set a strong RESQNET_TOKEN_SECRET, set RESQNET_SEED_DEMO_DATA=false, and run the same Alembic command. No PostgreSQL, Supabase, or PostGIS server was available or connected during Phase 2 validation.

Incidents store WGS84 latitude/longitude plus a location_wkt handoff value, and GET /api/v1/incidents?bbox=min_longitude,min_latitude,max_longitude,max_latitude filters the public projection by its published approximate coordinates (not the stored coordinates, which would leak precision). This keeps SQLite tests dependency-free while defining a migration path to a future PostGIS geometry column and spatial index.

## Tests and migration checks

From the repository root:

    .\.venv\Scripts\python -m pytest backend\tests
    .\.venv\Scripts\python -m pytest backend\tests\test_phase3_storage.py
    .\.venv\Scripts\alembic -c backend\alembic.ini current
    .\.venv\Scripts\alembic -c backend\alembic.ini check

## Resetting local demo data

The local SQLite database is intentionally persistent. To reset it, stop the API and replace it only through a deliberate developer action, then rerun alembic upgrade head. This repository does not provide a destructive reset command.
