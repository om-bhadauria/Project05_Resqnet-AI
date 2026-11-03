from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.models import AuditEventModel, IncidentModel, OrganizationModel


UNDER_REVIEW_INCIDENT_ID = "10000000-0000-4000-8000-000000000004"
VERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"
SEEDED_TEAM_ID = "30000000-0000-4000-8000-000000000001"


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def audit_count(client: TestClient, incident_id: str, headers: dict[str, str]) -> int:
    response = client.get(f"/api/v1/incidents/{incident_id}/audit", headers=headers)
    assert response.status_code == 200
    return len(response.json()["data"])


def task_audit_count(client: TestClient, task_id: str, headers: dict[str, str]) -> int:
    response = client.get(f"/api/v1/rescue-tasks/{task_id}/audit", headers=headers)
    assert response.status_code == 200
    return len(response.json()["data"])


def create_task(client: TestClient, headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/v1/rescue-tasks",
        headers=headers,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Transaction reliability demo task",
            "priority": "medium",
            "reason": "Create a task for transaction tests.",
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


def fail_next_commit(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make Session.commit raise an OperationalError without touching the database."""

    def failing_commit(self) -> None:
        raise OperationalError("COMMIT", {}, RuntimeError("simulated commit failure"))

    monkeypatch.setattr(Session, "commit", failing_commit)


def assert_structured_commit_error(response) -> None:
    assert response.status_code == 500
    assert response.status_code >= 300
    body = response.json()
    assert body["error"]["code"] == "commit_failed"
    assert body["error"]["message"] == "The change could not be saved. Please retry."
    assert body["meta"]["request_id"]
    assert response.headers["X-Request-ID"] == body["meta"]["request_id"]


def test_commit_failure_rolls_back_incident_creation(
    client: TestClient,
    demo_password: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    citizen = login(client, "citizen@demo.resqnet.local", demo_password)
    database = client.app.state.database

    def row_counts() -> tuple[int, int]:
        with database.session() as session:
            incidents = session.scalar(select(func.count()).select_from(IncidentModel))
            audits = session.scalar(select(func.count()).select_from(AuditEventModel))
            return incidents or 0, audits or 0

    before = row_counts()

    with monkeypatch.context() as context:
        fail_next_commit(context)
        failed = client.post(
            "/api/v1/incidents",
            headers=citizen,
            json={
                "category": "flood",
                "description": "Synthetic report whose commit must fail atomically.",
                "location_text": "Commit Failure Crossing",
            },
        )

    assert_structured_commit_error(failed)
    assert row_counts() == before

    retry = client.post(
        "/api/v1/incidents",
        headers=citizen,
        json={
            "category": "flood",
            "description": "Synthetic report retried after commit failure.",
            "location_text": "Commit Failure Crossing",
        },
    )
    assert retry.status_code == 201
    assert row_counts() == (before[0] + 1, before[1] + 1)


def test_commit_failure_rolls_back_verification_and_audit(
    client: TestClient,
    demo_password: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    before_audit = audit_count(client, UNDER_REVIEW_INCIDENT_ID, verifier)
    assert client.get(f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}").json()["data"][
        "verification_status"
    ] == "under_review"

    with monkeypatch.context() as context:
        fail_next_commit(context)
        failed = client.post(
            f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}/verification",
            headers=verifier,
            json={"status": "corroborated", "reason": "Simulated commit failure."},
        )

    assert_structured_commit_error(failed)

    detail = client.get(f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}")
    assert detail.status_code == 200
    assert detail.json()["data"]["verification_status"] == "under_review"
    assert audit_count(client, UNDER_REVIEW_INCIDENT_ID, verifier) == before_audit

    retry = client.post(
        f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Retry after commit failure."},
    )
    assert retry.status_code == 200
    assert retry.json()["data"]["verification_status"] == "corroborated"
    assert audit_count(client, UNDER_REVIEW_INCIDENT_ID, verifier) == before_audit + 1


def test_commit_failure_rolls_back_rescue_task_status_and_audit(
    client: TestClient,
    demo_password: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    task = create_task(client, operator)
    assigned = client.post(
        f"/api/v1/rescue-tasks/{task['id']}/assignments",
        headers=operator,
        json={"team_id": SEEDED_TEAM_ID, "reason": "Assign seeded team for commit test."},
    )
    assert assigned.status_code == 200
    assert assigned.json()["data"]["status"] == "assigned"
    before_audit = task_audit_count(client, task["id"], operator)

    with monkeypatch.context() as context:
        fail_next_commit(context)
        failed = client.patch(
            f"/api/v1/rescue-tasks/{task['id']}/status",
            headers=operator,
            json={"status": "in_progress", "reason": "Simulated commit failure."},
        )

    assert_structured_commit_error(failed)

    tasks = client.get("/api/v1/rescue-tasks", headers=operator).json()["data"]
    after_failure = next(item for item in tasks if item["id"] == task["id"])
    assert after_failure["status"] == "assigned"
    assert task_audit_count(client, task["id"], operator) == before_audit
    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    team = next(item for item in teams if item["id"] == SEEDED_TEAM_ID)
    assert team["availability"] == "assigned"

    retry = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Retry after commit failure."},
    )
    assert retry.status_code == 200
    assert retry.json()["data"]["status"] == "in_progress"
    assert task_audit_count(client, task["id"], operator) == before_audit + 1


def test_incident_verification_is_read_after_write_consistent(
    client: TestClient,
    demo_password: str,
) -> None:
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    before_audit = audit_count(client, UNDER_REVIEW_INCIDENT_ID, verifier)

    changed = client.post(
        f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}/verification",
        headers=verifier,
        json={"status": "corroborated", "reason": "Immediate read-after-write check."},
    )
    assert changed.status_code == 200

    # No delay or retry: the mutation must be visible as soon as its response lands.
    detail = client.get(f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}")
    assert detail.status_code == 200
    assert detail.json()["data"]["verification_status"] == "corroborated"

    queue = client.get("/api/v1/incidents/review-queue", headers=verifier)
    queued = next(
        item for item in queue.json()["data"] if item["id"] == UNDER_REVIEW_INCIDENT_ID
    )
    assert queued["verification_status"] == "corroborated"

    events = client.get(
        f"/api/v1/incidents/{UNDER_REVIEW_INCIDENT_ID}/audit",
        headers=verifier,
    ).json()["data"]
    assert len(events) == before_audit + 1
    assert events[-1]["details"] == {"from": "under_review", "to": "corroborated"}


def test_rescue_task_status_is_read_after_write_consistent(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = login(client, "operator@demo.resqnet.local", demo_password)
    task = create_task(client, operator)
    before_audit = task_audit_count(client, task["id"], operator)

    changed = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/status",
        headers=operator,
        json={"status": "cancelled", "reason": "Immediate read-after-write check."},
    )
    assert changed.status_code == 200

    tasks = client.get("/api/v1/rescue-tasks", headers=operator).json()["data"]
    updated = next(item for item in tasks if item["id"] == task["id"])
    assert updated["status"] == "cancelled"

    events = client.get(
        f"/api/v1/rescue-tasks/{task['id']}/audit",
        headers=operator,
    ).json()["data"]
    assert len(events) == before_audit + 1
    assert events[-1]["details"] == {"from": "draft", "to": "cancelled"}


def test_read_scope_discards_uncommitted_changes(client: TestClient) -> None:
    database = client.app.state.database
    organization_id = "80000000-0000-4000-8000-000000000001"

    with database.session() as session:
        session.add(
            OrganizationModel(
                id=organization_id,
                name="Uncommitted Read Scope Organization",
                is_demo=True,
            )
        )
        session.flush()

    with database.session() as session:
        assert session.get(OrganizationModel, organization_id) is None
