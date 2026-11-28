"""RESQNET-AI Milestone 7.2: Cross-Application Incident Lifecycle Integration Tests.

Validates the full operational incident lifecycle across the platform:
Citizen Report -> Backend Persistence -> Main Dashboard Visibility ->
Verifier Review -> Incident Verification -> Rescue Task Assignment ->
Task Status Updates -> Immutable Audit Trail -> Cross-Org Isolation -> App Restart.
"""

from __future__ import annotations

import base64
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import (
    Base,
    IncidentModel,
    OrganizationModel,
    RescueTaskModel,
    RescueTeamModel,
    UserModel,
)
from app.main import create_app
from tests.conftest import settings_for


# Valid 1x1 JPEG bytes satisfying frame-header dimension validation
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
OTHER_VERIFIER_ID = "88888888-8888-4888-8888-888888888881"
OTHER_OPERATOR_ID = "88888888-8888-4888-8888-888888888882"
OTHER_TEAM_ID = "88888888-8888-4888-8888-888888888883"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, f"Login failed for {email}: {response.text}"
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def seed_second_organization(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORG_ID,
                name="Second Regional Authority",
                is_demo=False,
            )
        )
        session.add(
            UserModel(
                id=OTHER_VERIFIER_ID,
                organization_id=OTHER_ORG_ID,
                email="verifier@second.resqnet.local",
                password_hash=hash_password(password),
                role="verifier",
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
                name="Second-Echo-01",
                capability="water_rescue",
                availability="available",
                is_demo=False,
            )
        )


def test_complete_incident_lifecycle_e2e(tmp_path: Path, demo_password: str) -> None:
    """Validate full end-to-end incident lifecycle with real database persistence.

    Steps tested:
    A. Citizen submits valid report + photo evidence.
    B. Backend persists incident & evidence with operational classification.
    C. Main Web Dashboard retrieves the incident through public projection.
    D. Unauthorized actors (anonymous, citizen, operator) are denied verifier actions.
    E. Verifier reviews queue and progresses: unverified -> under_review -> corroborated -> verified.
    F. Unverified and rejected incidents are blocked from rescue tasks.
    G. Rescue operator assigns team; validates team availability and reassignment.
    H. Task status advances: draft -> assigned -> in_progress -> completed.
    I. Full audit history contains all actors, timestamps, reasons, and details.
    J. Cross-organization access is strictly isolated.
    K. All operational records and audit history survive application restart.
    """
    db_path = tmp_path / "lifecycle_e2e.db"
    settings = settings_for(db_path)
    app = create_app(settings)
    app.state.storage_service.ensure_layout()
    Base.metadata.create_all(app.state.database.engine)

    # -------------------------------------------------------------------------
    # STEP A: CITIZEN REPORT SUBMISSION
    # -------------------------------------------------------------------------
    with TestClient(app) as client:
        seed_second_organization(client, demo_password)

        citizen_auth = login(client, "citizen@demo.resqnet.local", demo_password)

        # 1. Citizen submits report with coordinates and location text
        submission_payload = {
            "category": "flood",
            "description": "Severe flash flood with 0.8m standing water blocking vehicular access.",
            "location_text": "Koramangala 80ft Road Junction",
            "latitude": 12.9352,
            "longitude": 77.6245,
        }
        create_resp = client.post(
            "/api/v1/incidents",
            headers=citizen_auth,
            json=submission_payload,
        )
        assert create_resp.status_code == 201, create_resp.text
        incident_data = create_resp.json()["data"]
        incident_id = incident_data["id"]

        assert incident_data["category"] == "flood"
        assert incident_data["observed_status"] == "reported"
        assert incident_data["verification_status"] == "unverified"
        assert incident_data["estimated_risk"] == "unknown"
        assert incident_data["is_demo"] is False
        assert incident_data["source"] == "citizen_report"
        assert incident_data["location"]["latitude"] == 12.9352
        assert incident_data["location"]["longitude"] == 77.6245
        assert incident_data["location"]["label"] == "Koramangala 80ft Road Junction"

        # 2. Attach photographic evidence
        evidence_resp = client.post(
            f"/api/v1/incidents/{incident_id}/evidence",
            headers={**citizen_auth, "Content-Type": "image/jpeg"},
            content=JPEG_1X1,
        )
        assert evidence_resp.status_code == 201, evidence_resp.text
        evidence_data = evidence_resp.json()["data"]
        evidence_id = evidence_data["id"]
        assert evidence_data["media_type"] == "image/jpeg"
        assert evidence_data["byte_size"] > 0
        assert evidence_data["content_url"].startswith("/api/v1/incidents/")

        # 3. Duplicate submission prevention (inside 5 min window)
        dup_resp = client.post(
            "/api/v1/incidents",
            headers=citizen_auth,
            json=submission_payload,
        )
        assert dup_resp.status_code == 409
        assert dup_resp.json()["error"]["code"] == "duplicate_submission"

        # ---------------------------------------------------------------------
        # STEP B: BACKEND PERSISTENCE & DATA CONTRACTS
        # ---------------------------------------------------------------------
        with app.state.database.transaction() as session:
            persisted = session.get(IncidentModel, incident_id)
            assert persisted is not None
            assert persisted.is_demo is False
            assert persisted.source == "citizen_report"
            assert persisted.verification_status == "unverified"
            assert persisted.observed_status == "reported"
            assert persisted.location_wkt == "POINT(77.6245 12.9352)"

        # ---------------------------------------------------------------------
        # STEP C: MAIN WEB DASHBOARD VISIBILITY (PUBLIC PROJECTION)
        # ---------------------------------------------------------------------
        # Unauthenticated public feed query
        public_resp = client.get("/api/v1/incidents")
        assert public_resp.status_code == 200
        feed_items = public_resp.json()["data"]
        matching = [item for item in feed_items if item["id"] == incident_id]
        assert len(matching) == 1
        public_incident = matching[0]

        # Verify privacy-reduction: coordinates rounded to 2 decimals for unverified
        assert public_incident["location"]["precision"] == "coarse"
        assert public_incident["location"]["latitude"] == round(12.9352, 2)
        assert public_incident["location"]["longitude"] == round(77.6245, 2)
        # Verify internal fields are hidden from public
        assert "description" not in public_incident
        assert "reporter_user_id" not in public_incident
        assert "organization_id" not in public_incident
        # Verify separate state classification
        assert public_incident["observed_status"] == "reported"
        assert public_incident["estimated_risk"] == "unknown"
        assert public_incident["verification_status"] == "unverified"
        assert public_incident["is_demo"] is False
        assert public_incident["data_classification"] == "operational"

        # Public detail lookup
        detail_resp = client.get(f"/api/v1/incidents/{incident_id}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["data"]["id"] == incident_id

        # ---------------------------------------------------------------------
        # STEP D: RBAC CHECKS ON VERIFIER ACTIONS
        # ---------------------------------------------------------------------
        # 1. Anonymous forbidden
        anon_verify = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            json={"status": "under_review", "reason": "Anonymous attempt."},
        )
        assert anon_verify.status_code == 401

        # 2. Citizen forbidden
        citizen_verify = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=citizen_auth,
            json={"status": "under_review", "reason": "Citizen attempt."},
        )
        assert citizen_verify.status_code == 403

        # 3. Rescue operator forbidden
        operator_auth = login(client, "operator@demo.resqnet.local", demo_password)
        operator_verify = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=operator_auth,
            json={"status": "under_review", "reason": "Operator attempt."},
        )
        assert operator_verify.status_code == 403

        # 4. Verifier audit note length constraint (< 3 characters rejected)
        verifier_auth = login(client, "verifier@demo.resqnet.local", demo_password)
        short_note = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=verifier_auth,
            json={"status": "under_review", "reason": "no"},
        )
        assert short_note.status_code == 422
        assert short_note.json()["error"]["code"] == "validation_error"

        # ---------------------------------------------------------------------
        # STEP E: VERIFIER WORKFLOW & STATE MACHINE
        # ---------------------------------------------------------------------
        # 1. Verifier sees incident in review queue with full operational data
        queue_resp = client.get(
            "/api/v1/incidents/review-queue",
            headers=verifier_auth,
        )
        assert queue_resp.status_code == 200
        queue_items = queue_resp.json()["data"]
        queue_match = [item for item in queue_items if item["id"] == incident_id]
        assert len(queue_match) == 1
        assert queue_match[0]["description"] == submission_payload["description"]
        assert queue_match[0]["location"]["label"] == submission_payload["location_text"]

        # 2. Verification transition: unverified -> under_review
        v1_resp = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=verifier_auth,
            json={
                "status": "under_review",
                "reason": "Reconnaissance drone dispatched to verify inundation depth.",
            },
        )
        assert v1_resp.status_code == 200
        assert v1_resp.json()["data"]["verification_status"] == "under_review"

        # 3. Illegal state machine transition (under_review -> unverified is rejected)
        illegal_v = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=verifier_auth,
            json={"status": "unverified", "reason": "Attempting invalid reversal."},
        )
        assert illegal_v.status_code == 409
        assert illegal_v.json()["error"]["code"] == "workflow_conflict"

        # 4. Verification transition: under_review -> corroborated
        v2_resp = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=verifier_auth,
            json={
                "status": "corroborated",
                "reason": "Drone imagery and local sensor confirm 0.8m water across lanes.",
            },
        )
        assert v2_resp.status_code == 200
        assert v2_resp.json()["data"]["verification_status"] == "corroborated"

        # 5. Verification transition: corroborated -> verified
        v3_resp = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=verifier_auth,
            json={
                "status": "verified",
                "reason": "Field operations officer confirmed on-scene critical risk.",
            },
        )
        assert v3_resp.status_code == 200
        assert v3_resp.json()["data"]["verification_status"] == "verified"

        # Public projection reflects verified approximate precision (3 decimals)
        verified_public = client.get(f"/api/v1/incidents/{incident_id}").json()["data"]
        assert verified_public["verification_status"] == "verified"
        assert verified_public["location"]["precision"] == "approximate"
        assert verified_public["location"]["latitude"] == round(12.9352, 3)
        assert verified_public["location"]["longitude"] == round(77.6245, 3)

        # ---------------------------------------------------------------------
        # STEP F: RESCUE ELIGIBILITY GATES
        # ---------------------------------------------------------------------
        # Create a second unverified incident to test task creation guard
        unverified_sub = client.post(
            "/api/v1/incidents",
            headers=citizen_auth,
            json={
                "category": "urban_waterlogging",
                "description": "Minor water puddle, completely unverified report.",
                "location_text": "Side alley 4",
            },
        ).json()["data"]
        unverified_id = unverified_sub["id"]

        # Operator attempts task creation on unverified incident -> blocked
        blocked_task = client.post(
            "/api/v1/rescue-tasks",
            headers=operator_auth,
            json={
                "incident_id": unverified_id,
                "title": "Blocked task on unverified report",
                "priority": "low",
                "reason": "Attempting illegal dispatch.",
            },
        )
        assert blocked_task.status_code == 409
        assert "Only corroborated or verified incidents" in blocked_task.json()["error"]["message"]

        # Verifier rejects the unverified incident
        client.post(
            f"/api/v1/incidents/{unverified_id}/verification",
            headers=verifier_auth,
            json={"status": "under_review", "reason": "Reviewing false alarm report."},
        )
        reject_resp = client.post(
            f"/api/v1/incidents/{unverified_id}/verification",
            headers=verifier_auth,
            json={"status": "rejected", "reason": "Inspected on scene: false alarm."},
        )
        assert reject_resp.status_code == 200

        # Operator attempts task creation on rejected incident -> blocked
        rejected_task = client.post(
            "/api/v1/rescue-tasks",
            headers=operator_auth,
            json={
                "incident_id": unverified_id,
                "title": "Blocked task on rejected report",
                "priority": "low",
                "reason": "Attempting dispatch on rejected report.",
            },
        )
        assert rejected_task.status_code == 409

        # Rejected incident is excluded from public detail
        assert client.get(f"/api/v1/incidents/{unverified_id}").status_code == 404

        # ---------------------------------------------------------------------
        # STEP G: RESCUE OPERATOR TASK ASSIGNMENT & REASSIGNMENT
        # ---------------------------------------------------------------------
        # 1. Retrieve rescue teams
        teams_resp = client.get("/api/v1/rescue-teams", headers=operator_auth)
        assert teams_resp.status_code == 200
        teams = teams_resp.json()["data"]
        available_teams = [t for t in teams if t["availability"] == "available"]
        assert len(available_teams) >= 2, "Need at least 2 available teams for reassignment test."
        team_a = available_teams[0]
        team_b = available_teams[1]

        # 2. Create task for the verified incident
        task_create_resp = client.post(
            "/api/v1/rescue-tasks",
            headers=operator_auth,
            json={
                "incident_id": incident_id,
                "title": "Deploy high-volume dewatering pumps to Koramangala underpass",
                "priority": "high",
                "reason": "Corridor submerged; vital emergency route blocked.",
            },
        )
        assert task_create_resp.status_code == 201
        task_data = task_create_resp.json()["data"]
        task_id = task_data["id"]
        assert task_data["status"] == "draft"
        assert task_data["incident_id"] == incident_id

        # 3. Assign team A
        assign_a = client.post(
            f"/api/v1/rescue-tasks/{task_id}/assignments",
            headers=operator_auth,
            json={"team_id": team_a["id"], "reason": "Dispatching primary water rescue unit."},
        )
        assert assign_a.status_code == 200
        assert assign_a.json()["data"]["assigned_team_id"] == team_a["id"]
        assert assign_a.json()["data"]["status"] == "assigned"

        # Team A availability becomes "assigned"
        updated_teams = client.get("/api/v1/rescue-teams", headers=operator_auth).json()["data"]
        team_a_status = next(t for t in updated_teams if t["id"] == team_a["id"])
        assert team_a_status["availability"] == "assigned"

        # 4. Reassign to team B
        assign_b = client.post(
            f"/api/v1/rescue-tasks/{task_id}/assignments",
            headers=operator_auth,
            json={
                "team_id": team_b["id"],
                "reason": "Specialized heavy pumping equipment required; transferring unit.",
            },
        )
        assert assign_b.status_code == 200
        assert assign_b.json()["data"]["assigned_team_id"] == team_b["id"]

        # Team A is now free ("available"), Team B is now "assigned"
        recheck_teams = client.get("/api/v1/rescue-teams", headers=operator_auth).json()["data"]
        assert next(t for t in recheck_teams if t["id"] == team_a["id"])["availability"] == "available"
        assert next(t for t in recheck_teams if t["id"] == team_b["id"])["availability"] == "assigned"

        # ---------------------------------------------------------------------
        # STEP H: TASK STATUS TRANSITIONS
        # ---------------------------------------------------------------------
        # assigned -> in_progress
        in_prog = client.patch(
            f"/api/v1/rescue-tasks/{task_id}/status",
            headers=operator_auth,
            json={
                "status": "in_progress",
                "reason": "Team Echo arrived on-scene; pumping operations active.",
            },
        )
        assert in_prog.status_code == 200
        assert in_prog.json()["data"]["status"] == "in_progress"

        # in_progress -> completed
        comp = client.patch(
            f"/api/v1/rescue-tasks/{task_id}/status",
            headers=operator_auth,
            json={
                "status": "completed",
                "reason": "Water cleared from roadway; underpass safe and reopened.",
            },
        )
        assert comp.status_code == 200
        assert comp.json()["data"]["status"] == "completed"

        # Upon completion, team B availability reverts to "available"
        post_complete_teams = client.get("/api/v1/rescue-teams", headers=operator_auth).json()["data"]
        assert next(t for t in post_complete_teams if t["id"] == team_b["id"])["availability"] == "available"

        # ---------------------------------------------------------------------
        # STEP I: AUDIT HISTORY & TIMELINE INTEGRITY
        # ---------------------------------------------------------------------
        timeline_resp = client.get(
            f"/api/v1/incidents/{incident_id}/timeline",
            headers=verifier_auth,
        )
        assert timeline_resp.status_code == 200
        timeline_events = timeline_resp.json()["data"]
        actions = [e["action"] for e in timeline_events]

        expected_sequence = [
            "incident.created",
            "incident.evidence_uploaded",
            "incident.verification_changed",  # under_review
            "incident.verification_changed",  # corroborated
            "incident.verification_changed",  # verified
            "rescue_task.created",
            "rescue_task.assigned",           # team_a
            "rescue_task.assigned",           # team_b
            "rescue_task.status_changed",      # in_progress
            "rescue_task.status_changed",      # completed
        ]
        assert actions == expected_sequence, f"Actual actions: {actions}"

        # Every event has UTC timestamp ending in Z and valid actor
        for event in timeline_events:
            assert event["occurred_at"].endswith("Z")
            assert event["actor_user_id"] is not None
            assert event["reason"] is not None and len(event["reason"]) >= 3

        # Verify task-specific details populated on timeline
        reassigned_event = [e for e in timeline_events if e["action"] == "rescue_task.assigned"][-1]
        assert reassigned_event["team_name"] == team_b["name"]
        assert reassigned_event["previous_team_name"] == team_a["name"]

        # ---------------------------------------------------------------------
        # STEP J: CROSS-ORGANIZATION TENANT ISOLATION
        # ---------------------------------------------------------------------
        other_verifier_auth = login(client, "verifier@second.resqnet.local", demo_password)
        other_operator_auth = login(client, "operator@second.resqnet.local", demo_password)

        # 1. Other organization cannot see incident in review queue
        other_queue = client.get(
            "/api/v1/incidents/review-queue",
            headers=other_verifier_auth,
        ).json()["data"]
        assert not any(i["id"] == incident_id for i in other_queue)

        # 2. Other organization cannot view timeline
        other_timeline = client.get(
            f"/api/v1/incidents/{incident_id}/timeline",
            headers=other_verifier_auth,
        )
        assert other_timeline.status_code == 404

        # 3. Other organization cannot modify verification
        other_v_attempt = client.post(
            f"/api/v1/incidents/{incident_id}/verification",
            headers=other_verifier_auth,
            json={"status": "under_review", "reason": "Cross-org tamper attempt."},
        )
        assert other_v_attempt.status_code == 404

        # 4. Other organization cannot create task on first org's incident
        other_task_attempt = client.post(
            "/api/v1/rescue-tasks",
            headers=other_operator_auth,
            json={
                "incident_id": incident_id,
                "title": "Cross-org task attempt",
                "priority": "high",
                "reason": "Attempting illegal cross-org dispatch.",
            },
        )
        assert other_task_attempt.status_code == 404

        # 5. Other organization cannot view task audit
        other_task_audit = client.get(
            f"/api/v1/rescue-tasks/{task_id}/audit",
            headers=other_operator_auth,
        )
        assert other_task_audit.status_code == 404

    # -------------------------------------------------------------------------
    # STEP K: DATA PERSISTENCE ACROSS APPLICATION RESTARTS
    # -------------------------------------------------------------------------
    # Simulate a full application process restart using the same database file
    restarted_app = create_app(settings)
    restarted_app.state.storage_service.ensure_layout()
    with TestClient(restarted_app) as restarted_client:
        restarted_verifier_auth = login(restarted_client, "verifier@demo.resqnet.local", demo_password)
        restarted_operator_auth = login(restarted_client, "operator@demo.resqnet.local", demo_password)

        # 1. Public feed retains verified incident
        restarted_public = restarted_client.get(f"/api/v1/incidents/{incident_id}")
        assert restarted_public.status_code == 200
        assert restarted_public.json()["data"]["verification_status"] == "verified"
        assert restarted_public.json()["data"]["is_demo"] is False

        # 2. Review queue retains full operational record
        restarted_queue = restarted_client.get(
            "/api/v1/incidents/review-queue",
            headers=restarted_verifier_auth,
        ).json()["data"]
        survived_incident = next(i for i in restarted_queue if i["id"] == incident_id)
        assert survived_incident["verification_status"] == "verified"
        assert survived_incident["description"] == submission_payload["description"]

        # 3. Rescue tasks retain completed task
        restarted_tasks = restarted_client.get(
            "/api/v1/rescue-tasks",
            headers=restarted_operator_auth,
        ).json()["data"]
        survived_task = next(t for t in restarted_tasks if t["id"] == task_id)
        assert survived_task["status"] == "completed"
        assert survived_task["assigned_team_id"] == team_b["id"]

        # 4. Timeline retains all 10 audit events in exact order
        restarted_timeline = restarted_client.get(
            f"/api/v1/incidents/{incident_id}/timeline",
            headers=restarted_verifier_auth,
        ).json()["data"]
        assert len(restarted_timeline) == 10
        assert [e["action"] for e in restarted_timeline] == expected_sequence
