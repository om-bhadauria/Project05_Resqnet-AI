from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.geo import parse_bbox
from app.core.models import AuditEventModel, FloodRiskAssessmentModel, UserModel
from app.core.timeutil import ensure_utc
from app.flood.schemas import (
    FloodFactor,
    FloodObservedEvidence,
    FloodRiskAssessment,
    FloodRiskLevel,
    FloodWeatherInputs,
)


class FloodStorageUnavailableError(RuntimeError):
    """Raised when the flood_risk_assessments table has not been migrated."""


class InvalidFloodQueryError(ValueError):
    """Raised when a flood query parameter (e.g., bbox) is invalid."""


def parse_flood_bbox(bbox: str | None) -> tuple[float, float, float, float] | None:
    if bbox is None:
        return None
    try:
        return parse_bbox(bbox)
    except ValueError as exc:
        raise InvalidFloodQueryError(str(exc)) from exc


def _table_missing_error(exc: Exception) -> bool:
    text = str(exc).lower()
    return "no such table" in text or "does not exist" in text or "undefinedtable" in text


def _assessment_from_row(row: FloodRiskAssessmentModel) -> FloodRiskAssessment:
    return FloodRiskAssessment(
        id=row.id,
        area_key=row.area_key,
        area_name=row.area_name,
        latitude=row.latitude,
        longitude=row.longitude,
        geometry=row.geometry,
        geometry_kind=(
            "satellite_extent"
            if row.geometry_kind == "satellite_extent"
            else "monitoring_cell"
        ),
        is_extent_polygon=bool(row.is_extent_polygon),
        risk_level=row.risk_level,  # type: ignore[arg-type]
        risk_score=row.risk_score,
        confidence_score=row.confidence_score,
        confidence_level=row.confidence_level,  # type: ignore[arg-type]
        observation_at=ensure_utc(row.observation_at) if row.observation_at else None,
        calculated_at=ensure_utc(row.calculated_at),
        freshness=row.freshness,  # type: ignore[arg-type]
        method_version=row.method_version,
        source_identifiers=list(row.source_identifiers or []),
        weather_inputs=FloodWeatherInputs.model_validate(row.weather_inputs or {}),
        observed_evidence=FloodObservedEvidence.model_validate(row.observed_evidence or {}),
        contributing_factors=[
            FloodFactor.model_validate(item) for item in (row.contributing_factors or [])
        ],
        missing_inputs=list(row.missing_inputs or []),
        limitations=list(row.limitations or []),
        explanation=row.explanation,
        alert_threshold_status=row.alert_threshold_status,  # type: ignore[arg-type]
        is_demo=bool(row.is_demo),
        persisted=True,
    )


def _matches_bbox(
    latitude: float,
    longitude: float,
    bounds: tuple[float, float, float, float],
) -> bool:
    west, south, east, north = bounds
    if not (south <= latitude <= north):
        return False
    if west <= east:
        return west <= longitude <= east
    return longitude >= west or longitude <= east


class FloodRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list_assessments(
        self,
        *,
        bbox: str | None = None,
        risk_level: FloodRiskLevel | None = None,
        area_key: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[FloodRiskAssessment], int, bool]:
        """Return (items, total, persistence_available)."""
        bounds = parse_flood_bbox(bbox) if bbox is not None else None
        stmt = select(FloodRiskAssessmentModel)
        count_stmt = select(func.count()).select_from(FloodRiskAssessmentModel)

        filters = []
        if risk_level is not None:
            filters.append(FloodRiskAssessmentModel.risk_level == risk_level)
        if area_key is not None and area_key.strip():
            filters.append(FloodRiskAssessmentModel.area_key == area_key.strip())
        if bounds is not None:
            west, south, east, north = bounds
            filters.append(FloodRiskAssessmentModel.latitude >= south)
            filters.append(FloodRiskAssessmentModel.latitude <= north)
            if west <= east:
                filters.append(FloodRiskAssessmentModel.longitude >= west)
                filters.append(FloodRiskAssessmentModel.longitude <= east)
            else:
                filters.append(
                    or_(
                        FloodRiskAssessmentModel.longitude >= west,
                        FloodRiskAssessmentModel.longitude <= east,
                    )
                )

        if filters:
            stmt = stmt.where(*filters)
            count_stmt = count_stmt.where(*filters)

        try:
            total = int(self._session.scalar(count_stmt) or 0)
            rows = list(
                self._session.scalars(
                    stmt.order_by(
                        FloodRiskAssessmentModel.calculated_at.desc(),
                        FloodRiskAssessmentModel.id.asc(),
                    )
                    .limit(limit)
                    .offset(offset)
                ).all()
            )
        except (OperationalError, ProgrammingError) as exc:
            if _table_missing_error(exc):
                return [], 0, False
            raise

        items = [_assessment_from_row(row) for row in rows]
        return items, total, True

    def history_for_area(
        self,
        area_key: str,
        *,
        limit: int = 50,
    ) -> tuple[list[FloodRiskAssessment], int, bool]:
        return self.list_assessments(area_key=area_key, limit=limit, offset=0)

    def persist_assessment(
        self,
        assessment: FloodRiskAssessment,
        actor: UserModel | None,
    ) -> FloodRiskAssessment:
        model = FloodRiskAssessmentModel(
            id=assessment.id,
            area_key=assessment.area_key,
            area_name=assessment.area_name,
            latitude=assessment.latitude,
            longitude=assessment.longitude,
            geometry=assessment.geometry,
            geometry_kind=assessment.geometry_kind,
            is_extent_polygon=assessment.is_extent_polygon,
            risk_level=assessment.risk_level,
            risk_score=assessment.risk_score,
            confidence_score=assessment.confidence_score,
            confidence_level=assessment.confidence_level,
            observation_at=assessment.observation_at,
            calculated_at=assessment.calculated_at,
            freshness=assessment.freshness,
            method_version=assessment.method_version,
            source_identifiers=list(assessment.source_identifiers),
            weather_inputs=assessment.weather_inputs.model_dump(mode="json"),
            observed_evidence=assessment.observed_evidence.model_dump(mode="json"),
            contributing_factors=[
                factor.model_dump(mode="json") for factor in assessment.contributing_factors
            ],
            missing_inputs=list(assessment.missing_inputs),
            limitations=list(assessment.limitations),
            explanation=assessment.explanation,
            alert_threshold_status=assessment.alert_threshold_status,
            is_demo=assessment.is_demo,
            created_by_user_id=actor.id if actor is not None else None,
        )
        try:
            self._session.add(model)
            if actor is not None:
                self._session.add(
                    AuditEventModel(
                        id=str(uuid4()),
                        organization_id=actor.organization_id,
                        actor_user_id=actor.id,
                        action="flood.assessment_recorded",
                        entity_type="flood_assessment",
                        entity_id=assessment.id,
                        reason=f"Flood assessment recorded for {assessment.area_key}",
                        details={
                            "area_key": assessment.area_key,
                            "risk_level": assessment.risk_level,
                            "method_version": assessment.method_version,
                        },
                    )
                )
            self._session.flush()
        except (OperationalError, ProgrammingError) as exc:
            if _table_missing_error(exc):
                raise FloodStorageUnavailableError(
                    "flood_risk_assessments table is not available; apply database migrations first."
                ) from exc
            raise
        return assessment.model_copy(update={"persisted": True})

    def has_recent_alert_evaluation(
        self,
        *,
        organization_id: str,
        area_key: str,
        dedupe_minutes: int,
        now: datetime,
    ) -> bool:
        cutoff = ensure_utc(now) - timedelta(minutes=dedupe_minutes)
        recent = self._session.scalars(
            select(AuditEventModel)
            .where(
                AuditEventModel.organization_id == organization_id,
                AuditEventModel.action == "flood.alert_evaluated",
                AuditEventModel.entity_type == "flood_area",
                AuditEventModel.entity_id == area_key,
            )
            .order_by(AuditEventModel.created_at.desc())
            .limit(10)
        ).all()
        for row in recent:
            created = ensure_utc(row.created_at)
            if created >= cutoff and (row.details or {}).get("threshold_crossed") == "true":
                return True
        return False

    def record_alert_evaluation_audit(
        self,
        *,
        actor: UserModel,
        area_key: str,
        threshold_status: str,
        threshold_crossed: bool,
        reason: str,
        alert_id: str | None = None,
    ) -> None:
        details = {
            "threshold_status": threshold_status,
            "threshold_crossed": "true" if threshold_crossed else "false",
        }
        if alert_id is not None:
            details["alert_id"] = alert_id
        self._session.add(
            AuditEventModel(
                id=str(uuid4()),
                organization_id=actor.organization_id,
                actor_user_id=actor.id,
                action="flood.alert_evaluated",
                entity_type="flood_area",
                entity_id=area_key,
                reason=reason[:500],
                details=details,
            )
        )
        self._session.flush()
