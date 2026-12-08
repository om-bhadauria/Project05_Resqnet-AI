"""Add Phase 7 Emergency Resources Management tables.

Revision ID: 20261207_0017
Revises: 20261206_0016
Create Date: 2026-12-08 00:30:00+00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "20261207_0017"
down_revision = "20261206_0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "resources_catalog",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("sku_or_reference", sa.String(length=120), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=48), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("unit_of_measurement", sa.String(length=32), nullable=False),
        sa.Column("criticality", sa.String(length=24), nullable=False, server_default="medium"),
        sa.Column("storage_requirements", sa.String(length=240), nullable=True),
        sa.Column("expiry_applicable", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("low_stock_threshold", sa.Float(), nullable=True),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("source_reference", sa.String(length=300), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "sku_or_reference", name="uq_resources_catalog_org_sku"),
    )
    op.create_index("ix_resources_catalog_organization_id", "resources_catalog", ["organization_id"])
    op.create_index("ix_resources_catalog_category", "resources_catalog", ["category"])
    op.create_index("ix_resources_catalog_criticality", "resources_catalog", ["criticality"])
    op.create_index("ix_resources_catalog_is_demo", "resources_catalog", ["is_demo"])
    op.create_index("ix_resources_catalog_created_at", "resources_catalog", ["created_at"])
    op.create_index("ix_resources_catalog_org_cat", "resources_catalog", ["organization_id", "category"])
    op.create_index("ix_resources_catalog_org_crit", "resources_catalog", ["organization_id", "criticality"])

    op.create_table(
        "resource_storage_locations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("external_source_id", sa.String(length=160), nullable=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("location_type", sa.String(length=48), nullable=False),
        sa.Column("linked_facility_id", sa.String(length=36), nullable=True),
        sa.Column("linked_shelter_id", sa.String(length=36), nullable=True),
        sa.Column("address_line", sa.String(length=300), nullable=True),
        sa.Column("city", sa.String(length=120), nullable=True),
        sa.Column("region_or_state", sa.String(length=120), nullable=True),
        sa.Column("postal_code", sa.String(length=40), nullable=True),
        sa.Column("country", sa.String(length=80), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("operational_status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column("verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_notes", sa.String(length=500), nullable=True),
        sa.Column("public_contact", sa.String(length=160), nullable=True),
        sa.Column("internal_contact_note", sa.String(length=500), nullable=True),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("source_reference", sa.String(length=300), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["linked_facility_id"], ["medical_facilities.id"], name="fk_res_storage_linked_facility_id"),
        sa.ForeignKeyConstraint(["linked_shelter_id"], ["shelters_safe_zones.id"], name="fk_res_storage_linked_shelter_id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "external_source_id", name="uq_res_storage_org_ext_id"),
    )
    op.create_index("ix_resource_storage_locations_organization_id", "resource_storage_locations", ["organization_id"])
    op.create_index("ix_resource_storage_locations_location_type", "resource_storage_locations", ["location_type"])
    op.create_index("ix_resource_storage_locations_linked_facility_id", "resource_storage_locations", ["linked_facility_id"])
    op.create_index("ix_resource_storage_locations_linked_shelter_id", "resource_storage_locations", ["linked_shelter_id"])
    op.create_index("ix_resource_storage_locations_operational_status", "resource_storage_locations", ["operational_status"])
    op.create_index("ix_resource_storage_locations_verification_status", "resource_storage_locations", ["verification_status"])
    op.create_index("ix_resource_storage_locations_is_demo", "resource_storage_locations", ["is_demo"])
    op.create_index("ix_resource_storage_locations_created_at", "resource_storage_locations", ["created_at"])
    op.create_index("ix_res_storage_org_type_verif", "resource_storage_locations", ["organization_id", "location_type", "verification_status"])
    op.create_index("ix_res_storage_org_ops", "resource_storage_locations", ["organization_id", "operational_status"])

    op.create_table(
        "resource_inventory_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("storage_location_id", sa.String(length=36), nullable=False),
        sa.Column("batch_lot_number", sa.String(length=100), nullable=True),
        sa.Column("batch_lot_key", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("expiry_date", sa.DateTime(timezone=True), nullable=True),
        sa.Column("total_recorded_quantity", sa.Float(), nullable=True),
        sa.Column("available_quantity", sa.Float(), nullable=True),
        sa.Column("reserved_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("dispatched_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("delivered_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("damaged_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("expired_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="unverified"),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_observation_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("source_name", sa.String(length=160), nullable=True),
        sa.Column("verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verification_notes", sa.String(length=500), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["resource_id"], ["resources_catalog.id"]),
        sa.ForeignKeyConstraint(["storage_location_id"], ["resource_storage_locations.id"]),
        sa.ForeignKeyConstraint(["verified_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "resource_id",
            "storage_location_id",
            "batch_lot_key",
            name="uq_res_inv_org_res_loc_batch",
        ),
    )
    op.create_index("ix_resource_inventory_items_organization_id", "resource_inventory_items", ["organization_id"])
    op.create_index("ix_resource_inventory_items_resource_id", "resource_inventory_items", ["resource_id"])
    op.create_index("ix_resource_inventory_items_storage_location_id", "resource_inventory_items", ["storage_location_id"])
    op.create_index("ix_resource_inventory_items_expiry_date", "resource_inventory_items", ["expiry_date"])
    op.create_index("ix_resource_inventory_items_verification_status", "resource_inventory_items", ["verification_status"])
    op.create_index("ix_resource_inventory_items_observed_at", "resource_inventory_items", ["observed_at"])
    op.create_index("ix_resource_inventory_items_is_demo", "resource_inventory_items", ["is_demo"])
    op.create_index("ix_res_inv_org_res_loc", "resource_inventory_items", ["organization_id", "resource_id", "storage_location_id"])
    op.create_index("ix_res_inv_org_verif", "resource_inventory_items", ["organization_id", "verification_status"])

    op.create_table(
        "resource_stock_movements",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("inventory_item_id", sa.String(length=36), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("storage_location_id", sa.String(length=36), nullable=False),
        sa.Column("movement_type", sa.String(length=48), nullable=False),
        sa.Column("quantity_delta", sa.Float(), nullable=True),
        sa.Column("quantity_after_total", sa.Float(), nullable=True),
        sa.Column("quantity_after_available", sa.Float(), nullable=True),
        sa.Column("quantity_after_reserved", sa.Float(), nullable=False, server_default="0"),
        sa.Column("quantity_after_dispatched", sa.Float(), nullable=False, server_default="0"),
        sa.Column("quantity_after_delivered", sa.Float(), nullable=False, server_default="0"),
        sa.Column("quantity_after_damaged", sa.Float(), nullable=False, server_default="0"),
        sa.Column("quantity_after_expired", sa.Float(), nullable=False, server_default="0"),
        sa.Column("reference_entity_type", sa.String(length=48), nullable=True),
        sa.Column("reference_entity_id", sa.String(length=36), nullable=True),
        sa.Column("actor_user_id", sa.String(length=36), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column(
            "provenance_source",
            sa.String(length=64),
            nullable=False,
            server_default="manual_operator_entry",
        ),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["resource_inventory_items.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["resource_id"], ["resources_catalog.id"]),
        sa.ForeignKeyConstraint(["storage_location_id"], ["resource_storage_locations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_stock_movements_organization_id", "resource_stock_movements", ["organization_id"])
    op.create_index("ix_resource_stock_movements_inventory_item_id", "resource_stock_movements", ["inventory_item_id"])
    op.create_index("ix_resource_stock_movements_resource_id", "resource_stock_movements", ["resource_id"])
    op.create_index("ix_resource_stock_movements_storage_location_id", "resource_stock_movements", ["storage_location_id"])
    op.create_index("ix_resource_stock_movements_movement_type", "resource_stock_movements", ["movement_type"])
    op.create_index("ix_resource_stock_movements_reference_entity_id", "resource_stock_movements", ["reference_entity_id"])
    op.create_index("ix_resource_stock_movements_observed_at", "resource_stock_movements", ["observed_at"])
    op.create_index("ix_resource_stock_movements_created_at", "resource_stock_movements", ["created_at"])
    op.create_index("ix_res_mov_inv_created", "resource_stock_movements", ["inventory_item_id", "created_at"])
    op.create_index("ix_res_mov_org_type", "resource_stock_movements", ["organization_id", "movement_type"])

    op.create_table(
        "resource_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("origin_type", sa.String(length=40), nullable=False),
        sa.Column("rescue_task_id", sa.String(length=36), nullable=True),
        sa.Column("facility_id", sa.String(length=36), nullable=True),
        sa.Column("shelter_id", sa.String(length=36), nullable=True),
        sa.Column("rescue_team_id", sa.String(length=36), nullable=True),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="medium"),
        sa.Column("justification", sa.Text(), nullable=False),
        sa.Column("required_by_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("requested_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("reviewed_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_reason", sa.String(length=500), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["medical_facilities.id"], name="fk_res_req_facility_id"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["requested_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["rescue_task_id"], ["rescue_tasks.id"], name="fk_res_req_rescue_task_id"),
        sa.ForeignKeyConstraint(["rescue_team_id"], ["rescue_teams.id"], name="fk_res_req_rescue_team_id"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["shelter_id"], ["shelters_safe_zones.id"], name="fk_res_req_shelter_id"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_res_req_org_idempotency"),
    )
    op.create_index("ix_resource_requests_organization_id", "resource_requests", ["organization_id"])
    op.create_index("ix_resource_requests_origin_type", "resource_requests", ["origin_type"])
    op.create_index("ix_resource_requests_rescue_task_id", "resource_requests", ["rescue_task_id"])
    op.create_index("ix_resource_requests_facility_id", "resource_requests", ["facility_id"])
    op.create_index("ix_resource_requests_shelter_id", "resource_requests", ["shelter_id"])
    op.create_index("ix_resource_requests_rescue_team_id", "resource_requests", ["rescue_team_id"])
    op.create_index("ix_resource_requests_priority", "resource_requests", ["priority"])
    op.create_index("ix_resource_requests_status", "resource_requests", ["status"])
    op.create_index("ix_resource_requests_is_demo", "resource_requests", ["is_demo"])
    op.create_index("ix_resource_requests_created_at", "resource_requests", ["created_at"])
    op.create_index("ix_res_req_org_status", "resource_requests", ["organization_id", "status"])
    op.create_index("ix_res_req_org_prio", "resource_requests", ["organization_id", "priority"])

    op.create_table(
        "resource_request_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("requested_quantity", sa.Float(), nullable=False),
        sa.Column("approved_quantity", sa.Float(), nullable=True),
        sa.Column("allocated_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("dispatched_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("delivered_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("verified_delivered_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("shortage_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["request_id"], ["resource_requests.id"]),
        sa.ForeignKeyConstraint(["resource_id"], ["resources_catalog.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_request_items_request_id", "resource_request_items", ["request_id"])
    op.create_index("ix_resource_request_items_organization_id", "resource_request_items", ["organization_id"])
    op.create_index("ix_resource_request_items_resource_id", "resource_request_items", ["resource_id"])
    op.create_index("ix_res_req_items_req_res", "resource_request_items", ["request_id", "resource_id"])

    op.create_table(
        "resource_allocations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("request_item_id", sa.String(length=36), nullable=False),
        sa.Column("inventory_item_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("allocated_quantity", sa.Float(), nullable=False),
        sa.Column("dispatched_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="allocated"),
        sa.Column("allocated_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["allocated_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["resource_inventory_items.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["request_id"], ["resource_requests.id"]),
        sa.ForeignKeyConstraint(["request_item_id"], ["resource_request_items.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_res_alloc_org_idempotency"),
    )
    op.create_index("ix_resource_allocations_organization_id", "resource_allocations", ["organization_id"])
    op.create_index("ix_resource_allocations_request_id", "resource_allocations", ["request_id"])
    op.create_index("ix_resource_allocations_request_item_id", "resource_allocations", ["request_item_id"])
    op.create_index("ix_resource_allocations_inventory_item_id", "resource_allocations", ["inventory_item_id"])
    op.create_index("ix_resource_allocations_status", "resource_allocations", ["status"])
    op.create_index("ix_resource_allocations_created_at", "resource_allocations", ["created_at"])
    op.create_index("ix_res_alloc_org_req", "resource_allocations", ["organization_id", "request_id"])
    op.create_index("ix_res_alloc_inv_status", "resource_allocations", ["inventory_item_id", "status"])

    op.create_table(
        "resource_dispatches",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("allocation_id", sa.String(length=36), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.Column("inventory_item_id", sa.String(length=36), nullable=False),
        sa.Column("destination_kind", sa.String(length=40), nullable=False),
        sa.Column("destination_storage_id", sa.String(length=36), nullable=True),
        sa.Column("destination_facility_id", sa.String(length=36), nullable=True),
        sa.Column("destination_shelter_id", sa.String(length=36), nullable=True),
        sa.Column("destination_task_id", sa.String(length=36), nullable=True),
        sa.Column("destination_label", sa.String(length=200), nullable=False),
        sa.Column("dispatched_quantity", sa.Float(), nullable=False),
        sa.Column("delivered_quantity", sa.Float(), nullable=True),
        sa.Column("damaged_in_transit_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("shortage_quantity", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="dispatched"),
        sa.Column("transport_reference", sa.String(length=160), nullable=True),
        sa.Column("dispatched_by_user_id", sa.String(length=36), nullable=False),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("in_transit_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_notes", sa.String(length=500), nullable=True),
        sa.Column("delivery_verified_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("delivery_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivery_verification_notes", sa.String(length=500), nullable=True),
        sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["allocation_id"], ["resource_allocations.id"]),
        sa.ForeignKeyConstraint(["delivered_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["delivery_verified_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["destination_facility_id"], ["medical_facilities.id"], name="fk_res_disp_dest_facility_id"),
        sa.ForeignKeyConstraint(["destination_shelter_id"], ["shelters_safe_zones.id"], name="fk_res_disp_dest_shelter_id"),
        sa.ForeignKeyConstraint(["destination_storage_id"], ["resource_storage_locations.id"], name="fk_res_disp_dest_storage_id"),
        sa.ForeignKeyConstraint(["destination_task_id"], ["rescue_tasks.id"], name="fk_res_disp_dest_task_id"),
        sa.ForeignKeyConstraint(["dispatched_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["inventory_item_id"], ["resource_inventory_items.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["request_id"], ["resource_requests.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_resource_dispatches_organization_id", "resource_dispatches", ["organization_id"])
    op.create_index("ix_resource_dispatches_allocation_id", "resource_dispatches", ["allocation_id"])
    op.create_index("ix_resource_dispatches_request_id", "resource_dispatches", ["request_id"])
    op.create_index("ix_resource_dispatches_inventory_item_id", "resource_dispatches", ["inventory_item_id"])
    op.create_index("ix_resource_dispatches_status", "resource_dispatches", ["status"])
    op.create_index("ix_resource_dispatches_created_at", "resource_dispatches", ["created_at"])
    op.create_index("ix_res_disp_org_status", "resource_dispatches", ["organization_id", "status"])
    op.create_index("ix_res_disp_req_status", "resource_dispatches", ["request_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_res_disp_req_status", table_name="resource_dispatches")
    op.drop_index("ix_res_disp_org_status", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_created_at", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_status", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_inventory_item_id", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_request_id", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_allocation_id", table_name="resource_dispatches")
    op.drop_index("ix_resource_dispatches_organization_id", table_name="resource_dispatches")
    op.drop_table("resource_dispatches")

    op.drop_index("ix_res_alloc_inv_status", table_name="resource_allocations")
    op.drop_index("ix_res_alloc_org_req", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_created_at", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_status", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_inventory_item_id", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_request_item_id", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_request_id", table_name="resource_allocations")
    op.drop_index("ix_resource_allocations_organization_id", table_name="resource_allocations")
    op.drop_table("resource_allocations")

    op.drop_index("ix_res_req_items_req_res", table_name="resource_request_items")
    op.drop_index("ix_resource_request_items_resource_id", table_name="resource_request_items")
    op.drop_index("ix_resource_request_items_organization_id", table_name="resource_request_items")
    op.drop_index("ix_resource_request_items_request_id", table_name="resource_request_items")
    op.drop_table("resource_request_items")

    op.drop_index("ix_res_req_org_prio", table_name="resource_requests")
    op.drop_index("ix_res_req_org_status", table_name="resource_requests")
    op.drop_index("ix_resource_requests_created_at", table_name="resource_requests")
    op.drop_index("ix_resource_requests_is_demo", table_name="resource_requests")
    op.drop_index("ix_resource_requests_status", table_name="resource_requests")
    op.drop_index("ix_resource_requests_priority", table_name="resource_requests")
    op.drop_index("ix_resource_requests_rescue_team_id", table_name="resource_requests")
    op.drop_index("ix_resource_requests_shelter_id", table_name="resource_requests")
    op.drop_index("ix_resource_requests_facility_id", table_name="resource_requests")
    op.drop_index("ix_resource_requests_rescue_task_id", table_name="resource_requests")
    op.drop_index("ix_resource_requests_origin_type", table_name="resource_requests")
    op.drop_index("ix_resource_requests_organization_id", table_name="resource_requests")
    op.drop_table("resource_requests")

    op.drop_index("ix_res_mov_org_type", table_name="resource_stock_movements")
    op.drop_index("ix_res_mov_inv_created", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_created_at", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_observed_at", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_reference_entity_id", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_movement_type", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_storage_location_id", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_resource_id", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_inventory_item_id", table_name="resource_stock_movements")
    op.drop_index("ix_resource_stock_movements_organization_id", table_name="resource_stock_movements")
    op.drop_table("resource_stock_movements")

    op.drop_index("ix_res_inv_org_verif", table_name="resource_inventory_items")
    op.drop_index("ix_res_inv_org_res_loc", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_is_demo", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_observed_at", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_verification_status", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_expiry_date", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_storage_location_id", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_resource_id", table_name="resource_inventory_items")
    op.drop_index("ix_resource_inventory_items_organization_id", table_name="resource_inventory_items")
    op.drop_table("resource_inventory_items")

    op.drop_index("ix_res_storage_org_ops", table_name="resource_storage_locations")
    op.drop_index("ix_res_storage_org_type_verif", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_created_at", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_is_demo", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_verification_status", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_operational_status", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_linked_shelter_id", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_linked_facility_id", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_location_type", table_name="resource_storage_locations")
    op.drop_index("ix_resource_storage_locations_organization_id", table_name="resource_storage_locations")
    op.drop_table("resource_storage_locations")

    op.drop_index("ix_resources_catalog_org_crit", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_org_cat", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_created_at", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_is_demo", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_criticality", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_category", table_name="resources_catalog")
    op.drop_index("ix_resources_catalog_organization_id", table_name="resources_catalog")
    op.drop_table("resources_catalog")
