# RESQNET-AI — GitHub Release Checklist & Verification Guide

**Release Phase:** Phase 1: Deployment Readiness and GitHub Release Audit  
**Target Milestone:** v0.1.0 / Milestone 8 Integrated Release Candidate  
**Repository:** `https://github.com/om-bhadauria/resqnet-ai.git`  
**Target Branch:** `main`  

---

## 1. Pre-Commit & Pre-Push Verification Checklist

Run through this checklist before staging, committing, or pushing code to GitHub.

- [x] **Repository Hygiene & `.gitignore` Validation:**
  - Verify `release/` and `*.apk` are ignored (blocks >100 MB GitHub file push failure).
  - Verify Java heap dumps `*.hprof` and `.venv*/` are ignored.
  - Verify `.env`, `.env.*`, and `.env.local` files are ignored (only `.env.example` tracked).
- [x] **Secret & Credential Scrubbing:**
  - Automated regex scan confirms zero AWS, GCP, GitHub, or database credentials.
  - All `.env.example` files use safe mock placeholders.
  - Production mode strictly rejects default/empty `RESQNET_TOKEN_SECRET`.
- [x] **Automated Test Baseline (593 Test Cases Passing):**
  - `apps/main-web`: 312 unit/component test cases passing (`npm test`).
  - `apps/rescue-dashboard`: 55 unit/component test cases passing (`npm test`).
  - `apps/citizen-mobile`: 191 widget/unit test cases passing (`flutter test`).
  - `backend` core: 34 test cases passing, 1 skipped (offline PostGIS) (`pytest`).
  - `tests` integrated: 1 release candidate test passing (`pytest`).
  - Total: **593 passed test cases**, 0 failed, 1 skipped.
- [x] **Static Type & Lint Integrity:**
  - `flutter analyze` returns: `No issues found!`.
  - `apps/main-web`: `tsc --noEmit` returns exit code 0.
  - `apps/rescue-dashboard`: `tsc --noEmit` returns exit code 0.
- [x] **Environment Constraint Compliance:**
  - Budget: ₹0 verified (no paid cloud or proprietary requirements).
  - Drive `C:\` quarantined: zero cache/temp/download writes performed.
  - Docker: Not required.

---

## 2. GitHub Actions CI Matrix Validation

The repository includes `.github/workflows/ci.yml` providing automated verification on every push and pull request:

```yaml
name: CI Platform Matrix
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:
```

### Automated Matrix Jobs
1. **`backend-tests` (Python 3.12):**
   - Installs system GIS dependencies (`gdal-bin`, `libgeos-dev`, `proj-bin`).
   - Verifies Alembic migration lineage (`alembic upgrade head`).
   - Executes backend unit & integration tests (`pytest backend/tests`).
2. **`main-web-tests` (Node.js 20):**
   - Typechecks React 19 source (`tsc --noEmit`).
   - Executes 312 Node test suite assertions.
   - Verifies production Vite bundle compilation (`npm run build`).
3. **`rescue-dashboard-tests` (Node.js 20):**
   - Typechecks Rescue Dashboard TypeScript source.
   - Executes 55 Node test suite assertions.
   - Verifies production Vite bundle compilation (`npm run build`).
4. **`citizen-mobile-tests` (Flutter 3.x / Dart):**
   - Runs `flutter analyze`.
   - Executes 191 widget and unit test assertions.

---

## 3. Release Asset Preparation (Android Mobile APK)

For zero-budget distribution, mobile releases are distributed directly via GitHub Releases.

### Step 1: Build Signed/Release APK
```powershell
$env:TMP = 'E:\temp'
$env:TEMP = 'E:\temp'
$env:GRADLE_USER_HOME = 'E:\.gradle'

cd apps/citizen-mobile
flutter build apk --release --dart-define=RESQNET_API_BASE_URL=https://<api-domain>/api/v1
```

### Step 2: Generate Cryptographic SHA-256 Checksums
```powershell
$ApkPath = "build/app/outputs/flutter-apk/app-release.apk"
$Hash = (Get-FileHash -Path $ApkPath -Algorithm SHA256).Hash
Set-Content -Path "release/android/SHA256SUMS.txt" -Value "$Hash  app-release.apk"
```

### Step 3: Verify APK File Integrity
Ensure the generated APK is intact and ready for user installation:
- Verify file size is reasonable (~15 MB - 35 MB compressed).
- Verify checksum matches `SHA256SUMS.txt`.

---

## 4. GitHub Release Creation Procedure

### Step 1: Create Git Tag
```bash
git tag -a v0.1.0 -m "Release v0.1.0: Production-Ready Baseline & Zero-Cost Cloud Deployment"
git push origin v0.1.0
```

### Step 2: Draft GitHub Release Body
Navigate to `https://github.com/om-bhadauria/resqnet-ai/releases/new`:
- **Tag:** `v0.1.0`
- **Release Title:** `RESQNET-AI v0.1.0 — Disaster Intelligence & Multi-Agency Coordination Platform`
- **Description Template:**

```markdown
## RESQNET-AI v0.1.0 — Initial Production Release

RESQNET-AI is an open-source, resilient, multi-agency disaster intelligence, rescue coordination, and citizen reporting platform engineered for zero-budget cloud operation.

### ✨ What's Included
- **FastAPI ASGI Backend**: Modular service aggregating live Open-Meteo weather, USGS seismic events, GDACS alerts, and NASA EONET feeds, with automated risk scoring and two-person GeoAlert authorizations.
- **Main Web Public Dashboard**: Public situational awareness map, interactive 3D disaster globe, regional hazard clustering, and open data transparency.
- **Rescue Operations Dashboard**: Agency-scoped mission triage, field unit coordination, official event review, and multi-tenant isolation.
- **Citizen Mobile App (Android)**: Offline-first citizen hazard reporting, user-initiated SMS intents, interactive 3D globe, and local emergency alerts.

### 📦 Release Assets
- `app-release.apk`: Production Android APK for direct installation.
- `SHA256SUMS.txt`: Cryptographic SHA-256 checksums for release verification.

### 🔒 Verification & Quality Baseline
- **Automated Tests**: 593 test cases passing (0 failed, 1 offline skipped) across backend, web apps, and Flutter mobile.
- **Static Analysis**: 0 Dart analysis issues; 0 TypeScript errors.
- **Cost**: Target ₹0 budget architecture based on Cloudflare Pages, Render, and Supabase free-tier offerings (subject to provider terms and quotas).
```

### Step 3: Attach Assets & Publish
1. Drag and drop `app-release.apk` and `SHA256SUMS.txt`.
2. Check **Set as the latest release**.
3. Click **Publish release**.

---

## 5. Post-Release Smoke Verification Checklist

After deploying the cloud services and publishing the GitHub release, execute this end-to-end smoke test:

- [ ] **Backend Health Probe:**
  ```bash
  curl -s https://<api-domain>/health/live
  # Response: {"status":"ok","service":"resqnet-ai-api"}
  ```
- [ ] **Database Readiness Check:**
  ```bash
  curl -s https://<api-domain>/health/ready
  # Response: {"data":{"status":"ready","database":"connected",...}}
  ```
- [ ] **Main Web Dashboard Load:**
  - Open `https://resqnet-web.pages.dev` in a desktop browser.
  - Verify map loads, official events populate from API, and 3D globe initializes.
- [ ] **Rescue Dashboard Access:**
  - Open `https://resqnet-ops.pages.dev` in an operator browser.
  - Verify login prompt, event triage table, and alert drafting panel.
- [ ] **Mobile APK Installation:**
  - Download `app-release.apk` onto an Android test device.
  - Install APK and open Citizen app.
  - Verify Home screen loads public disaster events and offline report draft saves locally.
