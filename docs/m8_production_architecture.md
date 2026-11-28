# RESQNET-AI — MILESTONE 8 PRODUCTION INFRASTRUCTURE ARCHITECTURE
## Provider-Neutral Cloud Architecture, Network Boundaries, and Service Topologies

**Project Root:** `E:\project\RESQNET-AI`  
**Document Version:** 1.0.0 (Production Release Candidate)  
**Status:** Approved Architecture Specification  

---

## 1. System Architecture Overview

RESQNET-AI uses a **modular monolith** backend architecture paired with **decoupled single-page web applications** and a **cross-platform mobile client**. This pattern provides operational simplicity, strict transactional guarantees, and clear boundaries without the operational overhead of microservices.

```mermaid
flowchart TD
    subgraph Clients ["Client Layer"]
        CW["Citizen Web (apps/main-web)"]
        RD["Rescue Dashboard (apps/rescue-dashboard)"]
        CM["Citizen Mobile (apps/citizen-mobile)"]
    end

    subgraph Edge ["Edge & Ingress Layer"]
        CDN["Global Edge CDN / Reverse Proxy (Cloudflare / Nginx / CloudFront)"]
        WAF["WAF & DDoS Shield (Rate Limiting, TLS Termination)"]
    end

    subgraph Application ["Backend Application Layer (FastAPI)"]
        API["FastAPI Modular Monolith"]
        subgraph Domains ["Domain Services"]
            AUTH["Auth & RBAC"]
            INC["Incidents & Evidence"]
            COORD["Rescue Coordination"]
            ALERTS["GeoAlert & Notifications"]
            INGEST["Disaster Ingestion & Leases"]
            SAT["Satellite Metadata & Retrieval"]
        end
    end

    subgraph Persistence ["Persistence & Storage Layer"]
        PG[("PostgreSQL 16 + PostGIS")]
        OBJ[("Encrypted Object Storage / S3-Compatible")]
    end

    subgraph External ["External Integration Boundaries"]
        TWILIO["Twilio SMS Gateway"]
        FCM["Firebase Cloud Messaging (FCM)"]
        USGS["USGS Earthquakes Feed"]
        GDACS["GDACS Disaster Feed"]
        NASA["NASA EONET Feed"]
        CDSE["Copernicus Data Space (CDSE)"]
    end

    CW -->|HTTPS| CDN
    RD -->|HTTPS| CDN
    CM -->|HTTPS / REST| CDN

    CDN --> WAF
    WAF --> API

    API --> AUTH
    API --> INC
    API --> COORD
    API --> ALERTS
    API --> INGEST
    API --> SAT

    AUTH --> PG
    INC --> PG
    COORD --> PG
    ALERTS --> PG
    INGEST --> PG
    SAT --> PG

    INC -->|Raw Sanitized Images| OBJ
    SAT -->|Product Assets| OBJ

    ALERTS -.->|Fenced SMS| TWILIO
    ALERTS -.->|Fenced Push| FCM
    INGEST -.->|Polled GeoJSON/RSS| USGS
    INGEST -.->|Polled GeoJSON/RSS| GDACS
    INGEST -.->|Polled JSON v3| NASA
    SAT -.->|OData/STAC| CDSE
```

---

## 2. Environment Topologies

The platform explicitly differentiates four operational environments:

| Environment | Database Target | Auth & Token Secret | Evidence Storage | External Providers | Demo Seeding |
|---|---|---|---|---|---|
| **Local Dev** | SQLite (`resqnet-local.db`) | Local HMAC secret | Local filesystem (`data/local/`) | Mock providers | Allowed (`RESQNET_SEED_DEMO_DATA=true`) |
| **Test (CI)** | SQLite In-Memory / Ephemeral | Test token secret | Ephemeral temp dir (`.test-tmp/`) | Mock providers | Controlled by test fixtures |
| **Staging** | Managed PostgreSQL 16 | Vault/KMS generated secret | S3-compatible staging bucket | Sandbox / test credentials | Blocked (`RESQNET_SEED_DEMO_DATA=false`) |
| **Production** | Multi-AZ PostgreSQL 16 + PostGIS | Hardware KMS / Vault secret | S3-compatible private bucket | Production carrier accounts | **Strictly Blocked (Raises Startup Error)** |

---

## 3. Network Boundaries and Ingress Controls

1. **Edge TLS Termination:** All public traffic terminates TLS 1.3 / 1.2 at the CDN / reverse proxy edge. HTTP traffic is automatically redirected to HTTPS.
2. **CORS Enforcement:** The backend enforces an explicit CORS allowlist parsed from `RESQNET_CORS_ORIGINS`. Wildcards (`*`) are prohibited by configuration validation in production.
3. **Security Headers:** Every backend HTTP response includes:
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: strict-origin-when-cross-origin`
   - `Strict-Transport-Security: max-age=31536000; includeSubDomains` (in production)
4. **Rate Limiting:**
   - General API: 240 requests/minute per IP
   - Authentication (`/auth/login`): 10 requests/minute per IP
   - Incident Reporting: 20 requests/minute per IP
   - Evidence Upload: 12 requests/minute per IP
   - GeoAlert Operations: 15 requests/minute per IP

---

## 4. Secret Management and Configuration Flow

```mermaid
sequenceDiagram
    participant Deploy as Deployment Pipeline (CI/CD)
    participant Vault as Secret Manager (Vault / AWS SSM / Doppler)
    participant Host as App Runtime Host (Container / PaaS / VM)
    participant App as FastAPI App Instance

    Deploy->>Vault: Authenticate via OIDC / Instance IAM
    Vault-->>Host: Inject Environment Variables securely
    Host->>App: Launch process with Environment Variables
    App->>App: Settings.from_environment() validates all constraints
    Note over App: Validates DB URL, Token Secret, CORS, etc.<br/>Fails startup immediately if any check fails
    App->>App: Redacts secrets from memory string representations
```

**Key Secret Protections:**
- Secrets are never committed to Git (enforced via `.gitignore` and CI secret scanning).
- `.env.example` contains only non-sensitive documentation placeholders.
- Secrets are marked `repr=False` in Python dataclasses to prevent leakage in debug dumps or logs.
- Client applications (React, Flutter) never receive backend API keys or database connection strings.

---

## 5. Persistence and Storage Architecture

### Primary Relational Database (PostgreSQL 16)
- **Engine:** PostgreSQL 16 with PostGIS extension for spatial indexation (`GIST(location)`).
- **Driver:** `psycopg` (v3) via SQLAlchemy 2.0 with connection pooling (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`).
- **Data Model:** Normalized tables with explicit foreign keys, composite indexes, and UTC timestamping.
- **Migration Strategy:** Version-controlled Alembic migrations (`backend/migrations`). Migrations are executed as an independent pre-deployment step, never automatically during multi-worker application startup.

### Object Storage (Evidence & Satellite Assets)
- **Bucket Configuration:** Private, non-publicly readable S3-compatible bucket with server-side encryption (SSE-S3 or KMS).
- **Access Control:** Evidence is retrieved exclusively through authenticated backend proxy routes (`GET /api/v1/incidents/{id}/evidence/{evidence_id}`) with tenant isolation checks. Pre-signed URLs with 15-minute expirations are used for large downloads.
- **Metadata Sanitization:** Uploaded JPEG and PNG files have user/device metadata (Exif, GPS, camera serials) removed at the server boundary before persistence.

---

## 6. End-to-End Operational Lifecycles

### Incident Triage & Verification Lifecycle
```mermaid
stateDiagram-v2
    [*] --> unverified: Citizen Submits Report
    unverified --> under_review: Verifier Begins Review
    under_review --> corroborated: Multiple Sources Corroborate
    under_review --> verified: Verifier Confirms Evidence
    under_review --> rejected: False Alarm / Duplicate
    corroborated --> verified: Additional Proof Established
    corroborated --> rejected: Disproven Upon Investigation
    verified --> [*]: Eligible for Rescue Tasks & Alerts
    rejected --> [*]: Withheld from Public & Rescue Tasks
```

### GeoAlert Notification Delivery Lifecycle
```mermaid
stateDiagram-v2
    [*] --> draft: Operator Creates Draft (Corroborated/Verified Incident Only)
    draft --> approved: Coordinator Approves (Two-Person Rule)
    draft --> cancelled: Operator/Coordinator Cancels
    approved --> processing: Dispatch Initiated
    processing --> sent: All Deliveries Succeeded
    processing --> partially_delivered: Some Failures (Retryable or Permanent)
    processing --> failed: All Deliveries Failed
    partially_delivered --> processing: Operator Dispatches Retry (Max 3 Retries)
    failed --> processing: Operator Dispatches Retry (Max 3 Retries)
```

---

## 7. Scaling and Availability Boundaries

- **Stateless Application Workers:** FastAPI instances are completely stateless. All session tokens are HMAC-signed; all coordination locks use PostgreSQL database rows (`scheduler_leases`). This allows seamless horizontal scaling across 2–20+ worker nodes behind a load balancer.
- **Single-Flight Worker Leases:** Long-running provider ingestion jobs acquire database-backed leases with fencing tokens (`scheduler_leases`). Even with multiple application workers, only one instance ingests from USGS, GDACS, or NASA EONET at any given second.
- **Database Read Scaling:** Read-heavy public incident endpoints can scale via PostgreSQL read replicas if traffic exceeds 5,000 queries/second.

---

## 8. Failure Modes and Resilience Strategy

| Failure Scenario | System Response | Recovery Action |
|---|---|---|
| **Database Connection Loss** | `/health/ready` returns 503; API pauses mutations with safe 500 error; connection pool retries with backoff. | Managed database failover to standby replica; application pool reconnects automatically. |
| **External Ingestion Timeout** | Ingestion worker retries with exponential backoff and jitter `[0.8, 1.2]`; failure recorded in `provider_health`. | Worker marks provider degraded; stale events continue serving with explicit `is_stale: true`. |
| **Notification Provider Outage** | Twilio/FCM timeout categorized as retryable failure; alert enters `partially_delivered`. | Operator reviews delivery telemetry in Rescue Dashboard and triggers bounded retry (`POST /alerts/{id}/retry`). |
| **Citizen Mobile Disconnection** | Reports queued in local encrypted storage (`FlutterSecureStorage`); photo uploads saved locally. | `ReportSyncService` detects reconnection, drains queue, and retries photo upload without creating duplicate reports. |
