from __future__ import annotations

from datetime import datetime, timezone
import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.geo import haversine_km
from app.core.models import (
    AuditEventModel,
    FloodRiskAssessmentModel,
    ShelterCapacityObservationModel,
    ShelterSafeZoneModel,
    UserModel,
    utc_now,
)
from app.flood.methodology import area_key_for
from app.flood.repository import FloodRepository, _assessment_from_row
from app.flood.schemas import FloodRiskAssessment
from app.flood.service import FloodIntelligenceService
from app.incidents.schemas import AuditEventResponse
from app.shelters.exceptions import (
    InvalidShelterQueryError,
    ShelterCapacityNotFoundError,
    ShelterNotFoundError,
    ShelterWorkflowError,
)
from app.shelters.schemas import (
    ESSENTIAL_CAPABILITY_KEYS,
    LocationKind,
    SAFE_ZONE_TYPES,
    ShelterCapabilitiesUpdateRequest,
    ShelterCapacityCreate,
    ShelterCapacityResponse,
    ShelterCapacityVerificationRequest,
    ShelterCreate,
    ShelterFloodRiskDetail,
    ShelterFloodRiskSummary,
    ShelterOperationalStatusRequest,
    ShelterResponse,
    ShelterSummaryResponse,
    ShelterUpdate,
    ShelterVerificationRequest,
    normalize_capabilities,
)


CAPACITY_STALE_HOURS = 6
FLOOD_STALE_HOURS = 6
ORG_VIEW_ROLES = frozenset({"verifier", "rescue_operator", "coordinator", "administrator"})
SHELTER_DISCLAIMER = (
    "Shelter and safe-zone listings reflect stored registry records only; verification confirmability, "
    "operational status, capacity freshness, and flood risk are independent. Low modelled flood risk "
    "never guarantees physical safety, and straight-line distance is not travel time."
)


def _ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_org_privileged(actor: UserModel | None) -> bool:
    return actor is not None and actor.role in ORG_VIEW_ROLES


class ShelterRepository:
    """Domain repository for shelters, designated safe zones, occupancy, flood context, and audit logs."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def _audit(
        self,
        *,
        organization_id: str,
        actor_user_id: str | None,
        action: str,
        entity_id: str,
        reason: str,
        details: dict[str, object],
    ) -> None:
        self._session.add(
            AuditEventModel(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action=action,
                entity_type="shelter_safe_zone",
                entity_id=entity_id,
                reason=reason,
                details={str(k): str(v) for k, v in details.items()},
            )
        )

    def _load_shelter_or_404(
        self,
        shelter_id: str,
        actor: UserModel | None,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterSafeZoneModel:
        row = self._session.get(ShelterSafeZoneModel, shelter_id)
        if row is None:
            raise ShelterNotFoundError(shelter_id)
        if required_kind is not None and row.location_kind != required_kind:
            raise ShelterNotFoundError(shelter_id)
        if is_org_privileged(actor):
            if row.organization_id != actor.organization_id:  # type: ignore[union-attr]
                raise ShelterNotFoundError(shelter_id)
            return row
        if row.verification_status != "verified":
            raise ShelterNotFoundError(shelter_id)
        return row

    def _latest_observations_map(
        self,
        shelter_ids: list[str],
    ) -> dict[str, ShelterCapacityObservationModel]:
        if not shelter_ids:
            return {}
        rows = self._session.scalars(
            select(ShelterCapacityObservationModel)
            .where(ShelterCapacityObservationModel.shelter_id.in_(shelter_ids))
            .order_by(
                ShelterCapacityObservationModel.observed_at.desc(),
                ShelterCapacityObservationModel.created_at.desc(),
                ShelterCapacityObservationModel.id.desc(),
            )
        ).all()
        latest: dict[str, ShelterCapacityObservationModel] = {}
        for row in rows:
            if row.shelter_id not in latest:
                latest[row.shelter_id] = row
        return latest

    def _persisted_flood_map(
        self,
        rows: list[ShelterSafeZoneModel],
    ) -> dict[str, FloodRiskAssessment]:
        if not rows:
            return {}
        area_keys = sorted({area_key_for(r.latitude, r.longitude) for r in rows})
        try:
            orm_rows = self._session.scalars(
                select(FloodRiskAssessmentModel)
                .where(FloodRiskAssessmentModel.area_key.in_(area_keys))
                .order_by(FloodRiskAssessmentModel.calculated_at.desc())
            ).all()
        except Exception:
            return {}
        latest: dict[str, FloodRiskAssessment] = {}
        for item in orm_rows:
            if item.area_key not in latest:
                latest[item.area_key] = _assessment_from_row(item)
        return latest

    def _flood_summary_for_row(
        self,
        row: ShelterSafeZoneModel,
        assessment: FloodRiskAssessment | None,
        now: datetime,
    ) -> ShelterFloodRiskSummary:
        area_key = area_key_for(row.latitude, row.longitude)
        if assessment is None:
            return ShelterFloodRiskSummary(
                assessment_id=None,
                area_key=area_key,
                status="unassessed",
                risk_level=None,
                risk_score=None,
                confidence_score=None,
                confidence_level=None,
                freshness="unknown",
                is_stale=True,
                assessed_at=None,
                method_version=None,
                missing_inputs=[
                    "no_persisted_flood_assessment",
                    "terrain_dem_unconfigured",
                ],
                physical_safety_verified=bool(row.physical_safety_assessed),
                safety_limitation=(
                    "No persisted Flood Intelligence assessment covers this coordinate cell; missing risk data is never a guarantee of physical safety."
                ),
            )

        assessed_at = _ensure_utc(assessment.calculated_at) or now
        age_hours = max(0.0, (now - assessed_at).total_seconds() / 3600.0)
        is_stale = assessment.freshness == "stale" or age_hours > FLOOD_STALE_HOURS
        freshness = "stale" if is_stale else assessment.freshness

        limitations: list[str] = [
            "Modelled flood risk is contextual only and never proves structural or physical safety."
        ]
        if assessment.risk_level == "low":
            limitations.append(
                "Low modelled flood risk does not establish physical safety or flood immunity."
            )
        if not row.physical_safety_assessed:
            limitations.append("Independent physical safety attestation has not been recorded.")
        if is_stale:
            limitations.append(f"Flood assessment is stale (>{FLOOD_STALE_HOURS}h old).")
        if assessment.missing_inputs:
            limitations.append(f"Missing inputs: {', '.join(assessment.missing_inputs)}.")

        return ShelterFloodRiskSummary(
            assessment_id=assessment.id,
            area_key=area_key,
            status="assessed",
            risk_level=assessment.risk_level,
            risk_score=assessment.risk_score,
            confidence_score=assessment.confidence_score,
            confidence_level=assessment.confidence_level,
            freshness=freshness,  # type: ignore[arg-type]
            is_stale=is_stale,
            assessed_at=assessed_at,
            method_version=assessment.method_version,
            missing_inputs=list(assessment.missing_inputs),
            physical_safety_verified=bool(row.physical_safety_assessed),
            safety_limitation=" ".join(limitations),
        )

    def _observation_to_response(
        self,
        shelter: ShelterSafeZoneModel,
        obs: ShelterCapacityObservationModel | None,
        *,
        public_redacted: bool,
        now: datetime,
    ) -> ShelterCapacityResponse:
        if obs is None:
            return ShelterCapacityResponse(
                id="none",
                shelter_id=shelter.id,
                total_capacity=None,
                current_occupancy=None,
                available_capacity=None,
                operational_status_snapshot=shelter.operational_status,  # type: ignore[arg-type]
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
                    "No safe-zone accommodation metrics recorded; safe zones are designated assembly points."
                    if shelter.location_kind == "safe_zone"
                    else "No occupancy or capacity observation recorded; capacity values are unknown."
                ),
                is_demo=bool(shelter.is_demo),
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
            return ShelterCapacityResponse(
                id=obs.id,
                shelter_id=shelter.id,
                total_capacity=None,
                current_occupancy=None,
                available_capacity=None,
                operational_status_snapshot=shelter.operational_status,  # type: ignore[arg-type]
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
                    "Capacity observation is unverified and withheld from public numeric display; capacity is unknown."
                ),
                is_demo=bool(obs.is_demo or shelter.is_demo),
            )

        parts: list[str] = []
        if obs.capacity_verification_status == "verified":
            parts.append("Capacity observation is verifier-confirmed.")
        elif obs.capacity_verification_status == "unavailable":
            parts.append("Capacity telemetry marked unavailable; unreported values remain unknown.")
        else:
            parts.append(
                f"Capacity status is {obs.capacity_verification_status}; confirm site space before routing."
            )
        if is_stale:
            parts.append(
                f"Observation is stale (>{CAPACITY_STALE_HOURS}h old or past expiry); occupancy may have changed."
            )
        if (
            obs.total_capacity is None
            or obs.current_occupancy is None
            or obs.available_capacity is None
        ):
            parts.append("Missing capacity fields remain null (unknown) and are not inferred as zero.")

        return ShelterCapacityResponse(
            id=obs.id,
            shelter_id=shelter.id,
            total_capacity=obs.total_capacity,
            current_occupancy=obs.current_occupancy,
            available_capacity=obs.available_capacity,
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
            capacity_disclosure=" ".join(parts),
            is_demo=bool(obs.is_demo or shelter.is_demo),
        )

    def _to_response(
        self,
        row: ShelterSafeZoneModel,
        obs: ShelterCapacityObservationModel | None,
        flood_assessment: FloodRiskAssessment | None,
        *,
        public_redacted: bool,
        now: datetime,
        ref_lat: float | None = None,
        ref_lon: float | None = None,
    ) -> ShelterResponse:
        distance_km: float | None = None
        if ref_lat is not None and ref_lon is not None:
            distance_km = round(haversine_km(ref_lat, ref_lon, row.latitude, row.longitude), 2)

        caps = normalize_capabilities(
            dict(row.essential_capabilities or {}),
            location_kind=row.location_kind,  # type: ignore[arg-type]
        )

        return ShelterResponse(
            id=row.id,
            organization_id=None if public_redacted else row.organization_id,
            external_source_id=None if public_redacted else row.external_source_id,
            location_kind=row.location_kind,  # type: ignore[arg-type]
            facility_type=row.facility_type,  # type: ignore[arg-type]
            name=row.name,
            description=row.description,
            address_line=row.address_line,
            city=row.city,
            region_or_state=row.region_or_state,
            postal_code=row.postal_code,
            country=row.country,
            latitude=row.latitude,
            longitude=row.longitude,
            public_contact=row.public_contact,
            internal_operational_note=None if public_redacted else row.internal_operational_note,
            operational_status=row.operational_status,  # type: ignore[arg-type]
            verification_status=row.verification_status,  # type: ignore[arg-type]
            verification_notes=None if public_redacted else row.verification_notes,
            physical_safety_assessed=bool(row.physical_safety_assessed),
            physical_safety_note=None if public_redacted else row.physical_safety_note,
            essential_capabilities=caps,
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
            disclaimer=SHELTER_DISCLAIMER,
            capacity=self._observation_to_response(
                row,
                obs,
                public_redacted=public_redacted,
                now=now,
            ),
            flood_risk_context=self._flood_summary_for_row(row, flood_assessment, now),
        )

    def _validate_proximity(
        self,
        lat: float | None,
        lon: float | None,
        radius_km: float | None,
    ) -> None:
        if (lat is None) != (lon is None):
            raise InvalidShelterQueryError("Both lat and lon must be provided together for proximity queries.")
        if lat is not None and lon is not None:
            if not (math.isfinite(lat) and -90.0 <= lat <= 90.0):
                raise InvalidShelterQueryError("lat must be a finite WGS84 latitude in [-90, 90].")
            if not (math.isfinite(lon) and -180.0 <= lon <= 180.0):
                raise InvalidShelterQueryError("lon must be a finite WGS84 longitude in [-180, 180].")
        if radius_km is not None:
            if lat is None or lon is None:
                raise InvalidShelterQueryError("radius_km requires lat and lon coordinates.")
            if not math.isfinite(radius_km) or radius_km <= 0.0 or radius_km > 20000.0:
                raise InvalidShelterQueryError("radius_km must be positive and finite (<= 20000 km).")

    def list_shelters(
        self,
        actor: UserModel | None,
        *,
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
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ShelterResponse], int]:
        self._validate_proximity(lat, lon, radius_km)
        if essential_service and essential_service.strip() not in ESSENTIAL_CAPABILITY_KEYS:
            raise InvalidShelterQueryError(
                f"Unsupported essential_service filter '{essential_service}'."
            )

        privileged = is_org_privileged(actor)
        stmt = select(ShelterSafeZoneModel)
        if privileged:
            stmt = stmt.where(ShelterSafeZoneModel.organization_id == actor.organization_id)  # type: ignore[union-attr]
            if verification_status:
                stmt = stmt.where(ShelterSafeZoneModel.verification_status == verification_status)
            elif not include_rejected:
                stmt = stmt.where(ShelterSafeZoneModel.verification_status != "rejected")
        else:
            stmt = stmt.where(ShelterSafeZoneModel.verification_status == "verified")
            if verification_status and verification_status != "verified":
                return [], 0

        if location_kind:
            stmt = stmt.where(ShelterSafeZoneModel.location_kind == location_kind)
        if facility_type:
            stmt = stmt.where(ShelterSafeZoneModel.facility_type == facility_type)
        if operational_status:
            stmt = stmt.where(ShelterSafeZoneModel.operational_status == operational_status)
        if is_demo is not None:
            stmt = stmt.where(ShelterSafeZoneModel.is_demo.is_(is_demo))

        rows = self._session.scalars(
            stmt.order_by(ShelterSafeZoneModel.updated_at.desc(), ShelterSafeZoneModel.name.asc())
        ).all()

        obs_map = self._latest_observations_map([r.id for r in rows])
        flood_map = self._persisted_flood_map(list(rows))
        now = utc_now()
        service_key = essential_service.strip() if essential_service and essential_service.strip() else None
        q_needle = q.strip().lower() if q and q.strip() else None

        candidates: list[tuple[ShelterSafeZoneModel, float | None]] = []
        for row in rows:
            caps = normalize_capabilities(
                dict(row.essential_capabilities or {}),
                location_kind=row.location_kind,  # type: ignore[arg-type]
            )
            if service_key and caps.get(service_key) != "available":
                continue
            if wheelchair_accessible is True and caps.get("wheelchair_accessibility") != "available":
                continue
            if disability_accessible is True and caps.get("disability_accessibility") != "available":
                continue

            if has_available_capacity is not None:
                cap_resp = self._observation_to_response(
                    row,
                    obs_map.get(row.id),
                    public_redacted=not privileged,
                    now=now,
                )
                has_open = cap_resp.available_capacity is not None and cap_resp.available_capacity > 0
                if has_available_capacity and not has_open:
                    continue
                if not has_available_capacity and has_open:
                    continue

            if flood_risk_level:
                assessment = flood_map.get(area_key_for(row.latitude, row.longitude))
                if assessment is None or assessment.risk_level != flood_risk_level:
                    continue

            if q_needle:
                haystack = " ".join(
                    str(part or "")
                    for part in (
                        row.name,
                        row.description,
                        row.city,
                        row.region_or_state,
                        row.address_line,
                        row.facility_type,
                        row.location_kind,
                    )
                ).lower()
                if q_needle not in haystack:
                    continue

            distance: float | None = None
            if lat is not None and lon is not None:
                distance = haversine_km(lat, lon, row.latitude, row.longitude)
                if radius_km is not None and distance > radius_km:
                    continue
            candidates.append((row, distance))

        if lat is not None and lon is not None:
            candidates.sort(
                key=lambda pair: (
                    pair[1] if pair[1] is not None else float("inf"),
                    pair[0].name.lower(),
                )
            )
        else:
            candidates.sort(key=lambda pair: pair[0].name.lower())

        total = len(candidates)
        page = candidates[offset : offset + limit]
        items = [
            self._to_response(
                pair[0],
                obs_map.get(pair[0].id),
                flood_map.get(area_key_for(pair[0].latitude, pair[0].longitude)),
                public_redacted=not privileged,
                now=now,
                ref_lat=lat,
                ref_lon=lon,
            )
            for pair in page
        ]
        return items, total

    def get_shelter(
        self,
        shelter_id: str,
        actor: UserModel | None,
        *,
        required_kind: LocationKind | None = None,
        lat: float | None = None,
        lon: float | None = None,
    ) -> ShelterResponse:
        self._validate_proximity(lat, lon, None)
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        obs_map = self._latest_observations_map([row.id])
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            obs_map.get(row.id),
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=not is_org_privileged(actor),
            now=utc_now(),
            ref_lat=lat,
            ref_lon=lon,
        )

    def get_flood_risk_detail(
        self,
        shelter_id: str,
        actor: UserModel | None,
        flood_service: FloodIntelligenceService,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterFloodRiskDetail:
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        privileged = is_org_privileged(actor)
        flood_map = self._persisted_flood_map([row])
        persisted = flood_map.get(area_key_for(row.latitude, row.longitude))
        live = flood_service.assess_area(
            latitude=row.latitude,
            longitude=row.longitude,
            area_name=row.name,
        )
        return ShelterFloodRiskDetail(
            shelter_id=row.id,
            shelter_name=row.name,
            location_kind=row.location_kind,  # type: ignore[arg-type]
            verification_status=row.verification_status,  # type: ignore[arg-type]
            operational_status=row.operational_status,  # type: ignore[arg-type]
            physical_safety_assessed=bool(row.physical_safety_assessed),
            physical_safety_note=row.physical_safety_note if privileged else None,
            safety_distinction_notice=(
                "Low modelled flood risk never proves physical safety and does not promote a shelter into a verified safe zone. "
                "Verify terrain elevation, building integrity, access road passability, and missing weather/DEM inputs."
            ),
            persisted_assessment=persisted,
            live_assessment=live,
        )

    def summary(
        self,
        actor: UserModel | None,
        *,
        location_kind: LocationKind | None = None,
        is_demo: bool | None = None,
    ) -> ShelterSummaryResponse:
        privileged = is_org_privileged(actor)
        stmt = select(ShelterSafeZoneModel)
        if privileged:
            stmt = stmt.where(ShelterSafeZoneModel.organization_id == actor.organization_id)  # type: ignore[union-attr]
        else:
            stmt = stmt.where(ShelterSafeZoneModel.verification_status == "verified")
        if location_kind:
            stmt = stmt.where(ShelterSafeZoneModel.location_kind == location_kind)
        if is_demo is not None:
            stmt = stmt.where(ShelterSafeZoneModel.is_demo.is_(is_demo))

        rows = self._session.scalars(stmt).all()
        obs_map = self._latest_observations_map([r.id for r in rows])
        now = utc_now()

        shelters_count = 0
        safe_zones_count = 0
        verified_count = 0
        pending_count = 0
        needs_reverification_count = 0
        rejected_count = 0
        operational_count = 0
        limited_count = 0
        unavailable_closed_count = 0
        unknown_ops_count = 0
        current_verified_cap = 0
        unknown_or_unverified_cap = 0
        wheelchair_count = 0
        demo_count = 0
        by_type: dict[str, int] = {}

        for row in rows:
            by_type[row.facility_type] = by_type.get(row.facility_type, 0) + 1
            if row.location_kind == "safe_zone":
                safe_zones_count += 1
            else:
                shelters_count += 1
            if row.is_demo:
                demo_count += 1

            if row.verification_status == "verified":
                verified_count += 1
            elif row.verification_status in {"unverified", "pending_verification"}:
                pending_count += 1
            elif row.verification_status == "needs_reverification":
                needs_reverification_count += 1
            elif row.verification_status == "rejected":
                rejected_count += 1

            if row.operational_status == "operational":
                operational_count += 1
            elif row.operational_status == "limited_capacity":
                limited_count += 1
            elif row.operational_status in {"temporarily_unavailable", "closed"}:
                unavailable_closed_count += 1
            else:
                unknown_ops_count += 1

            caps = dict(row.essential_capabilities or {})
            if caps.get("wheelchair_accessibility") == "available":
                wheelchair_count += 1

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

        return ShelterSummaryResponse(
            total_locations=len(rows),
            shelters_count=shelters_count,
            safe_zones_count=safe_zones_count,
            verified_locations=verified_count,
            pending_or_unverified_locations=pending_count,
            needs_reverification_locations=needs_reverification_count,
            rejected_locations=rejected_count,
            operational_locations=operational_count,
            limited_capacity_locations=limited_count,
            unavailable_or_closed_locations=unavailable_closed_count,
            unknown_operational_locations=unknown_ops_count,
            current_verified_capacity_locations=current_verified_cap,
            unknown_or_unverified_capacity_locations=unknown_or_unverified_cap,
            wheelchair_accessible_locations=wheelchair_count,
            demo_locations=demo_count,
            by_facility_type=by_type,
            generated_at=now,
            disclaimer=SHELTER_DISCLAIMER,
        )

    def create_shelter(
        self,
        payload: ShelterCreate,
        actor: UserModel,
    ) -> ShelterResponse:
        if payload.external_source_id:
            existing = self._session.scalar(
                select(ShelterSafeZoneModel).where(
                    ShelterSafeZoneModel.organization_id == actor.organization_id,
                    ShelterSafeZoneModel.external_source_id == payload.external_source_id,
                )
            )
            if existing is not None:
                raise ShelterWorkflowError(
                    f"A location with external_source_id '{payload.external_source_id}' already exists in this organization."
                )

        now = utc_now()
        initial_verification = "pending_verification" if payload.submit_for_verification else "unverified"
        row = ShelterSafeZoneModel(
            organization_id=actor.organization_id,
            external_source_id=payload.external_source_id,
            location_kind=payload.location_kind,
            facility_type=payload.facility_type,
            name=payload.name,
            description=payload.description,
            address_line=payload.address_line,
            city=payload.city,
            region_or_state=payload.region_or_state,
            postal_code=payload.postal_code,
            country=payload.country,
            latitude=payload.latitude,
            longitude=payload.longitude,
            public_contact=payload.public_contact,
            internal_operational_note=payload.internal_operational_note,
            operational_status=payload.operational_status,
            verification_status=initial_verification,
            physical_safety_assessed=False,
            essential_capabilities=dict(payload.essential_capabilities),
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
            action="shelter.registered",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "name": row.name,
                "location_kind": row.location_kind,
                "facility_type": row.facility_type,
                "verification_status": row.verification_status,
                "is_demo": row.is_demo,
            },
        )
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            None,
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=False,
            now=now,
        )

    def update_shelter(
        self,
        shelter_id: str,
        payload: ShelterUpdate,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterResponse:
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        if row.verification_status == "rejected":
            raise ShelterWorkflowError("Cannot update metadata on a rejected location record.")

        updates = payload.model_dump(exclude_unset=True, exclude={"reason"})
        next_kind = updates.get("location_kind", row.location_kind)
        next_type = updates.get("facility_type", row.facility_type)
        if next_kind == "shelter" and next_type in SAFE_ZONE_TYPES:
            raise ShelterWorkflowError("Safe-zone facility types require location_kind='safe_zone'.")

        changed_fields: list[str] = []
        identity_or_geo_changed = False
        for field, value in updates.items():
            current = getattr(row, field)
            if current != value:
                setattr(row, field, value)
                changed_fields.append(field)
                if field in {"name", "location_kind", "facility_type", "latitude", "longitude", "address_line"}:
                    identity_or_geo_changed = True

        reverification_triggered = False
        if identity_or_geo_changed:
            row.physical_safety_assessed = False
            if row.verification_status == "verified":
                row.verification_status = "needs_reverification"
                row.verified_at = None
                row.verified_by_user_id = None
                reverification_triggered = True

        now = utc_now()
        row.updated_at = now
        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.updated",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "changed_fields": ",".join(changed_fields) if changed_fields else "none",
                "reverification_triggered": reverification_triggered,
                "verification_status": row.verification_status,
            },
        )
        obs_map = self._latest_observations_map([row.id])
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            obs_map.get(row.id),
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=False,
            now=now,
        )

    def update_capabilities(
        self,
        shelter_id: str,
        payload: ShelterCapabilitiesUpdateRequest,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterResponse:
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        if row.verification_status == "rejected":
            raise ShelterWorkflowError("Cannot update capabilities on a rejected location record.")

        merged = normalize_capabilities(
            dict(row.essential_capabilities or {}),
            location_kind=row.location_kind,  # type: ignore[arg-type]
        )
        for key, value in payload.essential_capabilities.items():
            merged[key] = value
        row.essential_capabilities = merged
        now = utc_now()
        row.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.capabilities_updated",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "updated_keys": ",".join(sorted(payload.essential_capabilities.keys())),
            },
        )
        obs_map = self._latest_observations_map([row.id])
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            obs_map.get(row.id),
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=False,
            now=now,
        )

    def update_operational_status(
        self,
        shelter_id: str,
        payload: ShelterOperationalStatusRequest,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterResponse:
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        if row.verification_status == "rejected":
            raise ShelterWorkflowError("Cannot update operational status on a rejected location record.")
        now = utc_now()
        prev_ops = row.operational_status
        row.operational_status = payload.operational_status
        row.last_status_updated_at = now
        row.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.status_updated",
            entity_id=row.id,
            reason=payload.reason,
            details={"from": prev_ops, "to": row.operational_status},
        )
        obs_map = self._latest_observations_map([row.id])
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            obs_map.get(row.id),
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=False,
            now=now,
        )

    def verify_shelter(
        self,
        shelter_id: str,
        payload: ShelterVerificationRequest,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterResponse:
        row = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        now = utc_now()
        prev_status = row.verification_status
        row.verification_status = payload.verification_status
        row.verification_notes = payload.verification_notes
        row.verified_by_user_id = actor.id
        if payload.verification_status == "verified":
            row.verified_at = now
        else:
            row.verified_at = None
            row.physical_safety_assessed = False

        if payload.physical_safety_assessed is not None and payload.verification_status == "verified":
            row.physical_safety_assessed = payload.physical_safety_assessed
        if payload.physical_safety_note is not None:
            row.physical_safety_note = payload.physical_safety_note
        row.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.verification_updated",
            entity_id=row.id,
            reason=payload.reason,
            details={
                "from": prev_status,
                "to": row.verification_status,
                "physical_safety_assessed": row.physical_safety_assessed,
            },
        )
        obs_map = self._latest_observations_map([row.id])
        flood_map = self._persisted_flood_map([row])
        return self._to_response(
            row,
            obs_map.get(row.id),
            flood_map.get(area_key_for(row.latitude, row.longitude)),
            public_redacted=False,
            now=now,
        )

    def record_capacity_observation(
        self,
        shelter_id: str,
        payload: ShelterCapacityCreate,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterCapacityResponse:
        shelter = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        if shelter.verification_status == "rejected":
            raise ShelterWorkflowError("Cannot record capacity observations for a rejected location record.")
        now = utc_now()
        observed_at = _ensure_utc(payload.observed_at) or now
        expires_at = _ensure_utc(payload.expires_at)

        obs = ShelterCapacityObservationModel(
            shelter_id=shelter.id,
            organization_id=actor.organization_id,
            total_capacity=payload.total_capacity,
            current_occupancy=payload.current_occupancy,
            available_capacity=payload.available_capacity,
            operational_status_snapshot=payload.operational_status_snapshot,
            capacity_verification_status="unverified",
            provenance_source=payload.provenance_source,
            source_name=payload.source_name,
            notes=payload.notes,
            observed_at=observed_at,
            expires_at=expires_at,
            reported_by_user_id=actor.id,
            is_demo=bool(shelter.is_demo),
            created_at=now,
        )
        self._session.add(obs)
        self._session.flush()
        shelter.latest_capacity_observation_id = obs.id
        shelter.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.capacity_recorded",
            entity_id=shelter.id,
            reason=payload.reason,
            details={
                "observation_id": obs.id,
                "capacity_verification_status": obs.capacity_verification_status,
                "total_capacity": "unknown" if obs.total_capacity is None else obs.total_capacity,
                "current_occupancy": "unknown" if obs.current_occupancy is None else obs.current_occupancy,
                "available_capacity": "unknown" if obs.available_capacity is None else obs.available_capacity,
            },
        )
        return self._observation_to_response(shelter, obs, public_redacted=False, now=now)

    def verify_capacity_observation(
        self,
        shelter_id: str,
        observation_id: str,
        payload: ShelterCapacityVerificationRequest,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> ShelterCapacityResponse:
        shelter = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        obs = self._session.get(ShelterCapacityObservationModel, observation_id)
        if obs is None or obs.shelter_id != shelter.id or obs.organization_id != actor.organization_id:
            raise ShelterCapacityNotFoundError(observation_id)

        now = utc_now()
        prev_status = obs.capacity_verification_status
        obs.capacity_verification_status = payload.capacity_verification_status
        obs.verification_notes = payload.verification_notes
        obs.verified_by_user_id = actor.id
        obs.verified_at = now if payload.capacity_verification_status == "verified" else obs.verified_at
        shelter.updated_at = now

        self._audit(
            organization_id=actor.organization_id,
            actor_user_id=actor.id,
            action="shelter.capacity_verified",
            entity_id=shelter.id,
            reason=payload.reason,
            details={
                "observation_id": obs.id,
                "from": prev_status,
                "to": obs.capacity_verification_status,
            },
        )
        return self._observation_to_response(shelter, obs, public_redacted=False, now=now)

    def capacity_history(
        self,
        shelter_id: str,
        actor: UserModel | None,
        *,
        required_kind: LocationKind | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[ShelterCapacityResponse], int]:
        shelter = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        privileged = is_org_privileged(actor)
        stmt = select(ShelterCapacityObservationModel).where(
            ShelterCapacityObservationModel.shelter_id == shelter.id
        )
        if not privileged:
            stmt = stmt.where(
                ShelterCapacityObservationModel.capacity_verification_status == "verified"
            )
        rows = self._session.scalars(
            stmt.order_by(
                ShelterCapacityObservationModel.observed_at.desc(),
                ShelterCapacityObservationModel.created_at.desc(),
                ShelterCapacityObservationModel.id.desc(),
            )
        ).all()
        total = len(rows)
        page = rows[offset : offset + limit]
        now = utc_now()
        return [
            self._observation_to_response(shelter, obs, public_redacted=not privileged, now=now)
            for obs in page
        ], total

    def audit_events(
        self,
        shelter_id: str,
        actor: UserModel,
        *,
        required_kind: LocationKind | None = None,
    ) -> list[AuditEventResponse]:
        shelter = self._load_shelter_or_404(shelter_id, actor, required_kind=required_kind)
        rows = self._session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.organization_id == actor.organization_id,
                AuditEventModel.entity_type == "shelter_safe_zone",
                AuditEventModel.entity_id == shelter.id,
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
