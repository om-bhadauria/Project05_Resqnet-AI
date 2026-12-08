"""Add Phase 3 Rescue Coordination team/task operational columns and indexes.

Revision ID: 20261206_0013
Revises: 20261206_0012
Create Date: 2026-12-06 23:45:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261206_0013"
down_revision = "20261206_0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("rescue_teams") as batch_op:
        batch_op.add_column(sa.Column("specialization", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("capabilities", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("team_leader", sa.String(length=120), nullable=True))
        batch_op.add_column(
            sa.Column("member_count", sa.Integer(), nullable=False, server_default=sa.text("1"))
        )
        batch_op.add_column(sa.Column("contact_reference", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("operating_area", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("latitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("longitude", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("status_updated_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("created_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))

    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.add_column(sa.Column("description", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("priority_score", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("priority_factors", sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column("priority_override_reason", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("priority_overridden_by", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("completion_notes", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("outcome", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("rejection_reason", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("idempotency_key", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("en_route_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("on_scene_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(
            sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1"))
        )
        batch_op.create_index("ix_rescue_tasks_org_status", ["organization_id", "status"], unique=False)
        batch_op.create_index("ix_rescue_tasks_org_priority", ["organization_id", "priority"], unique=False)
        batch_op.create_index("ix_rescue_tasks_org_incident", ["organization_id", "incident_id"], unique=False)
        batch_op.create_index("ix_rescue_tasks_assigned_team", ["assigned_team_id"], unique=False)
        batch_op.create_unique_constraint(
            "uq_rescue_tasks_org_idempotency",
            ["organization_id", "idempotency_key"],
        )


def downgrade() -> None:
    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.drop_constraint("uq_rescue_tasks_org_idempotency", type_="unique")
        batch_op.drop_index("ix_rescue_tasks_assigned_team")
        batch_op.drop_index("ix_rescue_tasks_org_incident")
        batch_op.drop_index("ix_rescue_tasks_org_priority")
        batch_op.drop_index("ix_rescue_tasks_org_status")
        batch_op.drop_column("version")
        batch_op.drop_column("rejected_at")
        batch_op.drop_column("cancelled_at")
        batch_op.drop_column("completed_at")
        batch_op.drop_column("on_scene_at")
        batch_op.drop_column("en_route_at")
        batch_op.drop_column("accepted_at")
        batch_op.drop_column("idempotency_key")
        batch_op.drop_column("rejection_reason")
        batch_op.drop_column("outcome")
        batch_op.drop_column("completion_notes")
        batch_op.drop_column("priority_overridden_by")
        batch_op.drop_column("priority_override_reason")
        batch_op.drop_column("priority_factors")
        batch_op.drop_column("priority_score")
        batch_op.drop_column("description")

    with op.batch_alter_table("rescue_teams") as batch_op:
        batch_op.drop_column("updated_at")
        batch_op.drop_column("created_at")
        batch_op.drop_column("status_updated_at")
        batch_op.drop_column("longitude")
        batch_op.drop_column("latitude")
        batch_op.drop_column("operating_area")
        batch_op.drop_column("contact_reference")
        batch_op.drop_column("member_count")
        batch_op.drop_column("team_leader")
        batch_op.drop_column("capabilities")
        batch_op.drop_column("specialization")
