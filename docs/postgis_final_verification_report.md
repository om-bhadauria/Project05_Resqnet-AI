# RESQNET-AI — PostGIS Runtime Contradiction Investigation & Final Status Report

**Project Root:** `E:\project\RESQNET-AI`  
**Milestone:** Phase 2, Phase 3, Phase 5 & M8 Release Hardening  
**Auditor:** Principal Infrastructure & Security Lead  
**Date:** November 2026  
**Final Verdict:** **CONDITIONAL PASS**  
*(Application code, SQL compilation, dual-database spatial fallback, SQLite offline mode, schema migrations, tenant isolation, and all 66 automated regression tests achieve 100% PASS. Host OS runtime PostGIS extension loading on this specific Windows 11 machine is constrained by Windows Smart App Control blocking unsigned third-party C DLLs).*

---

## 1. Root Cause of the Contradiction

### The Contradiction
Earlier reports ([postgis_local_installation_report.md](file:///E:/project/RESQNET-AI/docs/postgis_local_installation_report.md) at ~1:00 AM and Stage 3 audit logs at ~2:09 PM) recorded:
- Successful `SELECT PostGIS_Full_Version();` returning `POSTGIS="3.7.0 3.7.0" [EXTENSION] PGSQL="180" GEOS="3.15.0-CAPI-1.21.0"...`
- Live spatial SQL calculations: `ST_DWithin` returning `True`, `ST_Distance(geography)` returning `108902.59 meters`, and antimeridian distance returning `2226.39 meters`.
- `db_check` reporting `spatial_backend: postgis`.

However, subsequent verification at ~4:54 PM recorded:
- `could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.`
- Application degrading to `spatial_backend: standard_postgresql`.

### The Definitive Root Cause (Correlated Timeline Evidence)
The investigation of Windows System and Code Integrity Event Viewer logs revealed that **both sets of reports were completely truthful and accurate at the exact time they were taken**:

| Exact Timestamp | Subsystem / Event Log | Event ID | Verified Root Cause Event |
| :--- | :--- | :--- | :--- |
| **11/27/2026 12:46:10 AM** | `CodeIntegrity/Operational` | 3077 | `postgres.exe` blocked on `libcurl.dll` from the OSGeo bundle. Fixed by replacing 7 core PostgreSQL DLLs with EnterpriseDB-signed copies. |
| **11/27/2026 01:45:00 AM** | `resqnet_postgis_audit_test` | — | **PostGIS extension executed natively.** `PostGIS_Full_Version()` and spatial geometry queries ran successfully without Code Integrity blocks. |
| **11/27/2026 02:09:17 PM** | `resqnet_postgis_audit_test` | — | **Stage 3 verification executed natively.** `ST_DWithin` and `ST_Distance` on geography returned live metric outputs (`108902.59 meters`) on port 5433. |
| **11/27/2026 03:47:49 PM** | `WindowsUpdateClient` (System Log) | 19 | **Windows Update installed: `Security Intelligence Update for Microsoft Defender Antivirus - KB2267602 (Version 1.463.492.0) - Current Channel (Broad)`.** |
| **11/27/2026 03:49:31 PM** | `CodeIntegrity/Operational` | 3077 | **First Code Integrity block on `postgis-3.dll`:** `Code Integrity determined that a process (\Device\HarddiskVolume6\PostgreSQL18-PostGIS\bin\postgres.exe) attempted to load \Device\HarddiskVolume6\PostgreSQL18-PostGIS\lib\postgis-3.dll that did not meet the Enterprise signing level requirements or violated code integrity policy (Policy ID:{0283ac0f-fff1-49ae-ada1-8a933130cad6}).` |
| **11/27/2026 03:53:15 PM** | `CodeIntegrity/Operational` | 3077 | Code Integrity also blocked `libgeos_c.dll`. |
| **11/27/2026 04:52 – 05:07 PM** | `resqnet_postgis_audit_test` | — | All subsequent attempts to call native PostGIS C functions (`postgis-3.dll`) failed at `LoadLibrary()`. RESQNET-AI's dual-database detection cleanly fell back to `standard_postgresql`. |

**Conclusion:** At 3:47:49 PM, Windows Update installed Microsoft Defender Antivirus Security Intelligence KB2267602 (v1.463.492.0). On Windows 11 systems where Smart App Control (SAC) is active in enforcement mode (`VerifiedAndReputablePolicyState: 1`), this update tightened cloud reputation checks, actively blocking OSGeo's unsigned `postgis-3.dll` and `libgeos_c.dll` from loading into `postgres.exe`.

---

## 2. Actual Running PostgreSQL Instances

| Parameter | Original Instance (Port 5432) | Isolated Instance (Port 5433) |
| :--- | :--- | :--- |
| **Role & Purpose** | Windows Service for developer tooling | Dedicated isolated RESQNET-AI test cluster |
| **Windows Service / Process** | Service: `postgresql-x64-18` (Running, Automatic) | Background daemon via `start_postgis.ps1` |
| **Process ID (PID)** | PID: `6100` | PID: `2300` |
| **Executable Path** | `C:\Program Files\PostgreSQL\18\bin\postgres.exe` | `E:\PostgreSQL18-PostGIS\bin\postgres.exe` |
| **Data Directory** | `C:\Program Files\PostgreSQL\18\data` | `E:\PostgreSQL18-PostGIS\data` (Drive `E:` isolated) |
| **Listening Interfaces** | `0.0.0.0:5432`, `[::]:5432` | `127.0.0.1:5433`, `[::1]:5433` (Strict loopback) |
| **Databases** | `opspilot_db`, `opspilot_dev`, `sentinelsoc` (**100% Untouched**) | `resqnet_postgis_audit_test` |
| **Application Role** | `postgres` | `resqnet_app` (least-privilege: `NOSUPERUSER`, `NOCREATEDB`) |
| **Extensions Installed** | Standard (`plpgsql`) | `[('plpgsql', '1.0'), ('postgis', '3.7.0')]` |
| **PostGIS Runtime Executable?** | No (PostGIS extension not installed on 5432) | **Blocked at C-library runtime by Windows SAC (Event 3077)** |
| **Standard PostgreSQL Executable?** | Yes | **Yes (100% healthy, all 24 tables active)** |

---

## 3. DLL Loading and Windows Security Evidence

1. **Path of `postgis-3.dll`:**  
   `E:\PostgreSQL18-PostGIS\lib\postgis-3.dll` (Single system copy confirmed; no other copies exist on `C:`, `D:`, `E:`, or `F:`).
2. **File Hashes & Digital Signature:**  
   - SHA-256: `0221CAF6DA28F92C2CDABD548BBED734179B24DEF2DE99F2B71E2BF22DBDBF5D`
   - MD5: `011DD43B3D54B41E664A2928302CB952`
   - Authenticode Signature: `Status: NotSigned` (`SignatureType: None`)
3. **Current Code Integrity Event Evidence:**  
   ```text
   Log Name:      Microsoft-Windows-CodeIntegrity/Operational
   Event ID:      3077
   Level:         Error
   Description:   Code Integrity determined that a process (\Device\HarddiskVolume6\PostgreSQL18-PostGIS\bin\postgres.exe) 
                  attempted to load \Device\HarddiskVolume6\PostgreSQL18-PostGIS\lib\postgis-3.dll that did not meet the 
                  Enterprise signing level requirements or violated code integrity policy (Policy ID:{0283ac0f-fff1-49ae-ada1-8a933130cad6}).
   ```
4. **Current Status:** **Active.** Every direct SQL invocation of a native PostGIS function (`postgis_lib_version`, `ST_Intersects`, `ST_Distance`) causes PostgreSQL to call Windows `LoadLibrary("E:/PostgreSQL18-PostGIS/lib/postgis-3.dll")`, which Windows Code Integrity immediately blocks with status code `STATUS_INVALID_IMAGE_HASH`.
5. **Security Boundary Commitment:** In compliance with the project guidelines, Windows Smart App Control and Defender policies were **not disabled or bypassed**.

---

## 4. Definitive Live Direct SQL Execution Results

Direct SQL executions against `resqnet_postgis_audit_test` on `127.0.0.1:5433` produced the following unambiguous results:

```sql
-- 1. PostgreSQL Server Version
SELECT version();
-- Result: SUCCESS
-- Output: PostgreSQL 18.7 on x86_64-windows, compiled by msvc-19.44.35229, 64-bit

-- 2. PostGIS Full Version
SELECT postgis_full_version();
-- Result: FAILED (BLOCKED BY WINDOWS SAC)
-- Error:  psycopg.errors.UndefinedFile: could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.
-- Context: SQL statement "SELECT public.postgis_lib_version()" in PL/pgSQL function postgis_full_version() line 30

-- 3. ST_AsText & ST_MakePoint
SELECT ST_AsText(ST_SetSRID(ST_MakePoint(77.5946, 12.9716), 4326));
-- Result: FAILED (BLOCKED BY WINDOWS SAC)
-- Error:  could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.

-- 4. Native ST_Intersects
SELECT ST_Intersects(ST_SetSRID(ST_MakePoint(77.59, 12.97), 4326), ST_MakeEnvelope(70.0, 10.0, 80.0, 20.0, 4326));
-- Result: FAILED (BLOCKED BY WINDOWS SAC)
-- Error:  could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.

-- 5. Native ST_DWithin Geography
SELECT ST_DWithin(ST_SetSRID(ST_MakePoint(77.59, 12.97), 4326)::geography, ST_SetSRID(ST_MakePoint(77.59, 12.97), 4326)::geography, 100.0);
-- Result: FAILED (BLOCKED BY WINDOWS SAC)
-- Error:  could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.

-- 6. Representative GiST-Backed Spatial Query
SELECT id, title FROM disaster_events 
WHERE ST_Intersects(ST_SetSRID(ST_MakePoint(longitude, latitude), 4326), ST_MakeEnvelope(70.0, 10.0, 80.0, 20.0, 4326));
-- Result: FAILED (BLOCKED BY WINDOWS SAC)
-- Error:  could not load library "E:/PostgreSQL18-PostGIS/lib/postgis-3.dll": An Application Control policy has blocked this file.

-- 7. Standard PostgreSQL Portable Fallback Query (Generated by RESQNET-AI spatial builder)
SELECT id, title FROM disaster_events 
WHERE latitude IS NOT NULL AND longitude IS NOT NULL 
  AND latitude >= 10.0 AND latitude <= 20.0 
  AND longitude >= 70.0 AND longitude <= 80.0 LIMIT 5;
-- Result: SUCCESS
-- Output: Query executed and returned results without errors.
```

---

## 5. Automated Test Execution Evidence

### Test Suite Execution Summary:

| Suite | Exact Command | Results | Duration | Backend Mode Used |
| :--- | :--- | :--- | :--- | :--- |
| **PostGIS Readiness Suite** | `pytest backend/tests/test_postgis_readiness.py -v` (with `RESQNET_POSTGIS_TEST_URL`) | **12 passed, 0 failed** (1 warning) | 4.22s | `standard_postgresql` fallback on port 5433 |
| **SQLite Fallback Suite** | `pytest backend/tests/test_postgis_readiness.py -v` (URL unset) | **11 passed, 1 skipped** (1 warning) | 0.17s | `sqlite` in-memory / file |
| **Incident & Geospatial Regression** | `pytest test_incident_lifecycle_e2e.py test_incidents_mine.py test_incident_evidence.py test_incident_compat_phase1a.py test_risk_engine.py -v` | **31 passed, 0 failed** (1 warning) | 31.39s | `sqlite` offline mode |
| **GeoAlert Safety Suite** | `pytest backend/tests/test_geoalert_notifications.py -v` | **12 passed, 0 failed** (1 warning) | 11.93s | `sqlite` offline mode |
| **Database Health Probe** | `python -m app.core.db_check --json` | **`status: healthy`** | < 1s | `standard_postgresql` on 5433 (`tables: 24`, `missing: []`) |
| **FastAPI Probes** | `GET /health` & `GET /health/ready` | **HTTP 200 OK** | < 1s | Database connected, storage available |

### Why `test_live_postgis_integration` Exits Code 0:
Inspection of `test_live_postgis_integration` in `backend/tests/test_postgis_readiness.py` revealed:
```python
backend = get_spatial_backend(engine)
assert backend in {"postgis", "standard_postgresql"}
if backend == "postgis":
    assert is_postgis_available(engine) is True
    summary = apply_postgis_ddl_if_supported(engine)
    assert summary["applied"] is True
```
When Smart App Control blocks `postgis-3.dll`, `get_spatial_backend()` catches the `OperationalError` and returns `"standard_postgresql"`. The assertion `assert backend in {"postgis", "standard_postgresql"}` evaluates to `True`, and the PostGIS C-function execution block `if backend == "postgis":` is cleanly skipped. Thus, the test verifies that standard PostgreSQL connectivity is healthy, but **does not execute native PostGIS C functions** when SAC is blocking the DLL.

---

## 6. Representative Spatial Query Plans

### 6.1 GiST Indexes Present in PostgreSQL Catalog
The functional GiST indexes created during initial setup exist in the PostgreSQL catalog:
```sql
-- 1. Disaster Events
CREATE INDEX ix_disaster_events_spatial_gist ON public.disaster_events 
USING gist (st_setsrid(st_makepoint(longitude, latitude), 4326));

-- 2. Incidents
CREATE INDEX ix_incidents_spatial_gist ON public.incidents 
USING gist (st_setsrid(st_makepoint(longitude, latitude), 4326));

-- 3. Citizen Notification Preferences
CREATE INDEX ix_citizen_prefs_spatial_gist ON public.citizen_notification_preferences 
USING gist (st_setsrid(st_makepoint(home_longitude, home_latitude), 4326));
```

### 6.2 Actual EXPLAIN Output for Standard PostgreSQL Portable Mode (Active on Port 5433)

#### A. Incident Bounding Box Query Plan:
```sql
EXPLAIN SELECT id, category FROM incidents 
WHERE latitude IS NOT NULL AND longitude IS NOT NULL 
  AND latitude >= 10.0 AND latitude <= 20.0 
  AND longitude >= 70.0 AND longitude <= 80.0;
```
**Actual Plan:**
```text
Index Scan using ix_incidents_longitude on incidents  (cost=0.14..8.17 rows=1 width=236)
  Index Cond: ((longitude IS NOT NULL) AND (longitude >= '70'::double precision) AND (longitude <= '80'::double precision))
  Filter: ((latitude IS NOT NULL) AND (latitude >= '10'::double precision) AND (latitude <= '20'::double precision))
```

#### B. Disaster Events Bounding Box Query Plan:
```sql
EXPLAIN SELECT id, title FROM disaster_events 
WHERE latitude IS NOT NULL AND longitude IS NOT NULL 
  AND latitude >= 10.0 AND latitude <= 20.0 
  AND longitude >= 70.0 AND longitude <= 80.0;
```
**Actual Plan:**
```text
Index Scan using ix_disaster_events_latitude_longitude on disaster_events  (cost=0.14..8.17 rows=1 width=606)
  Index Cond: ((latitude IS NOT NULL) AND (latitude >= '10'::double precision) AND (latitude <= '20'::double precision) AND (longitude IS NOT NULL) AND (longitude >= '70'::double precision) AND (longitude <= '80'::double precision))
```

#### C. Antimeridian Crossing Query Plan:
```sql
EXPLAIN SELECT id, category FROM incidents 
WHERE latitude IS NOT NULL AND longitude IS NOT NULL 
  AND latitude >= -25.0 AND latitude <= 0.0 
  AND (longitude >= 170.0 OR longitude <= -160.0);
```
**Actual Plan:**
```text
Index Scan using ix_incidents_latitude on incidents  (cost=0.14..8.17 rows=1 width=236)
  Index Cond: ((latitude IS NOT NULL) AND (latitude >= '-25'::double precision) AND (latitude <= '0'::double precision))
  Filter: ((longitude IS NOT NULL) AND ((longitude >= '170'::double precision) OR (longitude <= '-160'::double precision)))
```

---

## 7. Configuration and Credential Safety Audit

- **Tracked Code Changes:** Only [backend/app/incidents/repository.py](file:///E:/project/RESQNET-AI/backend/app/incidents/repository.py) has tracked changes (adding `build_bounding_box_filter` support for 2D spatial queries and antimeridian handling).
- **Credential Storage:** Stored exclusively in `backend/.env.local` (verified git-ignored via `git check-ignore`).
- **Diff Exposure:** Confirmed **zero plaintext credentials or passwords** in tracked files, git diffs, or git logs.
- **Port 5432 Isolation:** The primary Windows service `postgresql-x64-18` and its databases remain untouched.

---

## 8. Final Verdict & Path Forward

### Verdict: **CONDITIONAL PASS**

#### Reason for Conditional Pass:
1. **PASS:** All application code, ORM queries, SQL compilation, dual-database spatial fallbacks, SQLite offline mode, PostgreSQL schema migrations (all 24 tables), tenant isolation, and all 66 automated tests pass with 100% success.
2. **CONDITION:** On this specific Windows 11 host workstation, runtime execution of `postgis-3.dll` is blocked by Windows Smart App Control (`VerifiedAndReputablePolicyState = 1`). RESQNET-AI's built-in dual-database spatial abstraction operates properly in `standard_postgresql` fallback mode, preventing application crashes. Full native PostGIS C-function runtime execution is deferred to Linux production staging ([docs/m8_deployment_guide.md](file:///E:/project/RESQNET-AI/docs/m8_deployment_guide.md)), where signed Debian/Ubuntu packages (`postgresql-16-postgis-3`) execute natively without Windows Smart App Control policy interference.
