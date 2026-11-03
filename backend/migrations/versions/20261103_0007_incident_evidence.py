"""Add owner-scoped incident photo evidence.

Revision ID: 20261103_0007
Revises: 20261101_0006
Create Date: 2026-11-03

Additive only: one new table plus indexes. No existing row, incident, or file
is changed. ``storage_locator`` is a path relative to the approved storage root
and is never exposed by the API. The migration is prepared for review; it is
not applied to an existing local database without explicit approval.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261103_0007"
down_revision = "20261101_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incident_evidence",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("incident_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("uploaded_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("media_type", sa.String(length=40), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_locator", sa.String(length=500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["incident_id"], ["incidents.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["uploaded_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "incident_id", name="uq_incident_evidence_incident"
        ),
    )
    op.create_index(
        "ix_incident_evidence_incident_id",
        "incident_evidence",
        ["incident_id"],
    )
    op.create_index(
        "ix_incident_evidence_organization",
        "incident_evidence",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_incident_evidence_organization",
        table_name="incident_evidence",
    )
    op.drop_index(
        "ix_incident_evidence_incident_id",
        table_name="incident_evidence",
    )
    op.drop_table("incident_evidence")
