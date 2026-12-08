from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.models import (
    SatelliteFloodExtentModel,
    UserModel,
)
from app.core.timeutil import ensure_utc
from app.events.repository import list_events
from app.flood.methodology import (
    FLOOD_HEURISTIC_DISCLAIMER,
    FLOOD_METHOD_VERSION,
    FLOOD_RELATED_HAZARDS,
    FLOOD_SAFETY_DISCLAIMER,
    ThresholdConfig,
    area_key_for,
    assess_flood_risk,
    monitoring_cell_geometry,
)
from app.flood.repository import (
    FloodRepository,
    InvalidFloodQueryError,
    _matches_bbox,
    parse_flood_bbox,
)
from app.flood.schemas import (
    FloodAlertEvaluateRequest,
    FloodAlertEvaluation,
    FloodOverviewSummary,
    FloodRiskAssessment,
    FloodRiskLevel,
    FloodSourceStatusItem,
    FloodZoneItem,
)
from app.incidents.repository import SqlAlchemyIncidentRepository
from app.incidents.schemas import PublicIncidentResponse, VerificationStatus
from app.notifications.repository import SqlAlchemyAlertRepository
from app.notifications.schemas import (
    AlertChannel,
    AlertCreate,
    AlertSeverity,
    AlertTargetAreaType,
)
from app.risk_engine.service import _find_satellite_evidence_for_point
from app.sources.repository import list_sources
from app.weather.service import WeatherService


class FloodIntelligenceService:
    """Orchestrates weather, observed flood events/incidents, satellite extents, and assessments."""

    def __init__(
        self,
        *,
        session: Session,
        weather_service: WeatherService,
        settings: Settings,
        satellite_processing_available: bool = False,
        now: datetime | None = None,
    ) -> None:
        self._session = session
        self._weather = weather_service
        self._settings = settings
        self._satellite_processing_available = satellite_processing_available
        self._now = ensure_utc(now or datetime.now(timezone.utc))
        self._repo = FloodRepository(session)

    @property
    def thresholds(self) -> ThresholdConfig:
        return ThresholdConfig(
            high_threshold=self._settings.flood_alert_high_threshold,
            critical_threshold=self._settings.flood_alert_critical_threshold,
            min_confidence=self._settings.flood_alert_min_confidence,
        )

    def _public_flood_incidents(self) -> list[PublicIncidentResponse]:
        incidents = SqlAlchemyIncidentRepository(self._session).list_public()
        return [
            item
            for item in incidents
            if item.category in {"flood", "urban_waterlogging"}
        ]

    def _recent_flood_and_storm_events(self, bbox: str | None = None):
        flood_events, _ = list_events(
            self._session,
            hazard="flood",
            bbox=bbox,
            limit=200,
            offset=0,
            now=self._now,
        )
        cyclone_events, _ = list_events(
            self._session,
            hazard="cyclone",
            bbox=bbox,
            limit=100,
            offset=0,
            now=self._now,
        )
        storm_events, _ = list_events(
            self._session,
            hazard="severe_storm",
            bbox=bbox,
            limit=100,
            offset=0,
            now=self._now,
        )
        combined = {str(e.id): e for e in (*flood_events, *cyclone_events, *storm_events)}
        return list(combined.values())

    def _satellite_extent_rows(self) -> list[SatelliteFloodExtentModel]:
        try:
            return list(
                self._session.scalars(
                    select(SatelliteFloodExtentModel)
                    .order_by(SatelliteFloodExtentModel.created_at.desc())
                    .limit(100)
                ).all()
            )
        except (OperationalError, ProgrammingError):
            return []

    def source_statuses(self) -> list[FloodSourceStatusItem]:
        items: list[FloodSourceStatusItem] = []

        # 1. Weather model context provider
        weather_provider = self._settings.weather_provider
        if weather_provider == "disabled":
            items.append(
                FloodSourceStatusItem(
                    source_id="weather_open_meteo",
                    name="Open-Meteo Rainfall & Forecast Model",
                    role="Gridded 24h precipitation, hourly intensity, and short-term forecast context",
                    status="disabled",
                    freshness="unavailable",
                    detail="Disabled by server configuration (RESQNET_WEATHER_PROVIDER=disabled).",
                )
            )
        else:
            items.append(
                FloodSourceStatusItem(
                    source_id="weather_open_meteo",
                    name="Open-Meteo Rainfall & Forecast Model",
                    role="Gridded 24h precipitation, hourly intensity, and short-term forecast context",
                    status="available",
                    freshness="current",
                    detail=(
                        "Keyless Open-Meteo endpoint active (fetched on demand per area; "
                        "grid-model context, not physical rain-gauge telemetry)."
                    ),
                )
            )

        # 2. Optional keyed weather/gauge API
        keyed_configured = bool(self._settings.weather_api_key.strip())
        items.append(
            FloodSourceStatusItem(
                source_id="weather_keyed_gauges",
                name="External Rain-Gauge / Hydrological Stream API",
                role="In-situ rain and river-level observations",
                status="not_implemented" if keyed_configured else "unconfigured",
                freshness="unavailable",
                detail=(
                    "WEATHER_API_KEY is set, but no physical gauge adapter is implemented yet."
                    if keyed_configured
                    else "WEATHER_API_KEY is unconfigured; physical river and rain-gauge telemetry is absent."
                ),
            )
        )

        # 3. Official ingested flood event feeds (GDACS, NASA EONET, USGS)
        sources, _ = list_sources(self._session, limit=50, now=self._now)
        for src in sources:
            items.append(
                FloodSourceStatusItem(
                    source_id=src.id,
                    name=src.name,
                    role="Official disaster event ingestion",
                    status=(
                        "unavailable"
                        if src.status == "unavailable"
                        else (
                            "disabled"
                            if src.status == "disabled"
                            else (
                                "degraded"
                                if src.status == "degraded"
                                else ("available" if src.status == "healthy" else "unavailable")
                            )
                        )
                    ),
                    freshness=(
                        "current"
                        if src.freshness.value == "current"
                        else ("stale" if src.freshness.value == "stale" else "unavailable")
                    ),
                    last_updated_at=src.last_successful_ingestion_at,
                    record_count=src.last_accepted_records,
                    detail=(
                        f"Status {src.status}; last accepted {src.last_accepted_records or 0} record(s)."
                        if src.last_error_category is None
                        else f"Last error: {src.last_error_category.value}"
                    ),
                )
            )

        # 4. Satellite flood extent processing
        extents = self._satellite_extent_rows()
        sat_provider = self._settings.satellite_provider
        items.append(
            FloodSourceStatusItem(
                source_id="satellite_flood_extent",
                name="Satellite Flood Extent Layer",
                role="Sentinel-1/2 surface-water and inundation boundaries",
                status="available" if extents else ("degraded" if sat_provider != "disabled" else "unavailable"),
                freshness="current" if extents else "unavailable",
                last_updated_at=ensure_utc(extents[0].created_at) if extents else None,
                record_count=len(extents),
                detail=(
                    f"{len(extents)} stored satellite water extent(s) available."
                    if extents
                    else (
                        "HTTP API satellite raster processing is disabled; catalog discovery requires "
                        f"configured credentials (provider={sat_provider}). No live flood extent polygons exist."
                    )
                ),
            )
        )

        # 5. Static terrain / DEM / river network notice
        items.append(
            FloodSourceStatusItem(
                source_id="terrain_dem_hydrology",
                name="Terrain DEM, Slope & River Network",
                role="Elevation, drainage capacity, and river proximity",
                status="unconfigured",
                freshness="unavailable",
                detail="No DEM, slope, or river basin dataset is loaded in this deployment; listed in missing_inputs.",
            )
        )

        return items

    def assess_area(
        self,
        *,
        latitude: float,
        longitude: float,
        area_name: str | None = None,
    ) -> FloodRiskAssessment:
        events = self._recent_flood_and_storm_events()
        incidents = self._public_flood_incidents()
        weather = self._weather.get_context(latitude, longitude)
        satellite = _find_satellite_evidence_for_point(
            self._session, latitude, longitude, self._now
        )
        return assess_flood_risk(
            latitude=latitude,
            longitude=longitude,
            area_name=area_name,
            weather=weather,
            events=events,
            incidents=incidents,
            now=self._now,
            satellite=satellite,
            keyed_weather_configured=bool(self._settings.weather_api_key.strip()),
            thresholds=self.thresholds,
        )

    def create_and_persist_assessment(
        self,
        *,
        latitude: float,
        longitude: float,
        area_name: str | None,
        actor: UserModel,
    ) -> FloodRiskAssessment:
        assessment = self.assess_area(
            latitude=latitude,
            longitude=longitude,
            area_name=area_name,
        )
        return self._repo.persist_assessment(assessment, actor)

    def list_zones(
        self,
        *,
        bbox: str | None = None,
        risk_level: FloodRiskLevel | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[FloodZoneItem], int]:
        bounds = parse_flood_bbox(bbox) if bbox is not None else None
        zones: list[FloodZoneItem] = []

        # 1. Real persisted satellite water extents (never fabricated)
        for ext in self._satellite_extent_rows():
            geom = ext.geometry
            if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
                continue
            coords = geom.get("coordinates", [])
            pts = coords[0] if geom.get("type") == "Polygon" and coords else (
                [p for poly in coords for ring in poly for p in ring]
                if geom.get("type") == "MultiPolygon"
                else []
            )
            valid_pts = [p for p in pts if isinstance(p, list) and len(p) >= 2]
            if not valid_pts:
                continue
            lon = sum(float(p[0]) for p in valid_pts) / len(valid_pts)
            lat = sum(float(p[1]) for p in valid_pts) / len(valid_pts)
            if bounds is not None and not _matches_bbox(lat, lon, bounds):
                continue
            cat = (ext.quality or {}).get("evidence_category", "surface_water_observation")
            mapped_level: FloodRiskLevel = (
                "high" if cat == "potential_flood_change" else ("low" if cat == "persistent_surface_water" else "moderate")
            )
            if risk_level is not None and mapped_level != risk_level:
                continue
            zones.append(
                FloodZoneItem(
                    id=f"sat-{ext.id}",
                    area_key=area_key_for(lat, lon),
                    area_name=f"Satellite extent ({ext.method_version})",
                    latitude=round(lat, 5),
                    longitude=round(lon, 5),
                    geometry=geom,
                    geometry_kind="satellite_extent",
                    is_extent_polygon=True,
                    risk_level=mapped_level,
                    risk_score=0.72 if mapped_level == "high" else (0.20 if mapped_level == "low" else 0.45),
                    confidence_score=0.70 if ext.confidence == "high" else (0.50 if ext.confidence == "medium" else 0.30),
                    confidence_level=ext.confidence if ext.confidence in ("low", "medium", "high") else "medium",  # type: ignore[arg-type]
                    freshness="current",
                    method_version=ext.method_version,
                    observation_at=ensure_utc(ext.created_at),
                    calculated_at=ensure_utc(ext.created_at),
                    source_identifiers=[f"satellite:{ext.method_version}"],
                    missing_inputs=[],
                    explanation=f"Processed satellite extent ({cat}, {ext.area_km2:.2f} km2). Not confirmed flood without ground corroboration.",
                    is_demo=bool(ext.is_demo),
                    persisted=True,
                )
            )

        # 2. Persisted flood_risk_assessments (latest per area_key)
        persisted, _, _ = self._repo.list_assessments(
            bbox=bbox,
            risk_level=risk_level,
            limit=200,
            offset=0,
        )
        seen_keys: set[str] = {z.area_key for z in zones}
        for item in persisted:
            if item.area_key in seen_keys:
                continue
            seen_keys.add(item.area_key)
            zones.append(
                FloodZoneItem(
                    id=item.id,
                    area_key=item.area_key,
                    area_name=item.area_name,
                    latitude=item.latitude,
                    longitude=item.longitude,
                    geometry=item.geometry,
                    geometry_kind=item.geometry_kind,
                    is_extent_polygon=item.is_extent_polygon,
                    risk_level=item.risk_level,
                    risk_score=item.risk_score,
                    confidence_score=item.confidence_score,
                    confidence_level=item.confidence_level,
                    freshness=item.freshness,
                    method_version=item.method_version,
                    observation_at=item.observation_at,
                    calculated_at=item.calculated_at,
                    source_identifiers=item.source_identifiers,
                    missing_inputs=item.missing_inputs,
                    explanation=item.explanation,
                    is_demo=item.is_demo,
                    persisted=True,
                )
            )

        # 3. Real flood event monitoring cells (lightweight DB-only derivation without blasting Open-Meteo per zone)
        events = self._recent_flood_and_storm_events(bbox=bbox)
        for event in events:
            if event.verification_status.value == "rejected":
                continue
            if event.duplicate.status.value in {"confirmed", "suspected"}:
                continue
            if event.hazard not in {"flood", "urban_flood"}:
                continue
            if event.location.latitude is None or event.location.longitude is None:
                continue
            lat, lon = round(event.location.latitude, 5), round(event.location.longitude, 5)
            key = area_key_for(lat, lon)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            # Without weather context queried yet for this specific cell, classify conservatively as moderate/insufficient
            obs_ts = ensure_utc(event.occurrence_at or event.last_updated_at or event.first_detected_at)
            is_cur = event.freshness.value == "current"
            item_level: FloodRiskLevel = "moderate" if is_cur else "insufficient_data"
            item_score = 0.35 if is_cur else None
            if risk_level is not None and item_level != risk_level:
                continue
            zones.append(
                FloodZoneItem(
                    id=f"evt-{event.id}",
                    area_key=key,
                    area_name=event.location.label or event.title[:120],
                    latitude=lat,
                    longitude=lon,
                    geometry=monitoring_cell_geometry(lat, lon),
                    geometry_kind="monitoring_cell",
                    is_extent_polygon=False,
                    risk_level=item_level,
                    risk_score=item_score,
                    confidence_score=0.30 if is_cur else 0.15,
                    confidence_level="low" if is_cur else "insufficient",
                    freshness="current" if is_cur else ("stale" if event.freshness.value == "stale" else "unavailable"),
                    method_version=FLOOD_METHOD_VERSION,
                    observation_at=obs_ts,
                    calculated_at=self._now,
                    source_identifiers=[s.provider_id for s in event.sources],
                    missing_inputs=["point_weather_not_yet_evaluated", "terrain_elevation_dem"],
                    explanation=(
                        f"Official {event.hazard} event observed nearby ({event.title}). "
                        "Select area to query live Open-Meteo rainfall context; reference cell is not an inundation boundary."
                    ),
                    is_demo=False,
                    persisted=False,
                )
            )

        total = len(zones)
        return zones[offset : offset + limit], total

    def overview(self, *, bbox: str | None = None) -> FloodOverviewSummary:
        events = self._recent_flood_and_storm_events(bbox=bbox)
        flood_only = [e for e in events if e.hazard in {"flood", "urban_flood"}]
        related_storms = [e for e in events if e.hazard in FLOOD_RELATED_HAZARDS and e.hazard not in {"flood", "urban_flood"}]

        incidents = self._public_flood_incidents()
        if bbox is not None:
            bounds = parse_flood_bbox(bbox)
            assert bounds is not None
            incidents = [
                inc
                for inc in incidents
                if inc.location.latitude is not None
                and inc.location.longitude is not None
                and _matches_bbox(inc.location.latitude, inc.location.longitude, bounds)
            ]
        verified_cnt = sum(
            1
            for inc in incidents
            if inc.verification_status in {VerificationStatus.verified, VerificationStatus.corroborated}
        )
        unverified_cnt = sum(
            1 for inc in incidents if inc.verification_status is VerificationStatus.unverified
        )

        persisted, total_persisted, persistence_available = self._repo.list_assessments(
            bbox=bbox, limit=100, offset=0
        )
        critical_cnt = sum(1 for item in persisted if item.risk_level == "critical")
        high_cnt = sum(1 for item in persisted if item.risk_level == "high")
        insuff_cnt = sum(1 for item in persisted if item.risk_level == "insufficient_data")

        extents = self._satellite_extent_rows()
        zones, _ = self.list_zones(bbox=bbox, limit=50, offset=0)
        elevated_zones = [
            z for z in zones if z.risk_level in {"critical", "high", "moderate"}
        ][:12]

        sources = self.source_statuses()
        limitations = [
            FLOOD_HEURISTIC_DISCLAIMER,
            FLOOD_SAFETY_DISCLAIMER,
            "Observed flood events and citizen reports are kept separate from heuristic risk scores and never trigger automatic alerts.",
        ]
        if not extents:
            limitations.append(
                "No validated satellite inundation polygon is stored; map cells represent monitoring reference areas, not mapped flood boundaries."
            )
        if not persistence_available:
            limitations.append(
                "flood_risk_assessments table is not yet migrated in this database; historical assessment persistence is inactive."
            )

        return FloodOverviewSummary(
            generated_at=self._now,
            method_version=FLOOD_METHOD_VERSION,
            official_flood_events_total=len(flood_only),
            official_related_storm_events_total=len(related_storms),
            public_flood_incidents_total=len(incidents),
            verified_flood_incidents_total=verified_cnt,
            unverified_flood_incidents_total=unverified_cnt,
            persisted_assessments_total=total_persisted,
            critical_areas_count=critical_cnt,
            high_risk_areas_count=high_cnt,
            insufficient_data_areas_count=insuff_cnt,
            satellite_extents_total=len(extents),
            satellite_extent_available=len(extents) > 0,
            persistence_available=persistence_available,
            observed_flood_events=flood_only[:50],
            observed_flood_incidents=incidents[:50],
            high_risk_assessments=elevated_zones,
            sources=sources,
            limitations=limitations,
        )

    def evaluate_alert_threshold(
        self,
        *,
        payload: FloodAlertEvaluateRequest,
        actor: UserModel,
    ) -> FloodAlertEvaluation:
        assessment = self.assess_area(
            latitude=payload.latitude,
            longitude=payload.longitude,
            area_name=payload.area_name,
        )
        deduped = self._repo.has_recent_alert_evaluation(
            organization_id=actor.organization_id,
            area_key=assessment.area_key,
            dedupe_minutes=self._settings.flood_alert_dedupe_minutes,
            now=self._now,
        )

        threshold_crossed = assessment.alert_threshold_status in {
            "high_threshold_crossed",
            "critical_threshold_crossed",
        }
        blocking_reasons: list[str] = []
        if not threshold_crossed:
            blocking_reasons.append(
                f"Assessment status is {assessment.alert_threshold_status}; alert threshold not met."
            )
        if deduped:
            blocking_reasons.append(
                f"Duplicate alert evaluation suppressed within {self._settings.flood_alert_dedupe_minutes}m window."
            )

        alert_id: str | None = None
        draft_created = False

        if payload.create_draft:
            if not threshold_crossed:
                blocking_reasons.append("Draft creation requires a high or critical threshold crossing.")
            elif deduped:
                blocking_reasons.append("Draft creation suppressed by deduplication window.")
            elif not payload.supporting_incident_id:
                blocking_reasons.append(
                    "Operational alert draft requires an eligible corroborated/verified supporting_incident_id; "
                    "heuristic flood prediction alone never creates or dispatches an emergency alert."
                )
            else:
                severity = (
                    AlertSeverity.critical
                    if assessment.alert_threshold_status == "critical_threshold_crossed"
                    else AlertSeverity.warning
                )
                try:
                    incident_uuid = UUID(payload.supporting_incident_id)
                except ValueError as exc:
                    raise InvalidFloodQueryError(
                        "supporting_incident_id must be a valid UUID."
                    ) from exc
                alert_repo = SqlAlchemyAlertRepository(self._session, actor.organization_id)
                draft = alert_repo.create_draft(
                    AlertCreate(
                        title=f"Flood Advisory: {assessment.area_name}"[:250],
                        message=(
                            f"Heuristic flood risk {assessment.risk_level} "
                            f"(score {assessment.risk_score}, confidence {assessment.confidence_level}). "
                            f"Reason: {payload.reason}"
                        ),
                        severity=severity,
                        target_area_type=AlertTargetAreaType.radius,
                        center_latitude=assessment.latitude,
                        center_longitude=assessment.longitude,
                        radius_km=5.0,
                        target_zone=assessment.area_name[:200],
                        channels=[AlertChannel.in_app],
                        supporting_incident_id=str(incident_uuid),
                        is_simulation=assessment.is_demo,
                        reason=payload.reason,
                    ),
                    actor,
                )
                alert_id = str(draft.id)
                draft_created = True

        self._repo.record_alert_evaluation_audit(
            actor=actor,
            area_key=assessment.area_key,
            threshold_status=assessment.alert_threshold_status,
            threshold_crossed=threshold_crossed,
            reason=payload.reason,
            alert_id=alert_id,
        )

        explanation = (
            f"Threshold check for {assessment.area_name}: {assessment.alert_threshold_status} "
            f"(score={assessment.risk_score}, confidence={assessment.confidence_score:.2f}, "
            f"thresholds={self.thresholds.high_threshold}/{self.thresholds.critical_threshold}, "
            f"min_conf={self.thresholds.min_confidence}). "
            "Human verification and two-stage approval remain mandatory; auto-dispatch is disabled."
        )

        return FloodAlertEvaluation(
            assessment_id=assessment.id,
            area_key=assessment.area_key,
            area_name=assessment.area_name,
            risk_level=assessment.risk_level,
            risk_score=assessment.risk_score,
            confidence_score=assessment.confidence_score,
            threshold_status=assessment.alert_threshold_status,
            high_threshold=self.thresholds.high_threshold,
            critical_threshold=self.thresholds.critical_threshold,
            min_confidence=self.thresholds.min_confidence,
            deduplicated=deduped,
            draft_created=draft_created,
            alert_id=alert_id,
            requires_human_verification=True,
            auto_dispatched=False,
            explanation=explanation,
            blocking_reasons=blocking_reasons,
            evaluated_at=self._now,
        )
