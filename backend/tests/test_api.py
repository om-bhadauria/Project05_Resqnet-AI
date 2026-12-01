from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.config import Settings
from app.core.models import Base, OrganizationModel, RescueTeamModel, UserModel
from app.main import create_app
from tests.conftest import settings_for


KNOWN_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"
UNDER_REVIEW_INCIDENT_ID = "10000000-0000-4000-8000-000000000004"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def test_health_reports_persistent_local_mode(client: TestClient) -> None:
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["data"]["mode"] == "local-persistent-demo"
    assert response.json()["data"]["storage"].startswith("SQLAlchemy database")
    assert response.headers["X-Request-ID"]


def test_production_settings_do_not_fall_back_to_sqlite_or_ephemeral_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESQNET_ENV", "production")
    monkeypatch.delenv("RESQNET_DATABASE_URL", raising=False)
    monkeypatch.delenv("RESQNET_TOKEN_SECRET", raising=False)
    monkeypatch.setenv("RESQNET_SEED_DEMO_DATA", "false")
    monkeypatch.setattr("app.core.config.load_backend_env", lambda: None)

    with pytest.raises(RuntimeError, match="RESQNET_DATABASE_URL"):
        Settings.from_environment()


def test_list_and_detail_preserve_demo_incidents(client: TestClient) -> None:
    response = client.get("/api/v1/incidents")

    assert response.status_code == 200
    incidents = response.json()["data"]
    assert len(incidents) == 4
    assert {incident["category"] for incident in incidents} == {"flood", "urban_waterlogging"}
    assert all(incident["is_demo"] for incident in incidents)

    detail = client.get("/api/v1/incidents/" + KNOWN_INCIDENT_ID)
    assert detail.status_code == 200
    assert detail.json()["data"]["verification_status"] == "verified"

    spatial = client.get("/api/v1/incidents?bbox=77.59,12.96,77.605,12.98")
    assert spatial.status_code == 200
    assert len(spatial.json()["data"]) == 2
    invalid_bbox = client.get("/api/v1/incidents?bbox=not,a,bbox")
    assert invalid_bbox.status_code == 422


def test_unknown_and_malformed_incidents_return_structured_errors(client: TestClient) -> None:
    unknown = client.get("/api/v1/incidents/20000000-0000-4000-8000-000000000001")
    malformed = client.get("/api/v1/incidents/not-a-uuid")

    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"
    assert malformed.status_code == 422
    assert malformed.json()["error"]["code"] == "validation_error"


def test_citizen_authentication_is_required_for_incident_creation(client: TestClient) -> None:
    response = client.post(
        "/api/v1/incidents",
        json={"category": "flood", "description": "Demo flood report without an authenticated citizen."},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


def test_login_rejects_invalid_local_credentials(client: TestClient, demo_password: str) -> None:
    # 1. Invalid password for valid user
    wrong_pwd = client.post(
        "/api/v1/auth/login",
        json={
            "email": "citizen@demo.resqnet.local",
            "password": "incorrect-password-123",
        },
    )
    assert wrong_pwd.status_code == 401
    assert wrong_pwd.json()["error"]["code"] == "unauthorized"
    assert wrong_pwd.json()["error"]["message"] == "Invalid email or password."

    # 2. Non-existent email
    unknown_email = client.post(
        "/api/v1/auth/login",
        json={
            "email": "nonexistent.operator@demo.resqnet.local",
            "password": demo_password,
        },
    )
    assert unknown_email.status_code == 401
    assert unknown_email.json()["error"]["code"] == "unauthorized"
    assert unknown_email.json()["error"]["message"] == "Invalid email or password."

    # 3. Valid rescue operator login succeeds with expected role
    operator_login = client.post(
        "/api/v1/auth/login",
        json={
            "email": "operator@demo.resqnet.local",
            "password": demo_password,
        },
    )
    assert operator_login.status_code == 200
    user_info = operator_login.json()["data"]["user"]
    assert user_info["email"] == "operator@demo.resqnet.local"
    assert user_info["role"] == "rescue_operator"

    # 4. Case-insensitive email handling
    case_insensitive = client.post(
        "/api/v1/auth/login",
        json={
            "email": "Operator@Demo.Resqnet.Local",
            "password": demo_password,
        },
    )
    assert case_insensitive.status_code == 200
    assert case_insensitive.json()["data"]["user"]["role"] == "rescue_operator"


def test_citizen_can_create_validated_demo_incident(client: TestClient, demo_password: str) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    response = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "urban_waterlogging",
            "description": "Demo report of water pooling near a crossing.",
            "location_text": "West Crossing (demo area)",
            "latitude": 12.9750,
            "longitude": 77.5980,
        },
    )

    assert response.status_code == 201
    incident = response.json()["data"]
    assert incident["observed_status"] == "reported"
    assert incident["estimated_risk"] == "unknown"
    assert incident["verification_status"] == "unverified"
    assert incident["is_demo"] is False
    assert incident["source"] == "citizen_report"
    assert incident["location"]["label"] == "West Crossing (demo area)"
    assert incident["location"]["latitude"] == 12.9750
    assert incident["location"]["longitude"] == 77.5980
    assert incident["observed_at"].endswith("Z")
    assert incident["reported_at"].endswith("Z")

    # Audit event should record coordinate details
    audit_resp = client.get("/api/v1/incidents/" + incident["id"] + "/audit", headers=login(client, "verifier@demo.resqnet.local", demo_password))
    assert audit_resp.status_code == 200
    assert audit_resp.json()["data"][0]["details"]["coordinates"] == "77.598,12.975"
    assert audit_resp.json()["data"][0]["created_at"].endswith("Z")

    invalid = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={"category": "flood", "description": "short", "unexpected_status": "verified"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"


def test_citizen_incident_coordinate_validation_and_scoping(
    client: TestClient, demo_password: str
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)

    # 1. Report without coordinates is valid (coordinates are optional)
    no_coords = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Flood observation submitted without GPS location.",
            "location_text": "Approximate ward landmark",
        },
    )
    assert no_coords.status_code == 201
    assert no_coords.json()["data"]["location"]["latitude"] is None
    assert no_coords.json()["data"]["location"]["longitude"] is None

    # 2. Out-of-range latitude (> 90 or < -90)
    for bad_lat in [91.0, -90.5]:
        r = client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={
                "category": "flood",
                "description": "Test out-of-range latitude rejection.",
                "latitude": bad_lat,
                "longitude": 77.59,
            },
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"

    # 3. Out-of-range longitude (> 180 or < -180)
    for bad_lon in [180.1, -181.0]:
        r = client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={
                "category": "flood",
                "description": "Test out-of-range longitude rejection.",
                "latitude": 12.97,
                "longitude": bad_lon,
            },
        )
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"

    # 4. Incomplete coordinate pair (latitude provided without longitude)
    lat_only = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "urban_waterlogging",
            "description": "Test single coordinate rejection missing longitude.",
            "latitude": 12.97,
        },
    )
    assert lat_only.status_code == 422
    assert lat_only.json()["error"]["code"] == "validation_error"

    # 5. Incomplete coordinate pair (longitude provided without latitude)
    lon_only = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "urban_waterlogging",
            "description": "Test single coordinate rejection missing latitude.",
            "longitude": 77.59,
        },
    )
    assert lon_only.status_code == 422
    assert lon_only.json()["error"]["code"] == "validation_error"

    # 6. Client cannot supply organization_id, verification_status, or is_demo
    for forbidden_key, forbidden_val in [
        ("organization_id", "20000000-0000-4000-8000-000000000001"),
        ("verification_status", "verified"),
        ("is_demo", False),
        ("observed_status", "resolved"),
    ]:
        tamper = client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={
                "category": "flood",
                "description": "Attempt to supply forbidden metadata field.",
                forbidden_key: forbidden_val,
            },
        )
        assert tamper.status_code == 422
        assert tamper.json()["error"]["code"] == "validation_error"

    # 7. Non-citizen token is rejected (e.g. verifier cannot submit citizen report)
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    denied = client.post(
        "/api/v1/incidents",
        headers=verifier,
        json={
            "category": "flood",
            "description": "Verifier attempting citizen incident submission.",
        },
    )
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"


def test_repository_persists_across_app_restarts(tmp_path: Path, demo_password: str) -> None:
    settings = settings_for(tmp_path / "persistent.db")
    first_app = create_app(settings)
    Base.metadata.create_all(first_app.state.database.engine)

    with TestClient(first_app) as first_client:
        citizen = login(first_client, "citizen@demo.resqnet.local", demo_password)
        created = first_client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={"category": "flood", "description": "Persistent demo report after local rainfall."},
        )
        assert created.status_code == 201
        incident_id = created.json()["data"]["id"]

    second_app = create_app(settings)
    with TestClient(second_app) as second_client:
        retrieved = second_client.get("/api/v1/incidents/" + incident_id)

    assert retrieved.status_code == 200
    assert retrieved.json()["data"]["id"] == incident_id


def test_verification_requires_verifier_role_and_audits_transition(
    client: TestClient, demo_password: str
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    denied = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=citizen,
        json={"status": "corroborated", "reason": "Multiple compatible demo reports."},
    )
    assert denied.status_code == 403

    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    updated = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Multiple compatible demo reports."},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["verification_status"] == "corroborated"

    audit = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/audit",
        headers=verifier,
    )
    assert audit.status_code == 200
    assert audit.json()["data"][-1]["action"] == "incident.verification_changed"
    assert audit.json()["data"][-1]["reason"] == "Multiple compatible demo reports."

    invalid = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "unverified", "reason": "Trying to reverse a reviewed state."},
    )
    assert invalid.status_code == 409
    assert invalid.json()["error"]["code"] == "workflow_conflict"


def test_observed_status_transition_is_audited_and_role_controlled(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    denied = client.patch(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/observed-status",
        headers=citizen,
        json={"status": "triaged", "reason": "Citizen cannot triage a report."},
    )
    assert denied.status_code == 403

    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    updated = client.patch(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/observed-status",
        headers=verifier,
        json={"status": "triaged", "reason": "Demo reviewer completed triage."},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["observed_status"] == "triaged"
    assert updated.json()["data"]["verification_status"] == "under_review"

    audit = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/audit",
        headers=verifier,
    )
    assert audit.status_code == 200
    assert audit.json()["data"][-1]["action"] == "incident.observed_status_changed"


def test_rescue_task_assignment_reassignment_transitions_and_audit(
    client: TestClient, demo_password: str
) -> None:
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    teams = client.get("/api/v1/rescue-teams", headers=operator)
    assert teams.status_code == 200
    available = [team for team in teams.json()["data"] if team["availability"] == "available"]
    first_team, replacement_team = available[0], available[1]

    created = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": KNOWN_INCIDENT_ID,
            "title": "Demo water assessment",
            "priority": "high",
            "reason": "Create a simulated operational task.",
        },
    )
    assert created.status_code == 201
    task_id = created.json()["data"]["id"]

    assigned = client.post(
        "/api/v1/rescue-tasks/" + task_id + "/assignments",
        headers=operator,
        json={"team_id": first_team["id"], "reason": "Initial simulated allocation."},
    )
    assert assigned.status_code == 200
    assert assigned.json()["data"]["assigned_team_id"] == first_team["id"]
    assert assigned.json()["data"]["status"] == "assigned"

    reassigned = client.post(
        "/api/v1/rescue-tasks/" + task_id + "/assignments",
        headers=operator,
        json={"team_id": replacement_team["id"], "reason": "Reassign for capability coverage."},
    )
    assert reassigned.status_code == 200
    assert reassigned.json()["data"]["assigned_team_id"] == replacement_team["id"]

    assignments = client.get(
        "/api/v1/rescue-tasks/" + task_id + "/assignments",
        headers=operator,
    )
    assert assignments.status_code == 200
    assignment_data = assignments.json()["data"]
    assert len(assignment_data) == 2
    assert assignment_data[0]["previous_team_id"] is None
    assert assignment_data[1]["previous_team_id"] == first_team["id"]
    assert assignment_data[1]["assigned_team_id"] == replacement_team["id"]

    in_progress = client.patch(
        "/api/v1/rescue-tasks/" + task_id + "/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Simulated team acknowledged task."},
    )
    assert in_progress.status_code == 200
    completed = client.patch(
        "/api/v1/rescue-tasks/" + task_id + "/status",
        headers=operator,
        json={"status": "completed", "reason": "Simulated task complete."},
    )
    assert completed.status_code == 200
    assert completed.json()["data"]["status"] == "completed"

    audit = client.get("/api/v1/rescue-tasks/" + task_id + "/audit", headers=operator)
    assert audit.status_code == 200
    assert [event["action"] for event in audit.json()["data"]] == [
        "rescue_task.created",
        "rescue_task.assigned",
        "rescue_task.assigned",
        "rescue_task.status_changed",
        "rescue_task.status_changed",
    ]


def test_rescue_task_blocks_unavailable_team_and_cross_organization_access(
    client: TestClient, demo_password: str
) -> None:
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": KNOWN_INCIDENT_ID,
            "title": "Demo perimeter review",
            "priority": "medium",
            "reason": "Create task for availability validation.",
        },
    ).json()["data"]
    assigned = client.post(
        "/api/v1/rescue-tasks/" + task["id"] + "/assignments",
        headers=operator,
        json={"team_id": teams[0]["id"], "reason": "Reserve first simulated team."},
    )
    assert assigned.status_code == 200

    other_task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": KNOWN_INCIDENT_ID,
            "title": "Second demo review",
            "priority": "medium",
            "reason": "Test unavailable team validation.",
        },
    ).json()["data"]
    unavailable = client.post(
        "/api/v1/rescue-tasks/" + other_task["id"] + "/assignments",
        headers=operator,
        json={"team_id": teams[0]["id"], "reason": "Attempt conflicting allocation."},
    )
    assert unavailable.status_code == 409

    database = client.app.state.database
    with database.transaction() as session:
        session.add(OrganizationModel(id="50000000-0000-4000-8000-000000000001", name="Other Demo Organization", is_demo=True))
        session.add(UserModel(id="50000000-0000-4000-8000-000000000002", organization_id="50000000-0000-4000-8000-000000000001", email="other.operator@demo.resqnet.local", password_hash=hash_password(demo_password), role="rescue_operator", is_active=True))
        session.add(RescueTeamModel(id="50000000-0000-4000-8000-000000000003", organization_id="50000000-0000-4000-8000-000000000001", name="Other-01", capability="Demo capability", availability="available", is_demo=True))

    other_operator = login(client, "other.operator@demo.resqnet.local", demo_password)
    hidden = client.get("/api/v1/rescue-tasks/" + task["id"] + "/audit", headers=other_operator)
    assert hidden.status_code == 404
    hidden_incident_audit = client.get(
        "/api/v1/incidents/" + KNOWN_INCIDENT_ID + "/audit",
        headers=other_operator,
    )
    assert hidden_incident_audit.status_code == 404
    hidden_task_creation = client.post(
        "/api/v1/rescue-tasks",
        headers=other_operator,
        json={
            "incident_id": KNOWN_INCIDENT_ID,
            "title": "Cross-organization task attempt",
            "priority": "low",
            "reason": "Verify incident organization scoping.",
        },
    )
    assert hidden_task_creation.status_code == 404


def test_inactive_user_and_task_cancellation_workflow(
    client: TestClient,
    demo_password: str,
) -> None:
    database = client.app.state.database
    inactive_user_id = "60000000-0000-4000-8000-000000000001"
    with database.transaction() as session:
        session.add(
            UserModel(
                id=inactive_user_id,
                organization_id="20000000-0000-4000-8000-000000000001",
                email="inactive.user@demo.resqnet.local",
                password_hash=hash_password(demo_password),
                role="citizen",
                is_active=False,
            )
        )

    # Inactive user cannot log in
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "inactive.user@demo.resqnet.local", "password": demo_password},
    )
    assert login_resp.status_code == 401

    # Operator assigns a task and then cancels it, verifying team availability resets
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    available_team = next(t for t in teams if t["availability"] == "available")

    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": KNOWN_INCIDENT_ID,
            "title": "Test cancellation task",
            "priority": "low",
            "reason": "Verify team release on cancellation.",
        },
    ).json()["data"]

    client.post(
        f"/api/v1/rescue-tasks/{task['id']}/assignments",
        headers=operator,
        json={"team_id": available_team["id"], "reason": "Assign team for cancel test."},
    )

    # Cancel task
    cancel_resp = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "cancelled", "reason": "Weather conditions deteriorated."},
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["data"]["status"] == "cancelled"

    # Team should be available again
    teams_after = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    rechecked_team = next(t for t in teams_after if t["id"] == available_team["id"])
    assert rechecked_team["availability"] == "available"

    # Closed task cannot be assigned
    reassign_closed = client.post(
        f"/api/v1/rescue-tasks/{task['id']}/assignments",
        headers=operator,
        json={"team_id": available_team["id"], "reason": "Attempt assign on closed task."},
    )
    assert reassign_closed.status_code == 409

    # Citizen cannot access rescue teams or rescue tasks
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    teams_denied = client.get("/api/v1/rescue-teams", headers=citizen)
    assert teams_denied.status_code == 403
    tasks_denied = client.get("/api/v1/rescue-tasks", headers=citizen)
    assert tasks_denied.status_code == 403


def test_bbox_validation_and_spatial_filtering(client: TestClient) -> None:
    # Valid bounding box enclosing 2 of the 4 seeded demo incidents
    valid = client.get("/api/v1/incidents?bbox=77.59,12.965,77.605,12.975")
    assert valid.status_code == 200
    matched = valid.json()["data"]
    assert len(matched) == 2
    for item in matched:
        assert 77.59 <= item["location"]["longitude"] <= 77.605
        assert 12.965 <= item["location"]["latitude"] <= 12.975

    # Out of area bbox returns empty list, not an error
    empty = client.get("/api/v1/incidents?bbox=78.0,13.0,78.1,13.1")
    assert empty.status_code == 200
    assert len(empty.json()["data"]) == 0

    # Malformed and non-finite tests: must all return 422
    for invalid_bbox in [
        "not,a,bbox",
        "77.5,12.9,77.6",  # too few
        "77.5,12.9,77.6,13.0,13.1",  # too many
        "nan,12.9,77.6,13.0",  # NaN
        "77.5,12.9,inf,13.0",  # Infinity
        "-181,12.9,77.6,13.0",  # out of longitude range
        "77.5,-91,77.6,13.0",  # out of latitude range
        "77.6,12.9,77.5,13.0",  # inverted longitude (min > max)
        "77.5,13.0,77.6,12.9",  # inverted latitude (min > max)
    ]:
        resp = client.get(f"/api/v1/incidents?bbox={invalid_bbox}")
        assert resp.status_code == 422, f"Failed for {invalid_bbox}"
        assert resp.json()["error"]["code"] == "validation_error"


def test_risk_assessments_endpoint_and_filtering(client: TestClient) -> None:
    # 1. Unfiltered request returns all synthetic demo polygons
    resp = client.get("/api/v1/risk/assessments")
    assert resp.status_code == 200
    body = resp.json()
    assert body["data"]["type"] == "FeatureCollection"
    features = body["data"]["features"]
    assert len(features) == 4

    # Verify GeoJSON polygon structure and properties
    for feat in features:
        assert feat["type"] == "Feature"
        assert feat["geometry"]["type"] == "Polygon"
        ring = feat["geometry"]["coordinates"][0]
        assert len(ring) >= 4
        # First and last coordinate in polygon linear ring must match in GeoJSON
        assert ring[0] == ring[-1]
        props = feat["properties"]
        assert props["risk_level"] in {"high", "elevated", "lower"}
        assert props["is_demo"] is True
        assert "uncertainty_note" in props
        assert props["freshness"] == "current"

    # 2. Viewport bbox filter returns only overlapping zones
    # Bounding box around Riverside basin only
    filtered = client.get("/api/v1/risk/assessments?bbox=77.590,12.968,77.599,12.975")
    assert filtered.status_code == 200
    filtered_features = filtered.json()["data"]["features"]
    zone_ids = [f["id"] for f in filtered_features]
    assert "risk-zone-001" in zone_ids
    assert "risk-zone-004" not in zone_ids

    # 3. Viewport outside demo area returns empty feature collection
    empty = client.get("/api/v1/risk/assessments?bbox=78.0,13.0,78.1,13.1")
    assert empty.status_code == 200
    assert len(empty.json()["data"]["features"]) == 0

    # 4. Invalid bbox returns 422 validation_error
    invalid = client.get("/api/v1/risk/assessments?bbox=nan,12.9,77.6,13.0")
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"



