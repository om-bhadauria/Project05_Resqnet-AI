from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from app.api.schemas import ResponseMeta
from app.weather.schemas import WeatherContextEnvelope
from app.weather.service import WeatherService


router = APIRouter(prefix="/weather", tags=["weather context"])


def get_weather_service(request: Request) -> WeatherService:
    return request.app.state.weather_service


@router.get("/context", response_model=WeatherContextEnvelope)
def get_weather_context(
    request: Request,
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    service: WeatherService = Depends(get_weather_service),
) -> WeatherContextEnvelope:
    return WeatherContextEnvelope(
        data=service.get_context(latitude, longitude),
        meta=ResponseMeta(request_id=request.state.request_id),
    )
