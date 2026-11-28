"""Manual live-refresh endpoints.

There is deliberately no automatic trigger and no arbitrary-URL parameter.
The only accepted input is an optional list of code-registered provider
identifiers. A request creates a bounded server-side job and returns
immediately; the website polls the job status.

Every route is restricted to the existing ``rescue_operator`` role: the
narrowest registered role that represents an operator authorized to control
ingestion. Authentication is the same bearer-token mechanism used by the rest
of the operator API; no new role, permission, or token format is introduced.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request

from app.api.dependencies import require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.models import UserModel
from app.ingestion.refresh import (
    RefreshActor,
    RefreshService,
    RefreshStorageUnavailableError,
)
from app.ingestion.refresh_schemas import (
    RefreshJobEnvelope,
    RefreshJobListEnvelope,
    RefreshRequest,
    RefreshStatusEnvelope,
)


router = APIRouter(prefix="/ingestion/refresh", tags=["live refresh"])

INGESTION_OPERATOR_ROLES = ("rescue_operator",)


def _service(request: Request) -> RefreshService:
    service = getattr(request.app.state, "refresh_service", None)
    if service is None:
        raise RefreshStorageUnavailableError(
            "Manual refresh is not configured on this server."
        )
    return service


@router.get("/status", response_model=RefreshStatusEnvelope)
def refresh_status(
    request: Request,
    user: UserModel = Depends(require_roles(*INGESTION_OPERATOR_ROLES)),
) -> RefreshStatusEnvelope:
    """Current active job, latest job, and cooldown. Never starts a job."""

    return RefreshStatusEnvelope(
        data=_service(request).status(),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("", response_model=RefreshJobListEnvelope)
def list_refresh_jobs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10_000),
    user: UserModel = Depends(require_roles(*INGESTION_OPERATOR_ROLES)),
) -> RefreshJobListEnvelope:
    data, total = _service(request).list(limit=limit, offset=offset)
    return RefreshJobListEnvelope(
        data=data,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(data),
            total=total,
        ),
    )


@router.post("", response_model=RefreshJobEnvelope, status_code=202)
def start_refresh(
    request: Request,
    body: RefreshRequest | None = Body(default=None),
    user: UserModel = Depends(require_roles(*INGESTION_OPERATOR_ROLES)),
) -> RefreshJobEnvelope:
    """Queue a manual refresh through the registered provider adapters.

    Returns ``202`` with the queued job. ``401``/``403`` mean the caller is not
    an authorized ingestion operator. ``409`` means another job is active;
    ``429`` means the post-run cooldown or the request rate limit applies. The
    request never waits for provider feeds to finish.
    """

    providers = body.providers if body is not None else None
    job = _service(request).start(
        providers,
        actor=RefreshActor(user_id=user.id, organization_id=user.organization_id),
    )
    return RefreshJobEnvelope(
        data=job,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{job_id}", response_model=RefreshJobEnvelope)
def get_refresh_job(
    job_id: UUID,
    request: Request,
    user: UserModel = Depends(require_roles(*INGESTION_OPERATOR_ROLES)),
) -> RefreshJobEnvelope:
    return RefreshJobEnvelope(
        data=_service(request).get(str(job_id)),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
