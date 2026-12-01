# RESQNET-AI — Production Integration, Authentication & Deployment Repair Report

**Date:** 2026-12-02\
**Repository:** `E:\project\RESQNET-AI`\
**Base Synced Commit:** `bcc50d4415e830e576404de23ed5e6c0c4f657a4` (`main` == `origin/main` before local repair changes)\
**Scope:** Deep audit and local repository-side repair for Main Dashboard, Rescue Operations Dashboard, FastAPI Backend, and Supabase PostgreSQL integration. No commits/pushes, no production env changes, no user provisioning, and no Supabase mutations were performed.

---

## Status Classification Legend

- **VERIFIED** — Directly observed and confirmed by live probe, file read, or test output.
- **FIXED LOCALLY** — Repaired in the local repository and verified by build/unit/contract tests; not yet committed, pushed, or deployed.
- **REQUIRES MANUAL CONFIGURATION** — Depends on dashboard configuration or credentials outside local CLI/repository scope.
- **BLOCKED** — Cannot execute end-to-end until an upstream prerequisite is resolved.
- **NOT TESTED** — Not executed due to missing live endpoint or prohibited mutations.

---

## 1. Root Cause of Rescue Dashboard Login Failure

| Finding | Classification | Evidence |
| :--- | :---: | :--- |
| **Missing `VITE_API_BASE_URL` on Vercel (`resqnet-rescue-dashboard`)** | **REQUIRES MANUAL CONFIGURATION** | `vercel env ls` on `om-bhadauria-s-projects/resqnet-rescue-dashboard` shows only `VITE_DISABLE_DEMO_AUTOLOGIN=true`. `VITE_API_BASE_URL` is absent, so `apiBaseUrl` evaluates to `""` in production (`!import.meta.env.DEV`), causing `requestJson` to fail closed with `"This dashboard build is missing its production API endpoint."`. |
| **Post-submit-only missing-endpoint feedback & weak URL normalization** | **FIXED LOCALLY** | `apps/rescue-dashboard/src/api.ts` previously only trimmed a single `/` without whitespace trimming and only threw after form submit. Extracted pure `resolveRescueApiBaseUrl()` and `parseLoginData()` into `apps/rescue-dashboard/src/rescueState.ts`, passed `apiConfigured={Boolean(apiBaseUrl)}` into `LoginScreen.tsx`, and surfaced `MISSING_PRODUCTION_API_MESSAGE` upfront. |
| **Demo-style email/local wording & no proactive token expiry timer** | **FIXED LOCALLY** | `LoginScreen.tsx` rendered `"AUTHORIZED LOCAL ACCESS"`, `placeholder="name@organization.example"`, and `placeholder="Configured local password"`; `rescueState.ts` returned `"seeded"`/`"local API"` errors; `App.tsx` lacked a timer for `expires_in`. Updated production copy and added client expiry scheduling using `SESSION_EXPIRY_SKEW_MS`. |
| **No verified production operator account credential in Supabase** | **REQUIRES MANUAL CONFIGURATION** | Read-only Supabase check confirmed `users: 1`, `organizations: 1`, but passwords are never stored/readable in plaintext and creating/modifying production users requires explicit approval. |

---

## 2. Root Cause of Main Dashboard Routing & Deployment Issue

| Finding | Classification | Evidence |
| :--- | :---: | :--- |
| **Wrong Vercel alias used (`Login – Vercel` SSO wall vs public domain)** | **VERIFIED** | Probing `https://resqnet-main-web-om-bhadauria-s-projects.vercel.app` returned `HTTP 200` (`334,873` bytes) with `<title>Login – Vercel</title>` — Vercel Deployment Protection / SSO on the team-scoped alias. Probing the actual public production alias **`https://resqnet-main-web.vercel.app`** (and `#/events`, `#/operator`) returned `HTTP 200` (`1,370` bytes) serving `<title>RESQNET-AI · Disaster Intelligence</title>`. Same pattern holds for Rescue Dashboard: `https://resqnet-rescue-dashboard-om-bhadauria-s-projects.vercel.app` returns `Login – Vercel`, while **`https://resqnet-rescue-dashboard.vercel.app`** is public. |
| **Previous Vercel build failure resolved in `bcc50d4`** | **VERIFIED** | `vercel inspect resqnet-main-8lnprmtzp-om-bhadauria-s-projects.vercel.app` confirms deployment `dpl_A8nuxPVvw7X4dqfLU46jVvReW6Ut` (`bcc50d4`) is **`Ready`** (`27s` build) with Root Directory `apps/main-web`, `outputDirectory: dist`, and SPA fallback rewrite `/(.*) -> /index.html`. |
| **Missing `VITE_API_BASE_URL` on Vercel (`resqnet-main-web`)** | **REQUIRES MANUAL CONFIGURATION** | `vercel env ls` on `om-bhadauria-s-projects/resqnet-main-web` returned `No Environment Variables found`. `createConfiguredApiClient()` allows safe rendering into an offline configuration notice without crashing React. |
| **Dead `localhost:8000` tree-shaking prevention & synchronous render crash in `main-web`** | **FIXED LOCALLY** | Adjusted `resolveApiBaseUrl()` so `IS_PRODUCTION_BUILD` remains statically foldable (`0` `localhost:8000` occurrences in `dist/`), and added `allowUnconfigured` / `createConfiguredApiClient()` so missing `VITE_API_BASE_URL` renders an offline/configuration state instead of throwing synchronously during initial render in `AppDataContext`, `OperatorSessionContext`, `SatellitePage`, and `OperatorPage`. |

---

## 3. Backend Deployment, Startup & Health Evidence

| Check | Classification | Evidence |
| :--- | :---: | :--- |
| **`https://resqnet-api.onrender.com` does NOT serve this repository** | **VERIFIED / BLOCKED** | Probing `https://resqnet-api.onrender.com/health/live` and `/api/v1/health` returned `HTTP 404` (`x-render-origin-server: uvicorn`). Probing `/health` and `/openapi.json` revealed an unrelated/older `{"openapi":"3.1.0","info":{"title":"ResQNet API","version":"0.1.0"}}` service (whereas this repo's `backend/app/main.py` serves title `"RESQNET AI Local Demo API"`, `version="0.2.0"`, `/health/live`, `/health/ready`, `/api/v1/health`). Because `.onrender.com` subdomains are globally unique, Render assigned a different hostname to the user's Blueprint service; that actual URL could not be obtained locally. |
| **Linux startup crash bug when `RESQNET_STORAGE_ENABLED=false`** | **FIXED LOCALLY** | `StorageConfig.validate()` (`backend/app/storage/config.py:107`) enforced `self.root.is_absolute()` even when `enabled=False`. On Linux containers, default `F:\RESQNET-DATA` fails `PosixPath.is_absolute()`, crashing `create_app()` before `/health/live` binds (reproduced on Windows with `WindowsPath('/tmp/resqnet-storage')`). Scoped `is_absolute()` enforcement to `self.enabled`. |
| **Production backend contracts (health, CORS, auth, RBAC, demo block, cross-org isolation)** | **VERIFIED** | `test_production_integration_contract.py` verified `/health/live`, `/api/v1/health` (`mode="production"`), `POST /api/v1/auth/demo-session` returning `403`, CORS preflight allowing only the two public Vercel origins, `/api/v1/auth/login` contract (`200` / `401`), `/api/v1/incidents/review-queue` RBAC (`403` citizen, `200` rescue_operator, `401` invalid/missing token), and cross-organization isolation (`org_b` operator/verifier blocked with empty queue and `404` on `org_a` incident timeline/status/verification). |
| **Linux CI test portability (`test_production_hardening_m8.py`)** | **FIXED LOCALLY** | Configured `test_production_security_headers` with `storage_enabled=False` and `storage_root=str(tmp_path / "prod-storage")` so production test creation does not depend on Windows default `F:\RESQNET-DATA`, and added `test_storage_config_requires_absolute_root_only_when_enabled`. |
| **Supabase PostgreSQL connectivity & schema readiness** | **VERIFIED** | Read-only check confirmed `postgresql+psycopg` to `aws-1-ap-southeast-1.pooler.supabase.com:5432` with `sslmode=require`, `PostgreSQL 17.12`, all 23 expected tables at Alembic head `cdc98fdc5093`, extensions `pgcrypto` + `uuid-ossp` (Haversine spatial fallback active). |

---

## 4. Files Changed Locally and Reasons

1. [`backend/app/storage/config.py`](file:///E:/project/RESQNET-AI/backend/app/storage/config.py) — Scope `self.root.is_absolute()` validation to `self.enabled` so `RESQNET_STORAGE_ENABLED=false` boots safely across Windows and Linux containers regardless of default `RESQNET_STORAGE_ROOT`.
2. [`backend/tests/test_production_integration_contract.py`](file:///E:/project/RESQNET-AI/backend/tests/test_production_integration_contract.py) — Added backend production contract tests covering `/health/live`, `/api/v1/health`, `/auth/demo-session` block, CORS for both Vercel origins, `/auth/login`, RBAC, cross-organization isolation (`org_a` vs `org_b`), and disabled-storage startup.
3. [`backend/tests/test_production_hardening_m8.py`](file:///E:/project/RESQNET-AI/backend/tests/test_production_hardening_m8.py) — Made `test_production_security_headers` cross-platform portable (`storage_enabled=False` + `tmp_path`) and added `test_storage_config_requires_absolute_root_only_when_enabled`.
4. [`apps/rescue-dashboard/src/rescueState.ts`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/rescueState.ts) — Added `resolveRescueApiBaseUrl()`, `parseLoginData()`, `computeSessionExpiresAt()`, `isRescueSessionExpired()`, and production-appropriate `readError(..., { isProd })` messages.
5. [`apps/rescue-dashboard/src/api.ts`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/api.ts) — Switched to `resolveRescueApiBaseUrl()`, `parseLoginData()`, and `{ isProd: import.meta.env.PROD }` error formatting.
6. [`apps/rescue-dashboard/src/components/LoginScreen.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/LoginScreen.tsx) — Removed `"LOCAL"` / `"name@organization.example"` / `"Configured local password"` wording in production (`!showDemoAccounts`) and added `apiConfigured` submit guard.
7. [`apps/rescue-dashboard/src/App.tsx`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/App.tsx) — Surfaced `MISSING_PRODUCTION_API_MESSAGE` upfront when `!apiBaseUrl`, added proactive token expiration scheduling, and cleaned production `signOut()` text.
8. [`apps/rescue-dashboard/src/rescueState.test.mjs`](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/rescueState.test.mjs) — Added regression tests for production API resolution, login payload validation, expiry skew, and production error formatting.
9. [`apps/main-web/src/lib/api.ts`](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/api.ts) — Enabled testable `{ isProd: true }` resolution while keeping `IS_PRODUCTION_BUILD` dead-code elimination of localhost in production bundles, and added `allowUnconfigured` / `createConfiguredApiClient()` + `MISSING_API_CONFIG_MESSAGE` so missing production config rejects requests cleanly without crashing render.
10. [`apps/main-web/src/data/AppDataContext.tsx`](file:///E:/project/RESQNET-AI/apps/main-web/src/data/AppDataContext.tsx) — Constructed client with `createConfiguredApiClient()`, initialized/refreshed unconfigured builds cleanly into `offline` state with `MISSING_API_CONFIG_MESSAGE`.
11. [`apps/main-web/src/data/OperatorSessionContext.tsx`](file:///E:/project/RESQNET-AI/apps/main-web/src/data/OperatorSessionContext.tsx) — Constructed client with `createConfiguredApiClient()` so missing `VITE_API_BASE_URL` never crashes React initialization.
12. [`apps/main-web/src/pages/SatellitePage.tsx`](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/SatellitePage.tsx) — Switched to `createConfiguredApiClient()` to prevent synchronous render crash when `VITE_API_BASE_URL` is absent.
13. [`apps/main-web/src/pages/OperatorPage.tsx`](file:///E:/project/RESQNET-AI/apps/main-web/src/pages/OperatorPage.tsx) — Rendered `<ConnectionPanel>` when `!data.client.isConfigured` so missing production API configuration is explicitly surfaced on `/operator`.
14. [`apps/main-web/src/api.test.mjs`](file:///E:/project/RESQNET-AI/apps/main-web/src/api.test.mjs) — Added unit regression assertions for production missing-`VITE_API_BASE_URL` fail-closed behavior and `createConfiguredApiClient()` request rejection.
15. [`apps/main-web/src/operatorSession.test.mjs`](file:///E:/project/RESQNET-AI/apps/main-web/src/operatorSession.test.mjs) — Added render regression test verifying `OperatorSessionProvider`, `AppDataProvider`, and `OperatorPage` render safely with missing production `VITE_API_BASE_URL` and never fall back to `localhost`.

---

## 5. Tests & Builds Executed After Final Edits

| Suite / Command | Outcome | Exact Count / Evidence | Classification |
| :--- | :---: | :--- | :---: |
| `apps/main-web`: `npm test` | **PASS** | `314` passed, `0` failed | **VERIFIED** |
| `apps/main-web`: `npm run build` (`tsc --noEmit && vite build`) | **PASS** | Clean build (`7.21s`); `0` occurrences of `localhost:8000` / `127.0.0.1:8000` in `dist/` | **VERIFIED** |
| `apps/rescue-dashboard`: `npm test` | **PASS** | `59` passed, `0` failed | **VERIFIED** |
| `apps/rescue-dashboard`: `npm run build` (`tsc --noEmit && vite build`) | **PASS** | Clean build (`2.79s`); `0` occurrences of `localhost:8000` / `127.0.0.1:8000` in `dist/` | **VERIFIED** |
| `backend`: `pytest tests/test_production_integration_contract.py tests/test_production_hardening_m8.py tests/test_db_readiness_m8.py tests/test_phase3_storage.py tests/test_storage_env_and_lock.py tests/test_operational_foundation.py -v` | **PASS** | `77` passed, `0` failed (`39.44s`, 1 httpx deprecation warning) | **VERIFIED** |
| Live production end-to-end smoke tests (login, CORS, dashboard API calls) | **NOT RUN** | Blocked pending Render backend URL & Vercel `VITE_API_BASE_URL` | **NOT TESTED** |

---

## 6. Environment Variable Checklist (Manual Dashboard Configuration)

### Remaining Manual Render Settings (`resqnet-api` Web Service)
*Note: Never put secrets in `VITE_` variables or commit them.*

| Variable | Scope | Value / Source | Classification |
| :--- | :--- | :--- | :---: |
| `RESQNET_ENV` | Server-only | `production` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_SEED_DEMO_DATA` | Server-only | `false` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_DEMO_AUTO_LOGIN` | Server-only | `false` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_STORAGE_ENABLED` | Server-only | `false` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_STORAGE_ROOT` | Server-only | `/tmp/resqnet-storage` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_WEATHER_PROVIDER` | Server-only | `open_meteo` (from `render.yaml`) | **VERIFIED IN BLUEPRINT** |
| `RESQNET_TOKEN_SECRET` | Server-only Secret | Auto-generated (`generateValue: true`) | **REQUIRES MANUAL VERIFICATION** |
| `RESQNET_DATABASE_URL` | Server-only Secret | Your Supabase Session Pooler URI (`postgresql+psycopg://postgres.<ref>:<PASSWORD>@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require`) | **REQUIRES MANUAL CONFIGURATION** |
| `RESQNET_CORS_ORIGINS` | Server-only Config | `https://resqnet-main-web.vercel.app,https://resqnet-rescue-dashboard.vercel.app` *(exact origins, no trailing slash, no wildcard)* | **REQUIRES MANUAL CONFIGURATION** |

### Remaining Manual Vercel Settings

| Project | Variable | Value | Classification |
| :--- | :--- | :--- | :---: |
| `resqnet-main-web` | `VITE_API_BASE_URL` | `https://<actual-render-service-host>.onrender.com/api/v1` *(public API URL only)* | **REQUIRES MANUAL CONFIGURATION** |
| `resqnet-rescue-dashboard` | `VITE_API_BASE_URL` | `https://<actual-render-service-host>.onrender.com/api/v1` *(public API URL only)* | **REQUIRES MANUAL CONFIGURATION** |
| `resqnet-rescue-dashboard` | `VITE_DISABLE_DEMO_AUTOLOGIN` | `true` *(already present in Production/Preview/Development)* | **VERIFIED** |

---

## 7. Required Production Account Provisioning Steps

With `RESQNET_SEED_DEMO_DATA=false` in production, demo accounts are not seeded. `backend/app/auth/provision_cli.py` provides the approved, fail-closed operator provisioning CLI (prompts via `getpass` or stdin; enforces `>= 12`-character passwords and non-demo organizations; supports `verifier` and `rescue_operator` roles):

```powershell
# Run locally with RESQNET_ENV=production and backend/.env pointing to Supabase,
# OR inside Render Shell where production env vars are already loaded:
cd backend
$env:RESQNET_ENV = "production"
python -m app.auth.provision_cli --email <operator@your-agency.org> --organization "<Agency Name>" --role rescue_operator
python -m app.auth.provision_cli --email <verifier@your-agency.org> --organization "<Agency Name>" --role verifier
```

*(Note: Citizen self-registration `/auth/register` is not implemented in `backend/app/api/routes/auth.py`; public main-web views work anonymously without login, while live citizen report creation requires an account in `users` with role `citizen`.)*

---

## 8. Security Review

- **No secrets exposed:** Zero database passwords, tokens, `.env` contents, or `VERCEL_OIDC_TOKEN` values exist in git or build outputs.
- **No localhost in production bundles:** Verified `0` matches for `localhost:8000` and `127.0.0.1:8000` in both `apps/main-web/dist/` and `apps/rescue-dashboard/dist/`.
- **Production demo safeguards intact:** `RESQNET_ENV=production` rejects `RESQNET_SEED_DEMO_DATA=true`, `/api/v1/auth/demo-session` returns `403`, `apps/rescue-dashboard` enforces `DISABLE_AUTO_LOGIN = import.meta.env.PROD || ...`, and `LoginScreen` validates non-empty credentials while server RBAC (`verifier` / `rescue_operator`) and organization scoping remain authoritative.
- **In-memory token handling:** Both dashboards retain bearer tokens solely in React state (`sessionExpiresAt` / `OPERATOR_EXPIRY_SKEW_MS = 5000`); no `localStorage`, `sessionStorage`, or cookies are written.

---

## 9. Exact Deployment Sequence

1. **Independent Review & Approved Git Push:** Review the local changes (`git diff`), approve staging/committing/pushing them to `origin/main` (keeping all untracked diagnostic files un-staged).
2. **Verify Render Backend Service (`resqnet-api`):**
   - Open Render Dashboard for the synced Blueprint service, obtain its **actual `.onrender.com` URL**, confirm `RESQNET_DATABASE_URL` (Supabase Session Pooler URI) and `RESQNET_CORS_ORIGINS=https://resqnet-main-web.vercel.app,https://resqnet-rescue-dashboard.vercel.app` are saved, and trigger deploy of the updated `main` commit.
   - Verify live probes: `GET https://<actual-render-host>/health/live` -> `200`, `GET https://<actual-render-host>/health/ready` -> `200` (`database: connected`), `GET https://<actual-render-host>/api/v1/health` -> `200` (`mode: production`).
3. **Configure & Redeploy Vercel Frontends:**
   - Set `VITE_API_BASE_URL=https://<actual-render-host>/api/v1` in Production environment on both `resqnet-main-web` and `resqnet-rescue-dashboard`.
   - Trigger production rebuilds so Vite embeds `VITE_API_BASE_URL` into the static bundles.
   - Always open the public aliases: **`https://resqnet-main-web.vercel.app`** and **`https://resqnet-rescue-dashboard.vercel.app`** (not the SSO-protected `*-om-bhadauria-s-projects.vercel.app` aliases).
4. **Provision Approved Operator/Verifier Account(s):** Run `python -m app.auth.provision_cli` only with explicit operator approval.
5. **Run Live End-to-End Smoke Tests:** Verify main dashboard public feeds/map load without CORS or console errors, rescue dashboard signs in with a provisioned account, `/incidents/review-queue` loads, and `POST /api/v1/auth/demo-session` returns `403`.

---

## 10. Unresolved Blockers Summary

- **P0 (`BLOCKED`):** Actual Render Web Service URL (`resqnet-api.onrender.com` belongs to an unrelated `ResQNet API v0.1.0` deployment; actual Blueprint URL must be read from Render Dashboard).
- **P0 (`REQUIRES MANUAL CONFIGURATION`):** Setting `RESQNET_DATABASE_URL` and `RESQNET_CORS_ORIGINS` on Render and `VITE_API_BASE_URL` on both Vercel projects, plus approved Git commit/push of the local fixes.
- **P1 (`REQUIRES MANUAL CONFIGURATION`):** Approved provisioning of production operator/verifier account(s) (and decision on migrating/seeding operational data in Supabase, where operational tables currently have `0` rows).
