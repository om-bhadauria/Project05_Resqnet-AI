# RESQNET-AI — Zero-Budget Cloud Deployment Architecture

**Target Budget:** ₹0 ($0.00/month)  
**Infrastructure Strategy:** Pure Zero-Cost Multi-Cloud Separation  
**No Docker Required:** Native buildpacks and static edge hosting  
**Audience:** DevOps Engineers, Full-Stack Developers, Release Managers  

---

## 1. High-Level Architecture Overview

RESQNET-AI implements a decoupled architecture that allows every component to be hosted using third-party provider free tiers without requiring paid subscriptions, billing activation, or credit cards, subject to current provider quotas and terms.

> [!NOTE]
> **Free-Tier Operational Boundaries & Disclaimers**
> This deployment architecture specifies the target zero-budget configuration using current provider free tiers (Cloudflare Pages, Render Web Service, Supabase PostgreSQL). Free tiers are subject to provider policy changes, rate limits, ephemeral storage, and inactivity dormancy (e.g., Render 15-minute spin-down, Supabase pause after dormancy). Free tiers **do not provide always-on availability, persistent local disk, or formal uptime guarantees**. Live cloud deployment has not yet taken place in this audit phase; this document defines the verified architecture and deployment runbook.

```mermaid
flowchart TD
    subgraph Clients["Clients & Edge Tier (₹0)"]
        CitizenApp["📱 Citizen Mobile App (Flutter APK)<br/>Distributed via GitHub Releases"]
        PublicBrowser["💻 Main Web Dashboard (Public)<br/>Cloudflare Pages (*.pages.dev)"]
        OperatorBrowser["🛡️ Rescue Dashboard (Agencies)<br/>Cloudflare Pages (*.pages.dev)"]
    end

    subgraph BackendTier["FastAPI Backend Tier (₹0)"]
        API["⚡ FastAPI ASGI Application<br/>Python 3.12 on Render Web Service<br/>(Uvicorn, In-memory Sliding Rate Limits)"]
    end

    subgraph DataTier["Data & Intelligence Tier (₹0)"]
        ManagedDB[("🐘 Managed PostgreSQL<br/>Supabase / Neon Free Tier (500 MB)<br/>Alembic Migrations + Haversine/PostGIS")]
        PublicAPIs["🌐 Free External Disaster Intelligence<br/>• Open-Meteo Weather (Keyless)<br/>• USGS Earthquake Feed (Keyless)<br/>• GDACS RSS Feed (Keyless)<br/>• NASA EONET Events (Keyless)"]
        LocalSAR["🛰️ Localized / Dedicated SAR Node<br/>Sentinel-1 SAR / Sentinel-2 Optical<br/>Raster Ingestion & Change Detection<br/>(Persistent Local Drive E: / F:)"]
    end

    CitizenApp -->|"HTTPS REST /api/v1"| API
    PublicBrowser -->|"HTTPS REST /api/v1"| API
    OperatorBrowser -->|"HTTPS REST /api/v1"| API

    API -->|"psycopg3 (SSL Require)"| ManagedDB
    API -->|"Outbound HTTPS (Keyless)"| PublicAPIs
    LocalSAR -.->|"Precomputed GeoJSON Extents"| API
```

---

## 2. Component-by-Component Deployment Specification

### 2.1 Static Web Frontends (`apps/main-web` & `apps/rescue-dashboard`)

Both web applications are client-side Single Page Applications (SPAs) built with React 19, TypeScript, and Vite.

* **Recommended Platform:** **Cloudflare Pages** (Alternative: Vercel or Netlify free tiers).
* **Cost:** ₹0 ($0.00/mo) with unlimited bandwidth and edge CDN caching.
* **Routing Strategy:** Standard SPA client-side routing. Both apps include a `_redirects` file in their root / public folder:
  ```text
  /*    /index.html   200
  ```
* **Build Settings Matrix:**

| Configuration Field | Main Web Dashboard | Rescue Operations Dashboard |
| :--- | :--- | :--- |
| **Framework Preset** | Vite | Vite |
| **Root Directory** | `apps/main-web` | `apps/rescue-dashboard` |
| **Build Command** | `npm run build` | `npm run build` |
| **Output Directory** | `dist` | `dist` |
| **Environment Variable** | `VITE_API_BASE_URL=https://<your-render-api>.onrender.com/api/v1` | `VITE_API_BASE_URL=https://<your-render-api>.onrender.com/api/v1` |

> [!NOTE]
> Environment variables starting with `VITE_` are baked into the static JavaScript bundle at build time. Whenever the backend URL changes, trigger a new build on Cloudflare Pages.

---

### 2.2 Backend API Service (`backend`)

The backend is an asynchronous FastAPI service running on Python 3.12 with Uvicorn.

* **Recommended Platform:** **Render Web Service** (Free Tier) or **Koyeb** (Free Tier).
* **Cost:** ₹0 ($0.00/mo).
* **Why Not Cloudflare Pages?** Cloudflare Pages is strictly a static file hosting platform and cannot run Python ASGI servers or FastAPI applications.
* **Service Settings:**
  - **Environment:** Python 3
  - **Root Directory:** `backend`
  - **Build Command:** `pip install -r requirements.txt`
  - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
  - **Health Check Path:** `/health/live` (lightweight process probe)
* **Free Tier Characteristics & Operational Reality:**
  - **Cold Starts:** Free instances spin down after 15 minutes of inactivity. When a new request arrives, boot-up takes ~45 to 60 seconds.
  - **Memory Limit:** 512 MB RAM. Core FastAPI endpoints, authentication, and pure-Python spatial calculations operate comfortably under 120 MB RAM.
  - **Ephemeral Disk:** Any file written to the container's local disk is lost when the instance restarts or spins down.

---

### 2.3 Managed Database (`backend/app/core/database.py`)

* **Recommended Platform:** **Supabase** (Free Tier) or **Neon Serverless Postgres**.
* **Cost:** ₹0 ($0.00/mo).
* **Specifications:**
  - Storage: 500 MB (sufficient for tens of thousands of incidents, audit logs, and telemetry records).
  - Protocol: PostgreSQL with SSL (`sslmode=require`).
  - Connection Driver: `postgresql+psycopg://user:password@host:port/dbname?sslmode=require`.
* **Database Migration & Initialization:**
  At deployment, apply Alembic migrations against the remote database:
  ```bash
  cd backend
  $env:DATABASE_URL="postgresql+psycopg://postgres:[PASSWORD]@[HOST]:5432/postgres?sslmode=require"
  alembic upgrade head
  python -m app.core.db_check
  ```
* **Spatial Compatibility:**
  - If PostGIS is activated on Supabase (`CREATE EXTENSION IF NOT EXISTS postgis;`), spatial queries utilize native geometry functions.
  - If PostGIS is not enabled, RESQNET-AI's built-in spherical trigonometry engine (`backend/app/core/geo.py` and `spatial.py`) automatically falls back to pure-Python Haversine bounding-box filtering, preventing any deployment blocker.

---

### 2.4 Citizen Photo Evidence & Large Data Storage

1. **Photo Evidence Uploads (`storage_root/evidence`):**
   - In single-server / local development, photos are stored in local filesystem storage.
   - For a production zero-budget cloud setup where the backend container has an ephemeral disk:
     - **Option A (Zero-Cost Object Storage):** Cloudflare R2 offers 10 GB free storage with **₹0 egress fees**, or Supabase Storage offers 1 GB free storage.
     - **Option B (Documented Ephemeral Mode):** For demonstration deployments, photo evidence is accepted and validated in memory/ephemeral storage, with metadata permanently persisted in PostgreSQL.
2. **Heavy Satellite Imagery (Sentinel-1 SAR & Sentinel-2 Optical):**
   - High-resolution satellite raster processing (1.5 GB per scene) requires GDAL and high-memory machines.
   - Satellite raster processing remains on the dedicated local station (`F:\RESQNET-DATA`). The cloud API serves pre-generated GeoJSON flood contours and risk overlays, preventing OOM crashes on free-tier containers.

---

### 2.5 Citizen Mobile Application (`apps/citizen-mobile`)

* **Distribution Strategy:** Direct APK Release via GitHub Releases (Avoids Google Play $25 developer registration fee).
* **Building the Production Live APK:**
  ```bash
  cd apps/citizen-mobile
  flutter build apk --release --dart-define=RESQNET_API_BASE_URL=https://<your-render-api>.onrender.com/api/v1
  ```
  Output: `apps/citizen-mobile/build/app/outputs/flutter-apk/app-release.apk`
* **Network Security Policy:**
  - Release APKs enforce strict HTTPS (`android:usesCleartextTraffic` is omitted).
  - Debug APKs include `android:usesCleartextTraffic="true"` to facilitate local developer testing over HTTP.

---

## 3. Step-by-Step Zero-Cost Cloud Deployment Runbook

### Step 1: Set Up Managed PostgreSQL on Supabase (5 Minutes)
1. Sign in to [supabase.com](https://supabase.com) (free account).
2. Create a new project (e.g., `resqnet-prod`). Select region closest to users.
3. Save the database password securely.
4. Under **Project Settings > Database**, copy the **URI Connection string** (format: `postgresql://postgres.[ref]:[pass]@[host]:5432/postgres`).
5. Change prefix to `postgresql+psycopg://` and ensure `?sslmode=require` is present.
6. Run Alembic migration from your local workstation:
   ```powershell
   $env:RESQNET_DATABASE_URL="postgresql+psycopg://postgres.[ref]:[pass]@[host]:5432/postgres?sslmode=require"
   cd backend
   alembic upgrade head
   python -m app.core.db_check
   ```

---

### Step 2: Deploy FastAPI Backend on Render (5 Minutes)
1. Sign in to [render.com](https://render.com) using your GitHub account.
2. Click **New + > Web Service**.
3. Select the `resqnet-ai` repository.
4. Fill in service settings:
   - **Name:** `resqnet-api`
   - **Region:** Same as database region
   - **Root Directory:** `backend`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - **Instance Type:** `Free (512 MB)`
5. Add Environment Variables:
   ```env
   RESQNET_ENV=production
   RESQNET_DATABASE_URL=postgresql+psycopg://postgres.[ref]:[pass]@[host]:5432/postgres?sslmode=require
   RESQNET_TOKEN_SECRET=[GENERATE_RANDOM_48_CHAR_SECRET]
   RESQNET_CORS_ORIGINS=https://resqnet-web.pages.dev,https://resqnet-ops.pages.dev
   RESQNET_WEATHER_PROVIDER=open_meteo
   RESQNET_SEED_DEMO_DATA=false
   ```
6. Click **Create Web Service**. Wait for build to complete (~3 minutes).
7. Verify health:
   ```bash
   curl https://resqnet-api.onrender.com/health/live
   # Expected: {"status":"ok","service":"resqnet-ai-api"}
   ```

---

### Step 3: Deploy Main Web & Rescue Dashboard on Cloudflare Pages (5 Minutes)
1. Sign in to [dash.cloudflare.com](https://dash.cloudflare.com) > **Workers & Pages**.
2. Click **Create Application > Pages > Connect to Git**.
3. **Deploy Main Web Dashboard:**
   - **Project Name:** `resqnet-web`
   - **Root directory:** `apps/main-web`
   - **Framework preset:** `Vite`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Environment Variable:** `VITE_API_BASE_URL=https://resqnet-api.onrender.com/api/v1`
   - Click **Save and Deploy**.
4. **Deploy Rescue Operations Dashboard:**
   - **Project Name:** `resqnet-ops`
   - **Root directory:** `apps/rescue-dashboard`
   - **Framework preset:** `Vite`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Environment Variable:** `VITE_API_BASE_URL=https://resqnet-api.onrender.com/api/v1`
   - Click **Save and Deploy**.

---

### Step 4: Build and Release Citizen Mobile APK (5 Minutes)
1. From the repository root on your workstation:
   ```powershell
   $env:TMP = 'E:\temp'
   $env:TEMP = 'E:\temp'
   $env:GRADLE_USER_HOME = 'E:\.gradle'
   cd apps/citizen-mobile
   flutter build apk --release --dart-define=RESQNET_API_BASE_URL=https://resqnet-api.onrender.com/api/v1
   ```
2. Compute SHA-256 checksum:
   ```powershell
   Get-FileHash -Algorithm SHA256 build/app/outputs/flutter-apk/app-release.apk
   ```
3. Upload `app-release.apk` directly to GitHub Releases.

---

## 4. Complete Environment Variables Matrix

| Variable Name | Component | Default / Production Recommendation | Security Sensitivity |
| :--- | :--- | :--- | :--- |
| `RESQNET_ENV` | Backend | `production` (enforces strict validation) | Public |
| `RESQNET_DATABASE_URL` | Backend | `postgresql+psycopg://...` (Supabase URI) | **High (Secret)** |
| `RESQNET_TOKEN_SECRET` | Backend | 48-character random string | **Critical (Secret)** |
| `RESQNET_TOKEN_TTL_MINUTES` | Backend | `60` | Low |
| `RESQNET_CORS_ORIGINS` | Backend | Explicit frontend domains (no wildcards) | Public |
| `RESQNET_SEED_DEMO_DATA` | Backend | `false` (enforced in production) | Low |
| `RESQNET_WEATHER_PROVIDER` | Backend | `open_meteo` (keyless, ₹0) | Public |
| `RESQNET_SATELLITE_PROVIDER` | Backend | `disabled` or pre-processed vector feed | Public |
| `VITE_API_BASE_URL` | Frontends | `https://resqnet-api.onrender.com/api/v1` | Public |
| `RESQNET_API_BASE_URL` | Citizen App | `https://resqnet-api.onrender.com/api/v1` | Public |

---

## 5. Cold Start & Failure Handling Strategy

1. **Initial Page Load:**
   - Both web dashboards load immediately from Cloudflare's edge cache (< 100 ms).
   - If the backend is dormant, API calls display a non-blocking connection banner: *"Connecting to disaster intelligence network..."* with a subtle spinner.
   - Built-in HTTP retry policies automatically retry transient network failures (up to 3 bounded attempts with exponential backoff).
2. **Citizen Mobile Offline Reporting:**
   - If a citizen submits a disaster report while the backend is spinning up or offline, the report is saved securely in the local SQLite/Hive draft queue (`lib/services/offline_report_store.dart`).
   - A persistent sync service automatically flushes queued reports as soon as the API responds.
3. **Database Health Monitoring:**
   - Orchestrators poll `/health/live` for process health and `/health/ready` for end-to-end database connectivity.
