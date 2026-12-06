"""Manual live-refresh endpoints.

There is deliberately no automatic trigger and no arbitrary-URL parameter.
The only accepted input is an optional list of code-registered provider
identifiers (``gdacs``, ``eonet``, ``usgs``). A request creates one bounded
server-side job and returns immediately; clients poll the job status.

Phase 1 permits public visitors on Data Sources to inspect provider refresh
state and trigger manual refreshes without operator sign-in, protected by
per-client rate limiting, shared database global rolling-window rate limits,
post-run cooldown, single-flight concurrency fencing, and strict schema
validation. Privileged operational routes (verification, rescue tasks, alerts,
satellite, and user management) remain authenticated and role-enforced.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, Request

from app.api.dependencies import get_current_user_optional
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


def _service(request: Request) -> RefreshService:
    service = getattr(request.app.state, "refresh_service", None)
    if service is None:
        raise RefreshStorageUnavailableError(
            "Manual refresh is not configured on this server."
        )
    return service


@router.get("/status", response_model=RefreshStatusEnvelope)
def refresh_status(request: Request) -> RefreshStatusEnvelope:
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
    user: UserModel | None = Depends(get_current_user_optional),
) -> RefreshJobEnvelope:
    """Queue a manual refresh through the registered provider adapters.

    Permitted for both public visitors and authenticated operators. ``409``
    means another job is active; ``429`` means the post-run cooldown or rate
    limit applies. ``422`` rejects unknown or duplicate provider IDs. The
    request never waits for provider feeds to finish.
    """

    providers = body.providers if body is not None else None
    actor = (
        RefreshActor(user_id=user.id, organization_id=user.organization_id)
        if user is not None
        else None
    )
    job = _service(request).start(providers, actor=actor)
    return RefreshJobEnvelope(
        data=job,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{job_id}", response_model=RefreshJobEnvelope)
def get_refresh_job(job_id: UUID, request: Request) -> RefreshJobEnvelope:
    return RefreshJobEnvelope(
        data=_service(request).get(str(job_id)),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
