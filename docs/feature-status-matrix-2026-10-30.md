# RESQNET AI — Feature Status Matrix (2026-10-30)

## How to read this matrix

Status values are exactly one of **VERIFIED**, **PARTIAL**, **UI-ONLY**, **MISSING**, or **BLOCKED**.

- **VERIFIED:** implemented and supported by automated-test evidence and/or direct runtime evidence. Source inspection alone is not enough except where explicitly noted.
- **PARTIAL:** implemented, but an important dimension is unverified, incomplete, or available only in a temporary location.
- **UI-ONLY:** an interaction exists but has no real backend effect or persistence.
- **MISSING:** not implemented.
- **BLOCKED:** implementation may exist, but a required check could not be performed safely.

Evidence codes:

| Code | Meaning |
| --- | --- |
| `AUD` | [completion-audit-2026-10-30.md](completion-audit-2026-10-30.md), including its test/build run |
| `SRC` | Direct source, manifest, or artifact inspection |
| `F1` | [runtime-test-f1-integration.md](runtime-test-f1-integration.md) (historical) |
| `F2` | [runtime-test-f2-browser.md](runtime-test-f2-browser.md) (historical) |
| `F2M` | [runtime-test-f2m-authenticated-browser.md](runtime-test-f2m-authenticated-browser.md) (historical) |
| `MOB` | [runtime-test-citizen-mobile.md](runtime-test-citizen-mobile.md) (historical) |
| `PR` | Point-risk isolated browser run on 2026-10-30, summarized in `AUD` §5.2 |
| `APK` | Temporary build-copy artifact inspection, 2026-10-30 |
| `P2` | [citizen-mobile-delivery-2026-10-30.md](citizen-mobile-delivery-2026-10-30.md) — repository build, install, and artifact evidence |
| `P3` | [integrated-rehearsal-2026-10-30.md](integrated-rehearsal-2026-10-30.md) — isolated end-to-end rehearsal, 2026-10-30 |
| `P4` | [physical-phone-and-built-web-validation-2026-10-30.md](physical-phone-and-built-web-validation-2026-10-30.md) — production-build browser tests, emulator Live/Demo, physical phone blocked, 2026-10-30 |

**Current totals:** 34 VERIFIED, 9 PARTIAL, 0 UI-ONLY, 14 MISSING, 0 BLOCKED (57 items).

## Backend and data

| ID | Item | Status | Evidence | Exact acceptance condition for completion |
| --- | --- | --- | --- | --- |
| B01 | Health/readiness endpoint | VERIFIED | AUD tests; F1 | `GET /api/v1/health` returns 200 and the documented mode over HTTP. |
| B02 | Authentication, roles, organization scope | VERIFIED | AUD tests; F2M | Valid login returns a token; wrong password returns 401; citizen/verifier/operator actions are role- and org-enforced server-side. |
| B03 | Citizen incident creation | VERIFIED | AUD tests; F1 | An authenticated citizen POST creates an unverified record with server-owned ID/time and returns 201. |
| B04 | Public privacy projection | VERIFIED | AUD tests; F2; PR | Public feed/detail expose no reporter, description, organization, source, stored geometry, or exact coordinates; rejected incidents are hidden and detail returns 404. |
| B05 | Public bbox filtering | VERIFIED | AUD tests | A bbox query filters on the published coarse coordinates, not stored coordinates. |
| B06 | Organization-scoped review queue | VERIFIED | AUD tests; F2M | Verifier/operator see only their organization's full records, including rejected ones; other roles are denied. |
| B07 | Verification transitions and audit | VERIFIED | AUD tests; F2M | Allowed transitions persist, invalid transitions are rejected, and each transition writes an audit event in the same transaction. |
| B08 | Observed status and combined timeline | VERIFIED | AUD tests; F2M | Status transitions persist; the timeline merges incident and task audit events for authorized roles only. |
| B09 | Rescue tasks, assignment, reassignment, status | VERIFIED | AUD tests; F2M | Tasks and assignments persist; closed tasks and same-team reassignment rules are enforced; status changes release team availability. |
| B10 | Audit-event persistence | VERIFIED | AUD tests | Every audited mutation writes one durable event with actor, reason, time, and organization scope. |
| B11 | SQLite persistence and transaction discipline | VERIFIED | AUD tests | Data survives restart; request scopes never auto-commit; failed mutations roll back. |
| B12 | Alembic schema migration | VERIFIED | AUD | `upgrade head` and `check` succeed on a fresh database with no pending operations. |
| B13 | Weather context adapter and failure states | VERIFIED | AUD tests; PR | Context returns provider data with attribution/units/freshness; failures and staleness degrade to an explicit unavailable/stale state without affecting incidents or risk. |
| B14 | Rule-based point-risk assessment | VERIFIED | AUD tests; PR | Endpoint returns score, level, factors, provenance, confidence, freshness, exclusions, and `unknown` when no input is usable; no safety claim is made. |
| B15 | Synthetic risk polygons | VERIFIED | AUD tests; F2 | Static demo polygons are returned with a demo marker and bbox filtering; point risk never writes into them. |
| B16 | Rate limits, body cap, CORS, structured errors | VERIFIED | AUD 20 hardening tests; local single-process only | Limits and caps reject over-budget requests; wildcard CORS is rejected; 500 responses are structured and correlated. Multi-worker behavior is not verified. |
| B17 | PostgreSQL/PostGIS | PARTIAL | SRC; AUD | A provisioned PostgreSQL instance passes migrations and the full suite; PostGIS geometry/index replaces the WKT handoff. |
| B18 | Alerts/notifications | MISSING | SRC | Approval-gated alert drafting, simulation blocking, and delivery are implemented and tested with delivery disabled by default. |
| B19 | Satellite imagery and AI/ML model | MISSING | SRC | An authorized adapter and an evaluated, monitored model exist; a rule heuristic is not labelled as either. |

## Main website

| ID | Item | Status | Evidence | Exact acceptance condition for completion |
| --- | --- | --- | --- | --- |
| W01 | Public feed, map, and detail | VERIFIED | AUD build; F2; PR; P4 | Built site renders real API incidents and detail with public privacy rules. |
| W02 | Viewport filtering | PARTIAL | F2; SRC | An automated browser test proves bbox changes fetch and render the correct subset, with stale responses ignored. |
| W03 | Risk polygon layer and legend | VERIFIED | AUD build; PR | Toggle shows/hides exactly the polygon layer without disturbing point-risk or weather state; legend labels it simulated. |
| W04 | Weather context card | VERIFIED | AUD build; PR | Available, stale, unavailable, and target-change states are correct; attribution and freshness are visible. |
| W05 | Point-risk card | VERIFIED | AUD build; PR | Unknown, incident-only, available, stale, failure/retry, and demo-center fallback states are correct; no safety guarantee is displayed. |
| W06 | In-app citizen report modal | PARTIAL | SRC; F2 | A browser test signs in as the seeded citizen, submits through the modal, and confirms a new unverified record appears in the public feed. |
| W07 | Stale-response protection | VERIFIED | AUD 8 helper tests; PR | Rapid target changes cannot let an older response overwrite the current target. |
| W08 | Offline/static demo mode | MISSING | SRC | The site runs without the API using clearly labeled fixtures, or the absence is documented as requiring the API. |
| W09 | Automated UI/browser coverage | PARTIAL | AUD | At least one automated browser or DOM test covers the public feed and the report modal; current coverage is pure helpers only. |

## Rescue website

| ID | Item | Status | Evidence | Exact acceptance condition for completion |
| --- | --- | --- | --- | --- |
| R01 | Sign-in and role-aware session | VERIFIED | F2M; P4; SRC | Built site signs in against the API, rejects unauthorized roles, and keeps the token out of persistent storage. |
| R02 | Review queue | VERIFIED | F2M; P4 | Queue is organization-scoped and refreshes after transitions. |
| R03 | Verification actions | VERIFIED | F2M; P4 | Reasoned transitions persist and the UI reflects the recorded state after refresh. |
| R04 | Combined timeline | VERIFIED | F2M; P4 | Timeline shows incident and rescue-task audit events for authorized roles. |
| R05 | Task creation, assignment, status | VERIFIED | F2M; P4 | Operator actions persist; team availability and history update; no real dispatch is claimed. |
| R06 | Role and organization isolation | VERIFIED | AUD tests; F2M | Cross-organization reads/writes and unauthorized roles are denied by the backend. |
| R07 | Automated tests | MISSING | SRC | At least the auth gate and one API failure path have automated coverage. |
| R08 | Standalone demo mode | MISSING | SRC | A demo mode exists with clearly simulated data, or the absence is documented and the demo depends on the API. |
| R09 | Session persistence across reload | PARTIAL | SRC | Reload behavior is either deliberately persisted/refreshed with a secure mechanism or explicitly documented as sign-out. |

## Citizen mobile

| ID | Item | Status | Evidence | Exact acceptance condition for completion |
| --- | --- | --- | --- | --- |
| M01 | Source UI and API client | VERIFIED | AUD test/analyze; MOB; P3; source only | Source signs in, validates, submits, handles expiry/timeout/errors, and labels demo data. This does not establish packaging. |
| M02 | Android platform project in repository | VERIFIED | P2; SRC | `apps/citizen-mobile/android/` exists, builds from the repo, and preserves the original source. |
| M03 | APK produced from repository | VERIFIED | P2; P3 | A documented build command produces an APK from the repository; checksum and install result are recorded. |
| M04 | Existing temporary APK | VERIFIED | APK; P2 | The artifact is preserved and its provenance is documented by original path and SHA-256. |
| M05 | Live backend-connected app | PARTIAL | P2; P3; P4 | A signed/sideloadable build signs in and submits to a configured API on a device, with the API address displayed. Verified on the emulator only; the physical phone was not attached/authorized. |
| M06 | Standalone Demo app | VERIFIED | P2; P3; P4 | A distinct build submits locally, shows **SIMULATION — NOT SENT**, makes no network call, and never shows a server reference. |
| M07 | Two coexisting installable variants | VERIFIED | P2; P3 | Two package IDs install on one device with distinct labels and independent upgrade/uninstall behavior. |
| M08 | Release networking configuration | MISSING | SRC; APK | Release uses HTTPS and no cleartext; debug-only cleartext is documented and never shipped. |
| M09 | Mobile automated checks | VERIFIED | P2; P3; P4 | Widget tests cover Live validation/error paths and Demo simulation; `flutter analyze` is clean. Repo: 20 passing tests, clean analyze on 2026-10-30. |
| M10 | GPS, evidence upload, offline queue | MISSING | SRC | Each is implemented with consent, validation, access control, and offline conflict handling as authorized. |
| M11 | iOS build | MISSING | SRC | A signed iOS build is produced and tested on macOS/Xcode. Not feasible on this Windows workspace. |

## Platform, contracts, and operations

| ID | Item | Status | Evidence | Exact acceptance condition for completion |
| --- | --- | --- | --- | --- |
| P01 | Shared JSON contracts | PARTIAL | AUD; P3 | All contract files validate and are asserted by tests against actual serialization for public incident, submission, risk, weather, and timeline. P3 checked 21 live payloads against the schemas; the only 9 failures were timestamps in the historical pre-fix timeline fixture, and the post-fix payload conforms. |
| P02 | Documentation accuracy | PARTIAL | AUD; P4 | README, env examples, architecture, API, security, and setup docs match current behavior and link the audit/roadmap. |
| P03 | CI pipeline | MISSING | SRC | Automated backend/web/mobile checks run on every change with preserved logs. |
| P04 | Deployment/HTTPS | MISSING | SRC | A documented deployment serves both sites and the API over HTTPS with explicit CORS and health checks. |
| P05 | Security headers, token revocation | MISSING | SRC | Headers are set and verified; tokens can be revoked/refreshed; no default demo credential is usable. |
| P06 | Backup, restore, observability | MISSING | SRC | Automated backup/restore and centralized logs/metrics/alerting are verified. |
| P07 | Production identity/authorization governance | MISSING | SRC | A real IdP, role governance, and onboarding/offboarding exist. |
| P08 | Root environment template | PARTIAL | AUD | The root `.env.example` matches the variables the backend actually reads, or is removed in favor of `backend/.env.example`. |
| P09 | Cross-application contract tests | MISSING | SRC | `tests/` exercises client/server contract compatibility, not only schema JSON validity. |

## Status-change protocol

1. Change a row only when new automated or runtime evidence exists; link the evidence.
2. A successful build does not verify a workflow. A workflow needs an API result or a persisted record.
3. Never mark a blocked install, provider, or database as VERIFIED; record **BLOCKED** and the exact reason.
4. Re-count the totals after each phase and update the date in the title.
5. Keep this matrix consistent with the audit; if evidence changes, update both.
