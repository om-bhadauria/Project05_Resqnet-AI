"""Phase 2B.1B CDSE OAuth authentication verification tests.

All HTTP is mocked with ``httpx.MockTransport``. No test contains a real
credential, opens a network socket, calls the catalog, requests an OData or S3
resource, downloads imagery, or writes an access token to disk or a database.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import time
from urllib.parse import parse_qs

import httpx
import pytest

from app.core.config import Settings
from app.satellite.authentication import (
    AuthenticationVerification,
    verify_cdse_authentication,
)
from app.satellite.preflight_cli import main as preflight_main
from app.satellite.provider import CopernicusCatalogProvider
from app.storage.config import STORAGE_DIRECTORIES
from tests.conftest import settings_for


CLIENT_ID = "dummy-client-id-2b1b"
CLIENT_SECRET = "dummy-client-secret-2b1b"
ACCESS_TOKEN = "dummy-access-token-2b1b"
TOKEN_URL = (
    "https://identity.example.test/auth/realms/CDSE/"
    "protocol/openid-connect/token"
)
CATALOG_URL = "https://catalog.example.test/catalog/v1/search"


def _settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "satellite_provider": "copernicus_cdse",
        "satellite_client_id": CLIENT_ID,
        "satellite_client_secret": CLIENT_SECRET,
        "satellite_token_url": TOKEN_URL,
        "satellite_catalog_url": CATALOG_URL,
        "satellite_timeout_seconds": 2.0,
        "satellite_live_auth_authorized": True,
        "satellite_live_discovery_authorized": False,
    }
    values.update(overrides)
    return replace(settings_for(tmp_path / "auth.db"), **values)


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def _token_response(request: httpx.Request, *, expires_in=600) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "access_token": ACCESS_TOKEN,
            "token_type": "bearer",
            "expires_in": expires_in,
        },
        request=request,
    )


def _layout(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for name in STORAGE_DIRECTORIES:
        (root / name).mkdir(exist_ok=True)
    return root


# Configuration and authorization gates --------------------------------


def test_missing_credentials_are_not_configured_without_a_request(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, satellite_client_id="", satellite_client_secret="")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.verified is False
    assert result.outcome == "not_configured"
    assert CLIENT_ID not in result.detail
    assert CLIENT_SECRET not in result.detail


def test_partial_credentials_are_not_configured_without_a_request(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, satellite_client_secret="")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.outcome == "not_configured"
    assert "client secret is missing" in result.detail


def test_live_authentication_is_disabled_by_default(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_auth_authorized=False)

    assert settings.satellite_live_auth_authorized is False

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.authorized is False
    assert result.verified is False
    assert result.outcome == "not_authorized"
    assert "not authorized" in result.detail


def test_disabled_provider_is_not_configured_without_a_request(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path, satellite_provider="disabled")

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.outcome == "not_configured"


@pytest.mark.parametrize("secret", ["changeme", "<client-secret>"])
def test_placeholder_credentials_are_not_configured(
    tmp_path: Path, secret: str
) -> None:
    settings = _settings(tmp_path, satellite_client_secret=secret)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.outcome == "not_configured"


@pytest.mark.parametrize(
    "overrides",
    [
        {"satellite_token_url": "http://identity.example.test/token"},
        {"satellite_token_url": "https://user:password@identity.example.test/token"},
        {"satellite_token_url": "https:///token"},
        {"satellite_timeout_seconds": 0},
        {"satellite_timeout_seconds": -5},
    ],
)
def test_unsafe_transport_configuration_makes_no_request(
    tmp_path: Path, overrides: dict
) -> None:
    settings = _settings(tmp_path, **overrides)

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("authentication request must not be made")

    client = _client(handler)
    result = verify_cdse_authentication(settings, client=client)
    client.close()

    assert result.attempted is False
    assert result.outcome == "invalid_configuration"
    assert CLIENT_SECRET not in result.detail


# Successful OAuth exchange ---------------------------------------------


def test_successful_oauth_response_is_verified_without_exposing_the_token(
    tmp_path: Path,
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _token_response(request)

    client = _client(handler)
    result = verify_cdse_authentication(
        _settings(tmp_path),
        client=client,
        clock=lambda: datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc),
    )
    client.close()

    assert result.attempted is True
    assert result.authorized is True
    assert result.verified is True
    assert result.outcome == "verified"
    assert result.expires_in_seconds == 600
    assert result.performed_at == datetime(2026, 11, 1, 9, 30, tzinfo=timezone.utc)

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert str(request.url) == TOKEN_URL
    assert "application/x-www-form-urlencoded" in request.headers["content-type"]
    form = parse_qs(request.content.decode())
    assert form["grant_type"] == ["client_credentials"]
    assert form["client_id"] == [CLIENT_ID]
    assert form["client_secret"] == [CLIENT_SECRET]
    assert "scope" not in form

    serialized = json.dumps(result.as_dict())
    assert ACCESS_TOKEN not in serialized
    assert ACCESS_TOKEN not in repr(result)
    assert CLIENT_ID not in serialized
    assert CLIENT_SECRET not in serialized


def test_verification_makes_no_catalog_odata_or_s3_request(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert str(request.url) == TOKEN_URL, "only the token endpoint may be called"
        return _token_response(request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.verified is True
    assert len(requests) == 1
    assert all("/catalog/" not in str(item.url) for item in requests)
    assert all("/odata" not in str(item.url).lower() for item in requests)
    assert all("/s3" not in str(item.url).lower() for item in requests)


# Provider failure mapping ----------------------------------------------


@pytest.mark.parametrize(
    ("status_code", "headers", "expected", "retry_after"),
    [
        (400, {}, "invalid_credentials", None),
        (401, {}, "invalid_credentials", None),
        (403, {}, "forbidden", None),
        (429, {"Retry-After": "17"}, "rate_limited", 17),
        (500, {}, "provider_error", None),
        (503, {}, "provider_error", None),
    ],
)
def test_http_failures_are_classified_safely(
    tmp_path: Path,
    status_code: int,
    headers: dict[str, str],
    expected: str,
    retry_after: int | None,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, headers=headers, request=request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.attempted is True
    assert result.verified is False
    assert result.outcome == expected
    assert result.retry_after_seconds == retry_after
    assert CLIENT_ID not in result.detail
    assert CLIENT_SECRET not in result.detail
    assert ACCESS_TOKEN not in result.detail


def test_timeout_is_reported_without_provider_detail(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("provider detail must not leak", request=request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.attempted is True
    assert result.verified is False
    assert result.outcome == "timeout"
    assert "provider detail" not in result.detail
    assert "provider detail" not in repr(result)


def test_network_failure_is_reported_without_provider_detail(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection detail must not leak", request=request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.attempted is True
    assert result.verified is False
    assert result.outcome == "network_error"
    assert "connection detail" not in result.detail


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"access_token": ""},
        {"access_token": 123},
        {"access_token": "   "},
        {"access_token": ACCESS_TOKEN, "expires_in": 0},
        {"access_token": ACCESS_TOKEN, "expires_in": -30},
    ],
)
def test_malformed_token_responses_are_rejected(
    tmp_path: Path, payload: dict
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload, request=request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.attempted is True
    assert result.verified is False
    assert result.outcome == "malformed_response"
    assert ACCESS_TOKEN not in result.detail


def test_unreadable_token_body_is_rejected(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="not-json", request=request)

    client = _client(handler)
    result = verify_cdse_authentication(_settings(tmp_path), client=client)
    client.close()

    assert result.outcome == "malformed_response"
    assert "not-json" not in result.detail


# Token expiry and reuse ------------------------------------------------


def test_token_is_reused_until_expiry_then_refreshed() -> None:
    requests: list[httpx.Request] = []
    lifetimes = iter([600, 300])

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _token_response(request, expires_in=next(lifetimes))

    http_client = _client(handler)
    provider = CopernicusCatalogProvider(
        catalog_url=CATALOG_URL,
        token_url=TOKEN_URL,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        timeout_seconds=2.0,
        client=http_client,
    )
    assert provider.authenticate() == 600
    assert provider.authenticate() == 600
    assert len(requests) == 1

    # Simulate the in-memory token reaching its expiry margin.
    provider._access_token_expires_at = time.monotonic() - 1.0
    assert provider.authenticate() == 300
    assert len(requests) == 2
    provider.close()
    http_client.close()


# Persistence and custody -----------------------------------------------


def test_no_credential_or_token_is_written_to_disk_or_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workdir = tmp_path / "workdir"
    workdir.mkdir()

    def handler(request: httpx.Request) -> httpx.Response:
        return _token_response(request)

    def forbidden_connect(*args, **kwargs):
        raise AssertionError("verification must not open a database")

    monkeypatch.setattr(sqlite3, "connect", forbidden_connect)
    client = _client(handler)
    result = verify_cdse_authentication(_settings(workdir), client=client)
    client.close()

    assert result.verified is True
    assert list(workdir.iterdir()) == []
    names = {item.name for item in fields(AuthenticationVerification)}
    assert not names & {"access_token", "token", "client_secret", "authorization"}


# Preflight CLI integration ---------------------------------------------


def _cli_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **extra) -> None:
    root = _layout(tmp_path / "storage")
    monkeypatch.setenv("RESQNET_ENV", "test")
    monkeypatch.setenv("RESQNET_SEED_DEMO_DATA", "false")
    monkeypatch.setenv(
        "RESQNET_DATABASE_URL", "sqlite:///" + (tmp_path / "cli.db").as_posix()
    )
    monkeypatch.setenv("RESQNET_STORAGE_ROOT", str(root))
    monkeypatch.setenv("RESQNET_STORAGE_QUOTA_GIB", "1")
    monkeypatch.setenv("RESQNET_STORAGE_RESERVE_GIB", "0")
    monkeypatch.setenv("RESQNET_STORAGE_MAX_PRODUCT_GIB", "1")
    monkeypatch.setenv("RESQNET_STORAGE_WORK_GIB", "1")
    monkeypatch.setenv("RESQNET_SATELLITE_PROVIDER", "copernicus_cdse")
    monkeypatch.setenv("RESQNET_COPERNICUS_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("RESQNET_COPERNICUS_CLIENT_SECRET", CLIENT_SECRET)
    monkeypatch.setenv("RESQNET_SATELLITE_TOKEN_URL", TOKEN_URL)
    for name, value in extra.items():
        monkeypatch.setenv(name, value)


def test_cli_verify_auth_without_authorization_makes_no_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _cli_environment(
        monkeypatch,
        tmp_path,
        RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED="false",
        RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED="false",
    )

    def guard(*args, **kwargs):
        raise AssertionError("CLI attempted a network call without authorization")

    monkeypatch.setattr(httpx.Client, "send", guard)

    exit_code = preflight_main(["--verify-auth", "--json"])
    output = capsys.readouterr().out

    assert exit_code == 2
    payload = json.loads(output)
    assert payload["status"] == "CONFIGURED_NOT_VERIFIED"
    assert payload["authentication"]["outcome"] == "not_authorized"
    assert payload["authentication"]["verified"] is False
    assert payload["network_calls_made"] is False


def test_cli_verify_auth_authorized_success_reports_verified(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _cli_environment(
        monkeypatch,
        tmp_path,
        RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED="true",
        RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED="false",
    )
    requests: list[httpx.Request] = []
    real_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return _token_response(request)

    def factory(**kwargs):
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr("app.satellite.provider.httpx.Client", factory)

    exit_code = preflight_main(["--verify-auth", "--json"])
    output = capsys.readouterr().out

    assert exit_code == 5
    payload = json.loads(output)
    assert payload["status"] == "AUTHENTICATED_NOT_AUTHORIZED"
    assert payload["authentication"]["verified"] is True
    assert payload["authentication"]["outcome"] == "verified"
    assert payload["authentication"]["live_test_authorized"] is True
    assert payload["live_discovery"]["authorized"] is False
    assert payload["network_calls_made"] is True
    assert len(requests) == 1
    assert str(requests[0].url) == TOKEN_URL
    assert CLIENT_ID not in output
    assert CLIENT_SECRET not in output
    assert ACCESS_TOKEN not in output
