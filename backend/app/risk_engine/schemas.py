from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.api.schemas import ResponseMeta


class GeoJsonPolygon(BaseModel):
    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]] = Field(
        ...,
        description="List of linear rings, each with at least 4 WGS84 [longitude, latitude] positions",
    )


RiskFactorName = Literal[
    "current_rainfall",
    "forecast_rainfall",
    "incident_evidence",
]


class RiskFactor(BaseModel):
    name: RiskFactorName
    available: bool
    raw_value: float | None = None
    unit: str | None = None
    normalized_value: float = Field(..., ge=0.0, le=1.0)
    weight: float = Field(..., ge=0.0, le=1.0)
    contribution: float = Field(..., ge=0.0, le=1.0)
    source: str
    freshness: Literal["current", "stale", "unavailable"]


class RiskInputProvenance(BaseModel):
    weather_status: Literal["available", "unavailable"]
    weather_freshness: Literal["current", "stale", "unavailable"]
    weather_provider: str
    weather_retrieved_at: datetime | None = None
    incident_count: int = Field(..., ge=0)
    unverified_incident_count: int = Field(..., ge=0)
    incident_radius_km: float = Field(..., gt=0)
    incident_lookback_minutes: int = Field(..., gt=0)
    demo_inputs: bool


class RiskAssessmentProperties(BaseModel):
    id: str
    title: str
    risk_level: Literal["high", "elevated", "lower", "unknown"]
    score: float = Field(..., ge=0.0, le=1.0)
    confidence: Literal["low", "medium", "high"]
    depth_estimate_cm: int | None = None
    source: str
    provenance: str
    assessed_at: datetime
    freshness: Literal["current", "stale", "unavailable"]
    method_version: str
    uncertainty_note: str
    is_demo: bool = True
    factors: list[RiskFactor] = Field(default_factory=list)
    inputs: RiskInputProvenance | None = None


class RiskAssessmentFeature(BaseModel):
    type: Literal["Feature"] = "Feature"
    id: str
    geometry: GeoJsonPolygon
    properties: RiskAssessmentProperties


class RiskAssessmentFeatureCollection(BaseModel):
    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[RiskAssessmentFeature]


class RiskAssessmentEnvelope(BaseModel):
    data: RiskAssessmentFeatureCollection
    meta: ResponseMeta
