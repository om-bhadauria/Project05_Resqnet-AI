"""Phase 3A.7.1: scheduler lease storage and job-fence primitives.

These tests exercise only the database foundation: lease CAS operations,
database-clock expiry, and the ownership predicates that fence refresh jobs.
No scheduler thread, heartbeat, recovery path, provider, or network call is
involved.
"""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
from unittest.mock import Mock

import pytest
from sqlalchemy import event, select, update
from sqlalchemy.dialects import postgresql as postgresql_dialect, sqlite as sqlite_dialect

from app.core.database import Database
from app.core.models import Base, RefreshJobModel, SchedulerLeaseModel
from app.ingestion.leasing import (
    GUARD_NOT_ALIVE,
    GUARD_NOT_LEADER,
    DatabaseClock,
    JobFence,
    JobKind,
    Lease,
    LeaseStore,
    WriteAuthority,
    instance_lease_name,
)


NOW = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)
TTL = 90


class FixedClock:
    def __init__(self, value: datetime = NOW) -> None:
        self.value = value

    def now(self, session) -> datetime:
        return self.value

    def advance(self, seconds: int) -> None:
        self.value = self.value + timedelta(seconds=seconds)


@pytest.fixture
def database(tmp_path: Path) -> Database:
    db = Database("sqlite:///" + (tmp_path / "leases.db").as_posix())
    Base.metadata.create_all(db.engine)
    return db


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock()


@pytest.fixture
def store(database: Database, clock: FixedClock) -> LeaseStore:
    return LeaseStore(database, clock=clock)


@pytest.fixture
def memory_database() -> Iterator[Database]:
    db = Database("sqlite:///:memory:")
    Base.metadata.create_all(
        db.engine,
        tables=[SchedulerLeaseModel.__table__, RefreshJobModel.__table__],
    )
    try:
        yield db
    finally:
        db.engine.dispose()


@pytest.fixture
def memory_store(memory_database: Database, clock: FixedClock) -> LeaseStore:
    return LeaseStore(memory_database, clock=clock)


@pytest.fixture
def memory_authority(memory_store: LeaseStore) -> WriteAuthority:
    leader = memory_store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    liveness = memory_store.acquire(
        instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL,
    )
    assert leader is not None and liveness is not None
    return WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )


@pytest.fixture
def memory_statements(memory_database: Database) -> Iterator[list[str]]:
    statements: list[str] = []

    def record(connection, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(memory_database.engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(memory_database.engine, "before_cursor_execute", record)


def _guard_pair(store: LeaseStore) -> tuple[Lease | None, Lease | None]:
    return store.get("scheduler"), store.get(instance_lease_name("instance-a"))


@pytest.mark.parametrize("preamble", ["fresh", "select", "logical_begin"])
def test_sqlite_scheduled_guard_rollback_is_atomic(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
    preamble: str,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.session() as session:
        if preamble == "logical_begin":
            session.begin()
        elif preamble == "select":
            session.scalar(select(SchedulerLeaseModel.name).limit(1))
        raw = session.connection().connection.driver_connection
        assert isinstance(raw, sqlite3.Connection)
        assert session.in_transaction() and not raw.in_transaction
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert result.ok and raw.in_transaction
        session.add(_job("after-guard", kind=None, owner_epoch=None, scheduler_epoch=None))
        session.flush()
        session.rollback()
    assert _guard_pair(memory_store) == before
    with memory_database.session() as session:
        assert session.get(RefreshJobModel, "after-guard") is None


def test_sqlite_scheduled_guard_caller_exception_rolls_back(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with pytest.raises(RuntimeError, match="caller failed"):
        with memory_database.transaction() as session:
            result = memory_authority.renew_guards_in(
                memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
            )
            assert result.ok
            raise RuntimeError("caller failed")
    assert _guard_pair(memory_store) == before


def test_sqlite_scheduled_guard_close_without_commit_rolls_back(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.session() as session:
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert result.ok
    assert _guard_pair(memory_store) == before


@pytest.mark.parametrize("commit", [False, True], ids=["rollback", "commit"])
def test_sqlite_scheduled_guard_pending_work_obeys_caller_transaction(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
    commit: bool,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.session() as session:
        job = _job("pending-work", kind=None, owner_epoch=None, scheduler_epoch=None)
        session.add(job)
        assert job in session.new
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert result.ok
        if commit:
            session.commit()
        else:
            session.rollback()
    with memory_database.session() as session:
        assert (session.get(RefreshJobModel, "pending-work") is not None) is commit
    if commit:
        for lease in _guard_pair(memory_store):
            assert lease is not None
            assert lease.heartbeat_at == clock.value
            assert lease.expires_at == clock.value + timedelta(seconds=TTL)
    else:
        assert _guard_pair(memory_store) == before


@pytest.mark.parametrize("preamble", ["explicit_begin", "flushed_work"])
def test_sqlite_scheduled_guard_keeps_existing_physical_transaction(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    memory_statements: list[str],
    clock: FixedClock,
    preamble: str,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.session() as session:
        connection = session.connection()
        if preamble == "explicit_begin":
            connection.exec_driver_sql("BEGIN")
        else:
            session.add(_job("flushed-work", kind=None, owner_epoch=None, scheduler_epoch=None))
            session.flush()
        raw = connection.connection.driver_connection
        assert raw.in_transaction
        begins = memory_statements.count("BEGIN")
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert result.ok and raw.in_transaction
        assert session.connection() is connection
        assert memory_statements.count("BEGIN") == begins
        session.rollback()
    assert _guard_pair(memory_store) == before
    with memory_database.session() as session:
        assert session.get(RefreshJobModel, "flushed-work") is None


def test_sqlite_scheduled_guard_repeated_calls_share_outer_transaction(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    memory_statements: list[str],
    clock: FixedClock,
) -> None:
    before = _guard_pair(memory_store)
    with memory_database.session() as session:
        raw = session.connection().connection.driver_connection
        for _ in range(2):
            clock.advance(30)
            result = memory_authority.renew_guards_in(
                memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
            )
            assert result.ok and raw.in_transaction
        assert memory_statements.count("BEGIN") == 1
        assert sum(statement.startswith("SAVEPOINT ") for statement in memory_statements) == 2
        assert sum(statement.startswith("RELEASE SAVEPOINT ") for statement in memory_statements) == 2
        session.rollback()
    assert _guard_pair(memory_store) == before


@pytest.mark.parametrize("denied_guard", ["scheduler", "instance:instance-a"])
@pytest.mark.parametrize("pending_work", [False, True])
def test_sqlite_scheduled_guard_denial_changes_no_lease(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
    denied_guard: str,
    pending_work: bool,
) -> None:
    assert memory_store.release(denied_guard, "instance-a", version=1)
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.transaction() as session:
        if pending_work:
            session.add(_job("denial-work", kind=None, owner_epoch=None, scheduler_epoch=None))
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert not result.ok
        assert result.failure == (
            GUARD_NOT_LEADER if denied_guard == "scheduler" else GUARD_NOT_ALIVE
        )
    assert _guard_pair(memory_store) == before
    with memory_database.session() as session:
        assert (session.get(RefreshJobModel, "denial-work") is not None) is pending_work


def test_sqlite_scheduled_guard_caller_commit_persists_both_renewals(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_authority: WriteAuthority,
    clock: FixedClock,
) -> None:
    before = _guard_pair(memory_store)
    clock.advance(30)
    with memory_database.transaction() as session:
        result = memory_authority.renew_guards_in(
            memory_store, session, liveness_ttl_seconds=TTL, scheduler_ttl_seconds=TTL,
        )
        assert result.ok
    for original, renewed in zip(before, _guard_pair(memory_store)):
        assert original is not None and renewed is not None
        assert renewed.heartbeat_at == clock.value
        assert renewed.expires_at == clock.value + timedelta(seconds=TTL)
        assert renewed.version == original.version
        assert renewed.acquired_at == original.acquired_at


@pytest.mark.parametrize("commit", [False, True], ids=["rollback", "commit"])
def test_sqlite_manual_guard_keeps_caller_transaction_behavior(
    memory_database: Database,
    memory_store: LeaseStore,
    memory_statements: list[str],
    clock: FixedClock,
    commit: bool,
) -> None:
    before = memory_store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert before is not None
    authority = WriteAuthority.manual(instance_id="instance-a", liveness_epoch=before.version)
    clock.advance(30)
    with memory_database.session() as session:
        result = authority.renew_guards_in(memory_store, session, liveness_ttl_seconds=TTL)
        assert result.ok
        if commit:
            session.commit()
        else:
            session.rollback()
    assert "BEGIN" not in memory_statements
    assert not any(statement.startswith("SAVEPOINT ") for statement in memory_statements)
    assert memory_store.get("scheduler") is None
    renewed = memory_store.get(instance_lease_name("instance-a"))
    if commit:
        assert renewed is not None
        assert renewed.heartbeat_at == clock.value
        assert renewed.expires_at == clock.value + timedelta(seconds=TTL)
        assert renewed.version == before.version
    else:
        assert renewed == before


def test_acquire_creates_a_version_one_lease(store: LeaseStore) -> None:
    lease = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)

    assert lease is not None
    assert (lease.name, lease.owner_id, lease.version) == (
        "scheduler",
        "instance-a",
        1,
    )
    assert lease.acquired_at == NOW
    assert lease.heartbeat_at == NOW
    assert lease.expires_at == NOW + timedelta(seconds=TTL)
    assert store.get("scheduler") == lease


def test_competing_owner_is_denied_while_the_lease_is_live(store: LeaseStore) -> None:
    first = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert first is not None

    assert store.acquire("scheduler", "instance-b", ttl_seconds=TTL) is None
    assert store.acquire("scheduler", "instance-a", ttl_seconds=TTL) is None

    current = store.get("scheduler")
    assert current is not None
    assert current.owner_id == "instance-a"
    assert current.version == 1


def test_expired_lease_takeover_increments_the_version(
    store: LeaseStore, clock: FixedClock
) -> None:
    first = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert first is not None

    clock.advance(TTL)

    second = store.acquire("scheduler", "instance-b", ttl_seconds=TTL)
    assert second is not None
    assert second.owner_id == "instance-b"
    assert second.version == first.version + 1
    assert second.acquired_at == NOW + timedelta(seconds=TTL)

    # The previous epoch is fenced out: renewing it cannot revive the lease.
    assert (
        store.renew(
            "scheduler",
            "instance-a",
            version=first.version,
            ttl_seconds=TTL,
        )
        is None
    )


def test_same_owner_renewal_preserves_the_version(
    store: LeaseStore, clock: FixedClock
) -> None:
    lease = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert lease is not None

    clock.advance(30)
    renewed = store.renew(
        "scheduler",
        "instance-a",
        version=lease.version,
        ttl_seconds=TTL,
    )

    assert renewed is not None
    assert renewed.version == lease.version
    assert renewed.acquired_at == NOW
    assert renewed.heartbeat_at == NOW + timedelta(seconds=30)
    assert renewed.expires_at == NOW + timedelta(seconds=30 + TTL)


def test_stale_owner_cannot_renew_or_release_a_newer_lease(
    store: LeaseStore, clock: FixedClock
) -> None:
    first = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert first is not None

    clock.advance(TTL + 1)
    second = store.acquire("scheduler", "instance-b", ttl_seconds=TTL)
    assert second is not None

    assert (
        store.renew(
            "scheduler",
            "instance-a",
            version=first.version,
            ttl_seconds=TTL,
        )
        is None
    )
    assert store.release("scheduler", "instance-a", version=first.version) is False

    current = store.get("scheduler")
    assert current is not None
    assert current.owner_id == "instance-b"
    assert current.version == second.version

    assert store.renew(
        "scheduler",
        "instance-b",
        version=second.version,
        ttl_seconds=TTL,
    ) is not None
    assert store.release("scheduler", "instance-b", version=second.version) is True

    # Release retains the row and its epoch; it only makes the lease stealable.
    released = store.get("scheduler")
    assert released is not None
    assert released.owner_id == "instance-b"
    assert released.version == second.version
    assert released.expires_at <= clock.value
    assert (
        store.renew(
            "scheduler",
            "instance-b",
            version=second.version,
            ttl_seconds=TTL,
        )
        is None
    )


def test_release_then_same_owner_acquisition_increments_the_epoch(
    store: LeaseStore, clock: FixedClock
) -> None:
    first = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert first is not None
    assert first.version == 1

    assert store.release("scheduler", "instance-a", version=first.version) is True
    released = store.get("scheduler")
    assert released is not None
    assert (released.owner_id, released.version) == ("instance-a", 1)
    assert released.acquired_at == first.acquired_at
    assert released.heartbeat_at == first.heartbeat_at

    second = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert second is not None
    assert second.owner_id == "instance-a"
    assert second.version == 2
    assert second.acquired_at == clock.value


def test_release_then_different_owner_acquisition_increments_the_epoch(
    store: LeaseStore,
) -> None:
    first = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert first is not None
    assert first.version == 1

    assert store.release("scheduler", "instance-a", version=first.version) is True

    second = store.acquire("scheduler", "instance-b", ttl_seconds=TTL)
    assert second is not None
    assert second.owner_id == "instance-b"
    assert second.version == 2


def test_expired_liveness_lease_cannot_authorize_a_manual_write(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    lease = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert lease is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.manual(instance_id="instance-a", liveness_epoch=lease.version)

    with database.session() as session:
        result = authority.renew_guards_in(store, session, liveness_ttl_seconds=TTL)

    assert result.ok is False
    assert result.failure == GUARD_NOT_ALIVE

    with database.session() as session:
        unchanged = store.get_in(session, instance_lease_name("instance-a"))
    assert unchanged is not None
    assert unchanged.heartbeat_at == NOW


def test_scheduled_guard_denies_when_the_leader_is_expired(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=300)
    assert leader is not None and liveness is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )

    with database.session() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=300,
            scheduler_ttl_seconds=TTL,
        )

    assert result.ok is False
    assert result.failure == GUARD_NOT_LEADER


def test_scheduled_guard_denies_when_liveness_is_expired(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=300)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert leader is not None and liveness is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )

    with database.session() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=TTL,
            scheduler_ttl_seconds=300,
        )

    assert result.ok is False
    assert result.failure == GUARD_NOT_ALIVE

    # The leader guard was renewed first but the caller-owned transaction was
    # not committed, so the failed authorization wrote nothing.
    with database.session() as session:
        unchanged = store.get_in(session, "scheduler")
    assert unchanged is not None
    assert unchanged.heartbeat_at == NOW


def test_scheduled_guard_passes_only_with_both_live_authorities(
    database: Database, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert leader is not None and liveness is not None

    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )
    with database.transaction() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=TTL,
            scheduler_ttl_seconds=TTL,
        )
    assert result.ok is True
    assert result.failure is None

    with database.session() as session:
        renewed_leader = store.get_in(session, "scheduler")
        renewed_liveness = store.get_in(session, instance_lease_name("instance-a"))
    assert renewed_leader is not None and renewed_leader.version == leader.version
    assert renewed_liveness is not None and renewed_liveness.version == liveness.version


def test_scheduled_guard_denial_rolls_back_both_renewals_on_normal_commit(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=300)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert leader is not None and liveness is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )
    with database.transaction() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=TTL,
            scheduler_ttl_seconds=300,
        )

    assert result.ok is False
    assert result.failure == GUARD_NOT_ALIVE

    with database.session() as session:
        unchanged_leader = store.get_in(session, "scheduler")
        unchanged_liveness = store.get_in(session, instance_lease_name("instance-a"))
    assert unchanged_leader is not None
    assert unchanged_leader.heartbeat_at == NOW
    assert unchanged_leader.expires_at == NOW + timedelta(seconds=300)
    assert unchanged_liveness is not None
    assert unchanged_liveness.heartbeat_at == NOW


def test_scheduled_guard_leader_denial_changes_no_lease(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=300)
    assert leader is not None and liveness is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )
    with database.transaction() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=300,
            scheduler_ttl_seconds=TTL,
        )

    assert result.ok is False
    assert result.failure == GUARD_NOT_LEADER

    with database.session() as session:
        unchanged_leader = store.get_in(session, "scheduler")
        unchanged_liveness = store.get_in(session, instance_lease_name("instance-a"))
    assert unchanged_leader is not None
    assert unchanged_leader.heartbeat_at == NOW
    assert unchanged_liveness is not None
    assert unchanged_liveness.heartbeat_at == NOW


def test_scheduled_guard_success_commits_both_renewals(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=300)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=300)
    assert leader is not None and liveness is not None

    clock.advance(30)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )
    with database.transaction() as session:
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=300,
            scheduler_ttl_seconds=300,
        )

    assert result.ok is True

    with database.session() as session:
        renewed_leader = store.get_in(session, "scheduler")
        renewed_liveness = store.get_in(session, instance_lease_name("instance-a"))
    assert renewed_leader is not None
    assert renewed_leader.heartbeat_at == NOW + timedelta(seconds=30)
    assert renewed_leader.version == leader.version
    assert renewed_liveness is not None
    assert renewed_liveness.heartbeat_at == NOW + timedelta(seconds=30)
    assert renewed_liveness.version == liveness.version


def test_scheduled_guard_denial_preserves_unrelated_caller_work(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    leader = store.acquire("scheduler", "instance-a", ttl_seconds=300)
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert leader is not None and liveness is not None

    clock.advance(TTL + 1)
    authority = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=liveness.version,
        scheduler_epoch=leader.version,
    )
    with database.transaction() as session:
        session.add(
            _job(
                "job-unrelated",
                kind=JobKind.MANUAL,
                owner_epoch=3,
                scheduler_epoch=None,
            )
        )
        result = authority.renew_guards_in(
            store,
            session,
            liveness_ttl_seconds=TTL,
            scheduler_ttl_seconds=300,
        )
        assert result.ok is False

    assert result.failure == GUARD_NOT_ALIVE

    with database.session() as session:
        assert session.get(RefreshJobModel, "job-unrelated") is not None
        unchanged_leader = store.get_in(session, "scheduler")
        unchanged_liveness = store.get_in(session, instance_lease_name("instance-a"))
    assert unchanged_leader is not None
    assert unchanged_leader.heartbeat_at == NOW
    assert unchanged_liveness is not None
    assert unchanged_liveness.heartbeat_at == NOW


def test_manual_guard_renews_liveness_without_scheduler_authority(
    database: Database, clock: FixedClock, store: LeaseStore
) -> None:
    liveness = store.acquire(instance_lease_name("instance-a"), "instance-a", ttl_seconds=TTL)
    assert liveness is not None

    clock.advance(30)
    authority = WriteAuthority.manual(instance_id="instance-a", liveness_epoch=liveness.version)
    with database.transaction() as session:
        result = authority.renew_guards_in(store, session, liveness_ttl_seconds=TTL)

    assert result.ok is True

    with database.session() as session:
        renewed = store.get_in(session, instance_lease_name("instance-a"))
    assert renewed is not None
    assert renewed.heartbeat_at == NOW + timedelta(seconds=30)
    assert renewed.version == liveness.version
    assert store.get("scheduler") is None


def _job(
    job_id: str,
    *,
    kind: JobKind | None,
    owner_epoch: int | None,
    scheduler_epoch: int | None,
) -> RefreshJobModel:
    return RefreshJobModel(
        id=job_id,
        status="queued",
        trigger="scheduled" if kind is JobKind.SCHEDULED else "manual",
        owner_kind=kind.value if kind is not None else None,
        owner_id="instance-a" if kind is not None else None,
        owner_epoch=owner_epoch,
        scheduler_epoch=scheduler_epoch,
        requested_providers=["usgs"],
        providers=[],
        totals={},
        requested_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


def test_fence_predicates_distinguish_manual_scheduled_and_legacy_rows(
    database: Database,
) -> None:
    with database.transaction() as session:
        session.add_all(
            [
                _job(
                    "job-manual",
                    kind=JobKind.MANUAL,
                    owner_epoch=3,
                    scheduler_epoch=None,
                ),
                _job(
                    "job-scheduled",
                    kind=JobKind.SCHEDULED,
                    owner_epoch=3,
                    scheduler_epoch=9,
                ),
                _job(
                    "job-legacy",
                    kind=None,
                    owner_epoch=None,
                    scheduler_epoch=None,
                ),
            ]
        )

    manual_fence = JobFence.manual(owner_id="instance-a", owner_epoch=3)
    scheduled_fence = JobFence.scheduled(
        owner_id="instance-a",
        owner_epoch=3,
        scheduler_epoch=9,
    )

    with database.session() as session:
        manual_ids = set(
            session.scalars(
                select(RefreshJobModel.id).where(*manual_fence.job_predicates())
            ).all()
        )
        scheduled_ids = set(
            session.scalars(
                select(RefreshJobModel.id).where(*scheduled_fence.job_predicates())
            ).all()
        )
        stale_scheduler_ids = set(
            session.scalars(
                select(RefreshJobModel.id).where(
                    *JobFence.scheduled(
                        owner_id="instance-a",
                        owner_epoch=3,
                        scheduler_epoch=8,
                    ).job_predicates()
                )
            ).all()
        )
        swapped_ids = set(
            session.scalars(
                select(RefreshJobModel.id).where(
                    *JobFence.scheduled(
                        owner_id="instance-a",
                        owner_epoch=9,
                        scheduler_epoch=3,
                    ).job_predicates()
                )
            ).all()
        )

    assert manual_ids == {"job-manual"}
    assert scheduled_ids == {"job-scheduled"}
    assert stale_scheduler_ids == set()
    assert swapped_ids == set()

    manual_sql = str(
        select(RefreshJobModel.id)
        .where(*manual_fence.job_predicates())
        .compile(
            dialect=sqlite_dialect.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    scheduled_sql = str(
        select(RefreshJobModel.id)
        .where(*scheduled_fence.job_predicates())
        .compile(
            dialect=sqlite_dialect.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "scheduler_epoch IS NULL" in manual_sql
    assert "owner_kind = 'manual'" in manual_sql
    assert "owner_kind = 'scheduled'" in scheduled_sql
    assert "scheduler_epoch = 9" in scheduled_sql
    assert "scheduler_epoch IS NULL" not in scheduled_sql


def test_write_authority_exposes_the_guards_for_each_kind() -> None:
    manual = WriteAuthority.manual(instance_id="instance-a", liveness_epoch=3)
    scheduled = WriteAuthority.scheduled(
        instance_id="instance-a",
        liveness_epoch=3,
        scheduler_epoch=9,
    )

    assert [guard.name for guard in manual.guards()] == [
        instance_lease_name("instance-a")
    ]
    assert [guard.name for guard in scheduled.guards()] == [
        "scheduler",
        instance_lease_name("instance-a"),
    ]
    assert [guard.version for guard in scheduled.guards()] == [9, 3]

    with pytest.raises(ValueError):
        JobFence(
            kind=JobKind.MANUAL,
            owner_id="instance-a",
            owner_epoch=3,
            scheduler_epoch=9,
        )
    with pytest.raises(ValueError):
        JobFence(
            kind=JobKind.SCHEDULED,
            owner_id="instance-a",
            owner_epoch=3,
            scheduler_epoch=None,
        )
    with pytest.raises(ValueError):
        WriteAuthority.scheduled(
            instance_id="instance-a",
            liveness_epoch=3,
            scheduler_epoch=None,  # type: ignore[arg-type]
        )


def test_expiry_is_measured_from_the_configured_database_clock(
    store: LeaseStore, clock: FixedClock
) -> None:
    lease = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert lease is not None
    assert lease.expires_at - lease.heartbeat_at == timedelta(seconds=TTL)

    clock.advance(TTL - 1)
    assert lease.is_live(clock.value) is True

    clock.advance(1)
    assert lease.is_live(clock.value) is False
    assert (
        store.renew(
            "scheduler",
            "instance-a",
            version=lease.version,
            ttl_seconds=TTL,
        )
        is None
    )


@pytest.mark.parametrize("name", ["scheduler", "instance:instance-a"])
@pytest.mark.parametrize("outcome", ["released", "expired"])
@pytest.mark.parametrize("preamble", ["fresh", "physical_begin"])
def test_waiting_renewal_cannot_revive_released_or_expired_epoch(
    database: Database,
    clock: FixedClock,
    store: LeaseStore,
    name: str,
    outcome: str,
    preamble: str,
) -> None:
    lease = store.acquire(name, "instance-a", ttl_seconds=TTL)
    assert lease is not None
    clock.advance(10)
    attempted = threading.Event()
    worker_thread: list[int] = []

    def before_execute(connection, cursor, statement, parameters, context, executemany):
        if threading.get_ident() in worker_thread and statement.startswith("UPDATE scheduler_leases"):
            attempted.set()

    def renew():
        worker_thread.append(threading.get_ident())
        with database.transaction() as session:
            if preamble == "physical_begin":
                session.connection().exec_driver_sql("BEGIN")
            return store.renew_in(
                session, name, "instance-a", version=lease.version, ttl_seconds=TTL * 2,
            )

    event.listen(database.engine, "before_cursor_execute", before_execute)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with database.session() as blocker:
                blocker.execute(update(SchedulerLeaseModel).where(
                    SchedulerLeaseModel.name == name,
                ).values(version=SchedulerLeaseModel.version))
                pending = pool.submit(renew)
                try:
                    assert attempted.wait(timeout=10)
                    clock.advance(1 if outcome == "released" else TTL)
                    if outcome == "released":
                        assert store.release_in(blocker, name, "instance-a", version=lease.version)
                    blocker.commit()
                finally:
                    blocker.rollback()
            assert pending.result(timeout=10) is None
    finally:
        event.remove(database.engine, "before_cursor_execute", before_execute)

    expired = store.get(name)
    assert expired is not None
    assert expired.version == lease.version
    assert expired.heartbeat_at == lease.heartbeat_at
    assert expired.expires_at == (clock.value if outcome == "released" else lease.expires_at)
    reacquired = store.acquire(name, "instance-a", ttl_seconds=TTL)
    assert reacquired is not None and reacquired.version == lease.version + 1
    assert store.renew(name, "instance-a", version=lease.version, ttl_seconds=TTL) is None
    assert store.get(name) == reacquired


@pytest.mark.parametrize("outcome", ["released", "expired"])
def test_waiting_takeover_uses_the_post_lock_database_clock(
    database: Database,
    clock: FixedClock,
    store: LeaseStore,
    outcome: str,
) -> None:
    lease = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    assert lease is not None
    clock.advance(10)
    attempted = threading.Event()
    worker_thread: list[int] = []

    def before_execute(connection, cursor, statement, parameters, context, executemany):
        if threading.get_ident() in worker_thread and statement.startswith(
            "INSERT INTO scheduler_leases"
        ):
            attempted.set()

    def takeover():
        worker_thread.append(threading.get_ident())
        with database.transaction() as session:
            return store.acquire_in(
                session, "scheduler", "instance-b", ttl_seconds=TTL * 2,
            )

    event.listen(database.engine, "before_cursor_execute", before_execute)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with database.session() as blocker:
                blocker.execute(update(SchedulerLeaseModel).where(
                    SchedulerLeaseModel.name == "scheduler",
                ).values(version=SchedulerLeaseModel.version))
                pending = pool.submit(takeover)
                try:
                    assert attempted.wait(timeout=10)
                    clock.advance(1 if outcome == "released" else TTL)
                    if outcome == "released":
                        assert store.release_in(
                            blocker, "scheduler", "instance-a", version=lease.version,
                        )
                    blocker.commit()
                finally:
                    blocker.rollback()
            taken = pending.result(timeout=10)
    finally:
        event.remove(database.engine, "before_cursor_execute", before_execute)

    assert taken is not None
    assert taken.owner_id == "instance-b"
    assert taken.version == lease.version + 1
    assert taken.heartbeat_at == clock.value
    assert taken.expires_at == clock.value + timedelta(seconds=TTL * 2)
    assert store.renew("scheduler", "instance-a", version=lease.version, ttl_seconds=TTL) is None
    assert not store.release("scheduler", "instance-a", version=lease.version)


@pytest.mark.parametrize("dialect", [sqlite_dialect.dialect(), postgresql_dialect.dialect()])
def test_database_clock_uses_wall_time_sql_without_postgresql_runtime(dialect) -> None:
    session = Mock()
    session.get_bind.return_value.dialect = dialect
    session.scalar.return_value = NOW
    assert DatabaseClock().now(session) == NOW
    statement = session.scalar.call_args.args[0]
    sql = str(statement.compile(dialect=dialect))
    if dialect.name == "postgresql":
        assert "clock_timestamp()" in sql
        assert "now()" not in sql
    else:
        assert "CURRENT_TIMESTAMP" in sql


def test_insert_if_absent_postgresql_uses_returning_and_ignores_negative_rowcount(
    database: Database,
) -> None:
    store = LeaseStore(database, clock=FixedClock())
    pg = postgresql_dialect.dialect()
    session = Mock()
    session.get_bind.return_value.dialect = pg
    session.scalar.side_effect = ["scheduler", None]
    session.execute.return_value.rowcount = -1

    inserted = store._insert_if_absent(
        session,
        name="scheduler",
        owner_id="instance-a",
        now=NOW,
        expires_at=NOW + timedelta(seconds=TTL),
    )
    conflicted = store._insert_if_absent(
        session,
        name="scheduler",
        owner_id="instance-b",
        now=NOW,
        expires_at=NOW + timedelta(seconds=TTL),
    )

    assert inserted is True
    assert conflicted is False
    session.execute.assert_not_called()
    statement = session.scalar.call_args_list[0].args[0]
    sql = str(statement.compile(dialect=pg))
    assert "ON CONFLICT (name) DO NOTHING" in sql
    assert "RETURNING scheduler_leases.name" in sql


def test_default_clock_reads_database_time(database: Database) -> None:
    store = LeaseStore(database)
    before = datetime.now(timezone.utc)
    lease = store.acquire("scheduler", "instance-a", ttl_seconds=TTL)
    after = datetime.now(timezone.utc)

    assert lease is not None
    assert before - timedelta(seconds=2) <= lease.heartbeat_at <= after + timedelta(
        seconds=2
    )
    assert lease.expires_at - lease.heartbeat_at == timedelta(seconds=TTL)


def test_concurrent_acquisition_has_exactly_one_winner(database: Database) -> None:
    workers = 8
    barrier = threading.Barrier(workers)

    def attempt(index: int):
        store = LeaseStore(database, clock=FixedClock())
        barrier.wait(timeout=10)
        return store.acquire("scheduler", f"instance-{index}", ttl_seconds=TTL)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(attempt, range(workers)))

    winners = [lease for lease in results if lease is not None]
    assert len(winners) == 1
    winner = winners[0]
    assert winner.version == 1

    with database.session() as session:
        final = LeaseStore(database, clock=FixedClock()).get_in(session, "scheduler")
    assert final is not None
    assert final.owner_id == winner.owner_id
    assert final.version == 1


def _alembic(env: dict[str, str], *arguments: str) -> subprocess.CompletedProcess[str]:
    backend = Path(__file__).resolve().parents[1]
    return subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=backend,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_migration_upgrade_preserves_legacy_rows_and_adds_fencing(
    tmp_path: Path,
) -> None:
    database_path = (tmp_path / "migration-leases.db").as_posix()
    env = {
        **os.environ,
        "RESQNET_DATABASE_URL": "sqlite:///" + database_path,
        "RESQNET_ENV": "test",
        "RESQNET_TOKEN_SECRET": "migration-test-secret",
    }

    baseline = _alembic(env, "upgrade", "20261103_0007")
    assert baseline.returncode == 0, baseline.stderr

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            """
            INSERT INTO refresh_jobs (
                id, status, trigger, requested_providers, providers, totals,
                active_key, requested_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "11111111-1111-1111-1111-111111111111",
                "succeeded",
                "manual",
                "[]",
                "[]",
                "{}",
                None,
                "2026-11-05 00:00:00.000000",
                "2026-11-05 00:00:00.000000",
                "2026-11-05 00:00:00.000000",
            ),
        )
        connection.commit()

    upgrade = _alembic(env, "upgrade", "20261106_0008")
    assert upgrade.returncode == 0, upgrade.stderr

    with sqlite3.connect(database_path) as connection:
        revision = connection.execute(
            "SELECT version_num FROM alembic_version"
        ).fetchone()[0]
        job_columns = {
            row[1]: row for row in connection.execute("PRAGMA table_info(refresh_jobs)")
        }
        indexes = {
            row[1]: row for row in connection.execute("PRAGMA index_list(refresh_jobs)")
        }
        index_columns = [
            row[2]
            for row in connection.execute(
                "PRAGMA index_info(ix_refresh_jobs_trigger_requested_at)"
            )
        ]
        lease_columns = {
            row[1]: row
            for row in connection.execute("PRAGMA table_info(scheduler_leases)")
        }
        legacy = connection.execute(
            """
            SELECT status, trigger, owner_kind, owner_id, owner_epoch, scheduler_epoch
              FROM refresh_jobs WHERE id = ?
            """,
            ("11111111-1111-1111-1111-111111111111",),
        ).fetchone()
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]

    assert revision == "20261106_0008"
    for column in ("owner_kind", "owner_id", "owner_epoch", "scheduler_epoch"):
        assert column in job_columns
        assert job_columns[column][3] == 0  # nullable
    assert "ix_refresh_jobs_trigger_requested_at" in indexes
    assert index_columns == ["trigger", "requested_at"]

    assert set(lease_columns) == {
        "name",
        "owner_id",
        "acquired_at",
        "heartbeat_at",
        "expires_at",
        "version",
    }
    assert lease_columns["version"][3] == 1  # NOT NULL
    assert lease_columns["version"][4] == "1"  # server default

    assert legacy == ("succeeded", "manual", None, None, None, None)
    assert integrity == "ok"

    # Confirm that upgrading from 20261106_0008 to current head succeeds cleanly
    upgrade_head = _alembic(env, "upgrade", "head")
    assert upgrade_head.returncode == 0, upgrade_head.stderr
    with sqlite3.connect(database_path) as connection:
        head_rev = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        integrity_head = connection.execute("PRAGMA integrity_check").fetchone()[0]
    assert integrity_head == "ok"
    assert head_rev is not None
