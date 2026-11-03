from __future__ import annotations

from typing import Protocol

from app.core.models import SatelliteProcessingJobModel


JOB_STATUSES = (
    "queued",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "cancelled",
)

ALLOWED_JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    "queued": frozenset({"running", "blocked", "cancelled"}),
    "running": frozenset({"succeeded", "failed", "cancelled"}),
    "succeeded": frozenset(),
    "failed": frozenset(),
    "blocked": frozenset({"cancelled"}),
    "cancelled": frozenset(),
}


class InvalidJobTransitionError(ValueError):
    pass


class ProcessingEngineError(Exception):
    """Raised by a future processor with a bounded, sanitized category."""

    def __init__(self, category: str, detail: str = "The analysis could not complete.") -> None:
        super().__init__(detail)
        self.category = category[:64]
        self.detail = detail[:200]


class ProcessingEngine(Protocol):
    """Boundary for a future raster processor.

    Phase 2A ships no implementation. The default path blocks a queued job with
    ``processor_unavailable`` rather than producing synthetic analysis output.
    """

    def run(self, job: SatelliteProcessingJobModel) -> None: ...


def validate_job_transition(current: str, target: str) -> None:
    if target not in JOB_STATUSES:
        raise InvalidJobTransitionError("Unknown processing job status.")
    if target not in ALLOWED_JOB_TRANSITIONS.get(current, frozenset()):
        raise InvalidJobTransitionError(
            "Processing job status transition is not allowed."
        )
