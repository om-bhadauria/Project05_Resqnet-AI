from __future__ import annotations

from datetime import datetime
import math
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import PaginatedResponseMeta, ResponseMeta


TravelMode = Literal["driving", "heavy_rescue", "walking", "cycling"]
DestinationType = Literal[
    "incident",
    "rescue_team_base",
    "hospital",
    "shelter",
    "safe_zone",
    "emergency_resource",
    "custom",
]
RoutePreference = Literal["safest_feasible", "balanced", "fastest_avoiding_closures"]
RouteClassification = Literal[
    "lower_observed_risk",
    "elevated_risk",
    "high_risk",
    "blocked_or_confirmed_affected",
    "insufficient_data",
]
SegmentHazardCategory = Literal[
    "verified_road_impact",
    "reported_obstruction",
    "predicted_flood_risk",
    "nearby_hazard_unconfirmed",
    "insufficient_data",
    "no_observed_hazard",
]
ClosureType = Literal[
    "flood_inundation",
    "structural_obstruction",
    "bridge_out",
    "restricted_access",
    "debris",
    "other",
]
ClosureVerificationStatus = Literal["unverified", "corroborated", "verified", "resolved"]
ClosureSeverity = Literal["high", "moderate", "low"]
HazardFreshness = Literal["current", "stale", "unavailable"]


class RouteWaypoint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    label: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _ensure_finite(self) -> RouteWaypoint:
        if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
            raise ValueError("Waypoint coordinates must be finite WGS84 decimals.")
        return self


class RouteCalculateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    origin: RouteWaypoint | None = None
    destination: RouteWaypoint | None = None
    waypoints: list[RouteWaypoint] = Field(default_factory=list, max_length=3)
    travel_mode: TravelMode = "driving"
    destination_type: DestinationType = "custom"
    preference: RoutePreference = "safest_feasible"
    avoid_verified_closures: bool = True
    include_predicted_flood_zones: bool = True
    alternatives: bool = True
    incident_id: str | None = Field(default=None, min_length=36, max_length=36)
    rescue_task_id: str | None = Field(default=None, min_length=36, max_length=36)
    origin_team_id: str | None = Field(default=None, min_length=36, max_length=36)
    destination_team_id: str | None = Field(default=None, min_length=36, max_length=36)
    destination_facility_id: str | None = Field(default=None, min_length=36, max_length=36)
    destination_shelter_id: str | None = Field(default=None, min_length=36, max_length=36)
    persist_assessment: bool = True

    @model_validator(mode="after")
    def _validate_endpoints(self) -> RouteCalculateRequest:
        if (
            self.origin is None
            and self.origin_team_id is None
            and self.rescue_task_id is None
        ):
            raise ValueError(
                "An origin coordinate, origin_team_id, or rescue_task_id is required."
            )
        if (
            self.destination is None
            and self.incident_id is None
            and self.rescue_task_id is None
            and self.destination_team_id is None
            and self.destination_facility_id is None
            and self.destination_shelter_id is None
        ):
            raise ValueError(
                "A destination coordinate, incident_id, rescue_task_id, destination_team_id, destination_facility_id, or destination_shelter_id is required."
            )
        return self


class RoadClosureCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(..., min_length=4, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    closure_type: ClosureType = "flood_inundation"
    severity: ClosureSeverity = "high"
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    radius_meters: float = Field(default=120.0, ge=20.0, le=10_000.0)
    geometry: dict[str, Any] | None = None
    source: str = Field(default="operator_report", min_length=2, max_length=120)
    expires_hours: int | None = Field(default=24, ge=1, le=720)
    reason: str = Field(default="Reported road obstruction.", min_length=3, max_length=500)
    is_demo: bool = False

    @model_validator(mode="after")
    def _check_finite_coords(self) -> RoadClosureCreateRequest:
        if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
            raise ValueError("Closure coordinates must be finite WGS84 decimals.")
        if self.geometry is not None:
            gtype = self.geometry.get("type")
            if gtype not in {"Point", "LineString", "Polygon"}:
                raise ValueError("Closure geometry must be GeoJSON Point, LineString, or Polygon.")
        return self


class RoadClosureVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_status: ClosureVerificationStatus
    reason: str = Field(..., min_length=3, max_length=500)


class RoadClosureResponse(BaseModel):
    id: str
    title: str
    description: str | None = None
    closure_type: ClosureType
    verification_status: ClosureVerificationStatus
    severity: ClosureSeverity
    latitude: float
    longitude: float
    radius_meters: float
    geometry: dict[str, Any] | None = None
    source: str
    observed_at: datetime
    expires_at: datetime | None = None
    freshness: HazardFreshness
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class RoadClosureEnvelope(BaseModel):
    data: RoadClosureResponse
    meta: ResponseMeta


class RoadClosureListEnvelope(BaseModel):
    data: list[RoadClosureResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class SegmentHazardHit(BaseModel):
    hazard_id: str
    hazard_type: str
    category: SegmentHazardCategory
    title: str
    source: str
    verification_status: str
    observation_at: datetime | None = None
    freshness: HazardFreshness
    distance_km: float | None = None
    intersects_geometry: bool = False
    is_predicted_only: bool = False
    confidence_note: str


class EvaluatedRouteSegment(BaseModel):
    segment_index: int
    segment_id: str
    road_name: str | None = None
    coordinates: list[list[float]]  # GeoJSON [lon, lat] pairs
    length_km: float
    duration_seconds: float | None = None
    category: SegmentHazardCategory
    risk_score: float = Field(..., ge=0.0, le=1.0)
    confidence: Literal["high", "medium", "low", "insufficient"]
    hazard_hits: list[SegmentHazardHit] = Field(default_factory=list)
    freshness: HazardFreshness
    limitations: list[str] = Field(default_factory=list)


class AssessedRouteOption(BaseModel):
    route_index: int
    route_id: str
    is_recommended: bool
    recommendation_reason: str
    classification: RouteClassification
    overall_risk_score: float = Field(..., ge=0.0, le=1.0)
    confidence_level: Literal["high", "medium", "low", "insufficient"]
    distance_km: float
    duration_minutes: float | None = None
    geometry: dict[str, Any]  # GeoJSON LineString
    segments: list[EvaluatedRouteSegment]
    confirmed_impact_segments: int
    reported_obstruction_segments: int
    predicted_flood_segments: int
    nearby_unconfirmed_segments: int
    insufficient_data_segments: int
    clear_within_coverage_segments: int
    exposure_distance_km: float
    insufficient_distance_km: float
    avoidance_enforced: bool
    avoidance_warning: str | None = None
    stale_sources: list[str] = Field(default_factory=list)
    missing_sources: list[str] = Field(default_factory=list)
    trade_offs: list[str] = Field(default_factory=list)


class HazardSourceFreshnessRecord(BaseModel):
    source_id: str
    source_name: str
    record_count: int
    latest_observation_at: datetime | None = None
    retrieved_at: datetime
    freshness: HazardFreshness
    verification_scope: str
    provenance_note: str


class RoutingProviderStatus(BaseModel):
    provider: str
    configured: bool
    status: Literal["ready", "unconfigured", "unavailable"]
    attribution: str | None = None
    license: str | None = None
    supports_alternatives: bool
    supports_avoidance: bool
    supported_travel_modes: list[TravelMode]
    limitations: list[str] = Field(default_factory=list)
    note: str


class RoutingProviderStatusEnvelope(BaseModel):
    data: RoutingProviderStatus
    meta: ResponseMeta


class RouteCalculationData(BaseModel):
    assessment_id: str | None = None
    rescue_task_id: str | None = None
    method_version: str
    calculated_at: datetime
    origin: RouteWaypoint
    destination: RouteWaypoint
    destination_type: DestinationType
    travel_mode: TravelMode
    waypoints: list[RouteWaypoint] = Field(default_factory=list)
    provider: str
    provider_status: Literal["ready", "unconfigured", "test_double", "error"]
    provider_attribution: str | None = None
    avoidance_requested: bool
    avoidance_enforced: bool
    avoidance_notice: str | None = None
    alternative_count: int
    alternatives_note: str
    recommended_route_index: int | None = None
    overall_classification: RouteClassification
    routes: list[AssessedRouteOption]
    closures_in_corridor: list[RoadClosureResponse] = Field(default_factory=list)
    source_freshness: list[HazardSourceFreshnessRecord] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    safety_disclaimer: str
    advisory_only_notice: str = (
        "Route recommendations are strictly decision support. RESQNET never "
        "automatically dispatches teams or guarantees passable roads."
    )


class RouteCalculationEnvelope(BaseModel):
    data: RouteCalculationData
    meta: ResponseMeta


class RouteAssessmentSummaryItem(BaseModel):
    id: str
    rescue_task_id: str | None = None
    origin_label: str | None = None
    destination_label: str | None = None
    destination_type: DestinationType
    travel_mode: TravelMode
    provider: str
    overall_classification: RouteClassification
    avoidance_requested: bool
    avoidance_enforced: bool
    is_demo: bool
    calculated_at: datetime
    summary: RouteCalculationData


class RouteAssessmentEnvelope(BaseModel):
    data: RouteAssessmentSummaryItem
    meta: ResponseMeta


class RouteAssessmentListEnvelope(BaseModel):
    data: list[RouteAssessmentSummaryItem]
    meta: ResponseMeta
