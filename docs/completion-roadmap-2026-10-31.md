# RESQNET AI — Completion Roadmap (2026-10-30 → 2026-10-31)

## 1. Purpose and assumptions

This roadmap turns the findings in [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md) into a deadline-focused sequence. The core deadline is **October 31, 2026**; November 1 is reserved for features and polish.

Assumptions, based on verified evidence:

- "Complete" means a **locally hosted, evidence-backed demo** on a laptop plus an **installable Android citizen app**, not a production disaster-response deployment.
- The API, both websites, the database schema, and the point-risk/weather features already exist and pass their available checks (96 backend tests, 35 main-web tests, both web builds, Flutter test/analyze in a temporary build copy).
- The only core deliverable that cannot currently be produced from the repository is the Android application: `apps/citizen-mobile` has no platform folders, no application identity beyond the source, and no APK inside the repository.
- Existing databases, running services, emulators, and runtime evidence must not be disturbed. Every new runtime test uses a new database, a unique port, and a preserved artifact location.
- We do not disable Smart App Control, upgrade Flutter, or change project dependencies to make the deadline.
- iOS is out of scope for October 31 because this workspace is Windows and has no macOS/Xcode host.

Explicitly **out of scope before October 31**: PostgreSQL/PostGIS provisioning, public HTTPS hosting, production identity provider, token refresh/revocation, shared/multi-worker rate limiting, real SMS or push delivery, satellite imagery, evaluated ML models, automatic GPS capture, evidence upload, offline queueing, and iOS builds.

## 2. Critical path

```
Phase 2  Mobile packaging: Live + Demo APKs, coexistence, smoke test
   |
   v
Phase 3  Integrated end-to-end rehearsal on isolated services
   |
   v
Phase 4  Evidence, documentation truth, demo runbook, low-risk hardening
   |
   v
October 31 demo gate
```

Only Phases 2 and 3 are strictly on the critical path. Phase 4 documentation can start in parallel, but its final wording depends on Phase 2/3 results. Phase 5 is post-deadline.

## 3. Phase 2 — Installable citizen mobile delivery (critical)

**Objective:** make the citizen app a repository-owned, buildable Android project with two installable, clearly distinct variants: a backend-connected **Live** app and a standalone **Demo** app that never claims to submit real reports.

**Why this is first:** it is the only core scope item that currently exists only as source and only in a temporary build copy. It blocks the phone demo and the integrated rehearsal. No backend or web rewrite is required, so it is the highest-value remaining work.

**Estimated effort:** 6–9 focused hours, including builds and install checks. This is an estimate, not a measured result.

### Work packages

| # | Package | Depends on | Output |
| --- | --- | --- | --- |
| 2.1 | Preserve the baseline | — | Fingerprint of the existing temp APK/build copy; no file overwritten |
| 2.2 | Generate platform project in `apps/citizen-mobile` | 2.1; verified Flutter 3.35.7 + JDK 21 | `android/`, `.metadata`, lockfile; existing `lib/`, `test/`, `pubspec.yaml`, `analysis_options.yaml` preserved |
| 2.3 | Define Live and Demo identity | 2.2; user decision on application IDs | Two package IDs, two launcher labels, two version/build configurations |
| 2.4 | Split the API boundary | 2.2 | Shared report screen; HTTP gateway for Live; simulated gateway for Demo |
| 2.5 | Configure networking and manifests | 2.3, 2.4 | Live can reach the chosen API; Demo makes no network calls; release builds never allow cleartext |
| 2.6 | Build and test artifacts | 2.3–2.5 | Live APK, Demo APK, checksums, exact build commands |
| 2.7 | Install and coexistence smoke test | 2.6; isolated backend | Both apps installed on one device/emulator; Live sign-in + report succeeds; Demo simulates locally |
| 2.8 | Document and preserve evidence | 2.7 | New runtime evidence doc; updated setup docs; no inflated release claims |

### Required behavior

- **Live app:** backend-connected. Keeps the existing citizen sign-in, role check, 10–1000 character description, optional location text, optional WGS84 pair, 10/15 second timeouts, expiry handling, and unverified/demo messaging. It displays the resolved API address. It does not persist the token or password.
- **Demo app:** standalone. No sign-in against a server, no HTTP client, no INTERNET permission (or a documented airplane-mode proof if a platform constraint prevents removal). Submission validates the same fields and returns a locally generated reference clearly marked **SIMULATION — NOT SENT**. It must never display an API reference, a real incident ID, or wording such as "submitted to the backend".
- **Both:** launch with an unmistakable demo banner; no claim of emergency dispatch; distinct launcher labels; separate package IDs so both can be installed side by side.

### Acceptance criteria

1. `apps/citizen-mobile` contains the generated Android platform project and can be built with the verified Flutter 3.35.7/JDK 21 toolchain. `flutter analyze` reports no errors or warnings; `flutter test` passes.
2. `flutter build apk --debug --flavor live -t lib/main_live.dart` (or the documented equivalent) succeeds from the repository, and the APK installs on an Android 16/API 36 emulator or a physical device.
3. `flutter build apk --release --flavor demo -t lib/main_demo.dart` (or the documented equivalent) succeeds, installs, and works in airplane mode with no backend running.
4. `adb shell pm list packages` shows two distinct package IDs; both launcher entries are visible with distinct labels; installing one does not replace the other.
5. On a fresh isolated database and unique port, the Live app signs in as the seeded citizen, submits a valid report, and the returned reference exists in that database; an invalid coordinate pair is blocked before a request.
6. The Demo app accepts the same valid input and shows a simulated reference; network inspection or airplane mode confirms no request is made.
7. The old temporary APK and build copy still exist, unmodified; new artifacts are written to a new directory and recorded with SHA-256 checksums.
8. Documentation states exactly what was built, signed, installed, and tested, and states that the APKs are sideload/demo artifacts, not production releases.

### Fallbacks

- If Android flavors are blocked, build the **Live** app first and defer the Demo variant; the Live app is the core deliverable. Do not fake the Demo app with a build that still calls the backend.
- If a release Demo build is blocked, build a debug Demo app and prove no network calls with airplane mode and source inspection; record the permission caveat.
- If no emulator/phone can be used without disturbing existing processes, stop at verified builds plus checksums, mark installation **BLOCKED**, and do not claim it was installed.
- If the LAN address is unstable, use USB `adb reverse` with loopback for the Live app; record the exact command. Never expose the API to the public internet.
- If the toolchain fails, do not disable Smart App Control and do not upgrade Flutter. Record the blocker and use the previously built APK only with an explicit "not reproducible from repo" caveat.

## 4. Phase 3 — Integrated end-to-end rehearsal (critical)

**Objective:** prove the whole demo story with the actual built apps and websites on isolated services, and preserve reproducible evidence.

**Depends on:** Phase 2 Live APK (Demo APK optional for this phase).

**Estimated effort:** 3–5 focused hours.

### Scenario

1. Start a fresh SQLite database outside the repository, migrate it, seed demo data, and start the API on a unique port with weather either disabled or pointed at a local mock.
2. Serve the built main web and rescue dashboard on unique ports with explicit CORS origins.
3. Using the installed Live app, sign in as the seeded citizen and submit a report with and without coordinates.
4. Confirm the report appears in the public web feed as unverified, with a generic label and coarse coordinates; confirm the detail view withholds description, reporter, source, and exact geometry.
5. Sign in to the rescue dashboard as the verifier, record a verification transition with a reason, and confirm the public projection and timeline update.
6. Sign in as the rescue operator, create or select a task, assign/reassign a team, update task status, and confirm the timeline and audit entries.
7. Exercise at least one failure path: API unavailable, expired session, or a rejected verification transition. Confirm a readable message and no false success.
8. Confirm no request reaches a real weather provider or notification provider; label mocked responses.

### Acceptance criteria

- Every step above is performed against the isolated environment and recorded in a new `docs/runtime-test-e2e-2026-10-31.md` with exact commands, ports, package IDs, reference IDs, timestamps, and outcomes.
- The existing application databases are byte-for-byte unchanged (record size, mtime, and SHA-256 before/after).
- No existing server, emulator, or process is stopped or reconfigured.
- Public privacy checks pass: no reporter identity, description, organization, source, stored geometry, or exact coordinates appear in public responses or the public UI.
- The built web apps, not dev servers, are used for the rehearsal; if dev servers are unavoidable, that is stated.
- Any failed or skipped step is reported as failed/skipped, not converted into a pass.

### Fallbacks

- If the mobile install is blocked, run the same API/web scenario with `curl` and the browser, mark the mobile leg BLOCKED, and keep the demo script honest.
- If hosting two web apps and an API exceeds the available ports/time, serve one site at a time and record the concession; do not kill unrelated processes.
- If weather cannot be mocked safely, set `RESQNET_WEATHER_PROVIDER=disabled` and test the unavailable state; do not call the live provider just to make the demo look complete.

## 5. Phase 4 — Truth, evidence, and low-risk hardening (October 31 if time; November 1)

**Objective:** make the repository's documentation match reality and close cheap, high-value gaps without changing verified behavior.

### Work packages, in priority order

1. **Documentation truth:** update `README.md` (Flutter status, web initialization, point-risk milestone, audit links); replace or clearly mark the stale root `.env.example` and point to `backend/.env.example`; update `docs/local-development.md` with the chosen build/install commands.
2. **Artifact record:** document APK locations, package IDs, versions, checksums, signing status, and the exact toolchain used. Do not commit large binaries unless the user explicitly decides to.
3. **Demo runbook:** start order, accounts (without printing the password), ports, URLs, network mode, reset procedure on a **new** database, fallback screenshots/video, and a one-paragraph safety disclaimer.
4. **Targeted privacy review:** decide whether exact coordinates in `audit_events.details["coordinates"]` and the rescue timeline should be redacted or coarsened. This is a behavior change and needs approval.
5. **Rate-limit consistency:** count `/risk/assessments/point` against the weather/provider bucket or a dedicated bucket so it cannot be used to amplify provider calls under the default 240/min limit.
6. **Contract tests:** add serialization/validation tests for the risk, weather, timeline, and submission contracts; at minimum assert the documented envelopes and required fields.
7. **UI smoke tests:** add a small number of DOM/component tests for the main web weather/point-risk/error states and the rescue auth gate. Full coverage is not a deadline requirement.
8. **Security headers:** add conservative headers at the API boundary only if it does not break CORS or the local demo; otherwise defer.
9. **Rescue session persistence:** today a page reload loses the in-memory token. Decide whether to persist a session for the demo; if not, document the reload behavior.

### Acceptance criteria

- README and env examples contain no claims contradicted by this audit.
- The runbook can be followed by someone who did not build the project.
- Any privacy/rate-limit change has tests and a documented behavior change.
- No previously verified workflow regresses; run the relevant test suites after each change.
- The feature status matrix is updated with new evidence and dates.

## 6. Phase 5 — Deferred to November 1 and beyond

These are valuable but not required for the October 31 demo:

- PostgreSQL/PostGIS provisioning, geometry column, spatial index, and migration rehearsal.
- HTTPS termination, security headers, token revocation/refresh, production identity provider.
- Shared rate limiter and proxy-aware client identity for multi-worker deployment.
- CI pipeline, container images, hosted deployment, backups, log aggregation, alerting.
- Alerts/notifications with approval gates and server-side simulation blocking.
- Satellite imagery adapter, evaluated risk models, model monitoring.
- Automatic GPS, evidence upload with scanning/retention, offline queue.
- iOS build (requires macOS), app-store signing, accessibility/localization pass.
- Pagination for review queues, task lists, and timelines.
- Broader automated browser/UI coverage and concurrency tests for two operators.

## 7. Dependency and ownership map

| Work item | Depends on | Blocks |
| --- | --- | --- |
| Application-ID/label decision | User | Phase 2.3, both APKs |
| Target API/network decision | User | Phase 2.5, Live smoke test |
| Platform scaffolding | Verified toolchain | Everything mobile |
| Gateway split | Scaffolding | Demo variant, Live regression tests |
| Live APK | Scaffolding, identity, networking | Phase 2.7, Phase 3 |
| Demo APK | Gateway split, identity | Coexistence check |
| Isolated E2E environment | Fresh DB + unique ports | Phase 3 |
| Evidence docs | Phase 2/3 results | Final report and demo runbook |

No new backend endpoints are required for Phases 2–4. That is deliberate: the deadline risk is delivery, not domain code.

## 8. Risks and fallbacks

| Risk | Likelihood | Impact | Mitigation / fallback |
| --- | --- | --- | --- |
| Smart App Control blocks the PATH Flutter CLI | High (observed) | Build blocked | Use the verified side-by-side 3.35.7 + JDK 21; never disable SAC; record the exact toolchain |
| `flutter create` or a flavor change overwrites source | Medium | Lost work | Back up first; never pass `--overwrite`; diff generated files; keep the old temp copy untouched |
| Android flavors break the build | Medium | Demo variant delayed | Ship Live first; fall back to two entrypoints/build commands; document any deferral |
| No device/emulator can be used safely | Medium | Install verification blocked | Build and checksum only; mark BLOCKED; do not disturb an existing emulator or claim installation |
| Phone cannot reach the laptop API | Medium | Live demo fails | Test on the target network early; use USB `adb reverse`; keep a recorded fallback |
| APK size/transfer problems | Low | Install friction | Use `--split-per-abi` for the target device if needed; keep the universal APK as backup |
| Release signing expectations | Medium | Last-minute confusion | Use a debug-signed sideload artifact for the demo and label it; production signing is a separate user decision |
| Existing database/evidence disturbed | Low but severe | Lost work/trust | Fresh DB outside repo; unique ports; fingerprint before/after; no migrations on existing DBs |
| Time overrun on Demo variant | Medium | Nov 1 spillover | Cut Demo polish and UI tests, not the Live app or the rehearsal |
| Documentation overclaims | Medium | Credibility | Every statement tied to a command/artifact; mark estimates and blockers |

## 9. Is October 31 realistic?

**Yes, for a local demo with the scope above, assuming most of October 30–31 is available and the application-ID/network decisions are made at the start.** The domain implementation is already present and tested; the remaining critical path is mobile packaging, one integrated rehearsal, and documentation truth. The known Flutter 3.35.7/JDK 21 toolchain can build a debug APK, and the web/API stack is verified.

**No, for a production or public deployment.** HTTPS, a production database, identity lifecycle, notification delivery, shared rate limiting, backups, observability, and operational ownership are not implemented or verified. Those claims must wait for later phases.

The schedule is tight but not speculative: the largest unknown is the first in-repo Android build and flavor configuration, not the application logic. If that work exceeds the available window, the correct outcome is a verified Live APK and an explicitly BLOCKED Demo variant, not an overstated completion claim.

## 10. Related documents

- [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md)
- [release-readiness-checklist.md](release-readiness-checklist.md)
- [feature-status-matrix-2026-10-30.md](feature-status-matrix-2026-10-30.md)
- [next-phase-handoff-2026-10-30.md](next-phase-handoff-2026-10-30.md)
