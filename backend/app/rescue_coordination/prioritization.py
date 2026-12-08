from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.core.models import IncidentModel
from app.rescue_coordination.schemas import RescueTaskPriority


METHOD_VERSION = "phase3-rule-priority-v1"

RISK_WEIGHTS: dict[str, int] = {
    "high": 40,
    "elevated": 25,
    "lower": 10,
    "unknown": 5,
}

VERIFICATION_WEIGHTS: dict[str, int] = {
    "verified": 25,
    "corroborated": 15,
}

CATEGORY_WEIGHTS: dict[str, int] = {
    "structural_collapse": 15,
    "medical_emergency": 15,
    "medical": 15,
    "flash_flood": 15,
    "flood": 14,
    "landslide": 12,
    "urban_waterlogging": 10,
    "fire": 14,
}


@dataclass(frozen=True)
class PriorityBreakdown:
    score: int
    suggested_priority: RescueTaskPriority
    factors: dict[str, Any]


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def compute_task_priority(
    incident: IncidentModel,
    *,
    active_task_count: int = 0,
    now: datetime | None = None,
) -> PriorityBreakdown:
    """Compute an explainable, rule-based coordination priority for an incident."""
    reference_now = _ensure_utc(now) or datetime.now(timezone.utc)
    risk_key = (incident.estimated_risk or "unknown").lower()
    verification_key = (incident.verification_status or "unverified").lower()
    category_key = (incident.category or "").lower()

    risk_points = RISK_WEIGHTS.get(risk_key, 5)
    verification_points = VERIFICATION_WEIGHTS.get(verification_key, 0)
    category_points = CATEGORY_WEIGHTS.get(category_key, 5)

    reported_at = _ensure_utc(incident.reported_at)
    age_hours = 0.0
    age_points = 1
    if reported_at is not None:
        age_hours = max(0.0, (reference_now - reported_at).total_seconds() / 3600.0)
        if age_hours >= 12.0:
            age_points = 10
        elif age_hours >= 4.0:
            age_points = 6
        elif age_hours >= 1.0:
            age_points = 3

    unassigned_points = 5 if active_task_count == 0 else 0
    total_score = min(
        100,
        risk_points + verification_points + category_points + age_points + unassigned_points,
    )

    if total_score >= 75:
        suggested = RescueTaskPriority.critical
    elif total_score >= 55:
        suggested = RescueTaskPriority.high
    elif total_score >= 30:
        suggested = RescueTaskPriority.medium
    else:
        suggested = RescueTaskPriority.low

    factors = {
        "method_version": METHOD_VERSION,
        "estimated_risk": risk_key,
        "risk_points": risk_points,
        "verification_status": verification_key,
        "verification_points": verification_points,
        "category": category_key,
        "category_points": category_points,
        "age_hours": round(age_hours, 2),
        "age_points": age_points,
        "active_task_count": active_task_count,
        "unassigned_points": unassigned_points,
        "computed_score": total_score,
        "suggested_priority": suggested.value,
        "disclaimer": (
            "Rule-based heuristic from reported incident fields. Operators may "
            "override priority with a documented reason."
        ),
    }
    return PriorityBreakdown(
        score=total_score,
        suggested_priority=suggested,
        factors=factors,
    )
