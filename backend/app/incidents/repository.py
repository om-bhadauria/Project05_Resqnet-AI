from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.models import AuditEventModel, IncidentModel, UserModel
from app.core.spatial import build_bounding_box_filter, is_postgis_available
from app.incidents.public_view import build_public_incident
from app.incidents.schemas import (
    IncidentCreate,
    IncidentLocation,
    IncidentResponse,
    ObservedIncidentStatus,
    PublicIncidentResponse,
    VerificationStatus,
)


class IncidentNotFoundError(LookupError):
    pass


class InvalidIncidentTransitionError(ValueError):
    pass


class InvalidIncidentQueryError(ValueError):
    pass


class DuplicateIncidentError(ValueError):
    """Raised when the same reporter resubmits an identical recent report."""

    def __init__(self, incident_id: str) -> None:
        super().__init__("An identical report was submitted recently.")
        self.incident_id = incident_id


@dataclass(frozen=True)
class IncidentClassification:
    """Server-owned classification for a persisted citizen report.

    The client never supplies this value. The HTTP route represents a live,
    network-submitted report and passes OPERATIONAL_CITIZEN_SUBMISSION; seeded
    fixtures are written directly with is_demo=True. The standalone Demo app
    has no HTTP gateway, so it cannot reach this repository at all.
    """

    is_demo: bool
    source: str
    audit_reason: str


OPERATIONAL_CITIZEN_SUBMISSION = IncidentClassification(
    is_demo=False,
    source="citizen_report",
    audit_reason="Citizen incident report submitted",
)

DUPLICATE_WINDOW_MINUTES = 5


class SqlAlchemyIncidentRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _response(self, incident: IncidentModel) -> IncidentResponse:
        return IncidentResponse(
            id=UUID(incident.id),
            category=incident.category,
            description=incident.description,
            location=IncidentLocation(
                label=incident.location_label,
                latitude=incident.latitude,
                longitude=incident.longitude,
            ),
            observed_at=incident.observed_at,
            reported_at=incident.reported_at,
            observed_status=incident.observed_status,
            estimated_risk=incident.estimated_risk,
            verification_status=incident.verification_status,
            source=incident.source,
            is_demo=incident.is_demo,
        )

    def list(
        self,
        bounds: tuple[float, float, float, float] | None = None,
    ) -> list[IncidentResponse]:
        statement = select(IncidentModel)
        if bounds is not None:
            min_longitude, min_latitude, max_longitude, max_latitude = bounds
            use_postgis = is_postgis_available(self.session)
            statement = statement.where(
                build_bounding_box_filter(
                    min_longitude,
                    min_latitude,
                    max_longitude,
                    max_latitude,
                    lat_col=IncidentModel.latitude,
                    lon_col=IncidentModel.longitude,
                    use_postgis=use_postgis,
                )
            )
        records = self.session.scalars(statement.order_by(IncidentModel.observed_at.desc())).all()
        return [self._response(record) for record in records]

    def list_public(
        self,
        bounds: tuple[float, float, float, float] | None = None,
    ) -> list[PublicIncidentResponse]:
        statement = select(IncidentModel).where(
            IncidentModel.verification_status != VerificationStatus.rejected.value
        )
        records = self.session.scalars(
            statement.order_by(IncidentModel.observed_at.desc())
        ).all()
        public_records = [build_public_incident(record) for record in records]
        if bounds is None:
            return public_records
        # Filter on the published approximate point, never the stored coordinate.
        # Filtering on exact storage would turn bbox into a precision oracle.
        min_longitude, min_latitude, max_longitude, max_latitude = bounds
        in_lon = (
            (lambda lon: min_longitude <= lon <= max_longitude)
            if min_longitude <= max_longitude
            else (lambda lon: lon >= min_longitude or lon <= max_longitude)
        )
        return [
            record
            for record in public_records
            if record.location.latitude is not None
            and record.location.longitude is not None
            and min_latitude <= record.location.latitude <= max_latitude
            and in_lon(record.location.longitude)
        ]

    def get_public(self, incident_id: UUID) -> PublicIncidentResponse:
        record = self.get_model(incident_id)
        if record.verification_status == VerificationStatus.rejected.value:
            raise IncidentNotFoundError(str(incident_id))
        return build_public_incident(record)

    def list_for_organization(
        self,
        organization_id: str,
        *,
        verification_status: str | None = None,
        observed_status: str | None = None,
        estimated_risk: str | None = None,
        record_mode: str | None = None,
        history: str | None = None,
        search: str | None = None,
        bounds: tuple[float, float, float, float] | None = None,
    ) -> list[IncidentResponse]:
        statement = select(IncidentModel).where(
            IncidentModel.organization_id == organization_id
        )
        if verification_status is not None:
            if verification_status not in {
                item.value for item in VerificationStatus
            }:
                raise InvalidIncidentQueryError(
                    "verification_status is not a recognized review state."
                )
            statement = statement.where(
                IncidentModel.verification_status == verification_status
            )
        if observed_status is not None:
            if observed_status not in {
                item.value for item in ObservedIncidentStatus
            }:
                raise InvalidIncidentQueryError(
                    "observed_status is not a recognized incident state."
                )
            statement = statement.where(
                IncidentModel.observed_status == observed_status
            )
        if estimated_risk is not None:
            if estimated_risk not in {"high", "elevated", "lower", "unknown"}:
                raise InvalidIncidentQueryError(
                    "estimated_risk is not a recognized risk level."
                )
            statement = statement.where(
                IncidentModel.estimated_risk == estimated_risk
            )
        if record_mode is not None:
            if record_mode not in {"operational", "demo"}:
                raise InvalidIncidentQueryError(
                    "record_mode must be operational or demo."
                )
            statement = statement.where(
                IncidentModel.is_demo.is_(record_mode == "demo")
            )
        if history is not None:
            if history not in {"active", "historical"}:
                raise InvalidIncidentQueryError(
                    "history must be active or historical."
                )
            historical = or_(
                IncidentModel.observed_status
                == ObservedIncidentStatus.resolved.value,
                IncidentModel.verification_status
                == VerificationStatus.rejected.value,
            )
            statement = statement.where(
                historical if history == "historical" else ~historical
            )
        if search is not None:
            term = search.strip()
            if len(term) > 120:
                raise InvalidIncidentQueryError(
                    "search must be 120 characters or fewer."
                )
            if term:
                escaped = (
                    term.replace("\\", "\\\\")
                    .replace("%", "\\%")
                    .replace("_", "\\_")
                )
                pattern = f"%{escaped}%"
                statement = statement.where(
                    or_(
                        IncidentModel.description.ilike(pattern, escape="\\"),
                        IncidentModel.location_label.ilike(pattern, escape="\\"),
                        IncidentModel.category.ilike(pattern, escape="\\"),
                        IncidentModel.source.ilike(pattern, escape="\\"),
                    )
                )
        if bounds is not None:
            min_longitude, min_latitude, max_longitude, max_latitude = bounds
            use_postgis = is_postgis_available(self.session)
            statement = statement.where(
                build_bounding_box_filter(
                    min_longitude,
                    min_latitude,
                    max_longitude,
                    max_latitude,
                    lat_col=IncidentModel.latitude,
                    lon_col=IncidentModel.longitude,
                    use_postgis=use_postgis,
                )
            )
        records = self.session.scalars(
            statement.order_by(IncidentModel.observed_at.desc())
        ).all()
        return [self._response(record) for record in records]

    def list_mine(
        self,
        organization_id: str,
        user_id: str,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[IncidentResponse], int]:
        """Return one page of the authenticated reporter's own reports.

        Both the tenant and reporter identity must come from the verified
        server-side user record. Request input never selects the owner.
        """

        filters = (
            IncidentModel.organization_id == organization_id,
            IncidentModel.reporter_user_id == user_id,
        )
        total = (
            self.session.scalar(
                select(func.count()).select_from(IncidentModel).where(*filters)
            )
            or 0
        )
        records = self.session.scalars(
            select(IncidentModel)
            .where(*filters)
            .order_by(
                IncidentModel.reported_at.desc(),
                IncidentModel.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._response(record) for record in records], total

    def get_model(self, incident_id: UUID) -> IncidentModel:
        record = self.session.get(IncidentModel, str(incident_id))
        if record is None:
            raise IncidentNotFoundError(str(incident_id))
        return record

    def get(self, incident_id: UUID) -> IncidentResponse:
        return self._response(self.get_model(incident_id))

    def create(
        self,
        payload: IncidentCreate,
        actor: UserModel,
        *,
        classification: IncidentClassification,
    ) -> IncidentResponse:
        now = datetime.now(timezone.utc)
        location_label = payload.location_text or "Location not provided"
        duplicate_id = self.session.scalar(
            select(IncidentModel.id).where(
                IncidentModel.organization_id == actor.organization_id,
                IncidentModel.reporter_user_id == actor.id,
                IncidentModel.category == payload.category.value,
                IncidentModel.description == payload.description,
                IncidentModel.location_label == location_label,
                IncidentModel.reported_at >= now - timedelta(
                    minutes=DUPLICATE_WINDOW_MINUTES
                ),
                (
                    IncidentModel.latitude.is_(None)
                    if payload.latitude is None
                    else IncidentModel.latitude == payload.latitude
                ),
                (
                    IncidentModel.longitude.is_(None)
                    if payload.longitude is None
                    else IncidentModel.longitude == payload.longitude
                ),
            )
        )
        if duplicate_id is not None:
            raise DuplicateIncidentError(duplicate_id)

        location_wkt = (
            f"POINT({payload.longitude} {payload.latitude})"
            if payload.latitude is not None and payload.longitude is not None
            else None
        )
        incident = IncidentModel(
            organization_id=actor.organization_id,
            reporter_user_id=actor.id,
            category=payload.category.value,
            description=payload.description,
            location_label=location_label,
            latitude=payload.latitude,
            longitude=payload.longitude,
            location_wkt=location_wkt,
            observed_at=payload.observed_at or now,
            reported_at=now,
            observed_status=ObservedIncidentStatus.reported.value,
            estimated_risk="unknown",
            verification_status=VerificationStatus.unverified.value,
            source=classification.source,
            is_demo=classification.is_demo,
        )
        self.session.add(incident)
        self.session.flush()
        details = {
            "classification": "demo" if classification.is_demo else "operational",
        }
        if payload.latitude is not None and payload.longitude is not None:
            details["coordinates"] = f"{payload.longitude},{payload.latitude}"
        self._audit(actor, "incident.created", incident, classification.audit_reason, details)
        return self._response(incident)

    def change_verification(
        self,
        incident_id: UUID,
        status: VerificationStatus,
        reason: str,
        actor: UserModel,
    ) -> IncidentResponse:
        incident = self.get_model_for_organization(incident_id, actor.organization_id)
        allowed = {
            VerificationStatus.unverified.value: {VerificationStatus.under_review.value},
            VerificationStatus.under_review.value: {
                VerificationStatus.corroborated.value,
                VerificationStatus.verified.value,
                VerificationStatus.rejected.value,
            },
            VerificationStatus.corroborated.value: {
                VerificationStatus.verified.value,
                VerificationStatus.rejected.value,
            },
            VerificationStatus.verified.value: set(),
            VerificationStatus.rejected.value: set(),
        }
        if status.value not in allowed.get(incident.verification_status, set()):
            raise InvalidIncidentTransitionError("Verification status transition is not allowed.")
        previous = incident.verification_status
        incident.verification_status = status.value
        self._audit(
            actor,
            "incident.verification_changed",
            incident,
            reason,
            {"from": previous, "to": status.value},
        )
        return self._response(incident)

    def change_observed_status(
        self,
        incident_id: UUID,
        status: ObservedIncidentStatus,
        reason: str,
        actor: UserModel,
    ) -> IncidentResponse:
        incident = self.get_model_for_organization(incident_id, actor.organization_id)
        allowed = {
            ObservedIncidentStatus.reported.value: {ObservedIncidentStatus.triaged.value},
            ObservedIncidentStatus.triaged.value: {ObservedIncidentStatus.active.value, ObservedIncidentStatus.resolved.value},
            ObservedIncidentStatus.active.value: {ObservedIncidentStatus.resolved.value},
            ObservedIncidentStatus.resolved.value: set(),
        }
        if status.value not in allowed.get(incident.observed_status, set()):
            raise InvalidIncidentTransitionError("Observed status transition is not allowed.")
        previous = incident.observed_status
        incident.observed_status = status.value
        self._audit(
            actor,
            "incident.observed_status_changed",
            incident,
            reason,
            {"from": previous, "to": status.value},
        )
        return self._response(incident)

    def audit_events(
        self,
        incident_id: UUID,
        organization_id: str,
    ) -> list[AuditEventModel]:
        self.get_model_for_organization(incident_id, organization_id)
        return self.session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.entity_type == "incident",
                AuditEventModel.entity_id == str(incident_id),
                AuditEventModel.organization_id == organization_id,
            )
            .order_by(AuditEventModel.created_at.asc())
        ).all()

    def get_model_for_organization(
        self,
        incident_id: UUID,
        organization_id: str,
    ) -> IncidentModel:
        incident = self.get_model(incident_id)
        if incident.organization_id != organization_id:
            raise IncidentNotFoundError(str(incident_id))
        return incident

    def _audit(
        self,
        actor: UserModel,
        action: str,
        incident: IncidentModel,
        reason: str,
        details: dict[str, str],
    ) -> None:
        self.session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action=action,
                entity_type="incident",
                entity_id=incident.id,
                reason=reason,
                details=details,
            )
        )


def parse_bbox(value: str | None) -> tuple[float, float, float, float] | None:
    if value is None:
        return None
    try:
        parts = [part.strip() for part in value.split(",")]
        if len(parts) != 4:
            raise ValueError("bbox must contain exactly 4 comma-separated values")
        floats = [float(p) for p in parts]
        if not all(math.isfinite(f) for f in floats):
            raise ValueError("bbox coordinates must be finite numbers")
        min_longitude, min_latitude, max_longitude, max_latitude = floats
    except ValueError as exc:
        raise InvalidIncidentQueryError(
            "bbox must contain min_longitude,min_latitude,max_longitude,max_latitude."
        ) from exc
    if not (
        -180 <= min_longitude <= 180
        and -180 <= max_longitude <= 180
        and -90 <= min_latitude <= 90
        and -90 <= max_latitude <= 90
        and min_longitude <= max_longitude
        and min_latitude <= max_latitude
    ):
        raise InvalidIncidentQueryError("bbox coordinates are invalid or reversed.")
    return min_longitude, min_latitude, max_longitude, max_latitude

