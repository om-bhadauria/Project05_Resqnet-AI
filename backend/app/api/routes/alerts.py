from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_optional, get_session, require_roles
from app.api.schemas import ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import AuditEventModel, UserModel
from app.incidents.repository import IncidentNotFoundError
from app.incidents.schemas import AuditEventResponse, AuditListEnvelope
from app.notifications.providers import get_notification_provider
from app.notifications.repository import (
    AlertEligibilityError,
    AlertNotFoundError,
    AlertWorkflowError,
    SqlAlchemyAlertRepository,
)
from app.notifications.schemas import (
    AlertApprovalRequest,
    AlertCreate,
    AlertDeliveriesEnvelope,
    AlertDeliveriesResponse,
    AlertDispatchRequest,
    AlertEnvelope,
    AlertListEnvelope,
    IntentStatusEnvelope,
    IntentStatusUpdate,
)


router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.post("", response_model=AlertEnvelope, status_code=status.HTTP_201_CREATED)
def create_alert_draft(
    payload: AlertCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "rescue_operator")),
) -> AlertEnvelope:
    """Create a new emergency alert draft.

    Only emergency coordinators and rescue operators may create an alert.
    The supporting incident must be verified or corroborated.
    This endpoint never delivers an alert.
    """
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    try:
        data = repo.create_draft(payload, user)
        commit_or_raise(session)
    except IncidentNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err
    except AlertEligibilityError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        ) from err

    return AlertEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.get("", response_model=AlertListEnvelope)
def list_alerts(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    severity_filter: str | None = Query(default=None, alias="severity"),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> AlertListEnvelope:
    """List disaster alerts.

    If authenticated as an operator or coordinator, returns tenant-scoped alerts
    including drafts and approval status.
    If unauthenticated or citizen, returns only active, approved public alerts.
    """
    if user and user.role in ("coordinator", "rescue_operator", "verifier"):
        repo = SqlAlchemyAlertRepository(session, user.organization_id)
        data = repo.list_for_organization(
            user.organization_id,
            status=status_filter,
            severity=severity_filter,
        )
    else:
        repo = SqlAlchemyAlertRepository(session)
        data = repo.list_public()

    return AlertListEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.get("/{alert_id}", response_model=AlertEnvelope)
def get_alert(
    alert_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> AlertEnvelope:
    """Read a single alert."""
    if user and user.role in ("coordinator", "rescue_operator", "verifier"):
        repo = SqlAlchemyAlertRepository(session, user.organization_id)
        try:
            model = repo.get_alert_model(alert_id)
            data = repo._alert_response(model)
        except AlertNotFoundError as err:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(err),
            ) from err
    else:
        repo = SqlAlchemyAlertRepository(session)
        try:
            data = repo.get_public(alert_id)
        except AlertNotFoundError as err:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=str(err),
            ) from err

    return AlertEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.post("/{alert_id}/approve", response_model=AlertEnvelope)
def approve_alert(
    alert_id: UUID,
    payload: AlertApprovalRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "administrator")),
) -> AlertEnvelope:
    """Approve a draft disaster alert.

    Requires coordinator or administrator role.
    Moves alert to approved status, enabling operational dispatch.
    """
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    try:
        data = repo.approve(alert_id, payload.reason, user)
        commit_or_raise(session)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err
    except AlertWorkflowError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        ) from err

    return AlertEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.post("/{alert_id}/dispatch", response_model=AlertDeliveriesEnvelope)
def dispatch_alert(
    alert_id: UUID,
    payload: AlertDispatchRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "rescue_operator")),
) -> AlertDeliveriesEnvelope:
    """Dispatch an approved disaster alert to targeted, consented citizens.

    Executes Haversine radius filtering against consented citizen preferences.
    Simulated alerts block external network delivery.
    """
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    provider = get_notification_provider(request.app.state.settings)
    try:
        alert_data, stats = repo.dispatch(alert_id, payload.reason, user, provider)
        attempts, _ = repo.get_deliveries(alert_id, user.organization_id)
        commit_or_raise(session)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err
    except AlertWorkflowError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        ) from err

    return AlertDeliveriesEnvelope(
        data=AlertDeliveriesResponse(stats=stats, attempts=attempts),
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.post("/{alert_id}/retry", response_model=AlertDeliveriesEnvelope)
def retry_alert_deliveries(
    alert_id: UUID,
    payload: AlertDispatchRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "rescue_operator")),
) -> AlertDeliveriesEnvelope:
    """Retry retryable failed delivery attempts for an alert."""
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    provider = get_notification_provider(request.app.state.settings)
    try:
        alert_data, stats = repo.retry_failed(alert_id, payload.reason, user, provider)
        attempts, _ = repo.get_deliveries(alert_id, user.organization_id)
        commit_or_raise(session)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err
    except AlertWorkflowError as err:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(err),
        ) from err

    return AlertDeliveriesEnvelope(
        data=AlertDeliveriesResponse(stats=stats, attempts=attempts),
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.get("/{alert_id}/deliveries", response_model=AlertDeliveriesEnvelope)
def get_alert_deliveries(
    alert_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "rescue_operator")),
) -> AlertDeliveriesEnvelope:
    """Authorized view of recipient delivery attempts and statistics."""
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    try:
        attempts, stats = repo.get_deliveries(alert_id, user.organization_id)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err

    return AlertDeliveriesEnvelope(
        data=AlertDeliveriesResponse(stats=stats, attempts=attempts),
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.post("/{alert_id}/intent-status", response_model=IntentStatusEnvelope)
def record_intent_status(
    alert_id: UUID,
    payload: IntentStatusUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> IntentStatusEnvelope:
    """Record user-initiated intent lifecycle transitions (e.g. messaging_app_opened, cancelled, failed).

    Provides honest ₹0 delivery tracking: launching an external SMS app transitions
    status to 'messaging_app_opened', explicitly preventing false 'delivered' claims.
    """
    repo = SqlAlchemyAlertRepository(session)
    try:
        alert = repo.get_alert_model(alert_id)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err

    # Resolve actor
    actor = user
    if actor is None:
        actor = session.get(UserModel, alert.created_by_user_id)
        if actor is None:
            from sqlalchemy import select
            stmt = select(UserModel).where(UserModel.organization_id == alert.organization_id)
            actor = session.scalar(stmt)

    if actor is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot resolve actor for intent status tracking.",
        )

    attempt_resp = repo.record_intent_status(alert_id, payload, actor)
    commit_or_raise(session)

    return IntentStatusEnvelope(
        data=attempt_resp,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.get("/{alert_id}/audit", response_model=AuditListEnvelope)
def get_alert_audit(
    alert_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("coordinator", "rescue_operator")),
) -> AuditListEnvelope:
    """Retrieve audit history for an alert."""
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    try:
        repo.get_alert_model(alert_id)
    except AlertNotFoundError as err:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(err),
        ) from err

    from sqlalchemy import select
    events = session.scalars(
        select(AuditEventModel)
        .where(
            AuditEventModel.entity_type == "alert",
            AuditEventModel.entity_id == str(alert_id),
            AuditEventModel.organization_id == user.organization_id,
        )
        .order_by(AuditEventModel.created_at.asc())
    ).all()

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
