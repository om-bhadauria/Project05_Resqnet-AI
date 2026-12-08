from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_optional, get_session, require_roles
from app.api.routes.weather import get_weather_service
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.flood.service import FloodIntelligenceService
from app.incidents.schemas import AuditListEnvelope
from app.shelters.repository import ShelterRepository
from app.shelters.schemas import (
    LocationKind,
    ShelterCapabilitiesUpdateRequest,
    ShelterCapacityCreate,
    ShelterCapacityEnvelope,
    ShelterCapacityListEnvelope,
    ShelterCapacityVerificationRequest,
    ShelterCreate,
    ShelterEnvelope,
    ShelterFloodRiskEnvelope,
    ShelterListEnvelope,
    ShelterOperationalStatusRequest,
    ShelterSummaryEnvelope,
    ShelterUpdate,
    ShelterVerificationRequest,
)
from app.weather.service import WeatherService


router = APIRouter(tags=["shelters and safe zones"])

OPERATOR_ROLES = ("rescue_operator", "coordinator", "administrator")
VERIFIER_ROLES = ("verifier",)
AUDIT_ROLES = ("verifier", "rescue_operator", "coordinator", "administrator")


def _flood_service(
    request: Request,
    session: Session,
    weather_service: WeatherService,
) -> FloodIntelligenceService:
    sat_engine = getattr(request.app.state, "satellite_processing_engine", None)
    return FloodIntelligenceService(
        session=session,
        weather_service=weather_service,
        settings=request.app.state.settings,
        satellite_processing_available=sat_engine is not None,
        now=datetime.now(timezone.utc),
    )


def _list_locations_impl(
    *,
    request: Request,
    session: Session,
    user: UserModel | None,
    location_kind: LocationKind | None,
    facility_type: str | None,
    operational_status: str | None,
    verification_status: str | None,
    has_available_capacity: bool | None,
    essential_service: str | None,
    wheelchair_accessible: bool | None,
    disability_accessible: bool | None,
    flood_risk_level: str | None,
    q: str | None,
    is_demo: bool | None,
    include_rejected: bool,
    lat: float | None,
    lon: float | None,
    radius_km: float | None,
    limit: int,
    offset: int,
) -> ShelterListEnvelope:
    items, total = ShelterRepository(session).list_shelters(
        user,
        location_kind=location_kind,
        facility_type=facility_type,
        operational_status=operational_status,
        verification_status=verification_status,
        has_available_capacity=has_available_capacity,
        essential_service=essential_service,
        wheelchair_accessible=wheelchair_accessible,
        disability_accessible=disability_accessible,
        flood_risk_level=flood_risk_level,
        q=q,
        is_demo=is_demo,
        include_rejected=include_rejected,
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )
    return ShelterListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


# ---------------------------------------------------------------------------
# Unified /shelters routes (supports both shelters & safe zones via location_kind)
# ---------------------------------------------------------------------------


@router.get("/shelters", response_model=ShelterListEnvelope)
def list_shelters(
    request: Request,
    location_kind: LocationKind | None = None,
    facility_type: str | None = None,
    operational_status: str | None = None,
    verification_status: str | None = None,
    has_available_capacity: bool | None = None,
    essential_service: str | None = None,
    wheelchair_accessible: bool | None = None,
    disability_accessible: bool | None = None,
    flood_risk_level: str | None = None,
    q: str | None = None,
    is_demo: bool | None = None,
    include_rejected: bool = False,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: float | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterListEnvelope:
    return _list_locations_impl(
        request=request,
        session=session,
        user=user,
        location_kind=location_kind,
        facility_type=facility_type,
        operational_status=operational_status,
        verification_status=verification_status,
        has_available_capacity=has_available_capacity,
        essential_service=essential_service,
        wheelchair_accessible=wheelchair_accessible,
        disability_accessible=disability_accessible,
        flood_risk_level=flood_risk_level,
        q=q,
        is_demo=is_demo,
        include_rejected=include_rejected,
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )


@router.get("/shelters/summary", response_model=ShelterSummaryEnvelope)
def shelter_summary(
    request: Request,
    location_kind: LocationKind | None = None,
    is_demo: bool | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterSummaryEnvelope:
    data = ShelterRepository(session).summary(user, location_kind=location_kind, is_demo=is_demo)
    return ShelterSummaryEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/shelters/{shelter_id}", response_model=ShelterEnvelope)
def get_shelter(
    shelter_id: str,
    request: Request,
    lat: float | None = None,
    lon: float | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterEnvelope:
    data = ShelterRepository(session).get_shelter(shelter_id, user, lat=lat, lon=lon)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/shelters", response_model=ShelterEnvelope, status_code=status.HTTP_201_CREATED)
def create_shelter(
    payload: ShelterCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).create_shelter(payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/shelters/{shelter_id}", response_model=ShelterEnvelope)
def update_shelter(
    shelter_id: str,
    payload: ShelterUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_shelter(shelter_id, payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/shelters/{shelter_id}/capabilities", response_model=ShelterEnvelope)
def update_shelter_capabilities(
    shelter_id: str,
    payload: ShelterCapabilitiesUpdateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_capabilities(shelter_id, payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/shelters/{shelter_id}/status", response_model=ShelterEnvelope)
def update_shelter_status(
    shelter_id: str,
    payload: ShelterOperationalStatusRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_operational_status(shelter_id, payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/shelters/{shelter_id}/verification", response_model=ShelterEnvelope)
def verify_shelter(
    shelter_id: str,
    payload: ShelterVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).verify_shelter(shelter_id, payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post(
    "/shelters/{shelter_id}/capacity",
    response_model=ShelterCapacityEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def record_shelter_capacity(
    shelter_id: str,
    payload: ShelterCapacityCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterCapacityEnvelope:
    data = ShelterRepository(session).record_capacity_observation(shelter_id, payload, user)
    commit_or_raise(session)
    return ShelterCapacityEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch(
    "/shelters/{shelter_id}/capacity/{observation_id}/verification",
    response_model=ShelterCapacityEnvelope,
)
def verify_shelter_capacity(
    shelter_id: str,
    observation_id: str,
    payload: ShelterCapacityVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> ShelterCapacityEnvelope:
    data = ShelterRepository(session).verify_capacity_observation(
        shelter_id,
        observation_id,
        payload,
        user,
    )
    commit_or_raise(session)
    return ShelterCapacityEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/shelters/{shelter_id}/capacity-history", response_model=ShelterCapacityListEnvelope)
def list_shelter_capacity_history(
    shelter_id: str,
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterCapacityListEnvelope:
    items, total = ShelterRepository(session).capacity_history(
        shelter_id,
        user,
        limit=limit,
        offset=offset,
    )
    return ShelterCapacityListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/shelters/{shelter_id}/flood-risk", response_model=ShelterFloodRiskEnvelope)
def get_shelter_flood_risk(
    shelter_id: str,
    request: Request,
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterFloodRiskEnvelope:
    data = ShelterRepository(session).get_flood_risk_detail(
        shelter_id,
        user,
        _flood_service(request, session, weather_service),
    )
    return ShelterFloodRiskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/shelters/{shelter_id}/audit", response_model=AuditListEnvelope)
def list_shelter_audit(
    shelter_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*AUDIT_ROLES)),
) -> AuditListEnvelope:
    data = ShelterRepository(session).audit_events(shelter_id, user)
    return AuditListEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


# ---------------------------------------------------------------------------
# Dedicated /safe-zones routes enforcing location_kind="safe_zone"
# ---------------------------------------------------------------------------


@router.get("/safe-zones", response_model=ShelterListEnvelope)
def list_safe_zones(
    request: Request,
    facility_type: str | None = None,
    operational_status: str | None = None,
    verification_status: str | None = None,
    has_available_capacity: bool | None = None,
    essential_service: str | None = None,
    wheelchair_accessible: bool | None = None,
    disability_accessible: bool | None = None,
    flood_risk_level: str | None = None,
    q: str | None = None,
    is_demo: bool | None = None,
    include_rejected: bool = False,
    lat: float | None = None,
    lon: float | None = None,
    radius_km: float | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterListEnvelope:
    return _list_locations_impl(
        request=request,
        session=session,
        user=user,
        location_kind="safe_zone",
        facility_type=facility_type,
        operational_status=operational_status,
        verification_status=verification_status,
        has_available_capacity=has_available_capacity,
        essential_service=essential_service,
        wheelchair_accessible=wheelchair_accessible,
        disability_accessible=disability_accessible,
        flood_risk_level=flood_risk_level,
        q=q,
        is_demo=is_demo,
        include_rejected=include_rejected,
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )


@router.get("/safe-zones/summary", response_model=ShelterSummaryEnvelope)
def safe_zone_summary(
    request: Request,
    is_demo: bool | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterSummaryEnvelope:
    data = ShelterRepository(session).summary(user, location_kind="safe_zone", is_demo=is_demo)
    return ShelterSummaryEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/safe-zones/{shelter_id}", response_model=ShelterEnvelope)
def get_safe_zone(
    shelter_id: str,
    request: Request,
    lat: float | None = None,
    lon: float | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterEnvelope:
    data = ShelterRepository(session).get_shelter(
        shelter_id,
        user,
        required_kind="safe_zone",
        lat=lat,
        lon=lon,
    )
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/safe-zones", response_model=ShelterEnvelope, status_code=status.HTTP_201_CREATED)
def create_safe_zone(
    payload: ShelterCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    safe_payload = payload.model_copy(
        update={
            "location_kind": "safe_zone",
            "facility_type": (
                payload.facility_type
                if payload.facility_type in {"emergency_assembly_point", "designated_safe_zone", "other_approved_location"}
                else "designated_safe_zone"
            ),
        }
    )
    data = ShelterRepository(session).create_shelter(safe_payload, user)
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/safe-zones/{shelter_id}", response_model=ShelterEnvelope)
def update_safe_zone(
    shelter_id: str,
    payload: ShelterUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_shelter(
        shelter_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/safe-zones/{shelter_id}/verification", response_model=ShelterEnvelope)
def verify_safe_zone(
    shelter_id: str,
    payload: ShelterVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).verify_shelter(
        shelter_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/safe-zones/{shelter_id}/flood-risk", response_model=ShelterFloodRiskEnvelope)
def get_safe_zone_flood_risk(
    shelter_id: str,
    request: Request,
    session: Session = Depends(get_session),
    weather_service: WeatherService = Depends(get_weather_service),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterFloodRiskEnvelope:
    data = ShelterRepository(session).get_flood_risk_detail(
        shelter_id,
        user,
        _flood_service(request, session, weather_service),
        required_kind="safe_zone",
    )
    return ShelterFloodRiskEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/safe-zones/{shelter_id}/capabilities", response_model=ShelterEnvelope)
def update_safe_zone_capabilities(
    shelter_id: str,
    payload: ShelterCapabilitiesUpdateRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_capabilities(
        shelter_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/safe-zones/{shelter_id}/status", response_model=ShelterEnvelope)
def update_safe_zone_status(
    shelter_id: str,
    payload: ShelterOperationalStatusRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterEnvelope:
    data = ShelterRepository(session).update_operational_status(
        shelter_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post(
    "/safe-zones/{shelter_id}/capacity",
    response_model=ShelterCapacityEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def record_safe_zone_capacity(
    shelter_id: str,
    payload: ShelterCapacityCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> ShelterCapacityEnvelope:
    data = ShelterRepository(session).record_capacity_observation(
        shelter_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterCapacityEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch(
    "/safe-zones/{shelter_id}/capacity/{observation_id}/verification",
    response_model=ShelterCapacityEnvelope,
)
def verify_safe_zone_capacity(
    shelter_id: str,
    observation_id: str,
    payload: ShelterCapacityVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> ShelterCapacityEnvelope:
    data = ShelterRepository(session).verify_capacity_observation(
        shelter_id,
        observation_id,
        payload,
        user,
        required_kind="safe_zone",
    )
    commit_or_raise(session)
    return ShelterCapacityEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.get("/safe-zones/{shelter_id}/capacity-history", response_model=ShelterCapacityListEnvelope)
def list_safe_zone_capacity_history(
    shelter_id: str,
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> ShelterCapacityListEnvelope:
    items, total = ShelterRepository(session).capacity_history(
        shelter_id,
        user,
        required_kind="safe_zone",
        limit=limit,
        offset=offset,
    )
    return ShelterCapacityListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/safe-zones/{shelter_id}/audit", response_model=AuditListEnvelope)
def list_safe_zone_audit(
    shelter_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*AUDIT_ROLES)),
) -> AuditListEnvelope:
    data = ShelterRepository(session).audit_events(
        shelter_id,
        user,
        required_kind="safe_zone",
    )
    return AuditListEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))
