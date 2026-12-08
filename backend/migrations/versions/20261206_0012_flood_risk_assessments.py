"""Add Phase 2 Flood Intelligence risk assessment table.

Revision ID: 20261206_0012
Revises: cdc98fdc5093
Create Date: 2026-12-06 23:05:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261206_0012"
down_revision = "cdc98fdc5093"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "flood_risk_assessments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("area_key", sa.String(length=80), nullable=False),
        sa.Column("area_name", sa.String(length=200), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("geometry", sa.JSON(), nullable=True),
        sa.Column(
            "geometry_kind",
            sa.String(length=40),
            nullable=False,
            server_default="monitoring_cell",
        ),
        sa.Column(
            "is_extent_polygon",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("risk_level", sa.String(length=32), nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=False),
        sa.Column("confidence_level", sa.String(length=32), nullable=False),
        sa.Column("observation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("freshness", sa.String(length=24), nullable=False),
        sa.Column("method_version", sa.String(length=64), nullable=False),
        sa.Column("source_identifiers", sa.JSON(), nullable=False),
        sa.Column("weather_inputs", sa.JSON(), nullable=False),
        sa.Column("observed_evidence", sa.JSON(), nullable=False),
        sa.Column("contributing_factors", sa.JSON(), nullable=False),
        sa.Column("missing_inputs", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column(
            "alert_threshold_status",
            sa.String(length=40),
            nullable=False,
            server_default="below_threshold",
        ),
        sa.Column(
            "is_demo",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_flood_risk_assessments_area_key",
        "flood_risk_assessments",
        ["area_key"],
    )
    op.create_index(
        "ix_flood_risk_assessments_latitude",
        "flood_risk_assessments",
        ["latitude"],
    )
    op.create_index(
        "ix_flood_risk_assessments_longitude",
        "flood_risk_assessments",
        ["longitude"],
    )
    op.create_index(
        "ix_flood_risk_assessments_risk_level",
        "flood_risk_assessments",
        ["risk_level"],
    )
    op.create_index(
        "ix_flood_risk_assessments_calculated_at",
        "flood_risk_assessments",
        ["calculated_at"],
    )
    op.create_index(
        "ix_flood_risk_assessments_created_at",
        "flood_risk_assessments",
        ["created_at"],
    )
    op.create_index(
        "ix_flood_risk_area_calc",
        "flood_risk_assessments",
        ["area_key", "calculated_at"],
    )
    op.create_index(
        "ix_flood_risk_level_calc",
        "flood_risk_assessments",
        ["risk_level", "calculated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_flood_risk_level_calc", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_area_calc", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_created_at", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_calculated_at", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_risk_level", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_longitude", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_latitude", table_name="flood_risk_assessments")
    op.drop_index("ix_flood_risk_assessments_area_key", table_name="flood_risk_assessments")
    op.drop_table("flood_risk_assessments")
