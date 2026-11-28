# Phase 3A.3 — Public-First Operator Access

Date: 2026-11-06
Repository: `E:\project\RESQNET-AI`
Task type: read-only architecture and compatibility assessment
Scope: Main Website (`apps/main-web`), backend authentication/authorization, and
the existing Rescue Dashboard operator session.

No application source, backend authentication, database, migration,
dependency, deployment, or Rescue Dashboard file was modified. No server or
test suite was started for this phase. Every behavioural statement below is
read from source and cites the file and line that establish it. Runtime claims
are explicitly marked as unverified.

---

## 1. Existing authentication architecture

### 1.1 Evidence summary

| Concern | Implementation | Evidence | State |
| --- | --- | --- | --- |
| Login API | `POST /api/v1/auth/login` accepts `{email, password}` and returns `{data: {access_token, token_type, expires_in, user}}` | `backend/app/api/routes/auth.py:32-40`, `backend/app/auth/schemas.py:4-7` | Verified |
| Demo session API | `POST /api/v1/auth/demo-session` issues the same scoped token, only when demo seeding, development/test environment, demo-auto-login flag, and a loopback client all hold | `backend/app/api/routes/auth.py:43-80` | Verified |
| Token format | `base64url(JSON{sub,exp})` + `"."` + `base64url(HMAC-SHA256)`; not a JWT, no `iat`, `jti`, role, or organization in the payload | `backend/app/auth/security.py:28-32` | Verified |
| Token validation | HMAC verified with `hmac.compare_digest`, then `exp` checked against UTC now; returns `sub` or `None` | `backend/app/auth/security.py:35-47` | Verified |
| Token lifetime | `RESQNET_TOKEN_TTL_MINUTES`, default `60`; `expires_in = ttl_minutes * 60` | `backend/app/core/config.py:352`, `backend/app/api/routes/auth.py:18-29` | Verified |
| Refresh mechanism | None. No refresh token, no rotation, no revocation list, no server-side session store | `backend/app/auth/security.py`, `backend/app/api/routes/auth.py` | Absent |
| Password hashing | scrypt with per-password salt and encoded parameters; timing-equalized unknown-user check | `backend/app/auth/security.py:11-25`, `backend/tests/test_hardening.py:423` | Verified |
| Authentication dependency | `HTTPBearer(auto_error=False)`; missing/malformed header, invalid/expired token, unknown user, or inactive user → `401` | `backend/app/api/dependencies.py:12, 21-34` | Verified |
| Authorization dependency | `require_roles(*roles)` → `403 "Insufficient role permission."` on role mismatch | `backend/app/api/dependencies.py:37-42` | Verified |
| Registered roles | `citizen`, `verifier`, `rescue_operator`; no admin role | Phase 3A.2 report; role usage in `apps/rescue-dashboard/src/rescueState.ts` (`REVIEW_ROLES`) | Documented / Verified |
| Error envelope | `HTTPException` → `{error: {code, message}, meta}`; 401 code `unauthorized`, 403 code `forbidden` | `backend/app/main.py:670-673` | Verified |
| Login rate limit | Auth bucket `10/min` (middleware, before route) | `backend/app/core/config.py` (`rate_limit_auth_requests`), `backend/tests/test_hardening.py:200` | Verified |
| CORS | Explicit origins only, `allow_credentials=False`, methods `GET/POST/PATCH/OPTIONS`, headers include `Authorization` | `backend/app/main.py:278-284` | Verified |
| Cookie/session support | No `Set-Cookie`, no cookie parsing, no CSRF token, no server session store; `allow_credentials=False` | `backend/app/main.py:278-284`; `backend/app/auth/` | Absent |
| Operator display identity | Login response includes `id`, `organization_id`, `email`, `role` | `backend/app/api/routes/auth.py:23-28` | Verified |
| Refresh control authorization | All four refresh routes require `rescue_operator` | `backend/app/api/routes/refresh.py:38, 53, 68, 87, 112` | Verified |
| Refresh audit identity | Actor user ID and organization are recorded from the authenticated `UserModel` | Phase 3A.2 report; `backend/app/api/routes/refresh.py:87` onward | Documented |

### 1.2 What the token does and does not prove

The token proves only "this request was signed by the server for user `sub`,
before `exp`". It carries no role and no organization. `get_current_user`
reloads the user row on every request, so:

- a role change or deactivation takes effect on the next request;
- the refresh route's organization/actor audit data always comes from the
  database, not from the token;
- a token cannot be edited to add a role without invalidating the HMAC.

The token is signed, not encrypted. Its payload is readable by anyone holding
it, but contains only the user UUID and expiry. It must still be treated as a
credential because possession is sufficient to act as that user until expiry.

### 1.3 Existing frontend session patterns

| Application | Session location | Evidence | Notes |
| --- | --- | --- | --- |
| Main Website (active entry) | None | `apps/main-web/src/main.tsx:5-13` renders `RootApp`; `RootApp.tsx` has no auth state or guard | Public-only today |
| Main Website (idle legacy `App.tsx`) | React state `citizenToken` | `apps/main-web/src/App.tsx:606, 686-699, 758, 1865` | Not mounted by `main.tsx`; citizen login only |
| Main Website browser storage | Only the sidebar-collapse flag | `apps/main-web/src/components/Sidebar.tsx:79, 89` | No credential is persisted |
| Rescue Dashboard | React state `token` + `sessionUser` | `apps/rescue-dashboard/src/App.tsx:76-78, 190-204` | In-memory only; cleared by `endSession` |
| Rescue Dashboard demo boot | Automatic `POST /auth/demo-session` unless disabled | `apps/rescue-dashboard/src/App.tsx:61-63, 206-242, 686-709` | Development/demo convenience |
| Rescue Dashboard logout | Client-side state clear; no server call | `apps/rescue-dashboard/src/App.tsx:167-188, 500-511` | Consistent with stateless tokens |
| Rescue Dashboard refresh status | Calls the protected status route **without** a token | `apps/rescue-dashboard/src/api.ts:294-299` | Pre-existing Phase 3A.2 blocker B-3A2-02 |

No existing frontend persists a bearer token in `localStorage`,
`sessionStorage`, or a cookie. The only existing operator session pattern is
in-memory React state, which is directly reusable.

### 1.4 Can the existing authentication be reused safely?

Yes, for a browser operator session, with these constraints:

1. Reuse `POST /api/v1/auth/login`, the existing token format, and the existing
   `rescue_operator` role. Do not invent a role, permission, or token.
2. Hold the token in memory only. Do not embed an operator credential in the
   build, a config file, or a public environment variable.
3. Accept the stateless-session consequences: tab reload signs the operator
   out; logout is client-side; there is no revocation.
4. Treat the server as the only authorization authority. Client checks are UX
   gates, never security boundaries.

---

## 2. Recommended authentication approach

### 2.1 Recommendation

**A public-first, in-memory operator session with a discreet `#/operator`
route, reusing the existing bearer login and `rescue_operator` role.**

The Main Website stays a public website. It gains one optional route that
hosts a login panel, one in-memory session provider, and operator-aware gating
on the existing refresh controls. No public page requires a session, and no
global route guard is introduced.

### 2.2 Why this approach

| Criterion | This approach |
| --- | --- |
| Reuses existing systems | Same login endpoint, token format, role, authorization dependency, audit actor |
| Public browsing unaffected | Session provider wraps the app but every page renders identically when no token exists |
| Discreet entry | One icon/button in the header and one link in the sidebar footer; no new primary navigation item |
| Return to context | `returnTo` is carried in the hash query, so the public page and its query state are restored |
| Least privilege | Only the four ingestion refresh calls receive the token; public reads stay anonymous |
| No new persistence | In-memory only; no `localStorage`, `sessionStorage`, or cookie |
| Backend changes | None required |
| Failure containment | Expiry or `401` clears only operator state; public pages and public data remain usable |

### 2.3 Rejected alternatives

| Alternative | Why rejected for this phase |
| --- | --- |
| Mandatory login wall or global route guard | Violates the public-first requirement and would break every public route and test |
| `localStorage` token | Persistent XSS-readable credential; explicitly disallowed without documented justification and explicit approval |
| `sessionStorage` token | Still XSS-readable and survives tab reloads; no approval and no need for a discretionary control |
| HttpOnly cookie session | Not supported by the backend today; requires `Set-Cookie`, cookie authentication, CSRF protection, `allow_credentials=True`, and a compatible CORS origin policy |
| Embedded/shared operator token in the frontend | Destroys per-operator audit attribution and leaks a credential to every visitor |
| Reusing `POST /auth/demo-session` on the public site | Route is intentionally restricted to development/test, loopback, seeded demo data, and an explicit flag; not a public login mechanism |
| Building a second auth service or token type | Contradicts the instruction not to invent authentication systems |
| Putting the token in a query string | Leaks into history, logs, referrers, and screenshots |

### 2.4 Session model

```
OperatorSession (React context, memory only)
  status: "anonymous" | "authenticating" | "authenticated" | "expired"
  token: string | null              // never rendered, never persisted
  user: { id, organization_id, email, role } | null
  expiresAt: number | null          // derived from expires_in
  login(email, password): Promise<LoginOutcome>
  logout(): void
  getToken(): string | null         // returns null when expired
```

Rules:

- `login` calls `POST /auth/login`, then accepts the session only when
  `user.role === "rescue_operator"`. Other roles receive a clear "not
  authorized for ingestion refresh" message and the token is discarded.
- `expiresAt` is computed from the server's `expires_in`; the server's `exp`
  remains authoritative.
- A timer clears the session at `expiresAt`; `getToken()` also checks the
  deadline before returning a token.
- Any `401` from a protected refresh call clears the session. `403` does not
  clear a valid session; it reports a role/authorization problem.
- `logout` clears state, aborts an in-flight refresh poll, and clears the
  refresh job/status state. It never navigates away from a public page.

---

## 3. Public versus protected route matrix

### 3.1 Website routes

`RootApp.tsx:268-352` chooses a page from the hash route with no authentication
condition. `isPagePath` is the only "known route" check
(`apps/main-web/src/lib/nav.ts:304-322`). Nothing in the router, shell, or page
selection reads a session.

| Route | Public today | After Phase 3A.3 | Behaviour without a session |
| --- | --- | --- | --- |
| `#/overview` | Public | Public | Immersive globe, all data loaded anonymously |
| `#/map` | Public | Public | Map, filters, event detail public |
| `#/geospatial` | Public (compatibility route) | Public | Legacy workspace public |
| `#/events` | Public | Public | Search/filter/detail public; `q`, `view`, `event` query preserved |
| `#/incidents` | Public | Public | Public incident projection only |
| `#/sources` | Public | Public; refresh panel gated | Provider registry and health public; refresh triggers require operator session |
| `#/weather` | Public | Public | Point weather public |
| `#/earthquake` | Public | Public | Official records public |
| `#/cyclone` | Public | Public | Official records public |
| `#/wildfire` | Public | Public | Official records public |
| `#/analytics` | Public | Public | Snapshot-derived analytics public |
| `#/reports` | Public | Public | Public history/export public |
| `#/risk` | Public | Public | Rule-based point assessment public |
| `#/operator` | Does not exist | New login panel | Renders only the login/public explanation; it is not a gate for anything else |
| Unknown hash | Not found page | Not found page | Public |

`/overview` is immersive: `AppShell.tsx:78-101` omits the sidebar and header for
that route. The operator entry for `/overview` must therefore live in the
existing Overview toolbar/modules flyout (`OverviewPage.tsx:538-623`), not only
in the header.

### 3.2 API endpoints

| Endpoint | Auth today | After Phase 3A.3 | Used by Main Website |
| --- | --- | --- | --- |
| `POST /api/v1/auth/login` | Public, 10/min | Public, 10/min | Yes, from `#/operator` only |
| `POST /api/v1/auth/demo-session` | Restricted dev/test loopback | Unchanged | **No** |
| `GET /api/v1/health` | Public | Public | Yes, anonymous |
| `GET /api/v1/hazards` | Public | Public | Yes, anonymous |
| `GET /api/v1/sources` | Public | Public | Yes, anonymous |
| `GET /api/v1/events` | Public | Public | Yes, anonymous |
| Public incident reads | Public | Public | Yes, anonymous |
| Weather / risk reads | Public | Public | Yes, anonymous |
| `GET /api/v1/ingestion/refresh/status` | `rescue_operator` | Unchanged | Only when a session exists |
| `GET /api/v1/ingestion/refresh` | `rescue_operator` | Unchanged | Only when a session exists |
| `POST /api/v1/ingestion/refresh` | `rescue_operator` | Unchanged | Only when a session exists |
| `GET /api/v1/ingestion/refresh/{job_id}` | `rescue_operator` | Unchanged | Only when a session exists |
| Incident review queue, rescue teams/tasks, verification | Existing role checks | Unchanged | **No** |

### 3.3 Proof that authentication does not become a global guard

- `RootApp.tsx` selects pages before any session concept exists.
- `AppShell.tsx` has no conditional rendering tied to identity.
- `AppDataContext.tsx:148-291` loads health, hazards, sources, events, and
  refresh status in one anonymous pass. Only the refresh-status request is
  affected by Phase 3A.2; the other four remain anonymous and independent.
- A future session provider is additive: pages read the same `useAppData()`
  values; only refresh controls read the operator context.
- The only route that renders a login form is `#/operator`. Every other route
  renders its normal public content whether or not a token exists.

---

## 4. Login and logout flow

### 4.1 Discreet entry points

| Surface | Placement | Behaviour |
| --- | --- | --- |
| Header (non-immersive routes) | Replace the always-visible refresh button with a compact operator/key button when anonymous, in the same slot | Navigates to `#/operator?returnTo=<current route+query>`; no POST |
| Header (signed in) | Normal refresh button plus a small "Operator" session indicator | Refresh works as today |
| Sidebar footer | A low-emphasis "Operator access" text button below the connection status | Same navigation; accessible when the header slot is crowded on mobile |
| Overview toolbar | One icon button in the existing toolbar or modules flyout | Same navigation; required because `/overview` has no header |
| Sources refresh panel | Inline notice and "Sign in to refresh" button | Same navigation with `returnTo=/sources` |
| Sources provider rows | Refresh buttons disabled with reason "Operator sign-in required" | Never POST anonymously |

The entry is not added to `NAV_GROUPS` (`apps/main-web/src/lib/nav.ts:111-192`),
so it never appears as a primary module or alters the eight "Planned" items
asserted by `apps/main-web/src/render.test.mjs:83-86`.

### 4.2 Login flow

```
Public page (any route, no session)
        |
        | click operator entry
        v
#/operator?returnTo=<sanitized public path + query>
        |
        | submit email + password
        v
POST /api/v1/auth/login
        |
        +-- 401 -> "Invalid email or password." (backend message)
        +-- network/5xx -> retry guidance; stay on operator page
        +-- 200, role != rescue_operator -> discard token; "not authorized for ingestion refresh"
        +-- 200, role == rescue_operator
                |
                v
        in-memory session + expiresAt
                |
                | fetch refresh status with Bearer token
                v
        navigate(returnTo)   // previous public page and query restored
```

Details:

- `returnTo` is sanitized before use: it must be a relative hash path, must
  resolve to a known public `PagePath`, must not be `/operator`, must not
  contain a scheme, `//`, backslash, control characters, or `..`. Invalid values
  fall back to `/overview`.
- If the user opens `#/operator` directly, the operator page offers "Continue
  browsing" back to `/overview`; there is no forced redirect away from public
  pages.
- The operator page states that public browsing never requires sign-in, that
  the session is memory-only, and that it ends when the tab is reloaded or the
  token expires.
- In showcase mode (`isShowcaseRequested`), the operator panel is not rendered;
  the page explains that the build has no backend and cannot authenticate.
- The password field is cleared on success and on unmount. The password is
  never stored, logged, or placed in React DevTools-visible state longer than
  the submit handler.

### 4.3 Logout and expiry flow

| Event | Behaviour |
| --- | --- |
| Explicit logout | Clear token/user/expiry; abort refresh polling; clear refresh job/status/error/cooldown; if on `#/operator`, navigate to `returnTo` or `/overview`; if on a public page, stay there |
| Client-side expiry timer | Same clearing; show "Operator session expired. Public pages remain available." |
| `401` from a refresh call | Same clearing; explain that the session expired; no automatic redirect of a public page |
| `403` from a refresh call | Keep the session; show "This account is not authorized for ingestion refresh." |
| Tab reload / new tab | Session is gone (in-memory); the site is fully public; re-enter through the operator entry |
| Public page navigation | Session is preserved because hash navigation does not reload the page |
| Back/forward | Login state is independent of history; `returnTo` is not stored in browser storage |

No backend logout call exists or is needed: tokens are stateless and cannot be
revoked. Logout is explicitly a client-side cleanup, and this limitation is
stated in the operator panel.

---

## 5. Token/session security analysis

### 5.1 Browser suitability of the current token

| Property | Assessment |
| --- | --- |
| Format | Custom HMAC-signed payload, not a JWT. It is opaque enough for transport but readable; do not treat it as confidential. |
| Entropy/integrity | 32-byte HMAC-SHA256 signature; tampering invalidates it. Secret is server-side (`token_secret`), never shipped to the browser. |
| Lifetime | 60 minutes by default, no refresh token. Short enough to bound theft; long enough for a manual ingestion job (polling deadline is 240 s). |
| Revocation | None. Logout and role changes are not immediate for an already-issued token, except that `get_current_user` rechecks `is_active` and reloads the role each request. |
| Storage today | No browser persistence exists in the Main Website. The only existing operator pattern is React state in the Rescue Dashboard. |
| Transport | Must be HTTPS in production. A bearer token over HTTP is exposed to any network observer. |
| Logging | The frontend `ApiClient` does not log requests; backend tests assert refresh audit/job data contains no token or header. New code must not log the token or the login body. |

### 5.2 Storage decision

**Recommended: memory only.**

- No `localStorage`: persistent, XSS-readable, survives tab close, and is
  explicitly disallowed without documented justification and approval.
- No `sessionStorage`: still XSS-readable and survives reload; it would only
  add convenience at the cost of a larger exposure window.
- No cookie: the backend does not issue or read cookies, and `allow_credentials`
  is `False`.
- Consequence: a tab reload signs the operator out. This is acceptable for a
  discretionary ingestion control and is disclosed in the UI.
- If a later phase wants reload persistence, the correct next step is an
  HttpOnly cookie session with CSRF protection, not a browser storage token.

### 5.3 XSS exposure

- React escapes rendered values; the Main Website has no
  `dangerouslySetInnerHTML` or direct `innerHTML` usage (grep of
  `apps/main-web/src` returns no matches).
- An injected script could still read an in-memory token while the tab is open
  and could call the refresh API. In-memory storage limits persistence but does
  not make XSS harmless.
- `apps/main-web/vercel.json` currently sets `X-Content-Type-Options`,
  `Referrer-Policy`, and `X-Frame-Options`, but **no Content-Security-Policy**.
  A CSP is a recommended separate hardening task; it is not part of this phase
  and must not be claimed as present.
- The token must never be placed in rendered text, `title`, `data-*`
  attributes, URLs, error messages, or analytics.

### 5.4 CSRF

- With `Authorization: Bearer`, the browser does not attach the credential
  automatically to cross-site requests; CSRF is not applicable to this flow.
- If cookie-based authentication is proposed later, it must add:
  `allow_credentials=True` with explicit (non-wildcard) origins, a CSRF token
  (double-submit or synchronizer pattern), `SameSite` cookies, and origin
  validation on state-changing routes. None of that exists today.

### 5.5 CORS and credentials

`backend/app/main.py:278-284`:

```python
allow_origins=list(app_settings.cors_origins),
allow_credentials=False,
allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
```

- Bearer requests work with `allow_credentials=False`; the `Authorization`
  header is explicitly allowed.
- The deployed website origin must be in `RESQNET_CORS_ORIGINS`; wildcards are
  rejected and production requires explicit origins
  (`backend/app/core/config.py:94`, `backend/tests/test_hardening.py:364-421`).
- If the website and API are served from the same origin through a proxy, CORS
  may not be exercised; this must be verified per deployment, not assumed.

### 5.6 Unauthorized responses and failure handling

| Response | Meaning | Client action |
| --- | --- | --- |
| `401 unauthorized` | Missing, expired, malformed, unknown, or inactive user | Clear the operator session; explain expiry; do not retry; public pages stay usable |
| `403 forbidden` | Valid session, insufficient role | Keep session; explain that only `rescue_operator` can refresh; do not retry |
| `409` | Another refresh is running | Existing message; no new job |
| `429` | Cooldown or rate limit | Existing cooldown handling; respect `Retry-After` |
| `503` | Refresh storage/worker unavailable | Existing message; no fabricated success |

`apps/main-web/src/lib/refresh.ts:201-223` currently has no `401`/`403`
branches. Implementation must add explicit messages rather than falling through
to a raw HTTP error.

### 5.7 Session cleanup

On logout, expiry, or `401`, implementation must:

1. set token and user to `null`;
2. clear the expiry timer;
3. abort `RefreshController` polling and reset its active flag;
4. clear `refreshStatus`, `refreshJob`, `refreshJobActive`, `refreshError`, and
   `refreshCooldownSeconds`;
5. leave `health`, `hazards`, `sources`, `events`, and all page state intact;
6. avoid any redirect unless the user is on `#/operator`.

### 5.8 Residual risks

| Risk | Severity | Mitigation in this design | Remaining |
| --- | --- | --- | --- |
| XSS steals the in-memory token | High | No unsafe HTML sinks; token never persisted; short TTL | No CSP yet; XSS protection depends on application correctness and hosting headers |
| Token replay until expiry | Medium | HTTPS, short TTL, in-memory only | No revocation; logout is client-side |
| Shared/kiosk browser leaves a session | Medium | Logout and expiry clear state; reload clears it | Operator discipline; document it |
| Client clock skew | Low | Server `exp` is authoritative; client expiry is UX only | A skewed clock may cause an early/late prompt |
| Token leaked in logs/screenshots | Medium | Never render or log; password cleared | Hosting/proxy logging must be reviewed separately |
| Wrong-role session | Low | Client accepts only `rescue_operator`; server returns `403` regardless | None beyond UX |

---

## 6. Main Website refresh integration plan

### 6.1 Current state after Phase 3A.2

- `AppDataContext.tsx:210` fetches `ingestion/refresh/status` anonymously inside
  the public refresh pass. Since Phase 3A.2 this returns `401`.
- The status rejection is currently swallowed: the `statusResult` branch only
  handles the fulfilled case, so health/hazards/sources/events still load and
  the page shows no status error (`AppDataContext.tsx:266-287`).
- `AppDataContext.tsx:298-310` creates a `RefreshController` with the plain
  `ApiClient` and no token.
- `startRefresh` (`AppDataContext.tsx:312-320`) posts without a token.
- `refresh.ts:286-296` POSTs `ingestion/refresh`; `refresh.ts:325-328` GETs
  `ingestion/refresh/{job_id}`; neither carries a token.
- `api.ts:59-79` already supports an optional `token` on `RequestOptions` and
  `MutationOptions`; `api.ts:323-335` sets `Authorization: Bearer` only when
  supplied.
- `Header.tsx:148-163` always renders the refresh button; its disabled reason
  covers showcase/running/cooldown/loading only.
- `SourcesPage.tsx:63-73` and `:207-220` wire the refresh panel and provider
  rows to `data.startRefresh` without an operator check.

### 6.2 Integration design

1. **Extend `RefreshApi` with a token.**
   `apps/main-web/src/lib/refresh.ts:225-234` adds `token?: string` to both
   `post` and `get` option types. `runRefreshJob` and `pollRefreshJob` pass it
   through. `RefreshControllerDeps` gains:
   - `getToken: () => string | null` (re-read per request so an expiring
     session is not used after its deadline);
   - `onUnauthorized: () => void` (clear session);
   - `onOperatorRequired: () => void` (open the operator panel, no POST).

2. **Gate `startRefresh`.**
   `AppDataContext.startRefresh` checks `operator.getToken()` first. If null,
   it sets a user-facing "Operator sign-in required to start ingestion" notice
   and calls `onOperatorRequired` (navigate to
   `#/operator?returnTo=<current>`); it does not call the controller.
   The existing single-flight, cooldown, and showcase guards remain unchanged.

3. **Fetch status only when a session exists.**
   In `AppDataContext.refresh()`, include the status request only when
   `operator.getToken()` is non-null, and pass the token. When anonymous, set
   `refreshStatus` and `refreshJob` to `null` and do not issue the request. This
   removes the guaranteed anonymous `401` and the swallowed rejection.
   Public health/hazards/sources/events requests stay anonymous and unchanged.

4. **React to session changes.**
   When the session becomes authenticated, re-fetch refresh status and adopt an
   active job as today (`AppDataContext.tsx:266-287`). When it becomes
   anonymous, cancel polling and clear all refresh state. Do not reload public
   datasets solely because of login/logout.

5. **Surface `401`/`403` correctly.**
   `refresh.ts` `describeRefreshError` gains:
   - `401` → "Your operator session expired. Sign in again to refresh."
   - `403` → "This account is not authorized for ingestion refresh."
   `RefreshController.execute` calls `onUnauthorized` on `401` before clearing
   the active flag, so the session is cleared once and the UI returns to the
   public state.

6. **Make refresh controls operator-aware.**
   - `Header` receives `operatorSignedIn` and `onOperatorAccess`.
     Anonymous: render a compact operator/key button in the refresh slot,
     navigating to the operator route (or render the refresh button disabled
     with the title "Operator sign-in required" plus the sidebar entry; either
     variant preserves the layout).
     Signed in: render the existing refresh button and a small session
     indicator.
   - `SourcesPage` passes `operatorSignedIn` to `RefreshPanel` and
     `DataSourceCard`. Anonymous: trigger buttons are disabled with reason
     "Operator sign-in required", and an inline "Sign in to refresh" button
     links to the operator route with `returnTo=/sources`.
   - `OverviewPage` toolbar/modules flyout gets the same discreet entry.

7. **Never tokenize public reads.**
   Only the four `ingestion/refresh*` calls receive `token`. Health, hazards,
   sources, events, incidents, weather, and risk calls remain anonymous. The
   `ApiClient` continues to hold no token itself; each call supplies one
   explicitly.

8. **No credential in configuration.**
   No `VITE_` variable, fixture, or default account is added. The operator
   types credentials into the panel, or an operator account is provisioned
   out-of-band by the deployment owner.

### 6.3 Refresh state matrix

| Session | Public data | Refresh status request | Header refresh control | Sources refresh panel | POST refresh |
| --- | --- | --- | --- | --- | --- |
| Anonymous | Loads normally | Not sent | Operator entry | Disabled + sign-in link | Never sent |
| Authenticating | Unchanged | Not sent until success | Busy/disabled | Disabled | Never sent |
| Authenticated (`rescue_operator`) | Unchanged | Sent with Bearer | Normal refresh | Enabled | Sent with Bearer |
| Expired / `401` | Unchanged | Cleared | Operator entry | Disabled + sign-in link | Not retried |
| Authenticated non-operator | Unchanged | Not used | Operator entry / role message | Disabled | Never sent (server would 403) |
| Showcase build | Public fixtures | Not sent | Unavailable offline | Unavailable offline | Never sent |

### 6.4 Multi-tab and reload behaviour

- Each tab has an independent in-memory session. A second anonymous tab will
  not fetch status and will not adopt a job; this is expected and does not
  affect the backend single-flight guarantee.
- A signed-in tab that reloads becomes anonymous and must sign in again.
- An operator who signs in while a job is already active will adopt it through
  the existing `RefreshController.track` path
  (`AppDataContext.tsx:270-281`), without a second POST.

---

## 7. Exact files likely to change during implementation

No file below is changed in Phase 3A.3. This is the expected implementation
surface.

### 7.1 New files

| File | Purpose |
| --- | --- |
| `apps/main-web/src/lib/operatorSession.ts` | Pure session helpers: expiry calculation, response validation, `returnTo` sanitization, role acceptance |
| `apps/main-web/src/lib/operatorSession.test.mjs` | Unit tests for the helpers (Node test runner) |
| `apps/main-web/src/data/OperatorSessionContext.tsx` | In-memory React context/provider/hook |
| `apps/main-web/src/pages/OperatorPage.tsx` | Login panel, public explanation, showcase/expired states |
| `apps/main-web/src/operatorAccess.test.mjs` | Route/return-to/gating/rendering tests |
| `apps/main-web/src/styles/operator.css` | Operator panel and session-indicator styles, imported from `main.tsx` or `shell.css` |

### 7.2 Modified files

| File | Change |
| --- | --- |
| `apps/main-web/src/main.tsx` | Import the operator stylesheet if a separate file is used |
| `apps/main-web/src/RootApp.tsx` | Wrap `WebsiteShell` in `OperatorSessionProvider`; add the `/operator` page branch; capture/sanitize `returnTo`; pass operator props to `AppShell` |
| `apps/main-web/src/lib/nav.ts` | Add `/operator` to `PagePath` and `PAGE_TITLES`; keep it out of `NAV_GROUPS` and `ENABLED_PATHS` so it is routable but not a primary module |
| `apps/main-web/src/components/AppShell.tsx` | Accept and forward `operatorSignedIn`/`onOperatorAccess`; no change to the public content path |
| `apps/main-web/src/components/Header.tsx` | Operator-aware refresh slot and session indicator |
| `apps/main-web/src/components/Sidebar.tsx` | Low-emphasis "Operator access" footer link |
| `apps/main-web/src/data/AppDataContext.tsx` | Token-aware status fetch, token-aware controller, gated `startRefresh`, session-change cleanup, `401` handling |
| `apps/main-web/src/lib/refresh.ts` | Token on `RefreshApi`; token/`getToken` on run options and controller deps; `401`/`403` messages; `onUnauthorized`/`onOperatorRequired` |
| `apps/main-web/src/pages/SourcesPage.tsx` | Pass operator state; inline sign-in notice; disable provider refresh triggers |
| `apps/main-web/src/components/RefreshPanel.tsx` | `operatorRequired` prop and sign-in affordance |
| `apps/main-web/src/components/DataSourceCard.tsx` | Reason text for operator-required disablement |
| `apps/main-web/src/pages/OverviewPage.tsx` | Discreet operator entry in the immersive toolbar/modules flyout |
| `apps/main-web/src/test/entry.ts` | Export the new helpers/components for tests |
| `apps/main-web/src/refresh.test.mjs` | Update controller/shell tests for token and operator-required states |
| `apps/main-web/src/render.test.mjs` | Update shell rendering expectations for the anonymous header |
| `apps/main-web/src/router.test.mjs` | Add `/operator` known-route and title assertions |
| `apps/main-web/src/nav.test.mjs` | Assert `/operator` is routable but absent from `NAV_GROUPS` |
| `apps/main-web/src/api.test.mjs` | Assert the token is sent only when supplied and never in the URL |

Not changed: `apps/main-web/src/App.tsx` (idle legacy entry), all backend
files, `apps/rescue-dashboard/**`, shared contracts, migrations, dependencies,
and deployment configuration.

---

## 8. Required backend changes, if any

### 8.1 Required for the recommended design

**None.**

The recommended flow uses only existing backend behaviour:

- `POST /api/v1/auth/login` already issues an operator token with
  `expires_in` and the user's role (`auth.py:18-40`).
- `get_current_user` and `require_roles("rescue_operator")` already protect all
  four refresh routes (`dependencies.py:21-42`, `refresh.py:38-112`).
- The existing audit trail already records the token's actor and organization
  for accepted refreshes (Phase 3A.2).
- CORS already permits the `Authorization` header without credentials
  (`main.py:278-284`).
- No schema, role, permission, token format, or migration change is required.

### 8.2 Explicitly not authorized in this phase

These are possible future hardening items, not proposals to implement now:

| Item | Why it is not in this phase |
| --- | --- |
| HttpOnly cookie session + CSRF | Requires backend cookie issuance, CSRF design, `allow_credentials=True`, and CORS policy changes; larger than this assessment |
| Refresh tokens / rotation / revocation | New auth system; not required for a 60-minute discretionary session |
| Login audit events | Would be a useful follow-up, but Phase 3A.2 audit scope covered refresh triggers/outcomes only |
| Operator account provisioning UI | Out of scope; accounts are provisioned by the deployment/seed process |
| CSP header | Valuable XSS hardening, but belongs to hosting/security hardening, not the access design |
| Rescue Dashboard status-token fix | Pre-existing blocker B-3A2-02; changing it would violate the "do not change Rescue Dashboard" restriction |

### 8.3 Operational prerequisites (not code changes)

- Serve the Main Website and API over HTTPS in production.
- Add the deployed website origin to `RESQNET_CORS_ORIGINS` if the API is on a
  different origin.
- Provision at least one active `rescue_operator` account through the existing
  out-of-band account process. The website does not create accounts.
- Keep `RESQNET_TOKEN_TTL_MINUTES` at a short value (default 60); do not extend
  it to compensate for the lack of refresh tokens.
- Do not enable `demo_auto_login` or expose `demo-session` on the public site.

---

## 9. Regression test plan

### 9.1 Backend

No backend code changes are planned, so the existing suites are the
regression gate:

| Suite | What it must continue to prove |
| --- | --- |
| `backend/tests/test_refresh_security_phase3a2.py` | Anonymous `401`; wrong-role `403`; operator success; no job/provider call on rejection; audit actor/job correctness; rate limit/single-flight |
| `backend/tests/test_refresh_phase1c2.py` | Refresh API lifecycle and validation |
| `backend/tests/test_demo_session.py` | Demo session remains restricted to dev/test/loopback and is not a public bypass |
| `backend/tests/test_hardening.py` | Login rate limit, CORS validation, no timing leak, structured errors |
| `backend/tests/test_api.py`, `test_public_projection.py`, `test_events_phase1a.py` | Public reads remain anonymous and correctly projected |
| Full backend suite | No regression elsewhere |

Commands (repo root, existing virtual environment):

```bash
.venv/Scripts/python.exe -m pytest backend/tests/test_refresh_security_phase3a2.py
.venv/Scripts/python.exe -m pytest backend/tests/test_refresh_phase1c2.py backend/tests/test_demo_session.py backend/tests/test_hardening.py
.venv/Scripts/python.exe -m pytest backend/tests
```

These commands were not run in this read-only phase.

### 9.2 Frontend unit tests

| File | New or updated coverage |
| --- | --- |
| `src/operatorSession.test.mjs` | Login response validation; role acceptance/rejection; `expiresAt` calculation; expired `getToken()` returns null; logout clears; `returnTo` sanitization (`/events?q=x` accepted; `/operator`, `https://…`, `//evil`, `/\evil`, `..`, control chars rejected; fallback `/overview`) |
| `src/operatorAccess.test.mjs` | Operator page renders form only in live mode; anonymous shell shows operator entry, not a login wall; authenticated shell shows refresh; sources panel disabled with sign-in link; expiry message; no storage writes (spy on `localStorage`/`sessionStorage`/`document.cookie`) |
| `src/refresh.test.mjs` | Token passed to `POST /ingestion/refresh` and `GET /ingestion/refresh/{id}`; no token → no request; `401` clears session and aborts; `403` keeps session and shows role message; existing showcase/cooldown/single-flight tests unchanged |
| `src/api.test.mjs` | `Authorization` header present only with a token; absent otherwise; token never in the URL; tokenized GET not coalesced (existing behaviour) |
| `src/render.test.mjs` | Anonymous header/sidebar render the discreet entry; no primary nav change; the eight planned modules and active-route assertions still hold |
| `src/router.test.mjs` | `/operator` is known; title is defined; existing routes and unknown-path behaviour unchanged |
| `src/nav.test.mjs` | `/operator` is routable but not in `NAV_GROUPS`; `allNavItems()` count unchanged |

Commands (from `apps/main-web`):

```bash
npm test
npm run typecheck
npm run build
```

The existing suite already covers all public pages, the shell, refresh
controller semantics, API envelopes, and route/nav invariants
(`apps/main-web/package.json:10`). These commands were not run in this phase.

### 9.3 Manual browser regression matrix

| Scenario | Expected |
| --- | --- |
| Cold load of `#/`, `#/map`, `#/events`, `#/sources`, `#/weather`, `#/earthquake`, `#/cyclone`, `#/wildfire`, `#/analytics`, `#/reports`, `#/risk`, `#/incidents` | All render without login; no operator request in the network panel |
| Network panel on a public page | Only public endpoints; no `Authorization` header; no refresh-status call |
| Click operator entry from `#/events?q=flood&view=stale` | `#/operator?returnTo=…`; successful login returns to the same query |
| Login with `rescue_operator` | Header shows refresh + session indicator; sources panel enabled |
| Login with `citizen`/`verifier` | Clear "not authorized" message; token discarded; public page remains usable |
| Trigger refresh | One POST with `Authorization: Bearer`; polling GETs carry the token; audit actor is the operator |
| Wait for/force expiry, then trigger | `401`; session cleared; message shown; public data still visible |
| Logout | Public browsing continues; no refresh controls; no token in storage/URL |
| Tab reload while signed in | Back to anonymous public state; no stale token |
| `/overview` | Immersive globe works anonymously; operator entry reachable from the toolbar |
| Mobile widths 360 / 768 / 1280 | No layout regression; operator entry remains reachable |
| Showcase build | No operator form; existing offline labels unchanged |
| Rescue Dashboard | Unchanged; note its status panel still lacks a token (existing blocker) |

### 9.4 Security checks

- Inspect Application → Local Storage, Session Storage, and Cookies after login:
  no token.
- Inspect the URL/history after login: no token.
- Inspect network requests from public pages: no `Authorization` header.
- Confirm `Authorization` appears only on the four refresh endpoints (and the
  login request body contains the password only once, over HTTPS).
- Confirm `401` does not retry and does not loop.
- Confirm no token appears in DOM text, `title`, `data-*`, console, or error
  toasts.

---

## 10. Implementation sequence and acceptance criteria

### 10.1 Sequence

| Step | Work | Gate |
| --- | --- | --- |
| 1 | Add pure `operatorSession` helpers and tests (`returnTo`, expiry, response validation) | `npm test` passes; no UI changes yet |
| 2 | Add `OperatorSessionProvider` and mount it in `RootApp`; no visual change | Existing render/router/nav tests pass unchanged |
| 3 | Add `#/operator` route, page, and return-to navigation; keep it out of `NAV_GROUPS` | Direct load, invalid `returnTo`, showcase, and unknown-route tests pass |
| 4 | Add discreet entry points (header slot, sidebar footer, Overview toolbar) | All public pages render identically when anonymous; mobile widths checked |
| 5 | Extend `refresh.ts` with per-request token, `onUnauthorized`, and `onOperatorRequired`; update controller tests | Existing refresh semantics (showcase, cooldown, single-flight, polling) still pass |
| 6 | Update `AppDataContext`: token-aware status fetch, gated `startRefresh`, session-change cleanup | Anonymous pages issue no refresh-status request; login/logout transitions are clean |
| 7 | Update `SourcesPage`, `RefreshPanel`, `DataSourceCard`, `Header`, `AppShell` for operator states | Anonymous controls never POST; signed-in controls behave as today |
| 8 | Run full frontend tests, typecheck, build; run focused and full backend suites | All green; no backend diff |
| 9 | Browser-verify the matrix in §9.3 on an isolated backend and write the implementation report | Evidence captured; blockers listed honestly |

### 10.2 Acceptance criteria

1. No public route renders a login wall or requires a token; all thirteen
   existing routes load anonymously.
2. Authentication is not a global guard: no router, shell, or page-level
   redirect depends on session state.
3. A discreet operator entry exists on non-immersive pages and on `/overview`,
   but `/operator` is not a primary navigation module.
4. Successful `rescue_operator` login returns to the previous public path and
   query; invalid `returnTo` falls back to `/overview`.
5. Only `rescue_operator` sessions are accepted for refresh; other roles get a
   clear message and no refresh request is sent.
6. Only the four refresh endpoints receive `Authorization: Bearer`; public reads
   remain anonymous.
7. No anonymous refresh-status request is made, and the previous swallowed
   `401` is gone.
8. Anonymous refresh clicks never POST; they lead to the operator panel with a
   return path.
9. `401` and expiry clear only operator/refresh state; public data and the
   current page remain usable.
10. Logout returns to public browsing and clears all operator/refresh state.
11. No token is written to `localStorage`, `sessionStorage`, cookies, the URL,
    the DOM, or logs.
12. Showcase mode has no operator form and no backend requests.
13. Existing frontend tests, typecheck, build, focused backend refresh/auth
    tests, and the full backend suite pass with no backend code change.
14. The Rescue Dashboard, database, migrations, dependencies, and deployment
    configuration are unchanged.

### 10.3 Known blockers and limitations

| ID | Blocker / limitation | Status |
| --- | --- | --- |
| B-3A3-01 | No cookie/HttpOnly session support in the backend | Accepted; bearer-only design |
| B-3A3-02 | No token revocation or refresh token; logout is client-side | Accepted; short TTL, in-memory session |
| B-3A3-03 | Tab reload ends the operator session | Accepted and disclosed |
| B-3A3-04 | No operator account provisioning in the website | Operational prerequisite; accounts exist out-of-band |
| B-3A3-05 | No CSP on the deployed Main Website | Follow-up hardening; in-memory storage limits but does not remove XSS risk |
| B-3A3-06 | Rescue Dashboard `loadRefreshStatus()` still sends no token (B-3A2-02) | Out of scope per restriction; must be fixed in a Rescue Dashboard phase |
| B-3A3-07 | No runtime verification was performed in this phase | This report is source-based; implementation must run the §9 matrices |

---

## 11. Compliance statement

This phase was read-only:

- no application source file was modified;
- no backend authentication or authorization code was changed;
- no database, schema, or migration was modified or applied;
- no dependency was added or upgraded;
- no login UI was implemented;
- no Rescue Dashboard file was changed;
- nothing was deployed;
- no existing working-tree change was committed or discarded.

The only file created by this phase is this report.
