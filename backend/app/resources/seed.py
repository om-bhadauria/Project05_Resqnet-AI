from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import (
    ResourceCatalogModel,
    ResourceInventoryItemModel,
    ResourceRequestItemModel,
    ResourceRequestModel,
    ResourceStockMovementModel,
    ResourceStorageLocationModel,
)


DEMO_RES_WATER_ID = "70000000-0000-4000-8000-000000000001"
DEMO_RES_MED_ID = "70000000-0000-4000-8000-000000000002"
DEMO_RES_PUMP_ID = "70000000-0000-4000-8000-000000000003"
DEMO_LOC_CENTRAL_ID = "71000000-0000-4000-8000-000000000001"
DEMO_LOC_HOSP_STORE_ID = "71000000-0000-4000-8000-000000000002"


def seed_demo_resources(session: Session, organization_id: str) -> None:
    """Seed clearly labeled demo resources, storage locations, stock lots, and a sample request."""

    if (
        session.scalar(
            select(ResourceCatalogModel.id)
            .where(ResourceCatalogModel.organization_id == organization_id)
            .limit(1)
        )
        is not None
    ):
        return

    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    inv_1_id = "72000000-0000-4000-8000-000000000001"
    inv_2_id = "72000000-0000-4000-8000-000000000002"
    inv_3_id = "72000000-0000-4000-8000-000000000003"
    req_1_id = "74000000-0000-4000-8000-000000000001"

    session.add_all(
        [
            ResourceCatalogModel(
                id=DEMO_RES_WATER_ID,
                organization_id=organization_id,
                sku_or_reference="DEMO-WAT-001",
                name="Potable Drinking Water Canisters (Demo)",
                category="drinking_water",
                description="Sealed 20L emergency drinking water containers.",
                unit_of_measurement="litres",
                criticality="critical",
                storage_requirements="cool_shaded_dry",
                expiry_applicable=True,
                low_stock_threshold=400.0,
                provenance_source="seeded_demo",
                source_name="RESQNET Demo Logistics Fixture",
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceCatalogModel(
                id=DEMO_RES_MED_ID,
                organization_id=organization_id,
                sku_or_reference="DEMO-MED-002",
                name="Emergency Trauma First-Aid Kits (Demo)",
                category="first_aid_supplies",
                description="Field dressings, ORS, and sterile trauma packs.",
                unit_of_measurement="kits",
                criticality="high",
                storage_requirements="dry_temperature_controlled",
                expiry_applicable=True,
                low_stock_threshold=25.0,
                provenance_source="seeded_demo",
                source_name="RESQNET Demo Logistics Fixture",
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceCatalogModel(
                id=DEMO_RES_PUMP_ID,
                organization_id=organization_id,
                sku_or_reference="DEMO-EQP-003",
                name="Portable Dewatering Pumps (Demo)",
                category="rescue_equipment",
                description="Diesel-driven portable flood dewatering pump units.",
                unit_of_measurement="units",
                criticality="high",
                storage_requirements="ventilated_machinery_bay",
                expiry_applicable=False,
                low_stock_threshold=3.0,
                provenance_source="seeded_demo",
                source_name="RESQNET Demo Logistics Fixture",
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceStorageLocationModel(
                id=DEMO_LOC_CENTRAL_ID,
                organization_id=organization_id,
                external_source_id="DEMO-WH-001",
                name="Central Relief Logistics Depot (Demo)",
                location_type="central_warehouse",
                address_line="18 Freight Terminal Rd",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9698,
                longitude=77.5904,
                operational_status="operational",
                verification_status="verified",
                verified_at=now,
                provenance_source="seeded_demo",
                source_name="RESQNET Demo Logistics Fixture",
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceStorageLocationModel(
                id=DEMO_LOC_HOSP_STORE_ID,
                organization_id=organization_id,
                external_source_id="DEMO-HSP-STORE-002",
                name="Riverside Trauma Annex Storage (Demo)",
                location_type="hospital_storage",
                linked_facility_id="50000000-0000-4000-8000-000000000001",
                address_line="104 Riverfront Emergency Way",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9765,
                longitude=77.5993,
                operational_status="operational",
                verification_status="pending_verification",
                provenance_source="seeded_demo",
                source_name="RESQNET Demo Logistics Fixture",
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    session.flush()

    session.add_all(
        [
            ResourceInventoryItemModel(
                id=inv_1_id,
                organization_id=organization_id,
                resource_id=DEMO_RES_WATER_ID,
                storage_location_id=DEMO_LOC_CENTRAL_ID,
                batch_lot_number="LOT-W-2026-01",
                batch_lot_key="LOT-W-2026-01",
                expiry_date=now + timedelta(days=180),
                total_recorded_quantity=2000.0,
                available_quantity=2000.0,
                verification_status="verified",
                observed_at=now,
                provenance_source="seeded_demo",
                source_name="Demo Depot Physical Count",
                verified_at=now,
                version=1,
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceInventoryItemModel(
                id=inv_2_id,
                organization_id=organization_id,
                resource_id=DEMO_RES_MED_ID,
                storage_location_id=DEMO_LOC_HOSP_STORE_ID,
                batch_lot_number="LOT-M-2026-09",
                batch_lot_key="LOT-M-2026-09",
                expiry_date=now + timedelta(days=15),
                total_recorded_quantity=18.0,
                available_quantity=18.0,
                verification_status="unverified",
                observed_at=now,
                provenance_source="seeded_demo",
                source_name="Demo Hospital Annex Check",
                version=1,
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
            ResourceInventoryItemModel(
                id=inv_3_id,
                organization_id=organization_id,
                resource_id=DEMO_RES_PUMP_ID,
                storage_location_id=DEMO_LOC_CENTRAL_ID,
                batch_lot_number=None,
                batch_lot_key="",
                expiry_date=None,
                total_recorded_quantity=None,
                available_quantity=None,
                verification_status="unavailable",
                observed_at=None,
                provenance_source="seeded_demo",
                source_name="Awaiting depot physical audit",
                version=1,
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    session.flush()

    session.add_all(
        [
            ResourceStockMovementModel(
                id="73000000-0000-4000-8000-000000000001",
                organization_id=organization_id,
                inventory_item_id=inv_1_id,
                resource_id=DEMO_RES_WATER_ID,
                storage_location_id=DEMO_LOC_CENTRAL_ID,
                movement_type="observation",
                quantity_delta=2000.0,
                quantity_after_total=2000.0,
                quantity_after_available=2000.0,
                reason="Initial seeded demo physical water stock verification.",
                provenance_source="seeded_demo",
                observed_at=now,
                is_demo=True,
                created_at=now,
            ),
            ResourceRequestModel(
                id=req_1_id,
                organization_id=organization_id,
                origin_type="shelter",
                shelter_id="60000000-0000-4000-8000-000000000001",
                priority="high",
                justification="Demo supply request for North Sector shelter drinking water replenishment.",
                status="submitted",
                requested_by_user_id="40000000-0000-4000-8000-000000000004",
                version=1,
                is_demo=True,
                created_at=now,
                updated_at=now,
            ),
        ]
    )
    session.flush()
    session.add(
        ResourceRequestItemModel(
            id="75000000-0000-4000-8000-000000000001",
            request_id=req_1_id,
            organization_id=organization_id,
            resource_id=DEMO_RES_WATER_ID,
            requested_quantity=500.0,
            notes="25 containers of 20L water requested (demo fixture).",
        )
    )
