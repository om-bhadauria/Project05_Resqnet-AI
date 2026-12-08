from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.models import (
    AuditEventModel,
    DisasterEventModel,
    FloodRiskAssessmentModel,
    IncidentModel,
    MedicalFacilityModel,
    RescueTaskModel,
    RescueTeamModel,
    RoadClosureModel,
    RouteAssessmentModel,
    SatelliteFloodExtentModel,
    ShelterSafeZoneModel,
    UserModel,
)
from app.core.spatial import build_bounding_box_filter
from app.core.timeutil import ensure_utc
from app.hospitals.exceptions import HospitalNotFoundError
from app.shelters.exceptions import ShelterNotFoundError
from app.incidents.repository import IncidentNotFoundError
from app.rescue_coordination.repository import RescueTaskNotFoundError, RescueTeamNotFoundError
from app.routing.methodology import (
    CLOSURE_STALE_HOURS,
    EVENT_STALE_HOURS,
    FLOOD_ASSESSMENT_STALE_HOURS,
    INCIDENT_STALE_HOURS,
    ROUTE_RISK_METHOD_VERSION,
    SATELLITE_STALE_HOURS,
    HazardFeature,
    assess_route_option,
    build_avoidance_geojson_polygon,
    classify_freshness,
    compare_assessed_routes,
)
from app.routing.providers import RoutingProvider, build_routing_provider
from app.routing.schemas import (
    DestinationType,
    HazardSourceFreshnessRecord,
    RoadClosureCreateRequest,
    RoadClosureResponse,
    RoadClosureVerificationRequest,
    RouteAssessmentSummaryItem,
    RouteCalculateRequest,
    RouteCalculationData,
    RouteWaypoint,
    RoutingProviderStatus,
)


class RoadClosureNotFoundError(LookupError):
    pass


class RouteAssessmentNotFoundError(LookupError):
    pass


class InvalidRoutingRequestError(ValueError):
    pass


class RoutingAuthorizationError(PermissionError):
    pass


class SafeRoutingService:
    def __init__(
        self,
        *,
        session: Session,
        settings: Settings,
        provider: RoutingProvider | None = None,
        now: datetime | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._provider = provider or build_routing_provider(settings)
        self._now = ensure_utc(now) if now is not None else datetime.now(timezone.utc)

    def provider_status(self) -> RoutingProviderStatus:
        return self._provider.status_summary()

    def _closure_to_response(self, row: RoadClosureModel) -> RoadClosureResponse:
        freshness = classify_freshness(
            row.observed_at,
            now=self._now,
            stale_after_hours=CLOSURE_STALE_HOURS,
        )
        return RoadClosureResponse(
            id=row.id,
            title=row.title,
            description=row.description,
            closure_type=row.closure_type,  # type: ignore[arg-type]
            verification_status=row.verification_status,  # type: ignore[arg-type]
            severity=row.severity,  # type: ignore[arg-type]
            latitude=row.latitude,
            longitude=row.longitude,
            radius_meters=row.radius_meters,
            geometry=row.geometry,
            source=row.source,
            observed_at=ensure_utc(row.observed_at),
            expires_at=ensure_utc(row.expires_at) if row.expires_at else None,
            freshness=freshness,
            is_demo=bool(row.is_demo),
            created_at=ensure_utc(row.created_at),
            updated_at=ensure_utc(row.updated_at),
        )

    def list_closures(
        self,
        *,
        organization_id: str | None,
        public_only: bool = False,
        verification_status: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[RoadClosureResponse], int]:
        stmt = select(RoadClosureModel)
        if public_only:
            stmt = stmt.where(
                RoadClosureModel.verification_status.in_(("verified", "corroborated"))
            )
        elif organization_id is not None:
            stmt = stmt.where(RoadClosureModel.organization_id == organization_id)

        if verification_status:
            stmt = stmt.where(RoadClosureModel.verification_status == verification_status)

        all_rows = self._session.scalars(
            stmt.order_by(RoadClosureModel.observed_at.desc(), RoadClosureModel.created_at.desc())
        ).all()
        active_rows = [
            row
            for row in all_rows
            if row.verification_status != "resolved"
            and (row.expires_at is None or ensure_utc(row.expires_at) > self._now)
        ]
        sliced = active_rows[offset : offset + limit]
        return [self._closure_to_response(row) for row in sliced], len(active_rows)

    def create_closure(
        self,
        payload: RoadClosureCreateRequest,
        actor: UserModel,
    ) -> RoadClosureResponse:
        initial_status = "verified" if actor.role == "verifier" else "unverified"
        expires_at = (
            self._now + timedelta(hours=payload.expires_hours)
            if payload.expires_hours is not None
            else None
        )
        row = RoadClosureModel(
            organization_id=actor.organization_id,
            title=payload.title,
            description=payload.description,
            closure_type=payload.closure_type,
            verification_status=initial_status,
            severity=payload.severity,
            latitude=payload.latitude,
            longitude=payload.longitude,
            radius_meters=payload.radius_meters,
            geometry=payload.geometry,
            source=payload.source,
            observed_at=self._now,
            expires_at=expires_at,
            created_by_user_id=actor.id,
            verified_by_user_id=actor.id if initial_status == "verified" else None,
            is_demo=payload.is_demo,
            created_at=self._now,
            updated_at=self._now,
        )
        self._session.add(row)
        self._session.flush()
        self._session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action="road_closure.created",
                entity_type="road_closure",
                entity_id=row.id,
                reason=payload.reason,
                details={
                    "verification_status": initial_status,
                    "closure_type": payload.closure_type,
                },
            )
        )
        return self._closure_to_response(row)

    def verify_closure(
        self,
        closure_id: str,
        payload: RoadClosureVerificationRequest,
        actor: UserModel,
    ) -> RoadClosureResponse:
        row = self._session.get(RoadClosureModel, closure_id)
        if row is None or row.organization_id != actor.organization_id:
            raise RoadClosureNotFoundError(closure_id)
        previous = row.verification_status
        row.verification_status = payload.verification_status
        row.verified_by_user_id = actor.id
        row.updated_at = self._now
        self._session.add(
            AuditEventModel(
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action="road_closure.verification_changed",
                entity_type="road_closure",
                entity_id=row.id,
                reason=payload.reason,
                details={"from": previous, "to": payload.verification_status},
            )
        )
        return self._closure_to_response(row)

    def _resolve_endpoints(
        self,
        payload: RouteCalculateRequest,
        actor: UserModel | None,
    ) -> tuple[
        RouteWaypoint,
        RouteWaypoint,
        DestinationType,
        str | None,
        bool,
    ]:
        origin = payload.origin
        destination = payload.destination
        dest_type: DestinationType = payload.destination_type
        resolved_task_id: str | None = payload.rescue_task_id
        is_demo = False

        if (
            payload.rescue_task_id is not None
            or payload.origin_team_id is not None
            or payload.destination_team_id is not None
        ):
            if actor is None or actor.role not in {
                "rescue_operator",
                "coordinator",
                "administrator",
            }:
                raise RoutingAuthorizationError(
                    "Operational rescue tasks and team base coordinates require an authorized coordination role."
                )

        if payload.origin_team_id is not None and actor is not None:
            team = self._session.get(RescueTeamModel, payload.origin_team_id)
            if team is None or team.organization_id != actor.organization_id:
                raise RescueTeamNotFoundError(payload.origin_team_id)
            if team.latitude is None or team.longitude is None:
                raise InvalidRoutingRequestError(
                    f"Origin team '{team.name}' has no recorded base coordinates."
                )
            origin = RouteWaypoint(
                latitude=team.latitude,
                longitude=team.longitude,
                label=f"Team base: {team.name}",
            )
            is_demo = is_demo or bool(team.is_demo)

        if payload.destination_team_id is not None and actor is not None:
            dest_team = self._session.get(RescueTeamModel, payload.destination_team_id)
            if dest_team is None or dest_team.organization_id != actor.organization_id:
                raise RescueTeamNotFoundError(payload.destination_team_id)
            if dest_team.latitude is None or dest_team.longitude is None:
                raise InvalidRoutingRequestError(
                    f"Destination team '{dest_team.name}' has no recorded base coordinates."
                )
            destination = RouteWaypoint(
                latitude=dest_team.latitude,
                longitude=dest_team.longitude,
                label=f"Team base: {dest_team.name}",
            )
            dest_type = "rescue_team_base"
            is_demo = is_demo or bool(dest_team.is_demo)

        if payload.destination_facility_id is not None and destination is None:
            facility = self._session.get(MedicalFacilityModel, payload.destination_facility_id)
            org_privileged = actor is not None and actor.role in {
                "verifier",
                "rescue_operator",
                "coordinator",
                "administrator",
            }
            if org_privileged:
                if facility is None or facility.organization_id != actor.organization_id:  # type: ignore[union-attr]
                    raise HospitalNotFoundError(payload.destination_facility_id)
                if facility.verification_status == "rejected":
                    raise InvalidRoutingRequestError(
                        "Cannot calculate an operational route to a rejected facility record."
                    )
            else:
                if facility is None or facility.verification_status != "verified":
                    raise HospitalNotFoundError(payload.destination_facility_id)
            destination = RouteWaypoint(
                latitude=facility.latitude,
                longitude=facility.longitude,
                label=facility.name,
            )
            dest_type = "hospital"
            is_demo = is_demo or bool(facility.is_demo)

        if payload.destination_shelter_id is not None and destination is None:
            shelter = self._session.get(ShelterSafeZoneModel, payload.destination_shelter_id)
            org_privileged = actor is not None and actor.role in {
                "verifier",
                "rescue_operator",
                "coordinator",
                "administrator",
            }
            if org_privileged:
                if shelter is None or shelter.organization_id != actor.organization_id:  # type: ignore[union-attr]
                    raise ShelterNotFoundError(payload.destination_shelter_id)
                if shelter.verification_status == "rejected":
                    raise InvalidRoutingRequestError(
                        "Cannot calculate an operational route to a rejected shelter or safe-zone record."
                    )
            else:
                if shelter is None or shelter.verification_status != "verified":
                    raise ShelterNotFoundError(payload.destination_shelter_id)
            destination = RouteWaypoint(
                latitude=shelter.latitude,
                longitude=shelter.longitude,
                label=shelter.name,
            )
            dest_type = "safe_zone" if shelter.location_kind == "safe_zone" else "shelter"
            is_demo = is_demo or bool(shelter.is_demo)

        incident_id = payload.incident_id
        if payload.rescue_task_id is not None and actor is not None:
            task = self._session.get(RescueTaskModel, payload.rescue_task_id)
            if task is None or task.organization_id != actor.organization_id:
                raise RescueTaskNotFoundError(payload.rescue_task_id)
            incident_id = incident_id or task.incident_id
            is_demo = is_demo or bool(task.is_demo)
            if origin is None and task.assigned_team_id:
                assigned_team = self._session.get(RescueTeamModel, task.assigned_team_id)
                if (
                    assigned_team is not None
                    and assigned_team.latitude is not None
                    and assigned_team.longitude is not None
                ):
                    origin = RouteWaypoint(
                        latitude=assigned_team.latitude,
                        longitude=assigned_team.longitude,
                        label=f"Assigned unit base: {assigned_team.name}",
                    )

        if incident_id is not None and destination is None:
            inc = self._session.get(IncidentModel, incident_id)
            if actor is not None:
                if inc is None or inc.organization_id != actor.organization_id:
                    raise IncidentNotFoundError(incident_id)
            else:
                # Public callers can only resolve corroborated/verified non-sensitive incident coords
                if inc is None or inc.verification_status not in {"corroborated", "verified"}:
                    raise IncidentNotFoundError(incident_id)
            if inc.latitude is None or inc.longitude is None:
                raise InvalidRoutingRequestError("Referenced incident has no stored WGS84 coordinates.")
            destination = RouteWaypoint(
                latitude=inc.latitude,
                longitude=inc.longitude,
                label=inc.location_label,
            )
            dest_type = "incident"
            is_demo = is_demo or bool(inc.is_demo)

        if origin is None or destination is None:
            raise InvalidRoutingRequestError("Both valid origin and destination coordinates are required.")

        return origin, destination, dest_type, resolved_task_id, is_demo

    def _validate_waypoints(self, points: list[RouteWaypoint]) -> None:
        if len(points) > self._settings.routing_max_waypoints:
            raise InvalidRoutingRequestError(
                f"At most {self._settings.routing_max_waypoints} waypoints are supported per request."
            )
        for i in range(len(points) - 1):
            a, b = points[i], points[i + 1]
            if (
                abs(a.latitude - b.latitude) < 1e-5
                and abs(a.longitude - b.longitude) < 1e-5
            ):
                raise InvalidRoutingRequestError(
                    "Origin, destination, and consecutive waypoints must be distinct geographic points."
                )

    def _load_corridor_hazards(
        self,
        points: list[RouteWaypoint],
        actor: UserModel | None,
    ) -> tuple[list[HazardFeature], list[RoadClosureResponse], list[HazardSourceFreshnessRecord]]:
        lats = [p.latitude for p in points]
        lons = [p.longitude for p in points]
        pad = 0.25  # ~27 km corridor buffer around endpoints
        min_lat = max(-90.0, min(lats) - pad)
        max_lat = min(90.0, max(lats) + pad)
        min_lon = max(-180.0, min(lons) - pad)
        max_lon = min(180.0, max(lons) + pad)

        features: list[HazardFeature] = []
        closure_responses: list[RoadClosureResponse] = []
        freshness_records: list[HazardSourceFreshnessRecord] = []

        # 1. Road closures
        closure_stmt = select(RoadClosureModel).where(
            build_bounding_box_filter(
                min_lon,
                min_lat,
                max_lon,
                max_lat,
                lat_col=RoadClosureModel.latitude,
                lon_col=RoadClosureModel.longitude,
            )
        )
        if actor is not None:
            closure_stmt = closure_stmt.where(
                RoadClosureModel.organization_id == actor.organization_id
            )
        else:
            closure_stmt = closure_stmt.where(
                RoadClosureModel.verification_status.in_(("verified", "corroborated"))
            )
        closures = [
            c
            for c in self._session.scalars(closure_stmt).all()
            if c.verification_status != "resolved"
            and (c.expires_at is None or ensure_utc(c.expires_at) > self._now)
        ]
        latest_closure_at: datetime | None = None
        for row in closures:
            closure_responses.append(self._closure_to_response(row))
            obs = ensure_utc(row.observed_at)
            if obs and (latest_closure_at is None or obs > latest_closure_at):
                latest_closure_at = obs
            f_status = classify_freshness(
                obs, now=self._now, stale_after_hours=CLOSURE_STALE_HOURS
            )
            verified = row.verification_status in {"verified", "corroborated"}
            features.append(
                HazardFeature(
                    hazard_id=row.id,
                    hazard_type="verified_closure" if verified else "reported_obstruction",
                    title=row.title,
                    source=row.source,
                    verification_status=row.verification_status,
                    observation_at=obs,
                    freshness=f_status,
                    severity_weight=1.0 if verified else 0.7,
                    latitude=row.latitude,
                    longitude=row.longitude,
                    radius_km=max(0.05, float(row.radius_meters) / 1000.0),
                    geometry=row.geometry,
                    is_predicted_only=False,
                    is_demo=bool(row.is_demo),
                )
            )
        freshness_records.append(
            HazardSourceFreshnessRecord(
                source_id="road_closures",
                source_name="RESQNET Road Closure Registry",
                record_count=len(closures),
                latest_observation_at=latest_closure_at,
                retrieved_at=self._now,
                freshness=classify_freshness(
                    latest_closure_at, now=self._now, stale_after_hours=CLOSURE_STALE_HOURS
                )
                if closures
                else "unavailable",
                verification_scope="verified closures separated from unverified obstructions",
                provenance_note="No third-party live DOT traffic/closure feed connected; relies on RESQNET verified reports.",
            )
        )

        # 2. Flood / obstruction Incidents
        inc_stmt = select(IncidentModel).where(
            build_bounding_box_filter(
                min_lon,
                min_lat,
                max_lon,
                max_lat,
                lat_col=IncidentModel.latitude,
                lon_col=IncidentModel.longitude,
            ),
            IncidentModel.observed_status != "resolved",
            IncidentModel.verification_status != "rejected",
        )
        if actor is not None:
            inc_stmt = inc_stmt.where(IncidentModel.organization_id == actor.organization_id)
        else:
            inc_stmt = inc_stmt.where(
                IncidentModel.verification_status.in_(("verified", "corroborated"))
            )
        incidents = self._session.scalars(inc_stmt).all()
        latest_inc_at: datetime | None = None
        for inc in incidents:
            raw_obs = inc.observed_at or inc.reported_at
            obs = ensure_utc(raw_obs) if raw_obs is not None else None
            if obs and (latest_inc_at is None or obs > latest_inc_at):
                latest_inc_at = obs
            f_status = classify_freshness(
                obs, now=self._now, stale_after_hours=INCIDENT_STALE_HOURS
            )
            verified = inc.verification_status in {"verified", "corroborated"}
            features.append(
                HazardFeature(
                    hazard_id=inc.id,
                    hazard_type="flood_incident" if verified else "reported_obstruction",
                    title=f"{inc.category.replace('_', ' ')}: {inc.location_label}",
                    source=inc.source,
                    verification_status=inc.verification_status,
                    observation_at=obs,
                    freshness=f_status,
                    severity_weight=0.9 if verified else 0.5,
                    latitude=inc.latitude,
                    longitude=inc.longitude,
                    radius_km=0.12,
                    geometry=None,
                    is_predicted_only=False,
                    is_demo=bool(inc.is_demo),
                )
            )
        freshness_records.append(
            HazardSourceFreshnessRecord(
                source_id="incidents",
                source_name="RESQNET Incident Reports",
                record_count=len(incidents),
                latest_observation_at=latest_inc_at,
                retrieved_at=self._now,
                freshness=classify_freshness(
                    latest_inc_at, now=self._now, stale_after_hours=INCIDENT_STALE_HOURS
                )
                if incidents
                else "unavailable",
                verification_scope="corroborated/verified prioritized over unverified",
                provenance_note="Unauthenticated callers only evaluate corroborated or verified incidents.",
            )
        )

        # 3. Flood Intelligence zones (predicted flood-risk & monitoring cells)
        flood_rows = self._session.scalars(
            select(FloodRiskAssessmentModel).where(
                build_bounding_box_filter(
                    min_lon,
                    min_lat,
                    max_lon,
                    max_lat,
                    lat_col=FloodRiskAssessmentModel.latitude,
                    lon_col=FloodRiskAssessmentModel.longitude,
                ),
                FloodRiskAssessmentModel.risk_level.in_(("moderate", "high", "critical")),
            )
        ).all()
        latest_flood_at: datetime | None = None
        for frow in flood_rows:
            raw_obs = frow.observation_at or frow.calculated_at
            obs = ensure_utc(raw_obs) if raw_obs is not None else None
            if obs and (latest_flood_at is None or obs > latest_flood_at):
                latest_flood_at = obs
            raw_freshness = (
                frow.freshness
                if frow.freshness in ("current", "stale", "unavailable")
                else None
            )
            f_status = classify_freshness(
                ensure_utc(frow.calculated_at) if frow.calculated_at is not None else None,
                now=self._now,
                stale_after_hours=FLOOD_ASSESSMENT_STALE_HOURS,
                explicit_freshness=raw_freshness,  # type: ignore[arg-type]
            )
            features.append(
                HazardFeature(
                    hazard_id=frow.id,
                    hazard_type="satellite_extent" if frow.is_extent_polygon else "flood_prediction",
                    title=f"{frow.area_name} ({frow.risk_level})",
                    source="flood_intelligence:" + frow.method_version,
                    verification_status="satellite_extent" if frow.is_extent_polygon else "predicted_risk",
                    observation_at=obs,
                    freshness=f_status,
                    severity_weight=float(frow.risk_score or 0.55),
                    latitude=frow.latitude,
                    longitude=frow.longitude,
                    radius_km=0.5,
                    geometry=frow.geometry,
                    is_predicted_only=True,
                    is_demo=bool(frow.is_demo),
                )
            )
        freshness_records.append(
            HazardSourceFreshnessRecord(
                source_id="flood_intelligence",
                source_name="Phase 2 Flood Intelligence Zones",
                record_count=len(flood_rows),
                latest_observation_at=latest_flood_at,
                retrieved_at=self._now,
                freshness=classify_freshness(
                    latest_flood_at, now=self._now, stale_after_hours=FLOOD_ASSESSMENT_STALE_HOURS
                )
                if flood_rows
                else "unavailable",
                verification_scope="heuristic flood-risk predictions (not confirmed closures)",
                provenance_note="Predicted flood-risk zones expose potential exposure, never physical road blockages.",
            )
        )

        # 4. Satellite Flood Extents
        sat_candidates = self._session.scalars(
            select(SatelliteFloodExtentModel)
            .order_by(SatelliteFloodExtentModel.created_at.desc())
            .limit(200)
        ).all()
        sat_rows = []
        for srow in sat_candidates:
            geom = srow.geometry if isinstance(srow.geometry, dict) else {}
            coords_container = geom.get("coordinates")
            # Quick envelope check so far-away satellite tiles do not count against corridor freshness
            lon_vals: list[float] = []
            lat_vals: list[float] = []
            stack = [coords_container] if coords_container is not None else []
            while stack:
                node = stack.pop()
                if (
                    isinstance(node, (list, tuple))
                    and len(node) >= 2
                    and isinstance(node[0], (int, float))
                    and isinstance(node[1], (int, float))
                ):
                    lon_vals.append(float(node[0]))
                    lat_vals.append(float(node[1]))
                elif isinstance(node, (list, tuple)):
                    stack.extend(node)
            if not lon_vals or not lat_vals:
                continue
            if (
                max(lon_vals) < min_lon
                or min(lon_vals) > max_lon
                or max(lat_vals) < min_lat
                or min(lat_vals) > max_lat
            ):
                continue
            sat_rows.append(srow)

        latest_sat_at: datetime | None = None
        for srow in sat_rows:
            obs = ensure_utc(srow.created_at) if srow.created_at is not None else None
            if obs and (latest_sat_at is None or obs > latest_sat_at):
                latest_sat_at = obs
            f_status = classify_freshness(
                obs, now=self._now, stale_after_hours=SATELLITE_STALE_HOURS
            )
            features.append(
                HazardFeature(
                    hazard_id=srow.id,
                    hazard_type="satellite_extent",
                    title=f"Satellite flood extent ({round(float(srow.area_km2), 2)} km²)",
                    source=f"satellite:{srow.method_version}",
                    verification_status=f"satellite:{srow.confidence}",
                    observation_at=obs,
                    freshness=f_status,
                    severity_weight=0.75,
                    latitude=None,
                    longitude=None,
                    radius_km=0.3,
                    geometry=srow.geometry,
                    is_predicted_only=True,
                    is_demo=bool(srow.is_demo),
                )
            )
        freshness_records.append(
            HazardSourceFreshnessRecord(
                source_id="satellite_extents",
                source_name="Satellite Water/Flood Extents",
                record_count=len(sat_rows),
                latest_observation_at=latest_sat_at,
                retrieved_at=self._now,
                freshness=classify_freshness(
                    latest_sat_at, now=self._now, stale_after_hours=SATELLITE_STALE_HOURS
                )
                if sat_rows
                else "unavailable",
                verification_scope="satellite SAR/optical observed water extent",
                provenance_note="Satellite pass timing and resolution cannot guarantee street-level dry lanes.",
            )
        )

        # 5. Official Disaster Events
        ev_rows = self._session.scalars(
            select(DisasterEventModel).where(
                build_bounding_box_filter(
                    min_lon,
                    min_lat,
                    max_lon,
                    max_lat,
                    lat_col=DisasterEventModel.latitude,
                    lon_col=DisasterEventModel.longitude,
                ),
                DisasterEventModel.duplicate_status != "confirmed_duplicate",
            )
        ).all()
        latest_ev_at: datetime | None = None
        for erow in ev_rows:
            raw_obs = erow.occurrence_at or erow.last_updated_at or erow.first_detected_at
            obs = ensure_utc(raw_obs) if raw_obs is not None else None
            if obs and (latest_ev_at is None or obs > latest_ev_at):
                latest_ev_at = obs
            f_status = classify_freshness(
                obs, now=self._now, stale_after_hours=EVENT_STALE_HOURS
            )
            features.append(
                HazardFeature(
                    hazard_id=erow.id,
                    hazard_type="disaster_event",
                    title=f"{erow.hazard_category.title()}: {erow.title}",
                    source="official_disaster_feed",
                    verification_status=erow.verification_status,
                    observation_at=obs,
                    freshness=f_status,
                    severity_weight=0.65,
                    latitude=erow.latitude,
                    longitude=erow.longitude,
                    radius_km=0.5,
                    geometry=erow.geometry,
                    is_predicted_only=False,
                    is_demo=False,
                )
            )
        freshness_records.append(
            HazardSourceFreshnessRecord(
                source_id="official_events",
                source_name="Official Disaster Events",
                record_count=len(ev_rows),
                latest_observation_at=latest_ev_at,
                retrieved_at=self._now,
                freshness=classify_freshness(
                    latest_ev_at, now=self._now, stale_after_hours=EVENT_STALE_HOURS
                )
                if ev_rows
                else "unavailable",
                verification_scope="provider-reported regional hazard events",
                provenance_note="Regional disaster feeds provide context and rarely isolate individual street closures.",
            )
        )

        return features, closure_responses, freshness_records

    def calculate_route(
        self,
        payload: RouteCalculateRequest,
        *,
        actor: UserModel | None = None,
    ) -> RouteCalculationData:
        origin, destination, dest_type, resolved_task_id, is_demo = self._resolve_endpoints(
            payload, actor
        )
        points = [origin, *payload.waypoints, destination]
        self._validate_waypoints(points)

        hazards, closure_responses, freshness_records = self._load_corridor_hazards(
            points, actor
        )

        verified_closures = [h for h in hazards if h.hazard_type == "verified_closure"]
        avoid_polygons = (
            build_avoidance_geojson_polygon(verified_closures)
            if payload.avoid_verified_closures and verified_closures
            else None
        )

        provider_result = self._provider.calculate_routes(
            points=points,
            travel_mode=payload.travel_mode,
            alternatives=payload.alternatives,
            avoid_polygons=avoid_polygons,
        )

        from app.routing.schemas import AssessedRouteOption

        assessed: list[AssessedRouteOption] = []
        for idx, route_opt in enumerate(provider_result.routes):
            assessed.append(
                assess_route_option(
                    route_index=idx,
                    route=route_opt,
                    hazards=hazards,
                    source_freshness=freshness_records,
                    avoidance_enforced=provider_result.avoidance_enforced,
                    avoidance_note=provider_result.avoidance_note,
                    include_predicted_flood_zones=payload.include_predicted_flood_zones,
                )
            )

        compared, recommended_idx = compare_assessed_routes(assessed, payload.preference)
        top_route = compared[recommended_idx] if recommended_idx is not None else compared[0]

        avoidance_notice: str | None = provider_result.avoidance_note
        if payload.avoid_verified_closures and not verified_closures:
            avoidance_notice = "No verified closures found in corridor buffer; no avoidance exclusions were required."
        elif payload.avoid_verified_closures and verified_closures and not provider_result.avoidance_enforced:
            avoidance_notice = (
                avoidance_notice
                or "Avoidance requested, but the active routing provider could not enforce custom polygons."
            )

        alternatives_note = (
            f"Evaluated {len(compared)} route alternatives independently."
            if len(compared) > 1
            else "Only 1 route option was returned by the routing provider; no alternative route was available."
        )

        limitations = [
            "Route risk reflects available RESQNET hazard evidence only; unmapped street flooding or debris may exist.",
            "No live traffic congestion, bridge weight clearance, or digital elevation terrain validation is connected.",
        ]

        data = RouteCalculationData(
            assessment_id=None,
            rescue_task_id=resolved_task_id,
            method_version=ROUTE_RISK_METHOD_VERSION,
            calculated_at=self._now,
            origin=origin,
            destination=destination,
            destination_type=dest_type,
            travel_mode=payload.travel_mode,
            waypoints=payload.waypoints,
            provider=provider_result.provider,
            provider_status=provider_result.provider_status,  # type: ignore[arg-type]
            provider_attribution=provider_result.attribution,
            avoidance_requested=payload.avoid_verified_closures,
            avoidance_enforced=provider_result.avoidance_enforced and (top_route.confirmed_impact_segments == 0),
            avoidance_notice=avoidance_notice,
            alternative_count=len(compared),
            alternatives_note=alternatives_note,
            recommended_route_index=recommended_idx,
            overall_classification=top_route.classification,
            routes=compared,
            closures_in_corridor=closure_responses,
            source_freshness=freshness_records,
            limitations=limitations,
            safety_disclaimer=(
                "Assessed route classification indicates observed or predicted hazard exposure relative to current data; "
                "it is NOT a guarantee of road safety or passability."
            ),
        )

        if payload.persist_assessment:
            row = RouteAssessmentModel(
                organization_id=actor.organization_id if actor is not None else None,
                rescue_task_id=resolved_task_id,
                created_by_user_id=actor.id if actor is not None else None,
                origin_lat=origin.latitude,
                origin_lon=origin.longitude,
                origin_label=origin.label,
                destination_lat=destination.latitude,
                destination_lon=destination.longitude,
                destination_label=destination.label,
                destination_type=dest_type,
                travel_mode=payload.travel_mode,
                provider=provider_result.provider,
                provider_status=provider_result.provider_status,
                selected_route_index=recommended_idx or 0,
                overall_classification=top_route.classification,
                avoidance_requested=payload.avoid_verified_closures,
                avoidance_enforced=data.avoidance_enforced,
                summary_json=data.model_dump(mode="json"),
                is_demo=is_demo,
                calculated_at=self._now,
            )
            self._session.add(row)
            self._session.flush()
            data = data.model_copy(update={"assessment_id": row.id})
            row.summary_json = data.model_dump(mode="json")
            if actor is not None:
                self._session.add(
                    AuditEventModel(
                        organization_id=actor.organization_id,
                        actor_user_id=actor.id,
                        action="route_assessment.calculated",
                        entity_type="route_assessment",
                        entity_id=row.id,
                        reason=f"Evaluated route via {provider_result.provider} ({top_route.classification}).",
                        details={
                            "classification": top_route.classification,
                            "provider": provider_result.provider,
                            "rescue_task_id": resolved_task_id or "",
                        },
                    )
                )

        return data

    def get_assessment(
        self,
        assessment_id: str,
        *,
        actor: UserModel,
    ) -> RouteAssessmentSummaryItem:
        row = self._session.get(RouteAssessmentModel, assessment_id)
        if row is None or row.organization_id != actor.organization_id:
            raise RouteAssessmentNotFoundError(assessment_id)
        return RouteAssessmentSummaryItem(
            id=row.id,
            rescue_task_id=row.rescue_task_id,
            origin_label=row.origin_label,
            destination_label=row.destination_label,
            destination_type=row.destination_type,  # type: ignore[arg-type]
            travel_mode=row.travel_mode,  # type: ignore[arg-type]
            provider=row.provider,
            overall_classification=row.overall_classification,  # type: ignore[arg-type]
            avoidance_requested=row.avoidance_requested,
            avoidance_enforced=row.avoidance_enforced,
            is_demo=bool(row.is_demo),
            calculated_at=ensure_utc(row.calculated_at),
            summary=RouteCalculationData.model_validate(row.summary_json),
        )

    def list_assessments(
        self,
        *,
        actor: UserModel,
        rescue_task_id: str | None = None,
        limit: int = 20,
    ) -> list[RouteAssessmentSummaryItem]:
        stmt = select(RouteAssessmentModel).where(
            RouteAssessmentModel.organization_id == actor.organization_id
        )
        if rescue_task_id:
            stmt = stmt.where(RouteAssessmentModel.rescue_task_id == rescue_task_id)
        rows = self._session.scalars(
            stmt.order_by(RouteAssessmentModel.calculated_at.desc()).limit(limit)
        ).all()
        return [
            RouteAssessmentSummaryItem(
                id=row.id,
                rescue_task_id=row.rescue_task_id,
                origin_label=row.origin_label,
                destination_label=row.destination_label,
                destination_type=row.destination_type,  # type: ignore[arg-type]
                travel_mode=row.travel_mode,  # type: ignore[arg-type]
                provider=row.provider,
                overall_classification=row.overall_classification,  # type: ignore[arg-type]
                avoidance_requested=row.avoidance_requested,
                avoidance_enforced=row.avoidance_enforced,
                is_demo=bool(row.is_demo),
                calculated_at=ensure_utc(row.calculated_at),
                summary=RouteCalculationData.model_validate(row.summary_json),
            )
            for row in rows
        ]
