# RESQNET-AI — Data Provenance, AI Boundaries & Intelligence Limitations
**Milestone:** M8 Production Release Engineering  
**Version:** 1.0.0-rc1  
**Classification:** Operational Governance & Algorithmic Transparency  
**Last Updated:** November 2026

---

## 1. Operational Truthfulness & Integrity Mandate

In safety-critical disaster response and geospatial intelligence, algorithmic transparency is paramount. The platform enforces the following core principle:

> **Never fabricate live weather, satellite, AI, or carrier data. Surface data source, freshness, confidence, and uncertainty across all user interfaces and APIs. No area may ever be declared "guaranteed safe" due to low risk scores or missing sensor coverage.**

This document provides an honest, evidence-based disclosure of the data provenance, heuristic models, synthetic fixtures, and integration boundaries present in RESQNET-AI.

---

## 2. External Disaster Feeds vs. Verified Incidents

The platform ingests two fundamentally distinct streams of disaster information:

| Stream | Storage Model | Source Authorities | Verification Status | Operational Use |
|---|---|---|---|---|
| **Official Disaster Events** | `disaster_events`, `event_source_records` | USGS (Earthquakes), GDACS (Multi-hazard), NASA EONET (Fires, Floods, Storms) | Authoritative (Third-Party Sensor Feeds) | Situational awareness, global command map, background context |
| **Citizen Incident Reports** | `incidents`, `incident_evidence` | Crowdsourced citizen submissions via Citizen Mobile App | Starts `unverified`. Transitioned only via human verifier audit. | Tactical rescue dispatch, local triage, verified hazard mapping |

### Safety Invariants:
1. **Submission is Not Confirmation:** A citizen report is an uncorroborated signal. It is never marked `verified` automatically by an algorithm.
2. **Provenance Preservation:** Every external event record retains its upstream source identifier (`usgs:us7000m8v9`, `gdacs:1000234`) and ingestion timestamp in `event_source_records`.
3. **No Mixed State:** In APIs and UI representations, `predicted_risk`, `observed_incident`, and `official_event` are strictly separated.

---

## 3. Risk Engine & AI Scoring: Algorithmic Transparency

### 3.1 Deterministic Heuristic Model (`flood-rules-v0.1`)
- **Classification:** **Deterministic Rule-Based Expert System (Heuristic)**.
- **Explicit Disclosure:** The flood risk engine **is not a trained deep neural network or machine learning model**.
- **Scoring Formula:**
  - Evaluates digital elevation model (DEM) elevation slope.
  - Multiplies cumulative precipitation forecast (Open-Meteo API).
  - Calculates Euclidean distance to nearest known hydrological feature (river/lake).
- **Model Identifier:** Stored and reported explicitly in API outputs as `model_version: "flood-rules-v0.1"`.
- **Limitation:** Does not account for real-time storm drain blockages, localized sump pumps, or soil saturation dynamics.

### 3.2 Bengaluru Urban Risk Polygons
- **Classification:** **Demonstrative Geospatial Synthetic Fixtures**.
- **Boundaries:** The pre-loaded hazard polygons in the Bengaluru demonstration bounding box (`77.45, 12.85` to `77.75, 13.10`) represent simulated flood zones for system testing and operator interface verification.
- **Mandatory Warning:** These polygons **must not be used for real municipal life-safety evacuation routing or civil defense operations** without calibration against calibrated hydrodynamic LiDAR models.

---

## 4. Satellite Earth Observation & Geospatial Boundaries

### 4.1 Copernicus Dataspace Ecosystem (CDSE) / Sentinel STAC
- **Capabilities Implemented:**
  - STAC catalog search and scene metadata filtering (Sentinel-1 SAR and Sentinel-2 MSI).
  - Spatial intersecting of bounding boxes against scene footprints.
  - Cloud cover filtering and orbit direction categorization.
- **Operational Boundary:**
  - Actual raster imagery download and processing requires valid CDSE client credentials (`RESQNET_CDSE_CLIENT_ID` / `RESQNET_CDSE_CLIENT_SECRET`).
  - When credentials are not provisioned, the backend gracefully flags satellite feeds as `UNVERIFIED_PENDING_CREDENTIALS` and falls back to simulated/cached scenes.

### 4.2 Synthetic GeoTIFFs & Platform Independence
- **Classification:** **Synthetic Test Fixtures**.
- **Environment Compatibility:** On development machines or Windows environments where native GDAL/Rasterio C-libraries are restricted by OS Application Control, test suites utilize synthetic GeoTIFF arrays.
- **Integrity Rule:** Synthetic GeoTIFF tests must never be reported as live satellite sensor downlinks.

---

## 5. Emergency Alerts & Carrier Notification Boundaries

### 5.1 Fenced Delivery Architecture
To prevent accidental broadcast of test disasters to real citizens:
- **Twilio SMS & SendGrid:** Disabled in test and development modes.
- **Firebase Cloud Messaging (FCM):** Disabled in test and development modes.
- **Simulation Fences:** Any alert or incident flagged with `is_simulation: true` is intercepted by `backend/app/notifications/providers.py` and recorded to `alert_delivery_attempts` with `status: "simulated_success"`. **No external network packets are dispatched.**

### 5.2 Carrier Unverified Marker
In environments without signed operational carrier SLAs, notification delivery statuses are displayed in operator consoles with the badge `CARRIER UNVERIFIED / SANDBOX`.

---

## 6. Uncertainty & Freshness Guarantees

All client surfaces adhere to the following display contracts:
1. **Timestamp Freshness:** Weather and sensor observations display explicit "Last updated X minutes ago" timestamps.
2. **Missing Data Handling:** If Open-Meteo or USGS feeds are unreachable, the UI displays a yellow `DATA STALE` or `FEED OFFLINE` indicator rather than interpolating or inventing false readings.
3. **Absence of Risk != Guarantee of Safety:** The absence of a reported incident or high risk score in a grid cell is labeled `NO CURRENT REPORTS (UNVERIFIED)`, never `SAFE ZONE`.
