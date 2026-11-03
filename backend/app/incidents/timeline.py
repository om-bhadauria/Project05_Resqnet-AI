from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.core.models import AuditEventModel, RescueTaskModel, RescueTeamModel
from app.incidents.repository import SqlAlchemyIncidentRepository
from app.incidents.schemas import IncidentTimelineEventResponse


def incident_timeline(
    session: Session,
    incident_id: UUID,
    organization_id: str,
) -> list[IncidentTimelineEventResponse]:
    incident = SqlAlchemyIncidentRepository(session).get_model_for_organization(
        incident_id,
        organization_id,
    )
    tasks = session.scalars(
        select(RescueTaskModel)
        .where(
            RescueTaskModel.organization_id == organization_id,
            RescueTaskModel.incident_id == incident.id,
        )
        .order_by(RescueTaskModel.created_at.asc())
    ).all()
    task_by_id = {task.id: task for task in tasks}

    entity_filters = [
        and_(
            AuditEventModel.entity_type == "incident",
            AuditEventModel.entity_id == incident.id,
        )
    ]
    if task_by_id:
        entity_filters.append(
            and_(
                AuditEventModel.entity_type == "rescue_task",
                AuditEventModel.entity_id.in_(list(task_by_id)),
            )
        )

    events = session.scalars(
        select(AuditEventModel)
        .where(
            AuditEventModel.organization_id == organization_id,
            or_(*entity_filters),
        )
        .order_by(AuditEventModel.created_at.asc(), AuditEventModel.id.asc())
    ).all()

    team_ids = {task.assigned_team_id for task in tasks if task.assigned_team_id}
    for event in events:
        for key in ("from_team_id", "to_team_id"):
            team_id = event.details.get(key)
            if team_id:
                team_ids.add(team_id)
    teams = {
        team.id: team.name
        for team in session.scalars(
            select(RescueTeamModel).where(
                RescueTeamModel.organization_id == organization_id,
                RescueTeamModel.id.in_(team_ids),
            )
        ).all()
    } if team_ids else {}

    timeline: list[IncidentTimelineEventResponse] = []
    for event in events:
        task = task_by_id.get(event.entity_id)
        task_title = None
        task_status = None
        team_name = None
        previous_team_name = None
        if task is not None:
            task_title = task.title
            task_status = task.status
            if event.action == "rescue_task.assigned":
                team_name = teams.get(event.details.get("to_team_id", ""))
                previous_team_name = teams.get(event.details.get("from_team_id", ""))
                task_status = "assigned"
            elif event.action == "rescue_task.status_changed":
                task_status = event.details.get("to") or task.status
                team_name = teams.get(task.assigned_team_id) if task.assigned_team_id else None
            elif event.action == "rescue_task.created":
                task_status = event.details.get("status") or task.status
            elif task.assigned_team_id:
                team_name = teams.get(task.assigned_team_id)

        timeline.append(
            IncidentTimelineEventResponse(
                id=event.id,
                occurred_at=event.created_at,
                entity_type=event.entity_type,
                entity_id=event.entity_id,
                action=event.action,
                actor_user_id=event.actor_user_id,
                reason=event.reason,
                details=event.details,
                task_title=task_title,
                task_status=task_status,
                team_name=team_name,
                previous_team_name=previous_team_name,
            )
        )
    return timeline
