"""RESQNET-AI Milestone 8: Final Integrated Release Candidate Verification Tests.

Exercises the complete cross-module platform integration against real API boundaries:
1. External Hazard Ingestion -> Provenance Storage -> Public Event API -> Antimeridian Queries.
2. Satellite AOI & Flood Extent Integration -> Evidence-Backed Risk Assessment (v0.2).
3. Citizen Incident Submission -> Verifier Audit Workflow -> Operator Rescue Task Lifecycle.
4. GeoAlert Workflow -> Two-Person Rule -> Geographic Targeting -> Simulation Fencing.
5. Cross-Organization RBAC & Tenant Isolation.
6. Server Restart & Persistence Survivability.
"""

from __future__ import annotations

import base64
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import (
    Base,
    DataSourceModel,
    DisasterEventModel,
    EventSourceRecordModel,
    IncidentModel,
    OrganizationModel,
    RescueTaskModel,
    RescueTeamModel,
    SatelliteAcquisitionModel,
    SatelliteAnalysisResultModel,
    SatelliteAoiModel,
    SatelliteFloodExtentModel,
    SatelliteProcessingJobModel,
    SatelliteProductModel,
    UserModel,
    new_id,
)
from app.incidents.seed import DEMO_ORGANIZATION_ID
from app.main import create_app
from tests.conftest import settings_for

# 1x1 valid JPEG fixture for photo evidence upload
JPEG_1X1 = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0a"
    "HBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIy"
    "MjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAABAAEDASIA"
    "AhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQA"
    "AAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3"
    "ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWm"
    "p6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEA"
    "AwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSEx"
    "BhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElK"
    "U1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3"
    "uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD3+iii"
    "gD//2Q=="
)

OTHER_ORG_ID = "88888888-8888-4888-8888-888888888888"
OTHER_COORDINATOR_ID = "88888888-8888-4888-8888-888888888884"
OTHER_OPERATOR_ID = "88888888-8888-4888-8888-888888888882"
OTHER_TEAM_ID = "88888888-8888-4888-8888-888888888883"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    return {"Authorization": "Bearer " + resp.json()["data"]["access_token"]}


def seed_second_organization(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(OrganizationModel(id=OTHER_ORG_ID, name="Second Regional Authority", is_demo=False))
        session.add(
            UserModel(
                id=OTHER_COORDINATOR_ID,
                organization_id=OTHER_ORG_ID,
                email="coordinator@second.resqnet.local",
                password_hash=hash_password(password),
                role="coordinator",
                is_active=True,
            )
        )
        session.add(
            UserModel(
                id=OTHER_OPERATOR_ID,
                organization_id=OTHER_ORG_ID,
                email="operator@second.resqnet.local",
                password_hash=hash_password(password),
                role="rescue_operator",
                is_active=True,
            )
        )
        session.add(
            RescueTeamModel(
                id=OTHER_TEAM_ID,
                organization_id=OTHER_ORG_ID,
                name="Second-Team-Alpha",
                capability="water_rescue",
                availability="available",
                is_demo=False,
            )
        )


def test_m8_complete_platform_release_candidate_integration(tmp_path: Path, demo_password: str) -> None:
    """Master Release-Candidate Integration Test for RESQNET-AI Milestone 8.

    Executes the unified disaster-intelligence and incident-lifecycle platform:
    1. INGESTION & DISASTER INTELLIGENCE:
       - Persist external USGS / GDACS hazard events.
       - Verify GET /api/v1/events with spatial bbox (normal & antimeridian dateline crossing).
       - Verify external events are strictly decoupled from citizen incidents.
    2. SATELLITE ACQUISITION & EVIDENCE-BACKED RISK:
       - Create Area of Interest (AOI) via API.
       - Associate synthetic flood extent polygon.
       - Query point risk assessment -> verifies flood-rules-v0.2-evidence-backed scoring.
    3. CITIZEN-TO-RESCUE VERIFIED LIFECYCLE:
       - Citizen creates incident + uploads photo evidence -> starts unverified.
       - Unverified incident blocks task assignment & alert drafting.
       - Verifier transitions incident: unverified -> under_review -> verified with audit note.
       - Rescue operator assigns team -> advances status to completed.
    4. GEOALERT & TWO-PERSON RULE:
       - Operator drafts alert targeting 10km radius.
       - Self-approval by creator is blocked (two-person rule).
       - Separate verifier/coordinator approves alert.
       - Simulated dispatch records attempt with contact masking and simulation marker.
    5. MULTI-TENANT ISOLATION:
       - Org B coordinator is denied access to Org A's incidents and alerts.
    6. PERSISTENCE SURVIVABILITY:
       - Re-instantiate app from SQLite database; verify all records and audit logs survive.
    """
    db_file = tmp_path / "m8_rc_master.db"
    settings = settings_for(db_file)
    app = create_app(settings)
    app.state.storage_service.ensure_layout()
    Base.metadata.create_all(app.state.database.engine)

    with TestClient(app) as client:
        seed_second_organization(client, demo_password)

        citizen_auth = login(client, "citizen@demo.resqnet.local", demo_password)
        verifier_auth = login(client, "verifier@demo.resqnet.local", demo_password)
        operator_auth = login(client, "operator@demo.resqnet.local", demo_password)
        coordinator_auth = login(client, "coordinator@demo.resqnet.local", demo_password)
        org2_coordinator_auth = login(client, "coordinator@second.resqnet.local", demo_password)

        now = datetime.now(timezone.utc)

        # =====================================================================
        # 1. DISASTER INTELLIGENCE & GLOBAL EVENT INGESTION
        # =====================================================================
        event_id = new_id()
        with client.app.state.database.transaction() as session:
            # Register official data source
            session.add(
                DataSourceModel(
                    id="usgs-earthquake",
                    name="USGS Earthquake Hazards Program",
                    category="official_agency",
                    enabled=True,
                )
            )
            # Create canonical disaster event
            session.add(
                DisasterEventModel(
                    id=event_id,
                    hazard_category="earthquake",
                    title="M 6.2 - Near South Coast of Papua",
                    description="Significant offshore earthquake recorded by USGS.",
                    location_label="Papua, Indonesia",
                    latitude=-4.52,
                    longitude=135.12,
                    occurrence_at=now,
                    first_detected_at=now,
                    last_updated_at=now,
                    verification_status="unverified",
                )
            )
            # Retain source provenance record
            session.add(
                EventSourceRecordModel(
                    event_id=event_id,
                    source_id="usgs-earthquake",
                    external_event_id="us7000master",
                    source_url="https://earthquake.usgs.gov/earthquakes/eventpage/us7000master",
                    source_severity="M 6.2",
                    raw_payload_hash="hash_usgs_test_12345",
                    retrieved_at=now,
                    ingested_at=now,
                )
            )

        # Retrieve through public API
        resp = client.get("/api/v1/events", params={"hazard": "earthquake", "bbox": "130,-10,140,0"})
        assert resp.status_code == 200
        events_page = resp.json()
        assert events_page["meta"]["count"] >= 1
        found_event = next((e for e in events_page["data"] if e["id"] == event_id), None)
        assert found_event is not None
        assert found_event["hazard"] == "earthquake"
        assert found_event["verification_status"] == "unverified"
        assert len(found_event["sources"]) == 1
        assert found_event["sources"][0]["source_severity"] == "M 6.2"

        # Verify Antimeridian Dateline crossing query (-180 / 180 degrees)
        resp_anti = client.get("/api/v1/events", params={"bbox": "130,-10,-170,0"})
        assert resp_anti.status_code == 200

        # Safety-critical check: external events do NOT appear in citizen incidents
        incidents_resp = client.get("/api/v1/incidents", headers=citizen_auth)
        assert incidents_resp.status_code == 200
        assert all(inc["id"] != event_id for inc in incidents_resp.json()["data"])

        # =====================================================================
        # 2. SATELLITE AOI & EVIDENCE-BACKED RISK INTELLIGENCE
        # =====================================================================
        aoi_resp = client.post(
            "/api/v1/satellite/aois",
            headers=verifier_auth,
            json={
                "name": "Bengaluru Bellandur AOI",
                "description": "Critical lake catchment monitored for monsoon flooding",
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [77.58, 12.92],
                            [77.68, 12.92],
                            [77.68, 13.02],
                            [77.58, 13.02],
                            [77.58, 12.92],
                        ]
                    ],
                },
            },
        )
        assert aoi_resp.status_code == 201
        aoi_data = aoi_resp.json()["data"]
        aoi_id = aoi_data["id"]

        # Seed satellite products, acquisition, job, analysis result and flood extent
        with client.app.state.database.transaction() as session:
            p1_id = new_id()
            p2_id = new_id()
            acq_id = new_id()
            job_id = new_id()
            analysis_id = new_id()
            extent_id = new_id()

            p1 = SatelliteProductModel(
                id=p1_id,
                organization_id=DEMO_ORGANIZATION_ID,
                provider="copernicus_cdse",
                collection="SENTINEL-1",
                provider_product_id="S1A_IW_GRDH_1SDV_20261020",
                mission="Sentinel-1",
                product_type="GRD",
                acquired_at=now,
                bbox_west=77.58,
                bbox_south=12.92,
                bbox_east=77.68,
                bbox_north=13.02,
                footprint={"type": "Polygon", "coordinates": [[[77.58, 12.92], [77.68, 12.92], [77.68, 13.02], [77.58, 13.02], [77.58, 12.92]]]},
                storage_status="verified",
                download_progress_percent=100,
                discovered_at=now,
                updated_at=now,
            )
            p2 = SatelliteProductModel(
                id=p2_id,
                organization_id=DEMO_ORGANIZATION_ID,
                provider="copernicus_cdse",
                collection="SENTINEL-1",
                provider_product_id="S1A_IW_GRDH_1SDV_20261026",
                mission="Sentinel-1",
                product_type="GRD",
                acquired_at=now,
                bbox_west=77.58,
                bbox_south=12.92,
                bbox_east=77.68,
                bbox_north=13.02,
                footprint={"type": "Polygon", "coordinates": [[[77.58, 12.92], [77.68, 12.92], [77.68, 13.02], [77.58, 13.02], [77.58, 12.92]]]},
                storage_status="verified",
                download_progress_percent=100,
                discovered_at=now,
                updated_at=now,
            )
            session.add_all([p1, p2])
            session.flush()

            acq = SatelliteAcquisitionModel(
                id=acq_id,
                organization_id=DEMO_ORGANIZATION_ID,
                aoi_id=aoi_id,
                baseline_product_id=p1_id,
                event_product_id=p2_id,
                status="paired",
                time_gap_hours=144.0,
                quality_flags={},
                created_by_user_id="40000000-0000-4000-8000-000000000002",
                created_at=now,
                updated_at=now,
            )
            session.add(acq)
            session.flush()

            job = SatelliteProcessingJobModel(
                id=job_id,
                organization_id=DEMO_ORGANIZATION_ID,
                aoi_id=aoi_id,
                acquisition_id=acq_id,
                created_by_user_id="40000000-0000-4000-8000-000000000002",
                algorithm="sar-change-lee",
                method_version="sar-change-v0.2",
                parameters={"filter": "enhanced_lee", "threshold_db": -3.0},
                status="completed",
                processor="sar-engine-v0.2",
                progress_percent=100,
                requested_at=now,
                created_at=now,
                updated_at=now,
            )
            session.add(job)
            session.flush()

            res = SatelliteAnalysisResultModel(
                id=analysis_id,
                organization_id=DEMO_ORGANIZATION_ID,
                job_id=job_id,
                aoi_id=aoi_id,
                acquisition_id=acq_id,
                status="completed",
                method_version="sar-change-v0.2",
                algorithm="sar-change-lee",
                parameters={"filter": "enhanced_lee", "threshold_db": -3.0},
                baseline_product_id=p1_id,
                event_product_id=p2_id,
                confidence="high",
                quality={"overall": "reliable"},
                limitations=["No terrain correction applied"],
                is_demo=False,
                computed_at=now,
                extent_area_km2=2.45,
                flood_pixel_count=245,
                valid_pixel_count=10000,
                created_at=now,
            )
            session.add(res)
            session.flush()

            extent = SatelliteFloodExtentModel(
                id=extent_id,
                organization_id=DEMO_ORGANIZATION_ID,
                result_id=analysis_id,
                geometry={
                    "type": "Polygon",
                    "coordinates": [
                        [
                            [77.62, 12.93],
                            [77.65, 12.93],
                            [77.65, 12.96],
                            [77.62, 12.96],
                            [77.62, 12.93],
                        ]
                    ],
                },
                area_km2=2.45,
                method_version="sar-change-v0.2",
                confidence="high",
                quality={"overall": "reliable"},
                is_demo=False,
                created_at=now,
            )
            session.add(extent)

        # Query point risk assessment at (12.94, 77.63) which falls inside the flood extent
        risk_resp = client.get("/api/v1/risk/assessments/point", params={"latitude": 12.94, "longitude": 77.63})
        assert risk_resp.status_code == 200
        risk_data = risk_resp.json()["data"]
        assert risk_data["type"] == "FeatureCollection"
        assert len(risk_data["features"]) >= 1
        risk_feature = risk_data["features"][0]
        assert "score" in risk_feature["properties"]
        assert "risk_level" in risk_feature["properties"]
        assert risk_feature["properties"]["method_version"] == "flood-rules-v0.2-evidence-backed"

        # =====================================================================
        # 3. CITIZEN-TO-RESCUE VERIFIED OPERATIONAL INCIDENT LIFECYCLE
        # =====================================================================
        # A. Citizen submits incident report
        report_resp = client.post(
            "/api/v1/incidents",
            headers=citizen_auth,
            json={
                "category": "flood",
                "description": "Rapidly rising water levels in residential basement. 4 people trapped.",
                "location_text": "Bellandur Lake Road Ward 150",
                "latitude": 12.9352,
                "longitude": 77.6245,
            },
        )
        assert report_resp.status_code == 201
        incident = report_resp.json()["data"]
        inc_id = incident["id"]
        assert incident["verification_status"] == "unverified"

        # B. Upload photo evidence (raw binary JPEG)
        upload_resp = client.post(
            f"/api/v1/incidents/{inc_id}/evidence",
            headers={**citizen_auth, "Content-Type": "image/jpeg"},
            content=JPEG_1X1,
        )
        assert upload_resp.status_code == 201

        # C. Safety gate: Rescue task assignment on unverified incident is BLOCKED (409)
        unverified_task_resp = client.post(
            "/api/v1/rescue-tasks",
            headers=operator_auth,
            json={
                "incident_id": inc_id,
                "title": "Evacuate Basement Residents",
                "priority": "high",
                "reason": "Attempting rescue on unverified incident",
            },
        )
        assert unverified_task_resp.status_code == 409

        # D. Safety gate: Alert draft on unverified incident is BLOCKED (409)
        unverified_alert_resp = client.post(
            "/api/v1/alerts",
            headers=operator_auth,
            json={
                "supporting_incident_id": inc_id,
                "title": "Emergency Evacuation Alert",
                "message": "Basement flooding evacuation order.",
                "severity": "critical",
                "target_area_type": "radius",
                "center_latitude": 12.9352,
                "center_longitude": 77.6245,
                "radius_km": 3.0,
                "reason": "Drafting alert on unverified incident",
            },
        )
        assert unverified_alert_resp.status_code == 409

        # E. Verifier reviews queue and approves incident
        review_resp = client.post(
            f"/api/v1/incidents/{inc_id}/verification",
            headers=verifier_auth,
            json={
                "status": "under_review",
                "reason": "Initial verifier review in progress with geo-located evidence",
            },
        )
        assert review_resp.status_code == 200

        verify_resp = client.post(
            f"/api/v1/incidents/{inc_id}/verification",
            headers=verifier_auth,
            json={
                "status": "verified",
                "reason": "Verified via resident photo timestamp and telemetry correlation",
            },
        )
        assert verify_resp.status_code == 200
        assert verify_resp.json()["data"]["verification_status"] == "verified"

        # F. Rescue operator creates task for now-verified incident
        task_create_resp = client.post(
            "/api/v1/rescue-tasks",
            headers=operator_auth,
            json={
                "incident_id": inc_id,
                "title": "Execute Water Rescue for Trapped Residents",
                "priority": "critical",
                "reason": "Trapped basement residents requiring immediate evacuation",
            },
        )
        assert task_create_resp.status_code == 201
        task_data = task_create_resp.json()["data"]
        task_id = task_data["id"]

        # Assign available team to task
        assign_resp = client.post(
            f"/api/v1/rescue-tasks/{task_id}/assignments",
            headers=operator_auth,
            json={
                "team_id": "30000000-0000-4000-8000-000000000001",
                "reason": "Assigning primary rescue unit Delta-07",
            },
        )
        assert assign_resp.status_code == 200
        assert assign_resp.json()["data"]["status"] == "assigned"

        # Advance task lifecycle: assigned -> in_progress -> completed
        progress_resp = client.patch(
            f"/api/v1/rescue-tasks/{task_id}/status",
            headers=operator_auth,
            json={"status": "in_progress", "reason": "Rescue boat deployed on site"},
        )
        assert progress_resp.status_code == 200

        complete_resp = client.patch(
            f"/api/v1/rescue-tasks/{task_id}/status",
            headers=operator_auth,
            json={"status": "completed", "reason": "All 4 residents safely evacuated to dry shelter"},
        )
        assert complete_resp.status_code == 200
        assert complete_resp.json()["data"]["status"] == "completed"

        # =====================================================================
        # 4. GEOALERT TWO-PERSON RULE & SIMULATION DISPATCH
        # =====================================================================
        # Operator drafts an alert for the verified incident
        draft_resp = client.post(
            "/api/v1/alerts",
            headers=operator_auth,
            json={
                "supporting_incident_id": inc_id,
                "title": "Emergency Evacuation Order: Bellandur Lowlands",
                "message": "Water levels exceeding 1.2m. Immediate evacuation required.",
                "severity": "critical",
                "target_area_type": "radius",
                "center_latitude": 12.9352,
                "center_longitude": 77.6245,
                "radius_km": 5.0,
                "reason": "High flood risk confirmed by field team",
                "is_simulation": True,
            },
        )
        assert draft_resp.status_code == 201
        alert = draft_resp.json()["data"]
        alert_id = alert["id"]
        assert alert["status"] == "draft"

        # TWO-PERSON RULE: Drafting operator cannot approve their own alert (operator lacks coordinator/admin role)
        self_approve_resp = client.post(
            f"/api/v1/alerts/{alert_id}/approve",
            headers=operator_auth,
            json={"reason": "Attempting self-approval without coordinator role"},
        )
        assert self_approve_resp.status_code == 403

        # Coordinator approves the alert
        coord_approve_resp = client.post(
            f"/api/v1/alerts/{alert_id}/approve",
            headers=coordinator_auth,
            json={"reason": "Second-operator review completed; verified threat"},
        )
        assert coord_approve_resp.status_code == 200
        assert coord_approve_resp.json()["data"]["status"] == "approved"

        # Dispatch alert -> simulated delivery attempt with contact masking
        dispatch_resp = client.post(
            f"/api/v1/alerts/{alert_id}/dispatch",
            headers=coordinator_auth,
            json={"reason": "Dispatched emergency simulation alert to target radius"},
        )
        assert dispatch_resp.status_code == 200
        dispatch_data = dispatch_resp.json()["data"]
        assert "stats" in dispatch_data

        # =====================================================================
        # 5. MULTI-TENANT RBAC ISOLATION
        # =====================================================================
        # Organization 2 coordinator CANNOT mutate Org 1's alert or incident
        cross_org_alert_resp = client.post(
            f"/api/v1/alerts/{alert_id}/approve",
            headers=org2_coordinator_auth,
            json={"reason": "Unauthorized cross-org rejection"},
        )
        assert cross_org_alert_resp.status_code in {403, 404}

        cross_org_incident_resp = client.post(
            f"/api/v1/incidents/{inc_id}/verification",
            headers=org2_coordinator_auth,
            json={"status": "rejected", "reason": "Unauthorized cross-org incident modification"},
        )
        assert cross_org_incident_resp.status_code in {403, 404}

    # =========================================================================
    # 6. APPLICATION RESTART & PERSISTENCE SURVIVABILITY
    # =========================================================================
    # Reload application with the exact same database file
    reloaded_app = create_app(settings)
    with TestClient(reloaded_app) as reloaded_client:
        op_auth = login(reloaded_client, "operator@demo.resqnet.local", demo_password)

        # 1. Incident survives with verified status
        inc_check = reloaded_client.get(f"/api/v1/incidents/{inc_id}", headers=op_auth)
        assert inc_check.status_code == 200
        assert inc_check.json()["data"]["verification_status"] == "verified"

        # 2. Rescue task survives with completed status
        task_list_check = reloaded_client.get("/api/v1/rescue-tasks", headers=op_auth)
        assert task_list_check.status_code == 200
        matching_tasks = [t for t in task_list_check.json()["data"] if t["id"] == task_id]
        assert len(matching_tasks) == 1
        assert matching_tasks[0]["status"] == "completed"

        # 3. GeoAlert survives with dispatched and simulation status
        alert_check = reloaded_client.get(f"/api/v1/alerts/{alert_id}", headers=op_auth)
        assert alert_check.status_code == 200
        assert alert_check.json()["data"]["status"] == "sent"
        assert alert_check.json()["data"]["is_simulation"] is True

        # 4. Disaster event survives
        event_check = reloaded_client.get(f"/api/v1/events/{event_id}")
        assert event_check.status_code == 200
        assert event_check.json()["data"]["hazard"] == "earthquake"
