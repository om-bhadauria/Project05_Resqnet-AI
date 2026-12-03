"""Scheduler lease storage and job-fence primitives.

Phase 3A.7.1 implements the database half of the revision-4 scheduler design:
atomic acquire, renew, release, and expired-takeover operations over
``scheduler_leases``, plus the ownership predicates that bind a
``refresh_jobs`` row to the lease epochs that created it.

Lease ``version`` is the fencing epoch. It increments only when ownership
changes and never on a same-owner renewal, so a job keeps a stable epoch for
its lifetime while its owner heartbeats. Every time decision is anchored to
the database clock, not the process clock.

This module deliberately contains no heartbeat thread, scheduler loop,
recovery path, job creation, or provider execution. Those compose these
primitives.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Protocol

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session, SessionTransaction
from sqlalchemy.sql.elements import ColumnElement

from app.core.database import Database
from app.core.models import RefreshJobModel, SchedulerLeaseModel
from app.core.timeutil import ensure_utc


SCHEDULER_LEASE_NAME = "scheduler"
INSTANCE_LEASE_PREFIX = "instance:"

GUARD_NOT_LEADER = "not_leader"
GUARD_NOT_ALIVE = "not_alive"


def instance_lease_name(instance_id: str) -> str:
    """Return the liveness lease row name for one instance."""

    return f"{INSTANCE_LEASE_PREFIX}{instance_id}"


class LeaseClock(Protocol):
    """Supplies the current database time for lease decisions."""

    def now(self, session: Session) -> datetime:
        ...  # pragma: no cover - protocol definition


class DatabaseClock:
    """Read a wall-clock timestamp from the database connection.

    SQLite returns UTC at one-second precision. PostgreSQL must use
    ``clock_timestamp()``, rather than transaction-stable ``now()``, because a
    lease decision may wait on a row lock after its surrounding transaction has
    begun. Both values are normalized to aware UTC. Expiry arithmetic is
    anchored to this value, so host clock skew cannot extend or shorten a
    lease.
    """

    def now(self, session: Session) -> datetime:
        if session.get_bind().dialect.name == "postgresql":
            statement = select(func.clock_timestamp())
        else:
            statement = select(func.current_timestamp())
        value = session.scalar(statement)
        if value is None:  # pragma: no cover - both supported dialects return a value
            raise RuntimeError("The database did not return a current timestamp.")
        return ensure_utc(value)


@dataclass(frozen=True)
class Lease:
    """An immutable snapshot of one lease row."""

    name: str
    owner_id: str
    version: int
    acquired_at: datetime
    heartbeat_at: datetime
    expires_at: datetime

    def is_live(self, now: datetime) -> bool:
        return ensure_utc(self.expires_at) > ensure_utc(now)

    @classmethod
    def _from_row(cls, row: SchedulerLeaseModel) -> "Lease":
        return cls(
            name=row.name,
            owner_id=row.owner_id,
            version=row.version,
            acquired_at=ensure_utc(row.acquired_at),
            heartbeat_at=ensure_utc(row.heartbeat_at),
            expires_at=ensure_utc(row.expires_at),
        )


def _require_ttl(ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive")


def _affected_rows(result: CursorResult) -> int:
    # A driver that cannot report affected rows must not be interpreted as
    # "zero rows" or "one row": either guess could silently grant or deny a
    # lease. Fail loudly instead.
    count = result.rowcount
    if count is None or count < 0:
        raise RuntimeError("The database did not report affected lease rows.")
    return count


class LeaseStore:
    """Atomic lease operations over ``scheduler_leases``.

    The public methods own a short transaction. The ``*_in`` methods run on a
    caller-supplied session and never commit, so a scheduled job write can
    combine its two guards, the job mutation, and a due-time advance in one
    transaction.
    """

    def __init__(self, database: Database, *, clock: LeaseClock | None = None) -> None:
        self._database = database
        self._clock = clock or DatabaseClock()

    def now(self) -> datetime:
        with self._database.session() as session:
            return self.now_in(session)

    def now_in(self, session: Session) -> datetime:
        return self._clock.now(session)

    def get(self, name: str) -> Lease | None:
        with self._database.session() as session:
            return self.get_in(session, name)

    def get_in(self, session: Session, name: str) -> Lease | None:
        row = session.get(SchedulerLeaseModel, name, populate_existing=True)
        return Lease._from_row(row) if row is not None else None

    def acquire(
        self,
        name: str,
        owner_id: str,
        *,
        ttl_seconds: int,
    ) -> Lease | None:
        with self._database.transaction() as session:
            return self.acquire_in(
                session,
                name,
                owner_id,
                ttl_seconds=ttl_seconds,
            )

    def acquire_in(
        self,
        session: Session,
        name: str,
        owner_id: str,
        *,
        ttl_seconds: int,
    ) -> Lease | None:
        """Create the row, or take over an expired one.

        Returns the new ticket only when this call created or took over the
        row. A live lease, including one this owner already holds, returns
        ``None`` because acquisition is not renewal; use :meth:`renew_in` to
        extend a live lease.
        """

        _require_ttl(ttl_seconds)
        now = self._clock.now(session)
        expires_at = now + timedelta(seconds=ttl_seconds)

        if self._insert_if_absent(
            session,
            name=name,
            owner_id=owner_id,
            now=now,
            expires_at=expires_at,
        ):
            return self.get_in(session, name)

        now = self._lock_existing_and_now(session, name)
        if now is None:
            return None
        expires_at = now + timedelta(seconds=ttl_seconds)
        result = session.execute(
            update(SchedulerLeaseModel)
            .where(
                SchedulerLeaseModel.name == name,
                SchedulerLeaseModel.expires_at <= now,
            )
            .values(
                owner_id=owner_id,
                acquired_at=now,
                heartbeat_at=now,
                expires_at=expires_at,
                version=SchedulerLeaseModel.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        if _affected_rows(result) != 1:
            return None
        return self.get_in(session, name)

    def renew(
        self,
        name: str,
        owner_id: str,
        *,
        version: int,
        ttl_seconds: int,
    ) -> Lease | None:
        with self._database.transaction() as session:
            return self.renew_in(
                session,
                name,
                owner_id,
                version=version,
                ttl_seconds=ttl_seconds,
            )

    def renew_in(
        self,
        session: Session,
        name: str,
        owner_id: str,
        *,
        version: int,
        ttl_seconds: int,
    ) -> Lease | None:
        """Extend a live lease owned at ``version``.

        ``version`` is unchanged. An expired lease is never revived here; if
        nobody took it over it must be re-acquired, which increments the
        epoch and fences work created under the previous one.
        """

        _require_ttl(ttl_seconds)
        now = self._lock_existing_and_now(session, name)
        if now is None:
            return None
        result = session.execute(
            update(SchedulerLeaseModel)
            .where(
                SchedulerLeaseModel.name == name,
                SchedulerLeaseModel.owner_id == owner_id,
                SchedulerLeaseModel.version == version,
                SchedulerLeaseModel.expires_at > now,
            )
            .values(
                heartbeat_at=now,
                expires_at=now + timedelta(seconds=ttl_seconds),
            )
            .execution_options(synchronize_session=False)
        )
        if _affected_rows(result) != 1:
            return None
        return self.get_in(session, name)

    def release(
        self,
        name: str,
        owner_id: str,
        *,
        version: int,
    ) -> bool:
        """Release the lease while preserving its fencing epoch."""

        with self._database.transaction() as session:
            return self.release_in(
                session,
                name,
                owner_id,
                version=version,
            )

    def release_in(
        self,
        session: Session,
        name: str,
        owner_id: str,
        *,
        version: int,
    ) -> bool:
        """Make the row immediately takeover-able without losing its epoch.

        The row is retained so ``version`` continues to increase across
        release/re-acquire cycles; only ``expires_at`` moves to the database
        clock. ``owner_id``, ``acquired_at``, and ``heartbeat_at`` remain as
        the historical record. A newer owner's row carries a different version
        and is never touched.
        """

        now = self._lock_existing_and_now(session, name)
        if now is None:
            return False
        result = session.execute(
            update(SchedulerLeaseModel)
            .where(
                SchedulerLeaseModel.name == name,
                SchedulerLeaseModel.owner_id == owner_id,
                SchedulerLeaseModel.version == version,
            )
            .values(expires_at=now)
            .execution_options(synchronize_session=False)
        )
        return _affected_rows(result) == 1

    def _insert_if_absent(
        self,
        session: Session,
        *,
        name: str,
        owner_id: str,
        now: datetime,
        expires_at: datetime,
    ) -> bool:
        values = {
            "name": name,
            "owner_id": owner_id,
            "acquired_at": now,
            "heartbeat_at": now,
            "expires_at": expires_at,
            "version": 1,
        }
        dialect = session.get_bind().dialect.name
        if dialect == "sqlite":
            statement = (
                sqlite_insert(SchedulerLeaseModel)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["name"])
            )
            return _affected_rows(session.execute(statement)) == 1
        elif dialect == "postgresql":
            statement = (
                postgresql_insert(SchedulerLeaseModel)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["name"])
                .returning(SchedulerLeaseModel.name)
            )
            return session.scalar(statement) is not None
        else:  # pragma: no cover - only the two supported dialects reach here
            raise RuntimeError(
                f"Unsupported database dialect for scheduler leases: {dialect}"
            )

    def _lock_existing_and_now(self, session: Session, name: str) -> datetime | None:
        """Serialize an existing-row decision before sampling the clock.

        Sampling time before a blocking update permits a waiting renewal to use
        a stale value after another transaction releases or expires the lease.
        PostgreSQL row locking and SQLite's no-op write both establish the
        serialization point first. The subsequent clock read and decision stay
        in the same transaction.
        """

        dialect = session.get_bind().dialect.name
        if dialect == "postgresql":
            row = session.scalar(
                select(SchedulerLeaseModel.name)
                .where(SchedulerLeaseModel.name == name)
                .with_for_update()
            )
            if row is None:
                return None
        elif dialect == "sqlite":
            result = session.execute(
                update(SchedulerLeaseModel)
                .where(SchedulerLeaseModel.name == name)
                .values(version=SchedulerLeaseModel.version)
                .execution_options(synchronize_session=False)
            )
            if _affected_rows(result) != 1:
                return None
        else:  # pragma: no cover - only the two supported dialects reach here
            raise RuntimeError(
                f"Unsupported database dialect for scheduler leases: {dialect}"
            )
        return self._clock.now(session)


class JobKind(str, Enum):
    MANUAL = "manual"
    SCHEDULED = "scheduled"


def _normalized_kind(kind: JobKind | str) -> JobKind:
    if isinstance(kind, JobKind):
        return kind
    try:
        return JobKind(kind)
    except ValueError as exc:
        raise ValueError(f"Unknown job kind: {kind!r}") from exc


@dataclass(frozen=True)
class JobFence:
    """The recorded identity of a job row's creator.

    ``owner_epoch`` is the instance liveness ``version`` at creation for both
    kinds. ``scheduler_epoch`` is the leader ``version`` and exists only for
    scheduled jobs. This object describes what is stored on the row; the live
    authorities are represented by :class:`WriteAuthority`.
    """

    kind: JobKind
    owner_id: str
    owner_epoch: int
    scheduler_epoch: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _normalized_kind(self.kind))
        if self.kind is JobKind.MANUAL and self.scheduler_epoch is not None:
            raise ValueError("A manual job fence cannot carry a scheduler epoch.")
        if self.kind is JobKind.SCHEDULED and self.scheduler_epoch is None:
            raise ValueError("A scheduled job fence requires a scheduler epoch.")
        if self.owner_epoch < 1:
            raise ValueError("owner_epoch must be a positive lease version.")
        if self.scheduler_epoch is not None and self.scheduler_epoch < 1:
            raise ValueError("scheduler_epoch must be a positive lease version.")

    @classmethod
    def manual(cls, *, owner_id: str, owner_epoch: int) -> "JobFence":
        return cls(
            kind=JobKind.MANUAL,
            owner_id=owner_id,
            owner_epoch=owner_epoch,
        )

    @classmethod
    def scheduled(
        cls,
        *,
        owner_id: str,
        owner_epoch: int,
        scheduler_epoch: int,
    ) -> "JobFence":
        return cls(
            kind=JobKind.SCHEDULED,
            owner_id=owner_id,
            owner_epoch=owner_epoch,
            scheduler_epoch=scheduler_epoch,
        )

    def job_predicates(self) -> tuple[ColumnElement[bool], ...]:
        """Return the ownership clauses a job mutation must include.

        The caller still layers the operation's own clauses: ``active_key``,
        the expected statuses, and the ``updated_at`` compare-and-swap.
        """

        clauses: list[ColumnElement[bool]] = [
            RefreshJobModel.owner_kind == self.kind.value,
            RefreshJobModel.owner_id == self.owner_id,
            RefreshJobModel.owner_epoch == self.owner_epoch,
        ]
        if self.kind is JobKind.SCHEDULED:
            clauses.append(RefreshJobModel.scheduler_epoch == self.scheduler_epoch)
        else:
            clauses.append(RefreshJobModel.scheduler_epoch.is_(None))
        return tuple(clauses)


@dataclass(frozen=True)
class LeaseGuard:
    """One live authority a writer must present."""

    name: str
    owner_id: str
    version: int


@dataclass(frozen=True)
class GuardResult:
    """The outcome of renewing a writer's full guard set."""

    ok: bool
    failure: str | None = None

    @classmethod
    def allowed(cls) -> "GuardResult":
        return cls(ok=True)

    @classmethod
    def denied(cls, failure: str) -> "GuardResult":
        return cls(ok=False, failure=failure)


@dataclass(frozen=True)
class WriteAuthority:
    """The live lease epochs the *writer* currently holds.

    A manual writer holds one authority: its instance liveness lease. A
    scheduled writer holds two: the scheduler leader lease and the instance
    liveness lease. These are the guards; the job row's recorded epochs are a
    separate :class:`JobFence`, and both sides must match for a write to apply.
    """

    kind: JobKind
    instance_id: str
    liveness_epoch: int
    scheduler_epoch: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", _normalized_kind(self.kind))
        if self.kind is JobKind.MANUAL and self.scheduler_epoch is not None:
            raise ValueError("A manual writer has no scheduler authority.")
        if self.kind is JobKind.SCHEDULED and self.scheduler_epoch is None:
            raise ValueError("A scheduled writer requires a scheduler epoch.")
        if self.liveness_epoch < 1:
            raise ValueError("liveness_epoch must be a positive lease version.")
        if self.scheduler_epoch is not None and self.scheduler_epoch < 1:
            raise ValueError("scheduler_epoch must be a positive lease version.")
        if not self.instance_id.strip():
            raise ValueError("instance_id must not be blank.")

    @classmethod
    def manual(cls, *, instance_id: str, liveness_epoch: int) -> "WriteAuthority":
        return cls(
            kind=JobKind.MANUAL,
            instance_id=instance_id,
            liveness_epoch=liveness_epoch,
        )

    @classmethod
    def scheduled(
        cls,
        *,
        instance_id: str,
        liveness_epoch: int,
        scheduler_epoch: int,
    ) -> "WriteAuthority":
        return cls(
            kind=JobKind.SCHEDULED,
            instance_id=instance_id,
            liveness_epoch=liveness_epoch,
            scheduler_epoch=scheduler_epoch,
        )

    def guards(self) -> tuple[LeaseGuard, ...]:
        liveness = LeaseGuard(
            name=instance_lease_name(self.instance_id),
            owner_id=self.instance_id,
            version=self.liveness_epoch,
        )
        if self.kind is JobKind.MANUAL:
            return (liveness,)
        scheduler_epoch = self.scheduler_epoch
        if scheduler_epoch is None:  # pragma: no cover - __post_init__ invariant
            raise RuntimeError("A scheduled writer has no scheduler epoch.")
        return (
            LeaseGuard(
                name=SCHEDULER_LEASE_NAME,
                owner_id=self.instance_id,
                version=scheduler_epoch,
            ),
            liveness,
        )

    def renew_guards_in(
        self,
        store: LeaseStore,
        session: Session,
        *,
        liveness_ttl_seconds: int,
        scheduler_ttl_seconds: int | None = None,
    ) -> GuardResult:
        """Renew the guards this writer's kind requires, all-or-nothing.

        A scheduled writer's two renewals run inside a savepoint. A denial
        rolls that savepoint back, so no partial renewal survives and the
        caller does not need to undo anything; the caller's outer transaction
        and any unrelated work already staged in it are untouched. A
        successful renewal releases the savepoint into the caller's
        transaction without committing it. The leader guard runs first, so a
        stale leader is reported as ``not_leader`` even when liveness is also
        gone.
        """

        if self.kind is JobKind.MANUAL:
            if (
                store.renew_in(
                    session,
                    instance_lease_name(self.instance_id),
                    self.instance_id,
                    version=self.liveness_epoch,
                    ttl_seconds=liveness_ttl_seconds,
                )
                is None
            ):
                return GuardResult.denied(GUARD_NOT_ALIVE)
            return GuardResult.allowed()

        if scheduler_ttl_seconds is None:
            raise ValueError("A scheduled authority requires scheduler_ttl_seconds.")
        scheduler_epoch = self.scheduler_epoch
        if scheduler_epoch is None:  # pragma: no cover - __post_init__
            raise RuntimeError("A scheduled writer has no scheduler epoch.")

        if session.get_bind().dialect.name == "sqlite":
            connection = session.connection()
            dbapi_connection = connection.connection.driver_connection
            if not dbapi_connection.in_transaction:
                # SQLite legacy mode can otherwise commit on SAVEPOINT release.
                connection.exec_driver_sql("BEGIN")

        savepoint: SessionTransaction = session.begin_nested()
        try:
            if (
                store.renew_in(
                    session,
                    SCHEDULER_LEASE_NAME,
                    self.instance_id,
                    version=scheduler_epoch,
                    ttl_seconds=scheduler_ttl_seconds,
                )
                is None
            ):
                savepoint.rollback()
                return GuardResult.denied(GUARD_NOT_LEADER)

            if (
                store.renew_in(
                    session,
                    instance_lease_name(self.instance_id),
                    self.instance_id,
                    version=self.liveness_epoch,
                    ttl_seconds=liveness_ttl_seconds,
                )
                is None
            ):
                savepoint.rollback()
                return GuardResult.denied(GUARD_NOT_ALIVE)
        except BaseException:
            savepoint.rollback()
            raise

        savepoint.commit()
        return GuardResult.allowed()


__all__ = [
    "DatabaseClock",
    "GUARD_NOT_ALIVE",
    "GUARD_NOT_LEADER",
    "GuardResult",
    "INSTANCE_LEASE_PREFIX",
    "JobFence",
    "JobKind",
    "Lease",
    "LeaseClock",
    "LeaseGuard",
    "LeaseStore",
    "SCHEDULER_LEASE_NAME",
    "WriteAuthority",
    "instance_lease_name",
]
