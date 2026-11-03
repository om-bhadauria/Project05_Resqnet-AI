from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.models import AuditEventModel, IncidentModel, RescueTaskAssignmentModel, RescueTaskModel, RescueTeamModel, UserModel
from app.incidents.repository import IncidentNotFoundError
from app.incidents.schemas import VerificationStatus
from app.rescue_coordination.schemas import (
    AssignmentRequest,
    RescueTaskCreate,
    RescueTaskAssignmentResponse,
    RescueTaskResponse,
    RescueTaskStatus,
    RescueTeamResponse,
)


class RescueTaskNotFoundError(LookupError):
    pass


class RescueWorkflowError(ValueError):
    pass


class RescueRepository:
    def __init__(self, session: Session, organization_id: str) -> None:
        self.session = session
        self.organization_id = organization_id

    def teams(self) -> list[RescueTeamResponse]:
        teams = self.session.scalars(
            select(RescueTeamModel)
            .where(RescueTeamModel.organization_id == self.organization_id)
            .order_by(RescueTeamModel.name)
        ).all()
        return [RescueTeamResponse(id=team.id, name=team.name, capability=team.capability, availability=team.availability, is_demo=team.is_demo) for team in teams]

    def tasks(self) -> list[RescueTaskResponse]:
        tasks = self.session.scalars(
            select(RescueTaskModel)
            .where(RescueTaskModel.organization_id == self.organization_id)
            .order_by(RescueTaskModel.updated_at.desc())
        ).all()
        return [self._task_response(task) for task in tasks]

    def get_task(self, task_id: str) -> RescueTaskModel:
        task = self.session.get(RescueTaskModel, task_id)
        if task is None or task.organization_id != self.organization_id:
            raise RescueTaskNotFoundError(task_id)
        return task

    def create_task(self, payload: RescueTaskCreate, actor: UserModel) -> RescueTaskResponse:
        incident = self.session.get(IncidentModel, payload.incident_id)
        if incident is None or incident.organization_id != actor.organization_id:
            raise IncidentNotFoundError(payload.incident_id)
        if incident.verification_status not in {
            VerificationStatus.corroborated.value,
            VerificationStatus.verified.value,
        }:
            raise RescueWorkflowError(
                "Only corroborated or verified incidents can be converted into a rescue task."
            )
        task = RescueTaskModel(
            organization_id=actor.organization_id,
            incident_id=incident.id,
            created_by_user_id=actor.id,
            title=payload.title,
            priority=payload.priority,
            status=RescueTaskStatus.draft.value,
            is_demo=incident.is_demo,
        )
        self.session.add(task)
        self.session.flush()
        self._audit(
            actor,
            "rescue_task.created",
            task,
            payload.reason,
            {
                "status": "draft",
                "classification": "demo" if incident.is_demo else "operational",
            },
        )
        return self._task_response(task)

    def assign(self, task_id: str, payload: AssignmentRequest, actor: UserModel) -> RescueTaskResponse:
        task = self.get_task(task_id)
        if task.status in {RescueTaskStatus.completed.value, RescueTaskStatus.cancelled.value}:
            raise RescueWorkflowError("Closed tasks cannot be assigned.")
        team = self.session.get(RescueTeamModel, payload.team_id)
        if team is None or team.organization_id != actor.organization_id:
            raise RescueWorkflowError("Team is not available to this organization.")
        if team.availability != "available":
            raise RescueWorkflowError("Team is not currently available.")
        previous_team_id = task.assigned_team_id
        if previous_team_id == team.id:
            raise RescueWorkflowError("Task is already assigned to this team.")
        if previous_team_id is not None:
            previous = self.session.get(RescueTeamModel, previous_team_id)
            if previous is not None:
                previous.availability = "available"
        task.assigned_team_id = team.id
        task.status = RescueTaskStatus.assigned.value
        team.availability = "assigned"
        self.session.add(
            RescueTaskAssignmentModel(
                rescue_task_id=task.id,
                previous_team_id=previous_team_id,
                assigned_team_id=team.id,
                actor_user_id=actor.id,
                reason=payload.reason,
            )
        )
        self._audit(actor, "rescue_task.assigned", task, payload.reason, {"from_team_id": previous_team_id or "", "to_team_id": team.id})
        return self._task_response(task)

    def change_status(self, task_id: str, status: RescueTaskStatus, reason: str, actor: UserModel) -> RescueTaskResponse:
        task = self.get_task(task_id)
        allowed = {
            "draft": {"cancelled"},
            "assigned": {"in_progress", "cancelled"},
            "in_progress": {"completed", "cancelled"},
            "completed": set(),
            "cancelled": set(),
        }
        if status.value not in allowed.get(task.status, set()):
            raise RescueWorkflowError("Task status transition is not allowed.")
        previous = task.status
        task.status = status.value
        if status.value in {"completed", "cancelled"} and task.assigned_team_id:
            team = self.session.get(RescueTeamModel, task.assigned_team_id)
            if team is not None:
                team.availability = "available"
        self._audit(actor, "rescue_task.status_changed", task, reason, {"from": previous, "to": status.value})
        return self._task_response(task)

    def audit_events(self, task_id: str) -> list[AuditEventModel]:
        self.get_task(task_id)
        return self.session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.entity_type == "rescue_task",
                AuditEventModel.entity_id == task_id,
                AuditEventModel.organization_id == self.organization_id,
            )
            .order_by(AuditEventModel.created_at.asc())
        ).all()

    def assignment_history(self, task_id: str) -> list[RescueTaskAssignmentResponse]:
        self.get_task(task_id)
        assignments = self.session.scalars(
            select(RescueTaskAssignmentModel)
            .where(RescueTaskAssignmentModel.rescue_task_id == task_id)
            .order_by(RescueTaskAssignmentModel.assigned_at.asc())
        ).all()
        return [
            RescueTaskAssignmentResponse(
                id=assignment.id,
                rescue_task_id=assignment.rescue_task_id,
                previous_team_id=assignment.previous_team_id,
                assigned_team_id=assignment.assigned_team_id,
                actor_user_id=assignment.actor_user_id,
                reason=assignment.reason,
                assigned_at=assignment.assigned_at,
            )
            for assignment in assignments
        ]

    def _task_response(self, task: RescueTaskModel) -> RescueTaskResponse:
        return RescueTaskResponse(
            id=task.id,
            incident_id=task.incident_id,
            assigned_team_id=task.assigned_team_id,
            title=task.title,
            priority=task.priority,
            status=task.status,
            is_demo=task.is_demo,
            created_at=task.created_at,
            updated_at=task.updated_at,
        )

    def _audit(self, actor: UserModel, action: str, task: RescueTaskModel, reason: str, details: dict[str, str]) -> None:
        self.session.add(AuditEventModel(organization_id=actor.organization_id, actor_user_id=actor.id, action=action, entity_type="rescue_task", entity_id=task.id, reason=reason, details=details))

