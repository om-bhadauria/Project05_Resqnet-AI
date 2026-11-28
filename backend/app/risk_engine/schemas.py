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
    "satellite_flood_observation",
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
    satellite_status: Literal["available", "unavailable"] = "unavailable"
    satellite_flood_detected: bool = False
    satellite_sensor: str | None = None
    satellite_observed_at: datetime | None = None


class SatelliteEvidenceMetadata(BaseModel):
    product_id: str | None = None
    mission: str | None = None
    sensor: str | None = None
    area_km2: float = 0.0
    evidence_category: Literal[
        "surface_water_observation",
        "persistent_surface_water",
        "new_surface_water_observation",
        "potential_flood_change",
        "validated_flood_evidence",
        "uncertain",
        "baseline_unavailable",
        "satellite_unavailable",
    ] = "surface_water_observation"
    baseline_status: str | None = None
    scl_status: str | None = None
    valid_coverage_percent: float | None = None
    confidence: str = "medium"
    observed_at: datetime | None = None
    limitations: list[str] = Field(default_factory=list)
    storage_sha256: str | None = None
    source: str = "satellite_observation"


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
    satellite_evidence: SatelliteEvidenceMetadata | None = None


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
