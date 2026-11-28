from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class AlertSeverity(str, Enum):
    info = "info"
    warning = "warning"
    critical = "critical"
    extreme = "extreme"


class AlertStatus(str, Enum):
    draft = "draft"
    pending_approval = "pending_approval"
    approved = "approved"
    queued = "queued"
    processing = "processing"
    sent = "sent"
    partially_delivered = "partially_delivered"
    failed = "failed"
    cancelled = "cancelled"


class AlertTargetAreaType(str, Enum):
    radius = "radius"
    polygon = "polygon"
    citywide = "citywide"


class AlertChannel(str, Enum):
    sms = "sms"
    push = "push"
    in_app = "in_app"


class AlertDeliveryStatus(str, Enum):
    pending = "pending"
    simulated = "simulated"
    prepared = "prepared"
    awaiting_user_action = "awaiting_user_action"
    messaging_app_opened = "messaging_app_opened"
    confirmed = "confirmed"
    delivered = "delivered"
    failed = "failed"
    skipped_simulation = "skipped_simulation"
    opted_out = "opted_out"
    cancelled = "cancelled"


class NotificationFailureCode(str, Enum):
    simulation_blocked = "simulation_blocked"
    no_sms_app = "no_sms_app"
    user_cancelled = "user_cancelled"
    unverified_incident = "unverified_incident"
    consent_missing = "consent_missing"
    rate_limited = "rate_limited"
    network_timeout = "network_timeout"
    permanent_unreachable = "permanent_unreachable"
    channel_unsupported = "channel_unsupported"
    mock_provider_failure = "mock_provider_failure"
    twilio_unconfigured = "twilio_unconfigured"
    fcm_unconfigured = "fcm_unconfigured"


class AlertCreate(BaseModel):
    supporting_incident_id: str | None = None
    title: str = Field(min_length=5, max_length=250)
    message: str = Field(min_length=10, max_length=2000)
    severity: AlertSeverity = AlertSeverity.warning
    target_area_type: AlertTargetAreaType = AlertTargetAreaType.radius
    center_latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    center_longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    radius_km: float | None = Field(default=None, gt=0.0, le=500.0)
    target_zone: str | None = Field(default=None, max_length=200)
    channels: list[AlertChannel] = Field(default_factory=lambda: [AlertChannel.sms, AlertChannel.push])
    is_simulation: bool = False
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("channels")
    @classmethod
    def validate_channels_non_empty(cls, v: list[AlertChannel]) -> list[AlertChannel]:
        if not v:
            raise ValueError("At least one delivery channel must be specified.")
        return list(dict.fromkeys(v))  # deduplicate preserving order


class AlertApprovalRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class AlertDispatchRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class AlertResponse(BaseModel):
    id: UUID
    organization_id: UUID
    created_by_user_id: UUID
    approved_by_user_id: UUID | None = None
    supporting_incident_id: UUID | None = None
    title: str
    message: str
    severity: str
    status: str
    target_area_type: str
    center_latitude: float | None = None
    center_longitude: float | None = None
    radius_km: float | None = None
    target_zone: str | None = None
    channels: list[str]
    is_simulation: bool
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None = None
    dispatched_at: datetime | None = None
    expires_at: datetime | None = None


class DeliveryAttemptResponse(BaseModel):
    id: UUID
    alert_id: UUID
    recipient_user_id: UUID | None = None
    recipient_contact: str
    channel: str
    status: str
    provider: str
    provider_message_id: str | None = None
    error_code: str | None = None
    error_detail: str | None = None
    retry_count: int = 0
    dispatched_at: datetime
    delivered_at: datetime | None = None


class DeliveryStatsResponse(BaseModel):
    total_recipients: int
    delivered_count: int
    failed_count: int
    skipped_simulation_count: int
    opted_out_count: int
    simulated_count: int = 0
    messaging_app_opened_count: int = 0
    by_channel: dict[str, int]


class IntentStatusUpdate(BaseModel):
    recipient_user_id: UUID | None = None
    recipient_contact: str | None = None
    channel: str = "sms"
    status: AlertDeliveryStatus = AlertDeliveryStatus.messaging_app_opened
    failure_code: NotificationFailureCode | None = None
    failure_detail: str | None = None
    audit_reason: str = Field(min_length=3, max_length=500)

    @field_validator("status")
    @classmethod
    def validate_client_status(cls, v: AlertDeliveryStatus) -> AlertDeliveryStatus:
        allowed = {
            AlertDeliveryStatus.messaging_app_opened,
            AlertDeliveryStatus.cancelled,
            AlertDeliveryStatus.failed,
            AlertDeliveryStatus.awaiting_user_action,
        }
        if v not in allowed:
            raise ValueError(
                f"Client cannot arbitrarily report delivery status '{v.value}'. Only authorized providers can confirm delivery."
            )
        return v


class IntentStatusEnvelope(BaseModel):
    data: DeliveryAttemptResponse
    meta: dict[str, object]


class AlertDeliveriesResponse(BaseModel):
    stats: DeliveryStatsResponse
    attempts: list[DeliveryAttemptResponse]


class CitizenPreferenceUpdate(BaseModel):
    sms_consent: bool
    push_consent: bool
    phone_number: str | None = Field(default=None, max_length=30)
    fcm_token: str | None = Field(default=None, max_length=500)
    home_latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    home_longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    monitoring_radius_km: float = Field(default=10.0, gt=0.0, le=100.0)
    preferred_language: str = Field(default="en", min_length=2, max_length=10)


class CitizenPreferenceResponse(BaseModel):
    id: UUID
    user_id: UUID
    organization_id: UUID
    sms_consent: bool
    push_consent: bool
    masked_phone_number: str | None = None
    home_latitude: float | None = None
    home_longitude: float | None = None
    monitoring_radius_km: float
    preferred_language: str
    updated_at: datetime


# Envelopes
class AlertEnvelope(BaseModel):
    data: AlertResponse
    meta: dict[str, object]


class AlertListEnvelope(BaseModel):
    data: list[AlertResponse]
    meta: dict[str, object]


class AlertDeliveriesEnvelope(BaseModel):
    data: AlertDeliveriesResponse
    meta: dict[str, object]


class CitizenPreferenceEnvelope(BaseModel):
    data: CitizenPreferenceResponse
    meta: dict[str, object]
