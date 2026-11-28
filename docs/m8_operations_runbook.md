# RESQNET-AI — Production Operations Runbook
**Milestone:** M8 Production Release Engineering  
**Version:** 1.0.0-rc1  
**Classification:** Operational / Production SRE  
**Last Updated:** November 2026

---

## 1. System Overview & Operational Topology

RESQNET-AI is a high-reliability geospatial disaster intelligence and emergency response platform operating as a modular monolith with three client interfaces:

| Surface | Stack | Default Port | Health / Probe Endpoint |
|---|---|---|---|
| **FastAPI Backend** | Python 3.12, Uvicorn, SQLAlchemy | `8000` | `GET /health`, `GET /health/live`, `GET /health/ready` |
| **Main Web Dashboard** | React 19, TypeScript, Vite, MapLibre GL | `3000` / `80` (Nginx) | `GET /healthz` |
| **Rescue Dashboard** | React 19, TypeScript, Vite, MapLibre GL | `3001` / `80` (Nginx) | `GET /healthz` |
| **Citizen Mobile** | Flutter 3.x, Dart (Android / iOS) | Native App | Client-side cached, offline-first fallback |

---

## 2. Health Monitoring & Probe Runbooks

The FastAPI backend exposes three levels of health verification compliant with Kubernetes, Docker Swarm, and cloud load-balancer health probe standards:

### 2.1 Liveness Probe (`GET /health/live`)
- **Purpose:** Verifies that the Uvicorn process is responsive and event loops are not blocked.
- **Payload:** `{"status": "ok", "service": "resqnet-ai-backend", "timestamp": "..."}`
- **Response Code:** `200 OK`
- **Recommended Interval:** Every 10 seconds.
- **Failure Threshold:** 3 failures -> trigger automatic container/process restart.

### 2.2 Readiness Probe (`GET /health/ready`)
- **Purpose:** Verifies that the backend can service incoming traffic by executing:
  1. Active database ping (`SELECT 1`) with timeout.
  2. Local/object storage writable check.
- **Payload:**
  ```json
  {
    "status": "ready",
    "checks": {
      "database": "ok",
      "storage": "ok"
    },
    "timestamp": "2026-11-26T12:00:00Z"
  }
  ```
- **Response Codes:**
  - `200 OK`: All subsystems ready.
  - `503 Service Unavailable`: Database unreachable or storage full.
- **Action on 503:** Remove instance from upstream load-balancer rotation immediately; do not restart process until DB pool is checked.

### 2.3 Detailed Health Envelope (`GET /health`)
- **Purpose:** Human operator and dashboard diagnostics.
- **Payload:** Includes environment (`production`, `staging`, `development`), database connection status, and service uptime.

---

## 3. Database Operations & Disaster Recovery

### 3.1 Automated & Scheduled Backups
The automated backup utility is located at `backend/scripts/db_backup.py`.

```bash
# Automated daily backup (retaining last 7 archives):
python backend/scripts/db_backup.py --backup-dir /var/backups/resqnet --keep 7

# Backup with JSON telemetry (for cron/alert monitoring):
python backend/scripts/db_backup.py --backup-dir /var/backups/resqnet --keep 7 --json
```

**Backup Behavior:**
- **SQLite:** Executes online non-blocking `sqlite3.backup` API against the active database. WAL checkpoints are preserved; reader/writer transactions are never blocked.
- **PostgreSQL:** Invokes `pg_dump -Fc` (compressed custom format) with credentials injected via environment.
- **Metadata:** Generates `<backup_file>.meta.json` containing SHA-256 checksum, table row counts, Alembic migration revision, and UTC timestamp.

### 3.2 Backup Integrity Verification Runbook
```bash
python backend/scripts/db_backup.py --verify /var/backups/resqnet/resqnet_backup_20261126_120000.db
```
- Validates SHA-256 against stored metadata.
- Executes `PRAGMA integrity_check;` on SQLite backups to ensure index/table consistency.

### 3.3 Database Restoration Procedure

#### SQLite Recovery:
1. Stop backend service:
   ```bash
   systemctl stop resqnet-backend
   ```
2. Verify target backup checksum:
   ```bash
   python backend/scripts/db_backup.py --verify /var/backups/resqnet/<target_backup>.db
   ```
3. Copy verified backup to active database location:
   ```bash
   cp /var/backups/resqnet/<target_backup>.db /opt/resqnet/backend/resqnet-local.db
   ```
4. Run schema readiness check:
   ```bash
   python -m app.core.db_check
   ```
5. Restart backend service:
   ```bash
   systemctl start resqnet-backend
   ```

#### PostgreSQL Recovery:
1. Stop backend service to prevent connection pool write contention.
2. Restore compressed dump using `pg_restore`:
   ```bash
   pg_restore -h $DB_HOST -p $DB_PORT -U $DB_USER -d $DB_NAME --clean --if-exists /var/backups/resqnet/<target_backup>.dump
   ```
3. Run schema and PostGIS readiness check:
   ```bash
   python -m app.core.db_check
   ```
4. Restart backend service.

---

## 4. Alembic Database Migration Runbook

All database schema evolutions must proceed through Alembic migrations.

### 4.1 Applying Migrations
```bash
cd backend
alembic upgrade head
```

### 4.2 Verifying Migration Status
```bash
cd backend
alembic current
alembic heads
```
*Current head must report:* `20261126_0009` (GeoAlert Notifications & Preferences).

### 4.3 Safe Migration Rollback
To rollback one revision safely:
```bash
cd backend
alembic downgrade -1
```
*Caution:* Rollbacks are non-destructive only if column drops or table removals have not purged live disaster records. Never rollback past `20261126_0001` in production.

---

## 5. Security & Secret Rotation Runbooks

### 5.1 JWT Secret Key Rotation
1. Generate high-entropy 256-bit secret:
   ```bash
   openssl rand -hex 32
   ```
2. Set new key in environment: `RESQNET_JWT_SECRET_KEY=<new_key>`.
3. In zero-downtime clusters, deploy backend instances incrementally. Note: Active tokens signed with previous key will require re-authentication; verifiers and operators must log in again.
4. Verify token issuance and verification:
   ```bash
   curl -s -X POST http://localhost:8000/api/v1/auth/login -H "Content-Type: application/json" -d '{"username":"operator","password":"..."}'
   ```

### 5.2 External Provider Credentials Rotation (Twilio / Firebase)
1. Update `RESQNET_TWILIO_AUTH_TOKEN` or `RESQNET_FCM_SERVICE_ACCOUNT_PATH`.
2. Reload backend service: `systemctl reload resqnet-backend`.
3. Check logs for provider authentication errors using redacted JSON log monitoring:
   ```bash
   journalctl -u resqnet-backend -n 100 | grep -i "provider"
   ```

---

## 6. Incident Management & Failure Recovery Runbooks

### 6.1 Database Connection Pool Exhaustion
- **Symptom:** Backend returns HTTP 500 or 503; logs indicate `TimeoutError: QueuePool limit of size 20 overflow 10 reached`.
- **Immediate Mitigation:**
  1. Check open connections on PostgreSQL:
     ```sql
     SELECT count(*), state FROM pg_stat_activity GROUP BY state;
     ```
  2. Increase pool size and max overflow in environment:
     ```env
     RESQNET_DB_POOL_SIZE=30
     RESQNET_DB_MAX_OVERFLOW=20
     RESQNET_DB_POOL_TIMEOUT=60.0
     ```
  3. Reload backend instances gracefully.

### 6.2 External Feed / Sensor Ingestion Outage
- **Symptom:** USGS, GDACS, or NASA EONET feeds fail with HTTP 429/503.
- **Behavior:** Background feed fetchers employ exponential backoff with circuit breaker leases in `scheduler_leases`.
- **Action:**
  - Verify circuit breaker state in `scheduler_leases` table.
  - Ingestion errors are captured in `audit_events` with category `INGESTION_FAILURE`.
  - The UI will display stale feed warnings to operators automatically without crashing.

---

## 7. Logging & Telemetry Runbook

In production (`RESQNET_IS_PRODUCTION=true`), the backend outputs structured JSON lines to standard output formatted with `JsonLogFormatter`:

```json
{
  "timestamp": "2026-11-26T12:00:00.123456Z",
  "level": "INFO",
  "logger": "app.api.routes.incidents",
  "message": "Incident verification updated to verified",
  "incident_id": "inc-b472e",
  "operator_id": "usr-8a19"
}
```

### Sensitive Data Masking:
All logging handlers automatically redact:
- Passwords (`password: "***REDACTED***"`)
- Bearer tokens (`Bearer ***REDACTED***`)
- E.164 phone numbers (`+919876543210` -> `+9198***3210`)
- Secret keys and API tokens.
