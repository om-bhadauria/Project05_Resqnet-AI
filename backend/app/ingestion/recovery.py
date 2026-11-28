"""Evidence-based refresh-job recovery, without lifecycle or scheduling wiring."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from sqlalchemy import String, and_, case, func, literal, not_, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased
from sqlalchemy.sql.elements import ColumnElement

from app.core.database import Database, TransactionCommitError, commit_or_raise
from app.core.models import AuditEventModel, RefreshJobModel, SchedulerLeaseModel
from app.core.timeutil import utc_timestamp
from app.ingestion.leasing import (
    INSTANCE_LEASE_PREFIX,
    SCHEDULER_LEASE_NAME,
    DatabaseClock,
    JobKind,
    LeaseClock,
    _affected_rows,
    instance_lease_name,
)
from app.ingestion.refresh import (
    ACTIVE_STATUSES,
    AUDIT_ENTITY_TYPE,
    AUDIT_REQUESTED_ACTION,
    _outcome_audit,
    totals_for,
)
from app.sources.schemas import SourceErrorCategory


RECOVERY_ERROR_DETAIL = "refresh job was interrupted by a server restart"
RECOVERY_PROVIDER_DETAIL = "provider did not finish before the server restarted"
INTERRUPTED_STATUS = "interrupted"


@dataclass(frozen=True)
class RecoveryPolicy:
    recovery_grace_seconds: int = 180
    legacy_recovery_grace_seconds: int = 300
    batch_limit: int = 50

    def __post_init__(self) -> None:
        for name in ("recovery_grace_seconds", "legacy_recovery_grace_seconds"):
            if not 60 <= getattr(self, name) <= 3600:
                raise ValueError(f"{name} must be between 60 and 3600 seconds.")
        if self.legacy_recovery_grace_seconds < self.recovery_grace_seconds:
            raise ValueError("Legacy recovery grace cannot be shorter than recovery grace.")
        if not 1 <= self.batch_limit <= 500:
            raise ValueError("batch_limit must be between 1 and 500.")


class JobShape(str, Enum):
    LEGACY = "legacy"
    MANUAL = "manual"
    SCHEDULED = "scheduled"
    UNRECOGNIZED = "unrecognized"


def classify_shape(
    *,
    owner_kind: str | None,
    owner_id: str | None,
    owner_epoch: int | None,
    scheduler_epoch: int | None,
) -> JobShape:
    if all(value is None for value in (owner_kind, owner_id, owner_epoch, scheduler_epoch)):
        return JobShape.LEGACY
    if owner_id is None or owner_epoch is None:
        return JobShape.UNRECOGNIZED
    if owner_kind == JobKind.MANUAL.value and scheduler_epoch is None:
        return JobShape.MANUAL
    if owner_kind == JobKind.SCHEDULED.value:
        return JobShape.SCHEDULED
    return JobShape.UNRECOGNIZED


def _legacy_shape() -> ColumnElement[bool]:
    return and_(
        RefreshJobModel.owner_kind.is_(None),
        RefreshJobModel.owner_id.is_(None),
        RefreshJobModel.owner_epoch.is_(None),
        RefreshJobModel.scheduler_epoch.is_(None),
    )


def _manual_shape() -> ColumnElement[bool]:
    return and_(
        RefreshJobModel.owner_kind == JobKind.MANUAL.value,
        RefreshJobModel.owner_id.is_not(None),
        RefreshJobModel.owner_epoch.is_not(None),
        RefreshJobModel.scheduler_epoch.is_(None),
    )


def _scheduled_shape() -> ColumnElement[bool]:
    return and_(
        RefreshJobModel.owner_kind == JobKind.SCHEDULED.value,
        RefreshJobModel.owner_id.is_not(None),
        RefreshJobModel.owner_epoch.is_not(None),
    )


def _heartbeat_stale(cutoff: datetime) -> ColumnElement[bool]:
    # A new row without a heartbeat must still receive its full grace period.
    return func.coalesce(RefreshJobModel.heartbeat_at, RefreshJobModel.requested_at) <= cutoff


def _liveness_dead(now: datetime) -> ColumnElement[bool]:
    lease = aliased(SchedulerLeaseModel)
    live = select(lease.name).where(
        lease.name == literal(INSTANCE_LEASE_PREFIX, String) + RefreshJobModel.owner_id,
        lease.owner_id == RefreshJobModel.owner_id,
        lease.version == RefreshJobModel.owner_epoch,
        lease.expires_at > now,
    ).correlate(RefreshJobModel)
    return not_(live.exists())


def _leader_term_dead(now: datetime) -> ColumnElement[bool]:
    lease = aliased(SchedulerLeaseModel)
    live = select(lease.name).where(
        lease.name == SCHEDULER_LEASE_NAME,
        lease.owner_id == RefreshJobModel.owner_id,
        lease.version == RefreshJobModel.scheduler_epoch,
        lease.expires_at > now,
    ).correlate(RefreshJobModel)
    return and_(RefreshJobModel.scheduler_epoch.is_not(None), not_(live.exists()))


def _owner_cannot_write(now: datetime) -> ColumnElement[bool]:
    return or_(
        and_(_manual_shape(), _liveness_dead(now)),
        and_(_scheduled_shape(), or_(_liveness_dead(now), _leader_term_dead(now))),
    )


def recovery_predicate(
    *, now: datetime, cutoff: datetime, legacy_cutoff: datetime
) -> ColumnElement[bool]:
    return or_(
        and_(_legacy_shape(), _heartbeat_stale(legacy_cutoff)),
        and_(_heartbeat_stale(cutoff), _owner_cannot_write(now)),
    )


def normalize_unfinished_providers(
    providers: Sequence[dict[str, Any]] | None,
    *, now: datetime, detail: str,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for provider in providers or []:
        item = dict(provider)
        if item.get("status") in {"pending", "running"}:
            item.update(
                status="failed",
                error_category=SourceErrorCategory.unknown.value,
                error_detail=detail,
                finished_at=item.get("finished_at") or utc_timestamp(now),
            )
        normalized.append(item)
    return normalized


class RecoveryOutcome(str, Enum):
    RECOVERED = "recovered"
    NOT_FOUND = "not_found"
    NOT_ACTIVE = "not_active"
    SKIPPED_UNRECOGNIZED = "skipped_unrecognized"
    SKIPPED_LIVE_OWNER = "skipped_live_owner"
    SKIPPED_FRESH_HEARTBEAT = "skipped_fresh_heartbeat"
    NOT_CLAIMED = "not_claimed"
    STORAGE_ERROR = "storage_error"


@dataclass(frozen=True)
class RecoveryCandidate:
    job_id: str
    status: str
    has_active_key: bool
    shape: JobShape
    owner_id: str | None
    heartbeat_stale: bool
    owner_cannot_write: bool
    recoverable: bool
    observed_updated_at: datetime
    providers: tuple[dict[str, Any], ...]

    @property
    def active(self) -> bool:
        return self.has_active_key and self.status in ACTIVE_STATUSES


@dataclass(frozen=True)
class RecoverySweepResult:
    outcomes: tuple[tuple[str, RecoveryOutcome], ...]

    @property
    def recovered(self) -> int:
        return sum(outcome is RecoveryOutcome.RECOVERED for _, outcome in self.outcomes)


def stage_outcome_audit(session: Session, job_id: str, now: datetime) -> None:
    job = session.get(RefreshJobModel, job_id, populate_existing=True)
    if job is None:
        raise RuntimeError("The updated job disappeared inside its transaction.")
    if job.owner_kind == JobKind.SCHEDULED.value or job.trigger == JobKind.SCHEDULED.value:
        return
    requested = session.scalars(
        select(AuditEventModel).where(
            AuditEventModel.entity_type == AUDIT_ENTITY_TYPE,
            AuditEventModel.entity_id == job_id,
            AuditEventModel.action == AUDIT_REQUESTED_ACTION,
        ).order_by(AuditEventModel.created_at.asc(), AuditEventModel.id.asc()).limit(1)
    ).first()
    if requested is not None:
        session.add(_outcome_audit(
            job, actor_user_id=requested.actor_user_id,
            organization_id=requested.organization_id, moment=now,
        ))


class RefreshJobRecovery:
    def __init__(
        self,
        database: Database,
        *,
        clock: LeaseClock | None = None,
        policy: RecoveryPolicy | None = None,
        commit: Callable[[Session], None] = commit_or_raise,
    ) -> None:
        self._database = database
        self._clock = clock or DatabaseClock()
        self._policy = policy or RecoveryPolicy()
        self._commit = commit

    def _cutoffs(self, now: datetime) -> tuple[datetime, datetime]:
        return (
            now - timedelta(seconds=self._policy.recovery_grace_seconds),
            now - timedelta(seconds=self._policy.legacy_recovery_grace_seconds),
        )

    def inspect(self, job_id: str) -> RecoveryCandidate | None:
        with self._database.session() as session:
            now = self._clock.now(session)
            cutoff, legacy_cutoff = self._cutoffs(now)
            stale = or_(
                and_(_legacy_shape(), _heartbeat_stale(legacy_cutoff)),
                and_(not_(_legacy_shape()), _heartbeat_stale(cutoff)),
            )
            row = session.execute(select(
                RefreshJobModel,
                stale.label("heartbeat_stale"),
                _owner_cannot_write(now).label("owner_cannot_write"),
                recovery_predicate(
                    now=now, cutoff=cutoff, legacy_cutoff=legacy_cutoff,
                ).label("recoverable"),
            ).where(RefreshJobModel.id == job_id)).one_or_none()
            if row is None:
                return None
            job: RefreshJobModel = row[0]
            return RecoveryCandidate(
                job_id=job.id, status=job.status, has_active_key=job.active_key is not None,
                shape=classify_shape(
                    owner_kind=job.owner_kind, owner_id=job.owner_id,
                    owner_epoch=job.owner_epoch, scheduler_epoch=job.scheduler_epoch,
                ),
                owner_id=job.owner_id,
                heartbeat_stale=bool(row.heartbeat_stale),
                owner_cannot_write=bool(row.owner_cannot_write),
                recoverable=bool(row.recoverable),
                observed_updated_at=job.updated_at,
                providers=tuple(dict(item) for item in (job.providers or [])),
            )

    def recover_job(self, job_id: str) -> RecoveryOutcome:
        try:
            candidate = self.inspect(job_id)
        except SQLAlchemyError:
            return RecoveryOutcome.STORAGE_ERROR
        if candidate is None:
            return RecoveryOutcome.NOT_FOUND
        skip = _skip_reason(candidate)
        return skip if skip is not None else self.recover_candidate(candidate)

    @staticmethod
    def _lock_owner_leases_in(session: Session, candidate: RecoveryCandidate) -> None:
        if session.get_bind().dialect.name != "postgresql" or candidate.owner_id is None:
            return
        names = [instance_lease_name(candidate.owner_id)]
        if candidate.shape is JobShape.SCHEDULED:
            names.insert(0, SCHEDULER_LEASE_NAME)
        # A PostgreSQL snapshot alone does not wait for an uncommitted renewal.
        session.execute(select(SchedulerLeaseModel.name).where(
            SchedulerLeaseModel.name.in_(names),
        ).order_by(case(
            (SchedulerLeaseModel.name == SCHEDULER_LEASE_NAME, 0), else_=1,
        )).with_for_update()).all()

    def recover_candidate(self, candidate: RecoveryCandidate) -> RecoveryOutcome:
        try:
            with self._database.session() as session:
                self._lock_owner_leases_in(session, candidate)
                now = self._clock.now(session)
                cutoff, legacy_cutoff = self._cutoffs(now)
                providers = normalize_unfinished_providers(
                    candidate.providers, now=now, detail=RECOVERY_PROVIDER_DETAIL,
                )
                result = session.execute(update(RefreshJobModel).where(
                    RefreshJobModel.id == candidate.job_id,
                    RefreshJobModel.active_key.is_not(None),
                    RefreshJobModel.status.in_(tuple(ACTIVE_STATUSES)),
                    RefreshJobModel.updated_at == candidate.observed_updated_at,
                    recovery_predicate(now=now, cutoff=cutoff, legacy_cutoff=legacy_cutoff),
                ).values(
                    status=INTERRUPTED_STATUS, active_key=None,
                    providers=providers, totals=totals_for(providers),
                    finished_at=now, heartbeat_at=now, updated_at=now,
                    error_category=SourceErrorCategory.unknown.value,
                    error_detail=RECOVERY_ERROR_DETAIL,
                ).execution_options(synchronize_session=False))
                if _affected_rows(result) != 1:
                    session.rollback()
                    return RecoveryOutcome.NOT_CLAIMED
                stage_outcome_audit(session, candidate.job_id, now)
                self._commit(session)
            return RecoveryOutcome.RECOVERED
        except (TransactionCommitError, SQLAlchemyError):
            return RecoveryOutcome.STORAGE_ERROR

    def sweep(self) -> RecoverySweepResult:
        with self._database.session() as session:
            job_ids = session.scalars(select(RefreshJobModel.id).where(or_(
                RefreshJobModel.active_key.is_not(None),
                RefreshJobModel.status.in_(tuple(ACTIVE_STATUSES)),
            )).order_by(
                RefreshJobModel.requested_at.asc(), RefreshJobModel.id.asc(),
            ).limit(self._policy.batch_limit)).all()
        return RecoverySweepResult(tuple((job_id, self.recover_job(job_id)) for job_id in job_ids))


def _skip_reason(candidate: RecoveryCandidate) -> RecoveryOutcome | None:
    if not candidate.active:
        if candidate.has_active_key or candidate.status in ACTIVE_STATUSES:
            return RecoveryOutcome.SKIPPED_UNRECOGNIZED
        return RecoveryOutcome.NOT_ACTIVE
    if candidate.recoverable:
        return None
    if candidate.shape is JobShape.UNRECOGNIZED:
        return RecoveryOutcome.SKIPPED_UNRECOGNIZED
    if candidate.shape is not JobShape.LEGACY and not candidate.owner_cannot_write:
        return RecoveryOutcome.SKIPPED_LIVE_OWNER
    return RecoveryOutcome.SKIPPED_FRESH_HEARTBEAT
