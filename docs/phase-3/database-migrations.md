# Phase 3: Database Schema & Migration (`20261206_0013`)

**Revision:** `20261206_0013`  
**Down Revision:** `20261206_0012`  
**Migration File:** `backend/migrations/versions/20261206_0013_rescue_coordination.py`  
**Dialect Compatibility:** SQLite (batch alter table) and PostgreSQL.  
**Production Rule:** Never run against production Supabase without explicit owner authorization.

---

## 1. `rescue_teams` Additive Columns
- `specialization` (`VARCHAR(120)`, nullable)
- `capabilities` (`JSON`, nullable)
- `team_leader` (`VARCHAR(120)`, nullable)
- `member_count` (`INTEGER`, NOT NULL, `server_default=1`)
- `contact_reference` (`VARCHAR(160)`, nullable; internal protected reference, redacted from public endpoints)
- `operating_area` (`VARCHAR(200)`, nullable)
- `latitude` (`FLOAT`, nullable)
- `longitude` (`FLOAT`, nullable)
- `status_updated_at` (`TIMESTAMPTZ`, nullable)
- `created_at` (`TIMESTAMPTZ`, nullable)
- `updated_at` (`TIMESTAMPTZ`, nullable)

## 2. `rescue_tasks` Additive Columns & Indexes
- `description` (`TEXT`, nullable)
- `priority_score` (`INTEGER`, nullable)
- `priority_factors` (`JSON`, nullable)
- `priority_override_reason` (`VARCHAR(500)`, nullable)
- `priority_overridden_by` (`VARCHAR(36)`, nullable)
- `completion_notes` (`TEXT`, nullable)
- `outcome` (`VARCHAR(80)`, nullable)
- `rejection_reason` (`VARCHAR(500)`, nullable)
- `idempotency_key` (`VARCHAR(128)`, nullable)
- `accepted_at`, `en_route_at`, `on_scene_at`, `completed_at`, `cancelled_at`, `rejected_at` (`TIMESTAMPTZ`, nullable)
- `version` (`INTEGER`, NOT NULL, `server_default=1`)
- Indexes: `ix_rescue_tasks_org_status`, `ix_rescue_tasks_org_priority`, `ix_rescue_tasks_org_incident`, `ix_rescue_tasks_assigned_team`
- Constraint: `uq_rescue_tasks_org_idempotency` on `(organization_id, idempotency_key)`

## 3. Reversibility Verification
Verified via `test_alembic_phase3_migration_upgrade_and_downgrade_roundtrip` and CLI disposable SQLite runs:
- `alembic upgrade head` -> `20261206_0013`
- `alembic downgrade 20261206_0012` -> cleanly drops constraints, indexes, and additive columns
- `alembic upgrade head` -> re-applies cleanly
