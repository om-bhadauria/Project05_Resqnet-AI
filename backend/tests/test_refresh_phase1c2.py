"""Phase 1C.2 Stage 1: manual live-refresh jobs.

All provider documents are fixtures; no test contacts a provider. The job
executor is advanced explicitly so queued/running/completed states are
deterministic.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.database import Database
from app.core.models import Base, DataSourceModel, DisasterEventModel
from app.ingestion.errors import ProviderFetchError
from app.ingestion.http import HttpClient, HttpResponse
from app.ingestion.providers.eonet import EonetAdapter
from app.ingestion.providers.gdacs import GdacsAdapter
from app.ingestion.providers.usgs import UsgsAdapter
from app.ingestion.refresh import (
    InvalidRefreshRequestError,
    RefreshCooldownError,
    RefreshConflictError,
    RefreshJobNotFoundError,
    RefreshService,
    RefreshStorageUnavailableError,
)
from app.ingestion.service import IngestionService
from app.main import create_app
from app.sources.schemas import SourceErrorCategory
from tests.conftest import DEMO_PASSWORD, settings_for
from tests.phase1b_support import (
    FakeHttpClient,
    eonet_document,
    eonet_event,
    gdacs_item,
    gdacs_rss,
    http_response,
    usgs_collection,
    usgs_feature,
)


GDACS_URL = "https://provider.test/gdacs"
EONET_URL = "https://provider.test/eonet"
USGS_URL = "https://provider.test/usgs"
NOW = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, value: datetime = NOW) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value

    def now(self, session) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value = self.value + timedelta(seconds=seconds)


class RecordingExecutor:
    """Collects submitted work so a test decides when a job actually runs."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, tuple, dict]] = []

    def submit(self, fn, /, *args, **kwargs):
        self.calls.append((fn, args, kwargs))
        return None

    def run_next(self) -> None:
        fn, args, kwargs = self.calls.pop(0)
        fn(*args, **kwargs)  # type: ignore[operator]

    @property
    def pending(self) -> int:
        return len(self.calls)


@pytest.fixture
def database(tmp_path: Path) -> Database:
    db = Database("sqlite:///" + (tmp_path / "refresh.db").as_posix())
    Base.metadata.create_all(db.engine)
    return db


def _responses(
    *,
    gdacs: str | None = None,
    eonet: str | None = None,
    usgs: str | None = None,
    error: Exception | None = None,
    gdacs_error: Exception | None = None,
    eonet_error: Exception | None = None,
    usgs_error: Exception | None = None,
) -> dict[str, HttpResponse | Exception]:
    result: dict[str, HttpResponse | Exception] = {}
    if gdacs is not None:
        result[GDACS_URL] = gdacs_error or error or http_response(gdacs, url=GDACS_URL)
    if eonet is not None:
        result[EONET_URL] = eonet_error or error or http_response(eonet, url=EONET_URL)
    if usgs is not None:
        result[USGS_URL] = usgs_error or error or http_response(usgs, url=USGS_URL)
    return result


def _service(
    db: Database,
    responses: dict[str, HttpResponse | Exception],
    *,
    clock: Clock | None = None,
    cooldown: int = 30,
    executor: RecordingExecutor | None = None,
    http_client: HttpClient | None = None,
) -> tuple[RefreshService, RecordingExecutor, Clock]:
    clock = clock or Clock()
    executor = executor or RecordingExecutor()
    client = http_client or FakeHttpClient(responses)

    def factory() -> IngestionService:
        return IngestionService(
            db,
            http_client=client,
            adapters=[
                GdacsAdapter(feed_url=GDACS_URL),
                EonetAdapter(feed_url=EONET_URL),
                UsgsAdapter(feed_url=USGS_URL),
            ],
            now_factory=clock,
        )

    service = RefreshService(
        db,
        ingestion_factory=factory,
        provider_ids=("gdacs", "eonet", "usgs"),
        cooldown_seconds=cooldown,
        now_factory=clock,
        lease_clock=clock,
        executor=executor,
    )
    return service, executor, clock


def _run(service: RefreshService, executor: RecordingExecutor, providers=None):
    job = service.start(providers)
    executor.run_next()
    return service.get(job["id"])


def _event_count(db: Database) -> int:
    with db.session() as session:
        return session.scalar(select(func.count()).select_from(DisasterEventModel)) or 0


def _source(db: Database, source_id: str) -> DataSourceModel:
    with db.session() as session:
        source = session.get(DataSourceModel, source_id)
        assert source is not None
        return source


# ---------------------------------------------------------------------------
# Job lifecycle and refresh behaviour
# ---------------------------------------------------------------------------


def test_refresh_all_runs_every_registered_adapter(database) -> None:
    responses = _responses(
        gdacs=gdacs_rss([gdacs_item()]),
        eonet=eonet_document([eonet_event()]),
        usgs=usgs_collection([usgs_feature()]),
    )
    service, executor, _ = _service(database, responses)

    queued = service.start()
    assert queued["status"] == "queued"
    assert queued["requested_providers"] == ["gdacs", "eonet", "usgs"]
    assert all(item["status"] == "pending" for item in queued["providers"])
    assert queued["totals"]["providers_total"] == 3

    executor.run_next()
    job = service.get(queued["id"])

    assert job["status"] == "succeeded"
    assert job["started_at"] is not None
    assert job["finished_at"] is not None
    assert [item["provider_id"] for item in job["providers"]] == [
        "gdacs",
        "eonet",
        "usgs",
    ]
    assert all(item["status"] == "succeeded" for item in job["providers"])
    assert job["totals"] == {
        "providers_total": 3,
        "providers_completed": 3,
        "providers_succeeded": 3,
        "providers_failed": 0,
        "received": 3,
        "accepted": 3,
        "rejected": 0,
        "inserted": 3,
        "updated": 0,
        "duplicates": 0,
    }
    assert _event_count(database) == 3


def test_refresh_one_provider_touches_only_that_feed(database) -> None:
    responses = _responses(usgs=usgs_collection([usgs_feature()]))
    service, executor, _ = _service(database, responses)

    job = _run(service, executor, ["usgs"])

    assert job["status"] == "succeeded"
    assert job["requested_providers"] == ["usgs"]
    assert [item["provider_id"] for item in job["providers"]] == ["usgs"]
    assert job["totals"]["providers_total"] == 1
    assert job["totals"]["inserted"] == 1
    assert len(responses) == 1
    with database.session() as session:
        assert session.get(DataSourceModel, "gdacs") is None
        assert session.get(DataSourceModel, "usgs") is not None


def test_repeated_identical_refresh_is_idempotent(database) -> None:
    responses = _responses(gdacs=gdacs_rss([gdacs_item()]))
    service, executor, _ = _service(database, responses, cooldown=0)

    first = _run(service, executor, ["gdacs"])
    second = _run(service, executor, ["gdacs"])

    assert first["totals"]["inserted"] == 1
    assert second["status"] == "succeeded"
    assert second["totals"]["inserted"] == 0
    assert second["totals"]["duplicates"] == 1
    assert _event_count(database) == 1


def test_changed_provider_payload_is_an_update_not_a_new_event(database) -> None:
    responses = _responses(gdacs=gdacs_rss([gdacs_item()]))
    service, executor, _ = _service(database, responses, cooldown=0)

    _run(service, executor, ["gdacs"])
    responses[GDACS_URL] = http_response(
        gdacs_rss([gdacs_item(title="Flood in Testland — revised")]),
        url=GDACS_URL,
    )
    second = _run(service, executor, ["gdacs"])

    assert second["totals"]["inserted"] == 0
    assert second["totals"]["updated"] == 1
    assert second["totals"]["duplicates"] == 0
    assert _event_count(database) == 1
    with database.session() as session:
        event = session.scalars(select(DisasterEventModel)).one()
        assert event.title == "Flood in Testland — revised"


def test_provider_failure_does_not_hide_other_success_or_destroy_data(database) -> None:
    good = _responses(
        gdacs=gdacs_rss([gdacs_item()]),
        eonet=eonet_document([eonet_event()]),
        usgs=usgs_collection([usgs_feature()]),
    )
    service, executor, _ = _service(database, good, cooldown=0)
    _run(service, executor)
    assert _event_count(database) == 3

    failing = _responses(
        gdacs="<rss/>",
        eonet=eonet_document([eonet_event()]),
        usgs=usgs_collection([usgs_feature()]),
        gdacs_error=ProviderFetchError(
            SourceErrorCategory.timeout,
            "provider request timed out",
        ),
    )
    service, executor, _ = _service(database, failing, cooldown=0)
    job = _run(service, executor)

    assert job["status"] == "partial"
    by_id = {item["provider_id"]: item for item in job["providers"]}
    assert by_id["gdacs"]["status"] == "failed"
    assert by_id["gdacs"]["error_category"] == "timeout"
    assert by_id["eonet"]["status"] == "succeeded"
    assert by_id["usgs"]["status"] == "succeeded"
    assert job["totals"]["providers_failed"] == 1
    assert job["totals"]["providers_succeeded"] == 2
    assert job["totals"]["duplicates"] == 2
    assert _event_count(database) == 3
    assert _source(database, "gdacs").last_error_category == "timeout"
    assert _source(database, "gdacs").last_successful_ingestion_at is not None


def test_all_provider_failures_report_failed_not_success(database) -> None:
    error = ProviderFetchError(SourceErrorCategory.unavailable, "provider connection failed")
    responses = _responses(gdacs="<rss/>", eonet="{}", usgs="{}", error=error)
    service, executor, _ = _service(database, responses, cooldown=0)

    job = _run(service, executor)

    assert job["status"] == "failed"
    assert job["totals"]["providers_failed"] == 3
    assert job["totals"]["inserted"] == 0
    assert job["error_category"] == "unavailable"
    assert _event_count(database) == 0


def test_start_rejects_unknown_duplicate_and_empty_provider_lists(database) -> None:
    service, _, _ = _service(database, {})

    with pytest.raises(InvalidRefreshRequestError):
        service.start(["https://example.test/feed"])
    with pytest.raises(InvalidRefreshRequestError):
        service.start(["gdacs", "gdacs"])
    with pytest.raises(InvalidRefreshRequestError):
        service.start([])
    assert service.list()[1] == 0


def test_single_flight_conflict_and_status(database) -> None:
    service, executor, _ = _service(database, _responses(gdacs=gdacs_rss([])))

    queued = service.start(["gdacs"])

    with pytest.raises(RefreshConflictError) as conflict:
        service.start(["gdacs"])
    assert conflict.value.active_job["id"] == queued["id"]

    status = service.status()
    assert status["mode"] == "manual"
    assert status["allowed_providers"] == ["gdacs", "eonet", "usgs"]
    assert status["active_job"]["id"] == queued["id"]
    assert status["cooldown_active"] is False
    assert executor.pending == 1

    executor.run_next()
    status = service.status()
    assert status["active_job"] is None
    assert status["latest_job"]["status"] == "succeeded"


def test_cooldown_blocks_new_jobs_until_it_elapses(database) -> None:
    clock = Clock()
    service, executor, _ = _service(
        database,
        _responses(gdacs=gdacs_rss([])),
        clock=clock,
        cooldown=30,
    )

    job = _run(service, executor, ["gdacs"])
    assert job["cooldown_until"] is not None

    with pytest.raises(RefreshCooldownError) as cooldown:
        service.start(["gdacs"])
    assert cooldown.value.retry_after_seconds == 30
    assert service.status()["cooldown_active"] is True

    clock.advance(31)
    service.start(["gdacs"])
    assert executor.pending == 1


def test_recovery_marks_orphaned_jobs_interrupted(database) -> None:
    service, executor, clock = _service(database, _responses(gdacs=gdacs_rss([])), cooldown=0)
    queued = service.start(["gdacs", "usgs"])
    assert executor.pending == 1

    assert service.recover_interrupted() == 0
    clock.advance(181)
    assert service.recover_interrupted() == 1
    job = service.get(queued["id"])

    assert job["status"] == "interrupted"
    assert job["finished_at"] is not None
    assert job["error_detail"] == "refresh job was interrupted by a server restart"
    assert all(item["status"] == "failed" for item in job["providers"])
    assert job["cooldown_until"] is None
    assert service.status()["active_job"] is None
    service.start(["gdacs"])


def test_missing_job_table_returns_a_safe_storage_error(tmp_path: Path) -> None:
    db = Database("sqlite:///" + (tmp_path / "unmigrated.db").as_posix())
    service, _, _ = _service(db, {})

    with pytest.raises(RefreshStorageUnavailableError):
        service.start(["gdacs"])
    with pytest.raises(RefreshStorageUnavailableError):
        service.status()
    with pytest.raises(RefreshStorageUnavailableError):
        service.get("00000000-0000-0000-0000-000000000000")


def test_unknown_job_id_is_not_found(database) -> None:
    service, _, _ = _service(database, {})
    with pytest.raises(RefreshJobNotFoundError):
        service.get("00000000-0000-0000-0000-000000000000")


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------


def _operator_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": "operator@demo.resqnet.local", "password": DEMO_PASSWORD},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def _api_client(
    tmp_path: Path,
    responses: dict[str, HttpResponse | Exception],
    *,
    cooldown: int = 0,
    rate_limit: int | None = None,
    clock: Clock | None = None,
) -> tuple[TestClient, RecordingExecutor, Clock, RefreshService]:
    settings = settings_for(tmp_path / "api-refresh.db")
    if rate_limit is not None:
        settings = replace(settings, rate_limit_refresh_requests=rate_limit)
    settings = replace(settings, refresh_cooldown_seconds=cooldown)
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    app.state.refresh_service.close()
    service, executor, clock = _service(
        app.state.database,
        responses,
        clock=clock,
        cooldown=cooldown,
    )
    app.state.refresh_service = service
    return TestClient(app), executor, clock, service


def test_api_returns_202_then_reports_progress_and_result(tmp_path: Path) -> None:
    client, executor, _, _ = _api_client(
        tmp_path,
        _responses(gdacs=gdacs_rss([gdacs_item()])),
    )
    with client:
        headers = _operator_headers(client)
        response = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert response.status_code == 202
        body = response.json()
        job_id = body["data"]["id"]
        assert body["data"]["status"] == "queued"
        assert body["data"]["requested_providers"] == ["gdacs"]
        assert body["meta"]["request_id"]

        queued = client.get(f"/api/v1/ingestion/refresh/{job_id}", headers=headers)
        assert queued.status_code == 200
        assert queued.json()["data"]["status"] == "queued"

        executor.run_next()

        finished = client.get(
            f"/api/v1/ingestion/refresh/{job_id}",
            headers=headers,
        ).json()["data"]
        assert finished["status"] == "succeeded"
        assert finished["totals"]["inserted"] == 1
        assert finished["providers"][0]["provider_id"] == "gdacs"

        status = client.get(
            "/api/v1/ingestion/refresh/status",
            headers=headers,
        ).json()["data"]
        assert status["active_job"] is None
        assert status["latest_job"]["id"] == job_id
        assert status["allowed_providers"] == ["gdacs", "eonet", "usgs"]

        history = client.get("/api/v1/ingestion/refresh", headers=headers).json()
        assert history["meta"]["total"] == 1
        assert history["data"][0]["id"] == job_id


def test_api_empty_body_refreshes_all_and_rejects_arbitrary_input(tmp_path: Path) -> None:
    client, _, _, _ = _api_client(
        tmp_path,
        _responses(
            gdacs=gdacs_rss([]),
            eonet=eonet_document([]),
            usgs=usgs_collection([]),
        ),
        rate_limit=10,
    )
    with client:
        headers = _operator_headers(client)
        started = client.post("/api/v1/ingestion/refresh", headers=headers)
        assert started.status_code == 202
        assert started.json()["data"]["requested_providers"] == [
            "gdacs",
            "eonet",
            "usgs",
        ]

        bad_provider = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["https://attacker.test/feed"]},
            headers=headers,
        )
        assert bad_provider.status_code == 422
        assert "not registered" in bad_provider.json()["error"]["message"]

        arbitrary_field = client.post(
            "/api/v1/ingestion/refresh",
            json={"url": "https://attacker.test/feed"},
            headers=headers,
        )
        assert arbitrary_field.status_code == 422

        duplicate = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["usgs", "usgs"]},
            headers=headers,
        )
        assert duplicate.status_code == 422


def test_api_conflict_cooldown_and_not_found_errors(tmp_path: Path) -> None:
    client, executor, _, _ = _api_client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
        cooldown=60,
    )
    with client:
        headers = _operator_headers(client)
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
        assert conflict.json()["error"]["code"] == "refresh_in_progress"
        assert conflict.json()["error"]["details"][0]["field"] == "job_id"

        executor.run_next()

        cooling = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["gdacs"]},
            headers=headers,
        )
        assert cooling.status_code == 429
        assert cooling.json()["error"]["code"] == "refresh_cooldown"
        assert cooling.headers["Retry-After"] == "60"

        missing = client.get(
            "/api/v1/ingestion/refresh/00000000-0000-0000-0000-000000000000",
            headers=headers,
        )
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "not_found"


def test_api_rate_limits_refresh_triggers(tmp_path: Path) -> None:
    client, _, _, _ = _api_client(
        tmp_path,
        _responses(gdacs=gdacs_rss([])),
        rate_limit=1,
    )
    with client:
        headers = _operator_headers(client)
        assert (
            client.post("/api/v1/ingestion/refresh", headers=headers).status_code
            == 202
        )
        limited = client.post("/api/v1/ingestion/refresh", headers=headers)
        assert limited.status_code == 429
        assert limited.json()["error"]["code"] == "rate_limited"
        assert int(limited.headers["Retry-After"]) >= 1


def test_api_response_contains_no_feed_urls_or_secrets(tmp_path: Path) -> None:
    client, executor, _, _ = _api_client(
        tmp_path,
        _responses(usgs=usgs_collection([usgs_feature()])),
    )
    with client:
        headers = _operator_headers(client)
        job_id = client.post(
            "/api/v1/ingestion/refresh",
            json={"providers": ["usgs"]},
            headers=headers,
        ).json()["data"]["id"]
        executor.run_next()
        text = json.dumps(
            client.get(
                f"/api/v1/ingestion/refresh/{job_id}",
                headers=headers,
            ).json()
        )
        assert "provider.test" not in text
        assert "http://" not in text
        assert "https://" not in text
        assert "Authorization" not in text


def test_api_missing_table_boots_and_returns_503(tmp_path: Path) -> None:
    settings = settings_for(tmp_path / "unmigrated-api.db")
    app = create_app(settings)
    # Auth and the rest of the schema exist; only refresh job storage is absent.
    Base.metadata.create_all(
        app.state.database.engine,
        tables=[
            table
            for name, table in Base.metadata.tables.items()
            if name != "refresh_jobs"
        ],
    )
    app.state.refresh_service.close()
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/ingestion/refresh",
            headers=_operator_headers(client),
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "refresh_unavailable"
        assert client.get("/api/v1/health").status_code == 200


def test_empty_provider_registry_cannot_report_successful_refresh(
    tmp_path: Path,
) -> None:
    from app.ingestion.refresh import RefreshJobStore

    db = Database("sqlite:///" + (tmp_path / "empty-providers.db").as_posix())
    Base.metadata.create_all(db.engine)
    executor = RecordingExecutor()
    try:
        with pytest.raises(ValueError, match="at least one provider must be registered"):
            RefreshService(
                db,
                ingestion_factory=lambda: IngestionService(db, adapters=()),
                provider_ids=(),
                cooldown_seconds=30,
                executor=executor,
            )

        # Even direct job-store completion with zero providers must fail explicitly.
        store = RefreshJobStore(db)
        _, execution = store.create(())
        finished = store.finish(execution, cooldown_seconds=0)
        assert finished["status"] == "failed"
        assert finished["error_category"] == SourceErrorCategory.configuration.value
        assert finished["error_detail"] == "no registered providers were executed"
    finally:
        db.engine.dispose()


def test_deterministic_job_ordering_and_terminal_history_allows_new_refresh(
    tmp_path: Path,
) -> None:
    from app.core.models import RefreshJobModel

    db = Database("sqlite:///" + (tmp_path / "ordering.db").as_posix())
    Base.metadata.create_all(db.engine)
    clock = Clock()
    executor = RecordingExecutor()
    service = RefreshService(
        db,
        ingestion_factory=lambda: IngestionService(
            db,
            http_client=FakeHttpClient({GDACS_URL: http_response(gdacs_rss([]), url=GDACS_URL)}),
            adapters=[GdacsAdapter(feed_url=GDACS_URL)],
            now_factory=clock,
        ),
        provider_ids=("gdacs",),
        cooldown_seconds=0,
        now_factory=clock,
        lease_clock=clock,
        executor=executor,
    )
    try:
        # Insert two terminal jobs sharing identical requested_at and created_at timestamps.
        with db.transaction() as session:
            session.add_all(
                [
                    RefreshJobModel(
                        id="00000000-0000-0000-0000-000000000001",
                        status="interrupted",
                        trigger="manual",
                        requested_providers=["gdacs"],
                        providers=[],
                        totals={"providers_total": 1, "providers_completed": 1, "providers_succeeded": 0, "providers_failed": 1, "received": 0, "accepted": 0, "rejected": 0, "inserted": 0, "updated": 0, "duplicates": 0},
                        active_key=None,
                        requested_at=NOW,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                    RefreshJobModel(
                        id="00000000-0000-0000-0000-00000000000a",
                        status="failed",
                        trigger="manual",
                        requested_providers=["gdacs"],
                        providers=[],
                        totals={"providers_total": 1, "providers_completed": 1, "providers_succeeded": 0, "providers_failed": 1, "received": 0, "accepted": 0, "rejected": 0, "inserted": 0, "updated": 0, "duplicates": 0},
                        active_key=None,
                        requested_at=NOW,
                        created_at=NOW,
                        updated_at=NOW,
                    ),
                ]
            )

        status = service.status()
        assert status["active_job"] is None
        assert status["latest_job"]["id"] == "00000000-0000-0000-0000-00000000000a"
        items, total = service.list()
        assert total == 2
        assert [item["id"] for item in items] == [
            "00000000-0000-0000-0000-00000000000a",
            "00000000-0000-0000-0000-000000000001",
        ]

        # Historical terminal jobs must not block starting a fresh refresh job.
        queued = service.start(["gdacs"])
        executor.run_next()
        assert service.get(queued["id"])["status"] == "succeeded"
    finally:
        db.engine.dispose()
