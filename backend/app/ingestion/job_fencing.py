"""Transaction-owning job fencing and one-shot scheduled self-abandon."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, aliased

from app.core.database import Database, commit_or_raise
from app.core.models import RefreshJobModel, SchedulerLeaseModel
from app.core.timeutil import ensure_utc
from app.ingestion.leasing import (
    GUARD_NOT_ALIVE,
    GUARD_NOT_LEADER,
    SCHEDULER_LEASE_NAME,
    JobFence,
    JobKind,
    LeaseStore,
    WriteAuthority,
    _affected_rows,
    instance_lease_name,
)
from app.ingestion.recovery import (
    INTERRUPTED_STATUS,
    normalize_unfinished_providers,
    stage_outcome_audit,
)
from app.ingestion.refresh import ACTIVE_KEY, ACTIVE_STATUSES, TERMINAL_STATUSES, totals_for
from app.sources.schemas import SourceErrorCategory


ABANDON_ERROR_DETAIL = "refresh job abandoned after scheduler leadership loss"
ABANDON_PROVIDER_DETAIL = "provider did not finish before scheduler leadership was lost"
FENCE_MISMATCH = "fence_mismatch"

WRITABLE_JOB_COLUMNS = frozenset({
    "status", "providers", "totals", "started_at", "finished_at",
    "cooldown_until", "error_category", "error_detail", "active_key",
})


class JobWriteStatus(str, Enum):
    APPLIED = "applied"
    FENCE_LOST = "fence_lost"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class JobWriteResult:
    status: JobWriteStatus
    guard_failure: str | None = None

    @property
    def applied(self) -> bool:
        return self.status is JobWriteStatus.APPLIED


def _validate_values(values: Mapping[str, Any]) -> None:
    unknown = set(values) - WRITABLE_JOB_COLUMNS
    if unknown:
        raise ValueError(f"Fenced job writes cannot set: {', '.join(sorted(unknown))}.")
    if "active_key" in values and values["active_key"] is not None:
        raise ValueError("A fenced write may only clear active_key.")
    status = values.get("status")
    clears_key = "active_key" in values
    if "status" in values and status not in ACTIVE_STATUSES | TERMINAL_STATUSES:
        raise ValueError(f"Unknown job status: {status!r}.")
    if status in TERMINAL_STATUSES and not clears_key:
        raise ValueError("A terminal status must clear active_key in the same write.")
    if clears_key and status not in TERMINAL_STATUSES:
        raise ValueError("active_key may only be cleared with a terminal status.")


def _authority_matches(authority: WriteAuthority, fence: JobFence) -> bool:
    return (
        authority.kind is fence.kind
        and authority.instance_id == fence.owner_id
        and authority.liveness_epoch == fence.owner_epoch
        and authority.scheduler_epoch == fence.scheduler_epoch
    )


def fenced_job_update(
    database: Database,
    store: LeaseStore,
    authority: WriteAuthority,
    fence: JobFence,
    job_id: str,
    *,
    expected_statuses: Collection[str],
    values: Mapping[str, Any],
    liveness_ttl_seconds: int,
    scheduler_ttl_seconds: int | None = None,
    observed_updated_at: datetime | None = None,
    commit: Callable[[Session], None] = commit_or_raise,
) -> JobWriteResult:
    expected = frozenset(expected_statuses)
    if not expected or not expected <= ACTIVE_STATUSES:
        raise ValueError("expected_statuses must be a non-empty subset of active statuses.")
    _validate_values(values)
    if observed_updated_at is None and (
        "providers" in values or "totals" in values or values.get("status") in TERMINAL_STATUSES
    ):
        raise ValueError("Read-modify-write and terminal writes require observed_updated_at.")
    if authority.kind is JobKind.SCHEDULED and scheduler_ttl_seconds is None:
        raise ValueError("A scheduled write requires scheduler_ttl_seconds.")
    if not _authority_matches(authority, fence):
        return JobWriteResult(JobWriteStatus.FENCE_LOST, FENCE_MISMATCH)

    with database.session() as session:
        for guard in authority.guards():
            is_leader = guard.name == SCHEDULER_LEASE_NAME
            ttl = scheduler_ttl_seconds if is_leader else liveness_ttl_seconds
            assert ttl is not None
            if store.renew_in(
                session, guard.name, guard.owner_id, version=guard.version, ttl_seconds=ttl,
            ) is None:
                session.rollback()
                return JobWriteResult(
                    JobWriteStatus.FENCE_LOST,
                    GUARD_NOT_LEADER if is_leader else GUARD_NOT_ALIVE,
                )

        job = session.get(RefreshJobModel, job_id)
        if job is None:
            session.rollback()
            return JobWriteResult(JobWriteStatus.NOT_FOUND)
        now = store.now_in(session)
        # Keep CAS distinct even when the database clock has one-second precision.
        updated_at = max(now, ensure_utc(job.updated_at) + timedelta(microseconds=1))
        predicates = [
            RefreshJobModel.id == job_id,
            *fence.job_predicates(),
            RefreshJobModel.active_key == ACTIVE_KEY,
            RefreshJobModel.status.in_(tuple(expected)),
        ]
        if observed_updated_at is not None:
            predicates.append(RefreshJobModel.updated_at == observed_updated_at)
        result = session.execute(update(RefreshJobModel).where(*predicates).values(
            **dict(values), heartbeat_at=now, updated_at=updated_at,
        ).execution_options(synchronize_session=False))
        if _affected_rows(result) != 1:
            session.rollback()
            return JobWriteResult(JobWriteStatus.FENCE_LOST)
        if values.get("status") in TERMINAL_STATUSES:
            stage_outcome_audit(session, job_id, now)
        commit(session)
    return JobWriteResult(JobWriteStatus.APPLIED)


class AbandonOutcome(str, Enum):
    ABANDONED = "abandoned"
    NOT_ALIVE = "not_alive"
    NOT_APPLIED = "not_applied"


def abandon_after_leadership_loss(
    database: Database,
    store: LeaseStore,
    fence: JobFence,
    job_id: str,
    *,
    observed_updated_at: datetime,
    liveness_ttl_seconds: int,
    commit: Callable[[Session], None] = commit_or_raise,
) -> AbandonOutcome:
    if fence.kind is not JobKind.SCHEDULED:
        raise ValueError("Self-abandon applies only to scheduled jobs.")
    with database.session() as session:
        if session.get_bind().dialect.name == "postgresql":
            session.execute(select(SchedulerLeaseModel.name).where(
                SchedulerLeaseModel.name == SCHEDULER_LEASE_NAME,
            ).with_for_update()).all()
        if store.renew_in(
            session, instance_lease_name(fence.owner_id), fence.owner_id,
            version=fence.owner_epoch, ttl_seconds=liveness_ttl_seconds,
        ) is None:
            session.rollback()
            return AbandonOutcome.NOT_ALIVE
        job = session.get(RefreshJobModel, job_id, populate_existing=True)
        if job is None:
            session.rollback()
            return AbandonOutcome.NOT_APPLIED
        now = store.now_in(session)
        providers = normalize_unfinished_providers(
            job.providers, now=now, detail=ABANDON_PROVIDER_DETAIL,
        )
        leader = aliased(SchedulerLeaseModel)
        term_live = select(leader.name).where(
            leader.name == SCHEDULER_LEASE_NAME,
            leader.owner_id == fence.owner_id,
            leader.version == fence.scheduler_epoch,
            leader.expires_at > now,
        )
        result = session.execute(update(RefreshJobModel).where(
            RefreshJobModel.id == job_id,
            *fence.job_predicates(),
            RefreshJobModel.active_key == ACTIVE_KEY,
            RefreshJobModel.status.in_(tuple(ACTIVE_STATUSES)),
            RefreshJobModel.updated_at == observed_updated_at,
            ~term_live.exists(),
        ).values(
            status=INTERRUPTED_STATUS, active_key=None,
            providers=providers, totals=totals_for(providers),
            finished_at=now, heartbeat_at=now, updated_at=now,
            error_category=SourceErrorCategory.unknown.value,
            error_detail=ABANDON_ERROR_DETAIL,
        ).execution_options(synchronize_session=False))
        if _affected_rows(result) != 1:
            session.rollback()
            return AbandonOutcome.NOT_APPLIED
        commit(session)
    return AbandonOutcome.ABANDONED
