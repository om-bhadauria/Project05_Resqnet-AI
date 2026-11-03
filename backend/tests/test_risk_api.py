from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.api.routes.weather import get_weather_service
from app.core.models import AuditEventModel, IncidentModel
from app.risk_engine.service import get_risk_now
from app.weather.provider import ProviderCurrent, ProviderHour, ProviderWeather, WeatherProviderError
from app.weather.service import WeatherService


NOW = datetime(2026, 10, 27, 8, 0, tzinfo=timezone.utc)
POINT_ENDPOINT = "/api/v1/risk/assessments/point"


class StubProvider:
    def __init__(
        self,
        weather: ProviderWeather | None = None,
        error: WeatherProviderError | None = None,
    ) -> None:
        self._weather = weather
        self._error = error
        self.calls: list[tuple[float, float]] = []

    def fetch(self, latitude: float, longitude: float) -> ProviderWeather:
        self.calls.append((latitude, longitude))
        if self._error is not None:
            raise self._error
        assert self._weather is not None
        return self._weather


def sample_weather(current_time: datetime | None = None, precipitation_mm: float = 1.25) -> ProviderWeather:
    return ProviderWeather(
        current=ProviderCurrent(
            time=current_time or NOW - timedelta(minutes=5),
            precipitation_mm=precipitation_mm,
            rain_mm=precipitation_mm,
            showers_mm=0.0,
        ),
        hourly=tuple(
            ProviderHour(
                time=NOW + timedelta(hours=index),
                precipitation_mm=1.0,
                probability_percent=10.0 * (index + 1),
            )
            for index in range(8)
        ),
    )


def use_weather(
    client: TestClient,
    provider: StubProvider | None,
    *,
    stale_after_minutes: int = 60,
) -> WeatherService:
    service = WeatherService(
        provider=provider,
        stale_after_minutes=stale_after_minutes,
        now_factory=lambda: NOW,
        cache=None,
    )
    client.app.dependency_overrides[get_weather_service] = lambda: service
    client.app.dependency_overrides[get_risk_now] = lambda: NOW
    return service


def table_count(client: TestClient, model) -> int:
    with client.app.state.database.session() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def test_point_assessment_combines_sources_and_keeps_incidents_redacted(
    client: TestClient,
) -> None:
    provider = StubProvider(sample_weather())
    use_weather(client, provider)
    incidents_before = table_count(client, IncidentModel)
    audits_before = table_count(client, AuditEventModel)

    response = client.get(POINT_ENDPOINT + "?latitude=12.975&longitude=77.598")

    assert response.status_code == 200
    body = response.json()
    feature = body["data"]["features"][0]
    props = feature["properties"]

    assert feature["type"] == "Feature"
    assert feature["geometry"]["type"] == "Polygon"
    ring = feature["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1]
    assert ring[0] == [77.593, 12.97]
    assert [77.603, 12.98] in ring

    assert props["risk_level"] == "elevated"
    assert props["score"] == pytest.approx(0.45)
    assert props["confidence"] == "medium"
    assert props["freshness"] == "current"
    assert props["depth_estimate_cm"] is None
    assert props["is_demo"] is True
    assert props["method_version"] == "flood-rules-v0.1"
    assert props["assessed_at"] == "2026-10-27T08:00:00Z"
    assert "not a validated" in props["uncertainty_note"]

    factors = {factor["name"]: factor for factor in props["factors"]}
    assert factors["current_rainfall"]["available"] is True
    assert factors["current_rainfall"]["raw_value"] == pytest.approx(1.25)
    assert factors["current_rainfall"]["contribution"] == pytest.approx(0.05)
    assert factors["forecast_rainfall"]["available"] is True
    assert factors["forecast_rainfall"]["raw_value"] == pytest.approx(6.0)
    assert factors["forecast_rainfall"]["contribution"] == pytest.approx(0.05)
    assert factors["incident_evidence"]["available"] is True
    assert factors["incident_evidence"]["raw_value"] == pytest.approx(3.0)
    assert factors["incident_evidence"]["normalized_value"] == pytest.approx(1.0)
    assert factors["incident_evidence"]["contribution"] == pytest.approx(0.35)
    assert sum(factor["contribution"] for factor in props["factors"]) == pytest.approx(
        props["score"]
    )

    inputs = props["inputs"]
    assert inputs["weather_status"] == "available"
    assert inputs["weather_freshness"] == "current"
    assert inputs["weather_provider"] == "open_meteo"
    assert inputs["incident_count"] == 3
    assert inputs["unverified_incident_count"] == 1
    assert inputs["incident_radius_km"] == 2.0
    assert inputs["incident_lookback_minutes"] == 180
    assert inputs["demo_inputs"] is True

    # Public privacy boundary: no incident identity, description, label, or exact point.
    assert "Demo report:" not in response.text
    assert "Riverside Ward" not in response.text
    assert "Central Underpass" not in response.text
    assert "10000000-0000-4000-8000-000000000001" not in response.text
    assert "description" not in response.text
    assert "report_id" not in response.text

    # Read-only assessment: no incident or audit rows are created.
    assert table_count(client, IncidentModel) == incidents_before
    assert table_count(client, AuditEventModel) == audits_before
    assert provider.calls == [(12.975, 77.598)]


def test_point_assessment_excludes_rejected_and_unverified_incidents(
    client: TestClient,
    demo_password: str,
) -> None:
    use_weather(client, StubProvider(sample_weather()))
    verifier = login(client, "verifier@demo.resqnet.local", demo_password)
    rejected = client.post(
        "/api/v1/incidents/10000000-0000-4000-8000-000000000004/verification",
        headers=verifier,
        json={"status": "rejected", "reason": "Exercise point assessment exclusion."},
    )
    assert rejected.status_code == 200
    assert rejected.json()["data"]["verification_status"] == "rejected"

    incidents_before = table_count(client, IncidentModel)
    audits_before = table_count(client, AuditEventModel)
    response = client.get(POINT_ENDPOINT + "?latitude=12.975&longitude=77.598")

    assert response.status_code == 200
    props = response.json()["data"]["features"][0]["properties"]
    # The rejected report is removed from the public projection, while the
    # unverified report remains visible but excluded from the score.
    assert props["inputs"]["incident_count"] == 2
    assert props["inputs"]["unverified_incident_count"] == 1
    assert "10000000-0000-4000-8000-000000000004" not in response.text
    assert "Demo report:" not in response.text
    assert table_count(client, IncidentModel) == incidents_before
    assert table_count(client, AuditEventModel) == audits_before


def test_point_assessment_is_unknown_when_weather_and_incidents_are_unusable(
    client: TestClient,
) -> None:
    use_weather(client, provider=None)

    response = client.get(POINT_ENDPOINT + "?latitude=0&longitude=0")

    assert response.status_code == 200
    props = response.json()["data"]["features"][0]["properties"]
    assert props["risk_level"] == "unknown"
    assert props["score"] == 0.0
    assert props["confidence"] == "low"
    assert props["freshness"] == "unavailable"
    assert props["depth_estimate_cm"] is None
    assert all(factor["available"] is False for factor in props["factors"])
    assert all(factor["contribution"] == 0.0 for factor in props["factors"])
    assert props["inputs"]["weather_status"] == "unavailable"
    assert props["inputs"]["incident_count"] == 0
    assert "risk is unknown, not low" in props["uncertainty_note"]


def test_point_assessment_excludes_stale_weather_and_uses_incident_evidence(
    client: TestClient,
) -> None:
    # Provider data is three hours old, so the weather service marks it stale.
    use_weather(client, StubProvider(sample_weather(current_time=NOW - timedelta(hours=3))))

    response = client.get(POINT_ENDPOINT + "?latitude=12.975&longitude=77.598")

    assert response.status_code == 200
    props = response.json()["data"]["features"][0]["properties"]
    assert props["risk_level"] == "high"
    assert props["score"] == pytest.approx(1.0)
    assert props["freshness"] == "stale"
    assert props["confidence"] == "low"

    factors = {factor["name"]: factor for factor in props["factors"]}
    assert factors["current_rainfall"]["available"] is False
    assert factors["current_rainfall"]["freshness"] == "stale"
    assert factors["forecast_rainfall"]["available"] is False
    assert factors["incident_evidence"]["available"] is True
    assert factors["incident_evidence"]["weight"] == pytest.approx(1.0)
    assert props["inputs"]["weather_freshness"] == "stale"
    assert "excluded" in props["uncertainty_note"]


@pytest.mark.parametrize(
    "query",
    [
        "",
        "?latitude=91&longitude=77.5",
        "?latitude=12.9&longitude=-181",
        "?latitude=nan&longitude=77.5",
        "?latitude=12.9&longitude=inf",
        "?latitude=12.9",
    ],
)
def test_point_assessment_rejects_invalid_coordinates(
    client: TestClient,
    query: str,
) -> None:
    response = client.get(POINT_ENDPOINT + query)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_static_risk_assessments_remain_additive_and_unchanged(client: TestClient) -> None:
    response = client.get("/api/v1/risk/assessments")

    assert response.status_code == 200
    features = response.json()["data"]["features"]
    assert len(features) == 4
    ids = {feature["id"] for feature in features}
    assert ids == {
        "risk-zone-001",
        "risk-zone-002",
        "risk-zone-003",
        "risk-zone-004",
    }
    for feature in features:
        props = feature["properties"]
        assert feature["geometry"]["type"] == "Polygon"
        assert props["factors"] == []
        assert props["inputs"] is None
        assert props["is_demo"] is True
