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
* per-provider failures are recorded and never abort the remaining providers;
* job rows are recovered to ``interrupted`` on the next startup because the
  worker thread does not survive a restart.

The executor is injectable. Tests use a recording executor to advance jobs
deterministically without threads or network access.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import Executor, ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import logging
import math
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.database import Database, TransactionCommitError
from app.core.models import RefreshJobModel, utc_now
from app.core.timeutil import ensure_utc, utc_timestamp
from app.ingestion.service import IngestionService, ProviderRunSummary
from app.sources.schemas import SourceErrorCategory


ACTIVE_KEY = "global"
ACTIVE_STATUSES = frozenset({"queued", "running"})
TERMINAL_STATUSES = frozenset({"succeeded", "partial", "failed", "interrupted"})
PROVIDER_PROGRESS_STATUSES = frozenset(
    {"pending", "running", "succeeded", "partial", "failed"}
)

logger = logging.getLogger("resqnet.refresh")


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


class RefreshStorageUnavailableError(RuntimeError):
    """The refresh job table is missing or cannot be read."""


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
    ) -> None:
        self._database = database
        self._now = now_factory or (lambda: datetime.now(timezone.utc))

    def create(
        self,
        provider_ids: Sequence[str],
    ) -> dict[str, Any]:
        now = self._now()
        providers = [_initial_provider(provider_id) for provider_id in provider_ids]
        job = RefreshJobModel(
            status="queued",
            trigger="manual",
            requested_providers=list(provider_ids),
            providers=providers,
            totals=_empty_totals(providers),
            active_key=ACTIVE_KEY,
            requested_at=now,
            created_at=now,
            updated_at=now,
        )

        try:
            with self._database.transaction() as session:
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

                session.add(job)
                try:
                    session.flush()
                except IntegrityError as exc:
                    # Another process won the single-flight race.
                    raise _ConflictAfterRace() from exc
                session.refresh(job)
                return _job_dict(job)
        except _ConflictAfterRace:
            active = self.active()
            raise RefreshConflictError(active or {}) from None
        except (RefreshConflictError, RefreshCooldownError):
            raise
        except TransactionCommitError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc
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
                    .order_by(RefreshJobModel.requested_at.desc())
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
                    .order_by(RefreshJobModel.requested_at.desc())
                    .limit(limit)
                    .offset(offset)
                ).all()
                return [_job_dict(row) for row in rows], total
        except SQLAlchemyError as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def mark_running(self, job_id: str) -> None:
        now = self._now()

        def update(row: RefreshJobModel) -> None:
            row.status = "running"
            row.started_at = now
            row.heartbeat_at = now

        self._update(job_id, update)

    def mark_provider_running(self, job_id: str, provider_id: str) -> None:
        now = self._now()

        def update(row: RefreshJobModel) -> None:
            providers = [dict(item) for item in (row.providers or [])]
            for provider in providers:
                if provider.get("provider_id") == provider_id:
                    provider["status"] = "running"
                    provider["started_at"] = utc_timestamp(now)
            row.providers = providers
            row.heartbeat_at = now

        self._update(job_id, update)

    def record_provider_result(
        self,
        job_id: str,
        summary: ProviderRunSummary,
    ) -> None:
        now = self._now()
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
            row.heartbeat_at = now

        self._update(job_id, update)

    def record_provider_failure(
        self,
        job_id: str,
        provider_id: str,
        detail: str,
    ) -> None:
        now = self._now()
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
            row.heartbeat_at = now

        self._update(job_id, update)

    def finish(self, job_id: str, *, cooldown_seconds: int) -> dict[str, Any] | None:
        now = self._now()
        result: dict[str, Any] | None = None

        def update(row: RefreshJobModel) -> None:
            nonlocal result
            providers = [dict(item) for item in (row.providers or [])]
            row.providers = providers
            row.totals = totals_for(providers)
            row.status = _job_status(providers)
            row.finished_at = now
            row.heartbeat_at = now
            row.active_key = None
            if cooldown_seconds > 0:
                row.cooldown_until = now + timedelta(seconds=cooldown_seconds)
            failed = [item for item in providers if item.get("status") == "failed"]
            if failed:
                row.error_category = (
                    failed[0].get("error_category")
                    or SourceErrorCategory.unknown.value
                )
                row.error_detail = "one or more providers failed"
            else:
                row.error_category = None
                row.error_detail = None
            result = _job_dict(row)

        self._update(job_id, update)
        return result

    def fail_unstarted(self, job_id: str, detail: str) -> dict[str, Any] | None:
        """Close a job whose worker could not be scheduled."""

        now = self._now()
        result: dict[str, Any] | None = None

        def update(row: RefreshJobModel) -> None:
            nonlocal result
            providers = [dict(item) for item in (row.providers or [])]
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
            row.heartbeat_at = now
            row.active_key = None
            row.error_category = SourceErrorCategory.unknown.value
            row.error_detail = _safe_detail(detail)
            result = _job_dict(row)

        self._update(job_id, update)
        return result

    def recover_interrupted(self) -> int:
        """Mark jobs left queued/running by a previous process as interrupted."""

        now = self._now()
        recovered = 0

        try:
            with self._database.transaction() as session:
                rows = session.scalars(
                    select(RefreshJobModel).where(
                        (RefreshJobModel.active_key.is_not(None))
                        | (RefreshJobModel.status.in_(tuple(ACTIVE_STATUSES)))
                    )
                ).all()
                for row in rows:
                    providers = [dict(item) for item in (row.providers or [])]
                    for index, provider in enumerate(providers):
                        if provider.get("status") in {"pending", "running"}:
                            providers[index] = {
                                **provider,
                                "status": "failed",
                                "error_category": SourceErrorCategory.unknown.value,
                                "error_detail": (
                                    "provider did not finish before the server restarted"
                                ),
                                "finished_at": (
                                    provider.get("finished_at") or utc_timestamp(now)
                                ),
                            }
                    row.providers = providers
                    row.totals = totals_for(providers)
                    row.status = "interrupted"
                    row.finished_at = row.finished_at or now
                    row.heartbeat_at = now
                    row.active_key = None
                    row.error_category = SourceErrorCategory.unknown.value
                    row.error_detail = (
                        "refresh job was interrupted by a server restart"
                    )
                    recovered += 1
            return recovered
        except (TransactionCommitError, SQLAlchemyError) as exc:
            raise RefreshStorageUnavailableError(
                "Refresh job storage is unavailable."
            ) from exc

    def _update(
        self,
        job_id: str,
        mutate: Callable[[RefreshJobModel], None],
    ) -> None:
        try:
            with self._database.transaction() as session:
                row = session.get(RefreshJobModel, job_id)
                if row is None:
                    return
                mutate(row)
        except (TransactionCommitError, SQLAlchemyError) as exc:
            # Progress bookkeeping must not turn a completed provider run into
            # a crash. The caller logs and continues with remaining providers.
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
    ) -> None:
        if not provider_ids:
            raise ValueError("at least one provider must be registered")
        if cooldown_seconds < 0:
            raise ValueError("cooldown_seconds must not be negative")
        self._database = database
        self._ingestion_factory = ingestion_factory
        self._provider_ids = tuple(dict.fromkeys(provider_ids))
        self._cooldown_seconds = cooldown_seconds
        self._now = now_factory or (lambda: datetime.now(timezone.utc))
        self._store = RefreshJobStore(database, now_factory=self._now)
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

    def start(self, provider_ids: Sequence[str] | None = None) -> dict[str, Any]:
        requested = self._validate(provider_ids)
        job = self._store.create(requested)
        job_id = str(job["id"])
        try:
            self._executor.submit(self._execute, job_id, requested)
        except Exception as exc:  # pragma: no cover - executor misconfiguration
            logger.warning(
                "Refresh worker could not be scheduled (job=%s, error=%s)",
                job_id,
                type(exc).__name__,
            )
            try:
                self._store.fail_unstarted(
                    job_id,
                    "refresh worker could not be scheduled",
                )
            except RefreshStorageUnavailableError:
                pass
            raise RefreshStorageUnavailableError(
                "The refresh worker is unavailable."
            ) from exc
        return job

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
        latest = self._store.latest()
        now = self._now()
        cooldown_source = latest
        if cooldown_source is None or cooldown_source.get("cooldown_until") is None:
            remaining = 0
        else:
            remaining = _cooldown_remaining(
                cooldown_source["cooldown_until"],
                now,
            )
        return {
            "mode": "manual",
            "allowed_providers": list(self._provider_ids),
            "active_job": active,
            "latest_job": latest,
            "cooldown_active": remaining > 0,
            "cooldown_retry_after_seconds": remaining,
            "cooldown_until": (
                cooldown_source.get("cooldown_until")
                if remaining > 0 and cooldown_source is not None
                else None
            ),
        }

    def recover_interrupted(self) -> int:
        return self._store.recover_interrupted()

    def close(self) -> None:
        if self._owns_executor:
            self._executor.shutdown(wait=False, cancel_futures=False)

    def _validate(self, provider_ids: Sequence[str] | None) -> tuple[str, ...]:
        if provider_ids is None:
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

    def _execute(self, job_id: str, provider_ids: Sequence[str]) -> None:
        try:
            self._store.mark_running(job_id)
        except RefreshStorageUnavailableError:
            logger.warning("Refresh job start could not be recorded (job=%s)", job_id)
            return

        try:
            service = self._ingestion_factory()
        except Exception as exc:  # pragma: no cover - misconfiguration
            logger.warning(
                "Refresh worker could not be built (job=%s, error=%s)",
                job_id,
                type(exc).__name__,
            )
            try:
                self._store.fail_unstarted(
                    job_id,
                    "refresh worker could not be built",
                )
            except RefreshStorageUnavailableError:
                logger.warning(
                    "Refresh job failure could not be recorded (job=%s)",
                    job_id,
                )
            return

        for provider_id in provider_ids:
            try:
                self._store.mark_provider_running(job_id, provider_id)
                summary = service.run(provider_id)
            except Exception as exc:
                logger.warning(
                    "Refresh provider run failed (job=%s, provider=%s, error=%s)",
                    job_id,
                    provider_id,
                    type(exc).__name__,
                )
                try:
                    self._store.record_provider_failure(
                        job_id,
                        provider_id,
                        "unexpected refresh worker error",
                    )
                except RefreshStorageUnavailableError:
                    logger.warning(
                        "Refresh progress could not be recorded (job=%s)",
                        job_id,
                    )
                continue
            try:
                self._store.record_provider_result(job_id, summary)
            except RefreshStorageUnavailableError:
                logger.warning(
                    "Refresh progress could not be recorded (job=%s, provider=%s)",
                    job_id,
                    provider_id,
                )

        self._finish_safely(job_id)

    def _finish_safely(self, job_id: str) -> None:
        try:
            self._store.finish(job_id, cooldown_seconds=self._cooldown_seconds)
        except RefreshStorageUnavailableError:
            logger.warning("Refresh job completion could not be recorded (job=%s)", job_id)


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
    "ExecutorLike",
    "InvalidRefreshRequestError",
    "RefreshCooldownError",
    "RefreshConflictError",
    "RefreshJobNotFoundError",
    "RefreshJobStore",
    "RefreshService",
    "RefreshStorageUnavailableError",
    "TERMINAL_STATUSES",
    "build_refresh_service",
    "totals_for",
]
