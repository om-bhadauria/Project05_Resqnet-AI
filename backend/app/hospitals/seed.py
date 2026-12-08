from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import (
    FacilityCapacityObservationModel,
    MedicalFacilityModel,
)


DEMO_FACILITY_1_ID = "50000000-0000-4000-8000-000000000001"
DEMO_FACILITY_2_ID = "50000000-0000-4000-8000-000000000002"
DEMO_FACILITY_3_ID = "50000000-0000-4000-8000-000000000003"


def seed_demo_facilities(session: Session, organization_id: str) -> None:
    """Seed clearly labeled demo medical facilities for demonstration workflows only."""

    if (
        session.scalar(
            select(MedicalFacilityModel.id)
            .where(MedicalFacilityModel.organization_id == organization_id)
            .limit(1)
        )
        is not None
    ):
        return

    observed_demo = datetime(2026, 12, 7, 6, 0, tzinfo=timezone.utc)
    obs_1_id = "51000000-0000-4000-8000-000000000001"

    session.add_all(
        [
            MedicalFacilityModel(
                id=DEMO_FACILITY_1_ID,
                organization_id=organization_id,
                external_source_id="DEMO-MED-001",
                name="Riverside General Trauma Center (Demo Facility)",
                facility_type="trauma_center",
                address_line="104 Riverfront Emergency Way",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9765,
                longitude=77.5993,
                operational_status="operational",
                emergency_department_status="available",
                services_capabilities=["emergency", "trauma", "icu", "water_rescue_intake"],
                public_contact="+91-000-000-0101 (Demo)",
                dispatch_contact_note="Demo desk extension 401 (internal only)",
                verification_status="verified",
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Registry",
                latest_capacity_observation_id=obs_1_id,
                verified_at=observed_demo,
                last_status_updated_at=observed_demo,
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
            MedicalFacilityModel(
                id=DEMO_FACILITY_2_ID,
                organization_id=organization_id,
                external_source_id="DEMO-MED-002",
                name="East Market Community Clinic (Demo Facility)",
                facility_type="clinic",
                address_line="48 East Market Cross",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9678,
                longitude=77.6042,
                operational_status="limited",
                emergency_department_status="limited",
                services_capabilities=["triage", "first_aid", "pediatrics"],
                public_contact="+91-000-000-0102 (Demo)",
                verification_status="verified",
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Registry",
                verified_at=observed_demo,
                last_status_updated_at=observed_demo,
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
            MedicalFacilityModel(
                id=DEMO_FACILITY_3_ID,
                organization_id=organization_id,
                external_source_id="DEMO-MED-003",
                name="North Ward Field Medical Post (Demo Facility)",
                facility_type="field_hospital",
                address_line="North Transit Staging Yard",
                city="Bengaluru",
                region_or_state="Karnataka",
                country="IN",
                latitude=12.9892,
                longitude=77.5914,
                operational_status="unknown",
                emergency_department_status="unknown",
                services_capabilities=["emergency", "oxygen_support"],
                verification_status="pending_verification",
                provenance_source="seeded_demo",
                source_name="RESQNET Seeded Demo Registry",
                is_demo=True,
                created_at=observed_demo,
                updated_at=observed_demo,
            ),
        ]
    )
    session.flush()

    session.add(
        FacilityCapacityObservationModel(
            id=obs_1_id,
            facility_id=DEMO_FACILITY_1_ID,
            organization_id=organization_id,
            total_beds=120,
            available_beds=18,
            icu_beds=24,
            available_icu_beds=4,
            ambulance_diversion_status="accepting",
            emergency_department_status="available",
            operational_status_snapshot="operational",
            capacity_verification_status="verified",
            provenance_source="seeded_demo",
            source_name="RESQNET Seeded Demo Registry",
            notes="Synthetic demo capacity snapshot; expires after staleness window.",
            observed_at=observed_demo,
            verified_at=observed_demo,
            is_demo=True,
            created_at=observed_demo,
        )
    )
