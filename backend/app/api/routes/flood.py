from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.routes.weather import get_weather_service
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.flood.repository import FloodRepository
from app.incidents.repository import IncidentNotFoundError
from app.notifications.repository import AlertEligibilityError
from app.flood.schemas import (
    FloodAlertEvaluateRequest,
    FloodAlertEvaluationEnvelope,
    FloodAssessmentCreateRequest,
    FloodAssessmentEnvelope,
    FloodAssessmentListEnvelope,
    FloodOverviewEnvelope,
    FloodRiskLevel,
    FloodSourcesEnvelope,
    FloodZonesEnvelope,
)
from app.flood.service import FloodIntelligenceService
from app.weather.service import WeatherService


router = APIRouter(prefix="/flood", tags=["flood intelligence"])


def get_flood_now() -> datetime:
    """Injected clock for deterministic flood-risk tests."""
    return datetime.now(timezone.utc)


def _flood_service(
    *,
    request: Request,
    session: Session,
    weather_service: WeatherService,
    now: datetime,
) -> FloodIntelligenceService:
    settings = request.app.state.settings
    sat_engine = getattr(request.app.state, "satellite_processing_engine", None)
    return FloodIntelligenceService(
        session=session,
        weather_service=weather_service,
        settings=settings,
        satellite_processing_available=sat_engine is not None,
        now=now,
    )


@router.get("/overview", response_model=FloodOverviewEnvelope)
def get_flood_overview(
    request: Request,
    bbox: str | None = Query(default=None, max_length=200),
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
) -> FloodOverviewEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    return FloodOverviewEnvelope(
        data=service.overview(bbox=bbox),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/zones", response_model=FloodZonesEnvelope)
def list_flood_zones(
    request: Request,
    bbox: str | None = Query(default=None, max_length=200),
    risk_level: FloodRiskLevel | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
) -> FloodZonesEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    items, total = service.list_zones(
        bbox=bbox,
        risk_level=risk_level,
        limit=limit,
        offset=offset,
    )
    return FloodZonesEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/assess", response_model=FloodAssessmentEnvelope)
def assess_flood_point(
    request: Request,
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    area_name: str | None = Query(default=None, min_length=1, max_length=200),
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
) -> FloodAssessmentEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    return FloodAssessmentEnvelope(
        data=service.assess_area(
            latitude=latitude,
            longitude=longitude,
            area_name=area_name,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/assessments", response_model=FloodAssessmentListEnvelope)
def list_persisted_assessments(
    request: Request,
    bbox: str | None = Query(default=None, max_length=200),
    risk_level: FloodRiskLevel | None = Query(default=None),
    area_key: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: Session = Depends(get_session),
) -> FloodAssessmentListEnvelope:
    items, total, _ = FloodRepository(session).list_assessments(
        bbox=bbox,
        risk_level=risk_level,
        area_key=area_key,
        limit=limit,
        offset=offset,
    )
    return FloodAssessmentListEnvelope(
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
    "/assessments",
    response_model=FloodAssessmentEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def create_persisted_assessment(
    payload: FloodAssessmentCreateRequest,
    request: Request,
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
    user: UserModel = Depends(
        require_roles("verifier", "rescue_operator", "coordinator", "administrator")
    ),
) -> FloodAssessmentEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    saved = service.create_and_persist_assessment(
        latitude=payload.latitude,
        longitude=payload.longitude,
        area_name=payload.area_name,
        actor=user,
    )
    commit_or_raise(session)
    return FloodAssessmentEnvelope(
        data=saved,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/assessments/{area_key}/history", response_model=FloodAssessmentListEnvelope)
def get_area_assessment_history(
    area_key: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> FloodAssessmentListEnvelope:
    items, total, _ = FloodRepository(session).history_for_area(area_key, limit=limit)
    return FloodAssessmentListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=0,
            count=len(items),
            total=total,
        ),
    )


@router.get("/sources", response_model=FloodSourcesEnvelope)
def get_flood_sources(
    request: Request,
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
) -> FloodSourcesEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    return FloodSourcesEnvelope(
        data=service.source_statuses(),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("/alerts/evaluate", response_model=FloodAlertEvaluationEnvelope)
def evaluate_flood_alert_threshold(
    payload: FloodAlertEvaluateRequest,
    request: Request,
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_flood_now),
    user: UserModel = Depends(
        require_roles("coordinator", "rescue_operator", "administrator")
    ),
) -> FloodAlertEvaluationEnvelope:
    service = _flood_service(
        request=request,
        session=session,
        weather_service=weather_service,
        now=now,
    )
    try:
        evaluation = service.evaluate_alert_threshold(payload=payload, actor=user)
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
    return FloodAlertEvaluationEnvelope(
        data=evaluation,
        meta=ResponseMeta(request_id=request.state.request_id),
    )
