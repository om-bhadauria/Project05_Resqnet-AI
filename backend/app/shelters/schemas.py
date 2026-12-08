from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.flood.schemas import FloodConfidenceLevel, FloodFreshness, FloodRiskAssessment, FloodRiskLevel


LocationKind = Literal["shelter", "safe_zone"]
ShelterFacilityType = Literal[
    "government_shelter",
    "relief_camp",
    "community_shelter",
    "designated_school_building",
    "temporary_evacuation_center",
    "emergency_assembly_point",
    "designated_safe_zone",
    "other_approved_location",
]
ShelterOperationalStatus = Literal[
    "operational",
    "limited_capacity",
    "temporarily_unavailable",
    "closed",
    "unknown",
]
ShelterVerificationStatus = Literal[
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
CapabilityState = Literal["available", "unavailable", "unknown", "not_applicable"]
ShelterProvenanceSource = Literal[
    "official_registry_import",
    "manual_operator_entry",
    "partner_shelter_feed",
    "seeded_demo",
]

ESSENTIAL_CAPABILITY_KEYS: tuple[str, ...] = (
    "drinking_water",
    "toilets",
    "electricity",
    "food_availability",
    "medical_support",
    "first_aid",
    "communication_connectivity",
    "sleeping_arrangements",
    "child_friendly_facilities",
    "womens_facilities",
    "disability_accessibility",
    "wheelchair_accessibility",
    "special_needs_accommodation",
    "transportation_access",
)

SAFE_ZONE_TYPES = frozenset({"emergency_assembly_point", "designated_safe_zone"})


def normalize_capabilities(
    raw: dict[str, CapabilityState] | None,
    *,
    location_kind: LocationKind,
) -> dict[str, CapabilityState]:
    """Return all canonical essential/accessibility capability keys without inventing values.

    Unspecified keys remain 'unknown' (or 'not_applicable' only for sleeping_arrangements
    on safe zones when not explicitly specified).
    """

    source = raw or {}
    unknown_keys = sorted(set(source.keys()) - set(ESSENTIAL_CAPABILITY_KEYS))
    if unknown_keys:
        raise ValueError(f"Unsupported essential capability keys: {', '.join(unknown_keys)}")
    result: dict[str, CapabilityState] = {}
    for key in ESSENTIAL_CAPABILITY_KEYS:
        if key in source:
            result[key] = source[key]
        elif location_kind == "safe_zone" and key == "sleeping_arrangements":
            result[key] = "not_applicable"
        else:
            result[key] = "unknown"
    return result


class ShelterCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    location_kind: LocationKind = "shelter"
    facility_type: ShelterFacilityType = "government_shelter"
    external_source_id: str | None = Field(default=None, max_length=160)
    name: str = Field(..., min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    address_line: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    region_or_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    public_contact: str | None = Field(default=None, max_length=160)
    internal_operational_note: str | None = Field(default=None, max_length=500)
    operational_status: ShelterOperationalStatus = "unknown"
    essential_capabilities: dict[str, CapabilityState] = Field(default_factory=dict)
    provenance_source: ShelterProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    submit_for_verification: bool = False
    is_demo: bool = False
    reason: str = Field(
        default="Shelter or safe zone registered in organization registry.",
        min_length=3,
        max_length=500,
    )

    @model_validator(mode="after")
    def _validate_shelter(self) -> ShelterCreate:
        if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
            raise ValueError("Location coordinates must be finite WGS84 decimals.")
        if self.location_kind == "shelter" and self.facility_type in SAFE_ZONE_TYPES:
            raise ValueError(
                "Safe-zone facility types require location_kind='safe_zone'."
            )
        self.essential_capabilities = normalize_capabilities(
            self.essential_capabilities,
            location_kind=self.location_kind,
        )
        return self


class ShelterUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    location_kind: LocationKind | None = None
    facility_type: ShelterFacilityType | None = None
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    address_line: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=120)
    region_or_state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=80)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    public_contact: str | None = Field(default=None, max_length=160)
    internal_operational_note: str | None = Field(default=None, max_length=500)
    source_name: str | None = Field(default=None, max_length=160)
    source_reference: str | None = Field(default=None, max_length=300)
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_update(self) -> ShelterUpdate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Both latitude and longitude must be supplied together when updating coordinates.")
        if self.latitude is not None and self.longitude is not None:
            if not (math.isfinite(self.latitude) and math.isfinite(self.longitude)):
                raise ValueError("Location coordinates must be finite WGS84 decimals.")
        return self


class ShelterCapabilitiesUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    essential_capabilities: dict[str, CapabilityState] = Field(..., min_length=1)
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_keys(self) -> ShelterCapabilitiesUpdateRequest:
        unknown_keys = sorted(set(self.essential_capabilities.keys()) - set(ESSENTIAL_CAPABILITY_KEYS))
        if unknown_keys:
            raise ValueError(f"Unsupported essential capability keys: {', '.join(unknown_keys)}")
        return self


class ShelterOperationalStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    operational_status: ShelterOperationalStatus
    reason: str = Field(..., min_length=3, max_length=500)


class ShelterVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    verification_status: ShelterVerificationStatus
    verification_notes: str | None = Field(default=None, max_length=500)
    physical_safety_assessed: bool | None = None
    physical_safety_note: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class ShelterCapacityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    total_capacity: int | None = Field(default=None, ge=0, le=500000)
    current_occupancy: int | None = Field(default=None, ge=0, le=500000)
    available_capacity: int | None = Field(default=None, ge=0, le=500000)
    operational_status_snapshot: ShelterOperationalStatus = "unknown"
    provenance_source: ShelterProvenanceSource = "manual_operator_entry"
    source_name: str | None = Field(default=None, max_length=160)
    notes: str | None = Field(default=None, max_length=500)
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    reason: str = Field(..., min_length=3, max_length=500)

    @model_validator(mode="after")
    def _validate_capacity(self) -> ShelterCapacityCreate:
        if (
            self.current_occupancy is not None
            and self.total_capacity is not None
            and self.current_occupancy > self.total_capacity
        ):
            raise ValueError("current_occupancy cannot exceed total_capacity.")
        if (
            self.available_capacity is not None
            and self.total_capacity is not None
            and self.available_capacity > self.total_capacity
        ):
            raise ValueError("available_capacity cannot exceed total_capacity.")
        if (
            self.total_capacity is not None
            and self.current_occupancy is not None
        ):
            expected_available = self.total_capacity - self.current_occupancy
            if self.available_capacity is None:
                self.available_capacity = expected_available
            elif self.available_capacity != expected_available:
                raise ValueError(
                    "available_capacity must equal total_capacity minus current_occupancy when all three are provided."
                )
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


class ShelterCapacityVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    capacity_verification_status: CapacityVerificationStatus
    verification_notes: str | None = Field(default=None, max_length=500)
    reason: str = Field(..., min_length=3, max_length=500)


class ShelterCapacityResponse(BaseModel):
    id: str
    shelter_id: str
    total_capacity: int | None = None
    current_occupancy: int | None = None
    available_capacity: int | None = None
    operational_status_snapshot: ShelterOperationalStatus
    capacity_verification_status: CapacityVerificationStatus
    freshness: CapacityFreshness
    is_stale: bool
    provenance_source: ShelterProvenanceSource | None = None
    source_name: str | None = None
    notes: str | None = None
    observed_at: datetime | None = None
    expires_at: datetime | None = None
    verified_at: datetime | None = None
    verification_notes: str | None = None
    capacity_disclosure: str
    is_demo: bool = False


class ShelterFloodRiskSummary(BaseModel):
    assessment_id: str | None = None
    area_key: str
    status: Literal["assessed", "unassessed"]
    risk_level: FloodRiskLevel | None = None
    risk_score: float | None = None
    confidence_score: float | None = None
    confidence_level: FloodConfidenceLevel | None = None
    freshness: FloodFreshness | Literal["unknown"] = "unknown"
    is_stale: bool = True
    assessed_at: datetime | None = None
    method_version: str | None = None
    missing_inputs: list[str] = Field(default_factory=list)
    physical_safety_verified: bool = False
    safety_limitation: str


class ShelterResponse(BaseModel):
    id: str
    organization_id: str | None = None
    external_source_id: str | None = None
    location_kind: LocationKind
    facility_type: ShelterFacilityType
    name: str
    description: str | None = None
    address_line: str | None = None
    city: str | None = None
    region_or_state: str | None = None
    postal_code: str | None = None
    country: str | None = None
    latitude: float
    longitude: float
    public_contact: str | None = None
    internal_operational_note: str | None = None
    operational_status: ShelterOperationalStatus
    verification_status: ShelterVerificationStatus
    verification_notes: str | None = None
    physical_safety_assessed: bool = False
    physical_safety_note: str | None = None
    essential_capabilities: dict[str, CapabilityState]
    provenance_source: ShelterProvenanceSource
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
    capacity: ShelterCapacityResponse
    flood_risk_context: ShelterFloodRiskSummary


class ShelterFloodRiskDetail(BaseModel):
    shelter_id: str
    shelter_name: str
    location_kind: LocationKind
    verification_status: ShelterVerificationStatus
    operational_status: ShelterOperationalStatus
    physical_safety_assessed: bool
    physical_safety_note: str | None = None
    safety_distinction_notice: str
    persisted_assessment: FloodRiskAssessment | None = None
    live_assessment: FloodRiskAssessment


class ShelterSummaryResponse(BaseModel):
    total_locations: int
    shelters_count: int
    safe_zones_count: int
    verified_locations: int
    pending_or_unverified_locations: int
    needs_reverification_locations: int
    rejected_locations: int
    operational_locations: int
    limited_capacity_locations: int
    unavailable_or_closed_locations: int
    unknown_operational_locations: int
    current_verified_capacity_locations: int
    unknown_or_unverified_capacity_locations: int
    wheelchair_accessible_locations: int
    demo_locations: int
    by_facility_type: dict[str, int]
    generated_at: datetime
    disclaimer: str


class ShelterEnvelope(BaseModel):
    data: ShelterResponse
    meta: ResponseMeta


class ShelterListEnvelope(BaseModel):
    data: list[ShelterResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class ShelterSummaryEnvelope(BaseModel):
    data: ShelterSummaryResponse
    meta: ResponseMeta


class ShelterCapacityEnvelope(BaseModel):
    data: ShelterCapacityResponse
    meta: ResponseMeta


class ShelterCapacityListEnvelope(BaseModel):
    data: list[ShelterCapacityResponse]
    meta: ResponseMeta | PaginatedResponseMeta


class ShelterFloodRiskEnvelope(BaseModel):
    data: ShelterFloodRiskDetail
    meta: ResponseMeta
