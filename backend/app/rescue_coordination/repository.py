from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.models import (
    AuditEventModel,
    IncidentModel,
    MedicalFacilityModel,
    RescueTaskAssignmentModel,
    RescueTaskModel,
    RescueTeamModel,
    ShelterSafeZoneModel,
    UserModel,
)
from app.hospitals.exceptions import HospitalNotFoundError
from app.incidents.repository import IncidentNotFoundError
from app.shelters.exceptions import ShelterNotFoundError
from app.incidents.schemas import VerificationStatus
from app.rescue_coordination.matching import advisory_team_matches
from app.rescue_coordination.prioritization import compute_task_priority
from app.rescue_coordination.schemas import (
    AdvisoryMatchData,
    AssignmentRequest,
    RescueSummaryData,
    RescueTaskAssignmentResponse,
    RescueTaskCreate,
    RescueTaskPriority,
    RescueTaskResponse,
    RescueTaskStatus,
    RescueTeamCreate,
    RescueTeamResponse,
    RescueTeamUpdate,
    TeamAvailability,
)


class RescueTaskNotFoundError(LookupError):
    pass


class RescueTeamNotFoundError(LookupError):
    pass


class RescueWorkflowError(ValueError):
    pass


class InvalidRescueQueryError(ValueError):
    pass


ACTIVE_TASK_STATUSES: frozenset[str] = frozenset(
    {
        RescueTaskStatus.draft.value,
        RescueTaskStatus.pending.value,
        RescueTaskStatus.assigned.value,
        RescueTaskStatus.accepted.value,
        RescueTaskStatus.en_route.value,
        RescueTaskStatus.on_scene.value,
        RescueTaskStatus.in_progress.value,
    }
)

ACTIVE_TEAM_OWNED_TASK_STATUSES: frozenset[str] = frozenset(
    {
        RescueTaskStatus.assigned.value,
        RescueTaskStatus.accepted.value,
        RescueTaskStatus.en_route.value,
        RescueTaskStatus.on_scene.value,
        RescueTaskStatus.in_progress.value,
    }
)

TERMINAL_TASK_STATUSES: frozenset[str] = frozenset(
    {
        RescueTaskStatus.completed.value,
        RescueTaskStatus.cancelled.value,
    }
)

ALLOWED_TASK_TRANSITIONS: dict[str, set[str]] = {
    RescueTaskStatus.draft.value: {
        RescueTaskStatus.pending.value,
        RescueTaskStatus.cancelled.value,
    },
    RescueTaskStatus.pending.value: {
        RescueTaskStatus.cancelled.value,
    },
    RescueTaskStatus.assigned.value: {
        RescueTaskStatus.accepted.value,
        RescueTaskStatus.en_route.value,
        RescueTaskStatus.on_scene.value,
        RescueTaskStatus.in_progress.value,
        RescueTaskStatus.completed.value,
        RescueTaskStatus.cancelled.value,
        RescueTaskStatus.rejected.value,
    },
    RescueTaskStatus.accepted.value: {
        RescueTaskStatus.en_route.value,
        RescueTaskStatus.on_scene.value,
        RescueTaskStatus.in_progress.value,
        RescueTaskStatus.cancelled.value,
        RescueTaskStatus.rejected.value,
    },
    RescueTaskStatus.en_route.value: {
        RescueTaskStatus.on_scene.value,
        RescueTaskStatus.in_progress.value,
        RescueTaskStatus.cancelled.value,
        RescueTaskStatus.rejected.value,
    },
    RescueTaskStatus.on_scene.value: {
        RescueTaskStatus.in_progress.value,
        RescueTaskStatus.completed.value,
        RescueTaskStatus.cancelled.value,
    },
    RescueTaskStatus.in_progress.value: {
        RescueTaskStatus.completed.value,
        RescueTaskStatus.cancelled.value,
    },
    RescueTaskStatus.rejected.value: {
        RescueTaskStatus.pending.value,
        RescueTaskStatus.cancelled.value,
    },
    RescueTaskStatus.completed.value: set(),
    RescueTaskStatus.cancelled.value: set(),
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _normalize_capabilities(
    capability: str,
    specialization: str | None,
    capabilities: list[str] | None,
) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for raw in [*(capabilities or []), capability, specialization or ""]:
        item = raw.strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            merged.append(item)
    return merged


class RescueRepository:
    def __init__(self, session: Session, organization_id: str) -> None:
        self.session = session
        self.organization_id = organization_id

    def _active_task_counts_by_team(self, organization_id: str | None = None) -> dict[str, int]:
        stmt = select(RescueTaskModel.assigned_team_id, func.count(RescueTaskModel.id)).where(
            RescueTaskModel.assigned_team_id.is_not(None),
            RescueTaskModel.status.in_(ACTIVE_TEAM_OWNED_TASK_STATUSES),
        )
        if organization_id is not None:
            stmt = stmt.where(RescueTaskModel.organization_id == organization_id)
        rows = self.session.execute(stmt.group_by(RescueTaskModel.assigned_team_id)).all()
        return {str(team_id): int(count) for team_id, count in rows if team_id}

    def get_team(self, team_id: str) -> RescueTeamModel:
        team = self.session.get(RescueTeamModel, team_id)
        if team is None or team.organization_id != self.organization_id:
            raise RescueTeamNotFoundError(team_id)
        return team

    def teams(
        self,
        *,
        availability: str | None = None,
        specialization: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[RescueTeamResponse]:
        items, _ = self.teams_page(
            availability=availability,
            specialization=specialization,
            search=search,
            limit=limit,
            offset=offset,
        )
        return items

    def teams_page(
        self,
        *,
        availability: str | None = None,
        specialization: str | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[list[RescueTeamResponse], int]:
        stmt = select(RescueTeamModel).where(
            RescueTeamModel.organization_id == self.organization_id
        )
        if availability:
            valid = {item.value for item in TeamAvailability}
            if availability not in valid:
                raise InvalidRescueQueryError(f"Unsupported availability filter '{availability}'.")
            stmt = stmt.where(RescueTeamModel.availability == availability)
        if specialization:
            pattern = f"%{specialization.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(RescueTeamModel.capability).like(pattern),
                    func.lower(func.coalesce(RescueTeamModel.specialization, "")).like(pattern),
                )
            )
        if search:
            pattern = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(RescueTeamModel.name).like(pattern),
                    func.lower(RescueTeamModel.capability).like(pattern),
                    func.lower(func.coalesce(RescueTeamModel.specialization, "")).like(pattern),
                    func.lower(func.coalesce(RescueTeamModel.operating_area, "")).like(pattern),
                    func.lower(func.coalesce(RescueTeamModel.team_leader, "")).like(pattern),
                )
            )

        all_matching = self.session.scalars(stmt.order_by(RescueTeamModel.name.asc())).all()
        total = len(all_matching)
        sliced = (
            all_matching[offset : offset + limit]
            if limit is not None
            else all_matching[offset:]
        )
        counts = self._active_task_counts_by_team(self.organization_id)
        return [self._team_response(team, counts.get(team.id, 0)) for team in sliced], total

    def create_team(self, payload: RescueTeamCreate, actor: UserModel) -> RescueTeamResponse:
        existing = self.session.scalar(
            select(RescueTeamModel).where(
                RescueTeamModel.organization_id == actor.organization_id,
                func.lower(RescueTeamModel.name) == payload.name.lower(),
            )
        )
        if existing is not None:
            raise RescueWorkflowError(
                f"A rescue team named '{payload.name}' already exists in this organization."
            )
        if payload.availability in {
            TeamAvailability.assigned,
            TeamAvailability.en_route,
            TeamAvailability.on_scene,
        }:
            raise RescueWorkflowError(
                "Newly registered teams cannot start in an assigned or en-route state without a task."
            )

        now = _utc_now()
        capabilities = _normalize_capabilities(
            payload.capability, payload.specialization, payload.capabilities
        )
        team = RescueTeamModel(
            organization_id=actor.organization_id,
            name=payload.name,
            capability=payload.capability,
            specialization=payload.specialization or payload.capability,
            capabilities=capabilities,
            team_leader=payload.team_leader,
            member_count=payload.member_count,
            contact_reference=payload.contact_reference,
            operating_area=payload.operating_area,
            latitude=payload.latitude,
            longitude=payload.longitude,
            availability=payload.availability.value,
            is_demo=payload.is_demo,
            status_updated_at=now,
            created_at=now,
            updated_at=now,
        )
        self.session.add(team)
        try:
            self.session.flush()
        except IntegrityError as exc:
            self.session.rollback()
            raise RescueWorkflowError(
                f"A rescue team named '{payload.name}' already exists in this organization."
            ) from exc

        self._team_audit(
            actor,
            "rescue_team.created",
            team,
            payload.reason,
            {
                "availability": team.availability,
                "capability": team.capability,
                "classification": "demo" if team.is_demo else "operational",
            },
        )
        return self._team_response(team, 0)

    def update_team(
        self,
        team_id: str,
        payload: RescueTeamUpdate,
        actor: UserModel,
    ) -> RescueTeamResponse:
        team = self.get_team(team_id)
        if payload.name is not None and payload.name.lower() != team.name.lower():
            conflict = self.session.scalar(
                select(RescueTeamModel).where(
                    RescueTeamModel.organization_id == actor.organization_id,
                    func.lower(RescueTeamModel.name) == payload.name.lower(),
                    RescueTeamModel.id != team.id,
                )
            )
            if conflict is not None:
                raise RescueWorkflowError(
                    f"A rescue team named '{payload.name}' already exists in this organization."
                )
            team.name = payload.name
        if payload.capability is not None:
            team.capability = payload.capability
        if payload.specialization is not None:
            team.specialization = payload.specialization
        if payload.capabilities is not None or payload.capability is not None or payload.specialization is not None:
            team.capabilities = _normalize_capabilities(
                team.capability,
                team.specialization,
                payload.capabilities if payload.capabilities is not None else team.capabilities,
            )
        if payload.team_leader is not None:
            team.team_leader = payload.team_leader
        if payload.member_count is not None:
            team.member_count = payload.member_count
        if payload.contact_reference is not None:
            team.contact_reference = payload.contact_reference
        if payload.operating_area is not None:
            team.operating_area = payload.operating_area
        if payload.latitude is not None and payload.longitude is not None:
            team.latitude = payload.latitude
            team.longitude = payload.longitude

        team.updated_at = _utc_now()
        self._team_audit(
            actor,
            "rescue_team.updated",
            team,
            payload.reason,
            {
                "availability": team.availability,
                "capability": team.capability,
            },
        )
        counts = self._active_task_counts_by_team(self.organization_id)
        return self._team_response(team, counts.get(team.id, 0))

    def change_team_availability(
        self,
        team_id: str,
        availability: TeamAvailability,
        reason: str,
        actor: UserModel,
    ) -> RescueTeamResponse:
        team = self.get_team(team_id)
        counts = self._active_task_counts_by_team(self.organization_id)
        active_count = counts.get(team.id, 0)
        if active_count > 0 and availability in {
            TeamAvailability.available,
            TeamAvailability.monitoring,
            TeamAvailability.unavailable,
            TeamAvailability.offline,
        }:
            raise RescueWorkflowError(
                "Cannot change availability while the team holds an active rescue task. "
                "Complete, cancel, or reassign the task first."
            )
        previous = team.availability
        now = _utc_now()
        team.availability = availability.value
        team.status_updated_at = now
        team.updated_at = now
        self._team_audit(
            actor,
            "rescue_team.availability_changed",
            team,
            reason,
            {"from": previous, "to": availability.value},
        )
        return self._team_response(team, active_count)

    def tasks(
        self,
        *,
        status_filter: str | None = None,
        priority_filter: str | None = None,
        incident_id: str | None = None,
        team_id: str | None = None,
        is_demo: bool | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[RescueTaskResponse]:
        items, _ = self.tasks_page(
            status_filter=status_filter,
            priority_filter=priority_filter,
            incident_id=incident_id,
            team_id=team_id,
            is_demo=is_demo,
            search=search,
            limit=limit,
            offset=offset,
        )
        return items

    def tasks_page(
        self,
        *,
        status_filter: str | None = None,
        priority_filter: str | None = None,
        incident_id: str | None = None,
        team_id: str | None = None,
        is_demo: bool | None = None,
        search: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> tuple[list[RescueTaskResponse], int]:
        stmt = select(RescueTaskModel).where(
            RescueTaskModel.organization_id == self.organization_id
        )
        if status_filter:
            valid_statuses = {item.value for item in RescueTaskStatus}
            if status_filter not in valid_statuses:
                raise InvalidRescueQueryError(f"Unsupported task status '{status_filter}'.")
            stmt = stmt.where(RescueTaskModel.status == status_filter)
        if priority_filter:
            valid_priorities = {item.value for item in RescueTaskPriority}
            if priority_filter not in valid_priorities:
                raise InvalidRescueQueryError(f"Unsupported task priority '{priority_filter}'.")
            stmt = stmt.where(RescueTaskModel.priority == priority_filter)
        if incident_id:
            stmt = stmt.where(RescueTaskModel.incident_id == incident_id)
        if team_id:
            stmt = stmt.where(RescueTaskModel.assigned_team_id == team_id)
        if is_demo is not None:
            stmt = stmt.where(RescueTaskModel.is_demo == is_demo)
        if search:
            pattern = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                or_(
                    func.lower(RescueTaskModel.title).like(pattern),
                    func.lower(func.coalesce(RescueTaskModel.description, "")).like(pattern),
                )
            )

        all_matching = self.session.scalars(
            stmt.order_by(RescueTaskModel.updated_at.desc(), RescueTaskModel.created_at.desc())
        ).all()
        total = len(all_matching)
        sliced = (
            all_matching[offset : offset + limit]
            if limit is not None
            else all_matching[offset:]
        )
        return [self._task_response(task) for task in sliced], total

    def get_task(self, task_id: str) -> RescueTaskModel:
        task = self.session.get(RescueTaskModel, task_id)
        if task is None or task.organization_id != self.organization_id:
            raise RescueTaskNotFoundError(task_id)
        return task

    def get_task_response(self, task_id: str) -> RescueTaskResponse:
        return self._task_response(self.get_task(task_id))

    def create_task(
        self,
        payload: RescueTaskCreate,
        actor: UserModel,
        *,
        idempotency_key: str | None = None,
    ) -> tuple[RescueTaskResponse, RescueTaskModel, RescueTeamModel | None, bool] | RescueTaskResponse:
        effective_key = (idempotency_key or payload.idempotency_key or "").strip() or None
        if effective_key:
            existing = self.session.scalar(
                select(RescueTaskModel).where(
                    RescueTaskModel.organization_id == actor.organization_id,
                    RescueTaskModel.idempotency_key == effective_key,
                )
            )
            if existing is not None:
                return self._task_response(existing)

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

        active_for_incident = self.session.scalar(
            select(func.count(RescueTaskModel.id)).where(
                RescueTaskModel.organization_id == actor.organization_id,
                RescueTaskModel.incident_id == incident.id,
                RescueTaskModel.status.in_(ACTIVE_TASK_STATUSES),
            )
        )
        priority_info = compute_task_priority(
            incident,
            active_task_count=int(active_for_incident or 0),
        )

        initial_status = RescueTaskStatus.draft.value
        if payload.initial_status is not None:
            if payload.initial_status not in {RescueTaskStatus.draft, RescueTaskStatus.pending}:
                raise RescueWorkflowError(
                    "New tasks may only initialize in 'draft' or 'pending' state."
                )
            initial_status = payload.initial_status.value

        resolved_facility_id: str | None = None
        if payload.destination_facility_id is not None:
            facility = self.session.get(MedicalFacilityModel, payload.destination_facility_id)
            if facility is None or facility.organization_id != actor.organization_id:
                raise HospitalNotFoundError(payload.destination_facility_id)
            if facility.verification_status == "rejected":
                raise RescueWorkflowError("Cannot associate a rejected medical facility with a rescue task.")
            resolved_facility_id = facility.id

        resolved_shelter_id: str | None = None
        if payload.destination_shelter_id is not None:
            shelter = self.session.get(ShelterSafeZoneModel, payload.destination_shelter_id)
            if shelter is None or shelter.organization_id != actor.organization_id:
                raise ShelterNotFoundError(payload.destination_shelter_id)
            if shelter.verification_status == "rejected":
                raise RescueWorkflowError("Cannot associate a rejected shelter or safe zone with a rescue task.")
            resolved_shelter_id = shelter.id

        task = RescueTaskModel(
            organization_id=actor.organization_id,
            incident_id=incident.id,
            assigned_team_id=None,
            destination_facility_id=resolved_facility_id,
            destination_shelter_id=resolved_shelter_id,
            created_by_user_id=actor.id,
            title=payload.title,
            description=payload.description,
            priority=payload.priority,
            priority_score=priority_info.score,
            priority_factors=priority_info.factors,
            status=initial_status,
            idempotency_key=effective_key,
            is_demo=incident.is_demo,
            version=1,
        )
        self.session.add(task)
        try:
            self.session.flush()
        except IntegrityError as exc:
            self.session.rollback()
            if effective_key:
                existing = self.session.scalar(
                    select(RescueTaskModel).where(
                        RescueTaskModel.organization_id == actor.organization_id,
                        RescueTaskModel.idempotency_key == effective_key,
                    )
                )
                if existing is not None:
                    return self._task_response(existing)
            raise RescueWorkflowError("Could not persist rescue task due to a concurrent write.") from exc

        self._audit(
            actor,
            "rescue_task.created",
            task,
            payload.reason,
            {
                "status": initial_status,
                "priority": payload.priority,
                "priority_score": str(priority_info.score),
                "classification": "demo" if incident.is_demo else "operational",
            },
        )
        if payload.team_id:
            return self.assign(
                task.id,
                AssignmentRequest(team_id=payload.team_id, reason=payload.reason),
                actor,
            )
        return self._task_response(task)

    def _bump_task_version_and_update(
        self,
        task: RescueTaskModel,
        expected_version: int | None,
        values: dict[str, object],
    ) -> None:
        if expected_version is not None and task.version != expected_version:
            raise RescueWorkflowError(
                "Task version conflict: another update was saved first. Refresh and retry."
            )
        now = _utc_now()
        current_version = int(task.version or 1)
        stmt = (
            update(RescueTaskModel)
            .where(
                RescueTaskModel.id == task.id,
                RescueTaskModel.organization_id == self.organization_id,
                RescueTaskModel.version == current_version,
            )
            .values(version=current_version + 1, updated_at=now, **values)
        )
        result = self.session.execute(stmt)
        if result.rowcount != 1:
            raise RescueWorkflowError(
                "Task was modified concurrently by another operation. Refresh and retry."
            )
        self.session.refresh(task)

    def _release_team_if_idle(self, team_id: str | None, *, exclude_task_id: str) -> None:
        if not team_id:
            return
        remaining = self.session.scalar(
            select(func.count(RescueTaskModel.id)).where(
                RescueTaskModel.organization_id == self.organization_id,
                RescueTaskModel.assigned_team_id == team_id,
                RescueTaskModel.id != exclude_task_id,
                RescueTaskModel.status.in_(ACTIVE_TEAM_OWNED_TASK_STATUSES),
            )
        )
        if int(remaining or 0) == 0:
            now = _utc_now()
            self.session.execute(
                update(RescueTeamModel)
                .where(
                    RescueTeamModel.id == team_id,
                    RescueTeamModel.organization_id == self.organization_id,
                )
                .values(availability=TeamAvailability.available.value, status_updated_at=now, updated_at=now)
            )

    def assign(self, task_id: str, payload: AssignmentRequest, actor: UserModel) -> RescueTaskResponse:
        task = self.get_task(task_id)
        if task.status in TERMINAL_TASK_STATUSES:
            raise RescueWorkflowError("Closed tasks cannot be assigned.")
        team = self.session.get(RescueTeamModel, payload.team_id)
        if team is None or team.organization_id != actor.organization_id:
            raise RescueWorkflowError("Team is not available to this organization.")
        previous_team_id = task.assigned_team_id
        if previous_team_id == team.id and task.status in ACTIVE_TEAM_OWNED_TASK_STATUSES:
            raise RescueWorkflowError("Task is already assigned to this team.")
        if team.availability != TeamAvailability.available.value:
            raise RescueWorkflowError("Team is not currently available.")
        if payload.expected_version is not None and task.version != payload.expected_version:
            raise RescueWorkflowError(
                "Task version conflict: another update was saved first. Refresh and retry."
            )

        now = _utc_now()
        # Atomic conditional claim prevents concurrent double-assignment races.
        claim_result = self.session.execute(
            update(RescueTeamModel)
            .where(
                RescueTeamModel.id == team.id,
                RescueTeamModel.organization_id == actor.organization_id,
                RescueTeamModel.availability == TeamAvailability.available.value,
            )
            .values(
                availability=TeamAvailability.assigned.value,
                status_updated_at=now,
                updated_at=now,
            )
        )
        if claim_result.rowcount != 1:
            raise RescueWorkflowError("Team is not currently available.")

        self._bump_task_version_and_update(
            task,
            payload.expected_version,
            {
                "assigned_team_id": team.id,
                "status": RescueTaskStatus.assigned.value,
            },
        )
        if previous_team_id is not None and previous_team_id != team.id:
            self._release_team_if_idle(previous_team_id, exclude_task_id=task.id)

        self.session.add(
            RescueTaskAssignmentModel(
                rescue_task_id=task.id,
                previous_team_id=previous_team_id,
                assigned_team_id=team.id,
                actor_user_id=actor.id,
                reason=payload.reason,
            )
        )
        self._audit(
            actor,
            "rescue_task.assigned",
            task,
            payload.reason,
            {
                "from_team_id": previous_team_id or "",
                "to_team_id": team.id,
                "version": str(task.version),
            },
        )
        return self._task_response(task)

    def change_status(
        self,
        task_id: str,
        status: RescueTaskStatus,
        reason: str,
        actor: UserModel,
        *,
        completion_notes: str | None = None,
        outcome: str | None = None,
        expected_version: int | None = None,
    ) -> RescueTaskResponse:
        task = self.get_task(task_id)
        if status.value not in ALLOWED_TASK_TRANSITIONS.get(task.status, set()):
            raise RescueWorkflowError("Task status transition is not allowed.")

        previous = task.status
        now = _utc_now()
        update_values: dict[str, object] = {"status": status.value}

        if status == RescueTaskStatus.accepted:
            update_values["accepted_at"] = now
        elif status == RescueTaskStatus.en_route:
            update_values["en_route_at"] = now
        elif status == RescueTaskStatus.on_scene:
            update_values["on_scene_at"] = now
        elif status == RescueTaskStatus.completed:
            update_values["completed_at"] = now
            update_values["completion_notes"] = completion_notes or reason
            update_values["outcome"] = outcome or "resolved_on_site"
        elif status == RescueTaskStatus.cancelled:
            update_values["cancelled_at"] = now
            if completion_notes:
                update_values["completion_notes"] = completion_notes
        elif status == RescueTaskStatus.rejected:
            update_values["rejected_at"] = now
            update_values["rejection_reason"] = reason
        elif (
            status == RescueTaskStatus.pending
            and previous == RescueTaskStatus.rejected.value
        ):
            # Clear the rejecting unit reference when re-queuing while preserving
            # full assignment and audit history records.
            update_values["assigned_team_id"] = None

        self._bump_task_version_and_update(task, expected_version, update_values)

        if task.assigned_team_id:
            if status in {
                RescueTaskStatus.completed,
                RescueTaskStatus.cancelled,
                RescueTaskStatus.rejected,
            }:
                self._release_team_if_idle(task.assigned_team_id, exclude_task_id=task.id)
            elif status in {RescueTaskStatus.en_route, RescueTaskStatus.on_scene}:
                team_status = (
                    TeamAvailability.en_route.value
                    if status == RescueTaskStatus.en_route
                    else TeamAvailability.on_scene.value
                )
                self.session.execute(
                    update(RescueTeamModel)
                    .where(
                        RescueTeamModel.id == task.assigned_team_id,
                        RescueTeamModel.organization_id == self.organization_id,
                    )
                    .values(availability=team_status, status_updated_at=now, updated_at=now)
                )
            elif status in {RescueTaskStatus.accepted, RescueTaskStatus.in_progress}:
                self.session.execute(
                    update(RescueTeamModel)
                    .where(
                        RescueTeamModel.id == task.assigned_team_id,
                        RescueTeamModel.organization_id == self.organization_id,
                    )
                    .values(
                        availability=TeamAvailability.assigned.value,
                        status_updated_at=now,
                        updated_at=now,
                    )
                )

        details = {"from": previous, "to": status.value}
        if outcome:
            details["outcome"] = outcome
        self._audit(actor, "rescue_task.status_changed", task, reason, details)
        return self._task_response(task)

    def override_priority(
        self,
        task_id: str,
        priority: RescueTaskPriority,
        reason: str,
        actor: UserModel,
        *,
        expected_version: int | None = None,
    ) -> RescueTaskResponse:
        task = self.get_task(task_id)
        if task.status in TERMINAL_TASK_STATUSES:
            raise RescueWorkflowError("Cannot change priority of a completed or cancelled task.")
        previous = task.priority
        self._bump_task_version_and_update(
            task,
            expected_version,
            {
                "priority": priority.value,
                "priority_override_reason": reason,
                "priority_overridden_by": actor.id,
            },
        )
        self._audit(
            actor,
            "rescue_task.priority_overridden",
            task,
            reason,
            {"from": previous, "to": priority.value, "version": str(task.version)},
        )
        return self._task_response(task)

    def associate_facility(
        self,
        task_id: str,
        destination_facility_id: str | None,
        reason: str,
        actor: UserModel,
        *,
        expected_version: int | None = None,
    ) -> RescueTaskResponse:
        """Record an advisory destination medical facility on a task without dispatching or reserving beds."""

        task = self.get_task(task_id)
        if task.status in TERMINAL_TASK_STATUSES:
            raise RescueWorkflowError("Cannot update medical destination on a completed or cancelled task.")

        resolved_id: str | None = None
        if destination_facility_id is not None:
            facility = self.session.get(MedicalFacilityModel, destination_facility_id)
            if facility is None or facility.organization_id != self.organization_id:
                raise HospitalNotFoundError(destination_facility_id)
            if facility.verification_status == "rejected":
                raise RescueWorkflowError("Cannot associate a rejected medical facility with a rescue task.")
            resolved_id = facility.id

        previous = task.destination_facility_id or "none"
        self._bump_task_version_and_update(
            task,
            expected_version,
            {"destination_facility_id": resolved_id},
        )
        self._audit(
            actor,
            "rescue_task.facility_associated",
            task,
            reason,
            {"from": previous, "to": resolved_id or "none", "version": str(task.version)},
        )
        return self._task_response(task)

    def associate_shelter(
        self,
        task_id: str,
        destination_shelter_id: str | None,
        reason: str,
        actor: UserModel,
        *,
        expected_version: int | None = None,
    ) -> RescueTaskResponse:
        """Record an advisory destination shelter or safe zone on a task without altering status or dispatching."""

        task = self.get_task(task_id)
        if task.status in TERMINAL_TASK_STATUSES:
            raise RescueWorkflowError("Cannot update evacuation destination on a completed or cancelled task.")

        resolved_id: str | None = None
        if destination_shelter_id is not None:
            shelter = self.session.get(ShelterSafeZoneModel, destination_shelter_id)
            if shelter is None or shelter.organization_id != self.organization_id:
                raise ShelterNotFoundError(destination_shelter_id)
            if shelter.verification_status == "rejected":
                raise RescueWorkflowError("Cannot associate a rejected shelter or safe zone with a rescue task.")
            resolved_id = shelter.id

        previous = task.destination_shelter_id or "none"
        self._bump_task_version_and_update(
            task,
            expected_version,
            {"destination_shelter_id": resolved_id},
        )
        self._audit(
            actor,
            "rescue_task.shelter_associated",
            task,
            reason,
            {"from": previous, "to": resolved_id or "none", "version": str(task.version)},
        )
        return self._task_response(task)

    def advisory_matches(self, incident_id: str) -> AdvisoryMatchData:
        incident = self.session.get(IncidentModel, incident_id)
        if incident is None or incident.organization_id != self.organization_id:
            raise IncidentNotFoundError(incident_id)
        teams = self.session.scalars(
            select(RescueTeamModel)
            .where(RescueTeamModel.organization_id == self.organization_id)
            .order_by(RescueTeamModel.name.asc())
        ).all()
        counts = self._active_task_counts_by_team(self.organization_id)
        incident_active_tasks = int(
            self.session.scalar(
                select(func.count(RescueTaskModel.id)).where(
                    RescueTaskModel.organization_id == self.organization_id,
                    RescueTaskModel.incident_id == incident.id,
                    RescueTaskModel.status.in_(ACTIVE_TASK_STATUSES),
                )
            )
            or 0
        )
        return advisory_team_matches(
            incident,
            teams,
            active_task_counts=counts,
            incident_active_tasks=incident_active_tasks,
        )

    def summary(self, *, public_redacted: bool = False) -> RescueSummaryData:
        task_stmt = select(RescueTaskModel)
        team_stmt = select(RescueTeamModel)
        if not public_redacted:
            task_stmt = task_stmt.where(RescueTaskModel.organization_id == self.organization_id)
            team_stmt = team_stmt.where(RescueTeamModel.organization_id == self.organization_id)

        tasks = self.session.scalars(task_stmt).all()
        teams = self.session.scalars(team_stmt).all()

        status_counts: Counter[str] = Counter(task.status for task in tasks)
        priority_counts: Counter[str] = Counter(task.priority for task in tasks)
        active_tasks = sum(1 for task in tasks if task.status in ACTIVE_TASK_STATUSES)
        active_incidents = {task.incident_id for task in tasks if task.status in ACTIVE_TASK_STATUSES}

        teams_available = sum(
            1 for team in teams if team.availability == TeamAvailability.available.value
        )
        teams_assigned = sum(
            1
            for team in teams
            if team.availability
            in {
                TeamAvailability.assigned.value,
                TeamAvailability.en_route.value,
                TeamAvailability.on_scene.value,
                TeamAvailability.busy.value,
            }
        )
        teams_unavailable = len(teams) - teams_available - teams_assigned
        demo_tasks = sum(1 for task in tasks if task.is_demo)

        disclaimer = (
            "Read-only aggregate operational summary. Excludes personal contact references, "
            "team roster identities, precise coordinates, and citizen PII."
            if public_redacted
            else "Organization-scoped operational summary calculated from recorded task and team states."
        )
        return RescueSummaryData(
            total_tasks=len(tasks),
            active_tasks=active_tasks,
            completed_tasks=status_counts.get(RescueTaskStatus.completed.value, 0),
            cancelled_tasks=status_counts.get(RescueTaskStatus.cancelled.value, 0),
            rejected_tasks=status_counts.get(RescueTaskStatus.rejected.value, 0),
            tasks_by_status=dict(sorted(status_counts.items())),
            tasks_by_priority=dict(sorted(priority_counts.items())),
            teams_total=len(teams),
            teams_available=teams_available,
            teams_assigned=teams_assigned,
            teams_unavailable=teams_unavailable,
            active_incident_count=len(active_incidents),
            demo_tasks=demo_tasks,
            operational_tasks=len(tasks) - demo_tasks,
            computed_at=_utc_now(),
            disclaimer=disclaimer,
        )

    def audit_events(self, task_id: str) -> list[AuditEventModel]:
        self.get_task(task_id)
        return self.session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.entity_type == "rescue_task",
                AuditEventModel.entity_id == task_id,
                AuditEventModel.organization_id == self.organization_id,
            )
            .order_by(AuditEventModel.created_at.asc(), AuditEventModel.id.asc())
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

    def _team_response(self, team: RescueTeamModel, active_task_count: int) -> RescueTeamResponse:
        return RescueTeamResponse(
            id=team.id,
            name=team.name,
            capability=team.capability,
            specialization=team.specialization,
            capabilities=list(team.capabilities or [team.capability]),
            team_leader=team.team_leader,
            member_count=int(team.member_count or 1),
            contact_reference=team.contact_reference,
            operating_area=team.operating_area,
            latitude=team.latitude,
            longitude=team.longitude,
            availability=TeamAvailability(team.availability),
            active_task_count=active_task_count,
            is_demo=team.is_demo,
            status_updated_at=team.status_updated_at,
            created_at=team.created_at,
            updated_at=team.updated_at,
        )

    def _task_response(
        self,
        task: RescueTaskModel,
        *,
        notification_status: str | None = None,
    ) -> RescueTaskResponse:
        return RescueTaskResponse(
            id=task.id,
            incident_id=task.incident_id,
            assigned_team_id=task.assigned_team_id,
            destination_facility_id=task.destination_facility_id,
            destination_shelter_id=task.destination_shelter_id,
            title=task.title,
            description=task.description,
            priority=task.priority,
            priority_score=task.priority_score,
            priority_factors=task.priority_factors,
            priority_override_reason=task.priority_override_reason,
            priority_overridden_by=task.priority_overridden_by,
            status=RescueTaskStatus(task.status),
            completion_notes=task.completion_notes,
            outcome=task.outcome,
            rejection_reason=task.rejection_reason,
            version=int(task.version or 1),
            is_demo=task.is_demo,
            accepted_at=task.accepted_at,
            en_route_at=task.en_route_at,
            on_scene_at=task.on_scene_at,
            completed_at=task.completed_at,
            cancelled_at=task.cancelled_at,
            rejected_at=task.rejected_at,
            created_at=task.created_at,
            updated_at=task.updated_at,
            notification_status=notification_status,
        )

    def _audit(
        self,
        actor: UserModel,
        action: str,
        task: RescueTaskModel,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self.session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action=action,
                entity_type="rescue_task",
                entity_id=task.id,
                reason=reason,
                details={str(k): str(v) for k, v in details.items()},
            )
        )

    def _team_audit(
        self,
        actor: UserModel,
        action: str,
        team: RescueTeamModel,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self.session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action=action,
                entity_type="rescue_team",
                entity_id=team.id,
                reason=reason,
                details={str(k): str(v) for k, v in details.items()},
            )
        )
