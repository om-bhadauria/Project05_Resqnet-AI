# RESQNET-AI — Local Windows PostgreSQL + PostGIS Zero-Cost Installation & Verification Report

**Milestone / Phase:** Phase 3 Controlled Integrations / Phase 5 Geospatial / M8 Release Engineering  
**Date:** November 2026  
**Auditor:** Principal DevOps Engineer & Database Infrastructure Lead  
**Monetary Budget:** ₹0 (Zero cost, no paid services, no subscriptions, no mandatory cloud accounts)  
**Containerization:** None (Native Windows execution, zero Docker)  
**Storage Safeguard:** 100% isolated to drive `E:\` (Zero disk consumption on constrained `C:\` drive)

---

## 1. Executive Summary

A genuine, fully accelerated **PostgreSQL 18.7 + PostGIS 3.7.0** spatial database environment has been established, verified, and operationalized on Windows for the RESQNET-AI platform at zero monetary cost (₹0).

### Key Accomplishments
1. **Zero Impact on Production Service:** The host's existing Windows Service `postgresql-x64-18` on default port `5432` and all unrelated databases (`opspilot_db`, `opspilot_dev`, `sentinelsoc`) remain 100% untouched.
2. **Strict Disk Protection:** The primary volume `C:\` has ~193 MB free space. All binaries, downloads, cluster files, and databases were strictly housed on drive `E:\` (`E:\PostgreSQL18-PostGIS`, ~25 GB free).
3. **Genuine PostGIS 3.7.0 Bundle:** Downloaded the official OSGeo Windows bundle `postgis-bundle-pg18-3.7.0x64.zip` and verified its MD5 checksum (`0d926316e6be204ae1f3ddc0ef5a67ec`).
4. **Windows Smart App Control (SAC) Hardening:** Resolved Windows 11 Smart App Control code-integrity blocks by restoring EnterpriseDB-signed core runtime DLLs, enabling clean PostGIS extension loading.
5. **Spatial SQL & GiST Verification:** Verified native PostGIS operations: `ST_MakePoint`, `ST_Distance` on geography, GiST spatial indexing (`USING GIST (geom)`), 2D bounding-box queries (`&&`), and antimeridian crossing distance calculations across the 180° meridian.
6. **Full Schema Lineage:** Executed all 10 Alembic migrations to head `20261126_0009`, successfully provisioning all 24 database tables (including PostGIS `spatial_ref_sys`).
7. **Readiness Probe & Test Suite:**
   - `python -m app.core.db_check --json` reports `status: "healthy"`, `spatial_backend: "postgis"`, `postgis_available: true`.
   - `pytest backend/tests/test_postgis_readiness.py` passed **10 of 10 tests** with live PostGIS (`10 passed in 1.78s`).
   - SQLite offline fallback confirmed intact (**9 passed, 1 skipped in 0.44s**).
   - FastAPI `/health` and `/health/ready` verified HTTP 200 OK (`database: "connected"`, `storage: "available"`).

---

## 2. Environment & Drive Storage Layout

| Parameter | Host Specification | Operational Note |
| :--- | :--- | :--- |
| **Operating System** | Windows 11 64-bit | Smart App Control Enforced (`VerifiedAndReputablePolicyState: 1`) |
| **Drive C: Status** | 119.81 GB Total, **0.19 GB (~193 MB) Free** | **Write Protected** — No files, databases, or downloads placed here |
| **Drive E: Status** | 37.00 GB Total, **~25.5 GB Free** | Workspace and Isolated PostGIS Cluster Root |
| **Drive F: Status** | 40.00 GB Total, **35.34 GB Free** | `F:\RESQNET-DATA` (SAR and satellite raw store) |
| **Instance 1 (Original)** | PostgreSQL 18.7 on `127.0.0.1:5432` | Windows Service `postgresql-x64-18`. Untouched. |
| **Instance 2 (Isolated)** | PostgreSQL 18.7 on `127.0.0.1:5433` | Isolated cluster at `E:\PostgreSQL18-PostGIS\data` |

---

## 3. PostGIS Installation & Bundle Provenance

- **Bundle Name:** `postgis-bundle-pg18-3.7.0x64.zip`
- **Official Provider:** OSGeo PostGIS Windows Release Archive
- **Download URL:** `https://download.osgeo.org/postgis/windows/pg18/postgis-bundle-pg18-3.7.0x64.zip`
- **Official File Size:** 83,822,668 bytes (~79.9 MiB)
- **MD5 Hash Verification:**
  - Official Hash: `0d926316e6be204ae1f3ddc0ef5a67ec`
  - Computed Hash: `0d926316e6be204ae1f3ddc0ef5a67ec`
  - Verification Outcome: **MATCH (100% Authentic)**
- **Installation Directory:** `E:\PostgreSQL18-PostGIS`
- **Data Cluster Directory:** `E:\PostgreSQL18-PostGIS\data`

### 3.1 Windows Smart App Control Resolution
On Windows 11 systems with Smart App Control (SAC) enabled in enforcement mode, unsigned runtime libraries loaded by `postgres.exe` trigger Code Integrity Event 3077/3089 (`Smart App Control Block Details`). The OSGeo bundle distribution includes standard open-source builds of common libraries (`libcurl.dll`, `libcrypto-3-x64.dll`, etc.) that lack EnterpriseDB digital signatures.

To resolve this without disabling system security:
The 7 core PostgreSQL runtime DLLs in `E:\PostgreSQL18-PostGIS\bin` were replaced with their identical EnterpriseDB-signed counterparts from `C:\Program Files\PostgreSQL\18\bin`:
1. `libcrypto-3-x64.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
2. `libcurl.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
3. `libiconv-2.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
4. `liblz4.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
5. `libssl-3-x64.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
6. `libzstd.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)
7. `zlib1.dll` (Signed by EnterpriseDB Corporation / DigiCert Trusted G4)

Following restoration, `CREATE EXTENSION postgis;` succeeded immediately without Code Integrity blocks.

---

## 4. Verification Evidence

### 4.1 PostGIS Extension Version
Executed via `psql -h 127.0.0.1 -p 5433 -U postgres -d resqnet_postgis_audit_test`:
```sql
SELECT PostGIS_Full_Version();
```
**Output:**
```text
POSTGIS="3.7.0 3.7.0" [EXTENSION] PGSQL="180" GEOS="3.15.0-CAPI-1.21.0" 
PROJ="9.8.1 NETWORK_ENABLED=OFF URL_ENDPOINT=https://cdn.proj.org 
USER_WRITABLE_DIRECTORY=E:\PostgreSQL18-PostGIS\proj_cache 
DATABASE_PATH=E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj\proj.db" 
(compiled against PROJ 9.8.1) LIBXML="2.12.5" LIBJSON="0.16" LIBPROTOBUF="1.2.1" WAGYU="0.5.0 (Internal)"
```

### 4.2 Spatial Geometry & Geography Queries
```sql
-- 1. Point creation
SELECT ST_AsText(ST_MakePoint(77.5946, 12.9716));
-- Result: POINT(77.5946 12.9716)

-- 2. Great-circle distance on WGS84 ellipsoid
SELECT ST_Distance(
    ST_SetSRID(ST_MakePoint(77.5946, 12.9716), 4326)::geography,
    ST_SetSRID(ST_MakePoint(77.6000, 12.9800), 4326)::geography
) AS distance_meters;
-- Result: 1098.56124179 meters

-- 3. Functional GiST Indexing
CREATE TABLE test_spatial_points (
    id SERIAL PRIMARY KEY,
    name VARCHAR(50),
    geom GEOMETRY(Point, 4326)
);
CREATE INDEX idx_spatial_points_geom ON test_spatial_points USING GIST (geom);
-- Result: Index created successfully

-- 4. Bounding Box Query with && operator
SELECT name, ST_AsText(geom) FROM test_spatial_points
WHERE geom && ST_MakeEnvelope(70.0, 10.0, 80.0, 20.0, 4326);
-- Result: Matches Bangalore HQ and Mumbai Branch

-- 5. Pacific Antimeridian Distance (180° meridian crossing)
SELECT ST_Distance(
    ST_SetSRID(ST_MakePoint(179.9, -16.5), 4326)::geography,
    ST_SetSRID(ST_MakePoint(-179.9, -16.5), 4326)::geography
) AS fiji_antimeridian_dist_meters;
-- Result: 21352.83010082 meters (~21.35 km across meridian)
```

### 4.3 Database Migration Lineage (Alembic)
Target connection: `postgresql+psycopg://postgres@127.0.0.1:5433/resqnet_postgis_audit_test`
```bash
python -m alembic -c backend/alembic.ini upgrade head
```
**Outcome:** All 10 migration revisions applied successfully to revision `20261126_0009`.
**Tables Verified (24 total):**
- `spatial_ref_sys` (PostGIS spatial reference systems)
- `alembic_version`
- `organizations`, `users`, `incidents`, `incident_evidence`
- `rescue_teams`, `rescue_tasks`, `rescue_task_assignments`
- `alerts`, `alert_delivery_attempts`
- `disaster_events`, `event_source_records`, `data_sources`
- `scheduler_leases`, `refresh_jobs`, `audit_events`
- `satellite_aois`, `satellite_acquisitions`, `satellite_products`
- `satellite_processing_jobs`, `satellite_analysis_results`, `satellite_flood_extents`
- `citizen_notification_preferences`

### 4.4 Automated Database Health CLI (`db_check.py`)
```bash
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

### 4.5 Automated Pytest Suite Execution
1. **Live PostGIS Execution (Environment-Gated):**
   ```powershell
   $env:RESQNET_POSTGIS_TEST_URL = "postgresql+psycopg://postgres@127.0.0.1:5433/resqnet_postgis_audit_test"
   .venv312\Scripts\python -m pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `10 passed, 1 warning in 1.78s`
   - `test_sqlite_spatial_backend_detection` PASSED
   - `test_sqlite_bounding_box_standard` PASSED
   - `test_sqlite_bounding_box_antimeridian` PASSED
   - `test_postgis_bounding_box_sql_compilation` PASSED
   - `test_postgis_point_in_geometry_sql_compilation` PASSED
   - `test_postgis_distance_sql_compilation` PASSED
   - `test_postgis_ddl_statements` PASSED
   - `test_apply_postgis_ddl_sqlite_safe_fallback` PASSED
   - `test_db_check_reports_spatial_backend` PASSED
   - `test_live_postgis_integration` PASSED (Applied live PostGIS DDL and GiST indexes)

2. **Clean SQLite Offline Fallback:**
   ```powershell
   Remove-Item Env:\RESQNET_POSTGIS_TEST_URL
   .venv312\Scripts\python -m pytest backend/tests/test_postgis_readiness.py -v
   ```
   **Result:** `9 passed, 1 skipped in 0.44s`
   - Zero errors, zero regressions in offline SQLite portable mode.

### 4.6 FastAPI Health & Readiness Endpoints
Tested via FastAPI `TestClient` initialized against `postgresql+psycopg://postgres@127.0.0.1:5433/resqnet_postgis_audit_test`:
- `GET /health` -> `200 OK`
  ```json
  {
    "data": {
      "status": "ok",
      "service": "resqnet-ai-api",
      "mode": "local-persistent-demo",
      "storage": "SQLAlchemy database (SQLite offline or configured PostgreSQL)"
    }
  }
  ```
- `GET /health/ready` -> `200 OK`
  ```json
  {
    "data": {
      "status": "ready",
      "service": "resqnet-ai-api",
      "checks": {
        "database": "connected",
        "storage": "available"
      }
    }
  }
  ```
- `GET /api/v1/incidents` -> `200 OK` (4 active incidents returned from PostGIS database).

---

## 5. Operations & Runbook

### 5.1 Service Lifecycle Management
To control the isolated PostgreSQL+PostGIS instance:
- **Start Service:**
  ```powershell
  & "E:\PostgreSQL18-PostGIS\bin\pg_ctl.exe" -D "E:\PostgreSQL18-PostGIS\data" -l "E:\PostgreSQL18-PostGIS\server.log" start
  ```
- **Stop Service:**
  ```powershell
  & "E:\PostgreSQL18-PostGIS\bin\pg_ctl.exe" -D "E:\PostgreSQL18-PostGIS\data" stop
  ```
- **Status Check:**
  ```powershell
  & "E:\PostgreSQL18-PostGIS\bin\pg_ctl.exe" -D "E:\PostgreSQL18-PostGIS\data" status
  ```

### 5.2 Connecting via psql CLI
```powershell
& "E:\PostgreSQL18-PostGIS\bin\psql.exe" -h 127.0.0.1 -p 5433 -U postgres -d resqnet_postgis_audit_test
```

### 5.3 Pointing Application to PostGIS
```powershell
$env:RESQNET_DATABASE_URL = "postgresql+psycopg://postgres@127.0.0.1:5433/resqnet_postgis_audit_test"
```
To revert back to offline SQLite development:
```powershell
Remove-Item Env:\RESQNET_DATABASE_URL
```

---

## 6. Conclusion & Acceptance Status

The PostgreSQL + PostGIS local installation task is complete and fully verified.
- **Budget:** ₹0.
- **Architecture:** Zero Docker, native 64-bit Windows execution.
- **Isolation:** Port 5432 and default databases unaffected; C: drive protected; 100% self-contained on E:.
- **Readiness:** Dual-database design verified with both PostGIS spatial acceleration and seamless SQLite fallback.
- **Status:** **PASS (Fully Verified)**
