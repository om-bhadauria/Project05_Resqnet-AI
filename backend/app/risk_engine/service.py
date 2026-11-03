from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence

from sqlalchemy.orm import Session

from app.incidents.repository import SqlAlchemyIncidentRepository
from app.incidents.schemas import PublicIncidentResponse, VerificationStatus
from app.risk_engine.schemas import (
    GeoJsonPolygon,
    RiskAssessmentFeature,
    RiskAssessmentFeatureCollection,
    RiskAssessmentProperties,
    RiskFactor,
    RiskInputProvenance,
)
from app.weather.schemas import WeatherContext
from app.weather.service import WeatherService

ASSESSMENT_TIME = datetime(2026, 10, 27, 8, 0, 0, tzinfo=timezone.utc)

# Milestone 1 rule-based point assessment. These constants describe a heuristic,
# not a calibrated or validated flood model.
METHOD_VERSION = "flood-rules-v0.1"
RULE_SOURCE = "rule_based_weather_incident_v0.1"
POINT_CELL_HALF_DEGREES = 0.005
INCIDENT_RADIUS_KM = 2.0
INCIDENT_LOOKBACK_MINUTES = 180
EARTH_RADIUS_KM = 6371.0088

CURRENT_RAINFALL_WEIGHT = 0.40
FORECAST_RAINFALL_WEIGHT = 0.25
INCIDENT_EVIDENCE_WEIGHT = 0.35
CURRENT_RAINFALL_SATURATION_MM = 10.0
FORECAST_RAINFALL_SATURATION_MM = 30.0

ELEVATED_THRESHOLD = 0.35
HIGH_THRESHOLD = 0.65

# Raw evidence strength by verification state. One verified report is treated as
# the reference signal that saturates the incident component; this is a
# calibration choice for v0.1, not an accuracy claim.
INCIDENT_RAW_WEIGHTS = {
    VerificationStatus.verified: 0.5,
    VerificationStatus.corroborated: 0.3,
    VerificationStatus.under_review: 0.1,
}
INCIDENT_SATURATION_RAW = 0.5

DEMO_RISK_POLYGONS: list[RiskAssessmentFeature] = [
    RiskAssessmentFeature(
        id="risk-zone-001",
        geometry=GeoJsonPolygon(
            coordinates=[
                [
                    [77.5915, 12.9690],
                    [77.5975, 12.9705],
                    [77.5980, 12.9745],
                    [77.5930, 12.9740],
                    [77.5915, 12.9690],
                ]
            ]
        ),
        properties=RiskAssessmentProperties(
            id="risk-zone-001",
            title="Riverside Drainage Basin (Simulated Zone A)",
            risk_level="high",
            score=0.86,
            confidence="medium",
            depth_estimate_cm=45,
            source="simulated_catchment_model_v0",
            provenance="Synthetic digital elevation & runoff accumulation model for Bengaluru demo area",
            assessed_at=ASSESSMENT_TIME,
            freshness="current",
            method_version="hydrologic-heuristic-v0.2",
            uncertainty_note="Offline synthetic heuristic. Lower assessed risk is not a safety guarantee.",
            is_demo=True,
        ),
    ),
    RiskAssessmentFeature(
        id="risk-zone-002",
        geometry=GeoJsonPolygon(
            coordinates=[
                [
                    [77.6035, 12.9755],
                    [77.6100, 12.9765],
                    [77.6105, 12.9815],
                    [77.6050, 12.9810],
                    [77.6035, 12.9755],
                ]
            ]
        ),
        properties=RiskAssessmentProperties(
            id="risk-zone-002",
            title="Central East Underpass Lowland (Simulated Zone B)",
            risk_level="elevated",
            score=0.64,
            confidence="medium",
            depth_estimate_cm=25,
            source="simulated_catchment_model_v0",
            provenance="Synthetic urban storm-drainage bottleneck simulation for Bengaluru demo area",
            assessed_at=ASSESSMENT_TIME,
            freshness="current",
            method_version="hydrologic-heuristic-v0.2",
            uncertainty_note="Offline synthetic heuristic. Lower assessed risk is not a safety guarantee.",
            is_demo=True,
        ),
    ),
    RiskAssessmentFeature(
        id="risk-zone-003",
        geometry=GeoJsonPolygon(
            coordinates=[
                [
                    [77.5980, 12.9630],
                    [77.6045, 12.9640],
                    [77.6050, 12.9685],
                    [77.5995, 12.9680],
                    [77.5980, 12.9630],
                ]
            ]
        ),
        properties=RiskAssessmentProperties(
            id="risk-zone-003",
            title="East Market Runoff Corridor (Simulated Zone C)",
            risk_level="elevated",
            score=0.58,
            confidence="medium",
            depth_estimate_cm=20,
            source="simulated_catchment_model_v0",
            provenance="Synthetic surface water retention estimate for Bengaluru demo area",
            assessed_at=ASSESSMENT_TIME,
            freshness="current",
            method_version="hydrologic-heuristic-v0.2",
            uncertainty_note="Offline synthetic heuristic. Lower assessed risk is not a safety guarantee.",
            is_demo=True,
        ),
    ),
    RiskAssessmentFeature(
        id="risk-zone-004",
        geometry=GeoJsonPolygon(
            coordinates=[
                [
                    [77.5855, 12.9830],
                    [77.5920, 12.9840],
                    [77.5925, 12.9885],
                    [77.5870, 12.9880],
                    [77.5855, 12.9830],
                ]
            ]
        ),
        properties=RiskAssessmentProperties(
            id="risk-zone-004",
            title="North Transit Loop Catchment (Simulated Zone D)",
            risk_level="lower",
            score=0.28,
            confidence="low",
            depth_estimate_cm=10,
            source="simulated_catchment_model_v0",
            provenance="Synthetic terrain slope & drainage capacity heuristic for Bengaluru demo area",
            assessed_at=ASSESSMENT_TIME,
            freshness="current",
            method_version="hydrologic-heuristic-v0.2",
            uncertainty_note="Offline synthetic heuristic. Lower assessed risk is not a safety guarantee.",
            is_demo=True,
        ),
    ),
]


def _polygon_bounds(feature: RiskAssessmentFeature) -> tuple[float, float, float, float]:
    ring = feature.geometry.coordinates[0]
    longitudes = [pt[0] for pt in ring]
    latitudes = [pt[1] for pt in ring]
    return min(longitudes), min(latitudes), max(longitudes), max(latitudes)


def get_risk_assessments(
    bounds: tuple[float, float, float, float] | None = None,
) -> RiskAssessmentFeatureCollection:
    if bounds is None:
        return RiskAssessmentFeatureCollection(features=list(DEMO_RISK_POLYGONS))

    min_lon, min_lat, max_lon, max_lat = bounds
    matched: list[RiskAssessmentFeature] = []

    for feature in DEMO_RISK_POLYGONS:
        p_min_lon, p_min_lat, p_max_lon, p_max_lat = _polygon_bounds(feature)
        # Check bounding box intersection
        if (
            p_min_lon <= max_lon
            and p_max_lon >= min_lon
            and p_min_lat <= max_lat
            and p_max_lat >= min_lat
        ):
            matched.append(feature)

    return RiskAssessmentFeatureCollection(features=matched)


def get_risk_now() -> datetime:
    """Injected clock so point assessments can be tested deterministically."""
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class IncidentEvidence:
    """Aggregated public incident evidence. Never carries incident identities."""

    verified: int = 0
    corroborated: int = 0
    under_review: int = 0
    unverified: int = 0
    demo_count: int = 0

    @property
    def eligible_total(self) -> int:
        return self.verified + self.corroborated + self.under_review

    @property
    def raw_signal(self) -> float:
        return (
            self.verified * INCIDENT_RAW_WEIGHTS[VerificationStatus.verified]
            + self.corroborated * INCIDENT_RAW_WEIGHTS[VerificationStatus.corroborated]
            + self.under_review * INCIDENT_RAW_WEIGHTS[VerificationStatus.under_review]
        )


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def haversine_km(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    lat_a = math.radians(latitude_a)
    lat_b = math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b - longitude_a)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(haversine)))


def build_incident_evidence(
    incidents: Sequence[PublicIncidentResponse],
    latitude: float,
    longitude: float,
    now: datetime,
) -> IncidentEvidence:
    """Filter public incidents by server-reported time, distance, and eligibility.

    Uses the privacy-reduced public projection only: never stored exact
    coordinates, descriptions, labels, or reporter linkage.
    """
    now_utc = _ensure_utc(now)
    cutoff = now_utc - timedelta(minutes=INCIDENT_LOOKBACK_MINUTES)
    verified = corroborated = under_review = unverified = demo = 0

    for incident in incidents:
        status = incident.verification_status
        if status is VerificationStatus.rejected:
            continue
        if status is not VerificationStatus.unverified and status not in INCIDENT_RAW_WEIGHTS:
            continue
        if incident.location.latitude is None or incident.location.longitude is None:
            continue
        reported_at = _ensure_utc(incident.reported_at)
        if reported_at < cutoff or reported_at > now_utc:
            continue
        distance = haversine_km(
            latitude,
            longitude,
            incident.location.latitude,
            incident.location.longitude,
        )
        if distance > INCIDENT_RADIUS_KM:
            continue

        if status is VerificationStatus.unverified:
            unverified += 1
            continue
        if incident.is_demo:
            demo += 1
        if status is VerificationStatus.verified:
            verified += 1
        elif status is VerificationStatus.corroborated:
            corroborated += 1
        else:
            under_review += 1

    return IncidentEvidence(
        verified=verified,
        corroborated=corroborated,
        under_review=under_review,
        unverified=unverified,
        demo_count=demo,
    )


def _build_factor(
    name: str,
    available: bool,
    raw_value: float | None,
    unit: str | None,
    normalized_value: float,
    weight: float,
    source: str,
    freshness: str,
) -> RiskFactor:
    return RiskFactor(
        name=name,  # type: ignore[arg-type]
        available=available,
        raw_value=raw_value,
        unit=unit,
        normalized_value=round(normalized_value, 4),
        weight=round(weight, 4),
        contribution=round(normalized_value * weight, 4),
        source=source,
        freshness=freshness,  # type: ignore[arg-type]
    )


def _point_cell(latitude: float, longitude: float) -> GeoJsonPolygon:
    half = POINT_CELL_HALF_DEGREES
    min_lon = round(longitude - half, 6)
    max_lon = round(longitude + half, 6)
    min_lat = round(latitude - half, 6)
    max_lat = round(latitude + half, 6)
    return GeoJsonPolygon(
        coordinates=[
            [
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]
        ]
    )


def assess_point_risk(
    latitude: float,
    longitude: float,
    weather: WeatherContext,
    evidence: IncidentEvidence,
    now: datetime,
) -> RiskAssessmentFeature:
    """Pure rule-based point assessment over already-fetched inputs.

    No persistence, external calls, or incident identity is involved.
    """
    now_utc = _ensure_utc(now)
    weather_is_current = (
        weather.status == "available" and weather.freshness == "current"
    )

    current_available = weather_is_current and weather.current is not None
    current_raw = (
        weather.current.precipitation_mm if weather.current is not None else None
    )
    current_normalized = (
        min(1.0, current_raw / CURRENT_RAINFALL_SATURATION_MM)
        if current_available and current_raw is not None
        else 0.0
    )

    forecast_available = weather_is_current and weather.forecast is not None
    forecast_raw = (
        weather.forecast.precipitation_sum_mm if weather.forecast is not None else None
    )
    forecast_normalized = (
        min(1.0, forecast_raw / FORECAST_RAINFALL_SATURATION_MM)
        if forecast_available and forecast_raw is not None
        else 0.0
    )

    incident_available = evidence.eligible_total > 0
    incident_normalized = (
        min(1.0, evidence.raw_signal / INCIDENT_SATURATION_RAW)
        if incident_available
        else 0.0
    )

    components = [
        (
            "current_rainfall",
            current_available,
            current_raw,
            "mm",
            current_normalized,
            CURRENT_RAINFALL_WEIGHT,
            f"{weather.provenance.provider}:model_current",
            weather.freshness if weather.current is not None else "unavailable",
        ),
        (
            "forecast_rainfall",
            forecast_available,
            forecast_raw,
            "mm",
            forecast_normalized,
            FORECAST_RAINFALL_WEIGHT,
            f"{weather.provenance.provider}:model_forecast",
            weather.freshness if weather.forecast is not None else "unavailable",
        ),
        (
            "incident_evidence",
            incident_available,
            float(evidence.eligible_total),
            "eligible_reports",
            incident_normalized,
            INCIDENT_EVIDENCE_WEIGHT,
            "public_incident_evidence",
            "current" if incident_available else "unavailable",
        ),
    ]

    usable_weight = sum(item[5] for item in components if item[1])
    factors: list[RiskFactor] = []
    score = 0.0
    for (
        name,
        available,
        raw_value,
        unit,
        normalized_value,
        nominal_weight,
        source,
        freshness,
    ) in components:
        effective_weight = (
            nominal_weight / usable_weight if available and usable_weight else 0.0
        )
        factors.append(
            _build_factor(
                name=name,
                available=available,
                raw_value=round(raw_value, 2) if raw_value is not None else None,
                unit=unit,
                normalized_value=normalized_value,
                weight=effective_weight,
                source=source,
                freshness=freshness,
            )
        )
        if available:
            score += normalized_value * effective_weight

    if usable_weight == 0:
        score = 0.0
        risk_level = "unknown"
    elif score >= HIGH_THRESHOLD:
        risk_level = "high"
    elif score >= ELEVATED_THRESHOLD:
        risk_level = "elevated"
    else:
        risk_level = "lower"

    weather_used = current_available or forecast_available
    if usable_weight == 0:
        freshness = "unavailable"
    elif weather_used and weather.freshness == "current":
        freshness = "current"
    else:
        freshness = "stale"

    confidence = (
        "medium"
        if current_available and (forecast_available or incident_available)
        else "low"
    )

    notes = [
        "Rule-based heuristic (flood-rules-v0.1), not a validated or calibrated flood model.",
        (
            "Time-limited provider model rainfall and forecast plus eligible incident "
            f"reports within {INCIDENT_RADIUS_KM:g} km and "
            f"{INCIDENT_LOOKBACK_MINUTES} minutes; the assessment cell is synthetic and "
            "display-only."
        ),
        "Lower assessed risk, an unknown result, or missing data does not mean the area is safe.",
    ]
    if usable_weight == 0:
        notes.insert(
            0,
            "No usable current weather or eligible incident evidence was available; "
            "risk is unknown, not low.",
        )
    elif not weather_used and evidence.eligible_total > 0:
        notes.append(
            "Weather context was unavailable or stale and was excluded; the score relies "
            "on incident evidence only."
        )
    if evidence.unverified > 0:
        notes.append(
            f"{evidence.unverified} unverified report(s) were excluded from the score."
        )

    demo_inputs = evidence.demo_count > 0 or weather.provenance.is_demo
    return RiskAssessmentFeature(
        id=f"risk-point-{latitude:.5f}-{longitude:.5f}",
        geometry=_point_cell(latitude, longitude),
        properties=RiskAssessmentProperties(
            id=f"risk-point-{latitude:.5f}-{longitude:.5f}",
            title="Point flood risk (rule-based, synthetic cell)",
            risk_level=risk_level,  # type: ignore[arg-type]
            score=round(min(1.0, max(0.0, score)), 4),
            confidence=confidence,  # type: ignore[arg-type]
            depth_estimate_cm=None,
            source=RULE_SOURCE,
            provenance=(
                "Rule-based combination of provider model rainfall, forecast, and "
                "eligible public incident evidence; no depth model or machine learning."
            ),
            assessed_at=now_utc,
            freshness=freshness,  # type: ignore[arg-type]
            method_version=METHOD_VERSION,
            uncertainty_note=" ".join(notes),
            is_demo=True,
            factors=factors,
            inputs=RiskInputProvenance(
                weather_status=weather.status,
                weather_freshness=weather.freshness,
                weather_provider=weather.provenance.provider,
                weather_retrieved_at=_ensure_utc(weather.retrieved_at),
                incident_count=evidence.eligible_total,
                unverified_incident_count=evidence.unverified,
                incident_radius_km=INCIDENT_RADIUS_KM,
                incident_lookback_minutes=INCIDENT_LOOKBACK_MINUTES,
                demo_inputs=demo_inputs,
            ),
        ),
    )


def get_point_risk_assessment(
    session: Session,
    weather_service: WeatherService,
    latitude: float,
    longitude: float,
    now: datetime | None = None,
) -> RiskAssessmentFeatureCollection:
    """Build a read-only point assessment from public incidents and weather context."""
    assessment_time = _ensure_utc(now or get_risk_now())
    incidents = SqlAlchemyIncidentRepository(session).list_public()
    evidence = build_incident_evidence(
        incidents,
        latitude=latitude,
        longitude=longitude,
        now=assessment_time,
    )
    weather = weather_service.get_context(latitude, longitude)
    feature = assess_point_risk(
        latitude=latitude,
        longitude=longitude,
        weather=weather,
        evidence=evidence,
        now=assessment_time,
    )
    return RiskAssessmentFeatureCollection(features=[feature])
