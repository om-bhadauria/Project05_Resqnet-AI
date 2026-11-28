# RESQNET-AI — PostGIS Hardening, Storage Isolation & Persistence Verification Report

**Milestone / Phase:** Phase 3 Controlled Integrations / Phase 5 Geospatial / M8 Release Engineering  
**Date:** November 2026  
**Auditor:** Principal DevOps Engineer & Database Infrastructure Lead  
**Monetary Budget:** ₹0 (Zero cost, no paid services, no subscriptions, no mandatory accounts)  
**Host Architecture:** Native Windows 64-bit (Zero Docker)  
**Primary Verdict:** **PASS (Fully Verified)**

---

## 1. Executive Summary

This audit and hardening phase successfully evaluated, secured, and verified the existing local **PostgreSQL 18.7 + PostGIS 3.7.0** installation on Windows without rebuilding the cluster, without impacting the primary PostgreSQL service on port 5432, and without consuming disk space on the constrained `C:\` volume.

### Key Achievements
1. **Drive `C:` Storage & PROJ Cache Isolation:**
   - Identified that PROJ 9.8.1 defaulted to `USER_WRITABLE_DIRECTORY=C:\Users\ombha\AppData\Local/proj`.
   - Strictly isolated PROJ user-writable cache to `E:\PostgreSQL18-PostGIS\proj_cache` and PROJ data lookup to `E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj` via startup environment variables.
   - Verified via `PostGIS_Full_Version()` that PROJ now runs completely anchored to drive `E:`.
2. **Authentication Hardening & Least-Privilege Role:**
   - Removed all unrestricted `trust` rules from `pg_hba.conf`. All local loopback connections (`127.0.0.1/32`, `::1/128`) now enforce **`scram-sha-256`**.
   - Created dedicated application role **`resqnet_app`** with `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, and `LOGIN`.
   - Transferred ownership of `resqnet_postgis_audit_test` and all 23 application tables to `resqnet_app`.
   - Validated that `resqnet_app` cannot create databases or modify cluster settings, yet successfully manages its own tables and GiST spatial indexes.
   - Tested and verified SCRAM-SHA-256 rejection on missing or incorrect passwords.
3. **Network & Cluster Hardening:**
   - Explicitly configured `listen_addresses = '127.0.0.1, ::1'` in `postgresql.conf` to guarantee no accidental remote exposure.
   - Tuned `max_connections = 30` to avoid Windows commitment exhaustion (`ERROR_COMMITMENT_LIMIT` / error code 1455) under constrained pagefile conditions.
4. **Controlled Service Persistence & Recovery:**
   - Verified that port 5433 cleanly stops and starts without data corruption.
   - Verified that Windows Service `postgresql-x64-18` on port 5432 remained running and 100% unaffected throughout the restart.
   - Created native management scripts: `start_postgis.ps1`, `stop_postgis.ps1`, and `status_postgis.ps1`.
   - Confirmed that Windows Service registration (`pg_ctl register`) requires Administrator UAC elevation, documented the exact command, and established clean background process persistence.
5. **Comprehensive Automated Verification:**
   - `python -m app.core.db_check --json` -> `status: "healthy"`, `spatial_backend: "postgis"`, `postgis_available: true`.
   - `pytest backend/tests/test_postgis_readiness.py` -> **10 passed of 10** (`10 passed in 0.22s`) with `resqnet_app`.
   - Offline SQLite fallback verified -> **9 passed, 1 skipped** in 0.06s.
   - FastAPI `/health` and `/health/ready` verified -> HTTP 200 OK (`checks: {database: "connected", storage: "available"}`).

---

## 2. Before & After Environment Comparison

| Attribute | Prior Audit State | Hardened State (Verified) |
| :--- | :--- | :--- |
| **Cluster Port** | 5433 | 5433 |
| **Listening Interfaces** | Unspecified default | `127.0.0.1, ::1` (Explicitly locked to loopback) |
| **Authentication Method** | Unrestricted `trust` | **`scram-sha-256`** (Cryptographically enforced) |
| **Application Role** | Superuser `postgres` | **`resqnet_app`** (`NOSUPERUSER`, `NOCREATEDB`, `LOGIN`) |
| **Database Ownership** | `postgres` | **`resqnet_app`** (Owns database & tables for DDL/GiST) |
| **PROJ Writable Dir** | `C:\Users\ombha\AppData\Local/proj` | **`E:\PostgreSQL18-PostGIS\proj_cache`** (Zero C: writes) |
| **PROJ Data Dir** | Relative lookup | **`E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj`** |
| **Max Connections** | 100 (High commit risk on low disk) | 30 (Safely bounded for developer workstation) |
| **Lifecycle Scripts** | Ad-hoc terminal commands | `start_postgis.ps1`, `stop_postgis.ps1`, `status_postgis.ps1` |
| **Port 5432 Service** | Running (`postgresql-x64-18`) | Running (`postgresql-x64-18`) — **100% Untouched** |
| **Unrelated DBs** | `opspilot_db`, `sentinelsoc` | `opspilot_db`, `sentinelsoc` — **100% Untouched** |

---

## 3. Storage & PROJ Cache Isolation Audit (Audit A)

### 3.1 Host Volume Free Space
- **`C:\`:** 120.00 GB Total, **0.22 GB (~230 MB) Free** (Critically constrained; protected from writes).
- **`D:\`:** 40.36 GB Total, **15.55 GB Free**.
- **`E:\`:** 37.00 GB Total, **26.34 GB Free** (Cluster root and isolated PROJ cache).
- **`F:\`:** 40.00 GB Total, **35.34 GB Free** (Satellite raw data repository `F:\RESQNET-DATA`).

### 3.2 PROJ Configuration Verification
When PostGIS executes coordinate reference system transformations, PROJ 9.8.1 checks for a user-writable directory. Under default Windows configurations, it attempts to use `%LOCALAPPDATA%\proj`.

By passing `PROJ_USER_WRITABLE_DIRECTORY` and `PROJ_DATA` into the PostgreSQL server process environment at launch:
1. PROJ writes any runtime transformation cache or grid data directly to `E:\PostgreSQL18-PostGIS\proj_cache`.
2. Existing directory `C:\Users\ombha\AppData\Local\proj` (0 bytes, empty) was left untouched.
3. No new files or caches were written to `C:`.

**Verified PostGIS Version String:**
```text
POSTGIS="3.7.0 3.7.0" [EXTENSION] PGSQL="180" GEOS="3.15.0-CAPI-1.21.0" 
PROJ="9.8.1 NETWORK_ENABLED=OFF URL_ENDPOINT=https://cdn.proj.org 
USER_WRITABLE_DIRECTORY=E:\PostgreSQL18-PostGIS\proj_cache 
DATABASE_PATH=E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj\proj.db" 
(compiled against PROJ 9.8.1) LIBXML="2.12.5" LIBJSON="0.16" LIBPROTOBUF="1.2.1" WAGYU="0.5.0 (Internal)"
```

---

## 4. Authentication & Access Security Audit (Audit B)

### 4.1 Configuration Hardening
- **`postgresql.conf`:**
  ```ini
  listen_addresses = '127.0.0.1, ::1'
  port = 5433
  max_connections = 30
  password_encryption = scram-sha-256
  ```
- **`pg_hba.conf`:**
  ```text
  # Local named pipe / socket connections:
  local   all             all                                     scram-sha-256
  # IPv4 local loopback connections:
  host    all             all             127.0.0.1/32            scram-sha-256
  # IPv6 local loopback connections:
  host    all             all             ::1/128                 scram-sha-256
  # Local replication:
  local   replication     all                                     scram-sha-256
  host    replication     all             127.0.0.1/32            scram-sha-256
  host    replication     all             ::1/128                 scram-sha-256
  ```

### 4.2 Least-Privilege Role (`resqnet_app`)
- **Role Attributes:** `LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOINHERIT: false`.
- **Database Ownership:** `resqnet_postgis_audit_test` owned by `resqnet_app`.
- **Table Ownership:** All 23 application tables owned by `resqnet_app`, enabling functional GiST index creation (`ix_disaster_events_spatial_gist`, `ix_incidents_spatial_gist`).
- **Superuser Isolation:** `resqnet_app` was tested and confirmed **REJECTED** when attempting `CREATE DATABASE` or accessing server-level administrative functions.

### 4.3 Authentication Denial Evidence
1. **Missing Password:**
   `psycopg.OperationalError: connection failed: fe_sendauth: no password supplied`
2. **Wrong Password:**
   `psycopg.OperationalError: connection failed: FATAL: password authentication failed for user "resqnet_app"`
3. **Valid Password:**
   Successfully authenticates with SCRAM-SHA-256 exchange.

---

## 5. Service Persistence & Controlled Recovery (Audit C)

### 5.1 Service Mode Determination
Executing `pg_ctl register` returned:
```text
pg_ctl: could not open service manager
```
**Finding:** The active Windows user account operates without elevated Administrator privileges. Windows Service registration requires an elevated Administrator PowerShell prompt (`Run as Administrator`).

### 5.2 Controlled Stop & Restart Execution
A controlled stop and start was executed against ONLY port 5433:
1. `pg_ctl -D "E:\PostgreSQL18-PostGIS\data" -m fast stop` completed cleanly.
2. Verified `pg_ctl status` returned `pg_ctl: no server running`.
3. Verified port 5432 Windows Service `postgresql-x64-18` remained `Running` throughout.
4. Launched via `start_postgis.ps1` with PROJ environment variables.
5. Automatic WAL recovery completed within 0.1s (`redo done at 0/1CAB780, checkpoint complete`).
6. All client connections reconnected successfully.

### 5.3 Elevation Procedure for Windows Service (Administrator Action)
When automated boot persistence as a Windows Service is desired, an Administrator can run:
```powershell
# In an Elevated Administrator PowerShell prompt:
& "E:\PostgreSQL18-PostGIS\bin\pg_ctl.exe" register `
    -N "postgresql-postgis-5433" `
    -D "E:\PostgreSQL18-PostGIS\data" `
    -o "-p 5433" `
    -w
```
For local developer workflows, `start_postgis.ps1` provides immediate, non-elevated background execution.

---

## 6. Database Integrity & Spatial Queries (Audit D)

Tested in `resqnet_postgis_audit_test` under `resqnet_app`:
1. **SRID 4326:** Verified present in `spatial_ref_sys` (`EPSG 4326 +proj=longlat +datum=WGS84 +no_defs`).
2. **Point Creation:** `ST_AsText(ST_SetSRID(ST_MakePoint(77.5946, 12.9716), 4326))` -> `POINT(77.5946 12.9716)`.
3. **WGS84 Distance:** Great-circle distance between test points -> `1098.56 meters`.
4. **Bounding Box Intersect:** `ST_Intersects` against bounding envelope -> `True`.
5. **Antimeridian Crossing:** Distance across 180° meridian between Fiji East and Fiji West -> `21352.83 meters` (~21.35 km).
6. **Functional GiST Index:** Created temporary table with `USING GIST (geom)`, verified index scan returns exact matches.
7. **Alembic Revision:** Revision `20261126_0009` verified intact.
8. **Table Count:** 24 tables verified present and intact.

---

## 7. Application Compatibility & Test Evidence (Audit E)

### 7.1 Database Health CLI (`db_check.py`)
```powershell
$env:RESQNET_DATABASE_URL = "postgresql+psycopg://resqnet_app:***@127.0.0.1:5433/resqnet_postgis_audit_test"
python -m app.core.db_check --json
```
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

### 7.2 Automated Pytest Suite Execution
1. **Live PostGIS Execution (Environment-Gated with `resqnet_app`):**
   ```powershell
   $env:RESQNET_POSTGIS_TEST_URL = "postgresql+psycopg://resqnet_app:***@127.0.0.1:5433/resqnet_postgis_audit_test"
   .venv312\Scripts\python -m pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `10 passed, 1 warning in 0.22s`
   - `test_sqlite_spatial_backend_detection` PASSED
   - `test_sqlite_bounding_box_standard` PASSED
   - `test_sqlite_bounding_box_antimeridian` PASSED
   - `test_postgis_bounding_box_sql_compilation` PASSED
   - `test_postgis_point_in_geometry_sql_compilation` PASSED
   - `test_postgis_distance_sql_compilation` PASSED
   - `test_postgis_ddl_statements` PASSED
   - `test_apply_postgis_ddl_sqlite_safe_fallback` PASSED
   - `test_db_check_reports_spatial_backend` PASSED
   - `test_live_postgis_integration` PASSED (Applied live PostGIS DDL and GiST indexes with `resqnet_app`)

2. **Clean SQLite Offline Fallback:**
   ```powershell
   Remove-Item Env:\RESQNET_POSTGIS_TEST_URL
   .venv312\Scripts\python -m pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `9 passed, 1 skipped in 0.06s`
   - Zero errors, zero regressions in offline SQLite portable mode.

### 7.3 FastAPI Health & Readiness Probes
```python
# GET /health
{"status_code": 200, "data": {"status": "ok", "service": "resqnet-ai-api", "mode": "local-persistent-demo", "storage": "SQLAlchemy database (SQLite offline or configured PostgreSQL)"}}

# GET /health/ready
{"status_code": 200, "data": {"status": "ready", "service": "resqnet-ai-api", "checks": {"database": "connected", "storage": "available"}}}
```

---

## 8. Files Created and Modified

1. **New Reports & Scripts:**
   - [docs/postgis_hardening_verification_report.md](file:///e:/project/RESQNET-AI/docs/postgis_hardening_verification_report.md) — Comprehensive hardening and verification report (this document).
   - `E:\PostgreSQL18-PostGIS\start_postgis.ps1` — Startup script with PROJ isolation.
   - `E:\PostgreSQL18-PostGIS\stop_postgis.ps1` — Controlled fast shutdown script.
   - `E:\PostgreSQL18-PostGIS\status_postgis.ps1` — Status check script.
2. **Updated Documentation:**
   - [docs/postgis_local_installation_report.md](file:///e:/project/RESQNET-AI/docs/postgis_local_installation_report.md) — Updated with PROJ isolation and SCRAM authentication.
   - [docs/roadmap.md](file:///e:/project/RESQNET-AI/docs/roadmap.md) — Updated Milestone 4 with PostGIS hardening entry.
   - [docs/m8_deployment_guide.md](file:///e:/project/RESQNET-AI/docs/m8_deployment_guide.md) — Updated Section 3.4 with hardened least-privilege runbook.
3. **Database Cluster Configuration:**
   - `E:\PostgreSQL18-PostGIS\data\postgresql.conf` — Added `listen_addresses`, `password_encryption`, and bounded `max_connections = 30`.
   - `E:\PostgreSQL18-PostGIS\data\pg_hba.conf` — Replaced `trust` with `scram-sha-256`.

---

## 9. Administrator Elevation & Next Actions

1. **Immediate State:** The isolated PostgreSQL 18.7 + PostGIS 3.7.0 environment is **fully operational, hardened, and verified** for all developer and automated test runs via `start_postgis.ps1`.
2. **Administrator Action (Optional):** If automatic system-boot startup as a Windows Service is desired, execute `pg_ctl register` from an elevated Administrator prompt (see Section 5.3).
3. **Primary Verdict:** **PASS (Fully Verified)**.
