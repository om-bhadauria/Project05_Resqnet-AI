from __future__ import annotations

from datetime import datetime, timezone
import math

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.geo import haversine_km
from app.core.models import (
    AuditEventModel,
    FacilityCapacityObservationModel,
    MedicalFacilityModel,
    UserModel,
    utc_now,
)
from app.hospitals.exceptions import (
    HospitalCapacityNotFoundError,
    HospitalNotFoundError,
    HospitalWorkflowError,
    InvalidHospitalQueryError,
)
from app.hospitals.schemas import (
    CapacityObservationCreate,
    CapacityObservationResponse,
    CapacityVerificationRequest,
    FacilityOperationalStatusRequest,
    FacilitySummaryResponse,
    FacilityVerificationRequest,
    MedicalFacilityCreate,
    MedicalFacilityResponse,
    MedicalFacilityUpdate,
)
from app.incidents.schemas import AuditEventResponse


CAPACITY_STALE_HOURS = 6
ORG_VIEW_ROLES = frozenset({"verifier", "rescue_operator", "coordinator", "administrator"})
FACILITY_DISCLAIMER = (
    "Facility listing and straight-line proximity reflect stored registry records only; "
    "presence does not guarantee bed availability or passable access roads. "
    "Straight-line distance is not driving travel time."
)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_org_privileged(actor: UserModel | None) -> bool:
    return actor is not None and actor.role in ORG_VIEW_ROLES


class HospitalRepository:
    """Domain repository for medical facilities, capacity observations, and audit logs."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _audit(
        self,
        *,
        organization_id: str,
        actor_user_id: str | None,
        action: str,
        entity_type: str,
        entity_id: str,
        reason: str,
        details: dict[str, object],
    ) -> None:
        self._session.add(
            AuditEventModel(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                reason=reason,
                details={str(k): str(v) for k, v in details.items()},
            )
        )

    def _load_facility_or_404(
        self,
        facility_id: str,
        actor: UserModel | None,
    ) -> MedicalFacilityModel:
        row = self._session.get(MedicalFacilityModel, facility_id)
        if row is None:
            raise HospitalNotFoundError(facility_id)
        if is_org_privileged(actor):
            if row.organization_id != actor.organization_id:  # type: ignore[union-attr]
                raise HospitalNotFoundError(facility_id)
            return row
        if row.verification_status != "verified":
            raise HospitalNotFoundError(facility_id)
        return row

    def _latest_observations_map(
        self,
        facility_ids: list[str],
    ) -> dict[str, FacilityCapacityObservationModel]:
        if not facility_ids:
            return {}
        rows = self._session.scalars(
            select(FacilityCapacityObservationModel)
            .where(FacilityCapacityObservationModel.facility_id.in_(facility_ids))
            .order_by(
                FacilityCapacityObservationModel.observed_at.desc(),
                FacilityCapacityObservationModel.created_at.desc(),
            )
        ).all()
        latest: dict[str, FacilityCapacityObservationModel] = {}
        for row in rows:
            if row.facility_id not in latest:
                latest[row.facility_id] = row
        return latest

    def _observation_to_response(
        self,
        facility: MedicalFacilityModel,
        obs: FacilityCapacityObservationModel | None,
        *,
        public_redacted: bool,
        now: datetime,
    ) -> CapacityObservationResponse:
        if obs is None:
            return CapacityObservationResponse(
                id="none",
                facility_id=facility.id,
                total_beds=None,
                available_beds=None,
                icu_beds=None,
                available_icu_beds=None,
                ambulance_diversion_status="unknown",
                emergency_department_status=facility.emergency_department_status,  # type: ignore[arg-type]
                operational_status_snapshot=facility.operational_status,  # type: ignore[arg-type]
                capacity_verification_status="unavailable",
                freshness="unknown",
                is_stale=True,
                provenance_source=None,
                source_name=None,
                notes=None,
                observed_at=None,
                expires_at=None,
                verified_at=None,
                verification_notes=None,
                capacity_disclosure=(
                    "No capacity observation recorded; total beds, available beds, and ICU capacity are unknown."
                ),
                is_demo=bool(facility.is_demo),
            )

        observed_at = _ensure_utc(obs.observed_at) or now
        expires_at = _ensure_utc(obs.expires_at)
        age_hours = max(0.0, (now - observed_at).total_seconds() / 3600.0)
        is_stale = (
            obs.capacity_verification_status == "stale"
            or (expires_at is not None and expires_at <= now)
            or age_hours > CAPACITY_STALE_HOURS
        )
        if obs.capacity_verification_status == "unavailable":
            freshness = "unknown"
        else:
            freshness = "stale" if is_stale else "current"

        if public_redacted and obs.capacity_verification_status != "verified":
            return CapacityObservationResponse(
                id=obs.id,
                facility_id=facility.id,
                total_beds=None,
                available_beds=None,
                icu_beds=None,
                available_icu_beds=None,
                ambulance_diversion_status="unknown",
                emergency_department_status=facility.emergency_department_status,  # type: ignore[arg-type]
                operational_status_snapshot=facility.operational_status,  # type: ignore[arg-type]
                capacity_verification_status=obs.capacity_verification_status,  # type: ignore[arg-type]
                freshness=freshness,  # type: ignore[arg-type]
                is_stale=is_stale,
                provenance_source=obs.provenance_source,  # type: ignore[arg-type]
                source_name=obs.source_name,
                notes=None,
                observed_at=observed_at,
                expires_at=expires_at,
                verified_at=_ensure_utc(obs.verified_at),
                verification_notes=None,
                capacity_disclosure=(
                    "Capacity observation is unverified and withheld from public numeric display; availability is unknown."
                ),
                is_demo=bool(obs.is_demo or facility.is_demo),
            )

        disclosure_parts: list[str] = []
        if obs.capacity_verification_status == "verified":
            disclosure_parts.append("Capacity observation is verifier-confirmed.")
        elif obs.capacity_verification_status == "unavailable":
            disclosure_parts.append("Capacity feed marked unavailable; missing metrics remain unknown.")
        else:
            disclosure_parts.append(
                f"Capacity status is {obs.capacity_verification_status}; confirm directly with facility before transfer."
            )
        if is_stale:
            disclosure_parts.append(
                f"Observation is stale (>{CAPACITY_STALE_HOURS}h old or past expiry); real-time beds may differ."
            )
        if obs.available_beds is None or obs.available_icu_beds is None:
            disclosure_parts.append("Unreported bed or ICU fields are null (unknown), not zero.")

        return CapacityObservationResponse(
            id=obs.id,
            facility_id=facility.id,
            total_beds=obs.total_beds,
            available_beds=obs.available_beds,
            icu_beds=obs.icu_beds,
            available_icu_beds=obs.available_icu_beds,
            ambulance_diversion_status=obs.ambulance_diversion_status,  # type: ignore[arg-type]
            emergency_department_status=obs.emergency_department_status,  # type: ignore[arg-type]
            operational_status_snapshot=obs.operational_status_snapshot,  # type: ignore[arg-type]
            capacity_verification_status=obs.capacity_verification_status,  # type: ignore[arg-type]
            freshness=freshness,  # type: ignore[arg-type]
            is_stale=is_stale,
            provenance_source=obs.provenance_source,  # type: ignore[arg-type]
            source_name=obs.source_name,
            notes=None if public_redacted else obs.notes,
            observed_at=observed_at,
            expires_at=expires_at,
            verified_at=_ensure_utc(obs.verified_at),
            verification_notes=None if public_redacted else obs.verification_notes,
            capacity_disclosure=" ".join(disclosure_parts),
            is_demo=bool(obs.is_demo or facility.is_demo),
        )

    def _to_response(
        self,
        row: MedicalFacilityModel,
        obs: FacilityCapacityObservationModel | None,
        *,
        public_redacted: bool,
        now: datetime,
        ref_lat: float | None = None,
        ref_lon: float | None = None,
    ) -> MedicalFacilityResponse:
        distance_km: float | None = None
        if ref_lat is not None and ref_lon is not None:
            distance_km = round(haversine_km(ref_lat, ref_lon, row.latitude, row.longitude), 2)

        return MedicalFacilityResponse(
            id=row.id,
            organization_id=None if public_redacted else row.organization_id,
            external_source_id=None if public_redacted else row.external_source_id,
            name=row.name,
            facility_type=row.facility_type,  # type: ignore[arg-type]
            address_line=row.address_line,
            city=row.city,
            region_or_state=row.region_or_state,
            postal_code=row.postal_code,
            country=row.country,
            latitude=row.latitude,
            longitude=row.longitude,
            operational_status=row.operational_status,  # type: ignore[arg-type]
            emergency_department_status=row.emergency_department_status,  # type: ignore[arg-type]
            services_capabilities=list(row.services_capabilities or []),
            public_contact=row.public_contact,
            dispatch_contact_note=None if public_redacted else row.dispatch_contact_note,
            verification_status=row.verification_status,  # type: ignore[arg-type]
            verification_notes=None if public_redacted else row.verification_notes,
            provenance_source=row.provenance_source,  # type: ignore[arg-type]
            source_name=row.source_name,
            source_reference=None if public_redacted else row.source_reference,
            verified_at=_ensure_utc(row.verified_at),
            last_status_updated_at=_ensure_utc(row.last_status_updated_at),
            is_demo=bool(row.is_demo),
            created_at=_ensure_utc(row.created_at) or now,
            updated_at=_ensure_utc(row.updated_at) or now,
            straight_line_km=distance_km,
            private_fields_redacted=public_redacted,
            disclaimer=FACILITY_DISCLAIMER,
            capacity=self._observation_to_response(
                row,
                obs,
                public_redacted=public_redacted,
                now=now,
            ),
        )

    def _validate_proximity(
        self,
        lat: float | None,
        lon: float | None,
        radius_km: float | None,
    ) -> None:
        if (lat is None) != (lon is None):
            raise InvalidHospitalQueryError("Both lat and lon must be supplied together for proximity lookup.")
        if lat is not None and lon is not None:
            if not (math.isfinite(lat) and -90.0 <= lat <= 90.0):
                raise InvalidHospitalQueryError("lat must be a finite WGS84 latitude in [-90, 90].")
            if not (math.isfinite(lon) and -180.0 <= lon <= 180.0):
                raise InvalidHospitalQueryError("lon must be a finite WGS84 longitude in [-180, 180].")
        if radius_km is not None:
            if lat is None or lon is None:
                raise InvalidHospitalQueryError("radius_km requires lat and lon coordinates.")
            if not math.isfinite(radius_km) or radius_km <= 0.0 or radius_km > 20000.0:
                raise InvalidHospitalQueryError("radius_km must be positive and finite (<= 20000 km).")

    def list_facilities(
        self,
        actor: UserModel | None,
        *,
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
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MedicalFacilityResponse], int]:
        self._validate_proximity(lat, lon, radius_km)
        privileged = is_org_privileged(actor)
        stmt = select(MedicalFacilityModel)

        if privileged:
            stmt = stmt.where(MedicalFacilityModel.organization_id == actor.organization_id)  # type: ignore[union-attr]
            if verification_status:
                stmt = stmt.where(MedicalFacilityModel.verification_status == verification_status)
            elif not include_rejected:
                stmt = stmt.where(MedicalFacilityModel.verification_status != "rejected")
        else:
            stmt = stmt.where(MedicalFacilityModel.verification_status == "verified")
            if verification_status and verification_status != "verified":
                return [], 0

        if facility_type:
            stmt = stmt.where(MedicalFacilityModel.facility_type == facility_type)
        if operational_status:
            stmt = stmt.where(MedicalFacilityModel.operational_status == operational_status)
        if emergency_department_status:
            stmt = stmt.where(MedicalFacilityModel.emergency_department_status == emergency_department_status)
        if is_demo is not None:
            stmt = stmt.where(MedicalFacilityModel.is_demo.is_(is_demo))

        rows = self._session.scalars(
            stmt.order_by(MedicalFacilityModel.updated_at.desc(), MedicalFacilityModel.name.asc())
        ).all()

        cap_needle = capability.strip().lower() if capability and capability.strip() else None
        search_needle = q.strip().lower() if q and q.strip() else None

        filtered: list[tuple[MedicalFacilityModel, float | None]] = []
        for row in rows:
            caps = [str(item).lower() for item in (row.services_capabilities or [])]
            if cap_needle and not any(cap_needle in item for item in caps):
                continue
            if search_needle:
                haystack = " ".join(
                    str(part or "")
                    for part in (
                        row.name,
                        row.city,
                        row.region_or_state,
                        row.address_line,
                        row.facility_type,
                        " ".join(caps),
                    )
                ).lower()
                if search_needle not in haystack:
                    continue
            distance: float | None = None
            if lat is not None and lon is not None:
                distance = haversine_km(lat, lon, row.latitude, row.longitude)
                if radius_km is not None and distance > radius_km:
                    continue
            filtered.append((row, distance))

        if lat is not None and lon is not None:
            filtered.sort(key=lambda pair: (pair[1] if pair[1] is not None else float("inf"), pair[0].name.lower()))
        else:
            filtered.sort(key=lambda pair: pair[0].name.lower())

        total = len(filtered)
        page = filtered[offset : offset + limit]
        obs_map = self._latest_observations_map([pair[0].id for pair in page])
        now = utc_now()
        responses = [
            self._to_response(
                pair[0],
                obs_map.get(pair[0].id),
                public_redacted=not privileged,
                now=now,
                ref_lat=lat,
                ref_lon=lon,
            )
            for pair in page
        ]
        return responses, total

    def get_facility(
        self,
        facility_id: str,
        actor: UserModel | None,
        *,
        lat: float | None = None,
        lon: float | None = None,
    ) -> MedicalFacilityResponse:
        self._validate_proximity(lat, lon, None)
        row = self._load_facility_or_404(facility_id, actor)
        obs_map = self._latest_observations_map([row.id])
        return self._to_response(
            row,
            obs_map.get(row.id),
            public_redacted=not is_org_privileged(actor),
            now=utc_now(),
            ref_lat=lat,
            ref_lon=lon,
        )

    def summary(
        self,
        actor: UserModel | None,
        *,
        is_demo: bool | None = None,
    ) -> FacilitySummaryResponse:
        privileged = is_org_privileged(actor)
        stmt = select(MedicalFacilityModel)
        if privileged:
            stmt = stmt.where(MedicalFacilityModel.organization_id == actor.organization_id)  # type: ignore[union-attr]
        else:
            stmt = stmt.where(MedicalFacilityModel.verification_status == "verified")
        if is_demo is not None:
            stmt = stmt.where(MedicalFacilityModel.is_demo.is_(is_demo))

        rows = self._session.scalars(stmt).all()
        obs_map = self._latest_observations_map([row.id for row in rows])
        now = utc_now()

        by_type: dict[str, int] = {}
        verified_count = 0
        pending_unverified_count = 0
        needs_reverification_count = 0
        rejected_count = 0
        operational_count = 0
        limited_count = 0
        unavailable_closed_count = 0
        unknown_ops_count = 0
        current_verified_cap = 0
        unknown_or_unverified_cap = 0
        demo_count = 0

        for row in rows:
            by_type[row.facility_type] = by_type.get(row.facility_type, 0) + 1
            if row.is_demo:
                demo_count += 1
            if row.verification_status == "verified":
                verified_count += 1
            elif row.verification_status in {"unverified", "pending_verification"}:
                pending_unverified_count += 1
            elif row.verification_status == "needs_reverification":
                needs_reverification_count += 1
            elif row.verification_status == "rejected":
                rejected_count += 1

            if row.operational_status == "operational":
                operational_count += 1
            elif row.operational_status == "limited":
                limited_count += 1
            elif row.operational_status in {"temporarily_unavailable", "closed"}:
                unavailable_closed_count += 1
            else:
                unknown_ops_count += 1

            cap = self._observation_to_response(
                row,
                obs_map.get(row.id),
                public_redacted=not privileged,
                now=now,
            )
            if cap.capacity_verification_status == "verified" and not cap.is_stale:
                current_verified_cap += 1
            else:
                unknown_or_unverified_cap += 1

        return FacilitySummaryResponse(
            total_facilities=len(rows),
            verified_facilities=verified_count,
            pending_or_unverified_facilities=pending_unverified_count,
            needs_reverification_facilities=needs_reverification_count,
            rejected_facilities=rejected_count,
            operational_facilities=operational_count,
            limited_facilities=limited_count,
            unavailable_or_closed_facilities=unavailable_closed_count,
            unknown_operational_facilities=unknown_ops_count,
            current_verified_capacity_facilities=current_verified_cap,
            unknown_or_unverified_capacity_facilities=unknown_or_unverified_cap,
            demo_facilities=demo_count,
            by_facility_type=by_type,
            generated_at=now,
            disclaimer=FACILITY_DISCLAIMER,
        )

    def create_facility(
        self,
        payload: MedicalFacilityCreate,
        actor: UserModel,
    ) -> MedicalFacilityResponse:
        if payload.external_source_id:
            existing = self._session.scalar(
                select(MedicalFacilityModel).where(
                    MedicalFacilityModel.organization_id == actor.organization_id,
                    MedicalFacilityModel.external_source_id == payload.external_source_id,
                )
            )
            if existing is not None:
                raise HospitalWorkflowError(
                    f"A facility with external_source_id '{payload.external_source_id}' already exists in this organization."
                )

        now = utc_now()
        initial_verification = "pending_verification" if payload.submit_for_verification else "unverified"
        row = MedicalFacilityModel(
            organization_id=actor.organization_id,
            external_source_id=payload.external_source_id,
            name=payload.name,
            facility_type=payload.facility_type,
            address_line=payload.address_line,
            city=payload.city,
            region_or_state=payload.region_or_state,
            postal_code=payload.postal_code,
            country=payload.country,
            latitude=payload.latitude,
            longitude=payload.longitude,
            operational_status=payload.operational_status,
            emergency_department_status=payload.emergency_department_status,
            services_capabilities=list(payload.services_capabilities),
            public_contact=payload.public_contact,
            dispatch_contact_note=payload.dispatch_contact_note,
            verification_status=initial_verification,
            provenance_source=payload.provenance_source,
            source_name=payload.source_name,
            source_reference=payload.source_reference,
            created_by_user_id=actor.id,
            last_status_updated_at=now,
            is_demo=payload.is_demo,
            created_at=now,
            updated_at=now,
        )
        self._session.add(row)
        self._session.flush()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.registered",
            entity_type="medical_facility",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "name": row.name,
                "facility_type": row.facility_type,
                "verification_status": row.verification_status,
                "provenance_source": row.provenance_source,
                "is_demo": row.is_demo,
            },
        )
        return self._to_response(row, None, public_redacted=False, now=now)

    def update_facility(
        self,
        facility_id: str,
        payload: MedicalFacilityUpdate,
        actor: UserModel,
    ) -> MedicalFacilityResponse:
        row = self._load_facility_or_404(facility_id, actor)
        changed_fields: list[str] = []
        identity_or_geo_changed = False

        updates = payload.model_dump(exclude_unset=True, exclude={"reason"})
        for field, value in updates.items():
            current = getattr(row, field)
            if current != value:
                setattr(row, field, value)
                changed_fields.append(field)
                if field in {"name", "facility_type", "latitude", "longitude", "address_line"}:
                    identity_or_geo_changed = True

        reverification_triggered = False
        if identity_or_geo_changed and row.verification_status == "verified":
            row.verification_status = "needs_reverification"
            reverification_triggered = True

        row.updated_at = utc_now()
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.updated",
            entity_type="medical_facility",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "changed_fields": ",".join(changed_fields) if changed_fields else "none",
                "reverification_triggered": reverification_triggered,
                "verification_status": row.verification_status,
            },
        )
        obs_map = self._latest_observations_map([row.id])
        return self._to_response(row, obs_map.get(row.id), public_redacted=False, now=utc_now())

    def update_operational_status(
        self,
        facility_id: str,
        payload: FacilityOperationalStatusRequest,
        actor: UserModel,
    ) -> MedicalFacilityResponse:
        row = self._load_facility_or_404(facility_id, actor)
        if row.verification_status == "rejected":
            raise HospitalWorkflowError(
                "Cannot update operational status of a rejected facility record."
            )
        now = utc_now()
        prev_ops = row.operational_status
        prev_ed = row.emergency_department_status
        if payload.operational_status is not None:
            row.operational_status = payload.operational_status
        if payload.emergency_department_status is not None:
            row.emergency_department_status = payload.emergency_department_status
        row.last_status_updated_at = now
        row.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.status_updated",
            entity_type="medical_facility",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "operational_status_from": prev_ops,
                "operational_status_to": row.operational_status,
                "ed_status_from": prev_ed,
                "ed_status_to": row.emergency_department_status,
            },
        )
        obs_map = self._latest_observations_map([row.id])
        return self._to_response(row, obs_map.get(row.id), public_redacted=False, now=now)

    def verify_facility(
        self,
        facility_id: str,
        payload: FacilityVerificationRequest,
        actor: UserModel,
    ) -> MedicalFacilityResponse:
        row = self._load_facility_or_404(facility_id, actor)
        now = utc_now()
        prev_status = row.verification_status
        row.verification_status = payload.verification_status
        row.verification_notes = payload.verification_notes
        row.verified_by_user_id = actor.id
        if payload.verification_status == "verified":
            row.verified_at = now
        elif payload.verification_status == "rejected":
            row.verified_at = None
        row.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.verification_updated",
            entity_type="medical_facility",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "from": prev_status,
                "to": row.verification_status,
            },
        )
        obs_map = self._latest_observations_map([row.id])
        return self._to_response(row, obs_map.get(row.id), public_redacted=False, now=now)

    def record_capacity_observation(
        self,
        facility_id: str,
        payload: CapacityObservationCreate,
        actor: UserModel,
    ) -> CapacityObservationResponse:
        facility = self._load_facility_or_404(facility_id, actor)
        if facility.verification_status == "rejected":
            raise HospitalWorkflowError(
                "Cannot record capacity observations for a rejected facility record."
            )
        now = utc_now()
        observed_at = _ensure_utc(payload.observed_at) or now
        expires_at = _ensure_utc(payload.expires_at)

        obs = FacilityCapacityObservationModel(
            facility_id=facility.id,
            organization_id=actor.organization_id,
            total_beds=payload.total_beds,
            available_beds=payload.available_beds,
            icu_beds=payload.icu_beds,
            available_icu_beds=payload.available_icu_beds,
            ambulance_diversion_status=payload.ambulance_diversion_status,
            emergency_department_status=payload.emergency_department_status,
            operational_status_snapshot=payload.operational_status_snapshot,
            capacity_verification_status="unverified",
            provenance_source=payload.provenance_source,
            source_name=payload.source_name,
            notes=payload.notes,
            observed_at=observed_at,
            expires_at=expires_at,
            reported_by_user_id=actor.id,
            is_demo=bool(facility.is_demo),
            created_at=now,
        )
        self._session.add(obs)
        self._session.flush()
        facility.latest_capacity_observation_id = obs.id
        facility.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.capacity_recorded",
            entity_type="medical_facility",
            entity_id=facility.id,
            reason=payload.reason,
            details={
                "observation_id": obs.id,
                "capacity_verification_status": obs.capacity_verification_status,
                "total_beds": "unknown" if obs.total_beds is None else obs.total_beds,
                "available_beds": "unknown" if obs.available_beds is None else obs.available_beds,
                "available_icu_beds": "unknown" if obs.available_icu_beds is None else obs.available_icu_beds,
                "ambulance_diversion_status": obs.ambulance_diversion_status,
            },
        )
        return self._observation_to_response(facility, obs, public_redacted=False, now=now)

    def verify_capacity_observation(
        self,
        facility_id: str,
        observation_id: str,
        payload: CapacityVerificationRequest,
        actor: UserModel,
    ) -> CapacityObservationResponse:
        facility = self._load_facility_or_404(facility_id, actor)
        obs = self._session.get(FacilityCapacityObservationModel, observation_id)
        if obs is None or obs.facility_id != facility.id or obs.organization_id != actor.organization_id:
            raise HospitalCapacityNotFoundError(observation_id)

        now = utc_now()
        prev_status = obs.capacity_verification_status
        obs.capacity_verification_status = payload.capacity_verification_status
        obs.verification_notes = payload.verification_notes
        obs.verified_by_user_id = actor.id
        obs.verified_at = now if payload.capacity_verification_status == "verified" else obs.verified_at
        facility.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="hospital.capacity_verified",
            entity_type="medical_facility",
            entity_id=facility.id,
            reason=payload.reason,
            details={
                "observation_id": obs.id,
                "from": prev_status,
                "to": obs.capacity_verification_status,
            },
        )
        return self._observation_to_response(facility, obs, public_redacted=False, now=now)

    def capacity_history(
        self,
        facility_id: str,
        actor: UserModel | None,
        *,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[CapacityObservationResponse], int]:
        facility = self._load_facility_or_404(facility_id, actor)
        privileged = is_org_privileged(actor)
        stmt = select(FacilityCapacityObservationModel).where(
            FacilityCapacityObservationModel.facility_id == facility.id
        )
        if not privileged:
            stmt = stmt.where(
                FacilityCapacityObservationModel.capacity_verification_status == "verified"
            )

        rows = self._session.scalars(
            stmt.order_by(
                FacilityCapacityObservationModel.observed_at.desc(),
                FacilityCapacityObservationModel.created_at.desc(),
            )
        ).all()
        total = len(rows)
        page = rows[offset : offset + limit]
        now = utc_now()
        return [
            self._observation_to_response(facility, obs, public_redacted=not privileged, now=now)
            for obs in page
        ], total

    def audit_events(
        self,
        facility_id: str,
        actor: UserModel,
    ) -> list[AuditEventResponse]:
        facility = self._load_facility_or_404(facility_id, actor)
        rows = self._session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.organization_id == actor.organization_id,
                AuditEventModel.entity_type == "medical_facility",
                AuditEventModel.entity_id == facility.id,
            )
            .order_by(AuditEventModel.created_at.desc())
        ).all()
        return [
            AuditEventResponse(
                id=row.id,
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                actor_user_id=row.actor_user_id,
                reason=row.reason,
                details=dict(row.details or {}),
                created_at=_ensure_utc(row.created_at) or utc_now(),
            )
            for row in rows
        ]
