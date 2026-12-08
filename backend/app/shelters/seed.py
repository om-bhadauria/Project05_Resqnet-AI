from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import (
    ShelterCapacityObservationModel,
    ShelterSafeZoneModel,
)
from app.shelters.schemas import normalize_capabilities


DEMO_SHELTER_1_ID = "60000000-0000-4000-8000-000000000001"
DEMO_SAFE_ZONE_1_ID = "60000000-0000-4000-8000-000000000002"
DEMO_SHELTER_2_ID = "60000000-0000-4000-8000-000000000003"


def seed_demo_shelters(session: Session, organization_id: str) -> None:
    """Seed clearly labeled demo shelters and safe zones for demonstration workflows only."""

    if (
        session.scalar(
            select(ShelterSafeZoneModel.id)
            .where(ShelterSafeZoneModel.organization_id == organization_id)
            .limit(1)
        )
        is not None
    ):
        return

    observed_demo = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
    obs_1_id = "61000000-0000-4000-8000-000000000001"

    session.add_all(
        [
            ShelterSafeZoneModel(
                id=DEMO_SHELTER_1_ID,
                organization_id=organization_id,
                external_source_id="DEMO-SHL-001",
                location_kind="shelter",
                facility_type="designated_school_building",
                name="Koramangala Civic School Shelter (Demo Shelter)",
                description="Designated demonstration evacuation shelter inside civic school hall.",
                address_line="18 Civic Center Avenue",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9352,
                longitude=77.6245,
                public_contact="+91-000-000-0201 (Demo)",
                internal_operational_note="Demo shelter desk channel 3 (internal only)",
                operational_status="operational",
                verification_status="verified",
                physical_safety_assessed=False,
                physical_safety_note="Synthetic demo fixture; ground structural inspection not performed.",
                essential_capabilities=normalize_capabilities(
                    {
                        "drinking_water": "available",
                        "toilets": "available",
                        "electricity": "available",
                        "food_availability": "available",
                        "first_aid": "available",
                        "sleeping_arrangements": "available",
                        "wheelchair_accessibility": "available",
                        "disability_accessibility": "available",
                    },
                    location_kind="shelter",
                ),
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Shelter Registry",
                latest_capacity_observation_id=obs_1_id,
                verified_at=observed_demo,
                last_status_updated_at=observed_demo,
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
            ShelterSafeZoneModel(
                id=DEMO_SAFE_ZONE_1_ID,
                organization_id=organization_id,
                external_source_id="DEMO-SZ-001",
                location_kind="safe_zone",
                facility_type="designated_safe_zone",
                name="Cubbon High Ground Assembly Plaza (Demo Safe Zone)",
                description="Open-air demonstration assembly point; no overnight sleeping accommodation.",
                address_line="High Ground Assembly Ground",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9763,
                longitude=77.5929,
                public_contact="+91-000-000-0202 (Demo)",
                operational_status="operational",
                verification_status="verified",
                physical_safety_assessed=False,
                essential_capabilities=normalize_capabilities(
                    {
                        "drinking_water": "available",
                        "toilets": "available",
                        "transportation_access": "available",
                        "wheelchair_accessibility": "available",
                        "sleeping_arrangements": "not_applicable",
                    },
                    location_kind="safe_zone",
                ),
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Safe Zone Registry",
                verified_at=observed_demo,
                last_status_updated_at=observed_demo,
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
            ShelterSafeZoneModel(
                id=DEMO_SHELTER_2_ID,
                organization_id=organization_id,
                external_source_id="DEMO-SHL-002",
                location_kind="shelter",
                facility_type="community_shelter",
                name="East Canal Relief Camp (Demo Pending)",
                description="Candidate demonstration relief camp awaiting verifier review.",
                address_line="East Canal Road",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9685,
                longitude=77.6380,
                operational_status="unknown",
                verification_status="pending_verification",
                physical_safety_assessed=False,
                essential_capabilities=normalize_capabilities({}, location_kind="shelter"),
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Shelter Registry",
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
        ]
    )
    session.flush()

    session.add(
        ShelterCapacityObservationModel(
            id=obs_1_id,
            shelter_id=DEMO_SHELTER_1_ID,
            organization_id=organization_id,
            total_capacity=250,
            current_occupancy=95,
            available_capacity=155,
            operational_status_snapshot="operational",
            capacity_verification_status="verified",
            provenance_source="seeded_demo",
            source_name="RESQNET Seeded Demo Shelter Registry",
            notes="Synthetic demo occupancy snapshot.",
            observed_at=observed_demo,
            verified_at=observed_demo,
            is_demo=True,
            created_at=observed_demo,
        )
    )
