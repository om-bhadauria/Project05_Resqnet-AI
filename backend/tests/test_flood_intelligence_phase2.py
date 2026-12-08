"""Comprehensive tests for Phase 2 Flood Intelligence backend (local disposable DBs only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import inspect

from app.auth.security import hash_password
from app.core.config import Settings
from app.core.database import Database
from app.core.models import (
    Base,
    DataSourceModel,
    DisasterEventModel,
    EventSourceRecordModel,
    IncidentModel,
    OrganizationModel,
    SatelliteAoiModel,
    SatelliteFloodExtentModel,
    UserModel,
)
from app.api.routes.flood import get_flood_now
from app.flood.methodology import (
    FLOOD_METHOD_VERSION,
    ThresholdConfig,
    assess_flood_risk,
)
from app.main import create_app
from app.weather.provider import (
    OPEN_METEO_ATTRIBUTION,
    OPEN_METEO_LICENSE,
    OPEN_METEO_PROVIDER,
    OPEN_METEO_PROVIDER_URL,
    OpenMeteoProvider,
    WeatherMalformedResponse,
    WeatherTimeout,
)
from app.weather.schemas import (
    WeatherContext,
    WeatherCurrent,
    WeatherForecast,
    WeatherLocation,
    WeatherProvenance,
    WeatherRecentRainfall,
)
from app.weather.service import WeatherService


NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat().replace("+00:00", "Z")


def _weather_context(
    *,
    status: str = "available",
    freshness: str = "current",
    current_mm: float = 2.0,
    past_24h_mm: float | None = 12.0,
    peak_mmh: float | None = 4.0,
    forecast_6h_mm: float | None = 6.0,
    forecast_12h_mm: float | None = 10.0,
    obs_age_minutes: int = 10,
) -> WeatherContext:
    obs_at = NOW - timedelta(minutes=obs_age_minutes)
    provenance = WeatherProvenance(
        provider=OPEN_METEO_PROVIDER,
        provider_url=OPEN_METEO_PROVIDER_URL,
        attribution=OPEN_METEO_ATTRIBUTION,
        license=OPEN_METEO_LICENSE,
    )
    if status == "unavailable":
        return WeatherContext(
            status="unavailable",
            reason="timeout",
            message="Weather timed out.",
            location=WeatherLocation(latitude=12.97, longitude=77.59),
            retrieved_at=NOW,
            freshness="unavailable",
            stale_after_minutes=60,
            provenance=provenance,
            limitations=["Unavailable"],
        )

    recent = (
        WeatherRecentRainfall(
            start=obs_at - timedelta(hours=24),
            end=obs_at,
            hours_count=24,
            precipitation_sum_mm=past_24h_mm,
            max_hourly_mmh=peak_mmh,
            average_humidity_percent=82.0,
            note="Trailing 24h model rainfall.",
        )
        if past_24h_mm is not None
        else None
    )
    forecast = (
        WeatherForecast(
            start=obs_at,
            end=obs_at + timedelta(hours=6),
            precipitation_sum_mm=forecast_6h_mm,
            precipitation_12h_mm=forecast_12h_mm,
            max_hourly_mmh=round(forecast_6h_mm / 3, 2),
            horizon_hours=12,
            max_probability_percent=75.0,
            note="Forecast rainfall.",
        )
        if forecast_6h_mm is not None
        else None
    )
    return WeatherContext(
        status="available",
        message="Weather available",
        location=WeatherLocation(latitude=12.97, longitude=77.59),
        current=WeatherCurrent(
            time=obs_at,
            precipitation_mm=current_mm,
            temperature_c=24.0,
            relative_humidity_percent=88.0,
            wind_speed_kmh=14.0,
            note="Current model rainfall.",
        ),
        recent_rainfall=recent,
        forecast=forecast,
        max_hourly_intensity_mmh=peak_mmh,
        retrieved_at=NOW,
        freshness=freshness,  # type: ignore[arg-type]
        stale_after_minutes=60,
        provenance=provenance,
        limitations=["Model context"],
    )


def _setup_app(tmp_path: Path, *, weather_provider: str = "disabled", run_migrate: bool = True):
    db_path = tmp_path / "flood_test.db"
    settings = Settings(
        app_name="RESQNET Flood Test API",
        environment="development",
        database_url=f"sqlite:///{db_path.as_posix()}",
        token_secret="flood-phase2-test-secret-0123456789abcdef",
        token_ttl_minutes=60,
        cors_origins=("http://localhost:5173",),
        seed_demo_data=False,
        demo_password="",
        demo_auto_login=False,
        weather_provider=weather_provider,
        storage_enabled=False,
        storage_root=(tmp_path / "storage").as_posix(),
        rate_limit_enabled=True,
        rate_limit_flood_assess_requests=3,
    )
    app = create_app(settings)
    if run_migrate:
        Base.metadata.create_all(bind=app.state.database.engine)
    return app


def _seed_users(app):
    with app.state.database.transaction() as session:
        org = OrganizationModel(name="RESQNET Flood Test Org", is_demo=False)
        session.add(org)
        session.flush()
        op = UserModel(
            organization_id=org.id,
            email="op@flood.test",
            password_hash=hash_password("Operator!2026"),
            role="rescue_operator",
            is_active=True,
        )
        ver = UserModel(
            organization_id=org.id,
            email="verifier@flood.test",
            password_hash=hash_password("Verifier!2026"),
            role="verifier",
            is_active=True,
        )
        cit = UserModel(
            organization_id=org.id,
            email="citizen@flood.test",
            password_hash=hash_password("Citizen!2026"),
            role="citizen",
            is_active=True,
        )
        session.add_all([op, ver, cit])
        session.flush()
        return org.id, op.id, ver.id, cit.id


def _token(client: TestClient, email: str, password: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


# ---------------------------------------------------------------------------
# 1. Weather & Rainfall Intelligence tests (24h accumulation + validation)
# ---------------------------------------------------------------------------


def test_open_meteo_parses_past_24h_accumulation_distinct_from_forecast() -> None:
    times = [_iso(NOW - timedelta(hours=h)) for h in range(24, 0, -1)]
    times.extend(_iso(NOW + timedelta(hours=h)) for h in range(0, 12))
    precips = [2.5] * 24 + [5.0] * 12
    probs = [40] * 24 + [80] * 12
    humidities = [85.0] * 36

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "current": {
                    "time": _iso(NOW),
                    "precipitation": 4.2,
                    "temperature_2m": 25.5,
                    "relative_humidity_2m": 91.0,
                },
                "hourly": {
                    "time": times,
                    "precipitation": precips,
                    "precipitation_probability": probs,
                    "relative_humidity_2m": humidities,
                },
            },
        )
    )
    provider = OpenMeteoProvider(
        "https://weather.test/forecast",
        client=httpx.Client(transport=transport),
    )
    service = WeatherService(provider, stale_after_minutes=60, now_factory=lambda: NOW)
    ctx = service.get_context(12.97, 77.59)

    assert ctx.status == "available"
    assert ctx.freshness == "current"
    assert ctx.current is not None and ctx.current.precipitation_mm == 4.2
    assert ctx.recent_rainfall is not None
    assert ctx.recent_rainfall.hours_count == 24
    assert ctx.recent_rainfall.precipitation_sum_mm == 60.0  # 24 * 2.5mm
    assert ctx.recent_rainfall.max_hourly_mmh == 2.5
    assert ctx.recent_rainfall.data_kind == "model_past_24h"
    assert ctx.forecast is not None
    assert ctx.forecast.precipitation_sum_mm == 30.0  # 6h * 5.0
    assert ctx.forecast.precipitation_12h_mm == 60.0  # 12h * 5.0
    assert ctx.max_hourly_intensity_mmh == 4.2  # max(current 4.2, past 2.5)


def test_open_meteo_rejects_negative_and_invalid_timestamps() -> None:
    bad_transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={
                "current": {"time": _iso(NOW), "precipitation": -1.5},
                "hourly": {"time": [], "precipitation": []},
            },
        )
    )
    provider = OpenMeteoProvider(
        "https://weather.test/forecast",
        client=httpx.Client(transport=bad_transport),
    )
    with pytest.raises(WeatherMalformedResponse):
        provider.fetch(12.97, 77.59)


# ---------------------------------------------------------------------------
# 2. Deterministic Flood Risk Engine & Methodology tests
# ---------------------------------------------------------------------------


def test_risk_classification_boundaries_and_reproducibility() -> None:
    low_res = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Low Zone",
        weather=_weather_context(current_mm=0.0, past_24h_mm=2.0, peak_mmh=0.5, forecast_6h_mm=1.0, forecast_12h_mm=1.0),
        events=[],
        incidents=[],
        now=NOW,
    )
    assert low_res.risk_level == "low"
    assert low_res.risk_score is not None and 0.0 <= low_res.risk_score < 0.25
    assert low_res.method_version == FLOOD_METHOD_VERSION
    assert any("not mean an area is safe" in lim.lower() for lim in low_res.limitations)

    crit_res = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Critical Zone",
        weather=_weather_context(current_mm=24.0, past_24h_mm=95.0, peak_mmh=24.0, forecast_6h_mm=30.0, forecast_12h_mm=48.0),
        events=[],
        incidents=[],
        now=NOW,
    )
    assert crit_res.risk_level == "critical"
    assert crit_res.risk_score is not None and crit_res.risk_score >= 0.75
    assert crit_res.alert_threshold_status == "critical_threshold_crossed"

    # Reproducibility check
    crit_repeat = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Critical Zone",
        weather=_weather_context(current_mm=24.0, past_24h_mm=95.0, peak_mmh=24.0, forecast_6h_mm=30.0, forecast_12h_mm=48.0),
        events=[],
        incidents=[],
        now=NOW,
    )
    assert crit_res.risk_score == crit_repeat.risk_score
    assert crit_res.confidence_score == crit_repeat.confidence_score
    assert crit_res.risk_level == crit_repeat.risk_level


def test_missing_and_stale_weather_produce_insufficient_data_without_fabrication() -> None:
    unavail = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name=None,
        weather=_weather_context(status="unavailable"),
        events=[],
        incidents=[],
        now=NOW,
    )
    assert unavail.risk_level == "insufficient_data"
    assert unavail.risk_score is None
    assert unavail.confidence_level == "insufficient"
    assert unavail.observation_at is None
    assert any("terrain_elevation_dem" in m for m in unavail.missing_inputs)

    stale = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Stale Point",
        weather=_weather_context(freshness="stale", current_mm=15.0, past_24h_mm=80.0, peak_mmh=15.0),
        events=[],
        incidents=[],
        now=NOW,
    )
    assert stale.risk_level == "insufficient_data"
    assert stale.risk_score is None
    assert stale.freshness == "stale"
    assert any("stale" in lim.lower() for lim in stale.limitations)


def test_unverified_incidents_do_not_inflate_score_while_verified_incidents_contribute() -> None:
    from app.incidents.schemas import PublicIncidentLocation, PublicIncidentResponse, VerificationStatus

    unverified_inc = PublicIncidentResponse(
        id="00000000-0000-0000-0000-000000000001",
        category="flood",
        summary="Unverified report",
        location=PublicIncidentLocation(label="Cell", latitude=12.97, longitude=77.59, precision="coarse", precision_meters=1100),
        observed_at=NOW - timedelta(minutes=30),
        reported_at=NOW - timedelta(minutes=20),
        observed_status="reported",
        estimated_risk="unknown",
        verification_status=VerificationStatus.unverified,
        is_demo=False,
        data_classification="operational",
    )
    verified_inc = unverified_inc.model_copy(
        update={
            "id": "00000000-0000-0000-0000-000000000002",
            "verification_status": VerificationStatus.verified,
        }
    )

    weather = _weather_context(current_mm=5.0, past_24h_mm=30.0, peak_mmh=6.0, forecast_6h_mm=10.0, forecast_12h_mm=15.0)
    with_unverified = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Area A",
        weather=weather,
        events=[],
        incidents=[unverified_inc],
        now=NOW,
    )
    with_verified = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Area A",
        weather=weather,
        events=[],
        incidents=[verified_inc],
        now=NOW,
    )
    assert with_unverified.observed_evidence.unverified_incidents_count == 1
    assert with_unverified.observed_evidence.verified_incidents_count == 0
    assert with_verified.observed_evidence.verified_incidents_count == 1
    assert (with_verified.risk_score or 0.0) > (with_unverified.risk_score or 0.0)


# ---------------------------------------------------------------------------
# 3. API, Auth, Rate Limit, Persistence & Alert Evaluation tests
# ---------------------------------------------------------------------------


def test_flood_api_end_to_end_persistence_rbac_and_alert_fencing(tmp_path: Path) -> None:
    app = _setup_app(tmp_path, weather_provider="disabled")
    org_id, op_id, ver_id, cit_id = _seed_users(app)

    with app.state.database.transaction() as session:
        src = DataSourceModel(
            id="gdacs",
            name="GDACS",
            category="official_agency",
            data_format="GeoJSON FeatureCollection / RSS 2.0 XML",
            geographic_coverage="Global",
            expected_update_interval_minutes=60,
            attribution="GDACS",
            enabled=True,
        )
        session.add(src)
        session.flush()
        evt = DisasterEventModel(
            hazard_category="flood",
            title="Flood in Kosi Basin",
            location_label="Bihar, India",
            latitude=25.59,
            longitude=85.14,
            occurrence_at=NOW - timedelta(hours=2),
            first_detected_at=NOW - timedelta(hours=1),
            last_updated_at=NOW - timedelta(hours=1),
        )
        session.add(evt)
        session.flush()
        session.add(
            EventSourceRecordModel(
                event_id=evt.id,
                source_id="gdacs",
                external_event_id="GDACS_FL_1",
                ingested_at=NOW - timedelta(hours=1),
                is_primary=True,
            )
        )
        unverified_inc = IncidentModel(
            organization_id=org_id,
            reporter_user_id=cit_id,
            category="flood",
            description="Street flooded",
            location_label="Patna",
            latitude=25.59,
            longitude=85.14,
            observed_at=NOW - timedelta(minutes=25),
            reported_at=NOW - timedelta(minutes=20),
            observed_status="reported",
            estimated_risk="unknown",
            verification_status="unverified",
            source="citizen_app",
            is_demo=False,
        )
        verified_inc = IncidentModel(
            organization_id=org_id,
            reporter_user_id=cit_id,
            category="urban_waterlogging",
            description="Underpass submerged",
            location_label="Patna Central",
            latitude=25.59,
            longitude=85.14,
            observed_at=NOW - timedelta(minutes=15),
            reported_at=NOW - timedelta(minutes=10),
            observed_status="active",
            estimated_risk="unknown",
            verification_status="verified",
            source="citizen_app",
            is_demo=False,
        )
        session.add_all([unverified_inc, verified_inc])
        session.flush()
        unverified_id = unverified_inc.id
        verified_id = verified_inc.id

    # Swap weather service to deterministic active provider for API test
    class StubWeatherProvider:
        def fetch(self, latitude: float, longitude: float):
            raise WeatherTimeout("Simulated provider timeout")

    app.state.weather_service = WeatherService(
        StubWeatherProvider(), stale_after_minutes=60, now_factory=lambda: NOW
    )
    app.dependency_overrides[get_flood_now] = lambda: NOW

    try:
        with TestClient(app) as client:
            # Public overview, zones, sources work without auth
            ov = client.get("/api/v1/flood/overview")
            assert ov.status_code == 200
            ov_data = ov.json()["data"]
            assert ov_data["official_flood_events_total"] == 1
            assert ov_data["verified_flood_incidents_total"] == 1
            assert ov_data["unverified_flood_incidents_total"] == 1
            assert ov_data["satellite_extent_available"] is False

            zones = client.get("/api/v1/flood/zones?bbox=84.0,24.0,86.0,26.0")
            assert zones.status_code == 200
            assert len(zones.json()["data"]) == 1
            assert zones.json()["data"][0]["is_extent_polygon"] is False

            bad_bbox = client.get("/api/v1/flood/zones?bbox=not-a-bbox")
            assert bad_bbox.status_code == 422

            # Antimeridian crossing bbox check works
            anti = client.get("/api/v1/flood/zones?bbox=170,-50,-170,50")
            assert anti.status_code == 200

            # Weather provider timeout degrades confidence honestly without 500
            assessed = client.get("/api/v1/flood/assess?latitude=25.59&longitude=85.14")
            assert assessed.status_code == 200
            assessed_data = assessed.json()["data"]
            assert assessed_data["weather_inputs"]["status"] == "unavailable"
            assert assessed_data["confidence_level"] == "low"
            assert assessed_data["alert_threshold_status"] == "suppressed_low_confidence"

            # Rate limit kicks in after 3 flood assess calls
            client.get("/api/v1/flood/assess?latitude=25.59&longitude=85.14")
            client.get("/api/v1/flood/assess?latitude=25.59&longitude=85.14")
            throttled = client.get("/api/v1/flood/assess?latitude=25.59&longitude=85.14")
            assert throttled.status_code == 429

            # Auth gates on POST /assessments and POST /alerts/evaluate
            assert client.post("/api/v1/flood/assessments", json={"latitude": 25.59, "longitude": 85.14}).status_code == 401
            cit_hdr = _token(client, "citizen@flood.test", "Citizen!2026")
            op_hdr = _token(client, "op@flood.test", "Operator!2026")
            ver_hdr = _token(client, "verifier@flood.test", "Verifier!2026")

            assert client.post("/api/v1/flood/assessments", json={"latitude": 25.59, "longitude": 85.14}, headers=cit_hdr).status_code == 403
            created = client.post(
                "/api/v1/flood/assessments",
                json={"latitude": 25.59, "longitude": 85.14, "area_name": "Kosi Cell"},
                headers=ver_hdr,
            )
            assert created.status_code == 201
            saved = created.json()["data"]
            assert saved["persisted"] is True
            area_key = saved["area_key"]

            hist = client.get(f"/api/v1/flood/assessments/{area_key}/history")
            assert hist.status_code == 200
            assert hist.json()["meta"]["total"] == 1

            # Verifier and citizen cannot evaluate operational flood alerts
            assert (
                client.post(
                    "/api/v1/flood/alerts/evaluate",
                    json={"latitude": 25.59, "longitude": 85.14, "reason": "Test check"},
                    headers=ver_hdr,
                ).status_code
                == 403
            )

            # Switch weather to heavy rain to cross high/critical threshold & verify draft gating
            app.state.weather_service = WeatherService(
                type(
                    "HeavyWeather",
                    (),
                    {
                        "fetch": lambda _self, _lat, _lon: OpenMeteoProvider("https://x")._parse_response(
                            httpx.Response(
                                200,
                                json={
                                    "current": {"time": _iso(NOW), "precipitation": 25.0},
                                    "hourly": {
                                        "time": [_iso(NOW - timedelta(hours=h)) for h in range(24, 0, -1)]
                                        + [_iso(NOW + timedelta(hours=h)) for h in range(0, 6)],
                                        "precipitation": [4.0] * 24 + [8.0] * 6,
                                    },
                                },
                            )
                        )
                    },
                )(),
                stale_after_minutes=60,
                now_factory=lambda: NOW,
            )

            # Unverified incident cannot anchor an operational draft alert (409 Conflict)
            bad_draft = client.post(
                "/api/v1/flood/alerts/evaluate",
                json={
                    "latitude": 25.59,
                    "longitude": 85.14,
                    "area_name": "Kosi Cell",
                    "supporting_incident_id": unverified_id,
                    "create_draft": True,
                    "reason": "Heavy rainfall near Patna",
                },
                headers=op_hdr,
            )
            assert bad_draft.status_code == 409

            # Verified incident creates draft only (auto_dispatched=False), second call deduplicates
            eval_ok = client.post(
                "/api/v1/flood/alerts/evaluate",
                json={
                    "latitude": 25.59,
                    "longitude": 85.14,
                    "area_name": "Kosi Cell",
                    "supporting_incident_id": verified_id,
                    "create_draft": True,
                    "reason": "Heavy rainfall + verified flooding near Patna",
                },
                headers=op_hdr,
            )
            assert eval_ok.status_code == 200
            ev_data = eval_ok.json()["data"]
            assert ev_data["threshold_status"] in {"high_threshold_crossed", "critical_threshold_crossed"}
            assert ev_data["draft_created"] is True
            assert ev_data["auto_dispatched"] is False
            assert ev_data["deduplicated"] is False

            eval_dup = client.post(
                "/api/v1/flood/alerts/evaluate",
                json={
                    "latitude": 25.59,
                    "longitude": 85.14,
                    "area_name": "Kosi Cell",
                    "supporting_incident_id": verified_id,
                    "create_draft": True,
                    "reason": "Repeated trigger within dedupe window",
                },
                headers=op_hdr,
            )
            assert eval_dup.status_code == 200
            assert eval_dup.json()["data"]["deduplicated"] is True
            assert eval_dup.json()["data"]["draft_created"] is False
    finally:
        app.dependency_overrides.clear()
        app.state.database.engine.dispose()


def test_missing_flood_table_degrades_gracefully_on_reads_and_503_on_write(tmp_path: Path) -> None:
    app = _setup_app(tmp_path, run_migrate=False)
    # Create tables EXCEPT flood_risk_assessments to simulate unmigrated DB
    Base.metadata.create_all(
        bind=app.state.database.engine,
        tables=[t for name, t in Base.metadata.tables.items() if name != "flood_risk_assessments"],
    )
    _seed_users(app)
    try:
        with TestClient(app) as client:
            ov = client.get("/api/v1/flood/overview")
            assert ov.status_code == 200
            assert ov.json()["data"]["persistence_available"] is False

            op_hdr = _token(client, "op@flood.test", "Operator!2026")
            write_resp = client.post(
                "/api/v1/flood/assessments",
                json={"latitude": 12.97, "longitude": 77.59},
                headers=op_hdr,
            )
            assert write_resp.status_code == 503
            assert write_resp.json()["error"]["code"] == "flood_storage_unavailable"
    finally:
        app.dependency_overrides.clear()
        app.state.database.engine.dispose()


def test_alembic_flood_migration_upgrade_and_downgrade_on_disposable_sqlite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_file = tmp_path / "alembic_flood.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("RESQNET_DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config((backend_dir / "alembic.ini").as_posix())
    cfg.set_main_option("script_location", (backend_dir / "migrations").as_posix())
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "cdc98fdc5093")
    engine = Database(db_url).engine
    try:
        assert "flood_risk_assessments" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()

    command.upgrade(cfg, "20261206_0012")
    engine = Database(db_url).engine
    try:
        assert "flood_risk_assessments" in inspect(engine).get_table_names()
    finally:
        engine.dispose()

    command.downgrade(cfg, "cdc98fdc5093")
    engine = Database(db_url).engine
    try:
        assert "flood_risk_assessments" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_flood_methodology_duplicate_exclusion_confidence_independence_and_validation() -> None:
    from app.events.schemas import (
        DisasterEventResponse,
        DuplicateInfo,
        DuplicateStatus,
        EventFreshness,
        EventLocation,
        EventSourceResponse,
        EventVerificationStatus,
    )
    from app.incidents.schemas import PublicIncidentLocation, PublicIncidentResponse, VerificationStatus

    # 1. Impossible negative or non-finite rainfall raises ValueError cleanly (even bypassing Pydantic)
    valid_base = _weather_context()
    bad_recent = valid_base.recent_rainfall.model_copy(update={"precipitation_sum_mm": -5.0})  # type: ignore[union-attr]
    bad_weather = valid_base.model_copy(update={"recent_rainfall": bad_recent})
    with pytest.raises(ValueError):
        assess_flood_risk(
            latitude=12.97,
            longitude=77.59,
            area_name="Invalid Rain",
            weather=bad_weather,
            events=[],
            incidents=[],
            now=NOW,
        )

    # 2. Duplicate/rejected official events do not artificially inflate risk score
    base_src = EventSourceResponse(
        provider_id="gdacs",
        provider_name="GDACS",
        external_event_id="E-1",
        source_url=None,
        source_severity=None,
        source_status=None,
        retrieved_at=NOW,
        source_updated_at=NOW,
        ingested_at=NOW,
        attribution=None,
        license_url=None,
        raw_reference=None,
        raw_payload_hash=None,
        attributes=None,
        is_primary=True,
    )
    primary_evt = DisasterEventResponse(
        id="11111111-1111-4000-8000-000000000001",
        hazard="severe_storm",
        hazard_label="Severe Storm",
        title="Storm Cell Alpha",
        description=None,
        location=EventLocation(label="Cell", latitude=12.97, longitude=77.59),
        geometry=None,
        occurrence_at=NOW - timedelta(hours=1),
        first_detected_at=NOW - timedelta(hours=1),
        last_updated_at=NOW - timedelta(hours=1),
        verification_status=EventVerificationStatus.unverified,
        freshness=EventFreshness.current,
        source_severity=None,
        source_status=None,
        sources=[base_src],
        duplicate=DuplicateInfo(status=DuplicateStatus.none, of_event_id=None, reason=None),
        created_at=NOW,
        updated_at=NOW,
    )
    dup_evt = primary_evt.model_copy(
        update={
            "id": "11111111-1111-4000-8000-000000000002",
            "duplicate": DuplicateInfo(
                status=DuplicateStatus.confirmed,
                of_event_id=primary_evt.id,
                reason="Same event",
            ),
        }
    )
    rejected_evt = primary_evt.model_copy(
        update={
            "id": "11111111-1111-4000-8000-000000000003",
            "verification_status": EventVerificationStatus.rejected,
        }
    )
    weather = _weather_context(current_mm=4.0, past_24h_mm=20.0, peak_mmh=5.0, forecast_6h_mm=5.0, forecast_12h_mm=8.0)
    res_single = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Single",
        weather=weather,
        events=[primary_evt],
        incidents=[],
        now=NOW,
    )
    res_with_dups = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Dups",
        weather=weather,
        events=[primary_evt, dup_evt, rejected_evt],
        incidents=[],
        now=NOW,
    )
    assert res_with_dups.risk_score == res_single.risk_score
    assert res_with_dups.observed_evidence.official_events_count == 1

    # 3. Risk level & confidence separation: zero rainfall + full corroboration -> HIGH confidence, LOW risk (< 0.25)
    zero_rain = _weather_context(current_mm=0.0, past_24h_mm=0.0, peak_mmh=0.0, forecast_6h_mm=0.0, forecast_12h_mm=0.0)
    under_review_inc = PublicIncidentResponse(
        id="00000000-0000-0000-0000-000000000010",
        category="urban_waterlogging",
        summary="Minor puddle checked",
        location=PublicIncidentLocation(label="Cell", latitude=12.97, longitude=77.59, precision="coarse", precision_meters=500),
        observed_at=NOW - timedelta(minutes=20),
        reported_at=NOW - timedelta(minutes=15),
        observed_status="triaged",
        estimated_risk="unknown",
        verification_status=VerificationStatus.under_review,
        is_demo=False,
        data_classification="operational",
    )
    low_risk_high_conf = assess_flood_risk(
        latitude=12.97,
        longitude=77.59,
        area_name="Dry With Check",
        weather=zero_rain,
        events=[primary_evt],
        incidents=[under_review_inc],
        now=NOW,
    )
    assert low_risk_high_conf.risk_level == "low"
    assert low_risk_high_conf.confidence_level == "high"
    assert low_risk_high_conf.confidence_score <= 0.85


def test_flood_rbac_cross_org_idor_and_antimeridian_pagination(tmp_path: Path) -> None:
    app = _setup_app(tmp_path, weather_provider="disabled")
    org_id, _op_id, _ver_id, _cit_id = _seed_users(app)
    with app.state.database.transaction() as session:
        other_org = OrganizationModel(name="External Flood Org", is_demo=False)
        session.add(other_org)
        session.flush()
        admin = UserModel(
            organization_id=org_id,
            email="admin@flood.test",
            password_hash=hash_password("Administrator!2026"),
            role="administrator",
            is_active=True,
        )
        other_op = UserModel(
            organization_id=other_org.id,
            email="other-op@flood.test",
            password_hash=hash_password("OtherOperator!2026"),
            role="rescue_operator",
            is_active=True,
        )
        other_inc = IncidentModel(
            organization_id=other_org.id,
            category="flood",
            description="External org flood",
            location_label="Other",
            latitude=12.97,
            longitude=77.59,
            observed_at=NOW - timedelta(minutes=10),
            reported_at=NOW - timedelta(minutes=5),
            observed_status="active",
            estimated_risk="high",
            verification_status="verified",
            source="citizen_app",
            is_demo=False,
        )
        session.add_all([admin, other_op, other_inc])
        session.flush()
        other_inc_id = other_inc.id

    class HeavyMock:
        def fetch(self, _lat: float, _lon: float):
            return OpenMeteoProvider("https://x")._parse_response(
                httpx.Response(
                    200,
                    json={
                        "current": {"time": _iso(NOW), "precipitation": 25.0},
                        "hourly": {
                            "time": [_iso(NOW - timedelta(hours=h)) for h in range(24, 0, -1)]
                            + [_iso(NOW + timedelta(hours=h)) for h in range(0, 6)],
                            "precipitation": [4.0] * 24 + [8.0] * 6,
                        },
                    },
                )
            )

    app.state.weather_service = WeatherService(HeavyMock(), stale_after_minutes=60, now_factory=lambda: NOW)
    app.dependency_overrides[get_flood_now] = lambda: NOW
    try:
        with TestClient(app) as client:
            op_hdr = _token(client, "op@flood.test", "Operator!2026")
            admin_hdr = _token(client, "admin@flood.test", "Administrator!2026")

            # Administrator can persist across antimeridian longitudes & verify SQL pagination
            for idx, lon in enumerate([175.0, -175.0, 178.0]):
                res = client.post(
                    "/api/v1/flood/assessments",
                    json={"latitude": 10.0, "longitude": lon, "area_name": f"Pacific-{idx}"},
                    headers=admin_hdr,
                )
                assert res.status_code == 201, res.text

            page1 = client.get("/api/v1/flood/assessments?bbox=170,-30,-170,30&limit=2&offset=0")
            assert page1.status_code == 200
            assert page1.json()["meta"]["total"] == 3
            assert len(page1.json()["data"]) == 2
            page2 = client.get("/api/v1/flood/assessments?bbox=170,-30,-170,30&limit=2&offset=2")
            assert page2.status_code == 200
            assert len(page2.json()["data"]) == 1

            # Cross-org supporting_incident_id IDOR blocked with 404
            idor_res = client.post(
                "/api/v1/flood/alerts/evaluate",
                json={
                    "latitude": 12.97,
                    "longitude": 77.59,
                    "supporting_incident_id": other_inc_id,
                    "create_draft": True,
                    "reason": "Cross-org alert IDOR test",
                },
                headers=op_hdr,
            )
            assert idor_res.status_code == 404
    finally:
        app.dependency_overrides.clear()
        app.state.database.engine.dispose()
