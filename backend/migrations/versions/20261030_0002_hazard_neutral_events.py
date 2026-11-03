"""Add hazard-neutral source registry, event, and provenance tables.

Revision ID: 20261030_0002
Revises: 20261027_0001
Create Date: 2026-10-30

Additive only: existing incident, rescue, user, organization, and audit tables
are not altered. Hazard categories are stored as strings so the code-defined
taxonomy can grow without a database enum rewrite.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261030_0002"
down_revision = "20261027_0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("documentation_url", sa.String(length=1000), nullable=True),
        sa.Column("data_format", sa.String(length=120), nullable=True),
        sa.Column("geographic_coverage", sa.String(length=200), nullable=True),
        sa.Column("supported_hazards", sa.JSON(), nullable=False),
        sa.Column("authentication_required", sa.Boolean(), nullable=False),
        sa.Column("authentication_note", sa.String(length=250), nullable=True),
        sa.Column("attribution", sa.String(length=300), nullable=True),
        sa.Column("license_url", sa.String(length=1000), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("expected_update_interval_minutes", sa.Integer(), nullable=True),
        sa.Column("last_successful_update_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_attempted_update_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_category", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_data_sources_category", "data_sources", ["category"])
    op.create_index("ix_data_sources_enabled", "data_sources", ["enabled"])

    op.create_table(
        "disaster_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("hazard_category", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("location_label", sa.String(length=200), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("geometry", sa.JSON(), nullable=True),
        sa.Column("occurrence_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_detected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("verification_status", sa.String(length=40), nullable=False),
        sa.Column("duplicate_status", sa.String(length=20), nullable=False),
        sa.Column("duplicate_of_event_id", sa.String(length=36), nullable=True),
        sa.Column("duplicate_reason", sa.String(length=300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["duplicate_of_event_id"],
            ["disaster_events.id"],
            name="fk_disaster_events_duplicate_of",
        ),
    )
    op.create_index(
        "ix_disaster_events_hazard_occurrence",
        "disaster_events",
        ["hazard_category", "occurrence_at"],
    )
    op.create_index(
        "ix_disaster_events_latitude_longitude",
        "disaster_events",
        ["latitude", "longitude"],
    )
    op.create_index(
        "ix_disaster_events_duplicate_of",
        "disaster_events",
        ["duplicate_of_event_id"],
    )

    op.create_table(
        "event_source_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "event_id",
            sa.String(length=36),
            sa.ForeignKey("disaster_events.id"),
            nullable=False,
        ),
        sa.Column(
            "source_id",
            sa.String(length=64),
            sa.ForeignKey("data_sources.id"),
            nullable=False,
        ),
        sa.Column("external_event_id", sa.String(length=200), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("source_severity", sa.String(length=120), nullable=True),
        sa.Column("source_status", sa.String(length=120), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attribution", sa.String(length=300), nullable=True),
        sa.Column("raw_reference", sa.String(length=500), nullable=True),
        sa.Column("raw_payload_hash", sa.String(length=128), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.UniqueConstraint(
            "source_id",
            "external_event_id",
            name="uq_event_source_provider_event",
        ),
    )
    op.create_index(
        "ix_event_source_records_event_id",
        "event_source_records",
        ["event_id"],
    )
    op.create_index(
        "ix_event_source_records_source_id",
        "event_source_records",
        ["source_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_event_source_records_source_id", table_name="event_source_records")
    op.drop_index("ix_event_source_records_event_id", table_name="event_source_records")
    op.drop_table("event_source_records")
    op.drop_index("ix_disaster_events_duplicate_of", table_name="disaster_events")
    op.drop_index("ix_disaster_events_latitude_longitude", table_name="disaster_events")
    op.drop_index("ix_disaster_events_hazard_occurrence", table_name="disaster_events")
    op.drop_table("disaster_events")
    op.drop_index("ix_data_sources_enabled", table_name="data_sources")
    op.drop_index("ix_data_sources_category", table_name="data_sources")
    op.drop_table("data_sources")
