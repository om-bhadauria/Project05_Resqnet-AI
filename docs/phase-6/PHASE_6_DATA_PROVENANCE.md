# RESQNET-AI — Phase 6 Data Provenance & Capacity Freshness Methodology

## 1. Provenance Taxonomy

Every shelter/safe-zone record and every immutable capacity observation records explicit provenance metadata:

- `provenance_source`:
  - `official_registry_import`: Imported or transcribed from an official government / NDMA / municipal registry.
  - `manual_operator_entry`: Entered manually by an authorized rescue operator, coordinator, or administrator.
  - `partner_shelter_feed`: Supplied from an external partner feed (no live external provider is fabricated in this phase).
  - `seeded_demo`: Local Phase 6 demonstration fixtures (`is_demo=True`), clearly badged across backend API responses and all Web / Rescue / Mobile interfaces.
- Supporting attribution fields: `source_name`, `source_reference`, `observed_at` (UTC), `expires_at` (UTC), and server audit trail records (`AuditEventModel` entity type `"shelter_safe_zone"`).

## 2. Capacity Freshness & Staleness Rules (`repository._compute_capacity_freshness`)

Capacity and occupancy snapshots are never mutated in place; each update appends a new `ShelterCapacityObservationModel` row so historical trends and verifier audits remain intact.

Freshness is computed server-side at read time against current UTC (`datetime.now(timezone.utc)`):

1. **No Observation / Unavailable Status (`capacity_verification_status == "unavailable"` or `observed_at is None`)**:
   - `freshness = "unknown"`, `is_stale = True`.
2. **Stale / Expired Observation**:
   - Marked stale (`freshness = "stale"`, `is_stale = True`) if ANY of:
     - `capacity_verification_status == "stale"`
     - `expires_at` is set and `expires_at <= now`
     - Observation age exceeds **6 hours** (`(now - observed_at) > timedelta(hours=6)`).
3. **Current Observation**:
   - Otherwise `freshness = "current"` and `is_stale = False`, while retaining separate `capacity_verification_status` (`verified` vs `unverified`) so fresh unverified operator reports remain visually distinct from verifier-audited counts.

## 3. Honesty Guarantee for Missing Counts (`null` vs `0`)

- Missing `total_capacity`, `current_occupancy`, or `available_capacity` values remain `None` / JSON `null` in PostgreSQL/SQLite storage, Pydantic models, TypeScript UI helpers (`"Unknown"`), and Flutter widgets (`"Unknown"`).
- Partial inputs are accepted cleanly without inventing totals (for example, recording `total_capacity=100` with `current_occupancy=null`), whereas `available_capacity=0` is preserved verbatim as `"0"` to truthfully indicate a full location rather than missing telemetry.
