from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import RescueTeamModel, UserModel
from app.incidents.schemas import AuditEventResponse, AuditListEnvelope
from app.rescue_coordination.notifications import RescueNotificationDispatcher
from app.rescue_coordination.repository import RescueRepository
from app.rescue_coordination.schemas import (
    AdvisoryMatchEnvelope,
    AssignmentRequest,
    RescueSummaryEnvelope,
    RescueTaskAssignmentListEnvelope,
    RescueTaskCreate,
    RescueTaskEnvelope,
    RescueTaskListEnvelope,
    RescueTeamCreate,
    RescueTeamEnvelope,
    RescueTeamListEnvelope,
    RescueTeamUpdate,
    TaskFacilityAssociationRequest,
    TaskPriorityOverrideRequest,
    TaskShelterAssociationRequest,
    TaskStatusRequest,
    TeamAvailabilityRequest,
)


router = APIRouter(tags=["rescue coordination"])

COORDINATOR_ROLES = ("rescue_operator", "coordinator", "administrator")
_NOTIFICATION_DISPATCHER = RescueNotificationDispatcher()


def _notify_after_commit(
    session: Session,
    event_kind: str,
    repo: RescueRepository,
    task_id: str,
) -> str:
    task = repo.get_task(task_id)
    team = session.get(RescueTeamModel, task.assigned_team_id) if task.assigned_team_id else None
    return _NOTIFICATION_DISPATCHER.dispatch_task_event(
        event_kind=event_kind,
        task=task,
        team=team,
    )


@router.get("/rescue-teams", response_model=RescueTeamListEnvelope)
def list_teams(
    request: Request,
    availability: str | None = None,
    specialization: str | None = None,
    q: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTeamListEnvelope:
    repo = RescueRepository(session, user.organization_id)
    items, total = repo.teams_page(
        availability=availability,
        specialization=specialization,
        search=q,
        limit=limit,
        offset=offset,
    )
    meta: ResponseMeta | PaginatedResponseMeta
    if limit is not None or offset > 0:
        meta = PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit or len(items),
            offset=offset,
            count=len(items),
            total=total,
        )
    else:
        meta = ResponseMeta(request_id=request.state.request_id)
    return RescueTeamListEnvelope(data=items, meta=meta)


@router.post("/rescue-teams", response_model=RescueTeamEnvelope, status_code=status.HTTP_201_CREATED)
def create_team(
    payload: RescueTeamCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTeamEnvelope:
    data = RescueRepository(session, user.organization_id).create_team(payload, user)
    commit_or_raise(session)
    return RescueTeamEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-teams/{team_id}", response_model=RescueTeamEnvelope)
def update_team(
    team_id: str,
    payload: RescueTeamUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTeamEnvelope:
    data = RescueRepository(session, user.organization_id).update_team(team_id, payload, user)
    commit_or_raise(session)
    return RescueTeamEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-teams/{team_id}/availability", response_model=RescueTeamEnvelope)
def change_team_availability(
    team_id: str,
    payload: TeamAvailabilityRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTeamEnvelope:
    data = RescueRepository(session, user.organization_id).change_team_availability(
        team_id,
        payload.availability,
        payload.reason,
        user,
    )
    commit_or_raise(session)
    return RescueTeamEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/rescue-tasks/public-summary", response_model=RescueSummaryEnvelope)
def public_rescue_summary(
    request: Request,
    session: Session = Depends(get_session),
) -> RescueSummaryEnvelope:
    # Public read-only summary: explicitly redacted aggregate counts only;
    # zero team roster identities, zero contact references, zero PII.
    data = RescueRepository(session, "").summary(public_redacted=True)
    return RescueSummaryEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/rescue-tasks/summary", response_model=RescueSummaryEnvelope)
def organization_rescue_summary(
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueSummaryEnvelope:
    data = RescueRepository(session, user.organization_id).summary(public_redacted=False)
    return RescueSummaryEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/rescue-tasks/advisory-matches", response_model=AdvisoryMatchEnvelope)
def advisory_team_matching(
    request: Request,
    incident_id: str = Query(min_length=36, max_length=36),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> AdvisoryMatchEnvelope:
    data = RescueRepository(session, user.organization_id).advisory_matches(incident_id)
    return AdvisoryMatchEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/rescue-tasks", response_model=RescueTaskListEnvelope)
def list_tasks(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = None,
    incident_id: str | None = None,
    team_id: str | None = None,
    is_demo: bool | None = None,
    q: str | None = None,
    limit: int | None = Query(default=None, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskListEnvelope:
    items, total = RescueRepository(session, user.organization_id).tasks_page(
        status_filter=status_filter,
        priority_filter=priority,
        incident_id=incident_id,
        team_id=team_id,
        is_demo=is_demo,
        search=q,
        limit=limit,
        offset=offset,
    )
    meta: ResponseMeta | PaginatedResponseMeta
    if limit is not None or offset > 0:
        meta = PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit or len(items),
            offset=offset,
            count=len(items),
            total=total,
        )
    else:
        meta = ResponseMeta(request_id=request.state.request_id)
    return RescueTaskListEnvelope(data=items, meta=meta)


@router.get("/rescue-tasks/{task_id}", response_model=RescueTaskEnvelope)
def get_task(
    task_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    data = RescueRepository(session, user.organization_id).get_task_response(task_id)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/rescue-tasks", response_model=RescueTaskEnvelope, status_code=status.HTTP_201_CREATED)
def create_task(
    payload: RescueTaskCreate,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.create_task(payload, user, idempotency_key=idempotency_key)
    commit_or_raise(session)
    if data.assigned_team_id:
        notification_status = _notify_after_commit(session, "task_assigned", repo, data.id)
        data = data.model_copy(update={"notification_status": notification_status})
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/rescue-tasks/{task_id}/assignments", response_model=RescueTaskEnvelope)
def assign_task(
    task_id: str,
    payload: AssignmentRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.assign(task_id, payload, user)
    commit_or_raise(session)
    notification_status = _notify_after_commit(session, "task_assigned", repo, data.id)
    data = data.model_copy(update={"notification_status": notification_status})
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-tasks/{task_id}/status", response_model=RescueTaskEnvelope)
def change_task_status(
    task_id: str,
    payload: TaskStatusRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.change_status(
        task_id,
        payload.status,
        payload.reason,
        user,
        completion_notes=payload.completion_notes,
        outcome=payload.outcome.value if payload.outcome else None,
        expected_version=payload.expected_version,
    )
    commit_or_raise(session)
    if payload.status.value in {"accepted", "en_route", "on_scene", "completed", "cancelled", "rejected"}:
        notification_status = _notify_after_commit(
            session,
            f"task_{payload.status.value}",
            repo,
            data.id,
        )
        data = data.model_copy(update={"notification_status": notification_status})
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-tasks/{task_id}/priority", response_model=RescueTaskEnvelope)
def override_task_priority(
    task_id: str,
    payload: TaskPriorityOverrideRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.override_priority(
        task_id,
        payload.priority,
        payload.reason,
        user,
        expected_version=payload.expected_version,
    )
    commit_or_raise(session)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-tasks/{task_id}/facility", response_model=RescueTaskEnvelope)
def associate_task_facility(
    task_id: str,
    payload: TaskFacilityAssociationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.associate_facility(
        task_id,
        payload.destination_facility_id,
        payload.reason,
        user,
        expected_version=payload.expected_version,
    )
    commit_or_raise(session)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-tasks/{task_id}/shelter", response_model=RescueTaskEnvelope)
def associate_task_shelter(
    task_id: str,
    payload: TaskShelterAssociationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskEnvelope:
    repo = RescueRepository(session, user.organization_id)
    data = repo.associate_shelter(
        task_id,
        payload.destination_shelter_id,
        payload.reason,
        user,
        expected_version=payload.expected_version,
    )
    commit_or_raise(session)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get(
    "/rescue-tasks/{task_id}/assignments",
    response_model=RescueTaskAssignmentListEnvelope,
)
def assignment_history(
    task_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> RescueTaskAssignmentListEnvelope:
    return RescueTaskAssignmentListEnvelope(
        data=RescueRepository(session, user.organization_id).assignment_history(task_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/rescue-tasks/{task_id}/audit", response_model=AuditListEnvelope)
def task_audit(
    task_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*COORDINATOR_ROLES)),
) -> AuditListEnvelope:
    events = RescueRepository(session, user.organization_id).audit_events(task_id)
    return AuditListEnvelope(
        data=[
            AuditEventResponse(
                id=item.id,
                action=item.action,
                entity_type=item.entity_type,
                entity_id=item.entity_id,
                actor_user_id=item.actor_user_id,
                reason=item.reason,
                details=item.details,
                created_at=item.created_at,
            )
            for item in events
        ],
        meta=ResponseMeta(request_id=request.state.request_id),
    )
