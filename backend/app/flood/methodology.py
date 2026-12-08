"""Deterministic, explainable initial heuristic flood-risk engine (Phase 2).

This module implements ``flood-heuristic-v1.0`` as a transparent rule-based
heuristic—NOT a calibrated hydraulic, hydrodynamic, or ML flood forecast model.
Predictions are strictly separated from observed flood events/incidents and
verification workflows. Low or insufficient risk never implies an area is safe.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Sequence
from uuid import uuid4

from app.core.timeutil import ensure_utc
from app.events.schemas import DisasterEventResponse, DuplicateStatus, EventVerificationStatus
from app.flood.schemas import (
    FloodAlertThresholdStatus,
    FloodConfidenceLevel,
    FloodFactor,
    FloodFreshness,
    FloodObservedEvidence,
    FloodRiskAssessment,
    FloodRiskLevel,
    FloodWeatherInputs,
)
from app.incidents.schemas import PublicIncidentResponse, VerificationStatus
from app.risk_engine.service import SatelliteRiskEvidence, haversine_km
from app.weather.schemas import WeatherContext


FLOOD_METHOD_VERSION = "flood-heuristic-v1.0"
FLOOD_CELL_HALF_DEGREES = 0.025  # ~2.7 km synthetic monitoring reference cell

FLOOD_HEURISTIC_DISCLAIMER = (
    "Initial deterministic heuristic (flood-heuristic-v1.0), not a calibrated hydrologic "
    "or hydrodynamic flood model."
)
FLOOD_CONFIDENCE_DISCLAIMER = (
    "Confidence measures input completeness, freshness, and corroboration rather than predictive accuracy."
)
FLOOD_SAFETY_DISCLAIMER = (
    "Low estimated risk or insufficient data does not mean an area is safe."
)

# Nominal factor weights (sum = 1.00 when all supported online inputs exist)
WEIGHT_PAST_24H_RAINFALL = 0.30
WEIGHT_RAINFALL_INTENSITY = 0.20
WEIGHT_FORECAST_RAINFALL = 0.15
WEIGHT_OFFICIAL_EVENTS = 0.15
WEIGHT_VERIFIED_INCIDENTS = 0.15
WEIGHT_SATELLITE_EXTENT = 0.05

# Physical / heuristic saturation constants (explicit units)
SATURATION_PAST_24H_MM = 100.0
SATURATION_INTENSITY_MMH = 25.0
SATURATION_FORECAST_MM = 50.0
SATURATION_EVENT_SIGNAL = 1.0
SATURATION_INCIDENT_SIGNAL = 1.0

# Geographic / temporal match windows
EVENT_RADIUS_KM = 50.0
EVENT_LOOKBACK_HOURS = 72
INCIDENT_RADIUS_KM = 10.0
INCIDENT_LOOKBACK_HOURS = 12
SATELLITE_STALE_HOURS = 72.0

# Classification boundaries (for score in [0.0, 1.0])
MODERATE_THRESHOLD = 0.25
HIGH_THRESHOLD = 0.50
CRITICAL_THRESHOLD = 0.75
MIN_USABLE_WEIGHT_FOR_CLASSIFICATION = 0.30

FLOOD_RELATED_HAZARDS = frozenset({"flood", "urban_flood", "cyclone", "severe_storm", "tropical_storm"})
PRIMARY_FLOOD_HAZARDS = frozenset({"flood", "urban_flood"})

INCIDENT_WEIGHTS: dict[VerificationStatus, float] = {
    VerificationStatus.verified: 0.7,
    VerificationStatus.corroborated: 0.45,
    VerificationStatus.under_review: 0.15,
}
FLOOD_INCIDENT_CATEGORIES = frozenset({"flood", "urban_waterlogging"})

# Datasets explicitly absent in Phase 2 local/cloud architecture
STATIC_MISSING_INPUTS: tuple[str, ...] = (
    "terrain_elevation_dem (DEM elevation data not configured)",
    "terrain_slope (Slope/catchment gradient data not configured)",
    "hydrological_river_network (River proximity and basin boundaries not configured)",
    "physical_stream_gauges (In-situ rain and river-level gauge feeds not configured)",
)


@dataclass(frozen=True)
class ThresholdConfig:
    high_threshold: float = HIGH_THRESHOLD
    critical_threshold: float = CRITICAL_THRESHOLD
    min_confidence: float = 0.45


def area_key_for(latitude: float, longitude: float) -> str:
    return f"pt:{round(latitude, 3):.3f},{round(longitude, 3):.3f}"


def validate_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError("Coordinates must be finite numbers.")
    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise ValueError("Coordinates are outside WGS84 bounds.")
    return round(latitude, 5), round(longitude, 5)


def monitoring_cell_geometry(latitude: float, longitude: float) -> dict[str, object]:
    """Synthetic square monitoring cell for map orientation (never an inundation boundary)."""
    min_lon = max(-180.0, round(longitude - FLOOD_CELL_HALF_DEGREES, 5))
    max_lon = min(180.0, round(longitude + FLOOD_CELL_HALF_DEGREES, 5))
    min_lat = max(-90.0, round(latitude - FLOOD_CELL_HALF_DEGREES, 5))
    max_lat = min(90.0, round(latitude + FLOOD_CELL_HALF_DEGREES, 5))
    return {
        "type": "Polygon",
        "coordinates": [
            [
                [min_lon, min_lat],
                [max_lon, min_lat],
                [max_lon, max_lat],
                [min_lon, max_lat],
                [min_lon, min_lat],
            ]
        ],
    }


def _event_signal(
    events: Sequence[DisasterEventResponse],
    latitude: float,
    longitude: float,
    now_utc: datetime,
) -> tuple[float, int, int, float | None, datetime | None, list[str]]:
    cutoff = now_utc - timedelta(hours=EVENT_LOOKBACK_HOURS)
    raw_signal = 0.0
    related_count = 0
    flood_count = 0
    nearest_km: float | None = None
    latest_ts: datetime | None = None
    source_ids: list[str] = []
    seen_fingerprints: set[tuple[str, float, float, str]] = set()

    for event in events:
        if event.verification_status is EventVerificationStatus.rejected:
            continue
        if event.duplicate.status in {DuplicateStatus.confirmed, DuplicateStatus.suspected}:
            continue
        if event.hazard not in FLOOD_RELATED_HAZARDS:
            continue
        if event.location.latitude is None or event.location.longitude is None:
            continue
        ts = ensure_utc(event.occurrence_at or event.last_updated_at or event.first_detected_at)
        if ts < cutoff:
            continue
        fingerprint = (
            str(event.hazard),
            round(float(event.location.latitude), 3),
            round(float(event.location.longitude), 3),
            event.title.strip().lower(),
        )
        if fingerprint in seen_fingerprints:
            continue
        seen_fingerprints.add(fingerprint)
        dist = haversine_km(latitude, longitude, event.location.latitude, event.location.longitude)
        if dist > EVENT_RADIUS_KM:
            continue

        related_count += 1
        is_primary_flood = event.hazard in PRIMARY_FLOOD_HAZARDS
        if is_primary_flood:
            flood_count += 1
        proximity_factor = max(0.25, 1.0 - (dist / EVENT_RADIUS_KM))
        base = 0.8 if is_primary_flood else 0.4
        raw_signal += base * proximity_factor

        if nearest_km is None or dist < nearest_km:
            nearest_km = round(dist, 2)
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
        for src in event.sources:
            if src.provider_id not in source_ids:
                source_ids.append(src.provider_id)

    return raw_signal, related_count, flood_count, nearest_km, latest_ts, source_ids


def _incident_signal(
    incidents: Sequence[PublicIncidentResponse],
    latitude: float,
    longitude: float,
    now_utc: datetime,
) -> tuple[float, int, int, int, int, float | None, datetime | None, bool]:
    cutoff = now_utc - timedelta(hours=INCIDENT_LOOKBACK_HOURS)
    raw_signal = 0.0
    verified = corroborated = under_review = unverified = 0
    nearest_km: float | None = None
    latest_ts: datetime | None = None
    has_demo = False
    seen_incident_ids: set[str] = set()

    for inc in incidents:
        if inc.id in seen_incident_ids:
            continue
        seen_incident_ids.add(inc.id)
        if inc.category not in FLOOD_INCIDENT_CATEGORIES:
            continue
        if inc.verification_status is VerificationStatus.rejected:
            continue
        if inc.location.latitude is None or inc.location.longitude is None:
            continue
        obs = ensure_utc(inc.observed_at)
        rep = ensure_utc(inc.reported_at)
        ref_time = obs if obs <= now_utc else rep
        if rep < cutoff or rep > now_utc + timedelta(minutes=5):
            continue
        dist = haversine_km(latitude, longitude, inc.location.latitude, inc.location.longitude)
        if dist > INCIDENT_RADIUS_KM:
            continue

        if inc.verification_status is VerificationStatus.unverified:
            # Counted transparently for situational awareness, NEVER contributes to risk score.
            unverified += 1
            if nearest_km is None or dist < nearest_km:
                nearest_km = round(dist, 2)
            continue

        if inc.is_demo:
            has_demo = True
        if inc.verification_status is VerificationStatus.verified:
            verified += 1
        elif inc.verification_status is VerificationStatus.corroborated:
            corroborated += 1
        elif inc.verification_status is VerificationStatus.under_review:
            under_review += 1

        weight = INCIDENT_WEIGHTS.get(inc.verification_status, 0.0)
        proximity = max(0.3, 1.0 - (dist / INCIDENT_RADIUS_KM))
        raw_signal += weight * proximity
        if nearest_km is None or dist < nearest_km:
            nearest_km = round(dist, 2)
        if latest_ts is None or ref_time > latest_ts:
            latest_ts = ref_time

    return (
        raw_signal,
        verified,
        corroborated,
        under_review,
        unverified,
        nearest_km,
        latest_ts,
        has_demo,
    )


def evaluate_threshold_status(
    risk_level: FloodRiskLevel,
    risk_score: float | None,
    confidence_score: float,
    thresholds: ThresholdConfig,
) -> FloodAlertThresholdStatus:
    if risk_level == "insufficient_data" or risk_score is None:
        return "insufficient_data"
    if risk_score >= thresholds.critical_threshold:
        return (
            "critical_threshold_crossed"
            if confidence_score >= thresholds.min_confidence
            else "suppressed_low_confidence"
        )
    if risk_score >= thresholds.high_threshold:
        return (
            "high_threshold_crossed"
            if confidence_score >= thresholds.min_confidence
            else "suppressed_low_confidence"
        )
    return "below_threshold"


def assess_flood_risk(
    *,
    latitude: float,
    longitude: float,
    area_name: str | None,
    weather: WeatherContext,
    events: Sequence[DisasterEventResponse],
    incidents: Sequence[PublicIncidentResponse],
    now: datetime,
    satellite: SatelliteRiskEvidence | None = None,
    keyed_weather_configured: bool = False,
    thresholds: ThresholdConfig | None = None,
    geometry_override: dict | None = None,
    is_extent_polygon: bool = False,
) -> FloodRiskAssessment:
    """Compute a deterministic, reproducible heuristic flood assessment."""
    lat, lon = validate_coordinates(latitude, longitude)
    now_utc = ensure_utc(now)
    cfg_thresholds = thresholds or ThresholdConfig()

    weather_current = weather.status == "available" and weather.freshness == "current"
    weather_stale = weather.status == "available" and weather.freshness == "stale"

    recent_24h_mm = (
        weather.recent_rainfall.precipitation_sum_mm
        if weather.recent_rainfall is not None
        else None
    )
    current_precip_mm = weather.current.precipitation_mm if weather.current is not None else None
    intensity_mmh = weather.max_hourly_intensity_mmh
    if intensity_mmh is None and current_precip_mm is not None:
        intensity_mmh = current_precip_mm
    forecast_6h_mm = weather.forecast.precipitation_sum_mm if weather.forecast is not None else None
    forecast_12h_mm = (
        weather.forecast.precipitation_12h_mm
        if weather.forecast is not None and weather.forecast.precipitation_12h_mm is not None
        else forecast_6h_mm
    )

    for label, rain_val in (
        ("recent_24h_mm", recent_24h_mm),
        ("current_precip_mm", current_precip_mm),
        ("intensity_mmh", intensity_mmh),
        ("forecast_6h_mm", forecast_6h_mm),
        ("forecast_12h_mm", forecast_12h_mm),
    ):
        if rain_val is not None:
            if not math.isfinite(rain_val) or rain_val < 0.0:
                raise ValueError(f"Invalid rainfall measurement for {label}: {rain_val}")

    past_usable = weather_current and recent_24h_mm is not None
    intensity_usable = weather_current and intensity_mmh is not None
    forecast_usable = weather_current and forecast_12h_mm is not None
    weather_obs_at = ensure_utc(weather.current.time) if weather.current is not None else None

    (
        evt_signal,
        evt_count,
        flood_evt_count,
        nearest_evt_km,
        latest_evt_ts,
        evt_source_ids,
    ) = _event_signal(events, lat, lon, now_utc)
    events_usable = evt_count > 0

    (
        inc_signal,
        inc_verified,
        inc_corroborated,
        inc_under_review,
        inc_unverified,
        nearest_inc_km,
        latest_inc_ts,
        inc_is_demo,
    ) = _incident_signal(incidents, lat, lon, now_utc)
    incidents_usable = (inc_verified + inc_corroborated + inc_under_review) > 0

    sat_usable = False
    sat_freshness: FloodFreshness = "unavailable"
    sat_norm = 0.0
    sat_raw: float | None = None
    sat_obs_at: datetime | None = None
    sat_reason = "No processed satellite flood extent intersects this area."
    if satellite is not None and satellite.available:
        sat_obs_at = ensure_utc(satellite.observed_at) if satellite.observed_at else None
        if sat_obs_at is not None and (now_utc - sat_obs_at).total_seconds() / 3600.0 > SATELLITE_STALE_HOURS:
            sat_freshness = "stale"
            sat_reason = "Satellite extent is older than 72 hours and was excluded as stale."
        elif satellite.evidence_category == "uncertain":
            sat_freshness = "current"
            sat_reason = "Satellite extent is flagged uncertain (cloud/shadow) and excluded from score."
        else:
            sat_usable = True
            sat_freshness = "current"
            sat_raw = satellite.water_fraction if satellite.water_fraction > 0 else (1.0 if satellite.flood_detected else 0.0)
            sat_norm = (
                min(0.25, sat_raw * 0.25)
                if satellite.evidence_category == "persistent_surface_water"
                else min(1.0, max(0.0, sat_raw))
            )
            sat_reason = f"Processed satellite surface-water observation ({satellite.evidence_category})."

    # Build raw factor specs (available factors keep real values; unavailable contribute 0.0)
    raw_specs = [
        (
            "past_24h_rainfall",
            "Trailing 24h accumulated rainfall",
            past_usable,
            recent_24h_mm,
            "mm",
            min(1.0, (recent_24h_mm or 0.0) / SATURATION_PAST_24H_MM) if past_usable else 0.0,
            WEIGHT_PAST_24H_RAINFALL,
            f"{weather.provenance.provider}:model_past_24h",
            "model_past_24h" if weather.recent_rainfall is not None else "unavailable",
            weather.freshness if weather.recent_rainfall is not None else "unavailable",
            ensure_utc(weather.recent_rainfall.end) if weather.recent_rainfall else None,
            (
                "24h model accumulation included."
                if past_usable
                else ("Weather data stale; excluded from score." if weather_stale else "Trailing 24h rainfall unavailable.")
            ),
        ),
        (
            "rainfall_intensity",
            "Current / peak hourly rainfall rate",
            intensity_usable,
            intensity_mmh,
            "mm/h",
            min(1.0, (intensity_mmh or 0.0) / SATURATION_INTENSITY_MMH) if intensity_usable else 0.0,
            WEIGHT_RAINFALL_INTENSITY,
            f"{weather.provenance.provider}:model_current",
            "model_current" if weather.current is not None else "unavailable",
            weather.freshness if weather.current is not None else "unavailable",
            weather_obs_at,
            (
                "Hourly rainfall intensity included."
                if intensity_usable
                else ("Weather data stale; excluded from score." if weather_stale else "Hourly rainfall rate unavailable.")
            ),
        ),
        (
            "forecast_rainfall",
            "Short-term forecast rainfall (6–12h)",
            forecast_usable,
            forecast_12h_mm,
            "mm",
            min(1.0, (forecast_12h_mm or 0.0) / SATURATION_FORECAST_MM) if forecast_usable else 0.0,
            WEIGHT_FORECAST_RAINFALL,
            f"{weather.provenance.provider}:model_forecast",
            "model_forecast" if weather.forecast is not None else "unavailable",
            weather.freshness if weather.forecast is not None else "unavailable",
            ensure_utc(weather.forecast.start) if weather.forecast else None,
            (
                "Model forecast precipitation included with explicit forecast label."
                if forecast_usable
                else ("Forecast stale; excluded from score." if weather_stale else "Precipitation forecast unavailable.")
            ),
        ),
        (
            "official_flood_events",
            f"Official flood/storm events within {int(EVENT_RADIUS_KM)} km",
            events_usable,
            float(evt_count) if events_usable else 0.0,
            "events",
            min(1.0, evt_signal / SATURATION_EVENT_SIGNAL) if events_usable else 0.0,
            WEIGHT_OFFICIAL_EVENTS,
            "official_ingestion_events",
            "observed_event" if events_usable else "unavailable",
            "current" if events_usable else "unavailable",
            latest_evt_ts,
            (
                f"{evt_count} official event(s) within {EVENT_RADIUS_KM:g} km in last {EVENT_LOOKBACK_HOURS}h."
                if events_usable
                else f"No active official flood/storm event within {EVENT_RADIUS_KM:g} km."
            ),
        ),
        (
            "verified_flood_incidents",
            f"Verified/reviewed flood reports within {int(INCIDENT_RADIUS_KM)} km",
            incidents_usable,
            float(inc_verified + inc_corroborated + inc_under_review) if incidents_usable else 0.0,
            "reports",
            min(1.0, inc_signal / SATURATION_INCIDENT_SIGNAL) if incidents_usable else 0.0,
            WEIGHT_VERIFIED_INCIDENTS,
            "public_incident_evidence",
            "observed_incident" if incidents_usable else "unavailable",
            "current" if incidents_usable else "unavailable",
            latest_inc_ts,
            (
                f"{inc_verified} verified, {inc_corroborated} corroborated, {inc_under_review} under review within {INCIDENT_RADIUS_KM:g} km."
                if incidents_usable
                else "No verified or reviewed flood reports nearby."
            ),
        ),
        (
            "satellite_flood_extent",
            "Processed satellite surface-water observation",
            sat_usable,
            sat_raw,
            "water_fraction",
            sat_norm,
            WEIGHT_SATELLITE_EXTENT,
            (satellite.source if satellite and sat_usable else "satellite_unavailable"),
            "satellite_extent" if sat_usable else "unavailable",
            sat_freshness,
            sat_obs_at,
            sat_reason,
        ),
    ]

    usable_weight = sum(spec[6] for spec in raw_specs if spec[2])
    factors: list[FloodFactor] = []
    score_sum = 0.0
    for (
        name,
        label,
        available,
        raw_value,
        unit,
        normalized,
        nominal_weight,
        source,
        source_type,
        fresh,
        obs_ts,
        reason,
    ) in raw_specs:
        effective = (nominal_weight / usable_weight) if (available and usable_weight > 0) else 0.0
        contrib = normalized * effective if available else 0.0
        score_sum += contrib
        factors.append(
            FloodFactor(
                name=name,
                label=label,
                available=available,
                raw_value=round(raw_value, 2) if raw_value is not None else None,
                unit=unit,
                normalized_value=round(normalized, 4),
                nominal_weight=round(nominal_weight, 4),
                effective_weight=round(effective, 4),
                contribution=round(contrib, 4),
                source=source,
                source_type=source_type,  # type: ignore[arg-type]
                freshness=fresh,  # type: ignore[arg-type]
                observation_at=obs_ts,
                reason=reason,
            )
        )

    has_active_weather = past_usable or intensity_usable or forecast_usable
    has_ground_corroboration = events_usable or incidents_usable or sat_usable

    if usable_weight < MIN_USABLE_WEIGHT_FOR_CLASSIFICATION or (not has_active_weather and not has_ground_corroboration):
        risk_score: float | None = None
        risk_level: FloodRiskLevel = "insufficient_data"
    else:
        risk_score = round(min(1.0, max(0.0, score_sum)), 4)
        if risk_score >= CRITICAL_THRESHOLD:
            risk_level = "critical"
        elif risk_score >= HIGH_THRESHOLD:
            risk_level = "high"
        elif risk_score >= MODERATE_THRESHOLD:
            risk_level = "moderate"
        else:
            risk_level = "low"

    # Independent confidence computation (completeness + freshness + corroboration, capped at 0.85 without DEM/gauges)
    if usable_weight == 0:
        confidence_score = 0.0
        confidence_level: FloodConfidenceLevel = "insufficient"
    else:
        conf = 0.65 * usable_weight
        if has_active_weather:
            conf += 0.15
        if has_ground_corroboration:
            conf += 0.10
        if weather_stale and not has_active_weather:
            conf *= 0.70
        confidence_score = round(min(0.85, max(0.05, conf)), 4)
        if confidence_score < 0.25:
            confidence_level = "insufficient"
        elif confidence_score < 0.45:
            confidence_level = "low"
        elif confidence_score < 0.70:
            confidence_level = "medium"
        else:
            confidence_level = "high"

    if has_active_weather or (sat_usable and not weather_stale) or (has_ground_corroboration and not weather_stale):
        overall_freshness: FloodFreshness = "current"
    elif weather_stale:
        overall_freshness = "stale"
    else:
        overall_freshness = "unavailable"

    obs_candidates = [ts for ts in (weather_obs_at, latest_evt_ts, latest_inc_ts, sat_obs_at) if ts is not None]
    observation_at = max(obs_candidates) if obs_candidates else None

    missing_inputs = list(STATIC_MISSING_INPUTS)
    if not past_usable:
        missing_inputs.append("recent_24h_rainfall (unavailable or stale)")
    if not intensity_usable:
        missing_inputs.append("hourly_rainfall_intensity (unavailable or stale)")
    if not forecast_usable:
        missing_inputs.append("short_term_rainfall_forecast (unavailable or stale)")
    if not sat_usable:
        missing_inputs.append("satellite_flood_extent (no current processed extent covering this point)")
    if not keyed_weather_configured:
        missing_inputs.append("external_gauge_weather_api (WEATHER_API_KEY unconfigured; Open-Meteo model context used)")

    limitations = [
        FLOOD_HEURISTIC_DISCLAIMER,
        FLOOD_CONFIDENCE_DISCLAIMER,
        FLOOD_SAFETY_DISCLAIMER,
        "Predicted risk never automatically verifies incidents or dispatches emergency alerts.",
    ]
    if weather.status == "unavailable":
        limitations.insert(0, f"Weather data unavailable ({weather.reason or 'provider_error'}); rainfall factors omitted.")
    elif weather_stale:
        limitations.insert(0, "Weather data is stale and was excluded from active risk calculation.")
    if inc_unverified > 0:
        limitations.append(
            f"{inc_unverified} unverified flood report(s) exist nearby and are excluded from risk scoring pending review."
        )

    source_identifiers: list[str] = []
    if weather.status == "available":
        source_identifiers.append(weather.provenance.provider)
    for sid in evt_source_ids:
        if sid not in source_identifiers:
            source_identifiers.append(sid)
    if incidents_usable:
        source_identifiers.append("public_incidents")
    if sat_usable and satellite is not None:
        source_identifiers.append(satellite.source)

    if risk_level == "insufficient_data":
        explanation = (
            f"Insufficient data to classify flood risk at ({lat:.4f}, {lon:.4f}): usable input coverage "
            f"was {usable_weight:.0%} without current weather or ground corroboration."
        )
    else:
        active_labels = [f.label for f in factors if f.available]
        explanation = (
            f"Estimated {risk_level} flood risk (score {risk_score:.2f}, confidence {confidence_level} "
            f"[{confidence_score:.2f}]) using {', '.join(active_labels)}. "
            f"Observed ground corroboration: {evt_count} official event(s), "
            f"{inc_verified + inc_corroborated} verified/corroborated report(s)."
        )

    threshold_status = evaluate_threshold_status(
        risk_level, risk_score, confidence_score, cfg_thresholds
    )
    resolved_area_key = area_key_for(lat, lon)
    resolved_name = area_name.strip() if area_name and area_name.strip() else f"Monitoring cell ({lat:.3f}, {lon:.3f})"

    return FloodRiskAssessment(
        id=str(uuid4()),
        area_key=resolved_area_key,
        area_name=resolved_name,
        latitude=lat,
        longitude=lon,
        geometry=geometry_override if geometry_override is not None else monitoring_cell_geometry(lat, lon),
        geometry_kind="satellite_extent" if is_extent_polygon else "monitoring_cell",
        is_extent_polygon=is_extent_polygon,
        risk_level=risk_level,
        risk_score=risk_score,
        confidence_score=confidence_score,
        confidence_level=confidence_level,
        observation_at=observation_at,
        calculated_at=now_utc,
        freshness=overall_freshness,
        method_version=FLOOD_METHOD_VERSION,
        source_identifiers=source_identifiers,
        weather_inputs=FloodWeatherInputs(
            status=weather.status,
            freshness=weather.freshness,
            provider=weather.provenance.provider,
            observation_at=weather_obs_at,
            retrieved_at=ensure_utc(weather.retrieved_at),
            forecast_window_start=ensure_utc(weather.forecast.start) if weather.forecast else None,
            forecast_window_end=ensure_utc(weather.forecast.end) if weather.forecast else None,
            current_precipitation_mm=current_precip_mm,
            recent_24h_precipitation_mm=recent_24h_mm,
            peak_hourly_intensity_mmh=intensity_mmh,
            forecast_6h_precipitation_mm=forecast_6h_mm,
            forecast_12h_precipitation_mm=forecast_12h_mm,
            forecast_max_probability_percent=(
                weather.forecast.max_probability_percent if weather.forecast else None
            ),
            temperature_c=weather.current.temperature_c if weather.current else None,
            relative_humidity_percent=(
                weather.current.relative_humidity_percent if weather.current else None
            ),
            weather_code=weather.current.weather_code if weather.current else None,
            cache_status=weather.cache.status if weather.cache else None,
            external_keyed_provider_status=(
                "configured_not_implemented" if keyed_weather_configured else "unconfigured"
            ),
        ),
        observed_evidence=FloodObservedEvidence(
            official_events_count=evt_count,
            official_flood_events_count=flood_evt_count,
            verified_incidents_count=inc_verified,
            corroborated_incidents_count=inc_corroborated,
            under_review_incidents_count=inc_under_review,
            unverified_incidents_count=inc_unverified,
            satellite_extents_count=1 if sat_usable else 0,
            nearest_event_km=nearest_evt_km,
            nearest_incident_km=nearest_inc_km,
            latest_observed_at=max(
                [ts for ts in (latest_evt_ts, latest_inc_ts, sat_obs_at) if ts is not None],
                default=None,
            ),
            event_source_identifiers=evt_source_ids,
        ),
        contributing_factors=factors,
        missing_inputs=missing_inputs,
        limitations=limitations,
        explanation=explanation,
        alert_threshold_status=threshold_status,
        is_demo=bool(weather.provenance.is_demo or inc_is_demo or (satellite.is_demo if sat_usable and satellite else False)),
        persisted=False,
    )
