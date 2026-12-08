# Phase 4: Safe Routing API Contracts

Base prefix: `/api/v1/routing`  
Structured error envelope: `{"error": {"code": str, "message": str, "details": [...] | null}, "meta": {"request_id": str}}`

---

## 1. Provider & Route Endpoints

| Method & Path | Auth / Roles | Request / Params | Response / Status Codes |
| --- | --- | --- | --- |
| `GET /routing/provider` | Public | None | `200` `RoutingProviderStatusEnvelope` (`ready`, `unconfigured`, `unavailable`, attribution, `supports_alternatives`, `supports_avoidance`). |
| `POST /routing/calculate` | Optional (`403` for public/citizen if specifying `rescue_task_id`, `origin_team_id`, or `destination_team_id`) | `RouteCalculateRequest` (origin/dest coords, waypoints `<=5` total, `travel_mode`, `preference`, `avoid_verified_closures`, `include_predicted_flood_zones`, optional IDs) | `200` `RouteCalculationEnvelope` with assessed alternatives, segments, hits, freshness & disclaimer; `422` validation/no route; `429` rate limit (`Retry-After`); `502`/`504` provider errors; `503 routing_not_configured`. |
| `GET /routing/assessments` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | `?rescue_task_id=&limit=20` | `200` `RouteAssessmentListEnvelope` (org-scoped). |
| `GET /routing/assessments/{id}` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Path `id` | `200` `RouteAssessmentEnvelope` or `404` across orgs. |

---

## 2. Road Closures Endpoints

| Method & Path | Auth / Roles | Purpose | Notes |
| --- | --- | --- | --- |
| `GET /routing/closures` | Optional | List non-resolved, unexpired closures | Unauthenticated/citizen requests strictly return `verified` / `corroborated` closures only (`public_only=True`). Authenticated org roles include `unverified` reports within org scope. |
| `POST /routing/closures` | `verifier`, `rescue_operator`, `coordinator`, `administrator` | Report a road closure/obstruction | Starts `unverified` unless actor is `verifier`; audited (`road_closure.created`). |
| `PATCH /routing/closures/{id}/verification` | `verifier` only | Verify, corroborate, or resolve closure | Strict role separation (`403` for operators/coordinators/citizens); audited (`road_closure.verification_changed`). |
