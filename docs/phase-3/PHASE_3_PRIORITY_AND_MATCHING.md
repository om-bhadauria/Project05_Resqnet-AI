# Phase 3: Explainable Task Prioritization & Advisory Team Matching

**Source Modules:** [prioritization.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/prioritization.py) | [matching.py](file:///E:/project/RESQNET-AI/backend/app/rescue_coordination/matching.py)

---

## 1. Rule-Based Priority Scoring (`phase3-rule-priority-v1`)

`compute_task_priority()` derives a deterministic bounded score (`0–100`) strictly from stored incident facts:

| Input Signal | Contribution | Source / Rule |
| --- | --- | --- |
| `incident.estimated_risk` | `high`: +40, `elevated`: +25, `lower`: +10, `unknown`: +5 | Uses stored risk classification without assuming safety from low/missing values |
| `incident.verification_status` | `verified`: +25, `corroborated`: +15 | Only corroborated/verified incidents can spawn rescue tasks |
| `incident.category` | Flood/Flash Flood/Medical Emergency/Structural Collapse: +14..15; Landslide: +12; Waterlogging: +10; Other: +5 | Hazard weight mapping (`CATEGORY_WEIGHTS`) |
| Elapsed age (`reported_at` UTC) | `>=12h`: +10, `>=4h`: +6, `>=1h`: +3, `<1h`: +1 | Prevents aging incidents from starving |
| Unassigned starvation guard | +5 when `active_task_count == 0` | Boosts incidents lacking any active coordination task |

- **Priority Bands:** `>= 75` → `critical`, `>= 55` → `high`, `>= 30` → `medium`, `< 30` → `low`.
- **Explainability:** Each task persists `priority_score` and `priority_factors` JSON (`method_version`, raw factor breakdown, and `suggested_priority`).
- **Human Override Authority:** Operators/coordinators/administrators may override priority at any non-terminal stage via `PATCH /rescue-tasks/{task_id}/priority` with an audited reason (`priority_override_reason`, `priority_overridden_by`, `audit_events` action `rescue_task.priority_overridden`).

---

## 2. Advisory Decision-Support Team Matching

`advisory_team_matches()` evaluates all organization teams to provide transparent, non-autonomous ranking:

1. **Availability Weight (`AVAILABILITY_SCORES`):**
   - `available` → `+50` (`eligible = True`)
   - `monitoring` → `+15` (`eligible = False`, informational only)
   - `busy` / `assigned` / `en_route` / `on_scene` / `unavailable` / `offline` → `-80` to `-100`
2. **Capability & Specialization Keyword Fit (`+25`):** Matches normalized tokens from team `capability`, `specialization`, and `capabilities` list against `CATEGORY_KEYWORDS` for the incident hazard.
3. **Workload Balance:** `0` active tasks (`+15`), `1` active task (`0`), `>= 2` active tasks (`-20`).
4. **Honest Straight-Line Distance (`0–20` bonus):** Computed via `app.core.geo.haversine_km` **only when both the team and incident have valid WGS84 coordinates**. When absent, `straight_line_distance_km` is `null` and `missing_factors` explains why.
5. **Deterministic Ordering:** `(not eligible, -score, straight_line_distance_km is None, straight_line_distance_km or 0.0, team.name.lower())`.

### Non-Fabrication & Decision-Support Disclaimer
Every `advisory-matches` response includes `distance_basis = "straight_line_km (not road route or verified ETA)"` and an explicit disclaimer stating that rankings do not reflect road closures, live team GPS positions, or verified travel ETAs, and never dispatch teams automatically.
