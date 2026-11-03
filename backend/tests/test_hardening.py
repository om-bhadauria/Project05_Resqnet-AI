from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.middleware import SlidingWindowRateLimiter
from app.api.routes.weather import get_weather_service
from app.auth import service as auth_service
from app.core.config import Settings
from app.core.models import Base
from app.main import create_app
from app.weather.cache import WeatherContextCache
from app.weather.provider import (
    ProviderCurrent,
    ProviderHour,
    ProviderWeather,
    WeatherProviderError,
    WeatherProviderUnavailable,
)
from app.weather.service import WeatherService
from tests.conftest import DEMO_PASSWORD, settings_for


NOW = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)
WEATHER_ENDPOINT = "/api/v1/weather/context?latitude=12.975&longitude=77.598"


class Clock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value

    def advance(self, **kwargs: float) -> None:
        self.value = self.value + timedelta(**kwargs)


class CountingProvider:
    def __init__(
        self,
        weather: ProviderWeather | None = None,
        error: WeatherProviderError | None = None,
    ) -> None:
        self.calls: list[tuple[float, float]] = []
        self._weather = weather
        self._error = error

    def fetch(self, latitude: float, longitude: float) -> ProviderWeather:
        self.calls.append((latitude, longitude))
        if self._error is not None:
            raise self._error
        assert self._weather is not None
        return self._weather


def sample_weather(current_time: datetime | None = None) -> ProviderWeather:
    return ProviderWeather(
        current=ProviderCurrent(
            time=current_time or NOW - timedelta(minutes=5),
            precipitation_mm=1.25,
            rain_mm=1.0,
            showers_mm=0.25,
        ),
        hourly=tuple(
            ProviderHour(
                time=NOW + timedelta(hours=index),
                precipitation_mm=0.5,
                probability_percent=20.0,
            )
            for index in range(4)
        ),
    )


def service_with_cache(
    provider: CountingProvider,
    clock: Clock,
    ttl_seconds: int = 60,
    max_entries: int = 8,
) -> WeatherService:
    return WeatherService(
        provider=provider,
        stale_after_minutes=60,
        now_factory=clock,
        cache=WeatherContextCache(ttl_seconds=ttl_seconds, max_entries=max_entries),
    )


def build_app(tmp_path: Path, name: str, **overrides: object) -> object:
    settings = replace(settings_for(tmp_path / f"{name}.db"), **overrides)
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)
    return app


def test_weather_cache_serves_nearby_repeats_without_provider_calls() -> None:
    clock = Clock(NOW)
    provider = CountingProvider(sample_weather())
    service = service_with_cache(provider, clock)

    first = service.get_context(12.9751, 77.5981)
    second = service.get_context(12.9754, 77.5984)

    assert len(provider.calls) == 1
    assert first.cache is not None and first.cache.status == "miss"
    assert second.cache is not None and second.cache.status == "hit"
    assert second.cache.ttl_seconds == 60
    assert second.cache.age_seconds == 0.0
    assert second.cache.key_precision_decimals == 3
    assert second.cache.cached_at == first.retrieved_at
    assert second.retrieved_at == first.retrieved_at
    assert (second.location.latitude, second.location.longitude) == (12.9754, 77.5984)
    assert second.freshness == "current"


def test_weather_cache_expires_after_ttl() -> None:
    clock = Clock(NOW)
    provider = CountingProvider(sample_weather())
    service = service_with_cache(provider, clock, ttl_seconds=60)

    service.get_context(12.975, 77.598)
    clock.advance(seconds=61)
    refreshed = service.get_context(12.975, 77.598)

    assert len(provider.calls) == 2
    assert refreshed.cache is not None and refreshed.cache.status == "miss"


def test_weather_cache_evicts_least_recently_used_entry() -> None:
    clock = Clock(NOW)
    provider = CountingProvider(sample_weather())
    service = service_with_cache(provider, clock, max_entries=1)

    service.get_context(12.975, 77.598)
    service.get_context(13.100, 77.700)
    service.get_context(12.975, 77.598)

    assert len(provider.calls) == 3


def test_weather_cache_does_not_store_unavailable_responses() -> None:
    clock = Clock(NOW)
    provider = CountingProvider(error=WeatherProviderUnavailable("Weather provider is unreachable."))
    service = service_with_cache(provider, clock)

    first = service.get_context(12.975, 77.598)
    second = service.get_context(12.975, 77.598)

    assert len(provider.calls) == 2
    assert first.status == second.status == "unavailable"
    assert first.cache is not None and first.cache.status == "bypass"
    assert second.cache is not None and second.cache.status == "bypass"


def test_weather_cache_recomputes_staleness_for_cached_entry() -> None:
    clock = Clock(NOW)
    provider = CountingProvider(sample_weather(current_time=NOW - timedelta(minutes=59)))
    service = service_with_cache(provider, clock, ttl_seconds=600)

    first = service.get_context(12.975, 77.598)
    clock.advance(minutes=2)
    second = service.get_context(12.975, 77.598)

    assert len(provider.calls) == 1
    assert first.freshness == "current"
    assert second.cache is not None and second.cache.status == "hit"
    assert second.freshness == "stale"
    assert "stale" in second.message


def test_weather_endpoint_exposes_cache_metadata(client: TestClient) -> None:
    clock = Clock(NOW)
    provider = CountingProvider(sample_weather())
    service = service_with_cache(provider, clock)

    client.app.dependency_overrides[get_weather_service] = lambda: service

    first = client.get(WEATHER_ENDPOINT)
    second = client.get(
        "/api/v1/weather/context?latitude=12.9752&longitude=77.5982"
    )

    assert first.status_code == second.status_code == 200
    assert len(provider.calls) == 1
    first_data = first.json()["data"]
    second_data = second.json()["data"]
    assert first_data["cache"]["status"] == "miss"
    assert second_data["cache"]["status"] == "hit"
    assert second_data["cache"]["ttl_seconds"] == 60
    assert second_data["cache"]["key_precision_decimals"] == 3
    assert second_data["location"] == {"latitude": 12.9752, "longitude": 77.5982}


def test_login_rate_limit_returns_structured_429_with_headers(tmp_path: Path) -> None:
    app = build_app(tmp_path, "rate-auth", rate_limit_auth_requests=2)
    headers = {"Origin": "http://testserver"}
    payload = {"email": "citizen@demo.resqnet.local", "password": "wrong-password-123"}

    with TestClient(app) as client:
        first = client.post("/api/v1/auth/login", json=payload, headers=headers)
        second = client.post("/api/v1/auth/login", json=payload, headers=headers)
        limited = client.post("/api/v1/auth/login", json=payload, headers=headers)

    assert first.status_code == second.status_code == 401
    assert limited.status_code == 429
    body = limited.json()
    assert body["error"]["code"] == "rate_limited"
    assert body["meta"]["request_id"]
    assert limited.headers["X-Request-ID"] == body["meta"]["request_id"]
    assert int(limited.headers["Retry-After"]) >= 1
    assert limited.headers["access-control-allow-origin"] == "http://testserver"


def test_default_rate_limit_applies_to_read_endpoints(tmp_path: Path) -> None:
    app = build_app(tmp_path, "rate-default", rate_limit_default_requests=2)

    with TestClient(app) as client:
        responses = [client.get("/api/v1/incidents").status_code for _ in range(3)]

    assert responses == [200, 200, 429]


def test_weather_rate_limit_uses_a_separate_bucket(tmp_path: Path) -> None:
    app = build_app(
        tmp_path,
        "rate-weather",
        weather_provider="disabled",
        rate_limit_weather_requests=1,
        rate_limit_default_requests=100,
    )

    with TestClient(app) as client:
        first = client.get(WEATHER_ENDPOINT)
        second = client.get(WEATHER_ENDPOINT)
        incidents = client.get("/api/v1/incidents")

    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["error"]["code"] == "rate_limited"
    assert incidents.status_code == 200


def test_rate_limiting_can_be_disabled_for_trusted_deployments(tmp_path: Path) -> None:
    app = build_app(
        tmp_path,
        "rate-off",
        rate_limit_enabled=False,
        rate_limit_auth_requests=1,
    )

    with TestClient(app) as client:
        statuses = [
            client.post(
                "/api/v1/auth/login",
                json={"email": "citizen@demo.resqnet.local", "password": "wrong-password-123"},
            ).status_code
            for _ in range(3)
        ]

    assert statuses == [401, 401, 401]


def test_sliding_window_limiter_expires_old_hits() -> None:
    limiter = SlidingWindowRateLimiter(window_seconds=60, max_clients=10)

    assert limiter.check("127.0.0.1", "auth", 2, 1000.0) == (True, 0)
    assert limiter.check("127.0.0.1", "auth", 2, 1000.5) == (True, 0)
    allowed, retry_after = limiter.check("127.0.0.1", "auth", 2, 1001.0)
    assert allowed is False
    assert retry_after == 59
    assert limiter.check("127.0.0.1", "auth", 2, 1061.0) == (True, 0)


def test_sliding_window_limiter_bounds_tracked_clients() -> None:
    limiter = SlidingWindowRateLimiter(window_seconds=60, max_clients=2)

    for index in range(5):
        limiter.check(f"client-{index}", "default", 10, 1000.0)

    assert len(limiter._hits) == 2  # type: ignore[attr-defined]


def test_oversized_request_bodies_are_rejected(tmp_path: Path) -> None:
    app = build_app(tmp_path, "body-limit", max_request_bytes=300)
    headers = {"Origin": "http://testserver"}

    with TestClient(app) as client:
        small = client.post(
            "/api/v1/auth/login",
            json={"email": "citizen@demo.resqnet.local", "password": DEMO_PASSWORD},
            headers=headers,
        )
        oversized = client.post(
            "/api/v1/auth/login",
            json={"email": "citizen@demo.resqnet.local", "password": "x" * 500},
            headers=headers,
        )

    assert small.status_code == 200
    assert oversized.status_code == 413
    body = oversized.json()
    assert body["error"]["code"] == "request_too_large"
    assert body["meta"]["request_id"]
    assert oversized.headers["access-control-allow-origin"] == "http://testserver"


def test_chunked_request_bodies_are_limited_without_content_length(tmp_path: Path) -> None:
    app = build_app(tmp_path, "body-limit-chunked", max_request_bytes=200)

    def chunks():
        for _ in range(5):
            yield b"x" * 100

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/auth/login",
            content=chunks(),
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_unhandled_errors_return_structured_500_without_leaking_details(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = build_app(tmp_path, "server-error")

    @app.get("/api/v1/boom")
    def boom() -> dict[str, str]:
        raise RuntimeError("sensitive-detail-should-not-leak")

    with TestClient(app, raise_server_exceptions=False) as client:
        with caplog.at_level(logging.ERROR, logger="resqnet.error"):
            response = client.get(
                "/api/v1/boom",
                headers={
                    "Authorization": "Bearer super-secret-token",
                    "Origin": "http://testserver",
                },
            )

    assert response.status_code == 500
    body = response.json()
    assert body["error"]["code"] == "internal_error"
    assert body["meta"]["request_id"]
    assert response.headers["X-Request-ID"] == body["meta"]["request_id"]
    assert response.headers["access-control-allow-origin"] == "http://testserver"
    assert "sensitive-detail-should-not-leak" not in response.text
    assert "super-secret-token" not in caplog.text
    assert "RuntimeError" in caplog.text
    assert "Traceback" not in caplog.text
    assert body["meta"]["request_id"] in caplog.text


def test_cors_wildcard_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_ENV", "development")
    monkeypatch.setenv("RESQNET_CORS_ORIGINS", "*")

    with pytest.raises(RuntimeError, match="Wildcard CORS origins"):
        Settings.from_environment()


def test_provider_postgres_urls_use_installed_psycopg_driver(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESQNET_ENV", "development")
    monkeypatch.setenv(
        "RESQNET_DATABASE_URL",
        "postgresql://user:pass@db.internal:5432/resqnet",
    )

    settings = Settings.from_environment()

    assert (
        settings.database_url
        == "postgresql+psycopg://user:pass@db.internal:5432/resqnet"
    )


def test_cors_origins_are_normalized_and_deduplicated(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_ENV", "development")
    monkeypatch.setenv(
        "RESQNET_CORS_ORIGINS",
        " http://localhost:5173/ , http://localhost:5173 ,https://console.example.test/",
    )

    settings = Settings.from_environment()

    assert settings.cors_origins == (
        "http://localhost:5173",
        "https://console.example.test",
    )


def test_production_requires_explicit_cors_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_ENV", "production")
    monkeypatch.setenv("RESQNET_DATABASE_URL", "sqlite:///./ignored.db")
    monkeypatch.setenv("RESQNET_TOKEN_SECRET", "production-token-secret-for-test")
    monkeypatch.setenv("RESQNET_SEED_DEMO_DATA", "false")
    monkeypatch.setenv("RESQNET_CORS_ORIGINS", "")

    with pytest.raises(RuntimeError, match="RESQNET_CORS_ORIGINS"):
        Settings.from_environment()


def test_invalid_cors_origins_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_ENV", "development")
    monkeypatch.setenv("RESQNET_CORS_ORIGINS", "localhost:5173")

    with pytest.raises(RuntimeError, match="Invalid CORS origin"):
        Settings.from_environment()


def test_unknown_email_still_performs_password_verification(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    real_verify = auth_service.verify_password

    def spy(password: str, encoded: str) -> bool:
        calls.append(encoded)
        return real_verify(password, encoded)

    monkeypatch.setattr(auth_service, "verify_password", spy)

    response = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@demo.resqnet.local", "password": "wrong-password-123"},
    )

    assert response.status_code == 401
    assert calls == [auth_service._DUMMY_PASSWORD_HASH]  # type: ignore[attr-defined]
