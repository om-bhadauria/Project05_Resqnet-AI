"""Tests for evidence-backed flood risk intelligence (v0.2) and dynamic AOI querying."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.models import (
    Base,
    SatelliteFloodExtentModel,
    new_id,
)
from app.incidents.schemas import VerificationStatus
from app.risk_engine.schemas import (
    RiskAssessmentFeature,
    RiskAssessmentFeatureCollection,
)
from app.risk_engine.service import (
    IncidentEvidence,
    SatelliteRiskEvidence,
    assess_point_risk,
    get_risk_assessments,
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
    precipitation_mm: float = 5.0,
    forecast_mm: float = 15.0,
    status: str = "available",
    freshness: str = "current",
) -> WeatherContext:
    available = status == "available"
    return WeatherContext(
        status=status,  # type: ignore[arg-type]
        reason=None,
        message="Available",
        location=WeatherLocation(latitude=POINT[0], longitude=POINT[1]),
        current=(
            WeatherCurrent(
                time=NOW - timedelta(minutes=5),
                precipitation_mm=precipitation_mm,
                rain_mm=precipitation_mm,
                showers_mm=0.0,
                note="Test weather observation",
            )
            if available
            else None
        ),
        forecast=(
            WeatherForecast(
                start=NOW,
                end=NOW + timedelta(hours=6),
                precipitation_sum_mm=forecast_mm,
                note="Test forecast observation",
            )
            if available
            else None
        ),
        retrieved_at=NOW,
        freshness=freshness,  # type: ignore[arg-type]
        stale_after_minutes=60,
        limitations=[],
        provenance=WeatherProvenance(
            provider="open_meteo",
            provider_url="https://weather.test/",
            attribution="Weather data test",
            license="test",
            is_demo=False,
        ),
    )


def test_assess_point_risk_with_satellite_evidence_computes_v02_model() -> None:
    # 4-factor multi-sensor evaluation:
    # rainfall=0.30, forecast=0.20, incident=0.25, satellite=0.25
    weather = make_weather(precipitation_mm=5.0, forecast_mm=15.0)  # half saturated: current=0.5, forecast=0.5
    evidence = IncidentEvidence(verified=1)  # saturated: normalized=1.0
    sat_evidence = SatelliteRiskEvidence(
        available=True,
        flood_detected=True,
        sensor="Sentinel-1 SAR",
        observed_at=NOW - timedelta(hours=2),
        water_fraction=1.0,  # saturated: normalized=1.0
        source="sar-change-v0.2",
        confidence="high",
    )

    feature = assess_point_risk(
        *POINT,
        weather=weather,
        evidence=evidence,
        now=NOW,
        satellite=sat_evidence,
    )
    props = feature.properties

    assert props.method_version == "flood-rules-v0.2-evidence-backed"
    assert props.risk_level == "high"
    assert props.confidence == "high"
    assert len(props.factors) == 4

    factors_by_name = {f.name: f for f in props.factors}
    assert "satellite_flood_observation" in factors_by_name
    sat_factor = factors_by_name["satellite_flood_observation"]
    assert sat_factor.available is True
    assert sat_factor.normalized_value == 1.0
    assert sat_factor.contribution == pytest.approx(0.25)

    # Score calculation:
    # current: 0.5 * 0.30 = 0.15
    # forecast: 0.5 * 0.20 = 0.10
    # incident: 1.0 * 0.25 = 0.25
    # satellite: 1.0 * 0.25 = 0.25
    # Total = 0.75
    assert props.score == pytest.approx(0.75)
    assert "Ground surface inundation confirmed by satellite observation" in props.uncertainty_note


def test_assess_point_risk_when_satellite_unavailable_redistributes_weights() -> None:
    weather = make_weather(precipitation_mm=5.0, forecast_mm=15.0)
    evidence = IncidentEvidence(verified=1)
    sat_evidence = SatelliteRiskEvidence(
        available=False,
        flood_detected=False,
    )

    feature = assess_point_risk(
        *POINT,
        weather=weather,
        evidence=evidence,
        now=NOW,
        satellite=sat_evidence,
    )
    props = feature.properties

    assert props.method_version == "flood-rules-v0.2-evidence-backed"
    factors_by_name = {f.name: f for f in props.factors}
    sat_factor = factors_by_name["satellite_flood_observation"]
    assert sat_factor.available is False
    assert sat_factor.contribution == 0.0

    # Usable weight = 0.30 + 0.20 + 0.25 = 0.75
    # Effective weights scale up to 1.0
    assert sum(f.weight for f in props.factors if f.available) == pytest.approx(1.0)
    assert sum(f.contribution for f in props.factors) == pytest.approx(props.score, abs=1e-3)
    assert "excluded from score" in props.uncertainty_note


def test_get_risk_assessments_dynamic_database_query() -> None:
    db_engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(db_engine)
    session = Session(db_engine)

    # Insert a genuine satellite flood extent polygon in Assam Brahmaputra Reach
    # [91.70, 26.15] - [91.80, 26.20]
    extent = SatelliteFloodExtentModel(
        id=new_id(),
        organization_id="org-test",
        result_id="res-test",
        geometry={
            "type": "Polygon",
            "coordinates": [[
                [91.70, 26.15],
                [91.80, 26.15],
                [91.80, 26.20],
                [91.70, 26.20],
                [91.70, 26.15],
            ]],
        },
        area_km2=12.5,
        method_version="sar-change-v0.2",
        confidence="high",
        is_demo=False,
        created_at=NOW,
    )
    session.add(extent)
    session.commit()

    # Query bounding box covering Assam
    assam_bbox = (91.65, 26.10, 91.85, 26.25)
    coll = get_risk_assessments(bounds=assam_bbox, session=session, include_demo=False)

    assert isinstance(coll, RiskAssessmentFeatureCollection)
    assert len(coll.features) == 1
    feat = coll.features[0]
    assert feat.properties.source == "satellite_observation"
    assert feat.properties.method_version == "sar-change-v0.2"
    assert feat.properties.is_demo is False
    assert feat.properties.risk_level == "high"

    # Query bounding box far away with no data (e.g. Pacific Ocean)
    empty_bbox = (150.0, -10.0, 155.0, -5.0)
    empty_coll = get_risk_assessments(bounds=empty_bbox, session=session, include_demo=False)
    # Must return empty features list, never fabricating demo polygons
    assert len(empty_coll.features) == 0


def test_assess_point_risk_stale_satellite_evidence_excluded() -> None:
    """Verify that satellite observations older than 72 hours are excluded as stale."""
    weather = make_weather(precipitation_mm=5.0, forecast_mm=15.0)
    evidence = IncidentEvidence(verified=1)
    # Observation is 80 hours old (> 72 hours)
    stale_satellite = SatelliteRiskEvidence(
        available=True,
        flood_detected=True,
        sensor="Sentinel-1 SAR",
        observed_at=NOW - timedelta(hours=80),
        water_fraction=1.0,
        source="sar-change-v0.2",
    )

    feature = assess_point_risk(
        *POINT,
        weather=weather,
        evidence=evidence,
        now=NOW,
        satellite=stale_satellite,
    )
    props = feature.properties
    factors_by_name = {f.name: f for f in props.factors}
    sat_factor = factors_by_name["satellite_flood_observation"]

    assert sat_factor.available is False
    assert sat_factor.freshness == "stale"
    assert sat_factor.contribution == 0.0
    # Must explicitly state staleness in uncertainty note
    assert "older than 72 hours" in props.uncertainty_note


def test_assess_point_risk_unverified_incidents_never_increase_score() -> None:
    """Verify that unverified citizen reports never increase risk score or count as eligible."""
    weather = make_weather(precipitation_mm=5.0, forecast_mm=15.0)
    # Baseline with 0 incidents
    feat_base = assess_point_risk(*POINT, weather=weather, evidence=IncidentEvidence(), now=NOW)
    # Add 10 unverified reports
    feat_unverified = assess_point_risk(
        *POINT,
        weather=weather,
        evidence=IncidentEvidence(unverified=10),
        now=NOW,
    )

    assert feat_base.properties.score == feat_unverified.properties.score
    assert feat_unverified.properties.factors[2].available is False
    assert "10 unverified report(s) were excluded" in feat_unverified.properties.uncertainty_note


def test_assess_point_risk_invalid_coordinates_raises() -> None:
    """Verify ValueError when coordinates are non-finite or out of range."""
    weather = make_weather()
    evidence = IncidentEvidence()

    with pytest.raises(ValueError, match="finite"):
        assess_point_risk(float("nan"), 77.0, weather, evidence, NOW)

    with pytest.raises(ValueError, match="out of WGS84 range"):
        assess_point_risk(95.0, 77.0, weather, evidence, NOW)

    with pytest.raises(ValueError, match="out of WGS84 range"):
        assess_point_risk(12.0, 200.0, weather, evidence, NOW)

