from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user_optional, get_session, require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.hospitals.repository import HospitalRepository
from app.hospitals.schemas import (
    CapacityObservationCreate,
    CapacityObservationEnvelope,
    CapacityObservationListEnvelope,
    CapacityVerificationRequest,
    FacilityOperationalStatusRequest,
    FacilitySummaryEnvelope,
    FacilityVerificationRequest,
    MedicalFacilityCreate,
    MedicalFacilityEnvelope,
    MedicalFacilityListEnvelope,
    MedicalFacilityUpdate,
)
from app.incidents.schemas import AuditListEnvelope


router = APIRouter(prefix="/hospitals", tags=["hospitals"])

OPERATOR_ROLES = ("rescue_operator", "coordinator", "administrator")
VERIFIER_ROLES = ("verifier",)
AUDIT_ROLES = ("verifier", "rescue_operator", "coordinator", "administrator")


@router.get("", response_model=MedicalFacilityListEnvelope)
def list_hospitals(
    request: Request,
    facility_type: str | None = None,
    operational_status: str | None = None,
    emergency_department_status: str | None = None,
    verification_status: str | None = None,
    capability: str | None = None,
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
) -> MedicalFacilityListEnvelope:
    repo = HospitalRepository(session)
    items, total = repo.list_facilities(
        user,
        facility_type=facility_type,
        operational_status=operational_status,
        emergency_department_status=emergency_department_status,
        verification_status=verification_status,
        capability=capability,
        q=q,
        is_demo=is_demo,
        include_rejected=include_rejected,
        lat=lat,
        lon=lon,
        radius_km=radius_km,
        limit=limit,
        offset=offset,
    )
    return MedicalFacilityListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/summary", response_model=FacilitySummaryEnvelope)
def hospital_summary(
    request: Request,
    is_demo: bool | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> FacilitySummaryEnvelope:
    data = HospitalRepository(session).summary(user, is_demo=is_demo)
    return FacilitySummaryEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{facility_id}", response_model=MedicalFacilityEnvelope)
def get_hospital(
    facility_id: str,
    request: Request,
    lat: float | None = None,
    lon: float | None = None,
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> MedicalFacilityEnvelope:
    data = HospitalRepository(session).get_facility(facility_id, user, lat=lat, lon=lon)
    return MedicalFacilityEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("", response_model=MedicalFacilityEnvelope, status_code=status.HTTP_201_CREATED)
def create_hospital(
    payload: MedicalFacilityCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> MedicalFacilityEnvelope:
    data = HospitalRepository(session).create_facility(payload, user)
    commit_or_raise(session)
    return MedicalFacilityEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.patch("/{facility_id}", response_model=MedicalFacilityEnvelope)
def update_hospital(
    facility_id: str,
    payload: MedicalFacilityUpdate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> MedicalFacilityEnvelope:
    data = HospitalRepository(session).update_facility(facility_id, payload, user)
    commit_or_raise(session)
    return MedicalFacilityEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.patch("/{facility_id}/status", response_model=MedicalFacilityEnvelope)
def update_hospital_status(
    facility_id: str,
    payload: FacilityOperationalStatusRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> MedicalFacilityEnvelope:
    data = HospitalRepository(session).update_operational_status(facility_id, payload, user)
    commit_or_raise(session)
    return MedicalFacilityEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.patch("/{facility_id}/verification", response_model=MedicalFacilityEnvelope)
def verify_hospital(
    facility_id: str,
    payload: FacilityVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> MedicalFacilityEnvelope:
    data = HospitalRepository(session).verify_facility(facility_id, payload, user)
    commit_or_raise(session)
    return MedicalFacilityEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post(
    "/{facility_id}/capacity",
    response_model=CapacityObservationEnvelope,
    status_code=status.HTTP_201_CREATED,
)
def record_hospital_capacity(
    facility_id: str,
    payload: CapacityObservationCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*OPERATOR_ROLES)),
) -> CapacityObservationEnvelope:
    data = HospitalRepository(session).record_capacity_observation(facility_id, payload, user)
    commit_or_raise(session)
    return CapacityObservationEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.patch(
    "/{facility_id}/capacity/{observation_id}/verification",
    response_model=CapacityObservationEnvelope,
)
def verify_hospital_capacity(
    facility_id: str,
    observation_id: str,
    payload: CapacityVerificationRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*VERIFIER_ROLES)),
) -> CapacityObservationEnvelope:
    data = HospitalRepository(session).verify_capacity_observation(
        facility_id,
        observation_id,
        payload,
        user,
    )
    commit_or_raise(session)
    return CapacityObservationEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{facility_id}/capacity-history", response_model=CapacityObservationListEnvelope)
def list_hospital_capacity_history(
    facility_id: str,
    request: Request,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: Session = Depends(get_session),
    user: UserModel | None = Depends(get_current_user_optional),
) -> CapacityObservationListEnvelope:
    items, total = HospitalRepository(session).capacity_history(
        facility_id,
        user,
        limit=limit,
        offset=offset,
    )
    return CapacityObservationListEnvelope(
        data=items,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(items),
            total=total,
        ),
    )


@router.get("/{facility_id}/audit", response_model=AuditListEnvelope)
def list_hospital_audit(
    facility_id: str,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles(*AUDIT_ROLES)),
) -> AuditListEnvelope:
    data = HospitalRepository(session).audit_events(facility_id, user)
    return AuditListEnvelope(
        data=data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )
