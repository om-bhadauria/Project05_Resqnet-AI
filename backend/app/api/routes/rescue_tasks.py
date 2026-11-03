from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.incidents.schemas import AuditEventResponse, AuditListEnvelope
from app.rescue_coordination.repository import RescueRepository
from app.rescue_coordination.schemas import (
    AssignmentRequest,
    RescueTaskCreate,
    RescueTaskAssignmentListEnvelope,
    RescueTaskEnvelope,
    RescueTaskListEnvelope,
    RescueTeamListEnvelope,
    TaskStatusRequest,
)


router = APIRouter(tags=["rescue coordination"])


@router.get("/rescue-teams", response_model=RescueTeamListEnvelope)
def list_teams(request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> RescueTeamListEnvelope:
    return RescueTeamListEnvelope(data=RescueRepository(session, user.organization_id).teams(), meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/rescue-tasks", response_model=RescueTaskListEnvelope)
def list_tasks(request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> RescueTaskListEnvelope:
    return RescueTaskListEnvelope(data=RescueRepository(session, user.organization_id).tasks(), meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/rescue-tasks", response_model=RescueTaskEnvelope, status_code=status.HTTP_201_CREATED)
def create_task(payload: RescueTaskCreate, request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> RescueTaskEnvelope:
    data = RescueRepository(session, user.organization_id).create_task(payload, user)
    commit_or_raise(session)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/rescue-tasks/{task_id}/assignments", response_model=RescueTaskEnvelope)
def assign_task(task_id: str, payload: AssignmentRequest, request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> RescueTaskEnvelope:
    data = RescueRepository(session, user.organization_id).assign(task_id, payload, user)
    commit_or_raise(session)
    return RescueTaskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/rescue-tasks/{task_id}/status", response_model=RescueTaskEnvelope)
def change_task_status(task_id: str, payload: TaskStatusRequest, request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> RescueTaskEnvelope:
    data = RescueRepository(session, user.organization_id).change_status(task_id, payload.status, payload.reason, user)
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
    user: UserModel = Depends(require_roles("rescue_operator")),
) -> RescueTaskAssignmentListEnvelope:
    return RescueTaskAssignmentListEnvelope(
        data=RescueRepository(session, user.organization_id).assignment_history(task_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/rescue-tasks/{task_id}/audit", response_model=AuditListEnvelope)
def task_audit(task_id: str, request: Request, session: Session = Depends(get_session), user: UserModel = Depends(require_roles("rescue_operator"))) -> AuditListEnvelope:
    events = RescueRepository(session, user.organization_id).audit_events(task_id)
    return AuditListEnvelope(data=[AuditEventResponse(id=item.id, action=item.action, entity_type=item.entity_type, entity_id=item.entity_id, actor_user_id=item.actor_user_id, reason=item.reason, details=item.details, created_at=item.created_at) for item in events], meta=ResponseMeta(request_id=request.state.request_id))

