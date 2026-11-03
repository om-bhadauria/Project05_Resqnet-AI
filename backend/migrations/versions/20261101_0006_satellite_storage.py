"""Add Phase 3 satellite storage metadata.

Revision ID: 20261101_0006
Revises: 20261101_0005
Create Date: 2026-11-01

Additive only. Existing catalog rows keep their values and default to
``storage_status = 'not_stored'``. No imagery, file path, or checksum is
invented for historical records.

The declared catalog size remains in ``size_bytes``. ``storage_size_bytes`` is
written only after a verified download.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261101_0006"
down_revision = "20261101_0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "satellite_products",
        sa.Column(
            "storage_status",
            sa.String(length=20),
            nullable=False,
            server_default="not_stored",
        ),
    )
    op.add_column(
        "satellite_products",
        sa.Column("storage_locator", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("storage_size_bytes", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("storage_sha256", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("download_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("download_completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("storage_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column(
            "download_progress_percent",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "satellite_products",
        sa.Column("download_error_category", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "satellite_products",
        sa.Column("download_error_detail", sa.String(length=200), nullable=True),
    )
    op.create_index(
        "ix_satellite_products_storage_status",
        "satellite_products",
        ["storage_status"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_satellite_products_storage_status",
        table_name="satellite_products",
    )
    op.drop_column("satellite_products", "download_error_detail")
    op.drop_column("satellite_products", "download_error_category")
    op.drop_column("satellite_products", "download_progress_percent")
    op.drop_column("satellite_products", "storage_verified_at")
    op.drop_column("satellite_products", "download_completed_at")
    op.drop_column("satellite_products", "download_started_at")
    op.drop_column("satellite_products", "storage_sha256")
    op.drop_column("satellite_products", "storage_size_bytes")
    op.drop_column("satellite_products", "storage_locator")
    op.drop_column("satellite_products", "storage_status")
