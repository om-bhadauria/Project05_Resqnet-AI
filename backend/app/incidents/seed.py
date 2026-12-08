from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.core.models import IncidentModel, OrganizationModel, RescueTeamModel, UserModel


DEMO_ORGANIZATION_ID = "20000000-0000-4000-8000-000000000001"


def seed_demo_data(session: Session, demo_password: str) -> None:
    organization = session.get(OrganizationModel, DEMO_ORGANIZATION_ID)
    if organization is None:
        session.add(
            OrganizationModel(
                id=DEMO_ORGANIZATION_ID,
                name="RESQNET Demo Response Organization",
                is_demo=True,
            )
        )
        session.flush()
    if session.scalar(select(UserModel.id).where(UserModel.email == "citizen@demo.resqnet.local")) is None:
        password_hash = hash_password(demo_password)
        session.add_all(
            [
                UserModel(id="40000000-0000-4000-8000-000000000001", organization_id=DEMO_ORGANIZATION_ID, email="citizen@demo.resqnet.local", password_hash=password_hash, role="citizen", is_active=True),
                UserModel(id="40000000-0000-4000-8000-000000000002", organization_id=DEMO_ORGANIZATION_ID, email="verifier@demo.resqnet.local", password_hash=password_hash, role="verifier", is_active=True),
                UserModel(id="40000000-0000-4000-8000-000000000003", organization_id=DEMO_ORGANIZATION_ID, email="operator@demo.resqnet.local", password_hash=password_hash, role="rescue_operator", is_active=True),
                UserModel(id="40000000-0000-4000-8000-000000000004", organization_id=DEMO_ORGANIZATION_ID, email="coordinator@demo.resqnet.local", password_hash=password_hash, role="coordinator", is_active=True),
            ]
        )
    if session.scalar(select(RescueTeamModel.id).where(RescueTeamModel.organization_id == DEMO_ORGANIZATION_ID)) is None:
        session.add_all(
            [
                RescueTeamModel(id="30000000-0000-4000-8000-000000000001", organization_id=DEMO_ORGANIZATION_ID, name="Delta-07", capability="Water rescue", availability="available", is_demo=True),
                RescueTeamModel(id="30000000-0000-4000-8000-000000000002", organization_id=DEMO_ORGANIZATION_ID, name="Echo-12", capability="Traffic support", availability="monitoring", is_demo=True),
                RescueTeamModel(id="30000000-0000-4000-8000-000000000003", organization_id=DEMO_ORGANIZATION_ID, name="Foxtrot-03", capability="Medical support", availability="available", is_demo=True),
            ]
        )
    from app.hospitals.seed import seed_demo_facilities
    from app.shelters.seed import seed_demo_shelters
    from app.resources.seed import seed_demo_resources

    seed_demo_facilities(session, DEMO_ORGANIZATION_ID)
    seed_demo_shelters(session, DEMO_ORGANIZATION_ID)
    session.flush()
    seed_demo_resources(session, DEMO_ORGANIZATION_ID)
    if session.scalar(select(IncidentModel.id).limit(1)) is not None:
        return
    session.add_all(
        [
            IncidentModel(id="10000000-0000-4000-8000-000000000001", organization_id=DEMO_ORGANIZATION_ID, category="flood", description="Demo report: floodwater is obstructing the service road near the river crossing.", location_label="Riverside Ward 4 (demo area)", latitude=12.9716, longitude=77.5946, location_wkt="POINT(77.5946 12.9716)", observed_at=datetime(2026, 10, 27, 7, 30, tzinfo=timezone.utc), reported_at=datetime(2026, 10, 27, 7, 35, tzinfo=timezone.utc), observed_status="active", estimated_risk="high", verification_status="verified", source="seeded_demo", is_demo=True),
            IncidentModel(id="10000000-0000-4000-8000-000000000002", organization_id=DEMO_ORGANIZATION_ID, category="urban_waterlogging", description="Demo report: standing water has reduced vehicle access at the underpass.", location_label="Central Underpass (demo area)", latitude=12.9782, longitude=77.6071, location_wkt="POINT(77.6071 12.9782)", observed_at=datetime(2026, 10, 27, 7, 5, tzinfo=timezone.utc), reported_at=datetime(2026, 10, 27, 7, 10, tzinfo=timezone.utc), observed_status="triaged", estimated_risk="elevated", verification_status="corroborated", source="seeded_demo", is_demo=True),
            IncidentModel(id="10000000-0000-4000-8000-000000000003", organization_id=DEMO_ORGANIZATION_ID, category="flood", description="Demo report: shallow roadside water was observed after rainfall near the market.", location_label="East Market Road (demo area)", latitude=12.9661, longitude=77.6014, location_wkt="POINT(77.6014 12.9661)", observed_at=datetime(2026, 10, 27, 6, 20, tzinfo=timezone.utc), reported_at=datetime(2026, 10, 27, 6, 25, tzinfo=timezone.utc), observed_status="reported", estimated_risk="lower", verification_status="unverified", source="seeded_demo", is_demo=True),
            IncidentModel(id="10000000-0000-4000-8000-000000000004", organization_id=DEMO_ORGANIZATION_ID, category="urban_waterlogging", description="Demo report: drainage obstruction has been reported, awaiting review.", location_label="North Transit Loop (demo area)", latitude=12.9859, longitude=77.5887, location_wkt="POINT(77.5887 12.9859)", observed_at=datetime(2026, 10, 27, 5, 45, tzinfo=timezone.utc), reported_at=datetime(2026, 10, 27, 5, 50, tzinfo=timezone.utc), observed_status="reported", estimated_risk="unknown", verification_status="under_review", source="seeded_demo", is_demo=True),
        ]
    )

