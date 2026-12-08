# PHASE 5 — DATA MODEL & REVERSIBLE MIGRATION

Revision: `20261206_0015` (`backend/migrations/versions/20261206_0015_hospitals_medical.py`)
Revises: `20261206_0014` (`backend/migrations/versions/20261206_0014_safe_routing.py`)
Shared Contract: `shared/contracts/facility.v1.json`

---

## 1. Tables Introduced / Extended

### 1.1 `medical_facilities` (`MedicalFacilityModel`)

| Column | Type | Nullable | Default / Notes |
|---|---|---|---|
| `id` | `String(36)` | No | Primary Key (`new_id`) |
| `organization_id` | `String(36)` | No | FK -> `organizations.id`, indexed |
| `external_source_id` | `String(160)` | Yes | Unique per `organization_id` (`uq_medical_facilities_org_ext_id`) |
| `name` | `String(200)` | No | Facility display name |
| `facility_type` | `String(48)` | No | `hospital`, `clinic`, `trauma_center`, `field_hospital`, `medical_supply_hub`, `other` |
| `address_line`, `city`, `region_or_state`, `postal_code`, `country` | `String` | Yes | Location metadata |
| `latitude`, `longitude` | `Float` | No | Finite WGS84 coordinates |
| `operational_status` | `String(32)` | No | `operational`, `limited`, `temporarily_unavailable`, `closed`, `unknown` |
| `emergency_department_status` | `String(32)` | No | `available`, `limited`, `diverting`, `unavailable`, `unknown` |
| `services_capabilities` | `JSON` | No | Normalized lowercase capability tags (`[]` default) |
| `public_contact` | `String(160)` | Yes | Public contact summary |
| `dispatch_contact_note` | `String(300)` | Yes | Redacted from unauthenticated / `citizen` responses |
| `verification_status` | `String(32)` | No | `unverified`, `pending_verification`, `verified`, `rejected`, `needs_reverification` |
| `verification_notes` | `String(500)` | Yes | Redacted from unauthenticated / `citizen` responses |
| `provenance_source` | `String(64)` | No | `official_registry_import`, `manual_operator_entry`, `partner_facility_feed`, `seeded_demo` |
| `source_name`, `source_reference` | `String` | Yes | Source metadata (`source_reference` redacted publicly) |
| `latest_capacity_observation_id` | `String(36)` | Yes | Reference to most recent observation |
| `created_by_user_id`, `verified_by_user_id` | `String(36)` | Yes | FK -> `users.id` |
| `verified_at`, `last_status_updated_at` | `DateTime(tz=True)` | Yes | UTC timestamps |
| `is_demo` | `Boolean` | No | Separates seeded/demo fixtures cleanly (`false` default) |
| `created_at`, `updated_at` | `DateTime(tz=True)` | No | UTC timestamps |

### 1.2 `facility_capacity_observations` (`FacilityCapacityObservationModel`)

- `id` (`String(36)`, PK), `facility_id` (`FK -> medical_facilities.id`), `organization_id` (`FK -> organizations.id`)
- Nullable integer capacity metrics (`total_beds`, `available_beds`, `icu_beds`, `available_icu_beds`) — `NULL` strictly means unknown/unreported.
- Validation rules enforced by `CapacityObservationCreate`:
  - `available_beds <= total_beds` (when both non-null)
  - `available_icu_beds <= icu_beds` (when both non-null)
  - `icu_beds <= total_beds` (when both non-null)
  - `expires_at > observed_at` (when both supplied)
- `ambulance_diversion_status`, `emergency_department_status`, `operational_status_snapshot`
- `capacity_verification_status` (`unverified`, `verified`, `stale`, `unavailable`)
- Staleness window: observation is computed as `stale` whenever `capacity_verification_status == "stale"`, `expires_at <= now`, or `(now - observed_at) > 6 hours`.

### 1.3 `rescue_tasks` Additive Extension (`RescueTaskModel`)

- Added nullable `destination_facility_id: String(36)` (`FK -> medical_facilities.id`, indexed via `ix_rescue_tasks_destination_facility_id`).
- Reversible in SQLite & PostgreSQL via `op.batch_alter_table("rescue_tasks")`.
