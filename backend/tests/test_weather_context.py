from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.routes.weather import get_weather_service
from app.weather.cache import WeatherContextCache
from app.weather.provider import (
    OpenMeteoProvider,
    ProviderCurrent,
    ProviderHour,
    ProviderWeather,
    WeatherMalformedResponse,
    WeatherProviderError,
    WeatherProviderUnavailable,
    WeatherRateLimited,
    WeatherTimeout,
)
from app.weather.service import WeatherService


NOW = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)
ENDPOINT = "/api/v1/weather/context?latitude=12.975&longitude=77.598"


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


def use_service(
    client: TestClient,
    provider: StubProvider | None,
    stale_after_minutes: int = 60,
    now: datetime = NOW,
    cache: WeatherContextCache | None = None,
) -> None:
    def factory() -> WeatherService:
        return WeatherService(
            provider=provider,
            stale_after_minutes=stale_after_minutes,
            now_factory=lambda: now,
            cache=cache,
        )

    client.app.dependency_overrides[get_weather_service] = factory


def sample_weather(current_time: datetime | None = None) -> ProviderWeather:
    return ProviderWeather(
        current=ProviderCurrent(
            time=current_time or NOW - timedelta(minutes=5),
            precipitation_mm=1.25,
            rain_mm=1.0,
            showers_mm=0.25,
            temperature_c=27.4,
            apparent_temperature_c=30.1,
            relative_humidity_percent=78.0,
            wind_speed_kmh=14.2,
            wind_gusts_kmh=22.5,
            wind_direction_deg=245.0,
            weather_code=61,
            cloud_cover_percent=88.0,
        ),
        hourly=tuple(
            ProviderHour(
                time=NOW + timedelta(hours=index),
                precipitation_mm=1.0,
                probability_percent=10.0 * (index + 1),
                temperature_c=26.0 + index * 0.5,
                wind_speed_kmh=10.0 + index,
                wind_direction_deg=240.0,
                weather_code=61,
            )
            for index in range(8)
        ),
    )


def test_weather_context_returns_attributed_current_and_forecast_data(
    client: TestClient,
) -> None:
    use_service(client, StubProvider(sample_weather()))

    response = client.get(ENDPOINT)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "available"
    assert data["reason"] is None
    assert data["freshness"] == "current"
    assert data["location"] == {"latitude": 12.975, "longitude": 77.598}
    assert data["units"] == {
        "precipitation": "mm",
        "probability": "percent",
        "temperature": "celsius",
        "wind_speed": "km/h",
    }
    assert data["stale_after_minutes"] == 60
    assert data["retrieved_at"] == "2026-10-28T09:00:00Z"

    current = data["current"]
    assert current["data_kind"] == "model_current"
    assert current["precipitation_mm"] == 1.25
    assert current["temperature_c"] == 27.4
    assert current["apparent_temperature_c"] == 30.1
    assert current["relative_humidity_percent"] == 78.0
    assert current["wind_speed_kmh"] == 14.2
    assert current["wind_gusts_kmh"] == 22.5
    assert current["wind_direction_deg"] == 245.0
    assert current["weather_code"] == 61
    assert current["cloud_cover_percent"] == 88.0
    assert "not a rain-gauge observation" in current["note"]

    forecast = data["forecast"]
    assert forecast["data_kind"] == "model_forecast"
    assert forecast["precipitation_sum_mm"] == 6.0
    assert forecast["max_probability_percent"] == 60
    assert forecast["temperature_min_c"] == 26.0
    assert forecast["temperature_max_c"] == 28.5
    assert forecast["max_wind_speed_kmh"] == 15.0
    assert forecast["start"] == "2026-10-28T09:00:00Z"
    assert forecast["end"] == "2026-10-28T15:00:00Z"
    assert "not an observed rainfall measurement" in forecast["note"]

    provenance = data["provenance"]
    assert provenance["provider"] == "open_meteo"
    assert provenance["attribution"] == "Weather data by Open-Meteo.com"
    assert provenance["license"] == "CC BY 4.0"
    assert provenance["retrieval"] == "backend_adapter"
    assert provenance["is_demo"] is False
    assert any("does not confirm flooding" in item for item in data["limitations"])


def test_weather_context_sends_rounded_coordinates_to_provider(
    client: TestClient,
) -> None:
    provider = StubProvider(sample_weather())
    use_service(
        client,
        provider,
        cache=WeatherContextCache(ttl_seconds=60, max_entries=8),
    )

    response = client.get(
        "/api/v1/weather/context?latitude=12.97549&longitude=77.59849"
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert provider.calls == [(12.975, 77.598)]
    assert (12.97549, 77.59849) not in provider.calls
    assert data["cache"]["status"] == "miss"
    assert data["location"] == {"latitude": 12.97549, "longitude": 77.59849}


def test_weather_context_marks_old_provider_data_as_stale(client: TestClient) -> None:
    use_service(
        client,
        StubProvider(sample_weather(current_time=NOW - timedelta(hours=3))),
        stale_after_minutes=60,
    )

    response = client.get(ENDPOINT)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "available"
    assert data["freshness"] == "stale"
    assert "stale" in data["message"]
    assert data["current"] is not None


@pytest.mark.parametrize(
    ("error", "reason", "retry_after"),
    [
        (WeatherTimeout("Weather provider timed out."), "timeout", None),
        (WeatherRateLimited("Weather provider rate limit reached.", 30), "rate_limited", 30),
        (WeatherProviderUnavailable("Weather provider is unreachable."), "provider_error", None),
        (WeatherMalformedResponse("Weather provider returned unreadable data."), "invalid_response", None),
    ],
)
def test_weather_provider_failures_return_safe_unavailable_state(
    client: TestClient,
    error: WeatherProviderError,
    reason: str,
    retry_after: int | None,
) -> None:
    use_service(client, StubProvider(error=error))

    response = client.get(ENDPOINT)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "unavailable"
    assert data["reason"] == reason
    assert data["freshness"] == "unavailable"
    assert data["current"] is None
    assert data["forecast"] is None
    assert data["retry_after_seconds"] == retry_after
    assert data["provenance"]["provider"] == "open_meteo"
    assert data["limitations"]


def test_weather_context_can_be_disabled_without_an_external_call(
    client: TestClient,
) -> None:
    use_service(client, provider=None)

    response = client.get(ENDPOINT)

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["status"] == "unavailable"
    assert data["reason"] == "disabled"
    assert data["provenance"] == {
        "provider": "disabled",
        "provider_url": "",
        "attribution": "No external weather data was retrieved.",
        "license": "n/a",
        "retrieval": "backend_adapter",
        "is_demo": False,
    }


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
def test_weather_context_rejects_invalid_coordinates(
    client: TestClient,
    query: str,
) -> None:
    response = client.get("/api/v1/weather/context" + query)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def _provider(handler: Callable[[httpx.Request], httpx.Response]) -> OpenMeteoProvider:
    return OpenMeteoProvider(
        base_url="https://weather.test/v1/forecast",
        timeout_seconds=1,
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_open_meteo_adapter_parses_and_normalizes_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["latitude"] == "12.975000"
        assert request.url.params["longitude"] == "77.598000"
        requested_current = request.url.params["current"].split(",")
        for field in (
            "temperature_2m",
            "wind_speed_10m",
            "wind_direction_10m",
            "precipitation",
        ):
            assert field in requested_current
        assert request.url.params["timezone"] == "UTC"
        return httpx.Response(
            200,
            json={
                "current": {
                    "time": "2026-10-28T08:55",
                    "precipitation": 1.2,
                    "rain": 1.0,
                    "showers": 0.2,
                    "temperature_2m": 27.3,
                    "apparent_temperature": 30.2,
                    "relative_humidity_2m": 76,
                    "wind_speed_10m": 13.5,
                    "wind_gusts_10m": 21.0,
                    "wind_direction_10m": 250,
                    "weather_code": 61,
                    "cloud_cover": 85,
                },
                "hourly": {
                    "time": ["2026-10-28T10:00", "2026-10-28T09:00"],
                    "precipitation": [0.6, 0.4],
                    "precipitation_probability": [55, 35],
                    "temperature_2m": [28.0, 27.5],
                    "wind_speed_10m": [12.0, 11.0],
                    "wind_direction_10m": [240, 245],
                    "weather_code": [61, 61],
                },
            },
        )

    weather = _provider(handler).fetch(12.975, 77.598)

    assert weather.current.time == datetime(2026, 10, 28, 8, 55, tzinfo=timezone.utc)
    assert weather.current.precipitation_mm == 1.2
    assert weather.current.rain_mm == 1.0
    assert weather.current.showers_mm == 0.2
    assert weather.current.temperature_c == 27.3
    assert weather.current.apparent_temperature_c == 30.2
    assert weather.current.relative_humidity_percent == 76.0
    assert weather.current.wind_speed_kmh == 13.5
    assert weather.current.wind_gusts_kmh == 21.0
    assert weather.current.wind_direction_deg == 250.0
    assert weather.current.weather_code == 61
    assert weather.current.cloud_cover_percent == 85.0
    assert [hour.time.hour for hour in weather.hourly] == [9, 10]
    assert [hour.precipitation_mm for hour in weather.hourly] == [0.4, 0.6]
    assert [hour.probability_percent for hour in weather.hourly] == [35, 55]
    assert [hour.temperature_c for hour in weather.hourly] == [27.5, 28.0]
    assert [hour.wind_speed_kmh for hour in weather.hourly] == [11.0, 12.0]


def test_open_meteo_adapter_keeps_optional_conditions_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "current": {
                    "time": "2026-10-28T08:55",
                    "precipitation": 0.0,
                },
                "hourly": {
                    "time": ["2026-10-28T09:00"],
                    "precipitation": [0.0],
                },
            },
        )

    weather = _provider(handler).fetch(12.975, 77.598)

    assert weather.current.temperature_c is None
    assert weather.current.wind_speed_kmh is None
    assert weather.current.weather_code is None
    assert weather.hourly[0].temperature_c is None
    assert weather.hourly[0].wind_speed_kmh is None


def test_open_meteo_adapter_maps_rate_limit_and_server_errors() -> None:
    limited = _provider(
        lambda request: httpx.Response(429, headers={"Retry-After": "42"}, json={})
    )
    with pytest.raises(WeatherRateLimited) as limited_error:
        limited.fetch(12.975, 77.598)
    assert limited_error.value.reason == "rate_limited"
    assert limited_error.value.retry_after_seconds == 42

    failing = _provider(lambda request: httpx.Response(503, json={"error": True}))
    with pytest.raises(WeatherProviderUnavailable):
        failing.fetch(12.975, 77.598)


def test_open_meteo_adapter_maps_timeouts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out")

    with pytest.raises(WeatherTimeout):
        _provider(handler).fetch(12.975, 77.598)


@pytest.mark.parametrize(
    "payload",
    [
        ["not", "an", "object"],
        {},
        {"current": {"time": "2026-10-28T08:55"}},
        {"current": {"time": "not-a-time", "precipitation": 1.0}},
        {"current": {"time": "2026-10-28T08:55", "precipitation": "wet"}},
        {"current": {"time": "2026-10-28T08:55", "precipitation": -0.1}},
        {
            "current": {"time": "2026-10-28T08:55", "precipitation": 1.0},
            "hourly": {"time": ["2026-10-28T09:00"], "precipitation": [0.4, 0.6]},
        },
        {
            "current": {"time": "2026-10-28T08:55", "precipitation": 1.0},
            "hourly": {
                "time": ["2026-10-28T09:00"],
                "precipitation": [0.4],
                "precipitation_probability": [140],
            },
        },
    ],
)
def test_open_meteo_adapter_rejects_malformed_payloads(payload: object) -> None:
    provider = _provider(lambda request: httpx.Response(200, json=payload))

    with pytest.raises(WeatherMalformedResponse):
        provider.fetch(12.975, 77.598)


def test_open_meteo_adapter_rejects_non_json_response() -> None:
    provider = _provider(lambda request: httpx.Response(200, text="<html>maintenance</html>"))

    with pytest.raises(WeatherMalformedResponse):
        provider.fetch(12.975, 77.598)
