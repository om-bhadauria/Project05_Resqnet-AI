from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_session, require_roles
from app.api.schemas import PaginatedResponseMeta, ResponseMeta
from app.core.database import commit_or_raise
from app.core.models import UserModel
from app.incidents.evidence import (
    SqlAlchemyIncidentEvidenceRepository,
    discard_stored_evidence,
    evidence_response,
    read_evidence_bytes,
    store_evidence,
    validate_evidence_bytes,
)
from app.incidents.repository import (
    OPERATIONAL_CITIZEN_SUBMISSION,
    SqlAlchemyIncidentRepository,
    parse_bbox,
)
from app.incidents.schemas import (
    AuditEventResponse,
    AuditListEnvelope,
    EvidenceEnvelope,
    EvidenceListEnvelope,
    IncidentCreate,
    IncidentEnvelope,
    IncidentListEnvelope,
    IncidentSatelliteEvidenceEnvelope,
    IncidentSatelliteEvidenceResponse,
    IncidentTimelineEnvelope,
    MyIncidentListEnvelope,
    ObservedStatusTransitionRequest,
    PublicIncidentEnvelope,
    PublicIncidentListEnvelope,
    VerificationTransitionRequest,
)
from app.incidents.timeline import incident_timeline


router = APIRouter(prefix="/incidents", tags=["incidents"])


@router.get("", response_model=PublicIncidentListEnvelope)
def list_incidents(
    request: Request,
    bbox: str | None = None,
    session: Session = Depends(get_session),
) -> PublicIncidentListEnvelope:
    return PublicIncidentListEnvelope(
        data=SqlAlchemyIncidentRepository(session).list_public(parse_bbox(bbox)),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/review-queue", response_model=IncidentListEnvelope)
def review_queue(
    request: Request,
    verification_status: str | None = None,
    observed_status: str | None = None,
    estimated_risk: str | None = None,
    record_mode: str | None = None,
    history: str | None = None,
    q: str | None = None,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator")),
) -> IncidentListEnvelope:
    return IncidentListEnvelope(
        data=SqlAlchemyIncidentRepository(session).list_for_organization(
            user.organization_id,
            verification_status=verification_status,
            observed_status=observed_status,
            estimated_risk=estimated_risk,
            record_mode=record_mode,
            history=history,
            search=q,
        ),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/mine", response_model=MyIncidentListEnvelope)
def list_my_incidents(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> MyIncidentListEnvelope:
    """List the authenticated citizen's own reports, newest first.

    Ownership and tenant scope come only from the verified token's user
    record. Any identifier supplied in the query string is ignored.
    """

    data, total = SqlAlchemyIncidentRepository(session).list_mine(
        user.organization_id,
        user.id,
        limit=limit,
        offset=offset,
    )
    return MyIncidentListEnvelope(
        data=data,
        meta=PaginatedResponseMeta(
            request_id=request.state.request_id,
            limit=limit,
            offset=offset,
            count=len(data),
            total=total,
        ),
    )


@router.get("/{incident_id}", response_model=PublicIncidentEnvelope)
def get_incident(incident_id: UUID, request: Request, session: Session = Depends(get_session)) -> PublicIncidentEnvelope:
    return PublicIncidentEnvelope(
        data=SqlAlchemyIncidentRepository(session).get_public(incident_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{incident_id}/timeline", response_model=IncidentTimelineEnvelope)
def get_incident_timeline(
    incident_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator")),
) -> IncidentTimelineEnvelope:
    return IncidentTimelineEnvelope(
        data=incident_timeline(session, incident_id, user.organization_id),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.post("", response_model=IncidentEnvelope, status_code=status.HTTP_201_CREATED)
def create_incident(
    payload: IncidentCreate,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> IncidentEnvelope:
    data = SqlAlchemyIncidentRepository(session).create(
        payload,
        user,
        classification=OPERATIONAL_CITIZEN_SUBMISSION,
    )
    commit_or_raise(session)
    return IncidentEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post("/{incident_id}/verification", response_model=IncidentEnvelope)
def transition_verification(
    incident_id: UUID,
    payload: VerificationTransitionRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier")),
) -> IncidentEnvelope:
    data = SqlAlchemyIncidentRepository(session).change_verification(incident_id, payload.status, payload.reason, user)
    commit_or_raise(session)
    return IncidentEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.patch("/{incident_id}/observed-status", response_model=IncidentEnvelope)
def transition_observed_status(
    incident_id: UUID,
    payload: ObservedStatusTransitionRequest,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator")),
) -> IncidentEnvelope:
    data = SqlAlchemyIncidentRepository(session).change_observed_status(incident_id, payload.status, payload.reason, user)
    commit_or_raise(session)
    return IncidentEnvelope(data=data, meta=ResponseMeta(request_id=request.state.request_id))


@router.post(
    "/{incident_id}/evidence",
    response_model=EvidenceEnvelope,
    status_code=status.HTTP_201_CREATED,
)
async def upload_incident_evidence(
    incident_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> EvidenceEnvelope:
    """Attach one photo to an incident the authenticated citizen owns.

    The body is the raw image. The declared ``Content-Type`` is only a claim;
    the stored media type comes from the validated bytes. A failed database
    write removes the just-written file so no misleading record remains.
    """

    repository = SqlAlchemyIncidentEvidenceRepository(session)
    incident = repository.owned_incident(incident_id, user)
    repository.require_absent(incident)

    image = validate_evidence_bytes(
        request.headers.get("content-type"),
        await request.body(),
        max_bytes=request.app.state.settings.incident_evidence_max_bytes,
    )
    storage = request.app.state.storage_service
    pending, stored = store_evidence(storage, incident.id, image=image)
    try:
        repository.add(incident, user, pending)
        commit_or_raise(session)
    except Exception:
        discard_stored_evidence(storage, stored.relative_path)
        raise
    return EvidenceEnvelope(
        data=evidence_response(pending),
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{incident_id}/evidence", response_model=EvidenceListEnvelope)
def list_incident_evidence(
    incident_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> EvidenceListEnvelope:
    repository = SqlAlchemyIncidentEvidenceRepository(session)
    incident = repository.owned_incident(incident_id, user)
    row = repository.get_for_incident(incident)
    return EvidenceListEnvelope(
        data=[evidence_response(row)] if row is not None else [],
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{incident_id}/evidence/{evidence_id}/content")
def get_incident_evidence_content(
    incident_id: UUID,
    evidence_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("citizen")),
) -> Response:
    repository = SqlAlchemyIncidentEvidenceRepository(session)
    row = repository.get_owned(incident_id, evidence_id, user)
    data = read_evidence_bytes(request.app.state.storage_service, row)
    extension = ".png" if row.media_type == "image/png" else ".jpg"
    return Response(
        content=data,
        media_type=row.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="evidence-{row.id}{extension}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{incident_id}/audit", response_model=AuditListEnvelope)
def incident_audit(
    incident_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator")),
) -> AuditListEnvelope:
    events = SqlAlchemyIncidentRepository(session).audit_events(
        incident_id,
        user.organization_id,
    )
    return AuditListEnvelope(
        data=[AuditEventResponse(id=item.id, action=item.action, entity_type=item.entity_type, entity_id=item.entity_id, actor_user_id=item.actor_user_id, reason=item.reason, details=item.details, created_at=item.created_at) for item in events],
        meta=ResponseMeta(request_id=request.state.request_id),
    )


@router.get("/{incident_id}/satellite-evidence", response_model=IncidentSatelliteEvidenceEnvelope)
def get_incident_satellite_evidence(
    incident_id: UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: UserModel = Depends(require_roles("verifier", "rescue_operator", "coordinator", "administrator")),
) -> IncidentSatelliteEvidenceEnvelope:
    from datetime import timezone
    from fastapi import HTTPException
    from app.core.models import IncidentModel
    from app.risk_engine.service import _find_satellite_evidence_for_point, get_point_risk_assessment
    from app.api.routes.weather import get_weather_service

    incident = session.get(IncidentModel, str(incident_id))
    if not incident or incident.organization_id != user.organization_id:
        raise HTTPException(status_code=404, detail="Incident not found.")

    lat = incident.latitude
    lon = incident.longitude
    sat_status = "unavailable"
    water_detected = False
    evidence_category = "satellite_unavailable"
    sensor = None
    mission = None
    observed_at = None
    area_km2 = None
    confidence = None
    baseline_status = None
    scl_status = None
    valid_coverage = None
    point_score = None
    point_level = None
    limitations: list[str] = []

    if lat is not None and lon is not None:
        now = datetime.now(timezone.utc)
        sat_ev = _find_satellite_evidence_for_point(session, lat, lon, now)
        if sat_ev and sat_ev.available:
            sat_status = "available"
            water_detected = sat_ev.flood_detected
            evidence_category = (
                sat_ev.evidence_category
                if sat_ev.evidence_category
                in (
                    "surface_water_observation",
                    "potential_flood_change",
                    "validated_flood_evidence",
                    "baseline_unavailable",
                    "satellite_unavailable",
                )
                else "surface_water_observation"
            )
            sensor = sat_ev.sensor
            mission = sat_ev.mission
            observed_at = sat_ev.observed_at
            area_km2 = sat_ev.area_km2
            confidence = sat_ev.confidence
            baseline_status = sat_ev.baseline_status
            scl_status = sat_ev.scl_status
            valid_coverage = sat_ev.valid_coverage_percent
            limitations = list(sat_ev.limitations)
        else:
            limitations = ["No overlapping satellite flood extent currently covers this point."]

        weather_svc = get_weather_service(request)
        try:
            pt_risk = get_point_risk_assessment(
                session=session,
                weather_service=weather_svc,
                latitude=lat,
                longitude=lon,
                now=now,
            )
            if pt_risk and pt_risk.features:
                prop = pt_risk.features[0].properties
                point_score = prop.score
                point_level = prop.risk_level
        except Exception:
            pass

    response_data = IncidentSatelliteEvidenceResponse(
        incident_id=incident_id,
        latitude=lat or 0.0,
        longitude=lon or 0.0,
        satellite_status=sat_status,
        water_detected=water_detected,
        evidence_category=evidence_category,
        sensor=sensor,
        mission=mission,
        observed_at=observed_at,
        area_km2=area_km2,
        confidence=confidence,
        baseline_status=baseline_status,
        scl_status=scl_status,
        valid_coverage_percent=valid_coverage,
        point_risk_score=point_score,
        point_risk_level=point_level,
        limitations=limitations,
    )
    return IncidentSatelliteEvidenceEnvelope(
        data=response_data,
        meta=ResponseMeta(request_id=request.state.request_id),
    )


