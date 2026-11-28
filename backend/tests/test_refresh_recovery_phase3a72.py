"""Offline recovery and owner-fencing tests on disposable file-backed SQLite."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import threading
from unittest.mock import MagicMock

import pytest
from sqlalchemy import event, func, select, update
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from app.core.database import Database, TransactionCommitError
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
from app.ingestion.job_fencing import (
    AbandonOutcome,
    JobWriteStatus,
    abandon_after_leadership_loss,
    fenced_job_update,
)
from app.ingestion.leasing import JobFence, LeaseStore, WriteAuthority, instance_lease_name
from app.ingestion.recovery import (
    JobShape,
    RECOVERY_ERROR_DETAIL,
    RecoveryOutcome,
    RecoveryPolicy,
    RefreshJobRecovery,
    classify_shape,
)
from app.ingestion.refresh import (
    AUDIT_COMPLETED_ACTION,
    AUDIT_ENTITY_TYPE,
    AUDIT_REQUESTED_ACTION,
    totals_for,
)
from tests.ingestion_reliability_support import build_service
from tests.phase1b_support import usgs_collection, usgs_feature


NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)
OLD = NOW - timedelta(seconds=400)
OWNER = "instance-a"


class FixedClock:
    def __init__(self, value: datetime = NOW) -> None:
        self.value = value

    def now(self, session) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value += timedelta(seconds=seconds)


@pytest.fixture
def database(tmp_path: Path):
    db = Database("sqlite:///" + (tmp_path / "recovery.db").as_posix())
    Base.metadata.create_all(db.engine)
    try:
        yield db
    finally:
        db.engine.dispose()


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def store(database: Database, clock: FixedClock) -> LeaseStore:
    return LeaseStore(database, clock=clock)


@pytest.fixture
def recovery(database: Database, clock: FixedClock) -> RefreshJobRecovery:
    return RefreshJobRecovery(database, clock=clock)


def _job(database: Database, **overrides) -> str:
    providers = [
        {"provider_id": "gdacs", "status": "succeeded", "accepted": 2, "finished_at": "saved"},
        {"provider_id": "eonet", "status": "running", "accepted": 0},
        {"provider_id": "usgs", "status": "pending", "accepted": 0},
    ]
    values = dict(
        id="job-a",
        trigger="scheduled",
        owner_kind="scheduled",
        owner_id=OWNER,
        owner_epoch=1,
        scheduler_epoch=1,
        status="running",
        active_key="global",
        requested_at=OLD,
        started_at=OLD,
        heartbeat_at=OLD,
        created_at=OLD,
        updated_at=OLD,
        requested_providers=["gdacs", "eonet", "usgs"],
        providers=providers,
        totals=totals_for(providers),
    )
    values.update(overrides)
    with database.transaction() as session:
        session.add(RefreshJobModel(**values))
    return values["id"]


def _manual(database: Database, **overrides) -> str:
    return _job(database, trigger="manual", owner_kind="manual", scheduler_epoch=None, **overrides)


def _legacy(database: Database, **overrides) -> str:
    return _job(
        database, trigger="manual", owner_kind=None, owner_id=None,
        owner_epoch=None, scheduler_epoch=None, **overrides,
    )


def _row(database: Database, job_id: str = "job-a") -> RefreshJobModel:
    with database.session() as session:
        row = session.get(RefreshJobModel, job_id)
        assert row is not None
        session.expunge(row)
        return row


def _requested_audit(database: Database, job_id: str) -> None:
    with database.transaction() as session:
        session.add(OrganizationModel(id="org-a", name="Recovery test"))
        session.flush()
        session.add(UserModel(
            id="user-a", organization_id="org-a", email="recovery@example.test",
            password_hash="not-a-credential", role="operator",
        ))
        session.flush()
        session.add(AuditEventModel(
            organization_id="org-a", actor_user_id="user-a",
            action=AUDIT_REQUESTED_ACTION, entity_type=AUDIT_ENTITY_TYPE,
            entity_id=job_id, reason="Manual ingestion refresh requested", created_at=OLD,
        ))


def _audits(database: Database, job_id: str):
    with database.session() as session:
        return session.scalars(select(AuditEventModel).where(
            AuditEventModel.entity_id == job_id,
            AuditEventModel.action == AUDIT_COMPLETED_ACTION,
        )).all()


def _live(store: LeaseStore, *, leader: bool = True, liveness: bool = True, ttl: int = 90):
    if leader:
        assert store.acquire("scheduler", OWNER, ttl_seconds=ttl) is not None
    if liveness:
        assert store.acquire(instance_lease_name(OWNER), OWNER, ttl_seconds=ttl) is not None


def _write(database, store, job_id, *, manual=False, fence=None, authority=None, **kwargs):
    if manual:
        fence = fence or JobFence.manual(owner_id=OWNER, owner_epoch=1)
        authority = authority or WriteAuthority.manual(instance_id=OWNER, liveness_epoch=1)
    else:
        fence = fence or JobFence.scheduled(owner_id=OWNER, owner_epoch=1, scheduler_epoch=1)
        authority = authority or WriteAuthority.scheduled(
            instance_id=OWNER, liveness_epoch=1, scheduler_epoch=1,
        )
    return fenced_job_update(
        database, store, authority, fence, job_id,
        expected_statuses=("queued", "running"),
        values=kwargs.pop("values", {"status": "succeeded", "active_key": None}),
        liveness_ttl_seconds=120, scheduler_ttl_seconds=120,
        observed_updated_at=kwargs.pop("observed_updated_at", OLD),
        **kwargs,
    )


def _abandon(database, store, job_id, observed=OLD, *, owner_epoch=1, scheduler_epoch=1, **kwargs):
    return abandon_after_leadership_loss(
        database, store,
        JobFence.scheduled(owner_id=OWNER, owner_epoch=owner_epoch, scheduler_epoch=scheduler_epoch),
        job_id, observed_updated_at=observed, liveness_ttl_seconds=120, **kwargs,
    )


def test_stale_scheduled_recovery_preserves_terminal_results_and_ownership(database, recovery):
    job_id = _job(database)
    before = _row(database)
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED
    row = _row(database)
    assert row.status == "interrupted" and row.active_key is None
    assert row.providers[0] == before.providers[0]
    assert [p["status"] for p in row.providers] == ["succeeded", "failed", "failed"]
    assert row.totals == totals_for(row.providers)
    assert row.error_detail == RECOVERY_ERROR_DETAIL
    assert ensure_utc(row.finished_at) == NOW
    assert ensure_utc(row.updated_at) == NOW
    assert ensure_utc(row.heartbeat_at) == NOW
    assert (row.owner_kind, row.owner_id, row.owner_epoch, row.scheduler_epoch) == (
        before.owner_kind, before.owner_id, before.owner_epoch, before.scheduler_epoch,
    )
    assert _audits(database, job_id) == []
    assert recovery.recover_job(job_id) is RecoveryOutcome.NOT_ACTIVE


def test_live_scheduled_authority_blocks_stale_heartbeat(database, recovery, store):
    job_id = _job(database)
    _live(store)
    candidate = recovery.inspect(job_id)
    assert candidate is not None and not candidate.recoverable
    assert recovery.recover_job(job_id) is RecoveryOutcome.SKIPPED_LIVE_OWNER
    assert recovery.recover_candidate(candidate) is RecoveryOutcome.NOT_CLAIMED
    assert _row(database).status == "running"


@pytest.mark.parametrize("missing", ["owner_kind", "owner_id", "owner_epoch"])
def test_missing_ownership_metadata_fails_closed(database, recovery, missing):
    job_id = _job(database, **{missing: None})
    candidate = recovery.inspect(job_id)
    assert candidate is not None and candidate.shape is JobShape.UNRECOGNIZED
    assert recovery.recover_job(job_id) is RecoveryOutcome.SKIPPED_UNRECOGNIZED
    assert recovery.recover_candidate(candidate) is RecoveryOutcome.NOT_CLAIMED


@pytest.mark.parametrize("live_half", ["leader", "liveness"])
def test_scheduled_recovery_when_either_required_guard_is_unusable(database, recovery, store, live_half):
    job_id = _job(database)
    _live(store, leader=live_half == "leader", liveness=live_half == "liveness")
    before = store.get("scheduler"), store.get(instance_lease_name(OWNER))
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == before


def test_live_manual_does_not_depend_on_scheduler(database, recovery, store):
    job_id = _manual(database)
    _live(store, leader=False)
    assert recovery.recover_job(job_id) is RecoveryOutcome.SKIPPED_LIVE_OWNER
    assert _write(database, store, job_id, manual=True).applied


@pytest.mark.parametrize("lease_case", ["absent", "expired", "wrong_owner", "new_epoch"])
def test_stale_manual_uses_creating_incarnation_evidence(database, recovery, store, clock, lease_case):
    job_id = _manual(database)
    _live(store, liveness=False)
    if lease_case != "absent":
        owner = "instance-b" if lease_case == "wrong_owner" else OWNER
        assert store.acquire(instance_lease_name(OWNER), owner, ttl_seconds=90)
        if lease_case in {"expired", "new_epoch"}:
            clock.advance(90)
        if lease_case == "new_epoch":
            lease = store.acquire(instance_lease_name(OWNER), OWNER, ttl_seconds=90)
            assert lease is not None and lease.version == 2
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED


@pytest.mark.parametrize("age,expected", [(179, False), (180, True)])
def test_owned_heartbeat_grace_boundary(database, recovery, age, expected):
    job_id = _job(database, heartbeat_at=NOW - timedelta(seconds=age))
    outcome = recovery.recover_job(job_id)
    assert outcome is (RecoveryOutcome.RECOVERED if expected else RecoveryOutcome.SKIPPED_FRESH_HEARTBEAT)


@pytest.mark.parametrize("age,expected", [(299, False), (300, True)])
def test_null_legacy_heartbeat_uses_request_time_and_legacy_grace(database, recovery, age, expected):
    job_id = _legacy(database, heartbeat_at=None, requested_at=NOW - timedelta(seconds=age))
    outcome = recovery.recover_job(job_id)
    assert outcome is (RecoveryOutcome.RECOVERED if expected else RecoveryOutcome.SKIPPED_FRESH_HEARTBEAT)
    assert _row(database).owner_id is None


def test_null_owned_heartbeat_is_not_immediately_stale(database, recovery):
    job_id = _job(database, heartbeat_at=None, requested_at=NOW)
    assert recovery.recover_job(job_id) is RecoveryOutcome.SKIPPED_FRESH_HEARTBEAT


@pytest.mark.parametrize("liveness_live", [True, False])
def test_missing_scheduler_epoch_falls_back_to_liveness(database, recovery, store, liveness_live):
    job_id = _job(database, scheduler_epoch=None)
    if liveness_live:
        _live(store, leader=False)
    expected = RecoveryOutcome.SKIPPED_LIVE_OWNER if liveness_live else RecoveryOutcome.RECOVERED
    assert recovery.recover_job(job_id) is expected
    assert _row(database).scheduler_epoch is None


def test_leader_takeover_does_not_make_the_jobs_old_term_live(database, recovery, store, clock):
    job_id = _job(database)
    _live(store, ttl=1000, leader=False)
    assert store.acquire("scheduler", OWNER, ttl_seconds=90)
    clock.advance(90)
    assert store.acquire("scheduler", "instance-b", ttl_seconds=90)
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED


def test_two_recoverers_have_one_claim_and_one_actor_preserving_audit(database, recovery):
    job_id = _manual(database)
    _requested_audit(database, job_id)
    barrier = threading.Barrier(2)

    def claim():
        candidate = recovery.inspect(job_id)
        assert candidate is not None and candidate.recoverable
        barrier.wait(timeout=10)
        return recovery.recover_candidate(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(claim) for _ in range(2)]
        outcomes = [future.result(timeout=15) for future in futures]
    assert sorted(outcome.value for outcome in outcomes) == ["not_claimed", "recovered"]
    audits = _audits(database, job_id)
    assert len(audits) == 1
    assert (audits[0].actor_user_id, audits[0].organization_id) == ("user-a", "org-a")
    assert audits[0].details["outcome"] == "interrupted"
    assert recovery.recover_job(job_id) is RecoveryOutcome.NOT_ACTIVE
    assert len(_audits(database, job_id)) == 1


def test_expired_renewal_racing_recovery_cannot_revive_the_owner(database, recovery, store, clock):
    job_id = _manual(database)
    _live(store, leader=False)
    clock.advance(90)
    candidate = recovery.inspect(job_id)
    assert candidate is not None and candidate.recoverable
    barrier = threading.Barrier(2)

    def renew():
        barrier.wait(timeout=10)
        return store.renew(instance_lease_name(OWNER), OWNER, version=1, ttl_seconds=120)

    def claim():
        barrier.wait(timeout=10)
        return recovery.recover_candidate(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        renewal = executor.submit(renew)
        claim_result = executor.submit(claim)
        assert renewal.result(timeout=15) is None
        assert claim_result.result(timeout=15) is RecoveryOutcome.RECOVERED
    assert store.get(instance_lease_name(OWNER)).expires_at == NOW + timedelta(seconds=90)


def test_live_renewal_between_selection_and_claim_prevents_recovery(database, recovery, store, clock):
    job_id = _manual(database)
    _live(store, leader=False)
    clock.advance(89)
    candidate = recovery.inspect(job_id)
    assert candidate is not None
    assert store.renew(instance_lease_name(OWNER), OWNER, version=1, ttl_seconds=120)
    clock.advance(1)
    assert recovery.recover_candidate(candidate) is RecoveryOutcome.NOT_CLAIMED
    assert _row(database).status == "running"


def test_live_owner_write_racing_recovery_is_the_only_job_winner(database, recovery, store):
    job_id = _job(database)
    _live(store)
    candidate = recovery.inspect(job_id)
    assert candidate is not None
    barrier = threading.Barrier(2)

    def finish():
        barrier.wait(timeout=10)
        return _write(database, store, job_id)

    def claim():
        barrier.wait(timeout=10)
        return recovery.recover_candidate(candidate)

    with ThreadPoolExecutor(max_workers=2) as executor:
        finished = executor.submit(finish)
        claimed = executor.submit(claim)
        assert finished.result(timeout=15).applied
        assert claimed.result(timeout=15) is RecoveryOutcome.NOT_CLAIMED
    assert _row(database).status == "succeeded"


@pytest.mark.parametrize("first", ["recovery", "abandon", "concurrent"])
def test_self_abandon_and_recovery_have_one_job_winner(database, recovery, store, first):
    job_id = _job(database)
    _live(store, leader=False)
    candidate = recovery.inspect(job_id)
    assert candidate is not None and candidate.recoverable
    if first == "recovery":
        results = (recovery.recover_candidate(candidate), _abandon(database, store, job_id))
    elif first == "abandon":
        abandoned = _abandon(database, store, job_id)
        results = (recovery.recover_candidate(candidate), abandoned)
    else:
        barrier = threading.Barrier(2)

        def claim():
            barrier.wait(timeout=10)
            return recovery.recover_candidate(candidate)

        def abandon():
            barrier.wait(timeout=10)
            return _abandon(database, store, job_id)

        with ThreadPoolExecutor(max_workers=2) as executor:
            claimed = executor.submit(claim)
            abandoned = executor.submit(abandon)
            results = claimed.result(timeout=15), abandoned.result(timeout=15)
    assert sum(result.value in {"recovered", "abandoned"} for result in results) == 1
    assert _row(database).status == "interrupted" and _row(database).active_key is None


def test_late_job_write_after_recovery_rolls_back_even_valid_lease_renewals(database, recovery, store):
    job_id = _job(database)
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED
    _live(store)
    before = store.get("scheduler"), store.get(instance_lease_name(OWNER))
    result = _write(database, store, job_id)
    assert result.status is JobWriteStatus.FENCE_LOST
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == before
    assert _row(database).status == "interrupted"


def test_new_incarnation_cannot_write_the_old_job(database, store, clock):
    job_id = _manual(database)
    _live(store, leader=False)
    clock.advance(90)
    assert store.acquire(instance_lease_name(OWNER), OWNER, ttl_seconds=90).version == 2
    authority = WriteAuthority.manual(instance_id=OWNER, liveness_epoch=2)
    before = store.get(instance_lease_name(OWNER))
    assert _write(database, store, job_id, manual=True, authority=authority).status is JobWriteStatus.FENCE_LOST
    assert store.get(instance_lease_name(OWNER)) == before
    assert _row(database).status == "running"


def test_late_idempotent_event_and_health_writes_remain_allowed(database, recovery):
    job_id = _job(database)
    assert recovery.recover_job(job_id) is RecoveryOutcome.RECOVERED
    service = build_service(database, usgs=usgs_collection([usgs_feature()]))
    first, second = service.run("usgs"), service.run("usgs")
    assert first.status == second.status == "succeeded"
    assert first.inserted == 1 and second.duplicates == 1
    with database.session() as session:
        assert session.scalar(select(func.count()).select_from(DisasterEventModel)) == 1
        assert session.scalar(select(func.count()).select_from(EventSourceRecordModel)) == 1
        health = session.get(DataSourceModel, "usgs")
        assert health.last_accepted_records == 1
        assert health.last_duplicate_records == 1
        assert health.last_successful_ingestion_at is not None
    assert _row(database).status == "interrupted"


@pytest.mark.parametrize("denial", ["live_term", "dead_liveness", "stale_snapshot", "wrong_epoch"])
def test_self_abandon_denials_preserve_job_and_leases(database, store, denial):
    job_id = _job(database)
    _live(store, leader=denial == "live_term", liveness=denial != "dead_liveness")
    before = store.get("scheduler"), store.get(instance_lease_name(OWNER))
    result = _abandon(
        database, store, job_id,
        observed=NOW if denial == "stale_snapshot" else OLD,
        scheduler_epoch=2 if denial == "wrong_epoch" else 1,
    )
    assert result is (AbandonOutcome.NOT_ALIVE if denial == "dead_liveness" else AbandonOutcome.NOT_APPLIED)
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == before
    assert _row(database).status == "running"


def test_self_abandon_is_one_attempt_and_late_writes_fail(database, store):
    job_id = _job(database)
    _live(store, leader=False)
    assert _abandon(database, store, job_id) is AbandonOutcome.ABANDONED
    before = store.get(instance_lease_name(OWNER))
    assert _abandon(database, store, job_id, observed=NOW) is AbandonOutcome.NOT_APPLIED
    assert store.get(instance_lease_name(OWNER)) == before
    _live(store, liveness=False)
    assert _write(database, store, job_id).status is JobWriteStatus.FENCE_LOST
    assert _row(database).status == "interrupted"


@pytest.mark.parametrize("error_type", [SQLAlchemyError, TransactionCommitError])
def test_failed_recovery_commit_rolls_back_job_audit_and_preserves_leases(database, clock, store, error_type):
    job_id = _manual(database)
    _requested_audit(database, job_id)
    _live(store, liveness=False)
    before = _row(database)
    leases = store.get("scheduler"), store.get(instance_lease_name(OWNER))

    def fail(session):
        session.flush()
        assert session.scalar(select(func.count()).select_from(AuditEventModel)) == 2
        raise error_type("injected commit failure")

    recovery = RefreshJobRecovery(database, clock=clock, commit=fail)
    assert recovery.recover_job(job_id) is RecoveryOutcome.STORAGE_ERROR
    row = _row(database)
    assert (row.status, row.active_key, row.updated_at, row.providers) == (
        before.status, before.active_key, before.updated_at, before.providers,
    )
    assert _audits(database, job_id) == []
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == leases


def test_second_guard_failure_rolls_back_leader_renewal(database, store):
    job_id = _job(database)
    _live(store, liveness=False)
    before = store.get("scheduler")
    result = _write(database, store, job_id)
    assert result.status is JobWriteStatus.FENCE_LOST and result.guard_failure == "not_alive"
    assert store.get("scheduler") == before
    assert _row(database).status == "running"


def test_failed_owner_commit_rolls_back_both_guards_and_job(database, store):
    job_id = _job(database)
    _live(store)
    before = store.get("scheduler"), store.get(instance_lease_name(OWNER))

    def fail(session):
        raise TransactionCommitError("injected commit failure")

    with pytest.raises(TransactionCommitError):
        _write(database, store, job_id, commit=fail)
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == before
    assert _row(database).status == "running"


def test_stale_candidate_cannot_overwrite_newer_job_state(database, recovery):
    job_id = _job(database)
    candidate = recovery.inspect(job_id)
    assert candidate is not None
    with database.transaction() as session:
        session.execute(update(RefreshJobModel).where(RefreshJobModel.id == job_id).values(
            updated_at=OLD + timedelta(seconds=1), providers=[],
        ))
    assert recovery.recover_candidate(candidate) is RecoveryOutcome.NOT_CLAIMED
    assert _row(database).providers == []


@pytest.mark.parametrize("status,key,expected", [
    ("running", None, RecoveryOutcome.SKIPPED_UNRECOGNIZED),
    ("succeeded", "global", RecoveryOutcome.SKIPPED_UNRECOGNIZED),
    ("succeeded", None, RecoveryOutcome.NOT_ACTIVE),
])
def test_inconsistent_activity_markers_are_never_claimed(database, recovery, status, key, expected):
    job_id = _job(database, status=status, active_key=key)
    assert recovery.recover_job(job_id) is expected
    assert _row(database).status == status


@pytest.mark.parametrize("values", [
    {"owner_epoch": 2}, {"trigger": "manual"}, {"requested_providers": []},
    {"updated_at": NOW}, {"heartbeat_at": NOW}, {"active_key": "global"},
    {"status": "succeeded"}, {"active_key": None}, {"status": None},
])
def test_fenced_write_rejects_ownership_or_lifecycle_bypass(database, store, values):
    job_id = _job(database)
    with pytest.raises(ValueError):
        _write(database, store, job_id, values=values)


@pytest.mark.parametrize("kwargs", [
    {"recovery_grace_seconds": 59}, {"recovery_grace_seconds": 3601},
    {"legacy_recovery_grace_seconds": 179}, {"legacy_recovery_grace_seconds": 3601},
    {"batch_limit": 0}, {"batch_limit": 501},
])
def test_policy_validation(kwargs):
    with pytest.raises(ValueError):
        RecoveryPolicy(**kwargs)


def test_sweep_is_bounded_and_reports_missing_jobs(database, clock):
    _job(database, id="older-inconsistent", status="succeeded", requested_at=OLD - timedelta(seconds=1))
    _job(database, id="newer-inconsistent", active_key=None)
    recovery = RefreshJobRecovery(database, clock=clock, policy=RecoveryPolicy(batch_limit=1))
    result = recovery.sweep()
    assert result.outcomes == (("older-inconsistent", RecoveryOutcome.SKIPPED_UNRECOGNIZED),)
    assert result.recovered == 0
    assert recovery.recover_job("missing") is RecoveryOutcome.NOT_FOUND


def test_sql_and_python_shape_classification_agree_for_partial_metadata(database, recovery):
    job_id = _manual(database)
    with database.transaction() as session:
        session.execute(update(RefreshJobModel).where(RefreshJobModel.id == job_id).values(scheduler_epoch=1))
    candidate = recovery.inspect(job_id)
    assert candidate.shape is classify_shape(
        owner_kind="manual", owner_id=OWNER, owner_epoch=1, scheduler_epoch=1,
    ) is JobShape.UNRECOGNIZED
    assert not candidate.recoverable


def test_manual_self_abandon_is_rejected(database, store):
    with pytest.raises(ValueError):
        abandon_after_leadership_loss(
            database, store, JobFence.manual(owner_id=OWNER, owner_epoch=1), "missing",
            observed_updated_at=OLD, liveness_ttl_seconds=120,
        )


def test_manual_terminal_write_audit_is_atomic_and_not_duplicated(database, store):
    job_id = _manual(database)
    _requested_audit(database, job_id)
    _live(store, leader=False)
    assert _write(database, store, job_id, manual=True).applied
    audits = _audits(database, job_id)
    assert len(audits) == 1
    assert (audits[0].actor_user_id, audits[0].organization_id) == ("user-a", "org-a")
    assert audits[0].details["outcome"] == "succeeded"
    assert _write(database, store, job_id, manual=True).status is JobWriteStatus.FENCE_LOST
    assert len(_audits(database, job_id)) == 1


def test_manual_terminal_audit_failure_rolls_back_job_and_liveness(database, store):
    job_id = _manual(database)
    _requested_audit(database, job_id)
    _live(store, leader=False)
    before = store.get(instance_lease_name(OWNER))

    def fail(session):
        session.flush()
        assert len(_audits_in(session, job_id)) == 1
        raise TransactionCommitError("injected audit commit failure")

    with pytest.raises(TransactionCommitError):
        _write(database, store, job_id, manual=True, commit=fail)
    assert _row(database).status == "running"
    assert store.get(instance_lease_name(OWNER)) == before
    assert _audits(database, job_id) == []


def _audits_in(session, job_id):
    return session.scalars(select(AuditEventModel).where(
        AuditEventModel.entity_id == job_id,
        AuditEventModel.action == AUDIT_COMPLETED_ACTION,
    )).all()


@pytest.mark.parametrize("values", [
    {"providers": []}, {"totals": {}}, {"status": "succeeded", "active_key": None},
])
def test_read_modify_write_and_terminal_updates_require_snapshot(database, store, values):
    job_id = _job(database)
    with pytest.raises(ValueError, match="observed_updated_at"):
        _write(database, store, job_id, values=values, observed_updated_at=None)


def test_same_clock_writes_have_distinct_cas_and_reject_old_snapshot(database, store):
    job_id = _job(database, updated_at=NOW)
    _live(store)
    assert _write(
        database, store, job_id, observed_updated_at=NOW, values={"providers": []},
    ).applied
    changed = ensure_utc(_row(database).updated_at)
    assert changed == NOW + timedelta(microseconds=1)
    before = store.get("scheduler"), store.get(instance_lease_name(OWNER))
    assert _write(
        database, store, job_id, observed_updated_at=NOW, values={"providers": [{"status": "pending"}]},
    ).status is JobWriteStatus.FENCE_LOST
    assert _row(database).providers == []
    assert (store.get("scheduler"), store.get(instance_lease_name(OWNER))) == before
    assert _write(database, store, job_id, observed_updated_at=changed).applied
    assert ensure_utc(_row(database).updated_at) == NOW + timedelta(microseconds=2)


def test_uncommitted_valid_renewal_crossing_expiry_blocks_recovery(database, clock, store, recovery):
    job_id = _manual(database)
    _live(store, leader=False)
    clock.advance(89)
    candidate = recovery.inspect(job_id)
    assert candidate is not None
    claim_started = threading.Event()

    def before_execute(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE refresh_jobs"):
            claim_started.set()

    event.listen(database.engine, "before_cursor_execute", before_execute)
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            with database.transaction() as session:
                assert store.renew_in(
                    session, instance_lease_name(OWNER), OWNER,
                    version=1, ttl_seconds=120,
                )
                clock.advance(2)
                future = executor.submit(recovery.recover_candidate, candidate)
                assert claim_started.wait(timeout=10)
            assert future.result(timeout=15) is RecoveryOutcome.NOT_CLAIMED
    finally:
        event.remove(database.engine, "before_cursor_execute", before_execute)
    assert _row(database).status == "running"
    assert store.get(instance_lease_name(OWNER)).expires_at == NOW + timedelta(seconds=209)


@pytest.mark.parametrize("manual", [False, True])
def test_postgresql_lock_statement_orders_leader_before_liveness_without_running_pg(database, recovery, manual):
    job_id = _manual(database) if manual else _job(database)
    candidate = recovery.inspect(job_id)
    session = MagicMock()
    session.get_bind.return_value.dialect.name = "postgresql"
    recovery._lock_owner_leases_in(session, candidate)
    statement = session.execute.call_args.args[0]
    sql = str(statement.compile(
        dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
    ))
    assert "FOR UPDATE" in sql and "ORDER BY CASE" in sql
    names = next(iter(statement.compile().params.values()))
    assert names == ([instance_lease_name(OWNER)] if manual else ["scheduler", instance_lease_name(OWNER)])


def test_successful_sweep_recovers_once_and_is_then_empty(database, recovery):
    _job(database)
    result = recovery.sweep()
    assert result.recovered == 1
    assert result.outcomes == (("job-a", RecoveryOutcome.RECOVERED),)
    assert recovery.sweep().outcomes == ()


def test_self_abandon_waits_for_valid_uncommitted_leader_renewal(database, clock, store):
    job_id = _job(database)
    _live(store, ttl=1000, leader=False)
    _live(store, liveness=False)
    clock.advance(89)
    abandon_started = threading.Event()

    def before_execute(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE scheduler_leases"):
            abandon_started.set()

    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            with database.transaction() as session:
                assert store.renew_in(session, "scheduler", OWNER, version=1, ttl_seconds=120)
                before = store.get(instance_lease_name(OWNER))
                clock.advance(2)
                event.listen(database.engine, "before_cursor_execute", before_execute)
                future = executor.submit(_abandon, database, store, job_id)
                assert abandon_started.wait(timeout=10)
            assert future.result(timeout=15) is AbandonOutcome.NOT_APPLIED
    finally:
        event.remove(database.engine, "before_cursor_execute", before_execute)
    assert _row(database).status == "running"
    assert store.get(instance_lease_name(OWNER)) == before
    assert store.get("scheduler").expires_at == NOW + timedelta(seconds=209)


def test_postgresql_self_abandon_locks_leader_before_liveness_without_running_pg():
    database, store, session = MagicMock(), MagicMock(), MagicMock()
    database.session.return_value.__enter__.return_value = session
    session.get_bind.return_value.dialect.name = "postgresql"
    calls = []

    def lock(statement):
        sql = str(statement.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True},
        ))
        assert "FOR UPDATE" in sql and "scheduler" in sql
        calls.append("leader_lock")
        return MagicMock()

    def renew(*args, **kwargs):
        calls.append("liveness_renew")
        return None

    session.execute.side_effect = lock
    store.renew_in.side_effect = renew
    assert _abandon(database, store, "missing") is AbandonOutcome.NOT_ALIVE
    assert calls == ["leader_lock", "liveness_renew"]
