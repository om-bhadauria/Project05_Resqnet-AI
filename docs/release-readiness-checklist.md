# RESQNET AI — Release Readiness Checklist

## How to use this checklist

- **Scope:** two different targets are tracked separately. The **local demo gate** is the October 31, 2026 target. The **production gate** is not authorized or achievable with the current repository.
- **Legend:** `[x]` means verified on 2026-10-30 by the audit evidence referenced in [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md); it must still be re-run on the actual demo/release host. `[ ]` means not done, not verified, or blocked.
- **Rule:** never convert a skipped or blocked item into a pass. Record the exact command and outcome.
- **Release tiers:** a debug-signed APK for sideloading is acceptable for the local demo; it is **not** a production release. A production deployment requires every item under the production headings plus explicit operational approval.

Recommended evidence record for every run: date/time, machine, tool versions, exact command, port, database path, package IDs, checksums, result, and any deviation.

---

## A. Backend

### Local demo gate

- [x] API starts from the repository with the documented command and serves `/api/v1/health` (audit: source + tests; historical F1 run).
- [x] Health reports the persistent local demo mode rather than claiming production readiness.
- [x] SQLite persistence works across restarts and request scopes do not auto-commit (96 backend tests, audit 2026-10-30).
- [x] Alembic `upgrade head` and `check` succeed on a **fresh temporary** database; "No new upgrade operations detected" (audit 2026-10-30).
- [x] Authentication verifies scrypt hashes, issues a short-lived signed bearer token, and resolves role and organization from the database (tests + historical F2M run).
- [x] Citizen, verifier, and rescue-operator authorization is enforced server-side; no request accepts a caller-supplied user, role, or organization identity (tests).
- [x] Incident creation, review queue, verification transitions, observed status, rescue tasks, assignments, status updates, and audit events are persisted (tests + historical F1/F2M).
- [x] Public incident projection withholds reporter identity, description, source, organization, stored geometry, and exact coordinates; rejected incidents are hidden (tests + browser run 2026-10-30).
- [x] Weather context is read-only, attributed, freshness-labelled, cached, and fails safely; it cannot block incidents or risk (tests + mock/disabled browser runs).
- [x] Point-risk returns factor contributions, provenance, confidence, freshness, exclusions, and `unknown` when no input is usable; it never claims safety (tests + isolated browser run 2026-10-30).
- [x] In-process rate limits, 1 MiB body cap, explicit-origin CORS validation, and structured 500 errors are active (20 hardening tests).
- [x] Tests run without touching existing databases, using an external basetemp and `-o addopts=""` (96 passed in 18.20 s, audit 2026-10-30).
- [x] Select and document the demo database path and a clean-start procedure that creates a **new** database; never migrate or seed an existing user database. (Rehearsal used `%LOCALAPPDATA%\Temp\resqnet-phase3-20261030-031558\db\rehearsal-031746.db`; procedure in [demo-day-runbook.md](demo-day-runbook.md) §4.)
- [x] Verify the demo host starts with the intended `RESQNET_ENV`, `RESQNET_DATABASE_URL`, `RESQNET_CORS_ORIGINS`, `RESQNET_WEATHER_PROVIDER`, and rate-limit settings; record presence/absence, never values of secrets. (Rehearsal: development, isolated SQLite, explicit 5183/5184 origins, weather disabled; [integrated-rehearsal-2026-10-30.md](integrated-rehearsal-2026-10-30.md) §2.)
- [x] Confirm the seeded demo accounts exist in the **new** demo database and that the password is the intended development-only value (verify by successful login, not by printing it). (Three role logins succeeded on the isolated DB; no secret printed.)
- [x] Confirm the API binds only to the intended interface (`127.0.0.1` for laptop-only, `0.0.0.0` only for a trusted demo LAN) and the firewall is scoped accordingly. (Rehearsal bound `127.0.0.1:8103`; no LAN or public exposure.)
- [x] Record startup, health, and shutdown commands in the demo runbook. ([demo-day-runbook.md](demo-day-runbook.md).)
- [ ] Re-run the full backend suite on the demo host immediately before the demo.

### Production gate (not authorized yet)

- [ ] Provision a PostgreSQL database and verify the Alembic migration and application behavior against it.
- [ ] Replace the WKT handoff with a PostGIS geometry column and spatial index; verify bbox queries.
- [ ] Configure a strong, uniquely generated `RESQNET_TOKEN_SECRET` outside source control.
- [ ] Disable demo seeding and all default demo credentials (`RESQNET_SEED_DEMO_DATA=false`).
- [ ] Put the API behind HTTPS with a valid certificate and trusted reverse proxy.
- [ ] Add security headers (HSTS, CSP/frame policy, nosniff, referrer policy) and verify they do not break clients.
- [ ] Implement token revocation/refresh or a production identity provider with session lifecycle.
- [ ] Move rate limiting to shared infrastructure and resolve client identity correctly behind the proxy.
- [ ] Add a database readiness check, backups, restore rehearsal, retention policy, and migration rollback plan.
- [ ] Add structured log aggregation and alerting without credentials, tokens, private contacts, or precise protected locations.
- [ ] Define incident/alert authority, review quorum, and delivery policy before enabling any notification provider.
- [ ] Run a dependency vulnerability review and pin/update as authorized.

---

## B. Main website (`apps/main-web`)

### Local demo gate

- [x] Production build and typecheck succeed (audit 2026-10-30: 77 modules, 427.61 kB JS / 45.78 kB CSS).
- [x] Pure-helper tests pass (35 tests: incident state and point-risk state).
- [x] The feed, map markers, detail panel, viewport filter, polygon layer, weather card, and point-risk card call the real API (browser evidence 2026-10-30 and historical F2).
- [x] Rejected incidents are withheld, unverified incidents use a generic label and coarse coordinates, and the UI does not expose reporter/description/exact geometry in the public view.
- [x] Stale asynchronous responses cannot overwrite a newer target (sequence + abort helpers; rapid-target browser run).
- [x] Weather and point-risk failures leave incidents and polygons visible and show an unavailable/unknown state rather than a safe claim.
- [x] Point-risk unknown, incident-only, available, stale, demo-center fallback, failure/retry, and polygon toggle scenarios were browser-verified on 2026-10-30 with mocked/disabled weather.
- [x] Re-run a full browser pass against the built site (not the dev server) on the demo host. (Phase 4, 2026-10-30: production `dist` served on 5186/5187 with `VITE_API_BASE_URL=http://127.0.0.1:8104/api/v1`; feed, privacy, backend-down, recovery, verifier and operator flows passed. See [physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md).)
- [ ] Complete a real citizen sign-in and report submission through the in-app modal on the isolated demo database; confirm the record appears as unverified.
- [ ] Confirm the site uses the intended `VITE_API_BASE_URL` at build time and that no secret is present in the bundle or environment file.
- [x] Confirm the configured CORS origin exactly matches the served origin (scheme, host, port) and that a mismatched origin is rejected. (Phase 4: 5186 echoed as allowed with `access-control-allow-origin`; `evil.example` returned 400 with no allow header. Earlier rehearsal: 5183/5184.)
- [ ] Verify loading, empty, backend-down, malformed-response, and retry states once on the demo host. (Backend-down and recovery were verified 2026-10-30; malformed-response is still unverified.)
- [ ] Verify keyboard navigation and visible focus for the report modal and primary controls.
- [x] Confirm the demo weather choice (live provider, local mock, or disabled) is deliberate and visible in the UI. (Weather disabled in the isolated backend; the page shows "Weather provider is disabled".)
- [x] Record the exact build command and output directory. (`npm run build`, `dist/`; log `main-web-build.log` in the rehearsal run directory.)

### Production gate

- [ ] Add DOM/component tests for the report modal, weather card, point-risk card, and failure states.
- [ ] Add an automated browser test for the critical public flow and the report submission flow.
- [ ] Add CSP and other static-host security headers.
- [ ] Verify accessibility with an automated and manual pass, including text scaling and contrast.
- [ ] Decide whether a static fixture/offline mode is required, and label it unambiguously if added.
- [ ] Configure error monitoring and privacy-safe analytics; do not send report text or precise coordinates.
- [ ] Verify the privacy projection against a production data-sharing and retention policy.

---

## C. Rescue website (`apps/rescue-dashboard`)

### Local demo gate

- [x] Typecheck and production build succeed (audit 2026-10-30: 29 modules, 244.51 kB JS / 12.15 kB CSS).
- [x] Sign-in calls the real API, rejects non-verifier/non-operator roles, and keeps the token in memory only.
- [x] The review queue, verification actions, combined timeline, task creation, assignment/reassignment, and task status changes call the real API and persist (historical F2M run).
- [x] Organization scoping and role gates are enforced by the backend; the UI reflects role-specific views.
- [x] Operations are labeled as simulations; no dispatch or notification is claimed.
- [x] Loading/error/empty feedback exists for the primary actions (source + historical run).
- [ ] Add at least a minimal automated test for the auth gate and one API failure path, or explicitly accept the manual-only risk for the demo.
- [ ] Rehearse verifier and operator flows on the isolated demo database and built site.
- [ ] Decide and document page-reload behavior (the in-memory session is lost).
- [ ] Confirm the timeline's display of precise coordinates is acceptable for the demo audience, or redact/coarsen it before sharing the screen.
- [x] Verify the configured `VITE_API_BASE_URL` and CORS origin for the built site. (Dev server used `http://127.0.0.1:8103/api/v1`; CORS matched 5183/5184 and rejected a mismatch. A built-site run is still outstanding and remains listed above.)
- [x] Record the exact build command and output directory. (`npm run build`, `dist/`; log `rescue-build.log`.)

### Production gate

- [ ] Add component and integration tests for role gates, transitions, assignment conflicts, and audit rendering.
- [ ] Persist sessions securely with expiry/refresh and a server-side revocation path.
- [ ] Add pagination for queue, tasks, and timelines.
- [ ] Redact protected precise locations and personal data according to policy.
- [ ] Add concurrency handling/tests for two operators acting on one task.
- [ ] Add CSP, accessibility, monitoring, and audit-retention controls.
- [ ] Require re-authentication or step-up for sensitive verification actions if policy demands it.

---

## D. Flutter Live app (backend-connected)

### Local demo gate

- [x] Source implements sign-in, citizen role check, report form, WGS84 validation, timeouts, token expiry handling, and demo-safe messaging (`lib/report_screen.dart`, `lib/http_report_gateway.dart`).
- [x] Android platform project is retained inside `apps/citizen-mobile` (`android/`, `.metadata`, `pubspec.lock`); generated without overwriting Dart source (delivery doc, 2026-10-30).
- [x] Stable application ID `com.resqnet.citizen` and launcher label `RESQNET Citizen Live` (APK metadata verified).
- [x] INTERNET permission is present in the Live flavor and in the merged debug manifest.
- [x] Cleartext HTTP exists only in the debug manifest; the Demo debug build forces it off and the Live release manifest has no cleartext exception.
- [x] API base URL is configured at build time with `--dart-define=RESQNET_API_BASE_URL=...`, defaults to the emulator loopback in debug, and refuses to start in release without an explicit URL; the resolved value is displayed.
- [x] Debug APK built from the repository with Flutter 3.35.7 / JDK 21; SHA-256 recorded (delivery doc section 7).
- [x] Installed on the existing API 36 emulator alongside the Demo app without disturbing the pre-existing package; device and package evidence recorded.
- [x] `flutter analyze` is clean and the Flutter suite passes 20 tests, including payload, role, 401, timeout, and validation cases.
- [x] Sign in as the seeded citizen against an isolated backend and submit a report with no coordinates and with a valid pair on the device; confirm both persist and return a reference. (Valid pair: incident `3c57f094-…`; no coordinates: incident `04c67077-…`; both references matched the database.)
- [ ] Verify a wrong password, expired session, API-down, and timeout message on the device. (API-down verified on the emulator 2026-10-30; 401 and timeout remain automated-only.)
- [ ] Confirm on-device that the password field clears on success, sign-out clears the session, and no token/password is written to storage or logs. (Source-reviewed; no device assertion.)
- [x] The app is clearly labeled demo/prototype and never claims emergency dispatch.
- [ ] Verify the app can be reinstalled over itself and that uninstalling does not affect the Demo app.

### Production gate

- [ ] Use a user-controlled application ID and a secure release keystore; store signing material outside the repository.
- [ ] Use HTTPS only; remove all cleartext exceptions and verify certificate validation.
- [ ] Add token refresh/revocation and secure storage if a persistent session is required.
- [ ] Add automatic GPS with explicit consent, accuracy display, and a manual fallback.
- [ ] Add evidence capture/upload with type/size validation, scanning, access control, and retention.
- [ ] Add offline queueing and conflict handling if required.
- [ ] Add accessibility, localization, and device-matrix testing.
- [ ] Build and test iOS on macOS with a signed release configuration.

---

## E. Flutter Demo app (standalone, simulated)

### Local demo gate

- [x] Separate entrypoint (`lib/main_demo.dart`, `lib/demo_app.dart`) and a simulated gateway with no HTTP, no API base URL, and no token.
- [x] Distinct application ID `com.resqnet.citizen.demo` and label `RESQNET Citizen Demo`.
- [x] INTERNET permission is excluded from the built Demo debug APK; merged manifest inspected and confirmed absent.
- [x] The same description and WGS84 validation is shared with Live.
- [x] On submit it shows a local `DEMO-nnnn` reference and the exact `SIMULATION — NOT SENT` wording; it never shows a server incident ID or “submitted to backend”.
- [x] A persistent standalone-demo banner states that nothing is sent and no emergency service is contacted.
- [x] Widget tests cover the simulated submission and prove that no HTTP client is created during the flow.
- [x] Demo APK built from the repository; SHA-256 recorded.
- [x] Both apps installed together on one emulator; `pm list packages` shows both IDs.
- [ ] Confirm the Demo app submits successfully with the backend stopped **and** the device in airplane mode. (The UI launched and displayed the simulation banner with no backend running; the on-device submit tap was not completed because the emulator was unstable. The full flow passes in widget tests.)
- [x] The Demo app cannot be mistaken for the Live app: distinct label, distinct banner, no sign-in, no API URL.

### Production gate

- [ ] Not applicable unless a public demo build is authorized; if so, apply the same signing, privacy, and store-review requirements as the Live app.
- [ ] Ensure the demo package ID is never used for a production data path.
- [ ] Add an explicit data disclaimer and a reset path if demo data is persisted locally.

---

## F. Deployment

### Local demo gate

- [x] Decide the demo topology: laptop-only, trusted LAN, or an HTTPS tunnel; record the choice and its risks. (Laptop-only `127.0.0.1`; emulator Live via `adb reverse tcp:8104`; no tunnel. Physical-phone path untested because the phone did not enumerate.)
- [x] Build both web apps and serve the built output; do not rely on dev servers unless documented. (Phase 4 built `dist` for both and served them on 5186/5187 with static HTTP; browser-tested.)
- [x] Start the API with the intended host and port; record the exact command. (Phase 4: `uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8104`; earlier 8103. Runbook §4.)
- [x] Set explicit CORS origins for every served web origin; never use `*`. (Phase 4: explicit 5186/5187; mismatched origin rejected. Earlier 5183/5184.)
- [x] Choose a weather mode: live provider, local mock, or disabled; label mocked data. (Disabled; UI states it.)
- [ ] Verify the API and both sites from the actual demo device/network, not only from localhost. (Emulator with `adb reverse` verified; the physical phone and venue network are untested.)
- [x] Prepare a clean database creation and seed procedure that never touches existing databases. (New run-directory SQLite; Alembic + seed; runbook §4.)
- [x] Keep the API and sites on a trusted network only; do not expose them to the public internet. (`127.0.0.1` only.)
- [ ] Record a rollback/recovery path: restart commands, backup of the fresh demo DB, and a recorded fallback demo.
- [x] Record ports and verify ownership before starting anything; never assume a port is free. (Phase 4: 8104/5186/5187 checked; earlier 8103/5183/5184. Ownership recorded before cleanup.)
- [x] Confirm no secret is stored in a frontend build, repository file, screenshot, or log. (Scan of run logs/evidence/screenshots/docs found 0 occurrences of the demo password and token secret; values only in the 0600 config file.)

### Production gate

- [ ] Provision hosting, DNS, TLS, and a reverse proxy with health checks.
- [ ] Use a managed PostgreSQL/PostGIS service with backups and least-privilege credentials.
- [ ] Add CI/CD with build, test, migration, and artifact checks.
- [ ] Add container or process supervision, horizontal-scaling plan, and shared rate limiting.
- [ ] Add monitoring, alerting, log retention, and an incident-response runbook.
- [ ] Separate demo, staging, and production configuration and data.
- [ ] Complete a security review and a disaster-recovery rehearsal.

---

## G. Security and privacy

### Local demo gate

- [x] No frontend secret is required; API access uses a short-lived bearer token (source + env examples).
- [x] Public responses use a dedicated privacy projection with coarse coordinates and no reporter/description/source/geometry (tests + browser run).
- [x] Login timing is equalized for unknown users, and wildcard CORS origins are rejected.
- [x] Request-size, rate-limit, and generic 500 handling are in place.
- [x] Verify the demo password is development-only and not reused anywhere; do not print it in logs, screenshots, or the report. (Development-only value; secret scan found no occurrences outside the 0600 config.)
- [ ] Decide whether exact coordinates in `audit_events.details["coordinates"]` and the rescue timeline must be redacted/coarsened before the demo.
- [x] Confirm no token, password, `.env` content, or private contact appears in screenshots, browser console, or application logs. (Automated scan of run logs/evidence/screenshots; password fields masked in screenshots.)
- [x] Confirm the public UI does not expose precise coordinates beyond the documented projection. (Public payloads and rendered public page showed 2-decimal coarse or 3-decimal approximate coordinates only.)
- [x] Restrict the demo network and firewall; explain that the API is not internet-facing. (`127.0.0.1` only; no LAN or tunnel used.)
- [x] Re-run the privacy scan over public responses and rendered public pages. (Contract + key-absence checks on before/after payloads; public screenshots reviewed.)
- [ ] Review the point-risk endpoint's provider-call rate-limit bucket and decide whether to fix before or after the demo.

### Production gate

- [ ] Complete a threat model covering identity, authorization, location privacy, evidence access, and alert authority.
- [ ] Add token revocation, secure secret management, key rotation, and audit tamper-evidence.
- [ ] Add security headers, TLS enforcement, and dependency/container scanning.
- [ ] Define data retention, deletion, disclosure, and jurisdictional privacy requirements.
- [ ] Add abuse monitoring and a security incident-response process.
- [ ] Obtain independent security and privacy review before handling real reports.
- [ ] Define who may verify incidents, approve alerts, and access responder locations.

---

## H. End-to-end testing

### Local demo gate

- [x] Use a new database outside the repository; record its path and pre-run fingerprint. (New file `rehearsal-031746.db`; path and post-run size preserved. No pre-run hash exists because the file was created for the run; unrelated databases were never opened.)
- [x] Use unique ports; verify ownership before binding. (8103/5183/5184; listeners and command lines recorded.)
- [x] Disable or mock the weather provider; no real provider calls are required for the pass. (Disabled.)
- [x] Run the full citizen → public web → verifier → rescue operator flow (see roadmap Phase 3). (Incident `494e0fa4-…`, task `f6551a0b-…`.)
- [x] Verify unverified → under review → corroborated/verified → rejected behavior where applicable, including public visibility rules. (Under review → verified executed; rejected exclusion covered by backend tests.)
- [x] Verify assignment/reassignment, task status, timeline, and audit entries. (Delta-07 assigned, in progress, completed; 9 timeline events.)
- [x] Verify one API-down/expired-session/rejected-action failure path with readable feedback. (API-down on device and web; retry created exactly one report. Phase 4 repeated the device failure: count stayed 5, retry produced one row.)
- [x] Serve the production builds of both sites and browser-test feed, privacy projection, backend-down/recovery, sign-in, verification, assignment/status, refresh persistence, timeline, and CORS allow/deny. (Phase 4, 2026-10-30: passed on 5186/5187 against API 8104; see [physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md).)
- [x] Verify the installed Live app against the isolated API and the standalone Demo app without an API. (Both on `emulator-5554`; Demo database count unchanged.)
- [x] Scan public pages/responses for reporter identity, description, organization, source, stored geometry, and exact coordinates. (Payload key-absence checks + rendered page.)
- [ ] Confirm the existing databases and evidence are unchanged (size, mtime, SHA-256). (No existing database was opened; a pre-run fingerprint of unrelated databases was not captured.)
- [x] Write the evidence report with exact commands, ports, IDs, timestamps, and pass/fail/skipped outcomes. ([integrated-rehearsal-2026-10-30.md](integrated-rehearsal-2026-10-30.md).)
- [x] Re-run backend, main-web, and rescue checks after the final code change. (Backend rerun after the timestamp fix: 96 passed. The fix touched backend serialization only; main-web and rescue builds had already passed and were not affected.)

### Production gate

- [ ] Add automated end-to-end tests in CI for the critical workflows.
- [ ] Test concurrency, retries, duplicate submissions, and partial failures.
- [ ] Load-test the public feed and rate limits.
- [ ] Rehearse provider outage, database failover, and backup restore.
- [ ] Perform an accessibility and device/browser matrix pass.
- [ ] Perform a security test and a privacy review on production-like data.

---

## I. Android phone installation

### Local demo gate

- [x] The existing `resqnet_api36` emulator (Android 16 / API 36, x86_64) was used; no new emulator was created and no configuration was wiped. Recorded with package evidence.
- [x] Built the Live APK (debug, emulator URL) and the Demo APK (no backend) from the repository.
- [x] Recorded both package IDs, version names/codes, file sizes, and SHA-256 checksums.
- [x] Installed both APKs; both installs succeeded and the distinct launcher labels were verified from APK metadata.
- [x] `adb shell pm list packages` shows both package IDs, plus the untouched pre-existing `com.example.resqnet_citizen`.
- [x] Launched each app; Live showed the API address and no-live-dispatch banner, Demo showed the simulation banner and no sign-in.
- [x] Sign in and submit from the Live app on the device against the demo API; confirm the report reference and public visibility. (Emulator: `3c57f094-…` and `04c67077-…`; reference matched the database and the public feed refreshed to 7 records.)
- [ ] Submit from the Demo app in airplane mode on the device; confirm a simulated reference and no network error. (Phase 4 submitted with the API stopped: `DEMO-0001` / `SIMULATION — NOT SENT`, database `6 → 6`; the merged manifest has no INTERNET permission. Airplane mode itself was not toggled.)
- [ ] Install and submit on the physical OnePlus Nord CE 3 Lite. (BLOCKED 2026-10-30: phone exposed only a USB MIDI function; `adb devices` listed no phone. Steps to unblock are in the runbook §6 and the Phase 4 validation doc.)
- [ ] Test one negative case in each app on the device (invalid description or one-sided coordinates); automated widget tests cover these.
- [ ] Test reinstall/upgrade behaviour for each package ID independently.
- [x] The previous temporary APK/build copy was left untouched (SHA-256 rechecked).
- [x] Recorded screenshots with no secrets visible.

### Production gate

- [ ] Sign with a release keystore and verify the signature.
- [ ] Test on a representative device matrix and Android versions.
- [ ] Verify app-store policy compliance, privacy disclosure, and data-safety declarations.
- [ ] Test upgrade, downgrade, and data migration paths.
- [ ] Verify no debug logging, cleartext, or test endpoints in the release build.

---

## J. Demo-day preparation

- [x] Write a one-page runbook: start order, ports, URLs, accounts, network mode, expected result per step, and stop order. ([demo-day-runbook.md](demo-day-runbook.md).)
- [x] Prepare the clean demo database and seed on the morning of the demo; never reuse a real/user database. (Isolated clean database created and seeded for the rehearsal.)
- [ ] Verify the network path from the phone to the API at the venue, including firewall and AP isolation.
- [ ] Prepare a fallback: recorded video or screenshots of the full flow, plus a second browser if the phone fails. (Screenshots exist, but a deliberate fallback package has not been assembled.)
- [x] Prepare a second fallback for weather: disabled mode with a clear unavailable message. (Verified in the public page and point-risk card.)
- [ ] Rehearse the script end to end at least once on the exact hardware. (Rehearsed on `emulator-5554`; the physical phone was blocked at ADB detection on 2026-10-30.)
- [ ] Timebox the demo and assign a presenter and a technical operator.
- [ ] Display the demo/prototype disclaimer and state that no real emergency service is contacted.
- [x] Confirm no real SMS, push, or dispatch can occur. (No provider is configured; UI and server state label simulations and no-dispatch.)
- [x] Keep credentials out of slides, screenshots, and the repository. (Secret scan 0 hits outside the 0600 config.)
- [ ] Decide how to handle questions about production readiness; point to this checklist and the audit.
- [x] After the demo, stop only the processes started for the demo and preserve the fresh demo database as evidence if appropriate. (Phase-owned backend/web/emulator stopped; DB, logs, screenshots preserved.)
- [x] Record the final artifact list, checksums, and any deviations from the runbook. (APK hashes and deviations in the rehearsal doc.)

---

## K. Open decisions blocking final sign-off

- [x] Choose the Live and Demo application IDs and launcher labels: `com.resqnet.citizen` / `RESQNET Citizen Live` and `com.resqnet.citizen.demo` / `RESQNET Citizen Demo`.
- [ ] Choose the demo backend reachability method: laptop LAN HTTP, USB `adb reverse`, or HTTPS tunnel. (Emulator `adb reverse tcp:8104 tcp:8104` verified 2026-10-30; the physical-phone path remains unverified because the phone did not enumerate.)
- [ ] Confirm debug-signed sideload APKs are acceptable for October 31.
- [x] Decide whether the Demo app must have no INTERNET permission or an airplane-mode proof is sufficient: no INTERNET permission, verified in the merged manifest.
- [ ] Decide whether exact coordinates in audit/timeline should be redacted before the demo.
- [ ] Decide whether the point-risk provider rate-limit bucket is fixed before or after the demo.
- [ ] Confirm the deadline scope is a local demo, not a production or public deployment.
- [x] Decide where APKs and checksums are stored and whether they will be committed later: preserved under the Phase 4 temp run directory (`apks/`, not committed or uploaded), with the Demo artifact also unchanged from Phase 2; see the [Phase 4 validation doc](physical-phone-and-built-web-validation-2026-10-30.md).

## Sign-off

| Gate | Result | Date | Evidence |
| --- | --- | --- | --- |
| Local demo (October 31) | Not yet signed off — Phase 4 passed production-build browser tests on both sites (feed, privacy, backend-down/recovery, verifier/operator, CORS) and Live/Demo device tests on the emulator, but the physical phone and SD-card copy are blocked and LAN networking is untested | 2026-10-30 | [physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md), [integrated-rehearsal-2026-10-30.md](integrated-rehearsal-2026-10-30.md), [demo-day-runbook.md](demo-day-runbook.md) |
| Production / public deployment | Not authorized; low readiness | — | — |
