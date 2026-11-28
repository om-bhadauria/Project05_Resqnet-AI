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
    SatelliteEvidenceMetadata,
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


@dataclass(frozen=True)
class SatelliteRiskEvidence:
    """Satellite flood observation evidence at or near an assessment point."""

    available: bool = False
    flood_detected: bool = False
    sensor: str | None = None
    mission: str | None = None
    observed_at: datetime | None = None
    water_fraction: float = 0.0
    source: str = "satellite_observation"
    confidence: str = "medium"
    is_demo: bool = False
    area_km2: float = 0.0
    evidence_category: str = "surface_water_observation"
    baseline_status: str | None = None
    scl_status: str | None = None
    valid_coverage_percent: float | None = None
    limitations: tuple[str, ...] = ()


def _point_in_ring(x: float, y: float, ring: list[list[float]]) -> bool:
    """Ray-casting point in polygon test for WGS84 coordinates."""
    inside = False
    n = len(ring)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _find_satellite_evidence_for_point(
    session: Session,
    latitude: float,
    longitude: float,
    now: datetime,
) -> SatelliteRiskEvidence | None:
    """Check database for active satellite flood extents overlapping the point."""
    try:
        from app.core.models import (
            SatelliteAnalysisResultModel,
            SatelliteFloodExtentModel,
            SatelliteProductModel,
        )

        extents = session.query(SatelliteFloodExtentModel).all()
        for ext in extents:
            geom = ext.geometry
            if not geom:
                continue
            coords = geom.get("coordinates", [])
            geom_type = geom.get("type")
            rings = []
            if geom_type == "Polygon" and coords:
                rings = [coords[0]]
            elif geom_type == "MultiPolygon" and coords:
                rings = [poly[0] for poly in coords if poly]

            for ring in rings:
                if _point_in_ring(longitude, latitude, ring):
                    result = (
                        session.get(SatelliteAnalysisResultModel, ext.result_id)
                        if ext.result_id
                        else None
                    )
                    event_product = (
                        session.get(SatelliteProductModel, result.event_product_id)
                        if (result and result.event_product_id)
                        else None
                    )
                    quality = ext.quality or {}
                    ev_cat = quality.get("evidence_category", "surface_water_observation")
                    mission = (
                        event_product.mission
                        if event_product
                        else ("Sentinel-1" if "sar" in (ext.method_version or "").lower() else "Sentinel-2")
                    )
                    sensor = (
                        event_product.instrument
                        if event_product
                        else ("C-SAR" if "sar" in (ext.method_version or "").lower() else "MSI")
                    )
                    baseline_status = quality.get("baseline_status", "baseline_unavailable")
                    scl_masked = quality.get("scl_masked", False)
                    scl_status = (
                        "cloud_shadow_masked"
                        if scl_masked
                        else ("not_applicable" if "sar" in (ext.method_version or "").lower() else "unmasked")
                    )
                    coverage = float(quality.get("valid_coverage_percent", 100.0))
                    lims = (
                        tuple(result.limitations)
                        if (result and result.limitations)
                        else (
                            "Surface water observation from satellite raster. Not confirmed flood without field corroboration.",
                        )
                    )

                    return SatelliteRiskEvidence(
                        available=True,
                        flood_detected=True,
                        sensor=sensor,
                        mission=mission,
                        observed_at=ext.created_at,
                        water_fraction=1.0,
                        source=ext.method_version or "satellite_observation",
                        confidence=ext.confidence or "medium",
                        is_demo=ext.is_demo,
                        area_km2=ext.area_km2,
                        evidence_category=ev_cat,
                        baseline_status=baseline_status,
                        scl_status=scl_status,
                        valid_coverage_percent=coverage,
                        limitations=lims,
                    )
        return None
    except Exception:
        return None


def get_risk_assessments(
    bounds: tuple[float, float, float, float] | None = None,
    session: Session | None = None,
    include_demo: bool = False,
) -> RiskAssessmentFeatureCollection:
    if bounds is None:
        return RiskAssessmentFeatureCollection(features=list(DEMO_RISK_POLYGONS))

    min_lon, min_lat, max_lon, max_lat = bounds
    matched: list[RiskAssessmentFeature] = []

    # 1. Query real database satellite flood extents if session provided
    if session is not None:
        try:
            from app.core.models import (
                SatelliteAnalysisResultModel,
                SatelliteFloodExtentModel,
                SatelliteProductModel,
            )

            extents = session.query(SatelliteFloodExtentModel).all()
            for ext in extents:
                geom = ext.geometry
                if not geom or geom.get("type") not in ("Polygon", "MultiPolygon"):
                    continue
                coords = geom.get("coordinates", [])
                all_pts = []
                if geom.get("type") == "Polygon" and coords:
                    all_pts = coords[0]
                elif geom.get("type") == "MultiPolygon" and coords:
                    all_pts = [pt for poly in coords for ring in poly for pt in ring]

                if all_pts:
                    xs = [pt[0] for pt in all_pts if len(pt) >= 2]
                    ys = [pt[1] for pt in all_pts if len(pt) >= 2]
                    if xs and ys:
                        p_min_x, p_max_x = min(xs), max(xs)
                        p_min_y, p_max_y = min(ys), max(ys)
                        if (
                            p_min_x <= max_lon
                            and p_max_x >= min_lon
                            and p_min_y <= max_lat
                            and p_max_y >= min_lat
                        ):
                            poly_geom = (
                                GeoJsonPolygon(coordinates=coords)
                                if geom.get("type") == "Polygon"
                                else GeoJsonPolygon(coordinates=coords[0])
                            )

                            result = (
                                session.get(SatelliteAnalysisResultModel, ext.result_id)
                                if ext.result_id
                                else None
                            )
                            event_product = (
                                session.get(SatelliteProductModel, result.event_product_id)
                                if (result and result.event_product_id)
                                else None
                            )
                            quality = ext.quality or {}
                            ev_cat = quality.get("evidence_category")
                            if not ev_cat:
                                if "change" in (ext.method_version or "").lower():
                                    ev_cat = "potential_flood_change"
                                else:
                                    ev_cat = "surface_water_observation"
                            elif ev_cat not in (
                                "surface_water_observation",
                                "persistent_surface_water",
                                "new_surface_water_observation",
                                "potential_flood_change",
                                "validated_flood_evidence",
                                "uncertain",
                                "baseline_unavailable",
                                "satellite_unavailable",
                            ):
                                ev_cat = "surface_water_observation"

                            mission = (
                                event_product.mission
                                if event_product
                                else ("Sentinel-1" if "sar" in (ext.method_version or "").lower() else "Sentinel-2")
                            )
                            sensor = (
                                event_product.instrument
                                if event_product
                                else ("C-SAR" if "sar" in (ext.method_version or "").lower() else "MSI")
                            )
                            baseline_status = quality.get("baseline_status", "baseline_unavailable")
                            scl_masked = quality.get("scl_masked", False)
                            scl_status = (
                                "cloud_shadow_masked"
                                if scl_masked
                                else ("not_applicable" if "sar" in (ext.method_version or "").lower() else "unmasked")
                            )
                            coverage = float(quality.get("valid_coverage_percent", 100.0))
                            limitations = (
                                list(result.limitations)
                                if (result and result.limitations)
                                else [
                                    "Surface water observation from satellite raster. Not confirmed flood without field corroboration."
                                ]
                            )

                            if ev_cat == "potential_flood_change":
                                risk_lvl = "high"
                                score_val = 0.85
                                title_val = f"Potential Flood Change Extent ({ext.method_version})"
                                unc_note = "Bi-temporal satellite change detection indicates anomalous surface water. Ground verification required. Lower assessed risk is not a safety guarantee."
                            elif ev_cat == "persistent_surface_water":
                                risk_lvl = "lower"
                                score_val = 0.25
                                title_val = f"Persistent Surface Water ({ext.method_version})"
                                unc_note = "Persistent surface water body detected across observations (e.g. permanent river channel, lake, or reservoir). Does not independently indicate flood emergence."
                            elif ev_cat == "uncertain":
                                risk_lvl = "unknown"
                                score_val = 0.0
                                title_val = f"Uncertain Satellite Extent ({ext.method_version})"
                                unc_note = "Satellite observation uncertain due to cloud cover, cloud shadow, cirrus, or geometry mismatches. Field validation required."
                            else:
                                risk_lvl = "elevated"
                                score_val = 0.65
                                title_val = f"Surface Water Observation ({ext.method_version})"
                                unc_note = "Single-date surface water observation. Baseline comparison unavailable; permanent water may be present. Ground verification required."

                            sat_meta = SatelliteEvidenceMetadata(
                                product_id=event_product.id if event_product else None,
                                mission=mission,
                                sensor=sensor,
                                area_km2=float(ext.area_km2),
                                evidence_category=ev_cat,
                                baseline_status=baseline_status,
                                scl_status=scl_status,
                                valid_coverage_percent=coverage,
                                confidence=ext.confidence if ext.confidence in ("low", "medium", "high") else "medium",
                                observed_at=ext.created_at,
                                limitations=limitations,
                                storage_sha256=(event_product.storage_sha256 if event_product else None),
                                source=ext.method_version or "satellite_observation",
                            )

                            feat = RiskAssessmentFeature(
                                id=f"risk-satellite-{ext.id[:8]}",
                                geometry=poly_geom,
                                properties=RiskAssessmentProperties(
                                    id=f"risk-satellite-{ext.id[:8]}",
                                    title=title_val,
                                    risk_level=risk_lvl,
                                    score=score_val,
                                    confidence=ext.confidence if ext.confidence in ("low", "medium", "high") else "medium",
                                    depth_estimate_cm=None,
                                    source="satellite_observation",
                                    provenance=f"Evidence-backed satellite water extent ({ext.method_version})",
                                    assessed_at=ext.created_at or datetime.now(timezone.utc),
                                    freshness="current",
                                    method_version=ext.method_version or "sar-flood-v1.0",
                                    uncertainty_note=unc_note,
                                    is_demo=ext.is_demo,
                                    satellite_evidence=sat_meta,
                                ),
                            )
                            matched.append(feat)
        except Exception:
            pass

    # 2. Check demo polygons
    for feature in DEMO_RISK_POLYGONS:
        p_min_lon, p_min_lat, p_max_lon, p_max_lat = _polygon_bounds(feature)
        if (
            p_min_lon <= max_lon
            and p_max_lon >= min_lon
            and p_min_lat <= max_lat
            and p_max_lat >= min_lat
        ):
            if include_demo or not matched:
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
    satellite: SatelliteRiskEvidence | None = None,
) -> RiskAssessmentFeature:
    """Pure rule-based point assessment over already-fetched inputs.

    No persistence, external calls, or incident identity is involved.
    When satellite evidence is provided, evaluates the multi-factor evidence-backed model (v0.2).
    Otherwise preserves the baseline 3-factor model (v0.1).
    """
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError("Assessment coordinates must be finite numbers.")
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise ValueError(f"Coordinates ({latitude}, {longitude}) are out of WGS84 range.")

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

    if satellite is not None:
        satellite_available = satellite.available
        satellite_freshness = "current" if satellite.available else "unavailable"
        if satellite.available and satellite.observed_at is not None:
            age_hours = (now_utc - _ensure_utc(satellite.observed_at)).total_seconds() / 3600.0
            if age_hours > 72.0:
                satellite_freshness = "stale"
                satellite_available = False

        satellite_raw = (
            satellite.water_fraction if satellite.water_fraction > 0 else (1.0 if satellite.flood_detected else 0.0)
        )
        if satellite.evidence_category == "persistent_surface_water":
            # Persistent water represents known baseline waterbodies; does not independently indicate flood emergence
            satellite_normalized = min(0.2, satellite_raw * 0.2)
        elif satellite.evidence_category == "uncertain":
            satellite_normalized = 0.0
            satellite_available = False
        else:
            satellite_normalized = min(1.0, max(0.0, satellite_raw)) if satellite_available else 0.0
        satellite_source = f"satellite:{satellite.sensor or 'radar_optical'}"

        components = [
            (
                "current_rainfall",
                current_available,
                current_raw,
                "mm",
                current_normalized,
                0.30,
                f"{weather.provenance.provider}:model_current",
                weather.freshness if weather.current is not None else "unavailable",
            ),
            (
                "forecast_rainfall",
                forecast_available,
                forecast_raw,
                "mm",
                forecast_normalized,
                0.20,
                f"{weather.provenance.provider}:model_forecast",
                weather.freshness if weather.forecast is not None else "unavailable",
            ),
            (
                "incident_evidence",
                incident_available,
                float(evidence.eligible_total),
                "eligible_reports",
                incident_normalized,
                0.25,
                "public_incident_evidence",
                "current" if incident_available else "unavailable",
            ),
            (
                "satellite_flood_observation",
                satellite_available,
                satellite_raw,
                "flood_fraction",
                satellite_normalized,
                0.25,
                satellite_source,
                satellite_freshness,
            ),
        ]
        active_method_version = "flood-rules-v0.2-evidence-backed"
        active_source = "evidence_backed_satellite_weather_incident_v0.2"
    else:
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
        active_method_version = METHOD_VERSION
        active_source = RULE_SOURCE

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
    satellite_used = satellite is not None and satellite_available
    if usable_weight == 0:
        freshness = "unavailable"
    elif (weather_used and weather.freshness == "current") or (satellite_used and not weather_used):
        freshness = "current"
    else:
        freshness = "stale"

    if satellite is not None and satellite.available and satellite.flood_detected:
        confidence = "high"
    else:
        confidence = (
            "medium"
            if current_available and (forecast_available or incident_available)
            else "low"
        )

    notes = [
        f"Rule-based heuristic ({active_method_version}), not a validated or calibrated flood model.",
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
    if satellite is not None:
        if satellite_available and satellite.flood_detected:
            notes.append(f"Satellite evidence ({satellite.source}) confirmed surface water at assessment coordinates.")
        elif satellite_freshness == "stale":
            notes.append("Satellite observation was older than 72 hours and was excluded as stale.")
        elif not satellite_available:
            notes.append("Satellite observation factor was unavailable or did not intersect assessment coordinates.")
    if satellite is not None:
        if satellite.available and satellite.flood_detected:
            notes.append("Ground surface inundation confirmed by satellite observation.")
        elif satellite.available:
            notes.append("Satellite observation available; no inundation detected at cell.")
        else:
            notes.append("Satellite observation unavailable for this coordinate; excluded from score.")

    demo_inputs = evidence.demo_count > 0 or weather.provenance.is_demo or (satellite.is_demo if satellite else False)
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
            source=active_source,
            provenance=(
                "Rule-based combination of provider model rainfall, forecast, "
                "eligible public incident evidence, and satellite observation."
            ),
            assessed_at=now_utc,
            freshness=freshness,  # type: ignore[arg-type]
            method_version=active_method_version,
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
                satellite_status="available" if (satellite and satellite.available) else "unavailable",
                satellite_flood_detected=satellite.flood_detected if satellite else False,
                satellite_sensor=satellite.sensor if satellite else None,
                satellite_observed_at=satellite.observed_at if satellite else None,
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
    """Build a read-only point assessment from public incidents, weather context, and satellite evidence."""
    assessment_time = _ensure_utc(now or get_risk_now())
    incidents = SqlAlchemyIncidentRepository(session).list_public()
    evidence = build_incident_evidence(
        incidents,
        latitude=latitude,
        longitude=longitude,
        now=assessment_time,
    )
    weather = weather_service.get_context(latitude, longitude)
    satellite = _find_satellite_evidence_for_point(session, latitude, longitude, assessment_time)
    feature = assess_point_risk(
        latitude,
        longitude,
        weather,
        evidence,
        assessment_time,
        satellite=satellite,
    )
    return RiskAssessmentFeatureCollection(features=[feature])
