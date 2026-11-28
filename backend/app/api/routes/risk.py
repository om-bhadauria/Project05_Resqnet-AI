from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.dependencies import get_session
from app.api.routes.weather import get_weather_service
from app.api.schemas import ResponseMeta
from app.incidents.repository import parse_bbox
from app.risk_engine.schemas import RiskAssessmentEnvelope
from app.risk_engine.service import (
    get_point_risk_assessment,
    get_risk_assessments,
    get_risk_now,
)
from app.weather.service import WeatherService

router = APIRouter(prefix="/risk", tags=["risk assessment"])


@router.get("/assessments", response_model=RiskAssessmentEnvelope)
def list_risk_assessments(
    request: Request,
    bbox: str | None = None,
    session: Session = Depends(get_session),
) -> RiskAssessmentEnvelope:
    bounds = parse_bbox(bbox)
    data = get_risk_assessments(bounds, session=session)
    return RiskAssessmentEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/assessments/point", response_model=RiskAssessmentEnvelope)
def get_point_risk(
    request: Request,
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    now: datetime = Depends(get_risk_now),
) -> RiskAssessmentEnvelope:
    data = get_point_risk_assessment(
        session=session,
        weather_service=weather_service,
        latitude=latitude,
        longitude=longitude,
        now=now,
    )
    return RiskAssessmentEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )
