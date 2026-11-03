"""Add provider ingestion health counters and curated provenance attributes.

Revision ID: 20261030_0003
Revises: 20261030_0002
Create Date: 2026-10-30

Additive only. Existing source, event, provenance, incident, rescue, user,
organization, and audit rows are not altered. Counters are nullable so that
"never attempted" remains distinguishable from a real zero.

``event_source_records.source_attributes`` stores a small curated set of
provider-specific scalars (for example USGS magnitude and depth). It is not a
raw payload column: adapters whitelist keys and the API validates scalar,
bounded values.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261030_0003"
down_revision = "20261030_0002"
branch_labels = None
depends_on = None


_COUNTER_COLUMNS = (
    "last_received_records",
    "last_accepted_records",
    "last_rejected_records",
    "last_updated_records",
    "last_duplicate_records",
)


def upgrade() -> None:
    op.add_column(
        "data_sources",
        sa.Column("last_ingestion_attempted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "data_sources",
        sa.Column("last_successful_ingestion_at", sa.DateTime(timezone=True), nullable=True),
    )
    for column in _COUNTER_COLUMNS:
        op.add_column(
            "data_sources",
            sa.Column(column, sa.Integer(), nullable=True),
        )
    op.add_column(
        "event_source_records",
        sa.Column("source_attributes", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    with op.batch_alter_table("event_source_records") as batch:
        batch.drop_column("source_attributes")
    with op.batch_alter_table("data_sources") as batch:
        for column in reversed(_COUNTER_COLUMNS):
            batch.drop_column(column)
        batch.drop_column("last_successful_ingestion_at")
        batch.drop_column("last_ingestion_attempted_at")
