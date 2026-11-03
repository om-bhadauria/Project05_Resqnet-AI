"""In-process download lifecycle state.

The pilot permits one concurrent download. This manager enforces that limit,
prevents duplicate work for the same product, and exposes progress and failure
state. It is deliberately in-process: a multi-process deployment needs a shared
lease (database row or distributed lock) before scaling out, which is a
documented Phase 3 limitation.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from enum import Enum
import threading

from app.storage.errors import DownloadInProgressError


class DownloadState(str, Enum):
    pending = "pending"
    downloading = "downloading"
    verifying = "verifying"
    completed = "completed"
    failed = "failed"
    interrupted = "interrupted"
    cancelled = "cancelled"
    quarantined = "quarantined"


_ACTIVE_STATES = {DownloadState.pending, DownloadState.downloading, DownloadState.verifying}


@dataclass(frozen=True)
class PartialDownload:
    """Metadata for an incomplete incoming file discovered during recovery.

    ``metadata_orphaned`` marks a ``*.part.json`` sidecar whose temporary file
    is absent. It is reported so an operator can discard it explicitly; scan
    never deletes recovery metadata on its own.
    """

    key: str
    relative_path: str
    size_bytes: int
    expected_sha256: str | None
    started_at: datetime | None
    error_category: str = "download_interrupted"
    metadata_present: bool = False
    metadata_orphaned: bool = False


@dataclass(frozen=True)
class DownloadTicket:
    key: str
    state: DownloadState
    total_bytes: int | None
    received_bytes: int
    started_at: datetime
    updated_at: datetime
    error_category: str | None = None
    error_detail: str | None = None

    @property
    def progress_percent(self) -> int:
        if not self.total_bytes or self.total_bytes <= 0:
            return 0
        return max(0, min(100, int(self.received_bytes * 100 / self.total_bytes)))


class DownloadManager:
    def __init__(
        self,
        *,
        max_concurrent: int = 1,
        clock=lambda: datetime.now(timezone.utc),
    ) -> None:
        if max_concurrent < 1:
            raise ValueError("max_concurrent must be at least 1.")
        self._max_concurrent = max_concurrent
        self._clock = clock
        self._lock = threading.Lock()
        self._active: dict[str, DownloadTicket] = {}
        self._recent: dict[str, DownloadTicket] = {}

    @property
    def max_concurrent(self) -> int:
        return self._max_concurrent

    def acquire(self, key: str, *, total_bytes: int | None = None) -> DownloadTicket:
        """Claim the single download slot for ``key``.

        Raises ``DownloadInProgressError`` when the same product is active or
        when the concurrency limit is already reached.
        """

        now = self._clock()
        with self._lock:
            existing = self._active.get(key)
            if existing is not None and existing.state in _ACTIVE_STATES:
                raise DownloadInProgressError(
                    "This satellite product is already being downloaded."
                )
            if len(self._active) >= self._max_concurrent:
                raise DownloadInProgressError(
                    "The concurrent satellite download limit is already in use."
                )
            ticket = DownloadTicket(
                key=key,
                state=DownloadState.pending,
                total_bytes=total_bytes,
                received_bytes=0,
                started_at=now,
                updated_at=now,
            )
            self._active[key] = ticket
            return ticket

    def update(
        self,
        key: str,
        *,
        received_bytes: int | None = None,
        total_bytes: int | None = None,
        state: DownloadState | None = None,
    ) -> DownloadTicket:
        with self._lock:
            ticket = self._require(key)
            updated = replace(
                ticket,
                received_bytes=(
                    ticket.received_bytes if received_bytes is None else max(0, received_bytes)
                ),
                total_bytes=ticket.total_bytes if total_bytes is None else total_bytes,
                state=ticket.state if state is None else state,
                updated_at=self._clock(),
            )
            self._active[key] = updated
            return updated

    def finish(self, key: str) -> DownloadTicket:
        return self._close(key, DownloadState.completed)

    def fail(self, key: str, *, category: str, detail: str) -> DownloadTicket:
        return self._close(key, DownloadState.failed, category=category, detail=detail)

    def mark_interrupted(
        self,
        key: str,
        *,
        partial_bytes: int = 0,
        detail: str = "The download was interrupted before finalization.",
    ) -> DownloadTicket:
        return self._close(
            key,
            DownloadState.interrupted,
            category="download_interrupted",
            detail=detail,
            received_bytes=partial_bytes,
        )

    def cancel(self, key: str, *, detail: str = "The download was cancelled.") -> DownloadTicket:
        return self._close(
            key,
            DownloadState.cancelled,
            category="download_cancelled",
            detail=detail,
        )

    def quarantine(self, key: str, *, detail: str) -> DownloadTicket:
        return self._close(
            key,
            DownloadState.quarantined,
            category="checksum_mismatch",
            detail=detail,
        )

    def active_tickets(self) -> tuple[DownloadTicket, ...]:
        with self._lock:
            return tuple(self._active.values())

    def get(self, key: str) -> DownloadTicket | None:
        with self._lock:
            return self._active.get(key) or self._recent.get(key)

    def _close(
        self,
        key: str,
        state: DownloadState,
        *,
        category: str | None = None,
        detail: str | None = None,
        received_bytes: int | None = None,
    ) -> DownloadTicket:
        with self._lock:
            ticket = self._require(key)
            closed = replace(
                ticket,
                state=state,
                received_bytes=(
                    ticket.received_bytes if received_bytes is None else received_bytes
                ),
                updated_at=self._clock(),
                error_category=category,
                error_detail=detail,
            )
            self._active.pop(key, None)
            self._recent[key] = closed
            if len(self._recent) > 100:
                self._recent.pop(next(iter(self._recent)))
            return closed

    def _require(self, key: str) -> DownloadTicket:
        ticket = self._active.get(key)
        if ticket is None:
            raise KeyError(key)
        return ticket
