# PHASE 7 — INVENTORY & FULFILLMENT LIFECYCLE

## Quantity Accounting Invariants

1. **Unknown vs. Zero:** Missing observations (`total_recorded_quantity=None`, `available_quantity=None`) stay `NULL` in PostgreSQL/SQLite and render as `Unknown` across API disclosures and both React dashboards. They are never coerced to `0`.
2. **Partitioned Buckets:** Every lot maintains separate counters:
   - `available_quantity`: currently reservable usable stock (`>= 0`, never negative).
   - `reserved_quantity`: held against active `ResourceAllocationModel` rows.
   - `dispatched_quantity`: stock that left storage in an active `dispatched` or `in_transit` transfer.
   - `delivered_quantity`: cumulative delivered good stock.
   - `damaged_quantity`: isolated unusable/damaged units (either marked in storage or damaged in transit).
   - `expired_quantity`: isolated expired units.
3. **Expiry Governance:** Resources with `expiry_applicable=False` (e.g., generators, pumps, tools) reject any `expiry_date` with HTTP `422`. Expiring lots with `expiry_date <= now` are flagged `is_expired=True` and blocked from allocation (`409`).

## Concurrency Control & Atomic State Transitions

- Every allocation (`allocate_stock`), reservation release (`release_allocation`), manual adjustment (`adjust_inventory`), dispatch (`dispatch_allocation`), and delivery confirmation (`confirm_delivery`) executes an atomic SQL `UPDATE resource_inventory_items ... WHERE id = :id AND organization_id = :org AND version = :expected [AND bucket >= :qty] SET ..., version = version + 1`.
- If `rowcount != 1` (concurrent modification, stale `expected_inventory_version`, or insufficient available/reserved stock), the operation raises `ResourceWorkflowError` (`HTTP 409 Conflict`), leaving balances untouched.
- Both `POST /api/v1/resources/requests` and `POST /api/v1/resources/requests/{id}/allocations` enforce composite unique `(organization_id, idempotency_key)` constraints so network retries return the existing entity idempotently.

## Seven Strictly Separated Operational Stages

```
[1. Requested] --> [2. Approved / Partially Approved] --> [3. Allocated (Reserved)]
                                                                   |
   [7. Delivery Verified] <-- [6. Delivered] <-- [5. In Transit] <-- [4. Dispatched]
```

- **Allocated != Dispatched:** Reserving stock increments `reserved_quantity` and creates an `allocated` record; stock has not left the depot.
- **Dispatched != Delivered:** Dispatching decrements `reserved_quantity`, increments `dispatched_quantity`, and creates a `ResourceDispatchModel` (`dispatched` / `in_transit`).
- **Delivered != Delivery Verified:** An operator/receiver logs arrival (`delivered_quantity`, `damaged_in_transit_quantity`, and automatic `shortage_quantity`), moving state to `delivered`. Only a `verifier` role can confirm independent physical receipt (`delivery_verified`), incrementing `verified_delivered_quantity`.
