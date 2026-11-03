from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import IncidentModel, OrganizationModel, UserModel


UNVERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000003"
UNDER_REVIEW_INCIDENT_ID = "10000000-0000-4000-8000-000000000004"
OTHER_ORGANIZATION_ID = "70000000-0000-4000-8000-000000000001"
OTHER_VERIFIER_ID = "70000000-0000-4000-8000-000000000002"
OTHER_INCIDENT_ID = "70000000-0000-4000-8000-000000000003"


def login_with_user(
    client: TestClient,
    email: str,
    password: str,
) -> tuple[dict[str, str], dict]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    data = response.json()["data"]
    return {"Authorization": "Bearer " + data["access_token"]}, data["user"]


def add_other_organization(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORGANIZATION_ID,
                name="Other Verification Organization",
                is_demo=True,
            )
        )
        # Foreign keys are enforced on every SQLite connection, and the models
        # declare no ORM relationships, so parents must be flushed explicitly
        # before children in the same unit of work.
        session.flush()
        session.add(
            UserModel(
                id=OTHER_VERIFIER_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                email="other.verifier@demo.resqnet.local",
                password_hash=hash_password(password),
                role="verifier",
                is_active=True,
            )
        )
        session.add(
            IncidentModel(
                id=OTHER_INCIDENT_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                reporter_user_id=None,
                category="flood",
                description="Other organization demo flood observation.",
                location_label="Other Organization Ward",
                latitude=12.9000,
                longitude=77.5000,
                location_wkt="POINT(77.5 12.9)",
                observed_at=datetime(2026, 10, 27, 6, 0, tzinfo=timezone.utc),
                reported_at=datetime(2026, 10, 27, 6, 5, tzinfo=timezone.utc),
                observed_status="reported",
                estimated_risk="unknown",
                verification_status="unverified",
                source="other_org_demo",
                is_demo=True,
            )
        )


def test_review_queue_requires_authentication_and_is_organization_scoped(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)

    unauthenticated = client.get("/api/v1/incidents/review-queue")
    assert unauthenticated.status_code == 401

    citizen, _ = login_with_user(client, "citizen@demo.resqnet.local", demo_password)
    denied = client.get("/api/v1/incidents/review-queue", headers=citizen)
    assert denied.status_code == 403

    verifier, _ = login_with_user(client, "verifier@demo.resqnet.local", demo_password)
    queue = client.get("/api/v1/incidents/review-queue", headers=verifier)
    assert queue.status_code == 200
    records = queue.json()["data"]
    assert len(records) == 4
    assert OTHER_INCIDENT_ID not in {record["id"] for record in records}
    for record in records:
        assert record["id"]
        assert record["category"] in {"flood", "urban_waterlogging"}
        assert record["location"]["label"]
        assert "latitude" in record["location"]
        assert "longitude" in record["location"]
        assert record["observed_status"] in {"reported", "triaged", "active", "resolved"}
        assert record["estimated_risk"] in {"high", "elevated", "lower", "unknown"}
        assert record["verification_status"] in {
            "unverified",
            "under_review",
            "corroborated",
            "verified",
            "rejected",
        }
        assert record["is_demo"] is True

    other_headers, other_user = login_with_user(
        client,
        "other.verifier@demo.resqnet.local",
        demo_password,
    )
    other_queue = client.get("/api/v1/incidents/review-queue", headers=other_headers)
    assert other_queue.status_code == 200
    assert [record["id"] for record in other_queue.json()["data"]] == [OTHER_INCIDENT_ID]
    assert other_user["organization_id"] == OTHER_ORGANIZATION_ID


def test_verifier_transitions_follow_state_machine_and_write_audit(
    client: TestClient,
    demo_password: str,
) -> None:
    verifier, verifier_user = login_with_user(
        client,
        "verifier@demo.resqnet.local",
        demo_password,
    )

    direct_verify = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "verified", "reason": "Invalid direct verification attempt."},
    )
    assert direct_verify.status_code == 409
    assert direct_verify.json()["error"]["code"] == "workflow_conflict"

    under_review = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Begin demo evidence review."},
    )
    assert under_review.status_code == 200
    assert under_review.json()["data"]["verification_status"] == "under_review"

    corroborated = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Two compatible demo reports."},
    )
    assert corroborated.status_code == 200
    assert corroborated.json()["data"]["verification_status"] == "corroborated"

    verified = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "verified", "reason": "Demo evidence meets review threshold."},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["verification_status"] == "verified"

    terminal = client.post(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "rejected", "reason": "Attempt to reverse terminal state."},
    )
    assert terminal.status_code == 409

    audit = client.get(
        "/api/v1/incidents/" + UNVERIFIED_INCIDENT_ID + "/audit",
        headers=verifier,
    )
    assert audit.status_code == 200
    events = audit.json()["data"]
    assert [event["action"] for event in events] == [
        "incident.verification_changed",
        "incident.verification_changed",
        "incident.verification_changed",
    ]
    assert [event["details"] for event in events] == [
        {"from": "unverified", "to": "under_review"},
        {"from": "under_review", "to": "corroborated"},
        {"from": "corroborated", "to": "verified"},
    ]
    assert all(event["actor_user_id"] == verifier_user["id"] for event in events)

    citizen, _ = login_with_user(client, "citizen@demo.resqnet.local", demo_password)
    created = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "urban_waterlogging",
            "description": "Citizen report must remain unverified before review.",
            "location_text": "Review Isolation Crossing",
        },
    )
    assert created.status_code == 201
    created_incident = created.json()["data"]
    assert created_incident["verification_status"] == "unverified"

    reviewed = client.post(
        "/api/v1/incidents/" + created_incident["id"] + "/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Verifier opened citizen report for review."},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["data"]["verification_status"] == "under_review"


def test_verification_actions_are_role_and_organization_isolated(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)

    unauthenticated = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        json={"status": "corroborated", "reason": "No authenticated session."},
    )
    assert unauthenticated.status_code == 401

    citizen, _ = login_with_user(client, "citizen@demo.resqnet.local", demo_password)
    citizen_denied = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=citizen,
        json={"status": "corroborated", "reason": "Citizen cannot verify."},
    )
    assert citizen_denied.status_code == 403

    operator, _ = login_with_user(client, "operator@demo.resqnet.local", demo_password)
    operator_denied = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=operator,
        json={"status": "corroborated", "reason": "Rescue operator cannot verify."},
    )
    assert operator_denied.status_code == 403

    other_verifier, _ = login_with_user(
        client,
        "other.verifier@demo.resqnet.local",
        demo_password,
    )
    cross_org = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=other_verifier,
        json={"status": "corroborated", "reason": "Cross-organization attempt."},
    )
    assert cross_org.status_code == 404

    cross_org_timeline = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline",
        headers=other_verifier,
    )
    assert cross_org_timeline.status_code == 404

    cross_org_queue = client.get(
        "/api/v1/incidents/review-queue",
        headers=other_verifier,
    )
    assert cross_org_queue.status_code == 200
    assert OTHER_INCIDENT_ID in {record["id"] for record in cross_org_queue.json()["data"]}
    assert UNDER_REVIEW_INCIDENT_ID not in {
        record["id"] for record in cross_org_queue.json()["data"]
    }


def test_incident_timeline_combines_audit_and_rescue_task_history(
    client: TestClient,
    demo_password: str,
) -> None:
    add_other_organization(client, demo_password)
    verifier, verifier_user = login_with_user(
        client,
        "verifier@demo.resqnet.local",
        demo_password,
    )
    operator, _ = login_with_user(
        client,
        "operator@demo.resqnet.local",
        demo_password,
    )

    reviewed = client.post(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Verifier opened review timeline."},
    )
    assert reviewed.status_code == 200

    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    team = next(candidate for candidate in teams if candidate["availability"] == "available")
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": UNDER_REVIEW_INCIDENT_ID,
            "title": "Timeline-linked demo assessment",
            "priority": "high",
            "reason": "Create task for timeline history test.",
        },
    ).json()["data"]
    assigned = client.post(
        "/api/v1/rescue-tasks/" + task["id"] + "/assignments",
        headers=operator,
        json={"team_id": team["id"], "reason": "Initial simulated allocation."},
    )
    assert assigned.status_code == 200
    started = client.patch(
        "/api/v1/rescue-tasks/" + task["id"] + "/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Simulated team started."},
    )
    assert started.status_code == 200
    completed = client.patch(
        "/api/v1/rescue-tasks/" + task["id"] + "/status",
        headers=operator,
        json={"status": "completed", "reason": "Simulated task completed."},
    )
    assert completed.status_code == 200

    timeline = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline",
        headers=verifier,
    )
    assert timeline.status_code == 200
    events = timeline.json()["data"]
    assert [event["action"] for event in events] == [
        "incident.verification_changed",
        "rescue_task.created",
        "rescue_task.assigned",
        "rescue_task.status_changed",
        "rescue_task.status_changed",
    ]
    assert events[0]["entity_type"] == "incident"
    assert events[0]["actor_user_id"] == verifier_user["id"]
    assert all(event["occurred_at"].endswith("Z") for event in events)

    task_events = [event for event in events if event["entity_type"] == "rescue_task"]
    assert all(event["task_title"] == "Timeline-linked demo assessment" for event in task_events)
    assert task_events[0]["task_status"] == "draft"
    assert task_events[1]["task_status"] == "assigned"
    assert task_events[1]["team_name"] == team["name"]
    assert task_events[1]["previous_team_name"] is None
    assert task_events[2]["task_status"] == "in_progress"
    assert task_events[3]["task_status"] == "completed"
    assert task_events[2]["details"] == {"from": "assigned", "to": "in_progress"}

    timestamps = [event["occurred_at"] for event in events]
    assert timestamps == sorted(timestamps)

    operator_timeline = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline",
        headers=operator,
    )
    assert operator_timeline.status_code == 200

    citizen, _ = login_with_user(client, "citizen@demo.resqnet.local", demo_password)
    citizen_denied = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline",
        headers=citizen,
    )
    assert citizen_denied.status_code == 403

    anonymous = client.get("/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline")
    assert anonymous.status_code == 401

    other_verifier, _ = login_with_user(
        client,
        "other.verifier@demo.resqnet.local",
        demo_password,
    )
    other_denied = client.get(
        "/api/v1/incidents/" + UNDER_REVIEW_INCIDENT_ID + "/timeline",
        headers=other_verifier,
    )
    assert other_denied.status_code == 404
