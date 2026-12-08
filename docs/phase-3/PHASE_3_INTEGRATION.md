# Phase 3: Cross-Phase Integration Verification (Phases 1–7)

---

## 1. Phase-by-Phase Integration Matrix

| Linked Phase | Integration Surface | Verified Contract & Behavior |
| --- | --- | --- |
| **Phase 1 — Incident Reporting & Verification** | `IncidentModel` (`incidents.id`), `isRescueEligible` (`corroborated`/`verified`), `GET /incidents/{id}/timeline` | Tasks require an existing same-org corroborated or verified incident (`409` on unverified/rejected; `404` across orgs). Audit events emit `entity_type = "rescue_task"` visible in operator incident timelines (`filterTimelineEvents` fix verified in `rescueCoordination.test.mjs`). |
| **Phase 2 — Flood Intelligence** | `IncidentModel.estimated_risk`, prioritization inputs | `compute_task_priority()` incorporates recorded incident risk tier (`high`/`elevated`/`lower`/`unknown`) transparently without treating `lower`/`unknown` as safe. |
| **Phase 4 — Safe Routing & Main Web Projection** | `GET /api/v1/rescue-tasks/public-summary`, `IncidentsPage.tsx` (`apps/main-web`), `RouteEvaluationRequest` | Public website consumes read-only redacted totals via `formatRescueSummaryMetrics` with strict roster/PII redaction and `"No real dispatch"` disclaimer; route evaluation optionally links `rescue_task_id`. |
| **Phase 5 — Hospitals & Medical Readiness** | `RescueTaskModel.destination_facility_id`, `PATCH /rescue-tasks/{task_id}/facility` | Operators/coordinators can link or clear an organization-visible verified `MedicalFacilityModel` as an advisory medical destination without altering task status or dispatching external transport (`409` on optimistic version conflict). |
| **Phase 6 — Shelters & Safe Zones** | `RescueTaskModel.destination_shelter_id`, `PATCH /rescue-tasks/{task_id}/shelter` | Operators/coordinators can link or clear an eligible `ShelterSafeZoneModel` as an advisory shelter destination with full `audit_events` tracking and optimistic version check. |
| **Phase 7 — Emergency Resources Management** | `ResourceRequestModel.rescue_task_id` / `rescue_team_id`, `COORDINATOR_ROLES` | Emergency resource requests/allocations reference `rescue_task_id` and `rescue_team_id` within `organization_id` scope; operator consoles render Phase 7 workflows cleanly alongside Phase 3 coordination. |

---

## 2. Role Boundaries Across Phases

- **Incident Verification vs Coordination:** Only `verifier` executes verification decisions (`POST /incidents/{id}/verification`); `rescue_operator`, `coordinator`, and `administrator` read the review queue and manage rescue coordination.
- **Main Web vs Rescue Dashboard Boundary:** Citizen/public users on `apps/main-web` see only redacted coordination counts (`IncidentsPage.tsx`); `Rescue Teams` remains disabled in `apps/main-web` ([nav.ts](file:///E:/project/RESQNET-AI/apps/main-web/src/lib/nav.ts#L221-L226)), concentrating dispatch UI inside [RescueCoordinationPanel.tsx](file:///E:/project/RESQNET-AI/apps/rescue-dashboard/src/components/RescueCoordinationPanel.tsx).
