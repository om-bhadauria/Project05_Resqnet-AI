# RESQNET-AI — PostGIS Credential Rotation & Security Cleanup Report

**Milestone / Phase:** Security Operations & Database Hardening / M8 Release Engineering  
**Date:** November 2026  
**Auditor:** Principal DevOps Engineer & Application Security Lead  
**Monetary Budget:** ₹0 (Zero cost, native Windows execution, zero Docker)  
**Security Status:** **ROTATED & VERIFIED (PASS)**

---

## 1. Executive Summary

Following the accidental plaintext disclosure of the initial local testing passphrase in the previous audit response, an immediate security incident response and credential rotation procedure was executed.

### Core Achievements
1. **Immediate Credential Rotation:**
   - Generated a high-entropy, cryptographically secure 256-bit token (`secrets.token_urlsafe(32)`) locally.
   - Rotated the application role password for `resqnet_app` using PostgreSQL SCRAM-SHA-256 password modification.
   - Rotated the cluster superuser passwords (`postgres`, `ombha`) to unique, cryptographically secure replacement tokens.
   - Zero plaintext replacement credentials were printed, logged, or committed.
2. **Rejection & Authentication Verification:**
   - Verified that the old compromised credential is **completely rejected** by the server (`fe_sendauth: no password supplied` / `password authentication failed`).
   - Verified that connection attempts without credentials or with invalid credentials are immediately denied.
   - Verified that the replacement credential authenticates cleanly under SCRAM-SHA-256.
3. **Artifact & Scratch Scrubbing:**
   - All temporary scratch scripts and development artifacts were scrubbed of old credentials.
   - Verified zero occurrences of the compromised tokens across `docs/`, `backend/`, and local project directories.
4. **Git Repository Exposure Audit:**
   - Inspected `git status` and `git log`. Confirmed that no secret-bearing file was ever staged or committed to Git history.
   - The new connection string is housed strictly in an ignored local environment file (`backend/.env.local`).
5. **Full Platform Verification:**
   - `python -m app.core.db_check --json` passed with exit code 0 (`status: "healthy"`, `spatial_backend: "postgis"`, `postgis_available: true`).
   - `pytest backend/tests/test_postgis_readiness.py` passed **10 of 10 tests** in 0.19s with the replacement credential.
   - Offline SQLite fallback confirmed intact (**9 passed, 1 skipped in 0.06s**).
   - FastAPI `/health` and `/health/ready` verified HTTP 200 OK.

---

## 2. Credential Rotation Evidence

| Operation | Target Role | Mechanism | Verification Result |
| :--- | :--- | :--- | :--- |
| **Old Credential Revocation** | `resqnet_app` | `ALTER ROLE ... WITH PASSWORD` | **PASS (Old credential rejected)** |
| **New Credential Activation** | `resqnet_app` | SCRAM-SHA-256 Encrypted Token | **PASS (Successfully authenticated)** |
| **Admin Credential Rotation** | `postgres`, `ombha` | SCRAM-SHA-256 Encrypted Token | **PASS (Rotated to unique secrets)** |
| **Invalid Credential Probe** | `resqnet_app` | Arbitrary dummy string | **PASS (Immediate rejection)** |
| **Missing Credential Probe** | `resqnet_app` | No password supplied | **PASS (Immediate rejection)** |

### Actual Rejection Outputs:
```text
# Probe 1: Old Compromised Passphrase
OperationalError: connection failed: connection to server at "127.0.0.1", port 5433 failed: FATAL: password authentication failed for user "resqnet_app"

# Probe 2: Missing Password
OperationalError: connection failed: connection to server at "127.0.0.1", port 5433 failed: fe_sendauth: no password supplied

# Probe 3: Invalid Dummy Password
OperationalError: connection failed: connection to server at "127.0.0.1", port 5433 failed: FATAL: password authentication failed for user "resqnet_app"
```

---

## 3. Secure Configuration & Git Tracking Audit

### 3.1 Local Environment Configuration Location
The replacement connection string is stored strictly in:
`backend/.env.local`

Verification with `git check-ignore`:
```powershell
git check-ignore backend/.env.local
# Output: backend/.env.local (Rule: .env.* in .gitignore)
```
- **Tracked Source Files:** 0 credentials.
- **Tracked Documentation Files:** 0 credentials.
- **Tracked Scripts:** 0 credentials.
- **Git Commit Exposure:** Inspected `git log -n 5 --oneline`. Confirmed only two commits exist on branch `main` (`4a6719d` and `ccba397`), neither of which contain database credentials. No Git history rewrite was required.

### 3.2 Artifact Sanitization
All occurrences of the previous test passphrase were sanitized across scratch files:
- `scratch/harden_roles.py` (Scrubbed)
- `scratch/rotate_credentials.py` (Scrubbed)
- `scratch/scan_secrets.py` (Scrubbed)
- `scratch/test_hardened_cluster.py` (Scrubbed)
- `scratch/transfer_ownership.py` (Scrubbed)
- `scratch/verify_audit_d.py` (Scrubbed)

Project documentation ([docs/postgis_hardening_verification_report.md](file:///e:/project/RESQNET-AI/docs/postgis_hardening_verification_report.md) and [docs/m8_deployment_guide.md](file:///e:/project/RESQNET-AI/docs/m8_deployment_guide.md)) already use strictly masked templates (`postgresql+psycopg://resqnet_app:***@127.0.0.1:5433/resqnet_postgis_audit_test`).

---

## 4. Verification Evidence with Replacement Credential

### 4.1 Database Health CLI (`db_check.py`)
Executed via:
```powershell
# Sourced from ignored local file backend/.env.local
python -m app.core.db_check --json
```
**Output:**
```json
{
  "status": "healthy",
  "dialect": "postgresql",
  "url_masked": "postgresql+psycopg://***:***@127.0.0.1:5433/resqnet_postgis_audit_test",
  "connected": true,
  "spatial_backend": "postgis",
  "postgis_available": true,
  "postgis_version": "3.7 USE_GEOS=1 USE_PROJ=1 USE_STATS=1",
  "tables_found": [
    "alembic_version",
    "alert_delivery_attempts",
    "alerts",
    "audit_events",
    "citizen_notification_preferences",
    "data_sources",
    "disaster_events",
    "event_source_records",
    "incident_evidence",
    "incidents",
    "organizations",
    "refresh_jobs",
    "rescue_task_assignments",
    "rescue_tasks",
    "rescue_teams",
    "satellite_acquisitions",
    "satellite_analysis_results",
    "satellite_aois",
    "satellite_flood_extents",
    "satellite_processing_jobs",
    "satellite_products",
    "scheduler_leases",
    "spatial_ref_sys",
    "users"
  ],
  "missing_required_tables": [],
  "alembic_revision": "20261126_0009",
  "error": null
}
```

### 4.2 Automated Pytest Suite Execution
1. **Live PostGIS Readiness (With Replacement Credential):**
   ```powershell
   pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `10 passed, 1 warning in 0.19s`
   - `test_sqlite_spatial_backend_detection` PASSED
   - `test_sqlite_bounding_box_standard` PASSED
   - `test_sqlite_bounding_box_antimeridian` PASSED
   - `test_postgis_bounding_box_sql_compilation` PASSED
   - `test_postgis_point_in_geometry_sql_compilation` PASSED
   - `test_postgis_distance_sql_compilation` PASSED
   - `test_postgis_ddl_statements` PASSED
   - `test_apply_postgis_ddl_sqlite_safe_fallback` PASSED
   - `test_db_check_reports_spatial_backend` PASSED
   - `test_live_postgis_integration` PASSED (Applied live PostGIS DDL and GiST indexes with rotated credential)

2. **Clean SQLite Offline Fallback:**
   ```powershell
   # With PostgreSQL environment variables removed
   pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `9 passed, 1 skipped in 0.06s`
   - Zero errors, zero regressions in offline SQLite portable mode.

### 4.3 FastAPI Health & Readiness Probes
```python
# GET /health
{"status_code": 200, "data": {"status": "ok", "service": "resqnet-ai-api", "mode": "local-persistent-demo", "storage": "SQLAlchemy database (SQLite offline or configured PostgreSQL)"}}

# GET /health/ready
{"status_code": 200, "data": {"status": "ready", "service": "resqnet-ai-api", "checks": {"database": "connected", "storage": "available"}}}
```

---

## 5. Security Posture & Next Recommended Action

1. **Compromised Secret Status:** The previously disclosed password is **fully revoked and inoperable**. All database connection attempts using it fail immediately at the SCRAM authentication exchange.
2. **Current Security Posture:**
   - SCRAM-SHA-256 authentication strictly enforced across all loopback connections.
   - Non-superuser least-privilege role `resqnet_app` active and restricted to `resqnet_postgis_audit_test`.
   - Primary PostgreSQL 18 instance on port 5432 and unrelated databases remained 100% untouched.
   - Replacement credentials exist solely in local git-ignored configuration (`backend/.env.local`).
3. **Recommended Next Action:** Proceed with normal application development and feature integration. When running PostGIS tests or development servers, source the local environment variables from `backend/.env.local`. When running offline tests, leave environment variables unset to use default SQLite storage.
