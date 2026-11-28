"""Phase 3A.2: manual refresh authorization and audit trail.

Every refresh control route must reject anonymous and non-operator callers
before any job row is written or any provider feed is contacted. Accepted
manual triggers must leave an append-only audit trail with the authenticated
actor, the requested providers, the job identifier, and the final outcome.

All provider data here is fixture data; no test contacts a real provider.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.auth.security import hash_password
from app.core.database import Database
from app.core.models import (
    AuditEventModel,
    Base,
    OrganizationModel,
    RefreshJobModel,
    UserModel,
)
from app.ingestion.refresh import (
    AUDIT_COMPLETED_ACTION,
    AUDIT_REQUESTED_ACTION,
    RefreshActor,
    RefreshService,
    RefreshStorageUnavailableError,
)
from app.main import create_app
from tests.conftest import DEMO_PASSWORD, settings_for
from tests.phase1b_support import FakeHttpClient, gdacs_rss, usgs_collection, usgs_feature
from tests.test_refresh_phase1c2 import (
    Clock,
    RecordingExecutor,
    _responses,
    _service,
)


CITIZEN_EMAIL = "citizen@demo.resqnet.local"
VERIFIER_EMAIL = "verifier@demo.resqnet.local"
OPERATOR_EMAIL = "operator@demo.resqnet.local"
MISSING_JOB_ID = "00000000-0000-0000-0000-000000000000"

REFRESH_REQUESTS = [
    ("get", "/api/v1/ingestion/refresh", None),
    ("post", "/api/v1/ingestion/refresh", None),
    ("get", "/api/v1/ingestion/refresh/status", None),
    ("get", f"/api/v1/ingestion/refresh/{MISSING_JOB_ID}", None),
]


def _login(client: TestClient, email: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": DEMO_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def _operator_login(client: TestClient) -> dict[str, str]:
    return _login(client, OPERATOR_EMAIL)


def _operator_identity(client: TestClient) -> tuple[str, str]:
    with client.app.state.database.session() as session:
        user = session.scalar(
            select(UserModel).where(UserModel.email == OPERATOR_EMAIL)
        )
        assert user is not None
        return user.id, user.organization_id


def _client(
    tmp_path: Path,
    responses: dict,
    *,
    cooldown: int = 0,
    rate_limit: int | None = None,
) -> tuple[TestClient, RecordingExecutor, RefreshService, FakeHttpClient, Clock]:
    settings = settings_for(tmp_path / "refresh-security.db")
    if rate_limit is not None:
        settings = replace(settings, rate_limit_refresh_requests=rate_limit)
    settings = replace(settings, refresh_cooldown_seconds=cooldown)
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    app.state.refresh_service.close()
    http_client = FakeHttpClient(responses)
    service, executor, clock = _service(
        app.state.database,
        responses,
        cooldown=cooldown,
        http_client=http_client,
    )
    app.state.refresh_service = service
    return TestClient(app), executor, service, http_client, clock


def _request(
    client: TestClient,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body=None,
):
    if body is None:
        return client.request(method, path, headers=headers)
    return client.request(method, path, headers=headers, json=body)


def _job_count(client: TestClient) -> int:
    with client.app.state.database.session() as session:
        return (
            session.scalar(select(func.count()).select_from(RefreshJobModel)) or 0
        )


def _audit_rows(
    client: TestClient,
    action: str | None = None,
) -> list[AuditEventModel]:
    with client.app.state.database.session() as session:
        statement = select(AuditEventModel).order_by(
            AuditEventModel.created_at.asc()
        )
        if action is not None:
            statement = statement.where(AuditEventModel.action == action)
        return list(session.scalars(statement).all())


# ---------------------------------------------------------------------------
# Rejection before any side effect
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("method,path,body", REFRESH_REQUESTS)
def test_anonymous_and_invalid_tokens_receive_401(
    tmp_path: Path, method: str, path: str, body
) -> None:
    client, executor, _, http_client, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        for headers in (
            None,
            {"Authorization": "Bearer not-a-real-token"},
            {"Authorization": "Basic Z3Vlc3Q6Z3Vlc3Q="},
        ):
            response = _request(client, method, path, headers=headers, body=body)
            assert response.status_code == 401

        assert executor.pending == 0
        assert http_client.calls == []
        assert _job_count(client) == 0
        assert _audit_rows(client) == []


@pytest.mark.parametrize("email", [CITIZEN_EMAIL, VERIFIER_EMAIL])
@pytest.mark.parametrize("method,path,body", REFRESH_REQUESTS)
def test_authenticated_non_operator_roles_receive_403(
    tmp_path: Path, email: str, method: str, path: str, body
) -> None:
    client, executor, _, http_client, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        headers = _login(client, email)
        response = _request(client, method, path, headers=headers, body=body)
        assert response.status_code == 403

        assert executor.pending == 0
        assert http_client.calls == []
        assert _job_count(client) == 0
        assert _audit_rows(client) == []


def test_invalid_provider_request_is_rejected_before_any_audit(
    tmp_path: Path,
) -> None:
    client, executor, _, http_client, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        headers = _operator_login(client)
        response = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["https://attacker.test/feed"]},
            headers=headers,
        )
        assert response.status_code == 422

        assert executor.pending == 0
        assert http_client.calls == []
        assert _job_count(client) == 0
        assert _audit_rows(client) == []


# ---------------------------------------------------------------------------
# Authorized operator behaviour
# ---------------------------------------------------------------------------


def test_operator_can_trigger_and_inspect_every_route(tmp_path: Path) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(usgs=usgs_collection([usgs_feature()])),
    )
    with client:
        headers = _operator_login(client)

        started = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["usgs"]},
            headers=headers,
        )
        assert started.status_code == 202
        job_id = started.json()["data"]["id"]

        detail = client.get(
            f"/api/v1/ingestion/refresh/{job_id}",
            headers=headers,
        )
        assert detail.status_code == 200
        assert detail.json()["data"]["status"] == "queued"

        status = client.get(
            "/api/v1/ingestion/refresh/status",
            headers=headers,
        )
        assert status.status_code == 200
        assert status.json()["data"]["active_job"]["id"] == job_id

        history = client.get("/api/v1/ingestion/refresh", headers=headers)
        assert history.status_code == 200
        assert history.json()["meta"]["total"] == 1

        executor.run_next()

        finished = client.get(
            f"/api/v1/ingestion/refresh/{job_id}",
            headers=headers,
        ).json()["data"]
        assert finished["status"] == "succeeded"
        assert finished["totals"]["inserted"] == 1


def test_accepted_trigger_records_actor_providers_and_job(tmp_path: Path) -> None:
    client, _, _, _, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        headers = _operator_login(client)
        actor_id, organization_id = _operator_identity(client)

        job_id = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        ).json()["data"]["id"]

        requested = _audit_rows(client, AUDIT_REQUESTED_ACTION)
        assert len(requested) == 1
        record = requested[0]
        assert record.action == AUDIT_REQUESTED_ACTION
        assert record.entity_type == "refresh_job"
        assert record.entity_id == job_id
        assert record.actor_user_id == actor_id
        assert record.organization_id == organization_id
        assert record.created_at is not None
        assert record.details == {
            "trigger": "manual",
            "job_id": job_id,
            "requested_providers": "gdacs",
        }


def test_completed_job_records_final_outcome(tmp_path: Path) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(usgs=usgs_collection([usgs_feature()])),
    )
    with client:
        headers = _operator_login(client)
        actor_id, organization_id = _operator_identity(client)

        job_id = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["usgs"]},
            headers=headers,
        ).json()["data"]["id"]
        executor.run_next()

        completed = _audit_rows(client, AUDIT_COMPLETED_ACTION)
        assert len(completed) == 1
        record = completed[0]
        assert record.entity_type == "refresh_job"
        assert record.entity_id == job_id
        assert record.actor_user_id == actor_id
        assert record.organization_id == organization_id
        assert record.details["trigger"] == "manual"
        assert record.details["job_id"] == job_id
        assert record.details["requested_providers"] == "usgs"
        assert record.details["outcome"] == "succeeded"
        assert record.details["providers_completed"] == "1"
        assert record.details["providers_failed"] == "0"
        assert record.details["received"] == "1"
        assert record.details["accepted"] == "1"
        assert record.details["rejected"] == "0"


def test_conflict_and_cooldown_rejections_add_no_duplicate_audit(
    tmp_path: Path,
) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
        cooldown=60,
    )
    with client:
        headers = _operator_login(client)

        first = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert first.status_code == 202

        conflict = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert conflict.status_code == 409
        assert _job_count(client) == 1
        assert len(_audit_rows(client, AUDIT_REQUESTED_ACTION)) == 1
        assert executor.pending == 1

        executor.run_next()

        cooling = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert cooling.status_code == 429
        assert _job_count(client) == 1
        assert len(_audit_rows(client, AUDIT_REQUESTED_ACTION)) == 1
        assert len(_audit_rows(client, AUDIT_COMPLETED_ACTION)) == 1


def test_authorized_rate_limit_and_single_flight_still_apply(
    tmp_path: Path,
) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
        rate_limit=1,
    )
    with client:
        headers = _operator_login(client)

        first = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert first.status_code == 202

        limited = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"

        assert executor.pending == 1
        assert _job_count(client) == 1
        assert len(_audit_rows(client, AUDIT_REQUESTED_ACTION)) == 1


def test_authorized_refresh_reports_single_flight_conflict(tmp_path: Path) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        headers = _operator_login(client)

        first = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert first.status_code == 202

        second = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "refresh_in_progress"
        assert second.json()["error"]["details"][0]["reason"] == first.json()["data"]["id"]

        assert executor.pending == 1
        assert _job_count(client) == 1
        assert len(_audit_rows(client, AUDIT_REQUESTED_ACTION)) == 1


def test_refresh_audit_and_responses_leak_no_credentials(tmp_path: Path) -> None:
    client, executor, _, _, _ = _client(
        tmp_path,
        _responses(usgs=usgs_collection([usgs_feature()])),
    )
    with client:
        headers = _operator_login(client)
        token = headers["Authorization"].removeprefix("Bearer ")

        job_id = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["usgs"]},
            headers=headers,
        ).json()["data"]["id"]
        executor.run_next()
        response_text = str(
            client.get(
                f"/api/v1/ingestion/refresh/{job_id}",
                headers=headers,
            ).json()
        )
        audit_text = str(
            [
                (record.action, record.details)
                for record in _audit_rows(client)
            ]
        )

        for text in (response_text, audit_text):
            assert token not in text
            assert "Authorization" not in text
            assert "password" not in text.lower()
            assert "provider.test" not in text
            assert "https://" not in text


def test_interrupted_recovery_records_outcome_with_original_actor(
    tmp_path: Path,
) -> None:
    client, _, service, http_client, clock = _client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
    )
    with client:
        headers = _operator_login(client)
        actor_id, organization_id = _operator_identity(client)

        job_id = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        ).json()["data"]["id"]

        assert service.recover_interrupted() == 0
        clock.advance(181)
        assert service.recover_interrupted() == 1

        completed = _audit_rows(client, AUDIT_COMPLETED_ACTION)
        assert len(completed) == 1
        assert completed[0].entity_id == job_id
        assert completed[0].actor_user_id == actor_id
        assert completed[0].organization_id == organization_id
        assert completed[0].details["outcome"] == "interrupted"
        assert http_client.calls == []


# ---------------------------------------------------------------------------
# Service-level failure outcome
# ---------------------------------------------------------------------------


class FailingExecutor:
    def submit(self, fn, /, *args, **kwargs):
        raise RuntimeError("worker thread pool is shut down")


def test_unstartable_job_records_failed_outcome(tmp_path: Path) -> None:
    database = Database("sqlite:///" + (tmp_path / "failed-start.db").as_posix())
    Base.metadata.create_all(database.engine)
    organization_id = "93000000-0000-4000-8000-000000000001"
    user_id = "93000000-0000-4000-8000-000000000002"
    with database.transaction() as session:
        session.add(
            OrganizationModel(
                id=organization_id,
                name="Refresh Operator Organization",
                is_demo=True,
            )
        )
        session.add(
            UserModel(
                id=user_id,
                organization_id=organization_id,
                email="operator@refresh.test",
                password_hash=hash_password(DEMO_PASSWORD),
                role="rescue_operator",
                is_active=True,
            )
        )

    service, _, _ = _service(database, {}, executor=FailingExecutor())  # type: ignore[arg-type]
    actor = RefreshActor(user_id=user_id, organization_id=organization_id)

    with pytest.raises(RefreshStorageUnavailableError):
        service.start(["gdacs"], actor=actor)

    with database.session() as session:
        job = session.scalars(select(RefreshJobModel)).one()
        requested = session.scalars(
            select(AuditEventModel).where(
                AuditEventModel.action == AUDIT_REQUESTED_ACTION
            )
        ).one()
        completed = session.scalars(
            select(AuditEventModel).where(
                AuditEventModel.action == AUDIT_COMPLETED_ACTION
            )
        ).one()

    assert job.status == "failed"
    assert requested.actor_user_id == user_id
    assert requested.details["job_id"] == job.id
    assert completed.actor_user_id == user_id
    assert completed.organization_id == organization_id
    assert completed.details["outcome"] == "failed"
    assert completed.details["job_id"] == job.id


# ---------------------------------------------------------------------------
# Public reads stay public
# ---------------------------------------------------------------------------


def test_public_event_and_source_reads_remain_anonymous(tmp_path: Path) -> None:
    client, _, _, _, _ = _client(tmp_path, _responses())
    with client:
        events = client.get("/api/v1/events")
        sources = client.get("/api/v1/sources")
        assert events.status_code == 200
        assert sources.status_code == 200
