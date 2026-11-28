"""Add scheduler leases and refresh-job fencing identity.

Revision ID: 20261106_0008
Revises: 20261103_0007
Create Date: 2026-11-06

Additive only, safe on a populated database. No existing row is rewritten and
no value is backfilled: rows created before this migration keep ``NULL`` in
every fencing column and follow the legacy recovery rule. Assigning an owner or
epoch to an old row would fabricate fencing evidence.

``scheduler_leases`` stores one row per advisory lease (``scheduler`` and
``instance:<id>``). ``version`` is the fencing epoch and changes only when
ownership changes. ``refresh_jobs`` gains the four nullable ownership columns
and a ``(trigger, requested_at)`` index for retention scans.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261106_0008"
down_revision = "20261103_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scheduler_leases",
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("owner_id", sa.String(length=64), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
        sa.PrimaryKeyConstraint("name"),
    )

    op.add_column(
        "refresh_jobs",
        sa.Column("owner_kind", sa.String(length=10), nullable=True),
    )
    op.add_column(
        "refresh_jobs",
        sa.Column("owner_id", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "refresh_jobs",
        sa.Column("owner_epoch", sa.Integer(), nullable=True),
    )
    op.add_column(
        "refresh_jobs",
        sa.Column("scheduler_epoch", sa.Integer(), nullable=True),
    )
    op.create_index(
        "ix_refresh_jobs_trigger_requested_at",
        "refresh_jobs",
        ["trigger", "requested_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_refresh_jobs_trigger_requested_at",
        table_name="refresh_jobs",
    )
    op.drop_column("refresh_jobs", "scheduler_epoch")
    op.drop_column("refresh_jobs", "owner_epoch")
    op.drop_column("refresh_jobs", "owner_id")
    op.drop_column("refresh_jobs", "owner_kind")
    op.drop_table("scheduler_leases")
