# PHASE 2 — RBAC, SECURITY & ALERT GOVERNANCE

## Role Separation & Endpoint Enforcement

| Action / Endpoint | Unauth | `citizen` | `verifier` | `rescue_operator` | `coordinator` | `administrator` |
| --- | --- | --- | --- | --- | --- | --- |
| Public read (`overview`, `zones`, `assess`, `assessments`, `history`, `sources`) | Yes | Yes | Yes | Yes | Yes | Yes |
| Persist assessment snapshot (`POST /flood/assessments`) | 401 | 403 | 201 | 201 | 201 | 201 |
| Evaluate threshold / create advisory alert draft (`POST /flood/alerts/evaluate`) | 401 | 403 | 403 | 200 | 200 | 200 |

## Alert Governance & Fencing
1. **Risk != Confirmation:** Heuristic scores alone never confirm flooding and never send emergency SMS, push, or webhook notifications (`auto_dispatched=False`, `ALERT_DELIVERY_MODE=disabled`).
2. **Threshold & Confidence Gate:** `high_threshold_crossed` / `critical_threshold_crossed` require `confidence_score >= min_confidence` (`0.45`), otherwise `suppressed_low_confidence`.
3. **Human Corroboration Gate (`409 Conflict` / `404 Not Found`):** Creating an operational draft alert (`create_draft=True`) requires an explicit `supporting_incident_id` belonging to `actor.organization_id` (`404` on cross-org IDOR) that has reached `corroborated` or `verified` (`409` on `unverified`, `under_review`, or `rejected`).
4. **Deduplication & Audit Trail:** `RESQNET_FLOOD_ALERT_DEDUPE_MINUTES=60` suppresses duplicate draft generation; every evaluation and assessment write emits an `AuditEventModel` row (`flood.alert_evaluated`, `flood.assessment_recorded`).

## Input, Privacy & Provider Error Safety
- Strict Pydantic models (`extra="forbid"`), bounded `bbox` (`InvalidFloodQueryError` -> `422`), WGS84 bounds, rate limiting on `/flood/assess` (`30/60s` -> `429`), and explicit exclusion of raw provider error traces or reporter PII in public read projections.
