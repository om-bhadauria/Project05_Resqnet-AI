"""Phase 2B.1A offline CDSE preflight tests.

Every test uses an explicit configuration and a temporary storage root. No
test authenticates, requests a token, calls STAC/OData/S3, or downloads data.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import Settings
from app.satellite.authentication import AuthenticationVerification
from app.satellite.preflight import (
    ReadinessStatus,
    build_cdse_readiness,
    redact_text,
)
from app.satellite.preflight_cli import main as preflight_main
from app.storage.config import GIB, STORAGE_DIRECTORIES, StorageConfig
from app.storage.service import StorageService
from tests.conftest import settings_for


CLIENT_ID = "dummy-client-id-2b1a"
CLIENT_SECRET = "dummy-client-secret-2b1a"


def _layout(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for name in STORAGE_DIRECTORIES:
        (root / name).mkdir(exist_ok=True)
    return root


def _settings(tmp_path: Path, **overrides) -> Settings:
    base = settings_for(tmp_path / "preflight.db")
    _layout(Path(base.storage_root))
    values = {
        "satellite_provider": "copernicus_cdse",
        "satellite_client_id": CLIENT_ID,
        "satellite_client_secret": CLIENT_SECRET,
        "satellite_live_discovery_authorized": False,
    }
    values.update(overrides)
    return replace(base, **values)


def _verified() -> AuthenticationVerification:
    return AuthenticationVerification(
        attempted=True,
        authorized=True,
        verified=True,
        outcome="verified",
        detail="CDSE issued an OAuth access token for the configured client.",
        expires_in_seconds=300,
        performed_at=datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc),
    )


def _failed(outcome: str = "invalid_credentials") -> AuthenticationVerification:
    return AuthenticationVerification(
        attempted=True,
        authorized=True,
        verified=False,
        outcome=outcome,
        detail="The CDSE identity service rejected the OAuth client credentials.",
        performed_at=datetime(2026, 11, 1, 9, 0, tzinfo=timezone.utc),
    )


def _service(
    settings: Settings,
    *,
    total: int = 40 * GIB,
    free: int = 20 * GIB,
) -> StorageService:
    config = StorageConfig.from_settings(settings)
    return StorageService(
        config,
        disk_usage=lambda path: SimpleNamespace(
            total=total, free=free, used=max(0, total - free)
        ),
    )


def test_disabled_provider_is_not_configured(tmp_path: Path) -> None:
    settings = replace(
        settings_for(tmp_path / "preflight.db"),
        satellite_provider="disabled",
        satellite_client_id="",
        satellite_client_secret="",
    )

    report = build_cdse_readiness(settings)

    assert report.status is ReadinessStatus.NOT_CONFIGURED
    assert report.authentication.configured is False
    assert report.authentication.verified is False
    assert report.catalog_adapter.available is False
    assert report.network_calls_made is False
    assert "satellite_provider_disabled" in report.blockers


def test_missing_credentials_are_reported_as_not_configured(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_client_id="",
        satellite_client_secret="",
    )

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.NOT_CONFIGURED
    assert report.configuration_status == "missing_credentials"
    assert "copernicus_client_id_missing_or_invalid" in report.blockers
    assert "copernicus_client_secret_missing_or_invalid" in report.blockers
    assert report.authentication.configured is False
    assert report.authentication.verified is False


def test_partial_credentials_are_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_client_secret="")

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.BLOCKED
    assert "copernicus_client_secret_missing_or_invalid" in report.blockers
    assert report.authentication.configured is False
    assert report.catalog_adapter.available is False


def test_valid_configuration_shape_does_not_claim_authentication(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.CONFIGURED_NOT_VERIFIED
    assert report.authentication.configured is True
    assert report.authentication.verified is False
    assert "not been verified" in report.authentication.detail
    assert report.catalog_adapter.available is True
    assert report.live_discovery_authorized is False
    assert report.network_calls_made is False


def test_authorization_flag_alone_does_not_prove_authentication(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_discovery_authorized=True)

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.CONFIGURED_NOT_VERIFIED
    assert report.authentication.verified is False
    assert report.authentication.outcome == "not_attempted"
    assert report.storage.ready is True
    assert report.blockers == ()


def test_verified_authentication_without_discovery_authorization(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_discovery_authorized=False)

    report = build_cdse_readiness(
        settings,
        storage_service=_service(settings),
        verification=_verified(),
    )

    assert report.status is ReadinessStatus.AUTHENTICATED_NOT_AUTHORIZED
    assert report.authentication.verified is True
    assert report.authentication.verified_at is not None
    assert report.authentication.expires_in_seconds == 300
    assert report.live_discovery_authorized is False
    assert report.network_calls_made is True


def test_verified_authentication_and_authorization_are_ready(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_discovery_authorized=True)

    report = build_cdse_readiness(
        settings,
        storage_service=_service(settings),
        verification=_verified(),
    )

    assert report.status is ReadinessStatus.READY_FOR_AUTHORIZED_DISCOVERY
    assert report.authentication.verified is True
    assert report.blockers == ()


def test_failed_authentication_is_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_discovery_authorized=True)

    report = build_cdse_readiness(
        settings,
        storage_service=_service(settings),
        verification=_failed(),
    )

    assert report.status is ReadinessStatus.BLOCKED
    assert "cdse_authentication_failed" in report.blockers
    assert report.authentication.verified is False
    assert report.authentication.outcome == "invalid_credentials"


def test_authorized_configuration_with_missing_storage_is_blocked(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "absent-storage"
    settings = _settings(
        tmp_path,
        satellite_live_discovery_authorized=True,
        storage_root=str(missing),
    )

    report = build_cdse_readiness(settings)

    assert report.status is ReadinessStatus.BLOCKED
    assert "storage_root_missing" in report.blockers
    assert report.storage.ready is False


def test_incomplete_storage_layout_is_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_live_discovery_authorized=True)
    root = Path(settings.storage_root)
    (root / "work").rmdir()

    report = build_cdse_readiness(settings)

    assert report.status is ReadinessStatus.BLOCKED
    assert "storage_layout_incomplete" in report.blockers


def test_insufficient_free_capacity_is_blocked(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_live_discovery_authorized=True,
        storage_reserve_bytes=10 * GIB,
        storage_max_product_bytes=3 * GIB,
    )
    service = _service(settings, free=5 * GIB)

    report = build_cdse_readiness(settings, storage_service=service)

    assert report.status is ReadinessStatus.BLOCKED
    assert "storage_free_below_reserve" in report.blockers
    assert report.storage.reserve_satisfied is False


def test_reserve_is_enforced_for_product_headroom(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_live_discovery_authorized=True,
        storage_reserve_bytes=10 * GIB,
        storage_max_product_bytes=3 * GIB,
    )
    service = _service(settings, free=10 * GIB + 1)

    report = build_cdse_readiness(settings, storage_service=service)

    assert report.status is ReadinessStatus.BLOCKED
    assert report.storage.reserve_satisfied is True
    assert report.storage.product_headroom_satisfied is False
    assert "storage_insufficient_product_headroom" in report.blockers

    enough = _service(settings, free=13 * GIB)
    ready = build_cdse_readiness(
        settings, storage_service=enough, verification=_verified()
    )
    assert ready.status is ReadinessStatus.READY_FOR_AUTHORIZED_DISCOVERY
    assert ready.storage.free_above_reserve_bytes == 3 * GIB


def test_impossible_product_quota_relationship_is_blocked(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_live_discovery_authorized=True,
        storage_quota_bytes=2 * GIB,
        storage_reserve_bytes=0,
        storage_max_product_bytes=3 * GIB,
        storage_work_cap_bytes=1 * GIB,
    )
    # The direct settings bypass the environment check, so preflight must
    # report the impossible per-product/quota relationship as a blocker.
    report = build_cdse_readiness(settings)

    assert report.status is ReadinessStatus.BLOCKED
    assert "storage_configuration_invalid" in report.blockers


def test_disabled_storage_is_blocked(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_live_discovery_authorized=True,
        storage_enabled=False,
    )

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.BLOCKED
    assert "storage_disabled" in report.blockers


def test_invalid_catalog_url_shape_is_blocked(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path,
        satellite_catalog_url="http://catalog.example.test/search",
    )

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.BLOCKED
    assert "satellite_catalog_url_invalid" in report.blockers
    assert report.catalog_adapter.catalog_url_shape_valid is False
    assert report.catalog_adapter.available is False


def test_placeholder_credentials_are_blocked(tmp_path: Path) -> None:
    settings = _settings(tmp_path, satellite_client_secret="changeme")

    report = build_cdse_readiness(settings, storage_service=_service(settings))

    assert report.status is ReadinessStatus.BLOCKED
    assert "copernicus_client_secret_missing_or_invalid" in report.blockers


def test_secret_redaction_scrubs_known_and_token_like_values(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    text = (
        f"client_id={CLIENT_ID} client_secret={CLIENT_SECRET} "
        "Authorization: Bearer opaque-token-value "
        "https://user:password@catalog.example.test/search"
    )

    redacted = redact_text(text, settings)

    assert CLIENT_ID not in redacted
    assert CLIENT_SECRET not in redacted
    assert "opaque-token-value" not in redacted
    assert "user:password" not in redacted
    assert "[REDACTED]" in redacted


def test_report_and_settings_repr_contain_no_secret_material(tmp_path: Path) -> None:
    settings = _settings(
        tmp_path, satellite_live_discovery_authorized=True
    )

    report = build_cdse_readiness(settings, storage_service=_service(settings))
    serialized = json.dumps(report.as_dict())

    assert CLIENT_ID not in serialized
    assert CLIENT_SECRET not in serialized
    assert CLIENT_SECRET not in repr(settings)
    assert CLIENT_ID not in repr(settings)
    assert str(settings.storage_root) not in serialized


def test_preflight_makes_no_network_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(
        tmp_path, satellite_live_discovery_authorized=True
    )
    calls: list[object] = []

    def guard(*args, **kwargs):
        calls.append(args)
        raise AssertionError("preflight attempted a network call")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket, "create_connection", guard)
    monkeypatch.setattr(httpx.Client, "send", guard)

    offline = build_cdse_readiness(settings, storage_service=_service(settings))
    report = build_cdse_readiness(
        settings, storage_service=_service(settings), verification=_verified()
    )

    assert calls == []
    assert offline.network_calls_made is False
    assert offline.status is ReadinessStatus.CONFIGURED_NOT_VERIFIED
    # A supplied verification reports the earlier attempt; building the
    # report still makes no request of its own.
    assert report.network_calls_made is True
    assert report.status is ReadinessStatus.READY_FOR_AUTHORIZED_DISCOVERY


def test_cli_reports_offline_status_without_secrets(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _settings(tmp_path)
    root = Path(settings.storage_root)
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
    monkeypatch.setenv("RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED", "false")

    exit_code = preflight_main(["--json"])
    output = capsys.readouterr().out

    assert exit_code == 2
    payload = json.loads(output)
    assert payload["status"] == "CONFIGURED_NOT_VERIFIED"
    assert payload["authentication"]["verified"] is False
    assert payload["network_calls_made"] is False
    assert CLIENT_ID not in output
    assert CLIENT_SECRET not in output


def test_relaxed_environment_loader_reports_incomplete_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESQNET_ENV", "test")
    monkeypatch.setenv("RESQNET_SATELLITE_PROVIDER", "copernicus_cdse")
    monkeypatch.delenv("RESQNET_COPERNICUS_CLIENT_ID", raising=False)
    monkeypatch.delenv("RESQNET_COPERNICUS_CLIENT_SECRET", raising=False)

    with pytest.raises(RuntimeError):
        Settings.from_environment()

    settings = Settings.from_environment(
        require_complete_satellite_credentials=False
    )
    assert settings.satellite_provider == "copernicus_cdse"
    assert settings.satellite_client_id == ""
    assert settings.satellite_client_secret == ""


def test_default_authorization_is_false(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESQNET_ENV", "test")
    monkeypatch.setenv("RESQNET_SATELLITE_PROVIDER", "disabled")
    monkeypatch.delenv("RESQNET_SATELLITE_LIVE_DISCOVERY_AUTHORIZED", raising=False)
    monkeypatch.delenv("RESQNET_SATELLITE_LIVE_AUTH_AUTHORIZED", raising=False)

    settings = Settings.from_environment()

    assert settings.satellite_live_discovery_authorized is False
    assert settings.satellite_live_auth_authorized is False
