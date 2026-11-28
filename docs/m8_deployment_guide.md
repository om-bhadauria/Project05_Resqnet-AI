# RESQNET-AI — Production Deployment Guide
**Milestone:** M8 Production Release Engineering  
**Version:** 1.0.0-rc1  
**Target Environment:** Linux / Ubuntu 22.04+ LTS / Cloud VPS / Bare Metal  
**Date:** November 2026

---

## 1. System Requirements & Architecture Overview

RESQNET-AI runs as a hardened modular monolith with three client interfaces:
- **Backend Service:** FastAPI on Python 3.12, SQLAlchemy, Uvicorn/Gunicorn.
- **Relational & Geospatial Store:** PostgreSQL 15+ with PostGIS 3.3+ extension.
- **Main Web Dashboard:** Static Single Page Application (React 19, TypeScript, Vite, MapLibre GL).
- **Rescue Operations Dashboard:** Static Single Page Application (React 19, TypeScript, Vite, MapLibre GL).
- **Citizen Mobile:** Native Android APK/AAB and iOS build (Flutter 3.24+).

### Minimum Server Sizing:
- **CPU:** 4 vCPUs (x86_64 or ARM64).
- **RAM:** 8 GB RAM minimum (16 GB recommended for raster/satellite caching).
- **Disk:** 50 GB NVMe SSD for OS, database, and GeoTIFF temporary processing.

---

## 2. Production Environment Configuration

Create `/opt/resqnet/.env.production` with strict permissions (`chmod 600`):

```bash
# ==========================================
# RESQNET-AI Production Environment Config
# ==========================================

# Application Environment Mode
RESQNET_ENVIRONMENT=production
RESQNET_IS_PRODUCTION=true
RESQNET_APP_NAME="RESQNET AI Production Cluster"

# PostgreSQL + PostGIS Connection
RESQNET_DATABASE_URL=postgresql+psycopg://resqnet_user:SECURE_STRONG_DB_PASS@127.0.0.1:5432/resqnet_prod
RESQNET_DB_POOL_SIZE=20
RESQNET_DB_MAX_OVERFLOW=10
RESQNET_DB_POOL_TIMEOUT=30.0
RESQNET_DB_POOL_RECYCLE=3600

# Security & Authentication
RESQNET_TOKEN_SECRET=CHANGE_ME_64_CHAR_HEX_ENTROPY_SECRET_KEY
RESQNET_TOKEN_TTL_MINUTES=480

# CORS Origins (Explicit domains required in production - no wildcards)
RESQNET_CORS_ORIGINS=https://resqnet.example.com,https://rescue.example.com

# Storage Root
RESQNET_STORAGE_ROOT=/var/lib/resqnet/storage

# Weather & Risk Engine Providers
RESQNET_WEATHER_PROVIDER=open_meteo
RESQNET_WEATHER_BASE_URL=https://api.open-meteo.com/v1/forecast
RESQNET_WEATHER_TIMEOUT_SECONDS=5.0
RESQNET_WEATHER_STALE_AFTER_MINUTES=60

# External Disaster Feeds
RESQNET_USGS_FEED_ENABLED=true
RESQNET_GDACS_FEED_ENABLED=true
RESQNET_NASA_EONET_ENABLED=true

# Carrier & Notification Gateway (Sandbox / Production)
RESQNET_NOTIFICATIONS_ENABLED=true
RESQNET_NOTIFICATION_PROVIDER=fenced_mock
RESQNET_TWILIO_ACCOUNT_SID=
RESQNET_TWILIO_AUTH_TOKEN=
RESQNET_TWILIO_FROM_NUMBER=
RESQNET_FCM_PROJECT_ID=
RESQNET_FCM_SERVICE_ACCOUNT_PATH=
```

---

## 3. PostgreSQL & PostGIS Setup

### 3.1 Install & Provision Database
```bash
sudo apt-get update
sudo apt-get install -y postgresql-16 postgresql-16-postgis-3

sudo -u postgres psql -c "CREATE USER resqnet_user WITH PASSWORD 'SECURE_STRONG_DB_PASS';"
sudo -u postgres psql -c "CREATE DATABASE resqnet_prod OWNER resqnet_user;"
sudo -u postgres psql -d resqnet_prod -c "CREATE EXTENSION IF NOT EXISTS postgis;"
```

### 3.2 Database Migration Lineage Execution
```bash
cd /opt/resqnet/backend
export RESQNET_DATABASE_URL="postgresql+psycopg://resqnet_user:SECURE_STRONG_DB_PASS@127.0.0.1:5432/resqnet_prod"

# Upgrade to latest revision (head: 20261126_0009)
alembic upgrade head

# Verify database health and schema presence
python -m app.core.db_check --json
```

### 3.3 Windows Local PostgreSQL Development & Audit
For local Windows development and integration testing without Docker:
1. **Existing Service:** PostgreSQL 18.7 service (`postgresql-x64-18`) runs locally on `127.0.0.1:5432`.
2. **Drive Storage Guidance:** If primary volume `C:` has low capacity (< 1 GB), isolate development databases and large tablespaces on alternate drives (`E:\` or `D:\`) using PostgreSQL `CREATE TABLESPACE`.
3. **Database Creation & Migration:**
   ```powershell
   psql -h localhost -p 5432 -U postgres -w -c "CREATE DATABASE resqnet_dev;"
   $env:RESQNET_DATABASE_URL = "postgresql+psycopg://postgres@localhost:5432/resqnet_dev"
   .venv312\Scripts\python -m alembic -c backend/alembic.ini upgrade head
   .venv312\Scripts\python -m app.core.db_check --json
   ```
4. **PostGIS Availability:** If PostGIS binaries are not yet installed for the active PostgreSQL version, the engine operates in `spatial_backend: standard_postgresql` with native scalar bounding-box filtering and antimeridian crossing support. Installing PostGIS enables GiST functional indexes and `ST_Intersects` SQL acceleration.
5. **SQLite Fallback:** When `RESQNET_DATABASE_URL` is omitted, the platform defaults to offline SQLite (`sqlite:///./resqnet-local.db`) with zero external service dependencies.

### 3.4 Isolated Local Windows PostGIS Environment (Zero Cost, Hardened, No Docker)
For zero-cost local validation with PostGIS on Windows while preserving port 5432 and protecting constrained disk space on `C:`:
1. **Cluster Home:** `E:\PostgreSQL18-PostGIS` (isolated binaries + data directory on `E:\PostgreSQL18-PostGIS\data`).
2. **Port Configuration:** Configured to port `5433` (leaving port 5432 and production/development databases completely untouched).
3. **PostGIS Version:** PostGIS 3.7.0 for PostgreSQL 18 x64 (OSGeo distribution, MD5: `0d926316e6be204ae1f3ddc0ef5a67ec`).
4. **Smart App Control Compatibility:** Core EnterpriseDB-signed PostgreSQL runtime DLLs (`libcrypto-3-x64.dll`, `libcurl.dll`, `libiconv-2.dll`, `liblz4.dll`, `libssl-3-x64.dll`, `libzstd.dll`, `zlib1.dll`) restored to satisfy Windows Smart App Control policy.
5. **Storage & PROJ Cache Isolation on Drive E:**
   PROJ writable user data and cache directories are explicitly routed to drive `E:` via environment variables, completely bypassing `C:\Users\<user>\AppData\Local\proj`:
   - `PROJ_USER_WRITABLE_DIRECTORY = "E:\PostgreSQL18-PostGIS\proj_cache"`
   - `PROJ_DATA = "E:\PostgreSQL18-PostGIS\share\contrib\postgis-3.7\proj"`
6. **Authentication & Least-Privilege Role:**
   - Unrestricted `trust` authentication disabled in `pg_hba.conf`. All loopback connections (`127.0.0.1/32`, `::1/128`) enforce `scram-sha-256`.
   - Dedicated application role `resqnet_app` created (`LOGIN`, `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`).
   - Ownership of `resqnet_postgis_audit_test` and application tables assigned to `resqnet_app`, allowing index creation and DDL without superuser privileges.
7. **Service Lifecycle & Persistence Scripts:**
   - **Start:** `powershell -ExecutionPolicy Bypass -File "E:\PostgreSQL18-PostGIS\start_postgis.ps1"`
   - **Stop:** `powershell -ExecutionPolicy Bypass -File "E:\PostgreSQL18-PostGIS\stop_postgis.ps1"`
   - **Status:** `powershell -ExecutionPolicy Bypass -File "E:\PostgreSQL18-PostGIS\status_postgis.ps1"`
   - *Windows Service Note:* Registering as an automatic Windows Service requires administrative elevation (`pg_ctl register -N "postgresql-postgis-5433"`). In standard developer sessions, background process execution via `start_postgis.ps1` provides identical functionality.
8. **Connect & Migrate:**
   ```powershell
   $env:RESQNET_DATABASE_URL = "postgresql+psycopg://resqnet_app:***@127.0.0.1:5433/resqnet_postgis_audit_test"
   .venv312\Scripts\python -m alembic -c backend/alembic.ini upgrade head
   .venv312\Scripts\python -m app.core.db_check --json
   ```
9. **Run PostGIS Spatial Test Suite:**
   ```powershell
   $env:RESQNET_POSTGIS_TEST_URL = "postgresql+psycopg://resqnet_app:***@127.0.0.1:5433/resqnet_postgis_audit_test"
   .venv312\Scripts\python -m pytest backend/tests/test_postgis_readiness.py -v
   ```
   All 12 tests pass, including live PostGIS extension validation, functional GiST spatial indexing on both `disaster_events` and `incidents`, antimeridian crossing handling, and execution under the non-superuser `resqnet_app` role.

### 3.5 Application-Level PostGIS Runtime Integration
The application dynamically detects PostGIS capabilities at runtime via `is_postgis_available(session)`:
- **Disaster Events:** `app.events.repository:list_events` compiles `ST_Intersects` and `ST_MakeEnvelope` utilizing `ix_disaster_events_spatial_gist`.
- **Incidents:** `app.incidents.repository:SqlAlchemyIncidentRepository` compiles `ST_Intersects` and `ST_MakeEnvelope` utilizing `ix_incidents_spatial_gist`.
- **Public Obfuscation:** `list_public` maintains an intentional in-memory privacy filter on obfuscated coordinates to prevent bounding-box precision oracle attacks, while supporting antimeridian crossing.
- **Offline / Portable Fallback:** On SQLite or standard PostgreSQL, queries transparently degrade to portable scalar bounding box filters with zero native C library requirements. Detailed audit findings and query plan analyses are documented in `docs/postgis_application_integration_audit_report.md`.

---

## 4. Backend Service Deployment (Systemd + Gunicorn)

### 4.1 System Dependencies & Virtual Environment
```bash
sudo apt-get install -y python3.12 python3.12-venv python3-pip gdal-bin libgdal-dev proj-bin libgeos-dev

python3.12 -m venv /opt/resqnet/.venv
/opt/resqnet/.venv/bin/pip install --upgrade pip
/opt/resqnet/.venv/bin/pip install -r /opt/resqnet/backend/requirements.txt gunicorn
```

### 4.2 Systemd Unit File (`/etc/systemd/system/resqnet-backend.service`)
```ini
[Unit]
Description=RESQNET-AI FastAPI Production Service
After=network.target postgresql.service

[Service]
Type=exec
User=resqnet
Group=resqnet
WorkingDirectory=/opt/resqnet/backend
EnvironmentFile=/opt/resqnet/.env.production
ExecStart=/opt/resqnet/.venv/bin/gunicorn \
    -w 4 \
    -k uvicorn.workers.UvicornWorker \
    app.main:app \
    --bind 127.0.0.1:8000 \
    --access-logfile - \
    --error-logfile - \
    --capture-output

Restart=always
RestartSec=5s
LimitNOFILE=65535

[Install]
WantedBy=multi-user.target
```

Enable and start the service:
```bash
sudo systemctl daemon-reload
sudo systemctl enable resqnet-backend
sudo systemctl start resqnet-backend
sudo systemctl status resqnet-backend
```

---

## 5. Frontend Web Applications Deployment

Both frontends are pre-compiled into static HTML, CSS, and JS bundles.

### 5.1 Build Artifacts
```bash
# Main Web Dashboard
cd /opt/resqnet/apps/main-web
npm ci
npm run build

# Rescue Operations Dashboard
cd /opt/resqnet/apps/rescue-dashboard
npm ci
npm run build
```

The output bundles will be in:
- `/opt/resqnet/apps/main-web/dist`
- `/opt/resqnet/apps/rescue-dashboard/dist`

### 5.2 Nginx Server Configuration (`/etc/nginx/sites-available/resqnet.conf`)
```nginx
# Upstream FastAPI Backend
upstream backend_api {
    server 127.0.0.1:8000;
    keepalive 32;
}

# Main Web Portal (https://resqnet.example.com)
server {
    listen 443 ssl http2;
    server_name resqnet.example.com;

    ssl_certificate /etc/letsencrypt/live/resqnet.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/resqnet.example.com/privkey.pem;

    root /opt/resqnet/apps/main-web/dist;
    index index.html;

    # Security Headers
    add_header X-Frame-Options "DENY" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-XSS-Protection "1; mode=block" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    # API Reverse Proxy
    location /api/ {
        proxy_pass http://backend_api;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    # Root Health Probes
    location /health {
        proxy_pass http://backend_api;
    }

    # Static Assets with 1y Caching
    location ~* \.(?:css|js|woff2?|svg|png|jpg|ico)$ {
        expires 1y;
        add_header Cache-Control "public, max-age=31536000, immutable";
    }

    # SPA Fallback
    location / {
        try_files $uri $uri/ /index.html;
    }
}

# Rescue Operations Portal (https://rescue.example.com)
server {
    listen 443 ssl http2;
    server_name rescue.example.com;

    ssl_certificate /etc/letsencrypt/live/rescue.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/rescue.example.com/privkey.pem;

    root /opt/resqnet/apps/rescue-dashboard/dist;
    index index.html;

    add_header X-Frame-Options "DENY" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location /api/ {
        proxy_pass http://backend_api;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location ~* \.(?:css|js|woff2?|svg|png|jpg|ico)$ {
        expires 1y;
        add_header Cache-Control "public, max-age=31536000, immutable";
    }

    location / {
        try_files $uri $uri/ /index.html;
    }
}
```

---

## 6. Post-Deployment Verification

Verify deployment health using the three operational health endpoints:

```bash
# 1. Check Liveness Probe (process responsiveness)
curl -f http://127.0.0.1:8000/health/live

# 2. Check Readiness Probe (DB & storage connectivity)
curl -f http://127.0.0.1:8000/health/ready

# 3. Check Database Readiness CLI
python -m app.core.db_check --json

# 4. Run Scheduled Backup Smoke Test
python backend/scripts/db_backup.py --backup-dir /var/backups/resqnet --keep 7
```
