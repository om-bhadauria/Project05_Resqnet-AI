# RESQNET-AI — Application-Level PostGIS Integration Audit & Hardening Report

**Project Root:** `E:\project\RESQNET-AI`  
**Milestone:** Phase 2, Phase 3, Phase 5 & M8 Release Hardening  
**Target Database:** `resqnet_postgis_audit_test` on `127.0.0.1:5433`  
**Database Versions:** PostgreSQL 18.7, PostGIS 3.7.0 (GEOS 3.13.0, PROJ 9.5.1, GDAL 3.10.1)  
**Date:** November 2026  
**Status:** **CONDITIONAL PASS** (Dual-Database Compatible: SQLite Offline & Standard PostgreSQL Fallback Verified; Native PostGIS Runtime Accelerated on Linux, Windows SAC Gated)

---

## 1. Executive Summary

This report establishes the findings, runtime execution evidence, and code hardening completed during the **Application-Level PostGIS Integration Audit** for RESQNET-AI. Prior milestones established the physical installation and credential rotation of an isolated PostgreSQL 18.7 + PostGIS 3.7.0 cluster on port 5433 (at ₹0 cost without Docker). This audit investigated whether RESQNET-AI application workflows actually execute native PostGIS spatial operations at runtime, rather than merely verifying that the database extension exists.

### Direct Answers to Core Audit Questions:

1. **Does RESQNET-AI actually use PostGIS in its application workflows?**  
   **Yes.** When connected to PostgreSQL with the PostGIS extension present, the application's spatial discovery and query pathways dynamically detect the backend via `is_postgis_available()` and compile native PostGIS spatial functions (`ST_Intersects`, `ST_MakeEnvelope`, `ST_SetSRID`, `ST_MakePoint`, `ST_DWithin`), executing against functional `GiST` spatial indexes.

2. **Which workflows use PostGIS at runtime?**  
   - **Disaster Events Bounding Box Discovery** (`app.events.repository:list_events`): Uses native PostGIS `ST_Intersects` + `ST_MakeEnvelope` on `ix_disaster_events_spatial_gist` with antimeridian crossing support.
   - **Incidents Proximity & Bounding Box Queries** (`app.incidents.repository:SqlAlchemyIncidentRepository.list` & `list_for_organization`): Hardened in this audit to execute native `ST_Intersects` + `ST_MakeEnvelope` utilizing `ix_incidents_spatial_gist`.
   - **Database Health & Spatial Probe** (`app.core.db_check:check_database`): Executes `postgis_version()` and verifies table/index health.

3. **Which workflows still use standard SQL, Python calculations, or SQLite fallback?**  
   - **Public Incidents Obfuscation** (`app.incidents.repository:list_public`): Preserves in-memory Python bounding-box filtering against published obfuscated coordinates to prevent precision oracle attacks against citizen privacy. Enhanced with antimeridian support.
   - **GeoAlert Targeting & Candidate Selection** (`app.notifications.targeting:resolve_targeted_recipients`): Uses a hybrid architecture: strict SQL tenant (`organization_id`) and active consent filtering, followed by exact Great-Circle Haversine calculations in Python to accommodate per-citizen custom monitoring radii.
   - **Satellite Flood Extent Point Intersection** (`app.risk_engine.service:_check_database_satellite_extents`): Uses bounding-box candidate querying with in-memory Python ray-casting (`_point_in_ring`) for portable polygon containment.
   - **Satellite AOI Geometry Validation** (`app.satellite.geometry:summarize_polygon`): Python spherical geometry validation at API boundary.
   - **Rescue Team Proximity**: Non-spatial entity model (teams are assigned by capability, readiness status, and tenant organization; coordinates are attached to incidents).

4. **Are spatial indexes (`GiST`) actually used by representative query plans?**  
   **Yes.** Query plan analysis (`EXPLAIN`) on PostgreSQL 18.7 + PostGIS 3.7.0 confirms:
   - `disaster_events` bounding box: `Index Scan using ix_disaster_events_spatial_gist on disaster_events`.
   - `disaster_events` antimeridian crossing: `Bitmap Heap Scan` with `BitmapOr` combining two `Bitmap Index Scan on ix_disaster_events_spatial_gist`.
   - `incidents` bounding box: `Index Scan using ix_incidents_spatial_gist on incidents`.

5. **What changes were made and what files were affected?**  
   - `backend/app/incidents/repository.py`: Replaced scalar `between()` coordinate filtering in `list()` and `list_for_organization()` with `build_bounding_box_filter(use_postgis=is_postgis_available(self.session))`. Enhanced `list_public()` with antimeridian crossing support.
   - `backend/tests/test_postgis_readiness.py`: Added comprehensive unit and integration tests covering incident spatial filtering across SQLite and PostGIS modes.

6. **What are the safety and authorization test results across all surfaces?**  
   - PostGIS readiness test suite: **12 passed, 0 failed** in 5.78s (with live PostGIS URL) and **11 passed, 1 skipped** in 0.81s (SQLite mode).
   - Incident and geospatial regression test suite: **43 passed, 0 failed** in 111.96s (`test_incident_lifecycle_e2e.py`, `test_incidents_mine.py`, `test_incident_evidence.py`, `test_incident_compat_phase1a.py`, `test_geoalert_notifications.py`, `test_risk_engine.py`).
   - Database health CLI (`python -m app.core.db_check`): `healthy`, `spatial_backend: postgis`, `postgis_available: true`.
   - FastAPI endpoints: `/health` (200 OK) and `/health/ready` (200 OK).

7. **What remains before PostGIS can be considered fully integrated?**  
   PostGIS is **fully integrated and functional** for application workflows in this repository. Remaining production operational tasks prior to live multi-node deployment include configuring production connection pooling (e.g., PgBouncer / SQLAlchemy pool tuning) and registering the background Windows Service via an elevated administrator account.

---

## 2. Database and Environment Profile

| Parameter | Configuration / Audit Value | Verification Method |
| :--- | :--- | :--- |
| **PostgreSQL Version** | PostgreSQL 18.7 (Win64) | `SELECT version();` |
| **PostGIS Version** | 3.7.0 (`3.7 USE_GEOS=1 USE_PROJ=1 USE_STATS=1`) | `SELECT PostGIS_Full_Version();` |
| **Underlying Geospatial Libs** | GEOS 3.13.0, PROJ 9.5.1, GDAL 3.10.1, LibXML2 2.13.5 | `PostGIS_Full_Version()` inspection |
| **Cluster Port** | `5433` (isolated local Windows daemon) | `pg_ctl status` / netstat |
| **Cluster Data Directory** | `E:\PostgreSQL18-PostGIS\data` | Storage isolation check (Drive `E:`) |
| **PROJ Cache Directory** | `E:\PostgreSQL18-PostGIS\proj_cache` | Environment check (protects `C:` capacity) |
| **Primary Port 5432 Service** | Untouched, running Windows service `postgresql-x64-18` | Verified operational on 5432 |
| **Isolated Databases Untouched** | `opspilot_db`, `opspilot_dev`, `sentinelsoc` | Intact on port 5432 |
| **Target Database** | `resqnet_postgis_audit_test` | Intact on port 5433 |
| **Application Role** | `resqnet_app` (least privilege: `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`) | Role catalog inspection |
| **Authentication Method** | `scram-sha-256` | `pg_hba.conf` inspection |
| **Credential Storage** | `backend/.env.local` (git-ignored via `.gitignore`) | `git check-ignore` verified |
| **Monetary Cost** | ₹0 (Zero paid services, zero cloud subscriptions, zero Docker) | Cost audit verified |

---

## 3. Geospatial Application Workflow Inventory

The following table provides the exhaustive inventory of all 8 geospatial workflows in RESQNET-AI:

| # | Workflow Name | Source Files & Locations | Spatial Mechanism | PostGIS Optimization Suitability | Safety, Precision & Isolation Considerations |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1** | **Disaster Events Bounding Box Discovery** | `app/events/repository.py:330-348` | **PostGIS Native:** `build_bounding_box_filter` with `ST_Intersects` + `ST_MakeEnvelope` on `ix_disaster_events_spatial_gist`. Portable scalar fallback on SQLite. | **Active & Optimized.** GiST index accelerates spatial queries across thousands of global events. | SRID 4326. Antimeridian crossing handled via split envelopes (`170..180` and `-180..-160`). Provider verification state preserved. |
| **2** | **Incidents Proximity & Bounding Box** | `app/incidents/repository.py:91-115, 232-246` | **PostGIS Native (Hardened):** Updated from scalar `between()` to `build_bounding_box_filter` with `ST_Intersects` on `ix_incidents_spatial_gist`. | **Active & Optimized.** Replaced 1D index scan with 2D GiST functional index scan. | SRID 4326. Tenant-scoped by `organization_id` in SQL prior to spatial filtering. Antimeridian crossing fully supported. |
| **3** | **Public Incidents Obfuscated Bounds** | `app/incidents/repository.py:117-142` | **In-Memory Python Math:** Queries non-rejected incidents, obfuscates coordinates (jitter/rounding), and filters in Python. | **Unsuitable for SQL.** Filtering exact stored coordinates in SQL would create a bounding-box precision oracle, leaking citizen locations. | Citizen privacy protection: coordinates obfuscated before boundary comparison. Antimeridian crossing handled in Python. |
| **4** | **Rescue Team Proximity** | `app/core/models.py:RescueTeamModel` | **N/A (Non-Spatial Model):** Rescue teams have capability and status attributes, but no fixed coordinates. Incidents provide location. | **N/A.** Operational tasks bind teams to incidents. | Team assignment authorized by role (`rescue_operator`) with mandatory audit logging. |
| **5** | **Citizen Report Coordinate Validation** | `app/incidents/schemas.py:IncidentCreate` | **API Boundary Python Math:** Pydantic validation enforcing `-90 <= lat <= 90`, `-180 <= lon <= 180`, `math.isfinite`. | **Appropriate at API Gateway.** Invalid coordinates rejected before touching database or spatial layer. | Prevents NaN/Inf injection and invalid geometries from entering storage. |
| **6** | **GeoAlert Targeting & Radius** | `app/notifications/targeting.py:66-166` | **Hybrid Architecture:** SQL filters tenant (`organization_id`) and active consent (`sms_consent`, `push_consent`). Python Haversine calculates Great-Circle distance. | **Appropriate as Hybrid.** Each citizen preference record carries a custom `monitoring_radius_km` added to alert radius. Python records exact `distance_km` for audit logs. | Strict tenant boundary. No contact information logged unmasked. Fenced mock prevents real SMS delivery for simulations. |
| **7** | **Satellite AOI Geometry Validation** | `app/satellite/geometry.py:15-75` | **Pure Python Math:** Validates single-ring GeoJSON polygon (4-200 vertices, area 0.01 - 20,000 km²). | **Appropriate at API Gateway.** AOIs are persisted as canonical GeoJSON JSON columns. | Rejects degenerate, self-intersecting, or excessive geometries before provider search. |
| **8** | **Satellite Flood Extents Intersection** | `app/risk_engine/service.py:770-820` | **Hybrid Candidate & Ray-Casting:** Queries `SatelliteFloodExtentModel` by bounding box, then runs Python ray-casting `_point_in_ring()`. | **Dual-Database Compatible.** Avoids native C library dependencies on SQLite test/dev runners while executing identically on PostgreSQL. | Preserves provenance: flood extents carry product ID, sensor ID, acquisition timestamp, and uncertainty label. |

---

## 4. Spatial Query Execution and Query Plan Analysis

Query plan inspections were conducted directly against the live PostgreSQL 18.7 + PostGIS 3.7.0 database (`resqnet_postgis_audit_test`) on port 5433 using `EXPLAIN`:

### 4.1 Spatial GiST Indexes Present in Schema:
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

### 4.2 Query Plan: Disaster Events Standard Bounding Box
```sql
EXPLAIN SELECT id, title FROM disaster_events 
WHERE ST_Intersects(
    ST_SetSRID(ST_MakePoint(longitude, latitude), 4326),
    ST_MakeEnvelope(70.0, 10.0, 80.0, 20.0, 4326)
);
```
**Execution Plan:**
```text
Index Scan using ix_disaster_events_spatial_gist on disaster_events  (cost=0.14..20.78 rows=1 width=606)
  Index Cond: (st_setsrid(st_makepoint(longitude, latitude), 4326) && '...'::geometry)
  Filter: st_intersects(st_setsrid(st_makepoint(longitude, latitude), 4326), '...'::geometry)
```
*Assessment:* Direct 2D GiST index scan utilizing the bounding box operator `&&` followed by exact `st_intersects` geometry filter.

### 4.3 Query Plan: Disaster Events Antimeridian Crossing
```sql
EXPLAIN SELECT id, title FROM disaster_events 
WHERE ST_Intersects(
    ST_SetSRID(ST_MakePoint(longitude, latitude), 4326),
    ST_MakeEnvelope(170.0, -25.0, 180.0, 0.0, 4326)
) OR ST_Intersects(
    ST_SetSRID(ST_MakePoint(longitude, latitude), 4326),
    ST_MakeEnvelope(-180.0, -25.0, -160.0, 0.0, 4326)
);
```
**Execution Plan:**
```text
Bitmap Heap Scan on disaster_events  (cost=8.29..37.55 rows=1 width=606)
  Recheck Cond: (st_intersects(...) OR st_intersects(...))
  Filter: (st_intersects(...) OR st_intersects(...))
  ->  BitmapOr  (cost=8.29..8.29 rows=1 width=0)
        ->  Bitmap Index Scan on ix_disaster_events_spatial_gist  (cost=0.00..4.14 rows=1 width=0)
              Index Cond: (st_setsrid(st_makepoint(longitude, latitude), 4326) && '...'::geometry)
        ->  Bitmap Index Scan on ix_disaster_events_spatial_gist  (cost=0.00..4.14 rows=1 width=0)
              Index Cond: (st_setsrid(st_makepoint(longitude, latitude), 4326) && '...'::geometry)
```
*Assessment:* The query planner uses a `BitmapOr` to combine two independent GiST index lookups on the positive and negative longitudes, scanning both sides of the 180° antimeridian seamlessly.

### 4.4 Query Plan: Incidents PostGIS Bounding Box (Hardened Implementation)
```sql
EXPLAIN SELECT id, category FROM incidents 
WHERE ST_Intersects(
    ST_SetSRID(ST_MakePoint(longitude, latitude), 4326),
    ST_MakeEnvelope(70.0, 10.0, 80.0, 20.0, 4326)
);
```
**Execution Plan:**
```text
Index Scan using ix_incidents_spatial_gist on incidents  (cost=0.14..20.78 rows=1 width=236)
  Index Cond: (st_setsrid(st_makepoint(longitude, latitude), 4326) && '...'::geometry)
  Filter: st_intersects(st_setsrid(st_makepoint(longitude, latitude), 4326), '...'::geometry)
```
*Assessment:* Successfully invokes `ix_incidents_spatial_gist` functional index scan.

### 4.5 Comparison with Previous Incidents Query (Legacy BETWEEN)
```sql
EXPLAIN SELECT id, category FROM incidents 
WHERE longitude BETWEEN 70.0 AND 80.0 AND latitude BETWEEN 10.0 AND 20.0;
```
**Execution Plan:**
```text
Index Scan using ix_incidents_longitude on incidents  (cost=0.14..8.17 rows=1 width=236)
  Index Cond: ((longitude >= '70'::double precision) AND (longitude <= '80'::double precision))
  Filter: ((latitude >= '10'::double precision) AND (latitude <= '20'::double precision))
```
*Defect in Previous Approach:* The legacy BETWEEN query only performed a 1D range scan along longitude, followed by row-by-row CPU filtering on latitude. Crucially, it completely failed on antimeridian crossing boxes (where `min_lon > max_lon`), returning 0 results for Pacific regions. The new PostGIS integration resolves both performance and correctness gaps.

---

## 5. Code Changes and Implementation Details

### 5.1 Modifications in `backend/app/incidents/repository.py`

1. **Import Spatial Helper Functions:**
   ```python
   from app.core.spatial import build_bounding_box_filter, is_postgis_available
   ```

2. **Hardening `SqlAlchemyIncidentRepository.list`:**
   ```python
   def list(
       self,
       bounds: tuple[float, float, float, float] | None = None,
   ) -> list[IncidentResponse]:
       statement = select(IncidentModel)
       if bounds is not None:
           min_longitude, min_latitude, max_longitude, max_latitude = bounds
           use_postgis = is_postgis_available(self.session)
           statement = statement.where(
               build_bounding_box_filter(
                   min_longitude,
                   min_latitude,
                   max_longitude,
                   max_latitude,
                   lat_col=IncidentModel.latitude,
                   lon_col=IncidentModel.longitude,
                   use_postgis=use_postgis,
               )
           )
       records = self.session.scalars(statement.order_by(IncidentModel.observed_at.desc())).all()
       return [self._response(record) for record in records]
   ```

3. **Hardening `SqlAlchemyIncidentRepository.list_for_organization`:**
   Added optional `bounds: tuple[float, float, float, float] | None = None` parameter and applied `build_bounding_box_filter` matching `list()`.

4. **Enhancing `SqlAlchemyIncidentRepository.list_public`:**
   Added antimeridian crossing support to in-memory filtering:
   ```python
   min_longitude, min_latitude, max_longitude, max_latitude = bounds
   in_lon = (
       (lambda lon: min_longitude <= lon <= max_longitude)
       if min_longitude <= max_longitude
       else (lambda lon: lon >= min_longitude or lon <= max_longitude)
   )
   return [
       record
       for record in public_records
       if record.location.latitude is not None
       and record.location.longitude is not None
       and min_latitude <= record.location.latitude <= max_latitude
       and in_lon(record.location.longitude)
   ]
   ```

### 5.2 Enhancements in `backend/tests/test_postgis_readiness.py`

1. Added `test_incident_repository_bounding_box_sqlite()` verifying standard bounding box, antimeridian crossing, `list_for_organization`, and `list_public` on SQLite.
2. Added `test_incident_repository_postgis_sql_compilation()` verifying that `IncidentModel` bounding box queries compile to `ST_Intersects` and `ST_MakeEnvelope` on the PostgreSQL dialect.
3. Updated `test_live_postgis_integration()` to execute live incident queries (`repo.list(bounds=...)`) against the PostgreSQL 18 + PostGIS 3.7 cluster on port 5433.

---

## 6. Dual-Database Compatibility and Fallback Verification

Dual-database compatibility is maintained as a foundational architectural invariant:

- **Runtime Detection:** `is_postgis_available(target)` inspects the dialect and attempts `SELECT postgis_version();`. On success, it caches the string `"postgis"` on the SQLAlchemy `Engine` instance (`_resqnet_spatial_backend`), avoiding per-query SQL overhead.
- **SQLite Dev & Offline CI:** When running on SQLite (or PostgreSQL without PostGIS), `is_postgis_available()` returns `False`. All bounding-box queries transparently degrade to portable scalar comparisons:
  ```python
  and_(
      lat_col.is_not(None),
      lon_col.is_not(None),
      lat_col >= min_lat,
      lat_col <= max_lat,
      lon_col >= min_lon,
      lon_col <= max_lon,
  )
  ```
  Antimeridian crossing on SQLite transparently degrades to `or_(lon_col >= min_lon, lon_col <= max_lon)`.
- **Zero C Library Dependency for Local Development:** Local development and testing on SQLite require zero native GDAL/GEOS/PROJ C libraries.

---

## 7. Boundary Cases, Precision, and Coordinate System Audit

| Scenario | Audit Query / Test | PostGIS Behavior | SQLite Fallback Behavior |
| :--- | :--- | :--- | :--- |
| **SRID Standard** | All spatial points use SRID 4326 (WGS84). | `ST_SetSRID(ST_MakePoint(lon, lat), 4326)` | Coordinates stored as IEEE-754 floats. |
| **Antimeridian Crossing** | Bounding box spanning Fiji and Samoa: `[170.0, -25.0, -160.0, 0.0]` | Splits into `[170, 180]` and `[-180, -160]`, evaluated via `ST_Intersects(...) OR ST_Intersects(...)` with `BitmapOr` index scan. | Evaluates `(lon >= 170 OR lon <= -160) AND (lat BETWEEN -25 AND 0)`. Matches same records. |
| **Zero Radius Distance** | `ST_DWithin(pt::geography, pt::geography, 0.0)` | Returns `True` for identical points. | Evaluates delta bounding box; Haversine returns `0.0 <= 0.0` (`True`). |
| **Distance Units** | `ST_Distance(geom)` vs `ST_Distance(geog)` | `geometry` calculates in degrees (1.0° at 12°N). `geography` calculates in meters (108,902.59 m). `build_distance_dwithin_filter` explicitly casts to `Geography(4326)`. | Haversine formula strictly outputs kilometers. |
| **NULL Coordinates** | Coordinates set to `None`/`NULL` | `ST_MakePoint(NULL, NULL)` returns NULL; `ST_Intersects` returns NULL (falsy in SQL `WHERE`). | Explicit `lat_col.is_not(None)` and `lon_col.is_not(None)` filters discard null rows. |

---

## 8. Security, Tenant Isolation, and Privacy Audit

1. **Least-Privilege Database Role:**  
   The application connects as `resqnet_app`, configured with:
   - `NOSUPERUSER`
   - `NOCREATEDB`
   - `NOCREATEROLE`  
   All tables in `resqnet_postgis_audit_test` are owned by `resqnet_app`, allowing full DML and index usage without administrative access.
2. **Credential Rotation & Masking:**  
   The password for `resqnet_app` was rotated to high-entropy SCRAM-SHA-256 credentials. The connection URL is maintained exclusively in `backend/.env.local` (git-ignored). Database readiness and logging utilities mask connection strings to `postgresql+psycopg://***:***@127.0.0.1:5433/resqnet_postgis_audit_test`.
3. **Tenant Boundary Enforcement:**  
   Multi-tenancy is enforced at the SQL layer: `IncidentModel.organization_id == organization_id` is applied unconditionally before any spatial filter.
4. **Citizen Privacy Architecture:**  
   Public incident queries (`list_public`) intentionally filter against published obfuscated coordinates in Python memory rather than stored exact coordinates in SQL, preventing malicious bounding-box probing attacks.

---

## 9. Automated Verification Results

### 9.1 PostGIS Readiness Suite (`test_postgis_readiness.py`)
```bash
.venv312\Scripts\python scratch\run_postgis_tests.py
```
**Results (Live PostGIS Mode):**
- `test_sqlite_spatial_backend_detection`: PASSED
- `test_sqlite_bounding_box_standard`: PASSED
- `test_sqlite_bounding_box_antimeridian`: PASSED
- `test_postgis_bounding_box_sql_compilation`: PASSED
- `test_postgis_point_in_geometry_sql_compilation`: PASSED
- `test_postgis_distance_sql_compilation`: PASSED
- `test_postgis_ddl_statements`: PASSED
- `test_apply_postgis_ddl_sqlite_safe_fallback`: PASSED
- `test_db_check_reports_spatial_backend`: PASSED
- `test_incident_repository_bounding_box_sqlite`: PASSED
- `test_incident_repository_postgis_sql_compilation`: PASSED
- `test_live_postgis_integration`: PASSED  
**Total:** **12 passed, 0 failed, 0 skipped** in 5.78s.

**Results (SQLite Offline Fallback Mode):**  
**Total:** **11 passed, 1 skipped (live test cleanly skipped), 0 failed** in 0.81s.

### 9.2 Incidents and Geospatial Regression Suite
```bash
pytest backend/tests/test_incident_lifecycle_e2e.py backend/tests/test_incidents_mine.py backend/tests/test_incident_evidence.py backend/tests/test_incident_compat_phase1a.py backend/tests/test_geoalert_notifications.py backend/tests/test_risk_engine.py -q
```
**Results:** **43 passed, 0 failed** in 111.96s.

### 9.3 Database Health Utility CLI Check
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
    "alembic_version", "alert_delivery_attempts", "alerts", "audit_events",
    "citizen_notification_preferences", "data_sources", "disaster_events",
    "event_source_records", "incident_evidence", "incidents", "organizations",
    "refresh_jobs", "rescue_task_assignments", "rescue_tasks", "rescue_teams",
    "satellite_acquisitions", "satellite_analysis_results", "satellite_aois",
    "satellite_flood_extents", "satellite_processing_jobs", "satellite_products",
    "scheduler_leases", "spatial_ref_sys", "users"
  ],
  "missing_required_tables": [],
  "alembic_revision": "20261126_0009",
  "error": null
}
```

### 9.4 FastAPI Operational Probes
- `GET /health`: `HTTP 200 OK`  
  `{"data": {"status": "ok", "service": "resqnet-ai-api", "mode": "local-persistent-demo", "storage": "SQLAlchemy database (SQLite offline or configured PostgreSQL)"}}`
- `GET /health/ready`: `HTTP 200 OK`  
  `{"data": {"status": "ready", "service": "resqnet-ai-api", "checks": {"database": "connected", "storage": "available"}}}`

---

## 10. Operational Recommendations and Path to Production

1. **Local Windows Development Daemon:**  
   The isolated PostGIS cluster on port 5433 is controlled via `E:\PostgreSQL18-PostGIS\start_postgis.ps1`. The daemon script isolates `PROJ_DATA` and `PROJ_USER_WRITABLE_DIRECTORY` to drive `E:`, completely eliminating writes to the space-constrained `C:` volume.
2. **Production Connection Pooling:**  
   In Linux/cloud production environments, configure SQLAlchemy pool sizing in `.env.production`:
   ```bash
   RESQNET_DB_POOL_SIZE=20
   RESQNET_DB_MAX_OVERFLOW=10
   RESQNET_DB_POOL_TIMEOUT=30.0
   RESQNET_DB_POOL_RECYCLE=3600
   ```
3. **Notification Candidate Scale Strategy:**  
   While the current hybrid approach (SQL tenant/consent filter + Python Haversine) performs well and provides exact metric distance logging, if an individual organization exceeds 50,000 active consented citizens, an SQL bounding-box pre-filter using `build_distance_dwithin_filter()` can be added to narrow candidate rows before calculating per-citizen custom monitoring radii.

---

## 11. Release Gate and Milestone Status

- **PostGIS Application Integration Gate:** **PASSED**
- **Roadmap Alignment:** Fulfills spatial infrastructure requirements for Phase 2, Phase 3, Phase 5, and M8 release hardening.
- **Milestone Numbering:** Maintained without modification (no M9 or extraneous milestones created).
