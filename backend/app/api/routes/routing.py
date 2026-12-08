from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_optional, get_session, require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.routing.providers import RoutingProvider, build_routing_provider
from app.routing.schemas import (
    RoadClosureCreateRequest,
    RoadClosureEnvelope,
    RoadClosureListEnvelope,
    RoadClosureVerificationRequest,
    RouteAssessmentEnvelope,
    RouteAssessmentListEnvelope,
    RouteCalculateRequest,
    RouteCalculationEnvelope,
    RoutingProviderStatusEnvelope,
)
from app.routing.service import SafeRoutingService


router = APIRouter(prefix="/routing", tags=["safe routing"])

ROUTING_OPS_ROLES = ("verifier", "rescue_operator", "coordinator", "administrator")


def get_routing_now() -> datetime:
    """Injected clock dependency for deterministic Safe Routing tests."""
    return datetime.now(timezone.utc)


def get_routing_provider(request: Request) -> RoutingProvider:
    """Resolve configured routing provider from settings (overridable in tests)."""
    override = getattr(request.app.state, "routing_provider", None)
    if override is not None:
        return override
    return build_routing_provider(request.app.state.settings)


def _routing_service(
    *,
    request: Request,
    session: Session,
    provider: RoutingProvider,
    now: datetime,
) -> SafeRoutingService:
    return SafeRoutingService(
        session=session,
        settings=request.app.state.settings,
        provider=provider,
        now=now,
    )


@router.get("/provider", response_model=RoutingProviderStatusEnvelope)
def get_provider_status(
    request: Request,
    session: Session = Depends(get_session),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RoutingProviderStatusEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    return RoutingProviderStatusEnvelope(
        data=service.provider_status(),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("/calculate", response_model=RouteCalculationEnvelope)
def calculate_safe_route(
    payload: RouteCalculateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RouteCalculationEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    data = service.calculate_route(payload, actor=user)
    if payload.persist_assessment:
        commit_or_raise(session)
    return RouteCalculationEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/assessments", response_model=RouteAssessmentListEnvelope)
def list_route_assessments(
    request: Request,
    rescue_task_id: str | None = Query(default=None, min_length=36, max_length=36),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ROUTING_OPS_ROLES)),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RouteAssessmentListEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    return RouteAssessmentListEnvelope(
        data=service.list_assessments(actor=user, rescue_task_id=rescue_task_id, limit=limit),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/assessments/{assessment_id}", response_model=RouteAssessmentEnvelope)
def get_route_assessment(
    assessment_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ROUTING_OPS_ROLES)),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RouteAssessmentEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    return RouteAssessmentEnvelope(
        data=service.get_assessment(assessment_id, actor=user),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/closures", response_model=RoadClosureListEnvelope)
def list_road_closures(
    request: Request,
    verification_status: str | None = Query(default=None, max_length=32),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RoadClosureListEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    authorized_ops = user is not None and user.role in ROUTING_OPS_ROLES
    items, total = service.list_closures(
        organization_id=user.organization_id if authorized_ops and user else None,
        public_only=not authorized_ops,
        verification_status=verification_status,
        limit=limit,
        offset=offset,
    )
    return RoadClosureListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.post(
    "/closures",
    response_model=RoadClosureEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def report_road_closure(
    payload: RoadClosureCreateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*ROUTING_OPS_ROLES)),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RoadClosureEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    data = service.create_closure(payload, user)
    commit_or_raise(session)
    return RoadClosureEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.patch(
    "/closures/{closure_id}/verification",
    response_model=RoadClosureEnvelope,
)
def verify_road_closure(
    closure_id: str,
    payload: RoadClosureVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier")),
    provider: RoutingProvider = Depends(get_routing_provider),
    now: datetime = Depends(get_routing_now),
) -> RoadClosureEnvelope:
    service = _routing_service(
        request=request, session=session, provider=provider, now=now
    )
    data = service.verify_closure(closure_id, payload, user)
    commit_or_raise(session)
    return RoadClosureEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )
