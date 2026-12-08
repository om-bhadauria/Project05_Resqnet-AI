"""Add Phase 6 shelters_safe_zones, shelter_capacity_observations, and rescue_tasks destination_shelter_id.

Revision ID: 20261206_0016
Revises: 20261206_0015
Create Date: 2026-12-07 00:30:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261206_0016"
down_revision = "20261206_0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "shelters_safe_zones",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("external_source_id", sa.String(length=160), nullable=True),
        sa.Column("location_kind", sa.String(length=24), nullable=False, server_default="shelter"),
        sa.Column(
            "facility_type",
            sa.String(length=48),
            nullable=False,
            server_default="government_shelter",
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("region_or_state", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=40), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("public_contact", sa.String(length=160), nullable=True),
        sa.Column("internal_operational_note", sa.String(length=500), nullable=True),
        sa.Column("operational_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column("verification_notes", sa.String(length=500), nullable=True),
        sa.Column(
            "physical_safety_assessed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("physical_safety_note", sa.String(length=500), nullable=True),
        sa.Column("essential_capabilities", sa.JSON(), nullable=False),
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
        sa.UniqueConstraint("organization_id", "external_source_id", name="uq_shelters_safe_zones_org_ext_id"),
    )
    op.create_index("ix_shelters_safe_zones_organization_id", "shelters_safe_zones", ["organization_id"])
    op.create_index("ix_shelters_safe_zones_location_kind", "shelters_safe_zones", ["location_kind"])
    op.create_index("ix_shelters_safe_zones_facility_type", "shelters_safe_zones", ["facility_type"])
    op.create_index("ix_shelters_safe_zones_operational_status", "shelters_safe_zones", ["operational_status"])
    op.create_index("ix_shelters_safe_zones_verification_status", "shelters_safe_zones", ["verification_status"])
    op.create_index("ix_shelters_safe_zones_is_demo", "shelters_safe_zones", ["is_demo"])
    op.create_index("ix_shelters_safe_zones_created_at", "shelters_safe_zones", ["created_at"])
    op.create_index(
        "ix_shelters_safe_zones_org_kind_verif",
        "shelters_safe_zones",
        ["organization_id", "location_kind", "verification_status"],
    )
    op.create_index(
        "ix_shelters_safe_zones_org_ops",
        "shelters_safe_zones",
        ["organization_id", "operational_status"],
    )
    op.create_index("ix_shelters_safe_zones_lat_lon", "shelters_safe_zones", ["latitude", "longitude"])

    op.create_table(
        "shelter_capacity_observations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("shelter_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("total_capacity", sa.Integer(), nullable=True),
        sa.Column("current_occupancy", sa.Integer(), nullable=True),
        sa.Column("available_capacity", sa.Integer(), nullable=True),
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
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["reported_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["shelter_id"], ["shelters_safe_zones.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_shelter_capacity_observations_shelter_id", "shelter_capacity_observations", ["shelter_id"])
    op.create_index("ix_shelter_capacity_observations_organization_id", "shelter_capacity_observations", ["organization_id"])
    op.create_index(
        "ix_shelter_capacity_observations_capacity_verification_status",
        "shelter_capacity_observations",
        ["capacity_verification_status"],
    )
    op.create_index("ix_shelter_capacity_observations_observed_at", "shelter_capacity_observations", ["observed_at"])
    op.create_index(
        "ix_shelter_capacity_shelter_observed",
        "shelter_capacity_observations",
        ["shelter_id", "observed_at"],
    )
    op.create_index(
        "ix_shelter_capacity_org_status",
        "shelter_capacity_observations",
        ["organization_id", "capacity_verification_status"],
    )

    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.add_column(sa.Column("destination_shelter_id", sa.String(length=36), nullable=True))
        batch_op.create_index("ix_rescue_tasks_destination_shelter_id", ["destination_shelter_id"])
        batch_op.create_foreign_key(
            "fk_rescue_tasks_destination_shelter_id",
            "shelters_safe_zones",
            ["destination_shelter_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("rescue_tasks") as batch_op:
        batch_op.drop_constraint("fk_rescue_tasks_destination_shelter_id", type_="foreignkey")
        batch_op.drop_index("ix_rescue_tasks_destination_shelter_id")
        batch_op.drop_column("destination_shelter_id")

    op.drop_index("ix_shelter_capacity_org_status", table_name="shelter_capacity_observations")
    op.drop_index("ix_shelter_capacity_shelter_observed", table_name="shelter_capacity_observations")
    op.drop_index("ix_shelter_capacity_observations_observed_at", table_name="shelter_capacity_observations")
    op.drop_index(
        "ix_shelter_capacity_observations_capacity_verification_status",
        table_name="shelter_capacity_observations",
    )
    op.drop_index("ix_shelter_capacity_observations_organization_id", table_name="shelter_capacity_observations")
    op.drop_index("ix_shelter_capacity_observations_shelter_id", table_name="shelter_capacity_observations")
    op.drop_table("shelter_capacity_observations")

    op.drop_index("ix_shelters_safe_zones_lat_lon", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_org_ops", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_org_kind_verif", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_created_at", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_is_demo", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_verification_status", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_operational_status", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_facility_type", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_location_kind", table_name="shelters_safe_zones")
    op.drop_index("ix_shelters_safe_zones_organization_id", table_name="shelters_safe_zones")
    op.drop_table("shelters_safe_zones")
