"""Add Phase 2A satellite intelligence metadata tables.

Revision ID: 20261101_0005
Revises: 20261030_0004
Create Date: 2026-11-01

Additive only. These tables store catalog metadata, AOIs, candidate product
pairs, job lifecycle records, and result provenance. They hold no imagery and
no flood extent is produced by Phase 2A.
"""

from alembic import op
import sqlalchemy as sa


revision = "20261101_0005"
down_revision = "20261030_0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "satellite_aois",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column(
            "created_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("geometry", sa.JSON(), nullable=False),
        sa.Column("bbox_west", sa.Float(), nullable=False),
        sa.Column("bbox_south", sa.Float(), nullable=False),
        sa.Column("bbox_east", sa.Float(), nullable=False),
        sa.Column("bbox_north", sa.Float(), nullable=False),
        sa.Column("area_km2", sa.Float(), nullable=False),
        sa.Column("centroid_latitude", sa.Float(), nullable=False),
        sa.Column("centroid_longitude", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id", "name", name="uq_satellite_aoi_organization_name"
        ),
    )
    op.create_index(
        "ix_satellite_aois_organization", "satellite_aois", ["organization_id"]
    )

    op.create_table(
        "satellite_products",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("collection", sa.String(length=40), nullable=False),
        sa.Column("provider_product_id", sa.String(length=200), nullable=False),
        sa.Column("mission", sa.String(length=40), nullable=False),
        sa.Column("product_type", sa.String(length=40), nullable=False),
        sa.Column("platform", sa.String(length=80), nullable=True),
        sa.Column("instrument", sa.String(length=120), nullable=True),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bbox_west", sa.Float(), nullable=False),
        sa.Column("bbox_south", sa.Float(), nullable=False),
        sa.Column("bbox_east", sa.Float(), nullable=False),
        sa.Column("bbox_north", sa.Float(), nullable=False),
        sa.Column("footprint", sa.JSON(), nullable=False),
        sa.Column("polarisation", sa.String(length=40), nullable=True),
        sa.Column("orbit_direction", sa.String(length=20), nullable=True),
        sa.Column("relative_orbit", sa.Integer(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("online", sa.Boolean(), nullable=True),
        sa.Column("cloud_cover_percent", sa.Float(), nullable=True),
        sa.Column("provider_metadata", sa.JSON(), nullable=False),
        sa.Column("discovered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id",
            "provider",
            "provider_product_id",
            name="uq_satellite_product_organization_provider_product",
        ),
    )
    op.create_index(
        "ix_satellite_products_organization",
        "satellite_products",
        ["organization_id"],
    )
    op.create_index(
        "ix_satellite_products_acquired_at",
        "satellite_products",
        ["acquired_at"],
    )
    op.create_index(
        "ix_satellite_products_collection",
        "satellite_products",
        ["collection"],
    )

    op.create_table(
        "satellite_acquisitions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column(
            "aoi_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_aois.id"),
            nullable=False,
        ),
        sa.Column(
            "baseline_product_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_products.id"),
            nullable=False,
        ),
        sa.Column(
            "event_product_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_products.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("time_gap_hours", sa.Float(), nullable=False),
        sa.Column("quality_flags", sa.JSON(), nullable=False),
        sa.Column(
            "created_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "organization_id",
            "aoi_id",
            "baseline_product_id",
            "event_product_id",
            name="uq_satellite_acquisition_aoi_products",
        ),
    )
    op.create_index(
        "ix_satellite_acquisitions_organization",
        "satellite_acquisitions",
        ["organization_id"],
    )
    op.create_index(
        "ix_satellite_acquisitions_aoi",
        "satellite_acquisitions",
        ["aoi_id"],
    )

    op.create_table(
        "satellite_processing_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column(
            "aoi_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_aois.id"),
            nullable=False,
        ),
        sa.Column(
            "acquisition_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_acquisitions.id"),
            nullable=False,
        ),
        sa.Column(
            "created_by_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id"),
            nullable=False,
        ),
        sa.Column("algorithm", sa.String(length=80), nullable=False),
        sa.Column("method_version", sa.String(length=40), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("processor", sa.String(length=40), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.String(length=200), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_satellite_jobs_organization",
        "satellite_processing_jobs",
        ["organization_id"],
    )
    op.create_index(
        "ix_satellite_jobs_status",
        "satellite_processing_jobs",
        ["status"],
    )
    op.create_index(
        "ix_satellite_jobs_acquisition",
        "satellite_processing_jobs",
        ["acquisition_id"],
    )

    op.create_table(
        "satellite_analysis_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column(
            "job_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_processing_jobs.id"),
            nullable=False,
        ),
        sa.Column(
            "aoi_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_aois.id"),
            nullable=False,
        ),
        sa.Column(
            "acquisition_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_acquisitions.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("method_version", sa.String(length=40), nullable=False),
        sa.Column("algorithm", sa.String(length=80), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column(
            "baseline_product_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_products.id"),
            nullable=False,
        ),
        sa.Column(
            "event_product_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_products.id"),
            nullable=False,
        ),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("extent_area_km2", sa.Float(), nullable=True),
        sa.Column("flood_pixel_count", sa.Integer(), nullable=True),
        sa.Column("valid_pixel_count", sa.Integer(), nullable=True),
        sa.Column("no_data_pixel_count", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.String(length=20), nullable=False),
        sa.Column("quality", sa.JSON(), nullable=False),
        sa.Column("limitations", sa.JSON(), nullable=False),
        sa.Column("error_category", sa.String(length=64), nullable=True),
        sa.Column("error_detail", sa.String(length=200), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("job_id", name="uq_satellite_result_job"),
    )
    op.create_index(
        "ix_satellite_results_organization",
        "satellite_analysis_results",
        ["organization_id"],
    )
    op.create_index(
        "ix_satellite_results_aoi",
        "satellite_analysis_results",
        ["aoi_id"],
    )

    op.create_table(
        "satellite_flood_extents",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(length=36),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column(
            "result_id",
            sa.String(length=36),
            sa.ForeignKey("satellite_analysis_results.id"),
            nullable=False,
        ),
        sa.Column("geometry", sa.JSON(), nullable=False),
        sa.Column("area_km2", sa.Float(), nullable=False),
        sa.Column("method_version", sa.String(length=40), nullable=False),
        sa.Column("confidence", sa.String(length=20), nullable=False),
        sa.Column("quality", sa.JSON(), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_satellite_extents_result",
        "satellite_flood_extents",
        ["result_id"],
    )
    op.create_index(
        "ix_satellite_extents_organization",
        "satellite_flood_extents",
        ["organization_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_satellite_extents_organization", table_name="satellite_flood_extents")
    op.drop_index("ix_satellite_extents_result", table_name="satellite_flood_extents")
    op.drop_table("satellite_flood_extents")

    op.drop_index("ix_satellite_results_aoi", table_name="satellite_analysis_results")
    op.drop_index(
        "ix_satellite_results_organization", table_name="satellite_analysis_results"
    )
    op.drop_table("satellite_analysis_results")

    op.drop_index("ix_satellite_jobs_acquisition", table_name="satellite_processing_jobs")
    op.drop_index("ix_satellite_jobs_status", table_name="satellite_processing_jobs")
    op.drop_index(
        "ix_satellite_jobs_organization", table_name="satellite_processing_jobs"
    )
    op.drop_table("satellite_processing_jobs")

    op.drop_index("ix_satellite_acquisitions_aoi", table_name="satellite_acquisitions")
    op.drop_index(
        "ix_satellite_acquisitions_organization", table_name="satellite_acquisitions"
    )
    op.drop_table("satellite_acquisitions")

    op.drop_index(
        "ix_satellite_products_collection", table_name="satellite_products"
    )
    op.drop_index(
        "ix_satellite_products_acquired_at", table_name="satellite_products"
    )
    op.drop_index(
        "ix_satellite_products_organization", table_name="satellite_products"
    )
    op.drop_table("satellite_products")

    op.drop_index("ix_satellite_aois_organization", table_name="satellite_aois")
    op.drop_table("satellite_aois")
