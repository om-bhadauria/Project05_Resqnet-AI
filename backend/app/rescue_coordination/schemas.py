from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import PaginatedResponseMeta, ResponseMeta


class TeamAvailability(str, Enum):
    available = "available"
    monitoring = "monitoring"
    assigned = "assigned"
    en_route = "en_route"
    on_scene = "on_scene"
    busy = "busy"
    unavailable = "unavailable"
    offline = "offline"


class RescueTaskStatus(str, Enum):
    draft = "draft"
    pending = "pending"
    assigned = "assigned"
    accepted = "accepted"
    en_route = "en_route"
    on_scene = "on_scene"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"
    rejected = "rejected"


class RescueTaskPriority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class RescueTaskOutcome(str, Enum):
    resolved_on_site = "resolved_on_site"
    evacuated = "evacuated"
    stabilized = "stabilized"
    referred = "referred"
    false_alarm = "false_alarm"
    unable_to_locate = "unable_to_locate"
    other = "other"


class RescueTeamCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=2, max_length=120)
    capability: str = Field(min_length=2, max_length=200)
    specialization: str | None = Field(default=None, max_length=120)
    capabilities: list[str] = Field(default_factory=list, max_length=20)
    team_leader: str | None = Field(default=None, max_length=120)
    member_count: int = Field(default=4, ge=1, le=500)
    contact_reference: str | None = Field(default=None, max_length=160)
    operating_area: str | None = Field(default=None, max_length=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    availability: TeamAvailability = TeamAvailability.available
    is_demo: bool = True
    reason: str = Field(default="Team registered for organization operations.", min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_coordinates(self) -> RescueTeamCreate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together.")
        return self


class RescueTeamUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=2, max_length=120)
    capability: str | None = Field(default=None, min_length=2, max_length=200)
    specialization: str | None = Field(default=None, max_length=120)
    capabilities: list[str] | None = Field(default=None, max_length=20)
    team_leader: str | None = Field(default=None, max_length=120)
    member_count: int | None = Field(default=None, ge=1, le=500)
    contact_reference: str | None = Field(default=None, max_length=160)
    operating_area: str | None = Field(default=None, max_length=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    reason: str = Field(min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_coordinates(self) -> RescueTeamUpdate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together.")
        return self


class TeamAvailabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    availability: TeamAvailability
    reason: str = Field(min_length=3, max_length=500)


class RescueTeamResponse(BaseModel):
    id: str
    name: str
    capability: str
    specialization: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    team_leader: str | None = None
    member_count: int = 1
    contact_reference: str | None = None
    operating_area: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    availability: TeamAvailability
    active_task_count: int = 0
    is_demo: bool
    status_updated_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class RescueTeamEnvelope(BaseModel):
    data: RescueTeamResponse
    meta: ResponseMeta


class RescueTeamListEnvelope(BaseModel):
    data: list[RescueTeamResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class RescueTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    incident_id: str = Field(min_length=36, max_length=36)
    title: str = Field(min_length=5, max_length=240)
    priority: str = Field(pattern="^(low|medium|high|critical)$")
    reason: str = Field(min_length=3, max_length=500)
    description: str | None = Field(default=None, max_length=2000)
    initial_status: RescueTaskStatus | None = Field(default=None)
    team_id: str | None = Field(default=None, min_length=36, max_length=36)
    destination_facility_id: str | None = Field(default=None, min_length=36, max_length=36)
    destination_shelter_id: str | None = Field(default=None, min_length=36, max_length=36)
    idempotency_key: str | None = Field(default=None, min_length=4, max_length=128)


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    team_id: str = Field(min_length=36, max_length=36)
    reason: str = Field(min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class TaskStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: RescueTaskStatus
    reason: str = Field(min_length=3, max_length=500)
    completion_notes: str | None = Field(default=None, max_length=2000)
    outcome: RescueTaskOutcome | None = None
    expected_version: int | None = Field(default=None, ge=1)


class TaskPriorityOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    priority: RescueTaskPriority
    reason: str = Field(min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class TaskFacilityAssociationRequest(BaseModel):
    """Advisory association of a medical destination facility with a rescue task."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    destination_facility_id: str | None = Field(default=None, min_length=36, max_length=36)
    reason: str = Field(min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class TaskShelterAssociationRequest(BaseModel):
    """Advisory association of an evacuation shelter or safe zone with a rescue task."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    destination_shelter_id: str | None = Field(default=None, min_length=36, max_length=36)
    reason: str = Field(min_length=3, max_length=500)
    expected_version: int | None = Field(default=None, ge=1)


class RescueTaskResponse(BaseModel):
    id: str
    incident_id: str
    assigned_team_id: str | None
    destination_facility_id: str | None = None
    destination_shelter_id: str | None = None
    title: str
    description: str | None = None
    priority: str
    priority_score: int | None = None
    priority_factors: dict[str, Any] | None = None
    priority_override_reason: str | None = None
    priority_overridden_by: str | None = None
    status: RescueTaskStatus
    completion_notes: str | None = None
    outcome: str | None = None
    rejection_reason: str | None = None
    version: int = 1
    is_demo: bool
    accepted_at: datetime | None = None
    en_route_at: datetime | None = None
    on_scene_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    rejected_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    notification_status: str | None = None


class RescueTaskEnvelope(BaseModel):
    data: RescueTaskResponse
    meta: ResponseMeta


class RescueTaskListEnvelope(BaseModel):
    data: list[RescueTaskResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class RescueTaskAssignmentResponse(BaseModel):
    id: str
    rescue_task_id: str
    previous_team_id: str | None
    assigned_team_id: str
    actor_user_id: str
    reason: str
    assigned_at: datetime


class RescueTaskAssignmentListEnvelope(BaseModel):
    data: list[RescueTaskAssignmentResponse]
    meta: ResponseMeta


class AdvisoryTeamMatch(BaseModel):
    team_id: str
    team_name: str
    capability: str
    specialization: str | None = None
    availability: TeamAvailability
    eligible_for_assignment: bool
    advisory_score: int
    active_task_count: int
    straight_line_distance_km: float | None = None
    distance_basis: str = "straight_line_km (not road route or verified ETA)"
    reasons: list[str]
    missing_factors: list[str]
    is_demo: bool


class AdvisoryMatchData(BaseModel):
    incident_id: str
    incident_category: str
    incident_risk: str
    suggested_priority: RescueTaskPriority
    suggested_priority_score: int
    priority_factors: dict[str, Any]
    disclaimer: str
    matches: list[AdvisoryTeamMatch]


class AdvisoryMatchEnvelope(BaseModel):
    data: AdvisoryMatchData
    meta: ResponseMeta


class RescueSummaryData(BaseModel):
    total_tasks: int
    active_tasks: int
    completed_tasks: int
    cancelled_tasks: int
    rejected_tasks: int
    tasks_by_status: dict[str, int]
    tasks_by_priority: dict[str, int]
    teams_total: int
    teams_available: int
    teams_assigned: int
    teams_unavailable: int
    active_incident_count: int
    demo_tasks: int
    operational_tasks: int
    computed_at: datetime
    disclaimer: str


class RescueSummaryEnvelope(BaseModel):
    data: RescueSummaryData
    meta: ResponseMeta
