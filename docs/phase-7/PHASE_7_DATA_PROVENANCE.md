# PHASE 7 — DATA PROVENANCE & FRESHNESS

## Provenance Classification

Every catalog resource, storage location, inventory observation, and stock movement records `provenance_source`, optional `source_name` / `source_reference`, `observed_at` (UTC), and `is_demo` (boolean):

- `official_registry_import` — structured organizational/registry import.
- `manual_operator_entry` — field or depot count entered by an authorized operator/coordinator.
- `partner_inventory_feed` — authorized partner inventory feed (reserved for future connected integrations; never fabricated locally).
- `seeded_demo` — synthetic demonstration data (`is_demo=True`), clearly labeled `DEMO` across API responses and both UIs.

## Recorded Stock vs. Verified Stock

- All new stock observations (`POST /api/v1/resources/inventory/observations`) start in `verification_status="unverified"` regardless of reporter role.
- Only `verifier` accounts may transition storage locations (`PATCH .../storage-locations/{id}/verification`) or stock observations (`PATCH .../inventory/{id}/verification`) or receipt verification (`PATCH .../dispatches/{id}/verify-delivery`) to `verified`.
- Re-observing an inventory lot resets `verification_status` back to `"unverified"` and clears prior `verified_at` / `verified_by_user_id`.

## Freshness & Unknown Semantics

- Freshness evaluates against `expires_observation_at` (if provided) or a 12-hour (`STOCK_STALE_HOURS = 12`) observation window: `current`, `stale`, or `unknown` (if `observed_at` is `None` or stock status is `unavailable`).
- Unknown counts stay `None` (`NULL`) and are explicitly disclosed (`"Available stock quantity is unknown (never coerced to zero)."`), while explicit `0` counts are disclosed as `"Available usable stock is explicitly zero (0)."`
- Monitoring (`GET /api/v1/resources/monitoring`) exposes `notification_status_note` explicitly disclosing whether external alert providers are connected so dashboards never falsely claim external alerts were dispatched.
