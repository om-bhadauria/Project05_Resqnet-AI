# Phase 3: Explainable Task Prioritization & Advisory Team Matching

## 1. Explainable Rule-Based Prioritization (`prioritization.py`)
`compute_task_priority()` derives a deterministic score (`0–100`) and `suggested_priority` strictly from recorded incident fields without fabricating missing inputs:

| Signal | Points | Notes |
| --- | --- | --- |
| Incident `estimated_risk` | `high` +40, `elevated` +25, `lower` +10, `unknown` +5 | Uses recorded risk only |
| Incident `verification_status` | `verified` +25, `corroborated` +15 | Unverified/rejected blocked from task creation |
| Hazard `category` | Flood/Flash Flood/Medical/Collapse +14..15, Landslide +12, Waterlogging +10, Other +5 | Domain hazard table |
| Incident age (`reported_at`) | `>=12h` +10, `>=4h` +6, `>=1h` +3, `<1h` +1 | UTC elapsed hours |
| Unassigned boost | +5 if `active_task_count == 0` | Avoids starvation |

- Mapping: `>=75` `critical`, `>=55` `high`, `>=30` `medium`, `<30` `low`.
- Operators can manually override priority (`PATCH /rescue-tasks/{task_id}/priority`) with a mandatory reason logged to `audit_events`.

---

## 2. Advisory Team Matching (`matching.py`)
`advisory_team_matches()` ranks organization teams as **decision-support only**:
- Evaluates: availability (`+50` available), capability/specialization keyword match (`+25`), current workload (`+15` idle, `-20` for >=2 active tasks), and WGS84 great-circle straight-line distance (`haversine_km`) **only when both team and incident store valid coordinates**.
- **Explicit Honesty & Safety**:
  - `straight_line_distance_km` is explicitly tagged `"straight_line_km (not road route or verified ETA)"` and set to `null` with `missing_factors` when coordinates are missing.
  - Never fabricates live team GPS positions, travel times, flood road closures, or autonomous dispatches; human confirmation is always required.
