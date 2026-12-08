from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.core.models import OrganizationModel, RescueTaskModel, RescueTeamModel, UserModel
from app.notifications.providers import DeliveryResult, NotificationProvider
from app.rescue_coordination import notifications as rescue_notifications
from app.rescue_coordination.notifications import RescueNotificationDispatcher


VERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000001"
UNVERIFIED_INCIDENT_ID = "10000000-0000-4000-8000-000000000003"
SECOND_ORG_ID = "90000000-0000-4000-8000-000000000009"


def _login(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["data"]["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _seed_second_org_operator(client: TestClient, password: str) -> dict[str, str]:
    with client.app.state.database.transaction() as session:
        session.add(
            OrganizationModel(
                id=SECOND_ORG_ID,
                name="Second District Rescue Authority",
                is_demo=False,
            )
        )
        session.flush()
        session.add(
            UserModel(
                id="90000000-0000-4000-8000-000000000091",
                organization_id=SECOND_ORG_ID,
                email="other-op@second.resqnet.local",
                password_hash=hash_password(password),
                role="rescue_operator",
                is_active=True,
            )
        )
        session.add(
            RescueTeamModel(
                id="90000000-0000-4000-8000-000000000092",
                organization_id=SECOND_ORG_ID,
                name="Bravo-99",
                capability="Heavy rescue",
                availability="available",
                is_demo=False,
            )
        )
    return _login(client, "other-op@second.resqnet.local", password)


def test_team_crud_availability_and_active_task_lock(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = _login(client, "operator@demo.resqnet.local", demo_password)

    created = client.post(
        "/api/v1/rescue-teams",
        headers=operator,
        json={
            "name": "Sierra-04",
            "capability": "Swiftwater rescue",
            "specialization": "Flood evacuation boat",
            "capabilities": ["Water rescue", "Medical triage"],
            "team_leader": "Unit Lead Priya",
            "member_count": 6,
            "contact_reference": "CH-04-SIM",
            "operating_area": "Riverside Ward 4",
            "latitude": 12.972,
            "longitude": 77.596,
            "is_demo": True,
            "reason": "Register swiftwater rescue unit for Phase 3 test.",
        },
    )
    assert created.status_code == 201, created.text
    team = created.json()["data"]
    assert team["name"] == "Sierra-04"
    assert team["member_count"] == 6
    assert team["specialization"] == "Flood evacuation boat"

    duplicate = client.post(
        "/api/v1/rescue-teams",
        headers=operator,
        json={
            "name": "sierra-04",
            "capability": "Backup",
            "is_demo": True,
            "reason": "Duplicate name should conflict.",
        },
    )
    assert duplicate.status_code == 409

    patched = client.patch(
        f"/api/v1/rescue-teams/{team['id']}",
        headers=operator,
        json={"member_count": 8, "reason": "Added two paramedics."},
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["member_count"] == 8

    # Manual availability transitions work when idle
    mon = client.patch(
        f"/api/v1/rescue-teams/{team['id']}/availability",
        headers=operator,
        json={"availability": "monitoring", "reason": "Standby shift check."},
    )
    assert mon.status_code == 200
    assert mon.json()["data"]["availability"] == "monitoring"

    avail = client.patch(
        f"/api/v1/rescue-teams/{team['id']}/availability",
        headers=operator,
        json={"availability": "available", "reason": "Unit back on duty."},
    )
    assert avail.status_code == 200

    # Assign a task and confirm manual transition back to available is blocked
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Swiftwater crossing evacuation",
            "priority": "high",
            "initial_status": "pending",
            "team_id": team["id"],
            "reason": "Dispatch Sierra-04 to river crossing.",
        },
    ).json()["data"]
    assert task["status"] == "assigned"

    blocked_release = client.patch(
        f"/api/v1/rescue-teams/{team['id']}/availability",
        headers=operator,
        json={"availability": "available", "reason": "Try releasing while task active."},
    )
    assert blocked_release.status_code == 409


def test_full_lifecycle_completion_rejection_and_concurrency_guards(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = _login(client, "operator@demo.resqnet.local", demo_password)
    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    avail_teams = [t for t in teams if t["availability"] == "available"]
    team_a = avail_teams[0]
    team_b = avail_teams[1]

    # Idempotency-Key deduplication on task creation
    idem_headers = {**operator, "Idempotency-Key": "phase3-create-001"}
    first = client.post(
        "/api/v1/rescue-tasks",
        headers=idem_headers,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "River crossing rescue stabilization",
            "priority": "high",
            "initial_status": "pending",
            "description": "Coordinate inflatable boat access.",
            "reason": "Initial coordination intake.",
        },
    )
    assert first.status_code == 201
    second = client.post(
        "/api/v1/rescue-tasks",
        headers=idem_headers,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "River crossing rescue stabilization",
            "priority": "high",
            "initial_status": "pending",
            "reason": "Duplicate submit.",
        },
    )
    assert second.status_code == 201
    assert second.json()["data"]["id"] == first.json()["data"]["id"]
    task_id = first.json()["data"]["id"]
    assert first.json()["data"]["priority_score"] is not None

    # Assign team A
    assigned = client.post(
        f"/api/v1/rescue-tasks/{task_id}/assignments",
        headers=operator,
        json={"team_id": team_a["id"], "reason": "Assign primary unit."},
    )
    assert assigned.status_code == 200
    assert assigned.json()["data"]["notification_status"] in {"simulated", "skipped_simulation"}

    # Stale expected_version fails cleanly with 409
    stale_assign = client.post(
        f"/api/v1/rescue-tasks/{task_id}/assignments",
        headers=operator,
        json={"team_id": team_b["id"], "reason": "Stale client.", "expected_version": 1},
    )
    assert stale_assign.status_code == 409

    # Reject -> frees team A -> re-queue -> assign team B -> full forward lifecycle
    rejected = client.patch(
        f"/api/v1/rescue-tasks/{task_id}/status",
        headers=operator,
        json={"status": "rejected", "reason": "Access bridge impassable for heavy truck."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["rejected_at"] is not None

    requeued = client.patch(
        f"/api/v1/rescue-tasks/{task_id}/status",
        headers=operator,
        json={"status": "pending", "reason": "Re-queue for boat unit."},
    )
    assert requeued.status_code == 200
    assert requeued.json()["data"]["assigned_team_id"] is None

    reassigned = client.post(
        f"/api/v1/rescue-tasks/{task_id}/assignments",
        headers=operator,
        json={"team_id": team_b["id"], "reason": "Assign boat-capable unit."},
    )
    assert reassigned.status_code == 200

    history = client.get(f"/api/v1/rescue-tasks/{task_id}/assignments", headers=operator)
    assert history.status_code == 200
    assert len(history.json()["data"]) >= 2

    # Double assignment guard: team_b is now 'assigned', cannot take a second task concurrently
    second_task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Parallel perimeter sweep",
            "priority": "medium",
            "reason": "Create second task.",
        },
    ).json()["data"]
    conflict_assign = client.post(
        f"/api/v1/rescue-tasks/{second_task['id']}/assignments",
        headers=operator,
        json={"team_id": team_b["id"], "reason": "Conflict attempt."},
    )
    assert conflict_assign.status_code == 409

    # accepted -> en_route -> on_scene -> in_progress -> completed
    for next_status in ("accepted", "en_route", "on_scene", "in_progress"):
        res = client.patch(
            f"/api/v1/rescue-tasks/{task_id}/status",
            headers=operator,
            json={"status": next_status, "reason": f"Transition to {next_status}."},
        )
        assert res.status_code == 200, res.text

    completed = client.patch(
        f"/api/v1/rescue-tasks/{task_id}/status",
        headers=operator,
        json={
            "status": "completed",
            "outcome": "evacuated",
            "completion_notes": "Evacuated 4 residents safely to staging shelter.",
            "reason": "Operation completed.",
        },
    )
    assert completed.status_code == 200
    comp_data = completed.json()["data"]
    assert comp_data["outcome"] == "evacuated"
    assert "Evacuated 4 residents" in comp_data["completion_notes"]
    assert comp_data["completed_at"] is not None

    # Terminal state blocks invalid transitions
    invalid = client.patch(
        f"/api/v1/rescue-tasks/{task_id}/status",
        headers=operator,
        json={"status": "in_progress", "reason": "Invalid reopen."},
    )
    assert invalid.status_code == 409


def test_advisory_matching_priority_override_pagination_and_public_summary(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = _login(client, "operator@demo.resqnet.local", demo_password)

    # Register one geo-located team near Riverside Ward 4 (12.9716, 77.5946)
    client.post(
        "/api/v1/rescue-teams",
        headers=operator,
        json={
            "name": "Hydro-01",
            "capability": "Water rescue boat",
            "latitude": 12.9720,
            "longitude": 77.5950,
            "is_demo": True,
            "reason": "Geo-tagged boat unit.",
        },
    )

    advisory_res = client.get(
        f"/api/v1/rescue-tasks/advisory-matches?incident_id={VERIFIED_INCIDENT_ID}",
        headers=operator,
    )
    assert advisory_res.status_code == 200
    advisory = advisory_res.json()["data"]
    assert "not reflect road closures" in advisory["disclaimer"]
    assert advisory["suggested_priority"] in {"high", "critical"}
    hydro_match = next(m for m in advisory["matches"] if m["team_name"] == "Hydro-01")
    assert hydro_match["straight_line_distance_km"] is not None
    assert hydro_match["straight_line_distance_km"] < 1.0
    delta_match = next(m for m in advisory["matches"] if m["team_name"] == "Delta-07")
    assert delta_match["straight_line_distance_km"] is None
    assert delta_match["missing_factors"]

    # Create task and audit priority override
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Drainage sluice relief",
            "priority": "medium",
            "initial_status": "pending",
            "reason": "Initial intake.",
        },
    ).json()["data"]
    override = client.patch(
        f"/api/v1/rescue-tasks/{task['id']}/priority",
        headers=operator,
        json={"priority": "critical", "reason": "Rising floodwater near hospital access."},
    )
    assert override.status_code == 200
    assert override.json()["data"]["priority"] == "critical"
    assert "hospital access" in override.json()["data"]["priority_override_reason"]

    # Pagination & filter meta
    page = client.get(
        "/api/v1/rescue-tasks?priority=critical&limit=1&offset=0",
        headers=operator,
    )
    assert page.status_code == 200
    assert len(page.json()["data"]) == 1
    assert page.json()["meta"]["total"] >= 1

    # Public summary requires NO auth and exposes ZERO PII or team rosters
    pub = client.get("/api/v1/rescue-tasks/public-summary")
    assert pub.status_code == 200
    body_text = pub.text
    summary = pub.json()["data"]
    assert summary["total_tasks"] >= 1
    assert "Hydro-01" not in body_text
    assert "Delta-07" not in body_text
    assert "operator@demo.resqnet.local" not in body_text


def test_rbac_role_separation_and_cross_org_isolation(
    client: TestClient,
    demo_password: str,
) -> None:
    citizen = _login(client, "citizen@demo.resqnet.local", demo_password)
    verifier = _login(client, "verifier@demo.resqnet.local", demo_password)
    coordinator = _login(client, "coordinator@demo.resqnet.local", demo_password)
    other_org = _seed_second_org_operator(client, demo_password)

    # Unauthenticated rejected
    assert client.get("/api/v1/rescue-tasks").status_code == 401
    assert client.get("/api/v1/rescue-teams").status_code == 401

    # Citizen & verifier blocked from coordination reads & writes
    for headers in (citizen, verifier):
        assert client.get("/api/v1/rescue-teams", headers=headers).status_code == 403
        assert client.get("/api/v1/rescue-tasks", headers=headers).status_code == 403
        assert (
            client.post(
                "/api/v1/rescue-teams",
                headers=headers,
                json={"name": "Rogue", "capability": "None", "reason": "Forbidden."},
            ).status_code
            == 403
        )

    # Coordinator can read queue/teams/tasks AND create tasks, but CANNOT verify incidents
    assert client.get("/api/v1/incidents/review-queue", headers=coordinator).status_code == 200
    assert (
        client.post(
            f"/api/v1/incidents/{UNVERIFIED_INCIDENT_ID}/verification",
            headers=coordinator,
            json={"status": "verified", "reason": "Coordinator cannot verify."},
        ).status_code
        == 403
    )

    task_res = client.post(
        "/api/v1/rescue-tasks",
        headers=coordinator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Coordinator dispatched assessment",
            "priority": "high",
            "reason": "Coordinator coordination role test.",
        },
    )
    assert task_res.status_code == 201
    task_id = task_res.json()["data"]["id"]

    # Cross-org IDOR protection returns 404
    assert client.get(f"/api/v1/rescue-tasks/{task_id}", headers=other_org).status_code == 404
    assert (
        client.get(f"/api/v1/rescue-tasks/{task_id}/audit", headers=other_org).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/rescue-tasks/{task_id}/priority",
            headers=other_org,
            json={"priority": "low", "reason": "Cross-org tampering."},
        ).status_code
        == 404
    )


def test_notification_dispatcher_simulation_dedupe_and_error_isolation() -> None:
    calls: list[dict[str, object]] = []

    class RecordingProvider(NotificationProvider):
        def __init__(self, should_fail: bool = False) -> None:
            self.should_fail = should_fail

        def send_sms(self, to_phone: str, message: str, is_simulation: bool) -> DeliveryResult:
            return DeliveryResult(success=True, status="simulated", provider="test")

        def send_push(
            self,
            to_token: str,
            title: str,
            message: str,
            is_simulation: bool,
            data: dict[str, str] | None = None,
        ) -> DeliveryResult:
            calls.append({"to_token": to_token, "is_simulation": is_simulation})
            if self.should_fail:
                raise RuntimeError("Push gateway offline")
            return DeliveryResult(success=True, status="simulated", provider="test")

    team = RescueTeamModel(
        id="30000000-0000-4000-8000-000000000099",
        organization_id="org-1",
        name="Alpha-1",
        capability="Rescue",
        contact_reference="+919876543210",
        availability="assigned",
        is_demo=True,
    )
    task = RescueTaskModel(
        id="50000000-0000-4000-8000-000000000099",
        organization_id="org-1",
        incident_id="inc-1",
        assigned_team_id=team.id,
        created_by_user_id="usr-1",
        title="Evacuate Ward 4",
        priority="high",
        status="assigned",
        is_demo=True,
        version=2,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )

    dispatcher = RescueNotificationDispatcher(provider=RecordingProvider())
    first_status = dispatcher.dispatch_task_event(
        event_kind="task_assigned", task=task, team=team
    )
    assert first_status == "simulated"
    assert calls[-1]["is_simulation"] is True
    assert "+919876543210" not in str(calls[-1]["to_token"])

    deduped = dispatcher.dispatch_task_event(
        event_kind="task_assigned", task=task, team=team
    )
    assert deduped == "deduplicated"
    assert len(calls) == 1

    resilient = RescueNotificationDispatcher(provider=RecordingProvider(should_fail=True))
    failed_status = resilient.dispatch_task_event(
        event_kind="task_assigned", task=task, team=team
    )
    assert failed_status == "failed_non_blocking"


def test_notification_dispatcher_lru_eviction_and_rollback_suppression(
    client: TestClient,
    demo_password: str,
    monkeypatch,
) -> None:
    calls: list[str] = []

    class TrackingProvider(NotificationProvider):
        def send_sms(self, to_phone: str, message: str, is_simulation: bool) -> DeliveryResult:
            return DeliveryResult(success=True, status="simulated", provider="test")

        def send_push(
            self,
            to_token: str,
            title: str,
            message: str,
            is_simulation: bool,
            data: dict[str, str] | None = None,
        ) -> DeliveryResult:
            calls.append((data or {}).get("task_id", ""))
            return DeliveryResult(success=True, status="simulated", provider="test")

    monkeypatch.setattr(rescue_notifications, "MAX_DEDUPE_CACHE_SIZE", 2)
    dispatcher = RescueNotificationDispatcher(provider=TrackingProvider())
    team = RescueTeamModel(
        id="30000000-0000-4000-8000-000000000077",
        organization_id="org-1",
        name="Alpha-LRU",
        capability="Rescue",
        availability="assigned",
        is_demo=True,
    )

    def _task(task_id: str) -> RescueTaskModel:
        return RescueTaskModel(
            id=task_id,
            organization_id="org-1",
            incident_id="inc-1",
            assigned_team_id=team.id,
            created_by_user_id="usr-1",
            title=f"Task {task_id[-2:]}",
            priority="high",
            status="assigned",
            is_demo=True,
            version=1,
            created_at=datetime.now(timezone.utc),
            updated_at=datetime.now(timezone.utc),
        )

    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-01"), team=team) == "simulated"
    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-02"), team=team) == "simulated"
    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-03"), team=team) == "simulated"
    # Newest keys remain cached under bounded LRU eviction while oldest (t-01) was evicted
    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-03"), team=team) == "deduplicated"
    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-02"), team=team) == "deduplicated"
    assert dispatcher.dispatch_task_event(event_kind="task_assigned", task=_task("t-01"), team=team) == "simulated"

    # Rollback isolation: failed DB commit must never dispatch a notification
    operator = _login(client, "operator@demo.resqnet.local", demo_password)
    teams = client.get("/api/v1/rescue-teams", headers=operator).json()["data"]
    avail_team = next(t for t in teams if t["availability"] == "available")
    task = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Rollback notification gate check",
            "priority": "high",
            "initial_status": "pending",
            "reason": "Verify commit failure suppresses notification.",
        },
    ).json()["data"]

    dispatched_on_failure: list[str] = []
    monkeypatch.setattr(
        RescueNotificationDispatcher,
        "dispatch_task_event",
        lambda self, **kwargs: dispatched_on_failure.append(str(kwargs.get("event_kind"))) or "simulated",
    )
    with monkeypatch.context() as m:
        def _fail_commit(self) -> None:
            raise OperationalError("COMMIT", {}, RuntimeError("simulated commit failure"))

        m.setattr(Session, "commit", _fail_commit)
        failed = client.post(
            f"/api/v1/rescue-tasks/{task['id']}/assignments",
            headers=operator,
            json={"team_id": avail_team["id"], "reason": "Must roll back."},
        )
        assert failed.status_code == 500
        assert failed.json()["error"]["code"] == "commit_failed"
    assert dispatched_on_failure == []


def test_concurrent_team_claim_and_version_race_single_winner(
    client: TestClient,
    demo_password: str,
) -> None:
    operator = _login(client, "operator@demo.resqnet.local", demo_password)
    solo_team = client.post(
        "/api/v1/rescue-teams",
        headers=operator,
        json={
            "name": "Zulu-Race-01",
            "capability": "Technical rescue",
            "is_demo": True,
            "reason": "Dedicated unit for concurrency check.",
        },
    ).json()["data"]

    task_1 = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Concurrent claim race 1",
            "priority": "high",
            "initial_status": "pending",
            "reason": "Race candidate 1.",
        },
    ).json()["data"]
    task_2 = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Concurrent claim race 2",
            "priority": "high",
            "initial_status": "pending",
            "reason": "Race candidate 2.",
        },
    ).json()["data"]

    def _claim(tid: str) -> int:
        res = client.post(
            f"/api/v1/rescue-tasks/{tid}/assignments",
            headers=operator,
            json={"team_id": solo_team["id"], "reason": "Concurrent dispatch claim."},
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(_claim, [task_1["id"], task_2["id"]]))

    assert sorted(statuses) == [200, 409]

    # Parallel status updates with the same expected_version produce exactly one 200 and one 409
    winner_id = task_1["id"] if statuses[0] == 200 else task_2["id"]
    winner = client.get(f"/api/v1/rescue-tasks/{winner_id}", headers=operator).json()["data"]
    stale_ver = winner["version"]

    def _accept(_: int) -> int:
        res = client.patch(
            f"/api/v1/rescue-tasks/{winner_id}/status",
            headers=operator,
            json={
                "status": "accepted",
                "reason": "Concurrent accept race.",
                "expected_version": stale_ver,
            },
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        accept_statuses = list(pool.map(_accept, [1, 2]))

    assert sorted(accept_statuses) == [200, 409]


def test_administrator_rbac_and_unverified_incident_gate(
    client: TestClient,
    demo_password: str,
) -> None:
    admin_password = f"{demo_password}-admin"
    with client.app.state.database.transaction() as session:
        org = session.query(OrganizationModel).filter(OrganizationModel.is_demo.is_(True)).first()
        assert org is not None
        session.add(
            UserModel(
                id="20000000-0000-4000-8000-000000000099",
                organization_id=org.id,
                email="admin@demo.resqnet.local",
                password_hash=hash_password(admin_password),
                role="administrator",
                is_active=True,
            )
        )
    admin = _login(client, "admin@demo.resqnet.local", admin_password)
    operator = _login(client, "operator@demo.resqnet.local", demo_password)

    # Unverified incidents are blocked from rescue task creation
    unverified = client.post(
        "/api/v1/rescue-tasks",
        headers=operator,
        json={
            "incident_id": UNVERIFIED_INCIDENT_ID,
            "title": "Blocked unverified dispatch",
            "priority": "high",
            "reason": "Must not bypass verification gate.",
        },
    )
    assert unverified.status_code == 409

    # Administrator can create and manage tasks
    admin_task = client.post(
        "/api/v1/rescue-tasks",
        headers=admin,
        json={
            "incident_id": VERIFIED_INCIDENT_ID,
            "title": "Administrator oversight coordination task",
            "priority": "medium",
            "reason": "Administrator role coordination check.",
        },
    )
    assert admin_task.status_code == 201


def test_alembic_phase3_migration_upgrade_and_downgrade_roundtrip(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic-phase3-roundtrip.db"
    env = dict(os.environ)
    env["DATABASE_URL"] = "sqlite:///" + db_file.as_posix()
    backend_dir = Path(__file__).resolve().parents[1]

    up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert up.returncode == 0
    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "20261206_0012"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert down.returncode == 0
    re_up = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=backend_dir,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert re_up.returncode == 0
