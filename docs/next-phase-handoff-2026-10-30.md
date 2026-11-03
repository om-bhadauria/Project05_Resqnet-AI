# RESQNET AI — Next-Phase Handoff (2026-10-30)

## 1. The single highest-priority phase

**Next implementation phase: Citizen Mobile Delivery — one repository-owned Flutter project that produces a backend-connected Live app and a standalone Demo app, both installable on the same Android device, with a smoke-tested report flow.**

This is the only remaining core deliverable that cannot be produced from the repository today. The other core components are implemented, and most have automated or runtime evidence; the mobile client is source-only, and its one existing APK lives in a temporary build copy outside the repository.

This phase is deliberately **not** a general mobile feature expansion. It is packaging, application identity, a clean Live/Demo boundary, and evidence. Backend behavior should not change.

## 2. Why this phase is first

Evidence from [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md):

- `apps/citizen-mobile` contains only `lib/`, `test/`, `pubspec.yaml`, `analysis_options.yaml`, and `.env.example`. It has no `android/`, `ios/`, `.metadata`, or APK.
- A debug APK exists only at `%TEMP%\citizen-mobile-3357-20261028-025633\build\app\outputs\flutter-apk\app-debug.apk` (141,174,979 bytes, 2026-10-28 22:37), using `com.example.resqnet_citizen`. It is not reproducible from the repository.
- The Live/Demo distinction required by the brief does not exist. There is one package ID and one entrypoint, and no standalone simulation path.
- The backend and both websites are buildable and testable now. Mobile packaging is the gating item for a phone demo and the integrated rehearsal.
- The verified toolchain recipe is known: Flutter 3.35.7 with JDK 21, side by side, builds a debug APK; the PATH Flutter 3.47.8 must not be assumed usable, and Smart App Control must not be disabled.

## 3. Scope boundaries

### In scope

- Generate and retain the Android platform project in `apps/citizen-mobile` without overwriting existing source.
- Define two build variants with distinct package IDs, labels, and entrypoints.
- Extract a report gateway boundary so Live uses HTTP and Demo uses local simulation.
- Configure permissions and cleartext policy correctly for debug and release.
- Build both APKs from the repository; record commands and checksums.
- Install both on one Android device/emulator; prove coexistence.
- Smoke-test the Live flow against a fresh isolated database and the Demo flow with the API stopped.
- Add/retain focused widget tests; run `flutter analyze` and `flutter test`.
- Update setup and runtime evidence documentation.

### Out of scope

- Backend endpoint, schema, or authorization changes.
- PostgreSQL/PostGIS, HTTPS hosting, token refresh/revocation, or production identity.
- Automatic GPS, evidence upload, offline queue, push notifications, or iOS.
- A redesign of the existing citizen UI.
- Any claim that the APK is a production release.
- Committing binaries or changing Git state unless the user explicitly authorizes it in the next prompt.

## 4. Target design

Recommended structure (names may be adjusted, but the separation must remain):

```text
apps/citizen-mobile/
  lib/
    main_live.dart              Live entrypoint: HTTP gateway, auth required
    main_demo.dart              Demo entrypoint: simulated gateway, no auth/server
    app.dart                    Shared MaterialApp/theme and mode banner
    report_screen.dart          Shared form/validation/state UI
    report_gateway.dart         Abstract login/submit contract + result types
    http_report_gateway.dart    Existing API client behavior, extracted
    simulated_report_gateway.dart  Local reference, simulation-only result
  test/
    widget_test.dart            Live validation and error behavior
    demo_widget_test.dart       Demo simulation, no-network behavior
  android/
    app/build.gradle.kts        Product flavors `live` and `demo`
    app/src/main/...            Shared manifest/resources, no INTERNET by default
    app/src/live/...            INTERNET permission, Live label
    app/src/demo/...            Demo label, no INTERNET
    app/src/debug/...           INTERNET + cleartext for local development only
```

### Behavior contract

**Live**

- Keeps the current sign-in, citizen role check, 10–1000 character description, optional 200-character location text, optional WGS84 pair, 10/15 second timeouts, expiry handling, and password clearing.
- Displays the resolved API base URL.
- Submission success shows the server reference and says the report is unverified demo data.
- No token or password persistence, logging, or URL inclusion.

**Demo**

- No backend, no login, no token.
- Same form and validation rules.
- On submit, returns a locally generated reference such as `DEMO-<timestamp>` and displays **SIMULATION — NOT SENT. No emergency service was contacted.**
- Never displays a server incident ID, a backend API address, or wording that implies a real submission.
- Build artifacts must contain no INTERNET permission (preferred) or, if a platform constraint prevents that, must be proven in airplane mode to make no network call, with the residual permission documented.

### Identity

- Replace the `com.example` placeholder for the deliverable. A suggested namespace is `com.resqnet.citizen` for Live and `com.resqnet.citizen.demo` for Demo, subject to the user's decision.
- Launcher labels should be unambiguous, for example **RESQNET Citizen** and **RESQNET Demo**. "Live" is a build/architecture term, not a claim of real emergency operation.
- Both may use the same version name/code; package ID separation is what enables coexistence.

## 5. Exact source areas likely to change

| Area | Expected change |
| --- | --- |
| `apps/citizen-mobile/lib/main.dart` | Split into app/screen/gateway files; preserve behavior |
| `apps/citizen-mobile/lib/main_live.dart` (new) | Live entrypoint and API configuration |
| `apps/citizen-mobile/lib/main_demo.dart` (new) | Simulated entrypoint |
| `apps/citizen-mobile/lib/report_gateway.dart` and implementations (new) | Gateway contract, HTTP client, simulated result |
| `apps/citizen-mobile/test/` | Update the existing widget test; add Demo tests |
| `apps/citizen-mobile/android/**` (new) | Generated project, flavors, manifests, labels, signing config |
| `apps/citizen-mobile/.metadata`, `pubspec.lock` (new) | Generated by the verified SDK; no dependency upgrade |
| `apps/citizen-mobile/pubspec.yaml` | Only if a version bump or flavor-related metadata is required; do not add third-party packages without authorization |
| `apps/citizen-mobile/.env.example` | Clarify that Flutter does not load it and that the URL is a build-time define |
| `docs/local-development.md` | Exact build/install commands, app IDs, and LAN/USB/emulator guidance |
| `docs/runtime-test-citizen-mobile-live-demo-2026-10-31.md` (new) | Evidence for builds, installs, coexistence, and smoke tests |
| `README.md` | Replace the stale "Flutter not run" statement with verified status |
| `.gitignore` | Only if generated artifacts require new ignore rules; do not hide source |

No changes are expected in `backend/`, `apps/main-web/`, `apps/rescue-dashboard/`, or `shared/contracts/` for this phase.

## 6. Build and toolchain constraints

- Use the verified side-by-side Flutter 3.35.7 and JDK 21. Do not disable Smart App Control, do not upgrade Flutter, and do not change project dependencies merely to build.
- Run `flutter create --project-name resqnet_citizen --platforms=android .` **without** `--overwrite`, after backing up the source and recording a diff. Preserve `lib/main.dart`, `test/widget_test.dart`, `pubspec.yaml`, and `analysis_options.yaml`.
- The existing temporary build copy and APK are evidence. Do not delete, rebuild over, or modify them. Build new artifacts in a new timestamped directory.
- Prefer a new AVD or a device the user explicitly designates. Do not stop or restart an existing emulator or service; inspect ownership first.
- A debug-signed APK is acceptable for sideload/demo use; label it clearly. Release signing and store distribution are separate decisions.

## 7. Verification plan

1. Fingerprint the existing databases and the existing temp APK/build copy (size, mtime, SHA-256) before starting.
2. Create a new database outside the repository, run migrations, seed the demo accounts, and start the API on a unique verified port with `RESQNET_WEATHER_PROVIDER=disabled`.
3. Generate the platform project, apply flavors/manifests, and build both APKs with recorded commands.
4. Run `flutter analyze`, `flutter test`, and the existing backend tests if any shared behavior is touched.
5. Install both APKs on the designated emulator/device; record package IDs and launcher labels.
6. Live: sign in as the seeded citizen against the isolated API and submit one report without coordinates and one with a valid pair; confirm both rows exist in the new database.
7. Demo: stop the API (or use airplane mode) and complete a submission; confirm the simulation message and no network call.
8. Exercise one negative validation in each app.
9. Reinstall each package independently; confirm the other remains installed.
10. Record screenshots, checksums, exact commands, and pass/fail/skipped outcomes in the new runtime evidence doc.
11. Confirm existing databases and the old temp artifact are unchanged.

## 8. Acceptance criteria

This phase is complete only when all of the following are true:

- `apps/citizen-mobile/android/` exists in the repository and builds with the verified toolchain.
- `flutter analyze` reports no errors or warnings, and `flutter test` passes.
- Two APKs are built from the repository with distinct package IDs and labels; commands and SHA-256 checksums are recorded.
- Both APKs install on one device or emulator and appear as separate launcher entries.
- The Live app completes sign-in and report submission against the isolated API; both records persist.
- The Demo app completes a simulated submission with the API stopped, displays the simulation-only message, and makes no network call.
- Validation failures are blocked before any request in the Live app and before any simulated reference in the Demo app.
- No token or password is persisted or logged; the Live API address is visible.
- The old temp APK/build copy and all existing databases are unchanged.
- Documentation states what was built, signed, installed, and tested, and explicitly labels the artifacts as sideload/demo builds.

If any item cannot be completed safely, stop and report it as **BLOCKED** with the exact reason. Do not substitute a different claim.

## 9. Regression risks and mitigations

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| `flutter create` overwrites hand-written source | Loses the only citizen app implementation | Back up; never pass `--overwrite`; diff before/after; verify `lib/main.dart` content |
| PATH Flutter is blocked by Smart App Control | Build fails or triggers OS prompts | Use the verified 3.35.7/JDK 21 pair; never weaken SAC |
| Refactor breaks Live login/submit | Core demo flow fails | Extract behavior without rewriting messages; widget tests; emulator smoke test |
| Demo path accidentally calls the backend | False claim of submission, privacy issue | Separate entrypoint/gateway; no INTERNET in Demo release; airplane-mode test; code review |
| Manifest merge adds INTERNET/cleartext to the wrong variant | Release security regression | Permissions per flavor; cleartext only in debug; inspect merged manifest |
| Flavor configuration breaks standard `flutter run` | Confusing setup | Document exact commands; keep a default or clearly state that flavor/target is required |
| New application ID changes install identity | Old and new apps coexist unexpectedly | Record both IDs; test upgrade/uninstall behavior intentionally |
| Emulator/phone use disturbs existing work | Violates preservation rules | Inspect first; use a new AVD or user-designated device; never stop existing processes |
| APK build overwrites historical evidence | Loses the only existing artifact | New output directory; fingerprint before/after |
| LAN API unreachable from phone | Live demo fails | Test early; use `adb reverse`; keep a recorded fallback; document firewall/AP isolation |
| Release build blocked by signing/R8 | Demo variant delayed | Ship Live first; use a debug Demo with airplane-mode proof; document the caveat |
| Time overrun | Misses October 31 | Cut Demo polish and tests, not the Live app or evidence; defer to November 1 explicitly |

## 10. Decisions required before implementation

1. **Package IDs and labels.** Confirm `com.resqnet.citizen` / `com.resqnet.citizen.demo` or provide the preferred namespace. The current `com.example` ID is a template placeholder.
2. **Live backend reachability.** Choose emulator (`10.0.2.2`), USB (`adb reverse`), trusted LAN (HTTP), or HTTPS tunnel. This determines build flags and permissions.
3. **Demo behavior.** Confirm the Demo app should have no login (recommended) and a locally generated simulated reference.
4. **Signing.** Confirm a debug-signed sideload APK is acceptable for October 31; production signing is not in this phase.
5. **Artifact storage.** Confirm where APKs/checksums should live and whether they will be committed later. They must not be committed in this phase without explicit instruction.
6. **Device use.** Designate an emulator or physical device that may be used, or authorize creating a new AVD.
7. **Time fallback.** Confirm the priority order: Live APK and evidence first, Demo variant second, if the window is short.

## 11. Suggested next master prompt (copyable objective)

> Implement the citizen mobile delivery phase for RESQNET AI in `E:\project\RESQNET-AI`. Turn `apps/citizen-mobile` into a repository-owned Android project that builds two installable variants from one shared UI: a backend-connected Live app and a standalone Demo app. Generate the Android platform project with the verified Flutter 3.35.7/JDK 21 toolchain without overwriting existing source or using `--overwrite`; preserve the existing temporary APK/build copy and all databases. Use distinct package IDs and launcher labels, add INTERNET only to the Live variant, keep cleartext debug-only, and extract a report gateway so the Demo variant makes no network call and returns a clearly marked simulated reference. Build both APKs, record commands and SHA-256 checksums, install both on a designated device/emulator, verify Live sign-in and report submission against a fresh isolated API database on a unique port with weather disabled, and verify Demo submission with the API stopped and no network call. Run `flutter analyze`, `flutter test`, and relevant regressions. Update `docs/local-development.md`, add a runtime evidence report, and fix the stale README statement. Do not change backend behavior, do not stage/commit/push, do not disable Smart App Control, and do not claim production or release readiness. Stop and report BLOCKED with exact evidence if any step cannot be completed safely.

## 12. Handoff checklist

- [ ] Read `AGENTS.md`, `docs/architecture.md`, `docs/security.md`, and `docs/api-contracts.md`.
- [ ] Read the audit, roadmap, checklist, and this handoff.
- [ ] Confirm the seven decisions above.
- [ ] Fingerprint existing databases and the temp APK/build copy.
- [ ] Inspect toolchain and devices without disturbing them.
- [ ] Back up `apps/citizen-mobile` before generating platform files.
- [ ] Execute the phase, then update the feature status matrix with new evidence.
- [ ] Stop after the phase; do not begin the integrated rehearsal until this phase is reviewed.
