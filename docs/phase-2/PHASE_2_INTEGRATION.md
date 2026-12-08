# PHASE 2 — CROSS-PHASE INTEGRATION CONTRACTS

Phase 2 integrates cleanly with every adjacent RESQNET-AI module without rewriting or coupling downstream decision engines:

1. **Phase 1 (Data Sources & Ingestion):** Consumes canonical `events` (`gdacs`, `eonet`, `usgs`) and `list_sources()` metadata while preserving source provenance and never auto-promoting ingested events to verified operational incidents.
2. **Phase 3 (Rescue Coordination):** Flood assessments inform situation awareness without automatically creating `RescueTaskModel` rows, changing task priority, or dispatching teams.
3. **Phase 4 (Safe Routing):** [routing/service.py](file:///e:/project/RESQNET-AI/backend/app/routing/service.py) queries persisted `FloodRiskAssessmentModel` rows within corridor proximity (`predicted_flood_risk` segment category in `routing/methodology.py`), keeping stale/absent data explicit and keeping predicted flood risk separate from verified road closures.
4. **Phase 5 (Hospitals & Medical):** Flood intelligence remains purely contextual hazard information alongside facility operational status and capacity; low flood risk never implies hospital readiness.
5. **Phase 6 (Shelters & Safe Zones):** [shelters/repository.py](file:///e:/project/RESQNET-AI/backend/app/shelters/repository.py) reuses `area_key_for`, `FloodRepository`, `FloodRiskAssessment`, and `FloodIntelligenceService` to surface `ShelterFloodRiskSummary` and `ShelterFloodRiskDetail` (`persisted_assessment` + `live_assessment`) while explicitly keeping `physical_safety_verified=False` decoupled from low flood risk.
6. **Phase 7 (Emergency Resources):** Flood intelligence stays read-only situational context and never reserves, allocates, or dispatches emergency supplies automatically.
