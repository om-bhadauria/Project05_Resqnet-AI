# Phase 3A.4 — Public-First Operator Authentication Implementation

**Repository:** `E:\project\RESQNET-AI`
**Date:** 2026-11-06
**Status:** Implemented and verified at the source, test, typecheck, build, and browser-shell level. No production deployment or database change was performed.

**Basis**

- `docs/PHASE_3A_3_OPERATOR_ACCESS_DESIGN_REPORT.md`
- `docs/PHASE_3A_2_REFRESH_API_SECURITY_REPORT.md`

---

## 1. Objective and outcome

The Main Website now has a discreet operator access route that reuses the existing backend login contract and bearer token, requires the existing `rescue_operator` role, and keeps the token only in React memory. Public routes remain fully accessible without authentication, and protected ingestion refresh controls are hidden from anonymous visitors and guarded before any network call.

The backend authentication, role model, API routes, CORS configuration, database schema, and contracts were **not changed** in this phase.

---

## 2. Authentication behavior

### 2.1 Sign-in

- The website sends `POST /api/v1/auth/login` through the existing API client with the existing body contract:
  - `email` (trimmed)
  - `password`
- Login retries are disabled (`retries: 0`) so a rejected password is not retried.
- The response is read from the existing envelope (`data.access_token`, `data.token_type`, `data.expires_in`, `data.user`) without inventing new fields or endpoints.
- `token_type` must be `bearer`; `expires_in` must be a positive finite number; the user must include `id`, `organization_id`, `email`, and `role`.
- The role must be exactly `rescue_operator`. A valid login for another role is rejected with an operator-role message and the token is never stored.
- No token is attached to the login request itself.

### 2.2 Session lifetime

- The session object stores `{ token, expiresAt, user }` in React state (`useState<OperatorSession | null>(null)`).
- `expiresAt` is derived locally from the server's `expires_in`.
- A 5-second expiry skew prevents a request from being sent with a token that expires in flight.
- `getToken()` returns `null` when the session is absent or expired; expiry clears the session and raises the standard session-expired notice.
- A `setTimeout` at `expiresAt - skew` expires the session automatically, capped at the maximum safe timer delay.
- There is no refresh token, revocation call, cookie, or SSO. These are existing backend characteristics and were not changed.

### 2.3 Logout, reload, and rejection

- **Logout** clears the in-memory session and notice, then returns the user to the sanitized public destination.
- **Reload or new tab** starts anonymous because the provider initializes `session` to `null` and performs no storage read.
- **401 from a protected refresh request** calls the session layer's `onUnauthorized`, clears the session, and shows an actionable "session expired or was rejected" message. The refresh controller does not reload data or emit a duplicate error.
- **403** shows the operator-forbidden message while leaving public browsing intact.
- **429** shows a sign-in throttling message.
- **Network and timeout failures** show a message that names the unreachable API rather than implying the account was rejected.

---

## 3. Public-first navigation

- Every existing public route remains in `ENABLED_PATHS` and remains reachable with no session.
- `/operator` is a known page route with the title "Operator Access", but it is deliberately **not** in `ENABLED_PATHS` and **not** in any navigation group. It cannot become a login wall or a sidebar module.
- There is no global authentication guard and no redirect from public pages.
- The operator route is reachable through three discreet entry points:
  - header link labelled "Operator" (key icon);
  - sidebar footer link "Operator access" / "Operator session";
  - Overview toolbar "Operator access" / "Operator session" action.
- Signed-in operators additionally see the refresh control in the header. Anonymous visitors do not.
- The Data Sources refresh panel is replaced for anonymous visitors by a locked panel that explains the operator-only scope and links to sign-in. It does not render refresh triggers.
- Showcase builds show no operator sign-in form and no refresh control because they intentionally make no backend requests.

### 3.1 Return destination

- Entry links carry `returnTo`, defaulting to `/sources`.
- `sanitizeReturnTo` accepts only known public `PagePath` values, preserves query strings, strips a leading `#`, rejects URLs and protocol-relative values, rejects `/operator` itself to prevent loops, and rejects values longer than 512 characters.
- After a successful sign-in, the user returns to the sanitized destination. Logout also returns there, restoring normal public browsing.

---

## 4. Protected refresh integration

All refresh traffic goes through the token-aware `RefreshApi`. The token is read again for every request, so polling cannot continue with a token that expired or was cleared after the job started.

| Backend endpoint | Main Website call site | Token behavior |
|---|---|---|
| `POST /api/v1/ingestion/refresh` | `runRefreshJob` | `requireToken` runs before the request; no token means no request and a sign-in message |
| `GET /api/v1/ingestion/refresh/status` | `AppDataContext.syncRefreshStatus` | Called only when a token exists; otherwise refresh state is cleared locally |
| `GET /api/v1/ingestion/refresh/{job_id}` | `pollRefreshJob` | Token re-read on each poll; a token that disappears stops polling without another request |
| `GET /api/v1/ingestion/refresh` | Not currently invoked by the Main Website UI | The authenticated `RefreshApi.get` supports the bearer for this route, and no anonymous call path exists |

Behavior details:

- The public page load calls only hazards, sources, and events. Refresh status is synchronized after that load **only** if an operator token exists, so anonymous visitors generate no protected request and no repeated 401 noise.
- `RefreshController.start()` refuses anonymously before creating a job.
- `RefreshController.track()` silently declines to adopt an existing server job when no token exists.
- Header refresh controls and per-provider refresh buttons render only for signed-in operators.
- If the status endpoint reports an active job, it is adopted without a second POST, and only while a token is usable.
- Backend authorization is unchanged: every refresh route still depends on `require_roles(...)` in `backend/app/api/routes/refresh.py`.

---

## 5. User experience

The operator page follows the existing shell, typography, panels, badges, buttons, and tokens.

- Header: eyebrow "OPERATOR ACCESS", title "Ingestion operator sign-in", and a short explanation that public monitoring stays open.
- Anonymous state: email and password fields with browser autofill hints, minimum password length 12, inline error alert, sign-in button, and a public "Back to …" link.
- Signed-in state: account email, role, organization, expiry time, "Browser memory only" storage note, sign-out action, and the public return link.
- Scope panel: states that public pages are unchanged, the backend authorizes every refresh, and refreshing does not verify a citizen incident or create a risk score.
- Showcase state: explains that the build has no backend and offers only the public return link.
- Responsive rules collapse header text and operator metadata on small viewports.
- No unrelated page was redesigned.

---

## 6. Files changed

### 6.1 Created

| File | Purpose |
|---|---|
| `apps/main-web/src/lib/operatorSession.ts` | Login contract parsing, role enforcement, return-path sanitization, expiry helpers, error messages |
| `apps/main-web/src/data/OperatorSessionContext.tsx` | In-memory session provider, login/logout/expire/getToken, expiry timer |
| `apps/main-web/src/pages/OperatorPage.tsx` | `/operator` sign-in, signed-in, and showcase states |
| `apps/main-web/src/styles/operator.css` | Discreet entries, operator page, locked refresh panel, responsive rules |
| `apps/main-web/src/operatorSession.test.mjs` | Routing, login, role, expiry, persistence, transport, and anonymous page tests |

### 6.2 Modified

| File | Change |
|---|---|
| `apps/main-web/src/RootApp.tsx` | Wraps the shell in `OperatorSessionProvider`; resolves `/operator`; sanitizes `returnTo`; passes operator state to pages and shell; surfaces session notices |
| `apps/main-web/src/data/AppDataContext.tsx` | Token-aware refresh status, operator-scoped refresh state, 401 expiry handling, cancellation on sign-out |
| `apps/main-web/src/lib/refresh.ts` | `token` support, `RefreshAuthRequiredError`, per-request token reads, 401/403 messages, anonymous start/track guards |
| `apps/main-web/src/lib/nav.ts` | Adds `/operator` to `PagePath` and `PAGE_TITLES`; adds key/logout icons; deliberately excludes it from navigation |
| `apps/main-web/src/components/Icon.tsx` | Adds `key` and `logout` glyphs |
| `apps/main-web/src/components/Header.tsx` | Discreet anonymous operator link; signed-in refresh plus operator link; showcase suppression |
| `apps/main-web/src/components/Sidebar.tsx` | Discreet operator footer entry with signed-in dot |
| `apps/main-web/src/components/AppShell.tsx` | Passes operator props to header and sidebar |
| `apps/main-web/src/components/RefreshPanel.tsx` | Locked anonymous panel with sign-in link; no anonymous triggers |
| `apps/main-web/src/pages/SourcesPage.tsx` | Uses the session, passes operator state, disables provider refresh when anonymous |
| `apps/main-web/src/pages/OverviewPage.tsx` | Discreet operator toolbar action and signed-in state |
| `apps/main-web/src/main.tsx` | Imports the operator stylesheet |
| `apps/main-web/src/nav.test.mjs` | Adds `/operator` to the expected page-title set |
| `apps/main-web/src/refresh.test.mjs` | Token assertions, anonymous refusal, 401 clearing, mid-poll token loss, locked panel, anonymous header |
| `apps/main-web/src/render.test.mjs` | Shell test props for operator state |
| `apps/main-web/src/test/entry.ts` | Exports operator helpers, provider, and page for the test harness |
| `apps/main-web/package.json` | Adds `src/operatorSession.test.mjs` to the test script |

### 6.3 Not changed

- No backend source, route, role, permission, contract, migration, or dependency change.
- No Rescue Dashboard change.
- No Citizen App change.
- No package upgrade.
- No deployment.
- Backend diffs present in the worktree predate this task (Phase 3A.2) and were not touched here.

---

## 7. Testing

### 7.1 Frontend

Commands run from `apps/main-web`:

| Command | Result |
|---|---|
| `npm test` | **310 tests, 310 passed, 0 failed** (duration ~4.45 s) |
| `npm run build` | Typecheck passed; Vite production build succeeded (only the pre-existing chunk-size warning) |

Coverage added or extended for:

- every public route known and reachable without a session;
- `/operator` known but absent from public navigation;
- login success through the existing contract (trimmed email, no token on login, no retries);
- non-operator role rejection;
- malformed login response fail-closed behavior;
- 401/403/429/network error messages;
- expired-token and expiry-skew behavior;
- return-destination sanitization (external URL, protocol-relative URL, operator loop, unknown path, overlong value);
- no `localStorage`, `sessionStorage`, cookie, IndexedDB, or `console` use in operator code;
- anonymous initial session state and no storage `getItem`/`setItem`;
- public `events` request without `Authorization`; tokenized request with `Bearer`;
- anonymous controller refusing to POST and sending no request;
- anonymous tracking making no status request;
- rejected token calling `onUnauthorized` once without reload;
- token disappearing mid-poll stopping further requests;
- anonymous locked refresh panel with operator sign-in link and no refresh trigger;
- anonymous header hiding refresh and linking to operator access;
- static render of the anonymous operator page with form fields, password length, public return link, and scope language.

### 7.2 Backend (read-only verification)

Commands run from the repository root with the existing virtual environment:

| Command | Result |
|---|---|
| `./.venv/Scripts/python.exe -m pytest backend/tests/test_refresh_security_phase3a2.py -q` | **23 passed** in 9.64 s |
| `./.venv/Scripts/python.exe -m pytest backend/tests/test_refresh_phase1c2.py -q` | **18 passed** in 6.05 s |
| `./.venv/Scripts/python.exe -m pytest backend/tests/test_hardening.py -q` | **21 passed** in 3.57 s |

These confirm the existing refresh role guard, authentication behavior, and hardening behavior still hold. No backend file was edited during this phase.

### 7.3 Browser verification

- Dev server: `npm run dev` at `http://127.0.0.1:5173/`.
- Backend was intentionally offline to verify the anonymous public-first state without issuing protected traffic.
- `#/operator?returnTo=%2Fsources` rendered the operator sign-in form, in-memory session note, scope panel, and "Back to Data Sources" link, with no public-page restriction.
- `#/sources` rendered the locked "Sign-in required" refresh panel, the "Provider ingestion is operator-only" explanation, the "Operator sign-in" link, and no refresh triggers.
- Network inspection showed no refresh or refresh-status requests. The only pending request was the public health check; the console showed connection-refused errors for that public check because the backend was stopped.
- Responsive layout was checked at a narrow viewport; the operator entry and metadata collapse as intended.

**Not verified in a browser in this phase:** a successful live login, live token expiry, and a real refresh against a running backend with a seeded `rescue_operator`. Those paths are covered by contract/unit tests and the existing backend tests, but a live end-to-end run remains a separate verification step.

---

## 8. Security checks

| Requirement | Evidence |
|---|---|
| No privileged token persistence | Session is React state only; source-scan test rejects storage and cookie usage; provider initializes to `null` |
| No hardcoded credentials | Credentials come only from the form; no default account or password in source |
| No authentication bypass | Client-side role check is additive; backend `require_roles` remains the authority on every refresh route |
| No public-route restrictions | Public routes remain in `ENABLED_PATHS`; `/operator` is not a guard; tests exercise all enabled paths anonymously |
| No sensitive token logging | Source-scan test rejects `console` usage in operator files; no token is placed in URLs |
| Clear state on logout | `logout()` nulls the session reference and state; shell cancels refresh and clears refresh state on sign-out |
| Open redirect prevention | `sanitizeReturnTo` allowlists known public pages and rejects external and protocol-relative values |
| Expired or invalid token safety | 5-second skew, automatic expiry timer, per-request token reads, 401 session clearing |
| Anonymous refresh prevention | Controller and status sync guard before requests; tests assert zero anonymous POST/GET calls |
| Existing public API access unchanged | Public events request carries no `Authorization` in tests |
| Dependency and deployment safety | No new dependency; no migration; no deployment; no backend change |

---

## 9. Remaining blockers and limitations

1. **No live end-to-end operator run in this phase.** A running backend with a seeded `rescue_operator` account was not used for a browser sign-in and real refresh. The UI contract, transport, and backend authorization are covered separately.
2. **Existing backend session model.** There is no refresh token, revocation endpoint, cookie session, or SSO. Expiry, 401, or explicit logout are the only ways a session ends. Changing that would require a separate authorized backend task.
3. **Reload always signs out.** This is intentional for an in-memory-only token and is asserted structurally.
4. **`GET /api/v1/ingestion/refresh` is not currently consumed by the Main Website UI.** The authenticated client supports it and no anonymous path exists, but it is not exercised through the interface.
5. **No production deployment or account provisioning** was part of this task, and no claim is made that a production operator account exists.
6. **Pre-existing build warning:** the main bundle exceeds Vite's 500 kB advisory threshold. It is unrelated to this phase and was not changed.

---

## 10. Next authorized step

Run a live, isolated verification with a running backend and a seeded `rescue_operator` account:

1. Sign in through `#/operator`.
2. Confirm refresh controls appear and a POST carries `Authorization: Bearer …`.
3. Confirm status and job polling carry the token.
4. Force token expiry or rejection and confirm the session clears with a useful message.
5. Confirm logout and reload return the browser to anonymous public browsing.

No further implementation should begin until that verification is authorized.
