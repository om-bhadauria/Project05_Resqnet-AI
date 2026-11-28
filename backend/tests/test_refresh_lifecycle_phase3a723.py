"""Offline lifecycle integration tests for execution-ticket fencing."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import FrozenInstanceError, is_dataclass, replace
from datetime import timedelta
from inspect import Parameter, signature
from pathlib import Path
import threading
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, func, inspect as sa_inspect, select, update
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import Database
from app.core.models import (
    AuditEventModel,
    Base,
    DataSourceModel,
    DisasterEventModel,
    EventSourceRecordModel,
    OrganizationModel,
    RefreshJobModel,
    SchedulerLeaseModel,
    UserModel,
)
from app.core.timeutil import ensure_utc
from app.ingestion import job_fencing, refresh
from app.ingestion.leasing import JobFence, WriteAuthority, instance_lease_name
from app.ingestion.recovery import RecoveryOutcome, RefreshJobRecovery
from app.ingestion.service import IngestionService, ProviderRunSummary
from app.main import create_app
from tests.conftest import settings_for
from tests.ingestion_reliability_support import build_service
from tests.phase1b_support import usgs_collection, usgs_feature
from tests.test_refresh_phase1c2 import RecordingExecutor
from tests.test_refresh_recovery_phase3a72 import (
    FixedClock,
    _audits,
    _row,
    clock as clock,
    database as database,
)


PROVIDERS = ("usgs", "eonet")
OPERATIONS = (
    "mark_running",
    "mark_provider_running",
    "record_provider_result",
    "record_provider_failure",
    "finish",
    "fail_unstarted",
    "fail_running",
)
METHODS = OPERATIONS[:-1]
PUBLIC_KEYS = {
    "id", "status", "trigger", "requested_providers", "providers", "totals",
    "requested_at", "started_at", "finished_at", "cooldown_until",
    "error_category", "error_detail",
}


@pytest.fixture
def actor(database: Database) -> refresh.RefreshActor:
    with database.transaction() as session:
        session.add(OrganizationModel(id="lifecycle-org", name="Lifecycle fixture"))
        session.flush()
        session.add(UserModel(
            id="lifecycle-operator", organization_id="lifecycle-org",
            email="lifecycle@example.test", password_hash="not-a-credential",
            role="rescue_operator",
        ))
    return refresh.RefreshActor(
        user_id="lifecycle-operator", organization_id="lifecycle-org",
    )


@pytest.fixture
def jobs(database: Database, clock: FixedClock) -> refresh.RefreshJobStore:
    return refresh.RefreshJobStore(
        database, now_factory=lambda: clock.value, lease_clock=clock,
        liveness_ttl_seconds=90,
    )


def _summary(clock: FixedClock, provider_id: str = "usgs") -> ProviderRunSummary:
    return ProviderRunSummary(
        provider_id=provider_id, status="succeeded", received=1, accepted=1,
        rejected=0, inserted=1, updated=0, duplicates=0, error_category=None,
        error_detail=None, started_at=clock.value, finished_at=clock.value,
    )


def _state(database: Database):
    with database.session() as session:
        return tuple(
            deepcopy([dict(row) for row in session.execute(
                select(model.__table__).order_by(*model.__table__.primary_key.columns)
            ).mappings()])
            for model in (RefreshJobModel, SchedulerLeaseModel, AuditEventModel)
        )


def _create(jobs, database, *, actor=None, scheduled=False):
    public, execution = jobs.create(PROVIDERS, actor=actor)
    if scheduled:
        # Scheduled ownership is fixture-only; no scheduler is started.
        leader = jobs.leases.acquire("scheduler", jobs.instance_id, ttl_seconds=90)
        assert leader is not None
        with database.transaction() as session:
            session.execute(update(RefreshJobModel).where(
                RefreshJobModel.id == execution.job_id,
            ).values(
                trigger="scheduled", owner_kind="scheduled", scheduler_epoch=leader.version,
            ))
        execution = refresh.RefreshExecution(
            job_id=execution.job_id,
            fence=JobFence.scheduled(
                owner_id=jobs.instance_id, owner_epoch=execution.fence.owner_epoch,
                scheduler_epoch=leader.version,
            ),
            authority=WriteAuthority.scheduled(
                instance_id=jobs.instance_id,
                liveness_epoch=execution.authority.liveness_epoch,
                scheduler_epoch=leader.version,
            ),
        )
    return public, execution


def _prepare(jobs, database, clock, operation, *, actor=None, scheduled=False):
    _, execution = _create(jobs, database, actor=actor, scheduled=scheduled)
    if operation not in {"mark_running", "fail_unstarted"}:
        assert jobs.mark_running(execution) is None
    if operation in {"record_provider_result", "record_provider_failure"}:
        assert jobs.mark_provider_running(execution, "usgs") is None
    if operation == "finish":
        for provider_id in PROVIDERS:
            assert jobs.mark_provider_running(execution, provider_id) is None
            assert jobs.record_provider_result(execution, _summary(clock, provider_id)) is None
    return execution


def _invoke(jobs, operation, execution, clock):
    if operation == "mark_running":
        return jobs.mark_running(execution)
    if operation == "mark_provider_running":
        return jobs.mark_provider_running(execution, "usgs")
    if operation == "record_provider_result":
        return jobs.record_provider_result(execution, _summary(clock))
    if operation == "record_provider_failure":
        return jobs.record_provider_failure(execution, "usgs", "fixture provider failure")
    if operation == "finish":
        return jobs.finish(execution, cooldown_seconds=30)
    if operation == "fail_running":
        return jobs.fail_unstarted(execution, "fixture factory failure", expected_status="running")
    assert operation == "fail_unstarted"
    return jobs.fail_unstarted(execution, "fixture submission failure")


def _service(database, clock, *, ttl=90, executor=None):
    executor = executor if executor is not None else RecordingExecutor()
    runner = Mock(spec=IngestionService)
    runner.run.side_effect = lambda provider_id: _summary(clock, provider_id)
    factory = Mock(return_value=runner)
    service = refresh.RefreshService(
        database, ingestion_factory=factory, provider_ids=PROVIDERS,
        cooldown_seconds=30, now_factory=lambda: clock.value, executor=executor,
        lease_clock=clock, liveness_ttl_seconds=ttl,
    )
    return service, executor, factory, runner


def _assert_outcome(database, execution, actor, outcome):
    audits = _audits(database, execution.job_id)
    assert len(audits) == 1
    audit = audits[0]
    assert (audit.actor_user_id, audit.organization_id) == (actor.user_id, actor.organization_id)
    assert audit.entity_type == refresh.AUDIT_ENTITY_TYPE
    assert audit.details["job_id"] == execution.job_id
    assert audit.details["outcome"] == outcome
    assert audit.details["requested_providers"] == ",".join(PROVIDERS)


def test_creation_commits_ticket_heartbeat_lease_and_actor_together(database, jobs, clock, actor):
    committed = []

    def before_commit(session):
        session.flush()
        row = session.scalars(select(RefreshJobModel)).one_or_none()
        if row is None:
            return
        lease = session.get(SchedulerLeaseModel, instance_lease_name(jobs.instance_id))
        audit = session.scalars(select(AuditEventModel).where(
            AuditEventModel.entity_id == row.id,
            AuditEventModel.action == refresh.AUDIT_REQUESTED_ACTION,
        )).one()
        assert lease is not None
        assert (row.owner_kind, row.owner_id, row.owner_epoch, row.scheduler_epoch) == (
            "manual", jobs.instance_id, lease.version, None,
        )
        assert ensure_utc(row.heartbeat_at) == ensure_utc(lease.heartbeat_at) == clock.value
        assert (audit.actor_user_id, audit.organization_id) == (actor.user_id, actor.organization_id)
        committed.append(row.id)

    event.listen(database.session_factory, "before_commit", before_commit)
    try:
        public, execution = jobs.create(PROVIDERS, actor=actor)
    finally:
        event.remove(database.session_factory, "before_commit", before_commit)

    assert committed == [public["id"]]
    assert set(public) == PUBLIC_KEYS
    assert public["status"] == "queued" and public["trigger"] == "manual"
    assert [item["status"] for item in public["providers"]] == ["pending", "pending"]
    assert UUID(jobs.instance_id).version == 4
    assert execution.job_id == public["id"]
    assert isinstance(execution, refresh.RefreshExecution) and is_dataclass(execution)
    assert execution.fence == JobFence.manual(owner_id=jobs.instance_id, owner_epoch=1)
    assert execution.authority == WriteAuthority.manual(instance_id=jobs.instance_id, liveness_epoch=1)
    for field in ("job_id", "fence", "authority"):
        with pytest.raises(FrozenInstanceError):
            setattr(execution, field, getattr(execution, field))
    assert jobs.leases.get("scheduler") is None
    peer = refresh.RefreshJobStore(database, lease_clock=clock, now_factory=lambda: clock.value)
    assert peer.instance_id != jobs.instance_id


@pytest.mark.parametrize("scheduler_state", ["absent", "foreign_live", "expired", "reacquired"])
def test_manual_lifecycle_renews_only_liveness(database, jobs, clock, actor, scheduler_state):
    if scheduler_state != "absent":
        ttl = 1000 if scheduler_state == "foreign_live" else 1
        assert jobs.leases.acquire("scheduler", "peer", ttl_seconds=ttl)
        if scheduler_state in {"expired", "reacquired"}:
            clock.advance(1)
        if scheduler_state == "reacquired":
            assert jobs.leases.acquire("scheduler", "successor", ttl_seconds=90).version == 2
    scheduler_before = jobs.leases.get("scheduler")
    _, execution = jobs.create(PROVIDERS, actor=actor)
    epoch = execution.fence.owner_epoch
    for operation in ("mark_running", "mark_provider_running", "record_provider_result"):
        clock.advance(1)
        assert _invoke(jobs, operation, execution, clock) is None
        row = _row(database, execution.job_id)
        lease = jobs.leases.get(instance_lease_name(jobs.instance_id))
        assert ensure_utc(row.heartbeat_at) == lease.heartbeat_at == clock.value
        assert lease.version == row.owner_epoch == epoch
        assert lease.expires_at == clock.value + timedelta(seconds=90)
        assert jobs.leases.get("scheduler") == scheduler_before
    assert jobs.mark_provider_running(execution, "eonet") is None
    assert jobs.record_provider_failure(execution, "eonet", "fixture failure") is None
    result = jobs.finish(execution, cooldown_seconds=30)
    assert set(result) == PUBLIC_KEYS and result["status"] == "partial"
    assert result["totals"]["providers_completed"] == 2
    assert result["cooldown_until"] == clock.value + timedelta(seconds=30)
    _assert_outcome(database, execution, actor, "partial")
    clock.advance(30)
    _, next_execution = jobs.create(PROVIDERS)
    assert next_execution.job_id != execution.job_id
    assert next_execution.fence == execution.fence
    assert jobs.leases.get("scheduler") == scheduler_before


def test_default_cooldown_status_and_enforcement_share_the_database_clock(database, clock):
    executor = RecordingExecutor()
    runner = Mock(spec=IngestionService)
    runner.run.side_effect = lambda provider_id: _summary(clock, provider_id)
    service = refresh.RefreshService(
        database, ingestion_factory=lambda: runner, provider_ids=PROVIDERS,
        cooldown_seconds=30, executor=executor, lease_clock=clock,
    )
    service.start()
    executor.run_next()
    assert service.status()["cooldown_retry_after_seconds"] == 30
    with pytest.raises(refresh.RefreshCooldownError) as denied:
        service.start()
    assert denied.value.retry_after_seconds == 30
    clock.advance(30)
    assert service.status()["cooldown_active"] is False
    assert service.start()["status"] == "queued"


@pytest.mark.parametrize("operation", (*OPERATIONS, "create", "status"))
def test_database_clock_failure_is_a_storage_error_without_mutation(
    database, clock, actor, monkeypatch, operation,
):
    jobs = refresh.RefreshJobStore(database, lease_clock=clock)
    execution = None
    if operation not in {"create", "status"}:
        execution = _prepare(jobs, database, clock, operation, actor=actor)
    service = refresh.RefreshService(
        database, ingestion_factory=Mock(), provider_ids=PROVIDERS,
        executor=RecordingExecutor(), lease_clock=clock,
    )
    before = _state(database)
    monkeypatch.setattr(clock, "now", Mock(side_effect=SQLAlchemyError("fixture clock unavailable")))
    with pytest.raises(refresh.RefreshStorageUnavailableError):
        if operation == "create":
            jobs.create(PROVIDERS, actor=actor)
        elif operation == "status":
            service.status()
        else:
            _invoke(jobs, operation, execution, clock)
    assert _state(database) == before


def test_clock_failure_stops_the_default_worker_before_factory_execution(database, clock, monkeypatch):
    executor = RecordingExecutor()
    factory = Mock()
    service = refresh.RefreshService(
        database, ingestion_factory=factory, provider_ids=PROVIDERS,
        executor=executor, lease_clock=clock,
    )
    service.start()
    before = _state(database)
    monkeypatch.setattr(clock, "now", Mock(side_effect=SQLAlchemyError("fixture clock unavailable")))
    executor.run_next()
    factory.assert_not_called()
    assert _state(database) == before


def test_start_submits_only_the_original_execution_and_provider_tuple(database, clock, actor, monkeypatch):
    service, executor, factory, runner = _service(database, clock)
    created = []
    create = service._store.create

    def capture(*args, **kwargs):
        result = create(*args, **kwargs)
        created.append(result)
        return result

    monkeypatch.setattr(service._store, "create", capture)
    public = service.start(actor=actor)
    assert public is created[0][0] and set(public) == PUBLIC_KEYS
    fn, args, kwargs = executor.calls[0]
    assert fn == service._execute
    assert args == (created[0][1], PROVIDERS) and kwargs == {}
    assert args[0] is created[0][1]
    factory.assert_not_called()
    runner.run.assert_not_called()
    executor.run_next()
    assert service.get(public["id"])["status"] == "succeeded"
    _assert_outcome(database, created[0][1], actor, "succeeded")


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scheduled", [False, True], ids=["manual", "scheduled"])
@pytest.mark.parametrize("terminal", ["recovered", "succeeded", "partial", "failed", "interrupted"])
def test_every_lifecycle_write_rejects_recovered_and_terminal_rows(
    database, jobs, clock, actor, operation, scheduled, terminal,
):
    execution = _prepare(
        jobs, database, clock, operation, actor=None if scheduled else actor, scheduled=scheduled,
    )
    if terminal == "recovered":
        clock.advance(181)
        assert RefreshJobRecovery(database, clock=clock).recover_job(execution.job_id) is RecoveryOutcome.RECOVERED
    else:
        with database.transaction() as session:
            session.execute(update(RefreshJobModel).where(
                RefreshJobModel.id == execution.job_id,
            ).values(status=terminal, active_key=None, finished_at=clock.value))
        clock.advance(1)
    observed = _row(database, execution.job_id).updated_at
    before = _state(database)
    with pytest.raises(refresh.RefreshFenceLostError) as denied:
        _invoke(jobs, operation, execution, clock)
    assert ensure_utc(denied.value.observed_updated_at) == ensure_utc(observed)
    assert _state(database) == before
    if terminal == "recovered" and not scheduled:
        _assert_outcome(database, execution, actor, "interrupted")


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("scheduled", [False, True], ids=["manual", "scheduled"])
@pytest.mark.parametrize("denial", [
    "wrong_owner", "wrong_kind", "stale_epoch", "missing_active_key",
    "missing_lease", "expired_lease", "reacquired_lease", "wrong_authority",
])
def test_lifecycle_fence_denials_leave_all_job_audit_and_lease_columns_unchanged(
    database, jobs, clock, operation, scheduled, denial,
):
    execution = _prepare(jobs, database, clock, operation, scheduled=scheduled)
    name = instance_lease_name(jobs.instance_id)
    changes = {
        "wrong_owner": {"owner_id": "different-owner"},
        "wrong_kind": {"owner_kind": "manual" if scheduled else "scheduled"},
        "stale_epoch": {"owner_epoch": execution.fence.owner_epoch + 1},
        "missing_active_key": {"active_key": None},
    }
    if denial in changes:
        with database.transaction() as session:
            session.execute(update(RefreshJobModel).where(
                RefreshJobModel.id == execution.job_id,
            ).values(**changes[denial]))
    elif denial == "missing_lease":
        with database.transaction() as session:
            session.execute(delete(SchedulerLeaseModel).where(SchedulerLeaseModel.name == name))
    elif denial == "expired_lease":
        clock.advance(90)
    elif denial == "reacquired_lease":
        assert jobs.leases.release(name, jobs.instance_id, version=execution.fence.owner_epoch)
        assert jobs.leases.acquire(name, jobs.instance_id, ttl_seconds=90).version == execution.fence.owner_epoch + 1
    else:
        execution = replace(execution, authority=replace(
            execution.authority, liveness_epoch=execution.authority.liveness_epoch + 1,
        ))
    clock.advance(1)
    before = _state(database)
    observed = _row(database, execution.job_id).updated_at
    with pytest.raises(refresh.RefreshFenceLostError) as denied:
        _invoke(jobs, operation, execution, clock)
    assert ensure_utc(denied.value.observed_updated_at) == ensure_utc(observed)
    assert _state(database) == before


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("denial", ["row_epoch", "released", "reacquired"])
def test_scheduled_lifecycle_requires_the_original_scheduler_term(
    database, jobs, clock, operation, denial,
):
    execution = _prepare(jobs, database, clock, operation, scheduled=True)
    if denial == "row_epoch":
        with database.transaction() as session:
            session.execute(update(RefreshJobModel).where(
                RefreshJobModel.id == execution.job_id,
            ).values(scheduler_epoch=execution.fence.scheduler_epoch + 1))
    else:
        assert jobs.leases.release("scheduler", jobs.instance_id, version=execution.fence.scheduler_epoch)
        if denial == "reacquired":
            assert jobs.leases.acquire("scheduler", jobs.instance_id, ttl_seconds=90).version == 2
    clock.advance(1)
    before = _state(database)
    with pytest.raises(refresh.RefreshFenceLostError) as denied:
        _invoke(jobs, operation, execution, clock)
    if denial != "row_epoch":
        assert denied.value.guard_failure == "not_leader"
    assert _state(database) == before


@pytest.mark.parametrize("operation", OPERATIONS)
def test_missing_job_never_adopts_an_existing_row(database, jobs, clock, operation):
    execution = _prepare(jobs, database, clock, operation)
    missing = replace(execution, job_id="missing-job")
    before = _state(database)
    with pytest.raises(refresh.RefreshFenceLostError) as denied:
        _invoke(jobs, operation, missing, clock)
    assert denied.value.observed_updated_at is None
    assert _state(database) == before


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("invalid", ["job_id", "none"])
def test_lifecycle_requires_an_explicit_execution_not_a_row_identifier(
    database, jobs, clock, operation, invalid,
):
    execution = _prepare(jobs, database, clock, operation)
    method = getattr(jobs, "fail_unstarted" if operation == "fail_running" else operation)
    assert signature(method).parameters["execution"].default is Parameter.empty
    before = _state(database)
    argument = execution.job_id if invalid == "job_id" else None
    with pytest.raises((TypeError, AttributeError, refresh.RefreshFenceLostError)):
        _invoke(jobs, operation, argument, clock)
    assert _state(database) == before


@pytest.mark.parametrize("operation", OPERATIONS)
@pytest.mark.parametrize("stale", [False, True], ids=["success", "cas-race"])
def test_detached_snapshot_is_closed_before_fenced_helper_and_cas_is_not_replaced(
    database, jobs, clock, actor, monkeypatch, operation, stale,
):
    execution = _prepare(jobs, database, clock, operation, actor=actor)
    before_row = _row(database, execution.job_id)
    clock.advance(1)
    original_session = database.session
    original_update = job_fencing.fenced_job_update
    open_sessions = []
    loaded = []
    calls = []
    intervening_state = []

    @contextmanager
    def tracked_session():
        with original_session() as session:
            open_sessions.append(session)
            try:
                yield session
            finally:
                open_sessions.remove(session)

    def on_load(session, row):
        if isinstance(row, RefreshJobModel):
            loaded.append(row)

    def fenced(*args, **kwargs):
        assert not open_sessions
        assert loaded and all(sa_inspect(row).detached for row in loaded)
        bound = signature(original_update).bind(*args, **kwargs).arguments
        assert bound["database"] is database and bound["store"] is jobs.leases
        assert bound["authority"] is execution.authority and bound["fence"] is execution.fence
        assert bound["job_id"] == execution.job_id
        assert ensure_utc(bound["observed_updated_at"]) == ensure_utc(before_row.updated_at)
        expected = (
            {"queued", "running"} if operation == "finish"
            else {"queued"} if operation in {"mark_running", "fail_unstarted"} else {"running"}
        )
        assert set(bound["expected_statuses"]) == expected
        calls.append(bound)
        if stale:
            with database.transaction() as session:
                providers = deepcopy(before_row.providers)
                providers[0]["received"] = 99
                session.execute(update(RefreshJobModel).where(
                    RefreshJobModel.id == execution.job_id,
                ).values(
                    updated_at=ensure_utc(before_row.updated_at) + timedelta(microseconds=10),
                    providers=providers, totals=refresh.totals_for(providers),
                ))
            intervening_state.append(_state(database))
        return original_update(*args, **kwargs)

    monkeypatch.setattr(database, "session", tracked_session)
    monkeypatch.setattr(job_fencing, "fenced_job_update", fenced)
    event.listen(database.session_factory, "loaded_as_persistent", on_load)
    try:
        if stale:
            with pytest.raises(refresh.RefreshFenceLostError) as denied:
                _invoke(jobs, operation, execution, clock)
            assert ensure_utc(denied.value.observed_updated_at) == ensure_utc(before_row.updated_at)
            assert _state(database) == intervening_state[0]
        else:
            result = _invoke(jobs, operation, execution, clock)
            if operation in {"finish", "fail_unstarted", "fail_running"}:
                assert set(result) == PUBLIC_KEYS
                assert result["status"] == ("succeeded" if operation == "finish" else "failed")
                _assert_outcome(database, execution, actor, result["status"])
            else:
                assert result is None
            assert ensure_utc(_row(database, execution.job_id).heartbeat_at) == clock.value
    finally:
        event.remove(database.session_factory, "loaded_as_persistent", on_load)
    assert len(calls) == 1


@pytest.mark.parametrize("provider_status", ["running", "succeeded", "partial", "failed"])
def test_running_initialization_failure_is_forbidden_after_any_provider_started(
    database, jobs, clock, actor, provider_status,
):
    execution = _prepare(jobs, database, clock, "fail_running", actor=actor)
    assert jobs.mark_provider_running(execution, "usgs") is None
    if provider_status == "failed":
        jobs.record_provider_failure(execution, "usgs", "fixture failure")
    elif provider_status != "running":
        jobs.record_provider_result(execution, replace(_summary(clock), status=provider_status))
    before = _state(database)
    with pytest.raises(refresh.RefreshFenceLostError):
        jobs.fail_unstarted(execution, "not an initialization failure", expected_status="running")
    assert _state(database) == before


def test_default_fail_unstarted_does_not_adopt_a_running_job(database, jobs, clock):
    execution = _prepare(jobs, database, clock, "fail_running")
    before = _state(database)
    with pytest.raises(refresh.RefreshFenceLostError):
        jobs.fail_unstarted(execution, "queued submission failure")
    assert _state(database) == before


@pytest.mark.parametrize("phase", ["submission", "factory"])
@pytest.mark.parametrize("lost", [False, True], ids=["owned", "recovered"])
def test_initialization_failures_use_original_ticket_and_actor_without_unfenced_fallback(
    database, clock, actor, monkeypatch, phase, lost,
):
    service, executor, factory, runner = _service(database, clock)
    jobs = service._store
    fail = Mock(wraps=jobs.fail_unstarted)
    finish = Mock(wraps=jobs.finish)
    abandon = Mock(wraps=job_fencing.abandon_after_leadership_loss)
    monkeypatch.setattr(jobs, "fail_unstarted", fail)
    monkeypatch.setattr(jobs, "finish", finish)
    monkeypatch.setattr(job_fencing, "abandon_after_leadership_loss", abandon)
    tickets = []

    def break_initialization():
        row = jobs.latest()
        assert row["status"] == ("queued" if phase == "submission" else "running")
        assert all(provider["status"] == "pending" for provider in row["providers"])
        if lost:
            clock.advance(181)
            assert RefreshJobRecovery(database, clock=clock).recover_job(row["id"]) is RecoveryOutcome.RECOVERED
        raise RuntimeError("fixture initialization failure")

    if phase == "submission":
        def submit(fn, /, *args, **kwargs):
            tickets.append(args[0])
            break_initialization()

        monkeypatch.setattr(executor, "submit", submit)
        with pytest.raises(refresh.RefreshStorageUnavailableError):
            service.start(actor=actor)
    else:
        factory.side_effect = break_initialization
        service.start(actor=actor)
        tickets.append(executor.calls[0][1][0])
        executor.run_next()

    execution = tickets[0]
    assert fail.call_count == 1 and fail.call_args.args[0] is execution
    assert fail.call_args.kwargs.get("expected_status", "queued") == (
        "queued" if phase == "submission" else "running"
    )
    result = jobs.get(execution.job_id)
    assert result["status"] == ("interrupted" if lost else "failed")
    assert all(provider["status"] == "failed" for provider in result["providers"])
    assert result["totals"]["providers_failed"] == len(PROVIDERS)
    assert result["cooldown_until"] is None
    assert jobs.active() is None
    _assert_outcome(database, execution, actor, result["status"])
    finish.assert_not_called()
    abandon.assert_not_called()
    runner.run.assert_not_called()
    assert executor.pending == 0
    assert factory.call_count == (0 if phase == "submission" else 1)


@pytest.mark.parametrize("boundary", [
    "mark_running", "mark_provider_running", "record_provider_result",
    "record_provider_failure", "finish",
])
@pytest.mark.parametrize("loss", ["manual_expired", "manual_recovered", "scheduled_leadership"])
def test_worker_stops_at_fence_loss_and_only_lost_leaders_abandon_once(
    database, clock, actor, monkeypatch, boundary, loss,
):
    service, executor, factory, runner = _service(database, clock)
    jobs = service._store
    scheduled = loss == "scheduled_leadership"
    _, execution = _create(jobs, database, actor=None if scheduled else actor, scheduled=scheduled)
    executor.submit(service._execute, execution, PROVIDERS)
    if boundary == "record_provider_failure":
        runner.run.side_effect = RuntimeError("fixture provider exception")
    trace = []
    observed = []
    successor = []
    abandon = Mock(wraps=job_fencing.abandon_after_leadership_loss)
    monkeypatch.setattr(job_fencing, "abandon_after_leadership_loss", abandon)

    def wrap(name, original):
        def call(ticket, *args, **kwargs):
            assert ticket is execution
            trace.append(name)
            if name == boundary:
                if scheduled:
                    assert jobs.leases.release("scheduler", jobs.instance_id, version=execution.fence.scheduler_epoch)
                    successor.append(jobs.leases.acquire("scheduler", "successor", ttl_seconds=90))
                    assert successor[0] is not None
                else:
                    clock.advance(181 if loss == "manual_recovered" else 90)
                    if loss == "manual_recovered":
                        assert RefreshJobRecovery(database, clock=clock).recover_job(execution.job_id) is RecoveryOutcome.RECOVERED
                observed.append(_row(database, execution.job_id).updated_at)
            return original(ticket, *args, **kwargs)
        return call

    for name in METHODS:
        monkeypatch.setattr(jobs, name, wrap(name, getattr(jobs, name)))
    executor.run_next()

    progress = ["mark_running", "mark_provider_running"]
    if boundary == "mark_running":
        expected = progress[:1]
        provider_calls = []
    elif boundary == "mark_provider_running":
        expected = progress
        provider_calls = []
    elif boundary in {"record_provider_result", "record_provider_failure"}:
        expected = progress + [boundary]
        provider_calls = ["usgs"]
    else:
        expected = progress + ["record_provider_result", "mark_provider_running", "record_provider_result", "finish"]
        provider_calls = list(PROVIDERS)
    assert trace == expected
    assert [call.args[0] for call in runner.run.call_args_list] == provider_calls
    assert factory.call_count == (0 if boundary == "mark_running" else 1)
    assert len(observed) == 1 and executor.pending == 0
    row = _row(database, execution.job_id)
    if scheduled:
        assert abandon.call_count == 1
        bound = signature(job_fencing.abandon_after_leadership_loss._mock_wraps).bind(
            *abandon.call_args.args, **abandon.call_args.kwargs,
        ).arguments
        assert bound["database"] is database and bound["store"] is jobs.leases
        assert bound["fence"] is execution.fence and bound["job_id"] == execution.job_id
        assert ensure_utc(bound["observed_updated_at"]) == ensure_utc(observed[0])
        assert row.status == "interrupted" and row.active_key is None
        assert row.error_detail == job_fencing.ABANDON_ERROR_DETAIL
        assert jobs.leases.get("scheduler") == successor[0]
        assert _audits(database, execution.job_id) == []
    else:
        abandon.assert_not_called()
        if loss == "manual_recovered":
            assert row.status == "interrupted" and row.active_key is None
            _assert_outcome(database, execution, actor, "interrupted")
        else:
            assert row.status == ("queued" if boundary == "mark_running" else "running")
            assert row.active_key == refresh.ACTIVE_KEY and row.finished_at is None
            assert _audits(database, execution.job_id) == []


@pytest.mark.parametrize("boundary", [
    "mark_running", "mark_provider_running", "record_provider_result",
    "record_provider_failure", "finish",
])
def test_storage_write_failure_stops_worker_without_failure_or_abandon_fallback(
    database, clock, monkeypatch, boundary,
):
    service, executor, factory, runner = _service(database, clock)
    if boundary == "record_provider_failure":
        runner.run.side_effect = RuntimeError("fixture provider failure")
    trace = []

    def wrap(name, original):
        def call(*args, **kwargs):
            trace.append(name)
            if name == boundary:
                raise refresh.RefreshStorageUnavailableError("fixture unavailable")
            return original(*args, **kwargs)
        return call

    for name in METHODS:
        monkeypatch.setattr(service._store, name, wrap(name, getattr(service._store, name)))
    abandon = Mock(wraps=job_fencing.abandon_after_leadership_loss)
    monkeypatch.setattr(job_fencing, "abandon_after_leadership_loss", abandon)
    public = service.start()
    executor.run_next()
    assert trace[-1] == boundary and trace.count(boundary) == 1
    assert "fail_unstarted" not in trace
    if boundary != "finish":
        assert "finish" not in trace
    expected_calls = (
        [] if boundary in {"mark_running", "mark_provider_running"}
        else list(PROVIDERS) if boundary == "finish" else ["usgs"]
    )
    assert [call.args[0] for call in runner.run.call_args_list] == expected_calls
    assert factory.call_count == (0 if boundary == "mark_running" else 1)
    assert service.get(public["id"])["status"] == ("queued" if boundary == "mark_running" else "running")
    assert _audits(database, public["id"]) == []
    abandon.assert_not_called()


def test_owned_provider_exception_remains_isolated_with_one_final_actor_audit(database, clock, actor):
    service, executor, _, runner = _service(database, clock)
    runner.run.side_effect = [RuntimeError("fixture provider failure"), _summary(clock, "eonet")]
    public = service.start(actor=actor)
    execution = executor.calls[0][1][0]
    executor.run_next()
    assert [call.args[0] for call in runner.run.call_args_list] == list(PROVIDERS)
    result = service.get(public["id"])
    assert result["status"] == "partial"
    assert [item["status"] for item in result["providers"]] == ["failed", "succeeded"]
    _assert_outcome(database, execution, actor, "partial")


def test_scheduled_abandon_uses_the_denied_snapshot_without_reloading_or_retrying(
    database, clock, monkeypatch,
):
    service, executor, factory, runner = _service(database, clock)
    jobs = service._store
    _, execution = _create(jobs, database, scheduled=True)
    observed = _row(database, execution.job_id).updated_at
    assert jobs.leases.release("scheduler", jobs.instance_id, version=execution.fence.scheduler_epoch)
    assert jobs.leases.acquire("scheduler", "successor", ttl_seconds=90)
    original_update = job_fencing.fenced_job_update
    original_abandon = job_fencing.abandon_after_leadership_loss
    abandon = Mock(wraps=original_abandon)
    intervening_state = []

    def deny_then_change_snapshot(*args, **kwargs):
        result = original_update(*args, **kwargs)
        assert result.guard_failure == "not_leader"
        with database.transaction() as session:
            session.execute(update(RefreshJobModel).where(
                RefreshJobModel.id == execution.job_id,
            ).values(updated_at=ensure_utc(observed) + timedelta(microseconds=10)))
        intervening_state.append(_state(database))
        return result

    monkeypatch.setattr(job_fencing, "fenced_job_update", deny_then_change_snapshot)
    monkeypatch.setattr(job_fencing, "abandon_after_leadership_loss", abandon)
    executor.submit(service._execute, execution, PROVIDERS)
    executor.run_next()
    assert len(intervening_state) == 1 and abandon.call_count == 1
    bound = signature(original_abandon).bind(*abandon.call_args.args, **abandon.call_args.kwargs).arguments
    assert bound["fence"] is execution.fence and bound["job_id"] == execution.job_id
    assert ensure_utc(bound["observed_updated_at"]) == ensure_utc(observed)
    assert _state(database) == intervening_state[0]
    factory.assert_not_called()
    runner.run.assert_not_called()


@pytest.mark.parametrize("live", [True, False], ids=["live-peer", "expired-peer"])
def test_app_lifespan_initializes_own_liveness_before_evidence_recovery_without_provider_calls(
    tmp_path: Path, clock, monkeypatch, live,
):
    settings = replace(
        settings_for(tmp_path / "lifecycle-startup.db"), seed_demo_data=False,
        storage_enabled=False, weather_provider="disabled", satellite_provider="disabled",
    )
    app = create_app(settings)
    database = app.state.database
    original = app.state.refresh_service
    original.close()
    Base.metadata.create_all(database.engine)
    owner, owner_executor, owner_factory, owner_runner = _service(database, clock, ttl=1000 if live else 90)
    injected, executor, factory, runner = _service(database, clock)
    app.state.refresh_service = injected
    try:
        public = owner.start()
        before_row = _row(database, public["id"])
        owner_name = instance_lease_name(owner._store.instance_id)
        owner_lease = owner._store.leases.get(owner_name)
        clock.advance(181)
        order = []
        initialize_liveness = injected._store.initialize_liveness
        recover = injected.recover_interrupted

        def initialize():
            order.append("liveness")
            return initialize_liveness()

        def recover_after_liveness():
            order.append("recovery")
            own = injected._store.leases.get(instance_lease_name(injected._store.instance_id))
            assert own is not None and own.is_live(clock.value)
            return recover()

        monkeypatch.setattr(injected._store, "initialize_liveness", initialize)
        monkeypatch.setattr(injected, "recover_interrupted", recover_after_liveness)
        with TestClient(app):
            assert order == ["liveness", "recovery"]
            row = _row(database, public["id"])
            assert row.status == ("queued" if live else "interrupted")
            if live:
                assert row.updated_at == before_row.updated_at
                assert row.providers == before_row.providers
                assert row.active_key == refresh.ACTIVE_KEY
            else:
                assert row.active_key is None
            assert owner._store.leases.get(owner_name) == owner_lease
            assert injected._store.leases.get("scheduler") is None
            assert owner_executor.pending == 1 and executor.pending == 0
            for unused in (owner_factory, factory, owner_runner.run, runner.run):
                unused.assert_not_called()
    finally:
        owner.close()
        injected.close()
        app.state.ingestion_http_client.close()
        database.engine.dispose()


def test_recovery_on_the_original_service_does_not_reacquire_its_expired_epoch(database, clock, actor):
    service, executor, factory, runner = _service(database, clock)
    service.start(actor=actor)
    execution = executor.calls[0][1][0]
    name = instance_lease_name(service._store.instance_id)
    lease = service._store.leases.get(name)
    clock.advance(181)
    assert service.recover_interrupted() == 1
    assert service._store.leases.get(name) == lease
    assert service.recover_interrupted() == 0
    executor.run_next()
    factory.assert_not_called()
    runner.run.assert_not_called()
    _assert_outcome(database, execution, actor, "interrupted")


def test_reacquisition_authorizes_future_jobs_but_never_the_captured_old_ticket(database, clock, actor):
    service, executor, factory, runner = _service(database, clock)
    service.start(actor=actor)
    old = executor.calls[0][1][0]
    clock.advance(181)
    service._store.initialize_liveness()
    lease = service._store.leases.get(instance_lease_name(service._store.instance_id))
    assert lease.version == old.fence.owner_epoch + 1
    before = _state(database)
    executor.run_next()
    assert _state(database) == before
    factory.assert_not_called()
    runner.run.assert_not_called()
    assert service.recover_interrupted() == 1
    _assert_outcome(database, old, actor, "interrupted")
    service.start(actor=actor)
    new = executor.calls[0][1][0]
    assert new.fence.owner_epoch == lease.version and new.job_id != old.job_id
    executor.run_next()
    _assert_outcome(database, new, actor, "succeeded")
    assert service.get(old.job_id)["status"] == "interrupted"


def test_factory_failure_and_provider_start_race_use_one_observed_snapshot(
    database, jobs, clock, actor, monkeypatch,
):
    execution = _prepare(jobs, database, clock, "fail_running", actor=actor)
    barrier = threading.Barrier(2)
    original = job_fencing.fenced_job_update

    def fenced(*args, **kwargs):
        barrier.wait(timeout=10)
        return original(*args, **kwargs)

    monkeypatch.setattr(job_fencing, "fenced_job_update", fenced)

    def write(operation):
        try:
            _invoke(jobs, operation, execution, clock)
            return "applied"
        except refresh.RefreshFenceLostError:
            return "lost"

    with ThreadPoolExecutor(max_workers=2) as pool:
        started = pool.submit(write, "mark_provider_running")
        failed = pool.submit(write, "fail_running")
        outcomes = started.result(timeout=15), failed.result(timeout=15)
    assert sorted(outcomes) == ["applied", "lost"]
    row = _row(database, execution.job_id)
    if outcomes[0] == "applied":
        assert row.status == "running" and row.providers[0]["status"] == "running"
        assert row.active_key == refresh.ACTIVE_KEY
        assert _audits(database, execution.job_id) == []
    else:
        assert row.status == "failed" and row.active_key is None
        assert all(provider["status"] == "failed" for provider in row.providers)
        _assert_outcome(database, execution, actor, "failed")


@pytest.mark.parametrize("live", [True, False], ids=["live-authority", "expired-authority"])
def test_store_finish_and_recovery_race_have_one_terminal_transition_and_actor_audit(
    database, jobs, clock, actor, monkeypatch, live,
):
    execution = _prepare(jobs, database, clock, "finish", actor=actor)
    name = instance_lease_name(jobs.instance_id)
    if live:
        assert jobs.leases.renew(name, jobs.instance_id, version=execution.fence.owner_epoch, ttl_seconds=1000)
    clock.advance(181)
    lease_before = jobs.leases.get(name)
    recovery = RefreshJobRecovery(database, clock=clock)
    candidate = recovery.inspect(execution.job_id)
    assert candidate is not None and candidate.recoverable is not live
    barrier = threading.Barrier(2)
    original_update = job_fencing.fenced_job_update
    snapshots = []

    def fenced(*args, **kwargs):
        snapshots.append(kwargs["observed_updated_at"])
        assert ensure_utc(snapshots[-1]) == ensure_utc(candidate.observed_updated_at)
        barrier.wait(timeout=10)
        return original_update(*args, **kwargs)

    monkeypatch.setattr(job_fencing, "fenced_job_update", fenced)

    def finish():
        try:
            return jobs.finish(execution, cooldown_seconds=30)
        except refresh.RefreshFenceLostError as exc:
            return exc

    def claim():
        barrier.wait(timeout=10)
        return recovery.recover_candidate(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        finished = executor.submit(finish)
        claimed = executor.submit(claim)
        result, outcome = finished.result(timeout=15), claimed.result(timeout=15)
    assert len(snapshots) == 1
    expected = "succeeded" if live else "interrupted"
    if live:
        assert result["status"] == "succeeded"
        assert outcome is RecoveryOutcome.NOT_CLAIMED
    else:
        assert isinstance(result, refresh.RefreshFenceLostError)
        assert outcome is RecoveryOutcome.RECOVERED
        assert jobs.leases.get(name) == lease_before
    row = _row(database, execution.job_id)
    assert row.status == expected and row.active_key is None
    assert ensure_utc(row.finished_at) == clock.value
    _assert_outcome(database, execution, actor, expected)
    assert recovery.recover_job(execution.job_id) is RecoveryOutcome.NOT_ACTIVE
    assert len(_audits(database, execution.job_id)) == 1


@pytest.mark.parametrize("failure", ["audit_insert", "commit"])
@pytest.mark.parametrize("operation", ["create", "create_existing_lease", "finish", "fail_unstarted", "fail_running"])
def test_audit_insert_or_commit_failure_rolls_back_job_and_liveness_then_allows_retry(
    database, jobs, clock, actor, operation, failure,
):
    creating = operation.startswith("create")
    execution = None
    if operation == "create_existing_lease":
        jobs.initialize_liveness()
    elif not creating:
        execution = _prepare(jobs, database, clock, operation, actor=actor)
    clock.advance(1)
    before = _state(database)
    action = refresh.AUDIT_REQUESTED_ACTION if creating else refresh.AUDIT_COMPLETED_ACTION
    failures = []

    def fail_insert(mapper, connection, target):
        if target.action == action:
            failures.append(target.entity_id)
            raise SQLAlchemyError("injected audit insert failure")

    def fail_commit(session):
        session.flush()
        audits = session.scalars(select(AuditEventModel).where(AuditEventModel.action == action)).all()
        if audits:
            failures.append(audits[-1].entity_id)
            assert session.get(RefreshJobModel, failures[-1]) is not None
            lease = session.get(SchedulerLeaseModel, instance_lease_name(jobs.instance_id))
            assert lease is not None and ensure_utc(lease.heartbeat_at) == clock.value
            raise SQLAlchemyError("injected commit failure after audit flush")

    target, event_name, listener = (
        (AuditEventModel, "before_insert", fail_insert) if failure == "audit_insert"
        else (database.session_factory, "before_commit", fail_commit)
    )
    event.listen(target, event_name, listener)
    try:
        with pytest.raises(refresh.RefreshStorageUnavailableError):
            if creating:
                jobs.create(PROVIDERS, actor=actor)
            else:
                _invoke(jobs, operation, execution, clock)
    finally:
        event.remove(target, event_name, listener)
    assert len(failures) == 1
    assert _state(database) == before
    if creating:
        public, execution = jobs.create(PROVIDERS, actor=actor)
        assert public["status"] == "queued"
        lease = jobs.leases.get(instance_lease_name(jobs.instance_id))
        assert execution.fence.owner_epoch == lease.version
    else:
        result = _invoke(jobs, operation, execution, clock)
        _assert_outcome(database, execution, actor, result["status"])


def test_recovery_during_real_fixture_provider_run_allows_late_events_and_health_not_job_progress(
    database, clock, actor, monkeypatch,
):
    ingestion = build_service(database, usgs=usgs_collection([usgs_feature()]))
    service, executor, factory, runner = _service(database, clock)
    factory.return_value = ingestion
    run = ingestion.run
    progress = []
    completed_state = []
    finish = Mock(wraps=service._store.finish)
    failure = Mock(wraps=service._store.record_provider_failure)
    monkeypatch.setattr(service._store, "finish", finish)
    monkeypatch.setattr(service._store, "record_provider_failure", failure)
    public = service.start(actor=actor)
    execution = executor.calls[0][1][0]

    def late_run(provider_id):
        progress.append(provider_id)
        assert provider_id == "usgs"
        assert service.get(public["id"])["providers"][0]["status"] == "running"
        clock.advance(181)
        assert RefreshJobRecovery(database, clock=clock).recover_job(public["id"]) is RecoveryOutcome.RECOVERED
        completed_state.append(_state(database))
        summary = run(provider_id)
        assert summary.status == "succeeded" and summary.inserted == 1
        return summary

    monkeypatch.setattr(ingestion, "run", late_run)
    executor.run_next()
    assert progress == ["usgs"]
    assert _state(database) == completed_state[0]
    duplicate = run("usgs")
    assert duplicate.status == "succeeded" and duplicate.duplicates == 1
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(DisasterEventModel)) == 1
        assert session.scalar(select(func.count()).select_from(EventSourceRecordModel)) == 1
        health = session.get(DataSourceModel, "usgs")
        assert health is not None
        assert health.last_accepted_records == health.last_duplicate_records == 1
        assert health.last_successful_ingestion_at is not None
        assert session.get(DataSourceModel, "eonet") is None
    assert _state(database) == completed_state[0]
    assert service.get(public["id"])["status"] == "interrupted"
    _assert_outcome(database, execution, actor, "interrupted")
    finish.assert_not_called()
    failure.assert_not_called()
    runner.run.assert_not_called()
