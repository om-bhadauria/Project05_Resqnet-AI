"""Phase 1 operational data foundation.

These tests treat the HTTP submission route as the live boundary: the
standalone Flutter Demo app has no HTTP transport, while a network submission
is persisted as an operational citizen record. Seeded fixtures remain demo.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from app.auth.security import hash_password
from app.core.models import Base, OrganizationModel, UserModel
from app.main import create_app
from tests.conftest import settings_for


SEEDED_VERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"
OTHER_ORGANIZATION_ID = "90000000-0000-4000-8000-000000000001"
OTHER_VERIFIER_ID = "90000000-0000-4000-8000-000000000002"
OTHER_OPERATOR_ID = "90000000-0000-4000-8000-000000000003"
OTHER_TEAM_ID = "90000000-0000-4000-8000-000000000004"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def submit_operational_report(
    client: TestClient,
    citizen: dict[str, str],
    *,
    description: str = "Operational flood observation near the west crossing.",
    location_text: str = "West Crossing operational check",
    latitude: float = 12.9761,
    longitude: float = 77.5991,
) -> dict:
    response = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": description,
            "location_text": location_text,
            "latitude": latitude,
            "longitude": longitude,
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


def corroborate(
    incident_id: str,
    verifier: dict[str, str],
    client: TestClient,
) -> None:
    started = client.post(
        f"/api/v1/incidents/{incident_id}/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Open live evidence review."},
    )
    assert started.status_code == 200
    reviewed = client.post(
        f"/api/v1/incidents/{incident_id}/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Independent live reports agree."},
    )
    assert reviewed.status_code == 200


def add_other_organization(client: TestClient, password: str) -> None:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=OTHER_ORGANIZATION_ID,
                name="Other Operational Organization",
                is_demo=True,
            )
        )
        session.add(
            UserModel(
                id=OTHER_VERIFIER_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                email="other.verifier@operational.resqnet.local",
                password_hash=hash_password(password),
                role="verifier",
                is_active=True,
            )
        )
        session.add(
            UserModel(
                id=OTHER_OPERATOR_ID,
                organization_id=OTHER_ORGANIZATION_ID,
                email="other.operator@operational.resqnet.local",
                password_hash=hash_password(password),
                role="rescue_operator",
                is_active=True,
            )
        )


def test_live_submission_is_operational_while_seeded_fixtures_stay_demo(
    client: TestClient,
    demo_password: str,
) -> None:
    seeded = client.get("/api/v1/incidents").json()["data"]
    assert len(seeded) == 4
    assert all(record["is_demo"] is True for record in seeded)

    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    queue_before = client.get(
        "/api/v1/incidents/review-queue",
        headers=verifier,
        params={"record_mode": "demo"},
    )
    assert queue_before.status_code == 200
    assert len(queue_before.json()["data"]) == 4
    assert all(record["is_demo"] is True for record in queue_before.json()["data"])

    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    created = submit_operational_report(client, citizen)
    assert created["is_demo"] is False
    assert created["source"] == "citizen_report"
    assert created["verification_status"] == "unverified"
    assert created["observed_status"] == "reported"
    assert created["estimated_risk"] == "unknown"
    assert created["location"]["label"] == "West Crossing operational check"

    audit = client.get(
        f"/api/v1/incidents/{created['id']}/audit",
        headers=verifier,
    )
    assert audit.status_code == 200
    created_event = audit.json()["data"][0]
    assert created_event["action"] == "incident.created"
    assert created_event["reason"] == "Citizen incident report submitted"
    assert created_event["details"]["classification"] == "operational"
    assert created_event["details"]["coordinates"] == "77.5991,12.9761"

    duplicate = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Operational flood observation near the west crossing.",
            "location_text": "West Crossing operational check",
            "latitude": 12.9761,
            "longitude": 77.5991,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "duplicate_submission"
    assert duplicate.json()["error"]["details"][0]["reason"] == created["id"]

    operational_queue = client.get(
        "/api/v1/incidents/review-queue",
        headers=verifier,
        params={"record_mode": "operational"},
    )
    assert operational_queue.status_code == 200
    assert [record["id"] for record in operational_queue.json()["data"]] == [
        created["id"]
    ]

    invalid = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={"category": "flood", "description": "short"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"

    tampered = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Attempt to choose a server-owned classification.",
            "is_demo": False,
            "source": "citizen_report",
        },
    )
    assert tampered.status_code == 422
    assert tampered.json()["error"]["code"] == "validation_error"


def test_operational_incident_is_inspectable_filterable_and_reviewable(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    first = submit_operational_report(
        client,
        citizen,
        description="Live drainage blockage reported beside the transit stop.",
        location_text="Transit stop live report",
    )
    second = submit_operational_report(
        client,
        citizen,
        description="Live standing water reported at the market entrance.",
        location_text="Market entrance live report",
        latitude=12.9673,
        longitude=77.6022,
    )

    searched = client.get(
        "/api/v1/incidents/review-queue",
        headers=verifier,
        params={"q": "drainage blockage", "record_mode": "operational"},
    )
    assert searched.status_code == 200
    assert [record["id"] for record in searched.json()["data"]] == [first["id"]]

    for params in (
        {"verification_status": "unverified"},
        {"observed_status": "reported"},
        {"estimated_risk": "unknown"},
        {"history": "active"},
    ):
        response = client.get(
            "/api/v1/incidents/review-queue",
            headers=verifier,
            params={**params, "record_mode": "operational"},
        )
        assert response.status_code == 200
        assert {record["id"] for record in response.json()["data"]} == {
            first["id"],
            second["id"],
        }

    for invalid_params in (
        {"verification_status": "confirmed"},
        {"observed_status": "closed"},
        {"estimated_risk": "severe"},
        {"record_mode": "fixture"},
        {"history": "past"},
        {"q": "x" * 121},
    ):
        response = client.get(
            "/api/v1/incidents/review-queue",
            headers=verifier,
            params=invalid_params,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"

    denied = client.post(
        f"/api/v1/incidents/{first['id']}/verification",
        headers=citizen,
        json={"status": "under_review", "reason": "Citizen cannot verify."},
    )
    assert denied.status_code == 403
    operator_denied = client.post(
        f"/api/v1/incidents/{first['id']}/verification",
        headers=operator,
        json={"status": "under_review", "reason": "Operator cannot verify."},
    )
    assert operator_denied.status_code == 403

    started = client.post(
        f"/api/v1/incidents/{first['id']}/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Verifier opens live report."},
    )
    assert started.status_code == 200
    verified = client.post(
        f"/api/v1/incidents/{first['id']}/verification",
        headers=verifier,
        json={"status": "verified", "reason": "Live evidence reviewed."},
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["verification_status"] == "verified"

    rejected = client.post(
        f"/api/v1/incidents/{second['id']}/verification",
        headers=verifier,
        json={"status": "under_review", "reason": "Open second live report."},
    )
    assert rejected.status_code == 200
    rejected = client.post(
        f"/api/v1/incidents/{second['id']}/verification",
        headers=verifier,
        json={"status": "rejected", "reason": "Live report did not match evidence."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["verification_status"] == "rejected"

    historical = client.get(
        "/api/v1/incidents/review-queue",
        headers=verifier,
        params={"history": "historical", "record_mode": "operational"},
    )
    assert historical.status_code == 200
    assert [record["id"] for record in historical.json()["data"]] == [second["id"]]

    active = client.get(
        "/api/v1/incidents/review-queue",
        headers=verifier,
        params={"history": "active", "record_mode": "operational"},
    )
    assert active.status_code == 200
    assert [record["id"] for record in active.json()["data"]] == [first["id"]]

    timeline = client.get(
        f"/api/v1/incidents/{first['id']}/timeline",
        headers=verifier,
    )
    assert timeline.status_code == 200
    actions = [event["action"] for event in timeline.json()["data"]]
    assert actions == [
        "incident.created",
        "incident.verification_changed",
        "incident.verification_changed",
    ]

    add_other_organization(client, demo_password)
    other_verifier = login(
        client,
        "other.verifier@operational.resqnet.local",
        demo_password,
    )
    cross_org = client.get(
        f"/api/v1/incidents/{first['id']}/timeline",
        headers=other_verifier,
    )
    assert cross_org.status_code == 404
    cross_org_queue = client.get(
        "/api/v1/incidents/review-queue",
        headers=other_verifier,
    )
    assert cross_org_queue.status_code == 200
    assert cross_org_queue.json()["data"] == []


def test_rescue_task_requires_reviewed_incident_and_inherits_classification(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    created = submit_operational_report(
        client,
        citizen,
        description="Live water rescue assessment needed at the low bridge.",
        location_text="Low bridge live report",
    )

    blocked = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": created["id"],
            "title": "Operational low bridge assessment",
            "priority": "high",
            "reason": "Attempt task before review is complete.",
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "workflow_conflict"

    corroborate(created["id"], verifier, client)
    task_response = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": created["id"],
            "title": "Operational low bridge assessment",
            "priority": "high",
            "reason": "Create task from a corroborated live incident.",
        },
    )
    assert task_response.status_code == 201
    task = task_response.json()["data"]
    assert task["is_demo"] is False
    assert task["status"] == "draft"

    demo_task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": SEEDED_VERIFIED_INCIDENT_ID,
            "title": "Demo reviewed incident task",
            "priority": "medium",
            "reason": "Demonstrate downstream demo classification.",
        },
    )
    assert demo_task.status_code == 201
    assert demo_task.json()["data"]["is_demo"] is True

    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    team = next(candidate for candidate in teams if candidate["availability"] == "available")
    assigned = client.post(
        f"/api/v1/rescue-tasks/{task['id']}/assignments",
        headers=operator,
        json={"team_id": team["id"], "reason": "Assign available live team."},
    )
    assert assigned.status_code == 200
    assert assigned.json()["data"]["status"] == "assigned"

    started = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Live team acknowledged."},
    )
    assert started.status_code == 200
    completed = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "completed", "reason": "Live task complete."},
    )
    assert completed.status_code == 200

    assignments = client.get(
        f"/api/v1/rescue-tasks/{task['id']}/assignments",
        headers=operator,
    )
    assert assignments.status_code == 200
    assert len(assignments.json()["data"]) == 1
    assert assignments.json()["data"][0]["assigned_team_id"] == team["id"]

    audit = client.get(
        f"/api/v1/rescue-tasks/{task['id']}/audit",
        headers=operator,
    )
    assert audit.status_code == 200
    assert [event["action"] for event in audit.json()["data"]] == [
        "rescue_task.created",
        "rescue_task.assigned",
        "rescue_task.status_changed",
        "rescue_task.status_changed",
    ]
    assert audit.json()["data"][0]["details"]["classification"] == "operational"

    invalid = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Reopen a completed task."},
    )
    assert invalid.status_code == 409

    citizen_denied = client.post(
        "/api/v1/rescue-tasks",
        headers=citizen,
        json={
            "incident_id": created["id"],
            "title": "Citizen task attempt",
            "priority": "low",
            "reason": "Citizen cannot create a task.",
        },
    )
    assert citizen_denied.status_code == 403

    add_other_organization(client, demo_password)
    other_operator = login(
        client,
        "other.operator@operational.resqnet.local",
        demo_password,
    )
    hidden = client.get(
        f"/api/v1/rescue-tasks/{task['id']}/audit",
        headers=other_operator,
    )
    assert hidden.status_code == 404
    cross_org_create = client.post(
        "/api/v1/rescue-tasks",
        headers=other_operator,
        json={
            "incident_id": created["id"],
            "title": "Cross-organization task attempt",
            "priority": "low",
            "reason": "Incident belongs to another organization.",
        },
    )
    assert cross_org_create.status_code == 404


def test_operational_incident_and_task_survive_restart(
    tmp_path: Path,
    demo_password: str,
) -> None:
    settings = settings_for(tmp_path / "operational-persistence.db")
    first_app = create_app(settings)
    Base.metadata.create_all(first_app.state.database.engine)

    with TestClient(first_app) as first_client:
        citizen = login(first_client, "citizen@demo.resqnet.local", demo_password)
        verifier = login(first_client, "verifier@demo.resqnet.local", demo_password)
        operator = login(first_client, "operator@demo.resqnet.local", demo_password)
        created = submit_operational_report(
            first_client,
            citizen,
            description="Persistent operational report after restart.",
            location_text="Restart persistence crossing",
        )
        corroborate(created["id"], verifier, first_client)
        task = first_client.post(
            "/api/v1/rescue-tasks",
            headers=operator,
            json={
                "incident_id": created["id"],
                "title": "Persistent operational task",
                "priority": "medium",
                "reason": "Verify task persistence across restart.",
            },
        ).json()["data"]

    second_app = create_app(settings)
    with TestClient(second_app) as second_client:
        verifier = login(second_client, "verifier@demo.resqnet.local", demo_password)
        operator = login(second_client, "operator@demo.resqnet.local", demo_password)
        detail = second_client.get("/api/v1/incidents?bbox=77.59,12.97,77.61,12.98")
        assert detail.status_code == 200
        public_ids = {record["id"] for record in detail.json()["data"]}
        assert created["id"] in public_ids

        queue = second_client.get(
            "/api/v1/incidents/review-queue",
            headers=verifier,
            params={"record_mode": "operational"},
        )
        assert queue.status_code == 200
        persisted = next(
            record for record in queue.json()["data"] if record["id"] == created["id"]
        )
        assert persisted["is_demo"] is False
        assert persisted["verification_status"] == "corroborated"

        tasks = second_client.get("/api/v1/rescue-tasks", headers=operator)
        assert tasks.status_code == 200
        persisted_task = next(
            record for record in tasks.json()["data"] if record["id"] == task["id"]
        )
        assert persisted_task["is_demo"] is False
        assert persisted_task["status"] == "draft"
