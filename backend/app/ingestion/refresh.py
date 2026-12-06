"""Manual live-refresh job orchestration.

Phase 1C.2 Stage 1 exposes an explicit, operator-triggered refresh of the
already registered Phase 1B adapters. This module adds *job bookkeeping only*:
it does not parse provider documents, fetch feeds, or persist events itself.
Every provider run goes through the shared :class:`IngestionService`, so
idempotency, content hashing, deduplication, provider isolation, and health
counters keep their Phase 1B behaviour.

Deliberate limits:

* no scheduler, background polling, or automatic refresh;
* only the code-registered providers are accepted (strict allowlist);
* one active job at a time, enforced by a unique ``active_key`` column so the
  guard also holds across processes sharing one database;
* a bounded per-provider cooldown after a completed job;
* provider failures are isolated, but ownership loss stops the worker;
* startup recovery interrupts stale jobs only with unusable-owner evidence.

The executor is injectable. Tests use a recording executor to advance jobs
deterministically without threads or network access.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import math
import threading
from typing import Any, Literal, Protocol
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.database import Database, TransactionCommitError, commit_or_raise
from app.core.models import AuditEventModel, RefreshJobModel
from app.core.timeutil import ensure_utc, utc_timestamp
from app.ingestion.leasing import (
    GUARD_NOT_ALIVE,
    GUARD_NOT_LEADER,
    JobFence,
    JobKind,
    Lease,
    LeaseClock,
    LeaseStore,
    WriteAuthority,
    _affected_rows,
    instance_lease_name,
)
from app.ingestion.service import IngestionService, ProviderRunSummary
from app.sources.schemas import SourceErrorCategory


ACTIVE_KEY = "global"
ACTIVE_STATUSES = frozenset({"queued", "running"})
TERMINAL_STATUSES = frozenset({"succeeded", "partial", "failed", "interrupted"})
PROVIDER_PROGRESS_STATUSES = frozenset(
    {"pending", "running", "succeeded", "partial", "failed"}
)

logger = logging.getLogger("resqnet.refresh")

AUDIT_ENTITY_TYPE = "refresh_job"
AUDIT_REQUESTED_ACTION = "ingestion.refresh.requested"
AUDIT_COMPLETED_ACTION = "ingestion.refresh.completed"


@dataclass(frozen=True)
class RefreshActor:
    """Authenticated operator responsible for one manual refresh trigger.

    Only server-resolved identity is carried here; request headers and
    credentials never reach the job store or the audit trail.
    """

    user_id: str
    organization_id: str


def _requested_audit(
    job: RefreshJobModel,
    actor: RefreshActor | None,
    moment: datetime,
) -> AuditEventModel:
    return AuditEventModel(
        organization_id=actor.organization_id if actor is not None else None,
        actor_user_id=actor.user_id if actor is not None else None,
        action=AUDIT_REQUESTED_ACTION,
        entity_type=AUDIT_ENTITY_TYPE,
        entity_id=job.id,
        reason="Manual ingestion refresh requested",
        details={
            "trigger": job.trigger,
            "access_scope": "authenticated" if actor is not None else "public",
            "job_id": job.id,
            "requested_providers": ",".join(job.requested_providers or []),
        },
        created_at=moment,
    )


def _outcome_audit(
    job: RefreshJobModel,
    *,
    actor_user_id: str | None,
    organization_id: str | None,
    moment: datetime,
) -> AuditEventModel:
    totals = dict(job.totals or {})
    return AuditEventModel(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=AUDIT_COMPLETED_ACTION,
        entity_type=AUDIT_ENTITY_TYPE,
        entity_id=job.id,
        reason="Manual ingestion refresh finished",
        details={
            "trigger": job.trigger,
            "job_id": job.id,
            "requested_providers": ",".join(job.requested_providers or []),
            "outcome": job.status,
            "providers_completed": str(totals.get("providers_completed", 0)),
            "providers_failed": str(totals.get("providers_failed", 0)),
            "received": str(totals.get("received", 0)),
            "accepted": str(totals.get("accepted", 0)),
            "rejected": str(totals.get("rejected", 0)),
        },
        created_at=moment,
    )


class RefreshJobNotFoundError(LookupError):
    """The requested job identifier does not exist."""


class InvalidRefreshRequestError(ValueError):
    """The requested provider list is empty, duplicated, or not registered."""


class RefreshConflictError(RuntimeError):
    """Another refresh job is already queued or running."""

    def __init__(self, active_job: dict[str, Any]) -> None:
        super().__init__("A refresh job is already running.")
        self.active_job = active_job


class RefreshCooldownError(RuntimeError):
    """The global cooldown after the last completed job has not elapsed."""

    def __init__(
        self,
        retry_after_seconds: int,
        cooldown_until: datetime | None,
    ) -> None:
        super().__init__("Refresh is cooling down.")
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        self.cooldown_until = cooldown_until


class RefreshRateLimitError(RuntimeError):
    """The shared database-backed global trigger budget has been exceeded."""

    def __init__(
        self,
        retry_after_seconds: int,
        reset_at: datetime | None = None,
    ) -> None:
        super().__init__("Too many refresh requests. Please retry later.")
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        self.reset_at = reset_at


class RefreshStorageUnavailableError(RuntimeError):
    """The refresh job table is missing or cannot be read."""


@dataclass(frozen=True)
class RefreshExecution:
    job_id: str
    fence: JobFence
    authority: WriteAuthority


class RefreshFenceLostError(RuntimeError):
    def __init__(
        self,
        observed_updated_at: datetime | None,
        guard_failure: str | None = None,
    ) -> None:
        super().__init__("Refresh job ownership is no longer valid.")
        self.observed_updated_at = observed_updated_at
        self.guard_failure = guard_failure


class ExecutorLike(Protocol):
    def submit(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        ...  # pragma: no cover - protocol definition


class _ConflictAfterRace(RuntimeError):
    """Internal marker: the database rejected a second active job."""


def _aware(value: datetime | None) -> datetime | None:
    return ensure_utc(value) if value is not None else None


def _initial_provider(provider_id: str) -> dict[str, Any]:
    return {
        "provider_id": provider_id,
        "status": "pending",
        "received": 0,
        "accepted": 0,
        "rejected": 0,
        "inserted": 0,
        "updated": 0,
        "duplicates": 0,
        "error_category": None,
        "error_detail": None,
        "started_at": None,
        "finished_at": None,
    }


def _empty_totals(providers: Sequence[dict[str, Any]]) -> dict[str, int]:
    return {
        "providers_total": len(providers),
        "providers_completed": 0,
        "providers_succeeded": 0,
        "providers_failed": 0,
        "received": 0,
        "accepted": 0,
        "rejected": 0,
        "inserted": 0,
        "updated": 0,
        "duplicates": 0,
    }


def totals_for(providers: Sequence[dict[str, Any]]) -> dict[str, int]:
    """Derive job totals from the provider progress rows only."""

    totals = _empty_totals(providers)
    for provider in providers:
        status = provider.get("status")
        if status in {"succeeded", "partial", "failed"}:
            totals["providers_completed"] += 1
        if status in {"succeeded", "partial"}:
            totals["providers_succeeded"] += 1
        if status == "failed":
            totals["providers_failed"] += 1
        for key in ("received", "accepted", "rejected", "inserted", "updated", "duplicates"):
            value = provider.get(key)
            if isinstance(value, int) and value > 0:
                totals[key] += value
    return totals


def _job_status(providers: Sequence[dict[str, Any]]) -> str:
    statuses = [provider.get("status") for provider in providers]
    if not statuses:
        return "failed"
    # A provider that never reached a terminal state (pending/running) means
    # the worker stopped early. Never report that job as successful.
    if any(status not in {"succeeded", "partial", "failed"} for status in statuses):
        return "failed"
    if all(status == "failed" for status in statuses):
        return "failed"
    if any(status in {"failed", "partial"} for status in statuses):
        return "partial"
    return "succeeded"


def _job_dict(row: RefreshJobModel) -> dict[str, Any]:
    providers = [dict(item) for item in (row.providers or [])]
    return {
        "id": row.id,
        "status": row.status,
        "trigger": row.trigger,
        "requested_providers": list(row.requested_providers or []),
        "providers": providers,
        "totals": dict(row.totals or totals_for(providers)),
        "requested_at": _aware(row.requested_at),
        "started_at": _aware(row.started_at),
        "finished_at": _aware(row.finished_at),
        "cooldown_until": _aware(row.cooldown_until),
        "error_category": row.error_category,
        "error_detail": row.error_detail,
    }


def _cooldown_remaining(cooldown_until: datetime | None, now: datetime) -> int:
    if cooldown_until is None:
        return 0
    until = ensure_utc(cooldown_until)
    moment = ensure_utc(now)
    remaining = (until - moment).total_seconds()
    return max(0, math.ceil(remaining))


class RefreshJobStore:
    """Persistence for refresh jobs. No ingestion logic lives here."""

    def __init__(
        self,
        database: Database,
        *,
        now_factory: Callable[[], datetime] | None = None,
        lease_clock: LeaseClock | None = None,
        liveness_ttl_seconds: int = 90,
        global_window_seconds: int = 900,
        global_max_requests: int = 10,
    ) -> None:
        if liveness_ttl_seconds <= 0:
            raise ValueError("liveness_ttl_seconds must be positive")
        if global_window_seconds <= 0:
            raise ValueError("global_window_seconds must be positive")
        if global_max_requests < 0:
            raise ValueError("global_max_requests must not be negative")
        self._database = database
        self.instance_id = str(uuid4())
        self.leases = LeaseStore(database, clock=lease_clock)
        self.liveness_ttl_seconds = liveness_ttl_seconds
        self.global_window_seconds = global_window_seconds
        self.global_max_requests = global_max_requests
        self._now_factory = now_factory or self.leases.now

    def now(self) -> datetime:
        try:
            return self._now_factory()
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError("Refresh job storage is unavailable.") from exc

    def _liveness_in(self, session: Session) -> Lease:
        name = instance_lease_name(self.instance_id)
        lease = self.leases.acquire_in(
            session, name, self.instance_id, ttl_seconds=self.liveness_ttl_seconds,
        )
        if lease is None:
            current = self.leases.get_in(session, name)
            if current is not None:
                lease = self.leases.renew_in(
                    session, name, self.instance_id, version=current.version,
                    ttl_seconds=self.liveness_ttl_seconds,
                )
        if lease is None:
            raise RefreshStorageUnavailableError("Refresh instance authority is unavailable.")
        return lease

    def initialize_liveness(self) -> None:
        try:
            with self._database.transaction() as session:
                self._liveness_in(session)
        except (TransactionCommitError, SQLAlchemyError) as exc:
            raise RefreshStorageUnavailableError("Refresh job storage is unavailable.") from exc

    def create(
        self,
        provider_ids: Sequence[str],
        *,
        actor: RefreshActor | None = None,
    ) -> tuple[dict[str, Any], RefreshExecution]:
        now = self.now()
        providers = [_initial_provider(provider_id) for provider_id in provider_ids]
        try:
            with self._database.transaction() as session:
                lease = self._liveness_in(session)
                fence = JobFence.manual(owner_id=self.instance_id, owner_epoch=lease.version)
                authority = WriteAuthority.manual(
                    instance_id=self.instance_id, liveness_epoch=lease.version,
                )
                job = RefreshJobModel(
                    status="queued", trigger="manual",
                    owner_kind=fence.kind.value, owner_id=fence.owner_id,
                    owner_epoch=fence.owner_epoch, scheduler_epoch=None,
                    requested_providers=list(provider_ids), providers=providers,
                    totals=_empty_totals(providers), active_key=ACTIVE_KEY,
                    heartbeat_at=lease.heartbeat_at,
                    requested_at=now, created_at=now, updated_at=now,
                )
                active = session.scalars(
                    select(RefreshJobModel).where(
                        RefreshJobModel.active_key == ACTIVE_KEY
                    )
                ).first()
                if active is not None:
                    raise RefreshConflictError(_job_dict(active))

                latest = session.scalars(
                    select(RefreshJobModel)
                    .where(RefreshJobModel.cooldown_until.is_not(None))
                    .order_by(RefreshJobModel.finished_at.desc())
                    .limit(1)
                ).first()
                remaining = _cooldown_remaining(
                    latest.cooldown_until if latest is not None else None,
                    now,
                )
                if remaining > 0 and latest is not None:
                    raise RefreshCooldownError(
                        remaining,
                        _aware(latest.cooldown_until),
                    )

                wait_seconds, reset_at = self._global_limit_wait_in(session, now)
                if wait_seconds > 0:
                    raise RefreshRateLimitError(wait_seconds, reset_at)

                session.add(job)
                try:
                    session.flush()
                except IntegrityError as exc:
                    # Another process won the single-flight race.
                    raise _ConflictAfterRace() from exc
                session.refresh(job)
                # Record trigger audit in the same transaction so public and
                # operator triggers alike leave a tamper-evident operational log.
                session.add(_requested_audit(job, actor, now))
                session.flush()
                return _job_dict(job), RefreshExecution(job.id, fence, authority)
        except _ConflictAfterRace:
            active = self.active()
            raise RefreshConflictError(active or {}) from None
        except (RefreshConflictError, RefreshCooldownError, RefreshRateLimitError):
            raise
        except TransactionCommitError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def _global_limit_wait_in(
        self,
        session: Session,
        now: datetime,
    ) -> tuple[int, datetime | None]:
        if self.global_max_requests <= 0:
            return 0, None
        window_cutoff = now - timedelta(seconds=self.global_window_seconds)
        recent_requests = session.scalars(
            select(RefreshJobModel.requested_at)
            .where(
                RefreshJobModel.trigger == "manual",
                RefreshJobModel.requested_at >= window_cutoff,
            )
            .order_by(RefreshJobModel.requested_at.asc())
        ).all()
        if len(recent_requests) < self.global_max_requests:
            return 0, None
        oldest = ensure_utc(recent_requests[0])
        reset_at = oldest + timedelta(seconds=self.global_window_seconds)
        wait_seconds = max(
            1,
            math.ceil((reset_at - ensure_utc(now)).total_seconds()),
        )
        return wait_seconds, reset_at

    def global_rate_limit_wait(self, now: datetime) -> tuple[int, datetime | None]:
        try:
            with self._database.session() as session:
                return self._global_limit_wait_in(session, now)
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def get(self, job_id: str) -> dict[str, Any]:
        try:
            with self._database.session() as session:
                row = session.get(RefreshJobModel, job_id)
                if row is None:
                    raise RefreshJobNotFoundError(job_id)
                return _job_dict(row)
        except RefreshJobNotFoundError:
            raise
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def latest(self) -> dict[str, Any] | None:
        try:
            with self._database.session() as session:
                row = session.scalars(
                    select(RefreshJobModel)
                    .order_by(
                        RefreshJobModel.requested_at.desc(),
                        RefreshJobModel.created_at.desc(),
                        RefreshJobModel.id.desc(),
                    )
                    .limit(1)
                ).first()
                return _job_dict(row) if row is not None else None
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def active(self) -> dict[str, Any] | None:
        try:
            with self._database.session() as session:
                row = session.scalars(
                    select(RefreshJobModel).where(
                        RefreshJobModel.active_key == ACTIVE_KEY
                    )
                ).first()
                return _job_dict(row) if row is not None else None
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def list(self, *, limit: int = 20, offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        try:
            with self._database.session() as session:
                total = (
                    session.scalar(select(func.count()).select_from(RefreshJobModel))
                    or 0
                )
                rows = session.scalars(
                    select(RefreshJobModel)
                    .order_by(
                        RefreshJobModel.requested_at.desc(),
                        RefreshJobModel.created_at.desc(),
                        RefreshJobModel.id.desc(),
                    )
                    .limit(limit)
                    .offset(offset)
                ).all()
                return [_job_dict(row) for row in rows], total
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def mark_running(self, execution: RefreshExecution) -> None:
        now = self.now()

        def update(row: RefreshJobModel) -> None:
            row.status = "running"
            row.started_at = now

        self._update(execution, update, expected_statuses=frozenset({"queued"}))

    def mark_provider_running(self, execution: RefreshExecution, provider_id: str) -> None:
        now = self.now()

        def update(row: RefreshJobModel) -> None:
            providers = [dict(item) for item in (row.providers or [])]
            for provider in providers:
                if provider.get("provider_id") == provider_id:
                    provider["status"] = "running"
                    provider["started_at"] = utc_timestamp(now)
            row.providers = providers

        self._update(execution, update, expected_statuses=frozenset({"running"}))

    def record_provider_result(
        self,
        execution: RefreshExecution,
        summary: ProviderRunSummary,
    ) -> None:
        entry = {
            "provider_id": summary.provider_id,
            "status": summary.status,
            "received": summary.received,
            "accepted": summary.accepted,
            "rejected": summary.rejected,
            "inserted": summary.inserted,
            "updated": summary.updated,
            "duplicates": summary.duplicates,
            "error_category": summary.error_category,
            "error_detail": _safe_detail(summary.error_detail),
            "started_at": utc_timestamp(summary.started_at),
            "finished_at": utc_timestamp(summary.finished_at),
        }

        def update(row: RefreshJobModel) -> None:
            providers = [dict(item) for item in (row.providers or [])]
            for index, provider in enumerate(providers):
                if provider.get("provider_id") == summary.provider_id:
                    providers[index] = entry
                    break
            else:
                providers.append(entry)
            row.providers = providers
            row.totals = totals_for(providers)

        self._update(execution, update, expected_statuses=frozenset({"running"}))

    def record_provider_failure(
        self,
        execution: RefreshExecution,
        provider_id: str,
        detail: str,
    ) -> None:
        now = self.now()
        detail = _safe_detail(detail) or "refresh worker failed"

        def update(row: RefreshJobModel) -> None:
            providers = [dict(item) for item in (row.providers or [])]
            for index, provider in enumerate(providers):
                if provider.get("provider_id") == provider_id:
                    providers[index] = {
                        **provider,
                        "status": "failed",
                        "error_category": SourceErrorCategory.unknown.value,
                        "error_detail": detail,
                        "finished_at": utc_timestamp(now),
                    }
                    break
            row.providers = providers
            row.totals = totals_for(providers)

        self._update(execution, update, expected_statuses=frozenset({"running"}))

    def finish(
        self,
        execution: RefreshExecution,
        *,
        cooldown_seconds: int,
    ) -> dict[str, Any]:
        now = self.now()
        result: dict[str, Any] | None = None

        def update(row: RefreshJobModel) -> None:
            nonlocal result
            providers = [dict(item) for item in (row.providers or [])]
            row.providers = providers
            row.totals = totals_for(providers)
            row.status = _job_status(providers)
            row.finished_at = now
            row.active_key = None
            if cooldown_seconds > 0:
                row.cooldown_until = now + timedelta(seconds=cooldown_seconds)
            failed = [item for item in providers if item.get("status") == "failed"]
            if not providers:
                row.error_category = SourceErrorCategory.configuration.value
                row.error_detail = "no registered providers were executed"
            elif failed:
                row.error_category = (
                    failed[0].get("error_category")
                    or SourceErrorCategory.unknown.value
                )
                row.error_detail = "one or more providers failed"
            else:
                row.error_category = None
                row.error_detail = None
            result = _job_dict(row)

        self._update(execution, update, expected_statuses=ACTIVE_STATUSES)
        assert result is not None
        return result

    def fail_unstarted(
        self,
        execution: RefreshExecution,
        detail: str,
        *,
        expected_status: Literal["queued", "running"] = "queued",
    ) -> dict[str, Any]:
        if expected_status not in ACTIVE_STATUSES:
            raise ValueError("Initialization failure requires an active status.")
        now = self.now()
        result: dict[str, Any] | None = None

        def update(row: RefreshJobModel) -> None:
            nonlocal result
            providers = [dict(item) for item in (row.providers or [])]
            if any(provider.get("status") != "pending" for provider in providers):
                raise RefreshFenceLostError(row.updated_at)
            for index, provider in enumerate(providers):
                if provider.get("status") in ACTIVE_STATUSES | {"pending"}:
                    providers[index] = {
                        **provider,
                        "status": "failed",
                        "error_category": SourceErrorCategory.unknown.value,
                        "error_detail": _safe_detail(detail),
                        "finished_at": utc_timestamp(now),
                    }
            row.providers = providers
            row.totals = totals_for(providers)
            row.status = "failed"
            row.finished_at = now
            row.active_key = None
            row.error_category = SourceErrorCategory.unknown.value
            row.error_detail = _safe_detail(detail)
            result = _job_dict(row)

        self._update(execution, update, expected_statuses=frozenset({expected_status}))
        assert result is not None
        return result

    def beat_liveness(self, execution: RefreshExecution) -> bool:
        """Renew the active manual worker's lease and job heartbeat safely."""

        if execution.fence.kind is not JobKind.MANUAL:
            return False
        if (
            execution.authority.instance_id != execution.fence.owner_id
            or execution.authority.liveness_epoch != execution.fence.owner_epoch
        ):
            return False
        with self._database.session() as session:
            renewed = self.leases.renew_in(
                session,
                instance_lease_name(execution.fence.owner_id),
                execution.fence.owner_id,
                version=execution.fence.owner_epoch,
                ttl_seconds=self.liveness_ttl_seconds,
            )
            if renewed is None:
                session.rollback()
                return False
            now = self.leases.now_in(session)
            result = session.execute(
                update(RefreshJobModel)
                .where(
                    RefreshJobModel.id == execution.job_id,
                    *execution.fence.job_predicates(),
                    RefreshJobModel.active_key == ACTIVE_KEY,
                    RefreshJobModel.status == "running",
                )
                .values(heartbeat_at=now, updated_at=RefreshJobModel.updated_at)
                .execution_options(synchronize_session=False)
            )
            if _affected_rows(result) != 1:
                session.rollback()
                return False
            commit_or_raise(session)
            return True

    def _update(
        self,
        execution: RefreshExecution,
        mutate: Callable[[RefreshJobModel], None],
        *,
        expected_statuses: frozenset[str],
    ) -> None:
        # Runtime import keeps the foundation's shared state helpers acyclic.
        from app.ingestion.job_fencing import WRITABLE_JOB_COLUMNS, fenced_job_update

        try:
            with self._database.session() as session:
                row = session.get(RefreshJobModel, execution.job_id)
                if row is None:
                    raise RefreshFenceLostError(None)
                observed_updated_at = row.updated_at
                if row.active_key != ACTIVE_KEY or row.status not in expected_statuses:
                    raise RefreshFenceLostError(observed_updated_at)
                session.expunge(row)
            mutate(row)
            values = {
                column: getattr(row, column)
                for column in WRITABLE_JOB_COLUMNS if column != "active_key"
            }
            if row.active_key is None:
                values["active_key"] = None
            result = fenced_job_update(
                self._database, self.leases, execution.authority, execution.fence,
                execution.job_id, expected_statuses=expected_statuses, values=values,
                observed_updated_at=observed_updated_at,
                liveness_ttl_seconds=self.liveness_ttl_seconds,
                scheduler_ttl_seconds=self.liveness_ttl_seconds,
            )
            if not result.applied:
                raise RefreshFenceLostError(observed_updated_at, result.guard_failure)
        except (TransactionCommitError, SQLAlchemyError) as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc


def _safe_detail(value: str | None) -> str | None:
    if not value:
        return None
    # Provider and storage messages are already sanitized, but bound the text
    # kept in the job row and strip control characters defensively.
    cleaned = " ".join(str(value).split())
    return cleaned[:200] or None


def _default_heartbeat_interval(liveness_ttl_seconds: int) -> float:
    return min(30.0, liveness_ttl_seconds / 3.0)


@contextmanager
def _worker_heartbeat(
    store: RefreshJobStore,
    execution: RefreshExecution,
    *,
    interval_seconds: float,
) -> Iterator[threading.Event]:
    stop_event = threading.Event()
    fence_lost = threading.Event()

    def run() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                alive = store.beat_liveness(execution)
            except Exception as exc:
                logger.warning(
                    "Refresh job heartbeat failed (job=%s, error=%s)",
                    execution.job_id,
                    type(exc).__name__,
                )
                fence_lost.set()
                return
            if not alive:
                logger.warning(
                    "Refresh job heartbeat lost ownership (job=%s)",
                    execution.job_id,
                )
                fence_lost.set()
                return

    thread = threading.Thread(
        target=run,
        name=f"resqnet-heartbeat-{execution.job_id[:8]}",
        daemon=True,
    )
    thread.start()
    try:
        yield fence_lost
    finally:
        stop_event.set()
        thread.join(timeout=max(2.0, min(5.0, interval_seconds * 5.0)))


class RefreshService:
    """Create and execute manual refresh jobs through IngestionService."""

    def __init__(
        self,
        database: Database,
        *,
        ingestion_factory: Callable[[], IngestionService],
        provider_ids: Sequence[str],
        cooldown_seconds: int = 30,
        now_factory: Callable[[], datetime] | None = None,
        executor: ExecutorLike | None = None,
        lease_clock: LeaseClock | None = None,
        liveness_ttl_seconds: int = 90,
        heartbeat_interval_seconds: float | None = None,
        global_window_seconds: int = 900,
        global_max_requests: int = 10,
    ) -> None:
        if not provider_ids:
            raise ValueError("at least one provider must be registered")
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must not be negative")
        interval = (
            _default_heartbeat_interval(liveness_ttl_seconds)
            if heartbeat_interval_seconds is None
            else float(heartbeat_interval_seconds)
        )
        if interval <= 0 or interval >= liveness_ttl_seconds:
            raise ValueError(
                "heartbeat_interval_seconds must be positive and shorter than liveness_ttl_seconds"
            )
        self._database = database
        self._ingestion_factory = ingestion_factory
        self._provider_ids = tuple(dict.fromkeys(provider_ids))
        self._cooldown_seconds = cooldown_seconds
        self._lease_clock = lease_clock
        self._heartbeat_interval_seconds = interval
        self._store = RefreshJobStore(
            database, now_factory=now_factory, lease_clock=lease_clock,
            liveness_ttl_seconds=liveness_ttl_seconds,
            global_window_seconds=global_window_seconds,
            global_max_requests=global_max_requests,
        )
        self._owns_executor = executor is None
        self._executor: ExecutorLike = executor or ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="resqnet-refresh",
        )

    @property
    def provider_ids(self) -> tuple[str, ...]:
        return self._provider_ids

    @property
    def cooldown_seconds(self) -> int:
        return self._cooldown_seconds

    def register_providers(self) -> list[str]:
        """Ensure registry rows exist without fetching a provider feed."""

        service = self._ingestion_factory()
        return service.register_providers()

    def start(
        self,
        provider_ids: Sequence[str] | None = None,
        *,
        actor: RefreshActor | None = None,
    ) -> dict[str, Any]:
        requested = self._validate(provider_ids)
        try:
            job, execution = self._store.create(requested, actor=actor)
        except RefreshConflictError:
            if self.recover_interrupted() > 0:
                job, execution = self._store.create(requested, actor=actor)
            else:
                raise
        job_id = execution.job_id
        try:
            self._executor.submit(self._execute, execution, requested)
        except Exception as exc:  # pragma: no cover - executor misconfiguration
            logger.warning(
                "Refresh worker could not be scheduled (job=%s, error=%s)",
                job_id,
                type(exc).__name__,
            )
            try:
                self._store.fail_unstarted(
                    execution, "refresh worker could not be scheduled",
                )
            except (RefreshStorageUnavailableError, RefreshFenceLostError):
                pass
            raise RefreshStorageUnavailableError(
                "The refresh worker is unavailable."
            ) from exc
        return job

    def _global_limit_wait_in(
        self,
        session: Session,
        now: datetime,
    ) -> tuple[int, datetime | None]:
        if self.global_max_requests <= 0:
            return 0, None
        window_cutoff = now - timedelta(seconds=self.global_window_seconds)
        recent_requests = session.scalars(
            select(RefreshJobModel.requested_at)
            .where(
                RefreshJobModel.trigger == "manual",
                RefreshJobModel.requested_at >= window_cutoff,
            )
            .order_by(RefreshJobModel.requested_at.asc())
        ).all()
        if len(recent_requests) < self.global_max_requests:
            return 0, None
        oldest = ensure_utc(recent_requests[0])
        reset_at = oldest + timedelta(seconds=self.global_window_seconds)
        wait_seconds = max(
            1,
            math.ceil((reset_at - ensure_utc(now)).total_seconds()),
        )
        return wait_seconds, reset_at

    def global_rate_limit_wait(self, now: datetime) -> tuple[int, datetime | None]:
        try:
            with self._database.session() as session:
                return self._global_limit_wait_in(session, now)
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def get(self, job_id: str) -> dict[str, Any]:
        return self._store.get(job_id)

    def list(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        return self._store.list(limit=limit, offset=offset)

    def status(self) -> dict[str, Any]:
        active = self._store.active()
        if active is not None and self.recover_interrupted() > 0:
            active = self._store.active()
        latest = self._store.latest()
        now = self._store.now()
        cooldown_source = latest
        cooldown_until = (
            _aware(cooldown_source.get("cooldown_until"))
            if cooldown_source is not None
            else None
        )
        remaining = _cooldown_remaining(cooldown_until, now)
        effective_until = cooldown_until if remaining > 0 else None

        global_wait, reset_at = self._store.global_rate_limit_wait(now)
        if global_wait > remaining and reset_at is not None:
            remaining = global_wait
            effective_until = reset_at

        return {
            "mode": "manual",
            "allowed_providers": list(self._provider_ids),
            "active_job": active,
            "latest_job": latest,
            "cooldown_active": remaining > 0,
            "cooldown_retry_after_seconds": remaining,
            "cooldown_until": effective_until,
        }

    def initialize(self) -> int:
        self._store.initialize_liveness()
        return self.recover_interrupted()

    def recover_interrupted(self) -> int:
        from app.ingestion.recovery import RecoveryOutcome, RefreshJobRecovery

        try:
            result = RefreshJobRecovery(self._database, clock=self._lease_clock).sweep()
            if any(outcome is RecoveryOutcome.STORAGE_ERROR for _, outcome in result.outcomes):
                raise RefreshStorageUnavailableError("Refresh recovery storage is unavailable.")
            return result.recovered
        except (TransactionCommitError, SQLAlchemyError) as exc:
            raise RefreshStorageUnavailableError("Refresh job storage is unavailable.") from exc

    def close(self) -> None:
        if self._owns_executor:
            self._executor.shutdown(wait=False, cancel_futures=False)

    def _validate(self, provider_ids: Sequence[str] | None) -> tuple[str, ...]:
        if provider_ids is None:
            if not self._provider_ids:
                raise InvalidRefreshRequestError(
                    "at least one registered provider is required"
                )
            return self._provider_ids
        requested: list[str] = []
        for value in provider_ids:
            if not isinstance(value, str) or not value.strip():
                raise InvalidRefreshRequestError(
                    "providers must contain registered provider identifiers"
                )
            provider_id = value.strip()
            if provider_id not in self._provider_ids:
                raise InvalidRefreshRequestError(
                    f"provider {provider_id!r} is not registered; expected one of "
                    + ", ".join(self._provider_ids)
                )
            if provider_id in requested:
                raise InvalidRefreshRequestError(
                    f"provider {provider_id!r} is listed more than once"
                )
            requested.append(provider_id)
        if not requested:
            raise InvalidRefreshRequestError("at least one provider is required")
        return tuple(requested)

    def _execute(
        self,
        execution: RefreshExecution,
        provider_ids: Sequence[str],
    ) -> None:
        job_id = execution.job_id
        try:
            self._store.mark_running(execution)
            try:
                service = self._ingestion_factory()
            except Exception as exc:
                logger.warning(
                    "Refresh worker could not be built (job=%s, error=%s)",
                    job_id,
                    type(exc).__name__,
                )
                self._store.fail_unstarted(
                    execution, "refresh worker could not be built", expected_status="running",
                )
                return

            with _worker_heartbeat(
                self._store,
                execution,
                interval_seconds=self._heartbeat_interval_seconds,
            ) as fence_lost:
                for provider_id in provider_ids:
                    if fence_lost.is_set():
                        raise RefreshFenceLostError(None, GUARD_NOT_ALIVE)
                    self._store.mark_provider_running(execution, provider_id)
                    try:
                        summary = service.run(provider_id)
                    except Exception as exc:
                        logger.warning(
                            "Refresh provider run failed (job=%s, provider=%s, error=%s)",
                            job_id,
                            provider_id,
                            type(exc).__name__,
                        )
                        if fence_lost.is_set():
                            raise RefreshFenceLostError(None, GUARD_NOT_ALIVE)
                        self._store.record_provider_failure(
                            execution, provider_id, "unexpected refresh worker error",
                        )
                    else:
                        if fence_lost.is_set():
                            raise RefreshFenceLostError(None, GUARD_NOT_ALIVE)
                        self._store.record_provider_result(execution, summary)

                if fence_lost.is_set():
                    raise RefreshFenceLostError(None, GUARD_NOT_ALIVE)
                self._store.finish(execution, cooldown_seconds=self._cooldown_seconds)
        except RefreshFenceLostError as exc:
            self._handle_fence_loss(execution, exc)
        except RefreshStorageUnavailableError:
            logger.warning("Refresh job write unavailable; worker stopped (job=%s)", job_id)
        except Exception as exc:
            logger.warning(
                "Refresh job worker crashed (job=%s, error=%s)",
                job_id,
                type(exc).__name__,
            )
            try:
                self._store.fail_unstarted(
                    execution,
                    "unexpected refresh worker error",
                    expected_status="running",
                )
            except (RefreshFenceLostError, RefreshStorageUnavailableError):
                pass

    def _handle_fence_loss(
        self,
        execution: RefreshExecution,
        error: RefreshFenceLostError,
    ) -> None:
        logger.warning("Refresh job ownership lost; worker stopped (job=%s)", execution.job_id)
        if (
            execution.fence.kind is not JobKind.SCHEDULED
            or error.guard_failure != GUARD_NOT_LEADER
            or error.observed_updated_at is None
        ):
            return
        from app.ingestion.job_fencing import abandon_after_leadership_loss

        try:
            abandon_after_leadership_loss(
                self._database, self._store.leases, execution.fence, execution.job_id,
                observed_updated_at=error.observed_updated_at,
                liveness_ttl_seconds=self._store.liveness_ttl_seconds,
            )
        except (TransactionCommitError, SQLAlchemyError):
            logger.warning("Refresh job abandonment unavailable (job=%s)", execution.job_id)


def build_refresh_service(
    database: Database,
    *,
    ingestion_factory: Callable[[], IngestionService],
    provider_ids: Sequence[str],
    cooldown_seconds: int,
    now_factory: Callable[[], datetime] | None = None,
) -> RefreshService:
    return RefreshService(
        database,
        ingestion_factory=ingestion_factory,
        provider_ids=provider_ids,
        cooldown_seconds=cooldown_seconds,
        now_factory=now_factory,
    )


__all__ = [
    "ACTIVE_STATUSES",
    "AUDIT_COMPLETED_ACTION",
    "AUDIT_ENTITY_TYPE",
    "AUDIT_REQUESTED_ACTION",
    "ExecutorLike",
    "InvalidRefreshRequestError",
    "RefreshActor",
    "RefreshCooldownError",
    "RefreshConflictError",
    "RefreshJobNotFoundError",
    "RefreshJobStore",
    "RefreshRateLimitError",
    "RefreshService",
    "RefreshStorageUnavailableError",
    "TERMINAL_STATUSES",
    "build_refresh_service",
    "totals_for",
]
