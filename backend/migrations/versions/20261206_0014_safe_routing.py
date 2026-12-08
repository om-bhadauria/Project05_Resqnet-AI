"""Add Phase 4 Safe Routing road_closures and route_assessments tables.

Revision ID: 20261206_0014
Revises: 20261206_0013
Create Date: 2026-12-07 00:08:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261206_0014"
down_revision = "20261206_0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "road_closures",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "closure_type",
            sa.String(length=48),
            nullable=False,
            server_default="flood_inundation",
        ),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="unverified",
        ),
        sa.Column("severity", sa.String(length=24), nullable=False, server_default="high"),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column(
            "radius_meters",
            sa.Float(),
            nullable=False,
            server_default=sa.text("120.0"),
        ),
        sa.Column("geometry", sa.JSON(), nullable=True),
        sa.Column(
            "source",
            sa.String(length=120),
            nullable=False,
            server_default="operator_report",
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_road_closures_organization_id", "road_closures", ["organization_id"])
    op.create_index("ix_road_closures_verification_status", "road_closures", ["verification_status"])
    op.create_index("ix_road_closures_created_at", "road_closures", ["created_at"])
    op.create_index(
        "ix_road_closures_org_status",
        "road_closures",
        ["organization_id", "verification_status"],
    )
    op.create_index("ix_road_closures_lat_lon", "road_closures", ["latitude", "longitude"])

    op.create_table(
        "route_assessments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=True),
        sa.Column("rescue_task_id", sa.String(length=36), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("origin_lat", sa.Float(), nullable=False),
        sa.Column("origin_lon", sa.Float(), nullable=False),
        sa.Column("origin_label", sa.String(length=200), nullable=True),
        sa.Column("destination_lat", sa.Float(), nullable=False),
        sa.Column("destination_lon", sa.Float(), nullable=False),
        sa.Column("destination_label", sa.String(length=200), nullable=True),
        sa.Column(
            "destination_type",
            sa.String(length=48),
            nullable=False,
            server_default="custom",
        ),
        sa.Column(
            "travel_mode",
            sa.String(length=32),
            nullable=False,
            server_default="driving",
        ),
        sa.Column("provider", sa.String(length=48), nullable=False),
        sa.Column("provider_status", sa.String(length=32), nullable=False),
        sa.Column(
            "selected_route_index",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("overall_classification", sa.String(length=48), nullable=False),
        sa.Column(
            "avoidance_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "avoidance_enforced",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["rescue_task_id"], ["rescue_tasks.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_route_assessments_organization_id", "route_assessments", ["organization_id"])
    op.create_index("ix_route_assessments_overall_classification", "route_assessments", ["overall_classification"])
    op.create_index("ix_route_assessments_calculated_at", "route_assessments", ["calculated_at"])
    op.create_index(
        "ix_route_assessments_org_calc",
        "route_assessments",
        ["organization_id", "calculated_at"],
    )
    op.create_index("ix_route_assessments_task", "route_assessments", ["rescue_task_id"])


def downgrade() -> None:
    op.drop_index("ix_route_assessments_task", table_name="route_assessments")
    op.drop_index("ix_route_assessments_org_calc", table_name="route_assessments")
    op.drop_index("ix_route_assessments_calculated_at", table_name="route_assessments")
    op.drop_index("ix_route_assessments_overall_classification", table_name="route_assessments")
    op.drop_index("ix_route_assessments_organization_id", table_name="route_assessments")
    op.drop_table("route_assessments")

    op.drop_index("ix_road_closures_lat_lon", table_name="road_closures")
    op.drop_index("ix_road_closures_org_status", table_name="road_closures")
    op.drop_index("ix_road_closures_created_at", table_name="road_closures")
    op.drop_index("ix_road_closures_verification_status", table_name="road_closures")
    op.drop_index("ix_road_closures_organization_id", table_name="road_closures")
    op.drop_table("road_closures")
