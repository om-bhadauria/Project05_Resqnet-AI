# PHASE 6 — AUDIT: SHELTERS & SAFE ZONES

Date: 2026-12-07
Repository: `E:\project\RESQNET-AI`
Starting HEAD: `728c82c0852315d66199602d760eb4d0151fde0b`
Verified Single Alembic Head: `20261206_0015` (`backend/migrations/versions/20261206_0015_hospitals_medical.py`)

---

## 1. Repository & Git Baseline Audit

- `git rev-parse HEAD` confirmed at `728c82c0852315d66199602d760eb4d0151fde0b`.
- `git diff --cached --name-only` is empty (zero staged files).
- `git status --short` preserves all existing Phases 2–5 working-tree changes, `.env.example`, `dist-globe/*` (`index-Bu-9MFQH.js`), and the diagnostic untracked scripts/reports.
- `F:\RESQNET-DATA`, `.env`, and production Supabase remain untouched.

---

## 2. Reusable Platform Infrastructure Discovered

| Layer | Existing Component | Reuse in Phase 6 |
|---|---|---|
| Core Models & Migration Chain | `backend/app/core/models.py`, Alembic head `20261206_0015` | Chain `20261206_0016` onto `20261206_0015`; add `shelters_safe_zones`, `shelter_capacity_observations`, nullable `rescue_tasks.destination_shelter_id` |
| Geospatial Helpers | `backend/app/core/geo.py` (`haversine_km`, `parse_bbox`) | Great-circle straight-line km ranking and coordinate validation |
| Flood Intelligence (Phase 2) | `FloodIntelligenceService.assess_area`, `FloodRepository`, `area_key_for` | Compute / attach contextual flood-risk assessment, confidence, freshness, missing inputs, and limitations directly without building a parallel flood engine |
| Safe Routing (Phase 4) | `SafeRoutingService._resolve_endpoints`, `DestinationType` (`"shelter"`, plus adding `"safe_zone"`) | Server-side coordinate resolution for `destination_shelter_id` with org isolation, rejected-destination denial, disabled-provider safety, and zero auto-dispatch |
| Rescue Coordination (Phase 3) | `RescueTaskModel`, `RescueRepository`, `PATCH /rescue-tasks/{id}/facility` pattern | Add advisory `destination_shelter_id` association (`PATCH /rescue-tasks/{id}/shelter`) with optimistic lock and `AuditEventModel` |
| Auth & RBAC | `backend/app/api/dependencies.py` (`get_current_user_optional`, `require_roles`), `AuditEventModel` | Enforce role boundaries (`citizen`, `verifier`, `rescue_operator`, `coordinator`, `administrator`), cross-org `404` IDOR isolation, public redaction, and audit logging |
| Main Web | `apps/main-web/src/lib/nav.ts` (disabled `"shelters"` slot), `RootApp.tsx`, `HospitalsPage.tsx` pattern | Enable `/shelters` workspace reusing `SharedMap` and design-system tokens |
| Shared Map | `packages/web-geospatial/src/components/SharedMap.tsx` | Add distinct shelter vs safe-zone overlays (`ShelterMarkerOverlay`) distinguishing category, verified vs unverified, and operational vs unavailable without implying physical safety via green flood-low coloring |
| Rescue Dashboard | `apps/rescue-dashboard/src/components/Intelligence.tsx` (`#intel-shelters`, `#intel-safe-zones`), `rescueState.ts` (`buildKpis` `shelters`), `OperationsView.tsx` | Replace unavailable shelter/safe-zone disclosures honestly, rank nearby verified/scoped destinations, inspect flood-risk context, invoke Safe Routing, and link advisory destinations to tasks |
| Flutter Citizen App | `apps/citizen-mobile/lib/` (`AppShell`, `HomeScreen`, `EmergencyInfoScreen`, `ApiClient`) | Support a minimal read-only public verified Shelters & Safe Zones screen (`SheltersScreen` + `ShelterReadRepository`) without automatic location sharing or citizen tracking |

---

## 3. Gaps Identified

1. **No canonical shelter or safe-zone domain tables or migrations:** No schema stores shelter vs safe-zone distinctions, tri/quad-state essential capabilities (`available`, `unavailable`, `unknown`, `not_applicable`), or timestamped occupancy/capacity observations (`total_capacity`, `current_occupancy`, `available_capacity`).
2. **No shelter verification or flood-context link:** Shelters and safe zones need an independent verification lifecycle (`unverified`, `pending_verification`, `verified`, `rejected`, `needs_reverification`), independent capacity verification (`unverified`, `verified`, `stale`, `unavailable`), independent operational status (`operational`, `limited_capacity`, `temporarily_unavailable`, `closed`, `unknown`), AND contextual Phase 2 Flood Intelligence integration that never equates low modelled flood risk with physical safety.
3. **Safe Routing (`Phase 4`) supports `"shelter"` enum string only:** `RouteCalculateRequest` lacks `destination_shelter_id` and `"safe_zone"` destination type.
4. **Rescue Coordination (`Phase 3`) lacks advisory shelter/safe-zone linking:** `RescueTaskModel` lacks `destination_shelter_id`.
5. **UI Placeholders Still Unavailable:**
   - `apps/main-web/src/lib/nav.ts` leaves `"shelters"` disabled (`path: ""`).
   - `apps/rescue-dashboard/src/components/Intelligence.tsx` (`#intel-shelters`, `#intel-safe-zones`) and `rescueState.ts` (`buildKpis` `"shelters"`) display `"UNAVAILABLE"`.
   - `apps/citizen-mobile` has no verified public shelter discovery view.

---

## 4. Safety, Security & Migration Risks

- **Zero vs Unknown Confusion:** Missing capacity/occupancy MUST stay `null` / `"Unknown"` — NEVER `0`; `available_capacity` MUST NOT be inferred when either `total_capacity` or `current_occupancy` is missing, and when both exist (`available_capacity` provided alongside `total_capacity` and `current_occupancy`), consistency (`current_occupancy <= total_capacity`, `available_capacity == total_capacity - current_occupancy`) must be strictly validated.
- **Safety Misattribution:** A low flood risk score MUST NEVER automatically verify a shelter, promote a shelter to a safe zone, or display reassuring "SAFE" badges when terrain DEM/satellite/weather evidence is missing or stale.
- **Public Exposure / IDOR:** Public/citizen APIs & Flutter must expose ONLY `verification_status == "verified"` non-rejected locations, withholding internal notes, private operator contacts, and unverified occupancy numbers (`404` on cross-org or public unverified access).
- **Migration Risk:** Must preserve Phase 5 `20261206_0015` cleanly; chain `20261206_0016` strictly with `down_revision = "20261206_0015"` and test reversibility on disposable SQLite only.
