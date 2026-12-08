from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import PaginatedResponseMeta, ResponseMeta


FacilityType = Literal[
    "hospital",
    "clinic",
    "trauma_center",
    "field_hospital",
    "medical_supply_hub",
    "other",
]
OperationalStatus = Literal[
    "operational",
    "limited",
    "temporarily_unavailable",
    "closed",
    "unknown",
]
EmergencyDepartmentStatus = Literal[
    "available",
    "limited",
    "diverting",
    "unavailable",
    "unknown",
]
FacilityVerificationStatus = Literal[
    "unverified",
    "pending_verification",
    "verified",
    "rejected",
    "needs_reverification",
]
CapacityVerificationStatus = Literal[
    "unverified",
    "verified",
    "stale",
    "unavailable",
]
CapacityFreshness = Literal["current", "stale", "unknown"]
AmbulanceDiversionStatus = Literal[
    "accepting",
    "limited",
    "diverting",
    "unknown",
]
FacilityProvenanceSource = Literal[
    "official_registry_import",
    "manual_operator_entry",
    "partner_facility_feed",
    "seeded_demo",
]


def _normalize_capabilities(values: list[str]) -> list[str]:
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in values:
        cleaned = raw.strip().lower()
        if not cleaned or len(cleaned) > 64:
            continue
        if cleaned not in seen:
            seen.add(cleaned)
            normalized.append(cleaned)
    return normalized


class MedicalFacilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(..., min_length=2, max_length=200)
    facility_type: FacilityType = "hospital"
    external_source_id: str | None = Field(default=None, max_length=160)
    address_line: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    region_or_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    operational_status: OperationalStatus = "unknown"
    emergency_department_status: EmergencyDepartmentStatus = "unknown"
    services_capabilities: list[str] = Field(default_factory=list, max_length=30)
    public_contact: str | None = Field(default=None, max_length=160)
    dispatch_contact_note: str | None = Field(default=None, max_length=300)
    provenance_source: FacilityProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    submit_for_verification: bool = False
    is_demo: bool = False
    reason: str = Field(
        default="Medical facility registered in organization registry.",
        min_length=3,
        max_length=500,
    )

    @model_validator(mode="after")
    def _validate_facility(self) -> MedicalFacilityCreate:
        if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
            raise ValueError("Facility coordinates must be finite WGS84 decimals.")
        self.services_capabilities = _normalize_capabilities(self.services_capabilities)
        return self


class MedicalFacilityUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=200)
    facility_type: FacilityType | None = None
    address_line: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    region_or_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    services_capabilities: list[str] | None = Field(default=None, max_length=30)
    public_contact: str | None = Field(default=None, max_length=160)
    dispatch_contact_note: str | None = Field(default=None, max_length=300)
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_update(self) -> MedicalFacilityUpdate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be provided together when updating coordinates.")
        if self.latitude is not None and self.longitude is not None:
            if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
                raise ValueError("Facility coordinates must be finite WGS84 decimals.")
        if self.services_capabilities is not None:
            self.services_capabilities = _normalize_capabilities(self.services_capabilities)
        return self


class FacilityOperationalStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    operational_status: OperationalStatus | None = None
    emergency_department_status: EmergencyDepartmentStatus | None = None
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _require_any_status(self) -> FacilityOperationalStatusRequest:
        if self.operational_status is None and self.emergency_department_status is None:
            raise ValueError("At least one of operational_status or emergency_department_status must be supplied.")
        return self


class FacilityVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_status: FacilityVerificationStatus
    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class CapacityObservationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    total_beds: int | None = Field(default=None, ge=0, le=50000)
    available_beds: int | None = Field(default=None, ge=0, le=50000)
    icu_beds: int | None = Field(default=None, ge=0, le=5000)
    available_icu_beds: int | None = Field(default=None, ge=0, le=5000)
    ambulance_diversion_status: AmbulanceDiversionStatus = "unknown"
    emergency_department_status: EmergencyDepartmentStatus = "unknown"
    operational_status_snapshot: OperationalStatus = "unknown"
    provenance_source: FacilityProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_counts(self) -> CapacityObservationCreate:
        if (
            self.available_beds is not None
            and self.total_beds is not None
            and self.available_beds > self.total_beds
        ):
            raise ValueError("available_beds cannot exceed total_beds.")
        if (
            self.available_icu_beds is not None
            and self.icu_beds is not None
            and self.available_icu_beds > self.icu_beds
        ):
            raise ValueError("available_icu_beds cannot exceed icu_beds.")
        if (
            self.icu_beds is not None
            and self.total_beds is not None
            and self.icu_beds > self.total_beds
        ):
            raise ValueError("icu_beds cannot exceed total_beds.")
        if self.observed_at is not None and self.expires_at is not None:
            obs_utc = (
                self.observed_at.replace(tzinfo=timezone.utc)
                if self.observed_at.tzinfo is None
                else self.observed_at.astimezone(timezone.utc)
            )
            exp_utc = (
                self.expires_at.replace(tzinfo=timezone.utc)
                if self.expires_at.tzinfo is None
                else self.expires_at.astimezone(timezone.utc)
            )
            if exp_utc <= obs_utc:
                raise ValueError("expires_at must be strictly after observed_at.")
        return self


class CapacityVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    capacity_verification_status: CapacityVerificationStatus
    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class CapacityObservationResponse(BaseModel):
    id: str
    facility_id: str
    total_beds: int | None = None
    available_beds: int | None = None
    icu_beds: int | None = None
    available_icu_beds: int | None = None
    ambulance_diversion_status: AmbulanceDiversionStatus
    emergency_department_status: EmergencyDepartmentStatus
    operational_status_snapshot: OperationalStatus
    capacity_verification_status: CapacityVerificationStatus
    freshness: CapacityFreshness
    is_stale: bool
    provenance_source: FacilityProvenanceSource | None = None
    source_name: str | None = None
    notes: str | None = None
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    verified_at: datetime | None = None
    verification_notes: str | None = None
    capacity_disclosure: str
    is_demo: bool = False


class MedicalFacilityResponse(BaseModel):
    id: str
    organization_id: str | None = None
    external_source_id: str | None = None
    name: str
    facility_type: FacilityType
    address_line: str | None = None
    city: str | None = None
    region_or_state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    latitude: float
    longitude: float
    operational_status: OperationalStatus
    emergency_department_status: EmergencyDepartmentStatus
    services_capabilities: list[str]
    public_contact: str | None = None
    dispatch_contact_note: str | None = None
    verification_status: FacilityVerificationStatus
    verification_notes: str | None = None
    provenance_source: FacilityProvenanceSource
    source_name: str | None = None
    source_reference: str | None = None
    verified_at: datetime | None = None
    last_status_updated_at: datetime | None = None
    is_demo: bool
    created_at: datetime
    updated_at: datetime
    straight_line_km: float | None = None
    private_fields_redacted: bool = False
    disclaimer: str
    capacity: CapacityObservationResponse


class FacilitySummaryResponse(BaseModel):
    total_facilities: int
    verified_facilities: int
    pending_or_unverified_facilities: int
    needs_reverification_facilities: int
    rejected_facilities: int
    operational_facilities: int
    limited_facilities: int
    unavailable_or_closed_facilities: int
    unknown_operational_facilities: int
    current_verified_capacity_facilities: int
    unknown_or_unverified_capacity_facilities: int
    demo_facilities: int
    by_facility_type: dict[str, int]
    generated_at: datetime
    disclaimer: str


class MedicalFacilityEnvelope(BaseModel):
    data: MedicalFacilityResponse
    meta: ResponseMeta


class MedicalFacilityListEnvelope(BaseModel):
    data: list[MedicalFacilityResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class FacilitySummaryEnvelope(BaseModel):
    data: FacilitySummaryResponse
    meta: ResponseMeta


class CapacityObservationEnvelope(BaseModel):
    data: CapacityObservationResponse
    meta: ResponseMeta


class CapacityObservationListEnvelope(BaseModel):
    data: list[CapacityObservationResponse]
    meta: ResponseMeta | PaginatedResponseMeta
