from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.api.schemas import ResponseMeta


WeatherStatus = Literal["available", "unavailable"]
WeatherFreshness = Literal["current", "stale", "unavailable"]
WeatherUnavailableReason = Literal[
    "disabled",
    "timeout",
    "rate_limited",
    "provider_error",
    "invalid_response",
]


class WeatherLocation(BaseModel):
    latitude: float
    longitude: float


class WeatherUnits(BaseModel):
    precipitation: Literal["mm"] = "mm"
    probability: Literal["percent"] = "percent"
    temperature: Literal["celsius"] = "celsius"
    wind_speed: Literal["km/h"] = "km/h"


class WeatherCurrent(BaseModel):
    time: datetime
    precipitation_mm: float = Field(..., ge=0)
    rain_mm: float | None = Field(default=None, ge=0)
    showers_mm: float | None = Field(default=None, ge=0)
    temperature_c: float | None = Field(default=None, ge=-100, le=80)
    apparent_temperature_c: float | None = Field(default=None, ge=-100, le=80)
    relative_humidity_percent: float | None = Field(default=None, ge=0, le=100)
    wind_speed_kmh: float | None = Field(default=None, ge=0, le=500)
    wind_gusts_kmh: float | None = Field(default=None, ge=0, le=500)
    wind_direction_deg: float | None = Field(default=None, ge=0, le=360)
    weather_code: int | None = Field(default=None, ge=0, le=99)
    cloud_cover_percent: float | None = Field(default=None, ge=0, le=100)
    data_kind: Literal["model_current"] = "model_current"
    note: str


class WeatherForecast(BaseModel):
    start: datetime
    end: datetime
    precipitation_sum_mm: float = Field(..., ge=0)
    precipitation_12h_mm: float | None = Field(default=None, ge=0)
    max_hourly_mmh: float | None = Field(default=None, ge=0)
    horizon_hours: int | None = Field(default=None, ge=1)
    max_probability_percent: float | None = Field(default=None, ge=0, le=100)
    temperature_min_c: float | None = Field(default=None, ge=-100, le=80)
    temperature_max_c: float | None = Field(default=None, ge=-100, le=80)
    max_wind_speed_kmh: float | None = Field(default=None, ge=0, le=500)
    data_kind: Literal["model_forecast"] = "model_forecast"
    note: str


class WeatherRecentRainfall(BaseModel):
    start: datetime
    end: datetime
    hours_count: int = Field(..., ge=1, le=24)
    precipitation_sum_mm: float = Field(..., ge=0)
    max_hourly_mmh: float | None = Field(default=None, ge=0)
    average_humidity_percent: float | None = Field(default=None, ge=0, le=100)
    data_kind: Literal["model_past_24h"] = "model_past_24h"
    note: str


class WeatherProvenance(BaseModel):
    provider: str
    provider_url: str
    attribution: str
    license: str
    retrieval: Literal["backend_adapter"] = "backend_adapter"
    is_demo: bool = False


class WeatherCacheInfo(BaseModel):
    status: Literal["hit", "miss", "bypass"]
    cached_at: datetime | None = None
    ttl_seconds: int = Field(..., ge=1)
    age_seconds: float | None = Field(default=None, ge=0)
    key_precision_decimals: int = Field(..., ge=0, le=6)


class WeatherContext(BaseModel):
    status: WeatherStatus
    reason: WeatherUnavailableReason | None = None
    message: str
    location: WeatherLocation
    units: WeatherUnits = Field(default_factory=WeatherUnits)
    current: WeatherCurrent | None = None
    recent_rainfall: WeatherRecentRainfall | None = None
    forecast: WeatherForecast | None = None
    max_hourly_intensity_mmh: float | None = Field(default=None, ge=0)
    retrieved_at: datetime
    freshness: WeatherFreshness
    stale_after_minutes: int
    retry_after_seconds: int | None = None
    cache: WeatherCacheInfo | None = None
    provenance: WeatherProvenance
    limitations: list[str]


class WeatherContextEnvelope(BaseModel):
    data: WeatherContext
    meta: ResponseMeta
