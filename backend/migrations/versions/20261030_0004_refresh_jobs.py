"""Add the manual live-refresh job table.

Revision ID: 20261030_0004
Revises: 20261030_0003
Create Date: 2026-10-30

Additive only. Existing provider, event, provenance, incident, rescue, user,
organization, and audit rows are not altered.

The table stores operational refresh-job state, not provider data: status,
provider-level progress and counters, timestamps, a sanitized error category,
and a nullable unique ``active_key`` that enforces single-flight in the
database. It never stores payloads, feed URLs, credentials, or client
addresses. The upgrade creates a new table, so it is safe on a populated
database and requires no rewrite of existing rows.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261030_0004"
down_revision = "20261030_0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "refresh_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("trigger", sa.String(length=20), nullable=False),
        sa.Column("requested_providers", sa.JSON(), nullable=False),
        sa.Column("providers", sa.JSON(), nullable=False),
        sa.Column("totals", sa.JSON(), nullable=False),
        sa.Column("active_key", sa.String(length=32), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("active_key", name="uq_refresh_jobs_active_key"),
    )
    op.create_index("ix_refresh_jobs_requested_at", "refresh_jobs", ["requested_at"])
    op.create_index("ix_refresh_jobs_status", "refresh_jobs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_refresh_jobs_status", table_name="refresh_jobs")
    op.drop_index("ix_refresh_jobs_requested_at", table_name="refresh_jobs")
    op.drop_table("refresh_jobs")
