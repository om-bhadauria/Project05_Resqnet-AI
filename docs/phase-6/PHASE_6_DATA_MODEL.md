# RESQNET-AI — Phase 6 Data Model & Contracts

## 1. Database Schema (`20261206_0016_shelters_safe_zones.py`)

Migration `20261206_0016` descends directly from `20261206_0015` (preserving all prior Phases 1–5 tables) and supports both SQLite (`batch_alter_table`) and PostgreSQL with full `upgrade()` and `downgrade()` support.

### 1.1 Table `shelters_safe_zones`

| Column | Type | Constraints / Default | Purpose |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | `PK` | Server-generated UUID |
| `organization_id` | `String(36)` | `FK -> organizations.id`, indexed, not null | Multi-tenant organizational ownership |
| `external_source_id` | `String(120)` | Nullable, partial unique `(organization_id, external_source_id)` when not null | Idempotent external registry deduplication |
| `location_kind` | `String(20)` | Indexed, not null (`"shelter"` \| `"safe_zone"`) | Enforces structural distinction between shelters and safe zones |
| `facility_type` | `String(48)` | Indexed, not null | Specific facility category |
| `name` | `String(200)` | Not null | Display name |
| `description` | `Text` | Nullable | Optional descriptive context |
| `address_line`, `city`, `region_or_state`, `postal_code`, `country` | `String` | Nullable | Optional street/municipality fields |
| `latitude`, `longitude` | `Float` | Not null | Validated finite WGS84 coordinates |
| `public_contact` | `String(160)` | Nullable | Public-facing phone/contact string |
| `internal_operational_note` | `Text` | Nullable | **Redacted** from public/citizen responses |
| `operational_status` | `String(32)` | Indexed, default `"unknown"` | Independent operational availability state |
| `verification_status` | `String(32)` | Indexed, default `"unverified"` | Independent verification lifecycle state |
| `verification_notes` | `Text` | Nullable | Verifier decision note |
| `physical_safety_assessed` | `Boolean` | Default `False`, not null | Explicit structural/physical assessment flag (independent of Flood Risk) |
| `physical_safety_note` | `Text` | Nullable | Verifier note describing structural safety evidence |
| `essential_capabilities` | `JSON` | Not null, default `{}` | Quad-state dictionary of all 14 canonical services & accessibility features |
| `provenance_source` | `String(48)` | Default `"manual_operator_entry"` | Origin class (`official_registry_import`, `manual_operator_entry`, `partner_shelter_feed`, `seeded_demo`) |
| `source_name`, `source_reference` | `String` | Nullable | Attribution and external reference |
| `verified_by_user_id` | `String(36)` | Nullable | Audit link to verifier account |
| `verified_at`, `last_status_updated_at` | `DateTime(tz=True)` | Nullable | Server UTC timestamps |
| `is_demo` | `Boolean` | Default `False`, not null, indexed | Separates simulated fixtures from real shelters |
| `created_at`, `updated_at` | `DateTime(tz=True)` | Not null | Server-managed UTC timestamps |

### 1.2 Table `shelter_capacity_observations`

| Column | Type | Constraints / Default | Purpose |
| :--- | :--- | :--- | :--- |
| `id` | `String(36)` | `PK` | Observation UUID |
| `shelter_id` | `String(36)` | `FK -> shelters_safe_zones.id (ON DELETE CASCADE)`, indexed | Target shelter/safe zone |
| `total_capacity` | `Integer` | Nullable | Total stated spots (`null` = unknown) |
| `current_occupancy` | `Integer` | Nullable | Current headcount (`null` = unknown) |
| `available_capacity` | `Integer` | Nullable | Available spots (`null` = unknown; distinct from `0`) |
| `operational_status_snapshot` | `String(32)` | Default `"unknown"` | Snapshot of operational state at observation time |
| `capacity_verification_status` | `String(32)` | Default `"unverified"` | `unverified`, `verified`, `stale`, `unavailable` |
| `provenance_source`, `source_name`, `notes` | `String/Text` | Nullable | Reporting provenance |
| `observed_at`, `expires_at`, `verified_at` | `DateTime(tz=True)` | Nullable | Freshness & verification timestamps |
| `reported_by_user_id`, `verified_by_user_id` | `String(36)` | Nullable | Audit actors |
| `verification_notes` | `Text` | Nullable | Verifier note on capacity audit |
| `is_demo` | `Boolean` | Default `False`, not null | Fixture segregation flag |
| `created_at` | `DateTime(tz=True)` | Not null | Server insertion timestamp |

### 1.3 Extension to `rescue_tasks`

- Added nullable column `rescue_tasks.destination_shelter_id` (`String(36)`, `FK -> shelters_safe_zones.id`, `ON DELETE SET NULL`, `use_alter=True`, indexed) to record advisory destination references without coupling task dispatch status.

## 2. Canonical Cross-Client Contracts (`shared/contracts/`)

- `shared/contracts/shelter.v1.json`: Defines canonical enums (`location_kind`, `facility_type`, `operational_status`, `verification_status`, `capacity_verification_status`, `capability_state`, `essential_capability_keys`) and guarantees missing occupancy/capacity stays `null` (`"Unknown"`), distinct from `0`.
- `shared/contracts/route.v1.json`: Extended `destination_type` enum to include `"safe_zone"` alongside existing `"shelter"`, `"hospital"`, `"incident"`, `"custom"`.
