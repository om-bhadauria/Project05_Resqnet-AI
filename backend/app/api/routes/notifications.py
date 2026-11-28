from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.notifications.repository import SqlAlchemyAlertRepository
from app.notifications.schemas import (
    CitizenPreferenceEnvelope,
    CitizenPreferenceUpdate,
)


router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/preferences", response_model=CitizenPreferenceEnvelope)
def get_preferences(
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> CitizenPreferenceEnvelope:
    """Read the authenticated citizen's notification preferences and consent."""
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    data = repo.get_citizen_preferences(user)
    return CitizenPreferenceEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )


@router.put("/preferences", response_model=CitizenPreferenceEnvelope)
def update_preferences(
    payload: CitizenPreferenceUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> CitizenPreferenceEnvelope:
    """Update notification preferences, contact details, and explicit consent."""
    repo = SqlAlchemyAlertRepository(session, user.organization_id)
    data = repo.update_citizen_preferences(user, payload)
    commit_or_raise(session)
    return CitizenPreferenceEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id).model_dump(),
    )
