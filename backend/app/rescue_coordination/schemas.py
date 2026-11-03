from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas import ResponseMeta


class TeamAvailability(str, Enum):
    available = "available"
    monitoring = "monitoring"
    unavailable = "unavailable"
    assigned = "assigned"


class RescueTaskStatus(str, Enum):
    draft = "draft"
    assigned = "assigned"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class RescueTeamResponse(BaseModel):
    id: str
    name: str
    capability: str
    availability: TeamAvailability
    is_demo: bool


class RescueTeamListEnvelope(BaseModel):
    data: list[RescueTeamResponse]
    meta: ResponseMeta


class RescueTaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    incident_id: str = Field(min_length=36, max_length=36)
    title: str = Field(min_length=5, max_length=240)
    priority: str = Field(pattern="^(low|medium|high|critical)$")
    reason: str = Field(min_length=3, max_length=500)


class AssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    team_id: str = Field(min_length=36, max_length=36)
    reason: str = Field(min_length=3, max_length=500)


class TaskStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: RescueTaskStatus
    reason: str = Field(min_length=3, max_length=500)


class RescueTaskResponse(BaseModel):
    id: str
    incident_id: str
    assigned_team_id: str | None
    title: str
    priority: str
    status: RescueTaskStatus
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class RescueTaskEnvelope(BaseModel):
    data: RescueTaskResponse
    meta: ResponseMeta


class RescueTaskListEnvelope(BaseModel):
    data: list[RescueTaskResponse]
    meta: ResponseMeta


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

