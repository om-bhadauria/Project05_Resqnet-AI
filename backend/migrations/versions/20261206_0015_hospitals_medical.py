"""Add Phase 5 medical_facilities, facility_capacity_observations, and rescue_tasks destination_facility_id.

Revision ID: 20261206_0015
Revises: 20261206_0014
Create Date: 2026-12-07 00:15:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261206_0015"
down_revision = "20261206_0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "medical_facilities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("external_source_id", sa.String(length=160), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("facility_type", sa.String(length=48), nullable=False, server_default="hospital"),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("region_or_state", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=40), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("operational_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("emergency_department_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("services_capabilities", sa.JSON(), nullable=False),
        sa.Column("public_contact", sa.String(length=160), nullable=True),
        sa.Column("dispatch_contact_note", sa.String(length=300), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column("verification_notes", sa.String(length=500), nullable=True),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("source_reference", sa.String(length=300), nullable=True),
        sa.Column("latest_capacity_observation_id", sa.String(length=36), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "external_source_id", name="uq_medical_facilities_org_ext_id"),
    )
    op.create_index("ix_medical_facilities_organization_id", "medical_facilities", ["organization_id"])
    op.create_index("ix_medical_facilities_facility_type", "medical_facilities", ["facility_type"])
    op.create_index("ix_medical_facilities_operational_status", "medical_facilities", ["operational_status"])
    op.create_index("ix_medical_facilities_verification_status", "medical_facilities", ["verification_status"])
    op.create_index("ix_medical_facilities_is_demo", "medical_facilities", ["is_demo"])
    op.create_index("ix_medical_facilities_created_at", "medical_facilities", ["created_at"])
    op.create_index("ix_medical_facilities_org_verif", "medical_facilities", ["organization_id", "verification_status"])
    op.create_index("ix_medical_facilities_org_ops", "medical_facilities", ["organization_id", "operational_status"])
    op.create_index("ix_medical_facilities_lat_lon", "medical_facilities", ["latitude", "longitude"])

    op.create_table(
        "facility_capacity_observations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("facility_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("total_beds", sa.Integer(), nullable=True),
        sa.Column("available_beds", sa.Integer(), nullable=True),
        sa.Column("icu_beds", sa.Integer(), nullable=True),
        sa.Column("available_icu_beds", sa.Integer(), nullable=True),
        sa.Column("ambulance_diversion_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("emergency_department_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("operational_status_snapshot", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("capacity_verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reported_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_notes", sa.String(length=500), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["medical_facilities.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["reported_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facility_capacity_observations_facility_id", "facility_capacity_observations", ["facility_id"])
    op.create_index(
        "ix_facility_capacity_observations_organization_id",
        "facility_capacity_observations",
        ["organization_id"],
    )
    op.create_index(
        "ix_facility_capacity_observations_capacity_verification_status",
        "facility_capacity_observations",
        ["capacity_verification_status"],
    )
    op.create_index("ix_facility_capacity_observations_observed_at", "facility_capacity_observations", ["observed_at"])
    op.create_index(
        "ix_facility_capacity_facility_observed",
        "facility_capacity_observations",
        ["facility_id", "observed_at"],
    )
    op.create_index(
        "ix_facility_capacity_org_status",
        "facility_capacity_observations",
        ["organization_id", "capacity_verification_status"],
    )

    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.add_column(sa.Column("destination_facility_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_rescue_tasks_destination_facility_id", ["destination_facility_id"])
        batch_op.create_foreign_key(
            "fk_rescue_tasks_destination_facility_id",
            "medical_facilities",
            ["destination_facility_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.drop_constraint("fk_rescue_tasks_destination_facility_id", type_="foreignkey")
        batch_op.drop_index("ix_rescue_tasks_destination_facility_id")
        batch_op.drop_column("destination_facility_id")

    op.drop_index("ix_facility_capacity_org_status", table_name="facility_capacity_observations")
    op.drop_index("ix_facility_capacity_facility_observed", table_name="facility_capacity_observations")
    op.drop_index("ix_facility_capacity_observations_observed_at", table_name="facility_capacity_observations")
    op.drop_index(
        "ix_facility_capacity_observations_capacity_verification_status",
        table_name="facility_capacity_observations",
    )
    op.drop_index(
        "ix_facility_capacity_observations_organization_id",
        table_name="facility_capacity_observations",
    )
    op.drop_index("ix_facility_capacity_observations_facility_id", table_name="facility_capacity_observations")
    op.drop_table("facility_capacity_observations")

    op.drop_index("ix_medical_facilities_lat_lon", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_org_ops", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_org_verif", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_created_at", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_is_demo", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_verification_status", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_operational_status", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_facility_type", table_name="medical_facilities")
    op.drop_index("ix_medical_facilities_organization_id", table_name="medical_facilities")
    op.drop_table("medical_facilities")
