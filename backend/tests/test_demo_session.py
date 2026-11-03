"""Local demo-session contract.

The demo session is a development/test convenience, not a bypass. These tests
prove that it resolves only the seeded operator, refuses every non-local or
non-demo configuration, and still leaves role and organization enforcement on
every downstream route.
"""

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.models import Base, UserModel
from app.main import create_app
from tests.conftest import settings_for


def build_client(tmp_path: Path, **overrides) -> TestClient:
    settings = replace(settings_for(tmp_path / "resqnet-test.db"), **overrides)
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    return TestClient(app)


def test_demo_session_issues_scoped_operator_token(client: TestClient) -> None:
    response = client.post("/api/v1/auth/demo-session")

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["demo_session"] is True
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "operator@demo.resqnet.local"
    assert data["user"]["role"] == "rescue_operator"
    assert data["user"]["organization_id"] == "20000000-0000-4000-8000-000000000001"

    headers = {"Authorization": "Bearer " + data["access_token"]}
    assert client.get("/api/v1/incidents/review-queue", headers=headers).status_code == 200
    assert client.get("/api/v1/rescue-teams", headers=headers).status_code == 200
    assert client.get("/api/v1/rescue-tasks", headers=headers).status_code == 200


def test_demo_session_does_not_grant_verifier_actions(client: TestClient) -> None:
    token = client.post("/api/v1/auth/demo-session").json()["data"]["access_token"]
    headers = {"Authorization": "Bearer " + token}

    response = client.post(
        "/api/v1/incidents/10000000-0000-4000-8000-000000000004/verification",
        headers=headers,
        json={"status": "under_review", "reason": "Operator must not verify."},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_demo_session_still_rejects_missing_tokens(client: TestClient) -> None:
    assert client.get("/api/v1/rescue-teams").status_code == 401
    assert client.get("/api/v1/incidents/review-queue").status_code == 401


def test_normal_password_login_remains_unchanged(
    client: TestClient, demo_password: str
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "operator@demo.resqnet.local", "password": demo_password},
    )

    assert response.status_code == 200
    assert response.json()["data"]["user"]["role"] == "rescue_operator"
    assert "demo_session" not in response.json()["data"]


def test_demo_session_disabled_when_flag_is_off(tmp_path: Path) -> None:
    with build_client(tmp_path, demo_auto_login=False) as client:
        response = client.post("/api/v1/auth/demo-session")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_demo_session_disabled_when_seeding_is_off(tmp_path: Path) -> None:
    with build_client(tmp_path, seed_demo_data=False) as client:
        response = client.post("/api/v1/auth/demo-session")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_demo_session_disabled_outside_development_and_test(tmp_path: Path) -> None:
    with build_client(tmp_path, environment="production") as client:
        response = client.post("/api/v1/auth/demo-session")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_demo_session_disabled_for_non_loopback_client(tmp_path: Path) -> None:
    settings = settings_for(tmp_path / "resqnet-test.db")
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    with TestClient(app, client=("203.0.113.9", 50000)) as remote_client:
        response = remote_client.post("/api/v1/auth/demo-session")

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_demo_session_fails_closed_when_seeded_operator_is_missing(
    tmp_path: Path,
) -> None:
    with build_client(tmp_path) as client:
        with client.app.state.database.transaction() as session:
            operator = session.get(
                UserModel, "40000000-0000-4000-8000-000000000003"
            )
            assert operator is not None
            session.delete(operator)
        response = client.post("/api/v1/auth/demo-session")

    assert response.status_code == 404
    assert "seeded demo operator" in response.json()["error"]["message"].lower()


@pytest.mark.parametrize("email", ["verifier@demo.resqnet.local", "citizen@demo.resqnet.local"])
def test_demo_session_never_selects_another_seeded_role(
    client: TestClient, email: str
) -> None:
    data = client.post("/api/v1/auth/demo-session").json()["data"]

    assert data["user"]["email"] == "operator@demo.resqnet.local"
    assert data["user"]["email"] != email
