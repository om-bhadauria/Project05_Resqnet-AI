# RESQNET-AI — Phase 6 Safety & Risk Separation Methodology

## 1. Strict Non-Equivalence Principles

RESQNET-AI Phase 6 enforces strict separation across four independent safety/readiness dimensions:

1. **Location Classification (`location_kind`)**: `"shelter"` (indoor/camp housing) is never silently relabelled as `"safe_zone"` (open/assembly ground) or vice versa.
2. **Registry Verification (`verification_status` & `physical_safety_assessed`)**: Reflects human authority verification of location identity, coordinates, and optional structural/physical inspection (`physical_safety_assessed`, `physical_safety_note`).
3. **Operational & Service Readiness (`operational_status` + `essential_capabilities`)**: Operational availability and all 14 essential/accessibility attributes (`available`, `unavailable`, `unknown`, `not_applicable`) remain independent of verification history and flood risk.
4. **Modelled Flood Risk Context (`flood_risk_context` via Phase 2 `FloodIntelligenceService`)**: Contextual environmental indicator derived from historical/live Flood Intelligence inputs (`rain_*`, `soil_moisture`, `satellite_water_fraction`, `incident_density`).

## 2. Explicit Safeguards Against False Reassurance

- **Low Modelled Flood Risk Never Certifies Physical Safety**:
  - `FloodRiskSummary.physical_safety_verified` is computed solely from the location's explicit `physical_safety_assessed` audit flag — **never** from `risk_level == "low"` or `"moderate"`.
  - When a shelter is evaluated by `/api/v1/shelters/{id}/flood-risk` or listed with `"low"` flood risk, it retains `verification_status="pending_verification"` and `physical_safety_assessed=False` until a human `verifier` explicitly records verification.
  - Missing Flood Intelligence inputs (`missing_inputs`) remain visibly listed alongside confidence levels and limitations; missing or stale environmental data never turns into a green/safe clearance badge.
- **No Unverified Capacity Guarantees**:
  - No UI client displays "guaranteed space" or auto-reserves spots when calculating routes or associating shelters with rescue tasks.
- **Advisory Distance & Routing Transparency**:
  - Client proximity sorting computes only approximate straight-line WGS84 distance (explicitly labelled `"straight-line km"`), never disguised as driving distance.
  - Safe Route calculations against `destination_shelter_id` evaluate road segments against verified closures, reported obstructions, and flood predictions without certifying route passability or triggering downstream dispatch/alerts.
- **Citizen Client Safety Boundary**:
  - Citizens view only authority-verified shelters and safe zones with qualified `"Unknown"` capacity badges, flood-risk safety limitation notices, and zero real-time personal GPS tracking.
