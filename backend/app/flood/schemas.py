from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.events.schemas import DisasterEventResponse
from app.incidents.schemas import PublicIncidentResponse


FloodRiskLevel = Literal[
    "low",
    "moderate",
    "high",
    "critical",
    "insufficient_data",
]
FloodConfidenceLevel = Literal["insufficient", "low", "medium", "high"]
FloodFreshness = Literal["current", "stale", "unavailable"]
FloodFactorSourceType = Literal[
    "model_past_24h",
    "model_current",
    "model_forecast",
    "observed_event",
    "observed_incident",
    "satellite_extent",
    "unavailable",
]
FloodGeometryKind = Literal["monitoring_cell", "satellite_extent"]
FloodAlertThresholdStatus = Literal[
    "below_threshold",
    "high_threshold_crossed",
    "critical_threshold_crossed",
    "suppressed_low_confidence",
    "insufficient_data",
]


class FloodFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    label: str
    available: bool
    raw_value: float | None = None
    unit: str | None = None
    normalized_value: float = Field(..., ge=0.0, le=1.0)
    nominal_weight: float = Field(..., ge=0.0, le=1.0)
    effective_weight: float = Field(..., ge=0.0, le=1.0)
    contribution: float = Field(..., ge=0.0, le=1.0)
    source: str
    source_type: FloodFactorSourceType
    freshness: FloodFreshness
    observation_at: datetime | None = None
    reason: str


class FloodWeatherInputs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["available", "unavailable"]
    freshness: FloodFreshness
    provider: str
    observation_at: datetime | None = None
    retrieved_at: datetime | None = None
    forecast_window_start: datetime | None = None
    forecast_window_end: datetime | None = None
    current_precipitation_mm: float | None = Field(default=None, ge=0.0)
    recent_24h_precipitation_mm: float | None = Field(default=None, ge=0.0)
    peak_hourly_intensity_mmh: float | None = Field(default=None, ge=0.0)
    forecast_6h_precipitation_mm: float | None = Field(default=None, ge=0.0)
    forecast_12h_precipitation_mm: float | None = Field(default=None, ge=0.0)
    forecast_max_probability_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    temperature_c: float | None = None
    relative_humidity_percent: float | None = Field(default=None, ge=0.0, le=100.0)
    weather_code: int | None = None
    cache_status: Literal["hit", "miss", "bypass"] | None = None
    external_keyed_provider_status: Literal[
        "unconfigured", "configured_not_implemented"
    ] = "unconfigured"


class FloodObservedEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    official_events_count: int = Field(..., ge=0)
    official_flood_events_count: int = Field(..., ge=0)
    verified_incidents_count: int = Field(..., ge=0)
    corroborated_incidents_count: int = Field(..., ge=0)
    under_review_incidents_count: int = Field(..., ge=0)
    unverified_incidents_count: int = Field(..., ge=0)
    satellite_extents_count: int = Field(..., ge=0)
    nearest_event_km: float | None = Field(default=None, ge=0.0)
    nearest_incident_km: float | None = Field(default=None, ge=0.0)
    latest_observed_at: datetime | None = None
    event_source_identifiers: list[str] = Field(default_factory=list)


class FloodRiskAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    area_key: str
    area_name: str
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    geometry: dict | None = None
    geometry_kind: FloodGeometryKind = "monitoring_cell"
    is_extent_polygon: bool = False
    risk_level: FloodRiskLevel
    risk_score: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    confidence_level: FloodConfidenceLevel
    observation_at: datetime | None = None
    calculated_at: datetime
    freshness: FloodFreshness
    method_version: str
    source_identifiers: list[str] = Field(default_factory=list)
    weather_inputs: FloodWeatherInputs
    observed_evidence: FloodObservedEvidence
    contributing_factors: list[FloodFactor] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    explanation: str
    alert_threshold_status: FloodAlertThresholdStatus = "below_threshold"
    is_demo: bool = False
    persisted: bool = False


class FloodAssessmentCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    area_name: str | None = Field(default=None, min_length=1, max_length=200)


class FloodZoneItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    area_key: str
    area_name: str
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    geometry: dict | None = None
    geometry_kind: FloodGeometryKind
    is_extent_polygon: bool
    risk_level: FloodRiskLevel
    risk_score: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    confidence_level: FloodConfidenceLevel
    freshness: FloodFreshness
    method_version: str
    observation_at: datetime | None = None
    calculated_at: datetime
    source_identifiers: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    explanation: str
    is_demo: bool = False
    persisted: bool = False


class FloodSourceStatusItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_id: str
    name: str
    role: str
    status: Literal[
        "available",
        "degraded",
        "unavailable",
        "disabled",
        "unconfigured",
        "not_implemented",
    ]
    freshness: FloodFreshness
    last_updated_at: datetime | None = None
    record_count: int | None = None
    detail: str


class FloodOverviewSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    method_version: str
    official_flood_events_total: int = Field(..., ge=0)
    official_related_storm_events_total: int = Field(..., ge=0)
    public_flood_incidents_total: int = Field(..., ge=0)
    verified_flood_incidents_total: int = Field(..., ge=0)
    unverified_flood_incidents_total: int = Field(..., ge=0)
    persisted_assessments_total: int = Field(..., ge=0)
    critical_areas_count: int = Field(..., ge=0)
    high_risk_areas_count: int = Field(..., ge=0)
    insufficient_data_areas_count: int = Field(..., ge=0)
    satellite_extents_total: int = Field(..., ge=0)
    satellite_extent_available: bool = False
    persistence_available: bool = True
    observed_flood_events: list[DisasterEventResponse] = Field(default_factory=list)
    observed_flood_incidents: list[PublicIncidentResponse] = Field(default_factory=list)
    high_risk_assessments: list[FloodZoneItem] = Field(default_factory=list)
    sources: list[FloodSourceStatusItem] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class FloodAlertEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    area_name: str | None = Field(default=None, min_length=1, max_length=200)
    supporting_incident_id: str | None = None
    create_draft: bool = False
    reason: str = Field(..., min_length=5, max_length=500)


class FloodAlertEvaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessment_id: str
    area_key: str
    area_name: str
    risk_level: FloodRiskLevel
    risk_score: float | None = None
    confidence_score: float
    threshold_status: FloodAlertThresholdStatus
    high_threshold: float
    critical_threshold: float
    min_confidence: float
    deduplicated: bool = False
    draft_created: bool = False
    alert_id: str | None = None
    requires_human_verification: bool = True
    auto_dispatched: Literal[False] = False
    explanation: str
    blocking_reasons: list[str] = Field(default_factory=list)
    evaluated_at: datetime


class FloodOverviewEnvelope(BaseModel):
    data: FloodOverviewSummary
    meta: ResponseMeta


class FloodAssessmentEnvelope(BaseModel):
    data: FloodRiskAssessment
    meta: ResponseMeta


class FloodAssessmentListEnvelope(BaseModel):
    data: list[FloodRiskAssessment]
    meta: PaginatedResponseMeta


class FloodZonesEnvelope(BaseModel):
    data: list[FloodZoneItem]
    meta: PaginatedResponseMeta


class FloodSourcesEnvelope(BaseModel):
    data: list[FloodSourceStatusItem]
    meta: ResponseMeta


class FloodAlertEvaluationEnvelope(BaseModel):
    data: FloodAlertEvaluation
    meta: ResponseMeta
