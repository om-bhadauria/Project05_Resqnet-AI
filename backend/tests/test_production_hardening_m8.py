"""Tests for Milestone 8 Backend Production Hardening: Health Probes, Security Headers & Logging."""

from __future__ import annotations

import logging
from pathlib import Path
from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.core.logging import JsonLogFormatter, redact_sensitive
from app.core.models import Base
from app.main import create_app
from app.storage.config import StorageConfig, StorageConfigurationError
from tests.conftest import settings_for


def test_health_liveness_and_readiness_endpoints(tmp_path: Path):
    db_path = tmp_path / "hardening_health.db"
    settings = settings_for(db_path)
    app = create_app(settings)
    Base.metadata.create_all(app.state.database.engine)

    with TestClient(app) as client:
        # Root health probes
        live_res = client.get("/health/live")
        assert live_res.status_code == 200
        assert live_res.json()["status"] == "ok"

        ready_res = client.get("/health/ready")
        assert ready_res.status_code == 200
        data = ready_res.json()["data"]
        assert data["status"] == "ready"
        assert data["checks"]["database"] == "connected"

        # Api v1 health probes
        api_live = client.get("/api/v1/health/live")
        assert api_live.status_code == 200
        assert api_live.json()["status"] == "ok"

        api_ready = client.get("/api/v1/health/ready")
        assert api_ready.status_code == 200
        assert api_ready.json()["data"]["status"] == "ready"


def test_production_security_headers(tmp_path: Path):
    db_path = tmp_path / "headers_dev.db"
    dev_settings = settings_for(db_path)
    dev_app = create_app(dev_settings)
    Base.metadata.create_all(dev_app.state.database.engine)

    with TestClient(dev_app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.headers["X-Content-Type-Options"] == "nosniff"
        assert res.headers["X-Frame-Options"] == "DENY"
        assert res.headers["X-XSS-Protection"] == "1; mode=block"
        assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
        assert "X-Request-ID" in res.headers
        # HSTS only on production
        assert "Strict-Transport-Security" not in res.headers

    # Production settings (explicitly portable across Linux/Windows CI runners)
    prod_settings = Settings(
        app_name="RESQNET AI Production Test",
        environment="production",
        database_url="sqlite:///" + db_path.as_posix(),
        token_secret="production-secret-must-be-long-and-explicit",
        token_ttl_minutes=15,
        cors_origins=("https://dashboard.resqnet.example.com",),
        seed_demo_data=False,
        demo_password="unused",
        storage_enabled=False,
        storage_root=str(tmp_path / "prod-storage"),
    )
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        assert res.headers["Strict-Transport-Security"] == "max-age=31536000; includeSubDomains"


def test_storage_config_requires_absolute_root_only_when_enabled(tmp_path: Path):
    disabled = StorageConfig(
        enabled=False,
        root=Path("relative/disabled-storage"),
        quota_bytes=1024,
        reserve_bytes=256,
        max_product_bytes=512,
        work_cap_bytes=512,
    ).validate()
    assert disabled.enabled is False

    with pytest.raises(StorageConfigurationError, match="absolute path"):
        StorageConfig(
            enabled=True,
            root=Path("relative/enabled-storage"),
            quota_bytes=1024,
            reserve_bytes=256,
            max_product_bytes=512,
            work_cap_bytes=512,
        ).validate()

    enabled = StorageConfig(
        enabled=True,
        root=tmp_path.resolve() / "storage",
        quota_bytes=1024,
        reserve_bytes=256,
        max_product_bytes=512,
        work_cap_bytes=512,
    ).validate()
    assert enabled.enabled is True


def test_structured_json_logging_and_redaction():
    formatter = JsonLogFormatter(service_name="resqnet-ai-api")

    record = logging.LogRecord(
        name="resqnet.test",
        level=logging.INFO,
        pathname="test.py",
        lineno=10,
        msg="User authenticated with Bearer eyJhbGciOiJIUzI1NiJ9.test and password='supersecretpassword' phone=+919876543210",
        args=(),
        exc_info=None,
    )
    record.request_id = "test-uuid-1234"

    formatted = formatter.format(record)
    assert "eyJhbGciOiJIUzI1NiJ9" not in formatted
    assert "supersecretpassword" not in formatted
    assert "9876543210" not in formatted
    assert "[REDACTED]" in formatted
    assert "test-uuid-1234" in formatted
    assert "resqnet-ai-api" in formatted
