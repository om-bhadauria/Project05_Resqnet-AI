"""Conservative duplicate handling for hazard-neutral events.

Phase 1A deliberately implements only the safe minimum:

* The same provider record identified by ``(source_id, external_event_id)`` is
  idempotent and never produces a second event.
* A new event that looks similar to an existing event from a *different*
  provider is kept as a separate row and flagged ``suspected``. Nothing is
  merged, so every source keeps its own provenance.
* Location alone can never merge or flag anything. A candidate must share the
  hazard category, have known coordinates, have comparable occurrence times,
  and come from a different provider.

Cross-provider reconciliation (timeline-aware clustering, shared identifiers,
score thresholds, human review, and destructive merge tooling) is intentionally
left to a later phase.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.geo import haversine_km
from app.core.models import DisasterEventModel, EventSourceRecordModel
from app.core.timeutil import ensure_utc


# Heuristic windows for a *candidate flag*, not for a merge. Both are inclusive.
DUPLICATE_MAX_DISTANCE_KM = 50.0
DUPLICATE_MAX_TIME_DELTA = timedelta(hours=6)


@dataclass(frozen=True)
class DuplicateCandidate:
    event_id: str
    distance_km: float
    time_delta_minutes: int

    def reason(self) -> str:
        return (
            "Potential cross-provider duplicate of event "
            f"{self.event_id}: same hazard, {self.distance_km:.1f} km apart, "
            f"occurrence times within {self.time_delta_minutes} min. "
            "Records were retained separately and not merged."
        )


@dataclass(frozen=True)
class DuplicatePoolEntry:
    """Lightweight scalar projection avoiding JSON/geometry columns on PostgreSQL."""

    event_id: str
    hazard_category: str
    occurrence_at: datetime
    latitude: float
    longitude: float


def load_duplicate_candidate_pool(
    session: Session,
    *,
    hazard_categories: Iterable[str],
    window_start: datetime,
    window_end: datetime,
    exclude_source_id: str,
) -> list[DuplicatePoolEntry]:
    """Load scalar candidate fields in one query across an ingestion batch."""

    hazards = tuple(dict.fromkeys(hazard_categories))
    if not hazards:
        return []
    other_source = (
        select(EventSourceRecordModel.id)
        .where(
            EventSourceRecordModel.event_id == DisasterEventModel.id,
            EventSourceRecordModel.source_id != exclude_source_id,
        )
        .exists()
    )
    rows = session.execute(
        select(
            DisasterEventModel.id,
            DisasterEventModel.hazard_category,
            DisasterEventModel.occurrence_at,
            DisasterEventModel.latitude,
            DisasterEventModel.longitude,
        ).where(
            DisasterEventModel.hazard_category.in_(hazards),
            DisasterEventModel.occurrence_at.is_not(None),
            DisasterEventModel.occurrence_at >= ensure_utc(window_start),
            DisasterEventModel.occurrence_at <= ensure_utc(window_end),
            DisasterEventModel.latitude.is_not(None),
            DisasterEventModel.longitude.is_not(None),
            DisasterEventModel.duplicate_status != "confirmed",
            other_source,
        )
    ).all()
    return [
        DuplicatePoolEntry(
            event_id=row[0],
            hazard_category=row[1],
            occurrence_at=ensure_utc(row[2]),
            latitude=float(row[3]),
            longitude=float(row[4]),
        )
        for row in rows
    ]


def match_duplicate_candidates(
    pool: Sequence[DuplicatePoolEntry],
    *,
    hazard_category: str,
    occurrence_at: datetime | None,
    latitude: float | None,
    longitude: float | None,
    max_distance_km: float = DUPLICATE_MAX_DISTANCE_KM,
    max_time_delta: timedelta = DUPLICATE_MAX_TIME_DELTA,
) -> list[DuplicateCandidate]:
    if occurrence_at is None or latitude is None or longitude is None:
        return []
    occurrence = ensure_utc(occurrence_at)
    candidates: list[DuplicateCandidate] = []
    for entry in pool:
        if entry.hazard_category != hazard_category:
            continue
        delta = abs(entry.occurrence_at - occurrence)
        if delta > max_time_delta:
            continue
        distance = haversine_km(
            latitude,
            longitude,
            entry.latitude,
            entry.longitude,
        )
        if distance > max_distance_km:
            continue
        candidates.append(
            DuplicateCandidate(
                event_id=entry.event_id,
                distance_km=round(distance, 1),
                time_delta_minutes=int(delta.total_seconds() // 60),
            )
        )
    candidates.sort(key=lambda candidate: candidate.distance_km)
    return candidates


def find_duplicate_candidates(
    session: Session,
    *,
    hazard_category: str,
    occurrence_at: datetime | None,
    latitude: float | None,
    longitude: float | None,
    source_id: str,
    max_distance_km: float = DUPLICATE_MAX_DISTANCE_KM,
    max_time_delta: timedelta = DUPLICATE_MAX_TIME_DELTA,
) -> list[DuplicateCandidate]:
    """Return cross-provider near-matches without modifying anything.

    Missing coordinates or a missing occurrence time makes a record
    incomparable, so it is never flagged. Results are ordered nearest first.
    """

    if occurrence_at is None or latitude is None or longitude is None:
        return []

    occurrence = ensure_utc(occurrence_at)
    pool = load_duplicate_candidate_pool(
        session,
        hazard_categories=(hazard_category,),
        window_start=occurrence - max_time_delta,
        window_end=occurrence + max_time_delta,
        exclude_source_id=source_id,
    )
    return match_duplicate_candidates(
        pool,
        hazard_category=hazard_category,
        occurrence_at=occurrence,
        latitude=latitude,
        longitude=longitude,
        max_distance_km=max_distance_km,
        max_time_delta=max_time_delta,
    )
