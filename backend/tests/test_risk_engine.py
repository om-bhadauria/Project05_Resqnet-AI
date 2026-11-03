from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.incidents.schemas import (
    EstimatedRisk,
    IncidentCategory,
    ObservedIncidentStatus,
    PublicIncidentLocation,
    PublicIncidentResponse,
    PublicLocationPrecision,
    VerificationStatus,
)
from app.risk_engine.service import (
    INCIDENT_LOOKBACK_MINUTES,
    INCIDENT_RADIUS_KM,
    IncidentEvidence,
    assess_point_risk,
    build_incident_evidence,
    haversine_km,
)
from app.weather.schemas import (
    WeatherContext,
    WeatherCurrent,
    WeatherForecast,
    WeatherLocation,
    WeatherProvenance,
)


NOW = datetime(2026, 10, 27, 8, 0, tzinfo=timezone.utc)
POINT = (12.975, 77.598)


def make_weather(
    *,
    status: str = "available",
    freshness: str = "current",
    precipitation_mm: float = 0.0,
    forecast_mm: float | None = None,
    provider: str = "open_meteo",
    is_demo: bool = False,
) -> WeatherContext:
    available = status == "available"
    return WeatherContext(
        status=status,  # type: ignore[arg-type]
        reason=None if available else "provider_error",
        message="Weather context is available." if available else "Weather provider is unreachable.",
        location=WeatherLocation(latitude=POINT[0], longitude=POINT[1]),
        current=(
            WeatherCurrent(
                time=NOW - timedelta(minutes=5),
                precipitation_mm=precipitation_mm,
                rain_mm=precipitation_mm,
                showers_mm=0.0,
                note="Provider model current conditions; not a rain-gauge observation.",
            )
            if available
            else None
        ),
        forecast=(
            WeatherForecast(
                start=NOW,
                end=NOW + timedelta(hours=6),
                precipitation_sum_mm=forecast_mm,
                max_probability_percent=40,
                note="Provider model forecast; not an observed rainfall measurement.",
            )
            if available and forecast_mm is not None
            else None
        ),
        retrieved_at=NOW,
        freshness=freshness,  # type: ignore[arg-type]
        stale_after_minutes=60,
        provenance=WeatherProvenance(
            provider=provider,
            provider_url="https://weather.test/",
            attribution="Weather data by test provider",
            license="test",
            is_demo=is_demo,
        ),
        limitations=["Weather context does not confirm flooding."],
    )


def make_public_incident(
    index: int,
    *,
    status: VerificationStatus,
    latitude: float,
    longitude: float,
    reported_at: datetime,
    observed_at: datetime | None = None,
    is_demo: bool = True,
) -> PublicIncidentResponse:
    return PublicIncidentResponse(
        id=UUID(f"10000000-0000-4000-8000-{index:012d}"),
        category=IncidentCategory.flood,
        summary="Approximate area - report",
        location=PublicIncidentLocation(
            label="Approximate area",
            latitude=latitude,
            longitude=longitude,
            precision=PublicLocationPrecision.approximate,
            precision_meters=110,
        ),
        observed_at=observed_at or reported_at,
        reported_at=reported_at,
        observed_status=ObservedIncidentStatus.reported,
        estimated_risk=EstimatedRisk.unknown,
        verification_status=status,
        is_demo=is_demo,
        data_classification="demo" if is_demo else "operational",
    )


def factor_by_name(feature, name: str):
    return next(factor for factor in feature.properties.factors if factor.name == name)


def test_current_rainfall_only_is_lower_but_explainable() -> None:
    feature = assess_point_risk(
        *POINT,
        weather=make_weather(precipitation_mm=1.0),
        evidence=IncidentEvidence(),
        now=NOW,
    )
    props = feature.properties

    assert props.risk_level == "lower"
    assert props.score == pytest.approx(0.1)
    assert props.confidence == "low"
    assert props.freshness == "current"
    assert props.depth_estimate_cm is None
    assert props.is_demo is True
    assert props.method_version == "flood-rules-v0.1"

    current = factor_by_name(feature, "current_rainfall")
    assert current.available is True
    assert current.raw_value == pytest.approx(1.0)
    assert current.unit == "mm"
    assert current.normalized_value == pytest.approx(0.1)
    assert current.weight == pytest.approx(1.0)
    assert current.contribution == pytest.approx(0.1)
    assert factor_by_name(feature, "forecast_rainfall").available is False
    assert factor_by_name(feature, "incident_evidence").available is False
    assert "does not mean the area is safe" in props.uncertainty_note


def test_weighted_contributions_from_all_three_sources_sum_to_score() -> None:
    feature = assess_point_risk(
        *POINT,
        weather=make_weather(precipitation_mm=5.0, forecast_mm=15.0),
        evidence=IncidentEvidence(verified=1, demo_count=1),
        now=NOW,
    )
    props = feature.properties

    assert props.risk_level == "high"
    assert props.score == pytest.approx(0.675)
    assert props.confidence == "medium"
    assert props.freshness == "current"

    contributions = {factor.name: factor.contribution for factor in props.factors}
    assert contributions == pytest.approx(
        {"current_rainfall": 0.2, "forecast_rainfall": 0.125, "incident_evidence": 0.35}
    )
    assert sum(contributions.values()) == pytest.approx(props.score)
    assert props.inputs is not None
    assert props.inputs.incident_count == 1
    assert props.inputs.weather_status == "available"
    assert props.inputs.demo_inputs is True


def test_no_usable_inputs_returns_unknown_never_lower() -> None:
    feature = assess_point_risk(
        *POINT,
        weather=make_weather(status="unavailable", freshness="unavailable"),
        evidence=IncidentEvidence(unverified=2),
        now=NOW,
    )
    props = feature.properties

    assert props.risk_level == "unknown"
    assert props.risk_level != "lower"
    assert props.score == 0.0
    assert props.confidence == "low"
    assert props.freshness == "unavailable"
    assert all(factor.available is False for factor in props.factors)
    assert all(factor.contribution == 0.0 for factor in props.factors)
    assert props.inputs is not None
    assert props.inputs.incident_count == 0
    assert props.inputs.unverified_incident_count == 2
    assert "risk is unknown, not low" in props.uncertainty_note


def test_stale_weather_is_excluded_and_incident_evidence_is_renormalized() -> None:
    feature = assess_point_risk(
        *POINT,
        weather=make_weather(
            freshness="stale",
            precipitation_mm=50.0,
            forecast_mm=100.0,
        ),
        evidence=IncidentEvidence(corroborated=1),
        now=NOW,
    )
    props = feature.properties

    assert props.risk_level == "elevated"
    assert props.score == pytest.approx(0.6)
    assert props.freshness == "stale"
    assert props.confidence == "low"

    current = factor_by_name(feature, "current_rainfall")
    forecast = factor_by_name(feature, "forecast_rainfall")
    incident = factor_by_name(feature, "incident_evidence")
    assert current.available is False
    assert forecast.available is False
    assert current.raw_value == pytest.approx(50.0)
    assert current.freshness == "stale"
    assert current.contribution == 0.0
    assert incident.available is True
    assert incident.normalized_value == pytest.approx(0.6)
    assert incident.weight == pytest.approx(1.0)
    assert incident.contribution == pytest.approx(0.6)
    assert "excluded" in props.uncertainty_note


def test_incident_evidence_uses_reported_at_distance_and_eligible_statuses() -> None:
    latitude, longitude = POINT
    far_latitude = latitude + 0.03
    near_latitude = latitude + 0.001
    near_longitude = longitude + 0.001

    incidents = [
        make_public_incident(
            1,
            status=VerificationStatus.verified,
            latitude=near_latitude,
            longitude=near_longitude,
            reported_at=NOW - timedelta(minutes=10),
        ),
        # Recent server report time wins even when the citizen observed time is old.
        make_public_incident(
            2,
            status=VerificationStatus.verified,
            latitude=near_latitude,
            longitude=near_longitude,
            observed_at=NOW - timedelta(hours=5),
            reported_at=NOW - timedelta(minutes=5),
        ),
        make_public_incident(
            3,
            status=VerificationStatus.corroborated,
            latitude=far_latitude,
            longitude=longitude,
            reported_at=NOW - timedelta(minutes=10),
        ),
        # Old server report time is excluded even when the citizen observed time is recent.
        make_public_incident(
            4,
            status=VerificationStatus.under_review,
            latitude=near_latitude,
            longitude=near_longitude,
            observed_at=NOW - timedelta(minutes=2),
            reported_at=NOW - timedelta(hours=4),
        ),
        make_public_incident(
            5,
            status=VerificationStatus.unverified,
            latitude=near_latitude,
            longitude=near_longitude,
            reported_at=NOW - timedelta(minutes=10),
        ),
        # Defense in depth: the public projection forbids rejected records, and the
        # evidence builder still skips one if it ever receives it.
        make_public_incident(
            6,
            status=VerificationStatus.verified,
            latitude=near_latitude,
            longitude=near_longitude,
            reported_at=NOW - timedelta(minutes=10),
        ).model_copy(update={"verification_status": VerificationStatus.rejected}),
    ]

    evidence = build_incident_evidence(incidents, latitude, longitude, NOW)

    assert evidence.verified == 2
    assert evidence.corroborated == 0
    assert evidence.under_review == 0
    assert evidence.unverified == 1
    assert evidence.eligible_total == 2
    assert evidence.demo_count == 2


def test_incident_radius_and_lookback_constants_are_documented_values() -> None:
    assert INCIDENT_RADIUS_KM == 2.0
    assert INCIDENT_LOOKBACK_MINUTES == 180
    # The privacy-reduced public points make the distance check approximate.
    assert haversine_km(12.975, 77.598, 12.975, 77.598) == 0.0
    assert haversine_km(12.975, 77.598, 12.993, 77.598) == pytest.approx(2.0, abs=0.01)
