from __future__ import annotations

from app.core.geo import haversine_km
from app.core.models import IncidentModel, RescueTeamModel
from app.rescue_coordination.prioritization import compute_task_priority
from app.rescue_coordination.schemas import (
    AdvisoryMatchData,
    AdvisoryTeamMatch,
    TeamAvailability,
)


CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "flood": ("water", "flood", "boat", "swift", "rescue", "evac"),
    "flash_flood": ("water", "flood", "boat", "swift", "rescue", "evac"),
    "urban_waterlogging": ("water", "pump", "drain", "traffic", "boat"),
    "medical": ("medical", "emt", "ambulance", "triage", "paramedic"),
    "medical_emergency": ("medical", "emt", "ambulance", "triage", "paramedic"),
    "structural_collapse": ("usar", "search", "collapse", "heavy", "rescue"),
    "landslide": ("search", "earth", "heavy", "rescue", "evac"),
    "fire": ("fire", "hazmat", "rescue", "medical"),
}

AVAILABILITY_SCORES: dict[str, int] = {
    TeamAvailability.available.value: 50,
    TeamAvailability.monitoring.value: 15,
    TeamAvailability.assigned.value: -50,
    TeamAvailability.en_route.value: -70,
    TeamAvailability.on_scene.value: -80,
    TeamAvailability.busy.value: -80,
    TeamAvailability.unavailable.value: -100,
    TeamAvailability.offline.value: -100,
}


def _team_tokens(team: RescueTeamModel) -> str:
    extra = " ".join(team.capabilities or [])
    return " ".join(
        filter(
            None,
            [team.capability, team.specialization, extra, team.operating_area],
        )
    ).lower()


def advisory_team_matches(
    incident: IncidentModel,
    teams: list[RescueTeamModel],
    *,
    active_task_counts: dict[str, int],
    incident_active_tasks: int = 0,
) -> AdvisoryMatchData:
    """Rank organization rescue teams for an incident strictly as advisory guidance."""
    priority = compute_task_priority(incident, active_task_count=incident_active_tasks)
    category = (incident.category or "").lower()
    keywords = CATEGORY_KEYWORDS.get(category, tuple(category.split("_")))

    matches: list[AdvisoryTeamMatch] = []
    for team in teams:
        reasons: list[str] = []
        missing_factors: list[str] = []

        eligible = team.availability == TeamAvailability.available.value
        score = AVAILABILITY_SCORES.get(team.availability, -50)
        if eligible:
            reasons.append("Unit status is available for assignment.")
        else:
            reasons.append(f"Unit status is {team.availability}; not immediately assignable.")

        tokens = _team_tokens(team)
        matched_keywords = [kw for kw in keywords if kw and kw in tokens]
        if matched_keywords:
            score += 25
            reasons.append(
                f"Capability matches incident category ({', '.join(matched_keywords[:3])})."
            )
        else:
            reasons.append("General capability; no direct hazard keyword match.")

        workload = active_task_counts.get(team.id, 0)
        if workload == 0:
            score += 15
            reasons.append("No other active coordination tasks assigned.")
        elif workload == 1:
            reasons.append("1 active task currently associated with this team.")
        else:
            score -= 20
            reasons.append(f"Elevated workload ({workload} active tasks).")

        distance_km: float | None = None
        if (
            incident.latitude is not None
            and incident.longitude is not None
            and team.latitude is not None
            and team.longitude is not None
        ):
            distance_km = round(
                haversine_km(
                    incident.latitude,
                    incident.longitude,
                    team.latitude,
                    team.longitude,
                ),
                2,
            )
            proximity_bonus = max(0, round(20 - min(distance_km, 40.0) * 0.5))
            score += proximity_bonus
            reasons.append(
                f"Straight-line distance {distance_km} km (WGS84; not road routing)."
            )
        else:
            missing_factors.append(
                "Team or incident coordinates absent; straight-line distance not computed."
            )

        if not team.team_leader:
            missing_factors.append("Team leader metadata not recorded.")

        matches.append(
            AdvisoryTeamMatch(
                team_id=team.id,
                team_name=team.name,
                capability=team.capability,
                specialization=team.specialization,
                availability=TeamAvailability(team.availability),
                eligible_for_assignment=eligible,
                advisory_score=score,
                active_task_count=workload,
                straight_line_distance_km=distance_km,
                reasons=reasons,
                missing_factors=missing_factors,
                is_demo=team.is_demo,
            )
        )

    matches.sort(
        key=lambda item: (
            not item.eligible_for_assignment,
            -item.advisory_score,
            item.straight_line_distance_km is None,
            item.straight_line_distance_km or 0.0,
            item.team_name.lower(),
        )
    )

    return AdvisoryMatchData(
        incident_id=incident.id,
        incident_category=incident.category,
        incident_risk=incident.estimated_risk,
        suggested_priority=priority.suggested_priority,
        suggested_priority_score=priority.score,
        priority_factors=priority.factors,
        disclaimer=(
            "Advisory ranking only. Straight-line WGS84 distance does not reflect "
            "road closures, flood impassability, or real-time GPS/ETA. Human "
            "operator confirmation is required for all assignments."
        ),
        matches=matches,
    )
