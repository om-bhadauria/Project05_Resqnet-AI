"""Tests for Milestone 8 Database Readiness, Pooling, and Health Verification."""

from __future__ import annotations

import os
from pathlib import Path
import pytest
from alembic.config import Config
from alembic import command

from app.core.database import Database
from app.core.db_check import check_database, _mask_url


def test_mask_url():
    assert _mask_url("sqlite:///./local.db") == "sqlite:///./local.db"
    assert _mask_url("postgresql+psycopg://myuser:secretpassword@db.prod.internal:5432/resqnet") == (
        "postgresql+psycopg://***:***@db.prod.internal:5432/resqnet"
    )


def test_db_check_empty_database(tmp_path: Path):
    db_file = tmp_path / "empty.db"
    db_url = "sqlite:///" + db_file.as_posix()

    # Database file exists but has no tables
    Database(db_url)

    res = check_database(db_url)
    assert res["connected"] is True
    assert res["dialect"] == "sqlite"
    assert res["status"] == "incomplete_schema"
    assert "users" in res["missing_required_tables"]
    assert res["alembic_revision"] is None


def test_db_check_migrated_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "migrated.db"
    db_url = "sqlite:///" + db_file.as_posix()
    monkeypatch.setenv("RESQNET_DATABASE_URL", db_url)

    # Run Alembic migrations to head
    repo_root = Path(__file__).resolve().parents[2]
    alembic_ini = repo_root / "backend" / "alembic.ini"
    migrations_dir = repo_root / "backend" / "migrations"

    cfg = Config(str(alembic_ini))
    cfg.set_main_option("sqlalchemy.url", db_url)
    cfg.set_main_option("script_location", str(migrations_dir))

    command.upgrade(cfg, "head")

    res = check_database(db_url)
    assert res["missing_required_tables"] == []
    assert res["connected"] is True
    assert res["dialect"] == "sqlite"
    assert res["status"] == "healthy"
    assert res["alembic_revision"] == "20261126_0009"
    assert "incidents" in res["tables_found"]
    assert "alerts" in res["tables_found"]
    assert "alert_delivery_attempts" in res["tables_found"]
    assert "citizen_notification_preferences" in res["tables_found"]
    assert "scheduler_leases" in res["tables_found"]


def test_db_check_unreachable_url():
    res = check_database("postgresql+psycopg://invalid:invalid@127.0.0.1:59999/nonexistent")
    assert res["connected"] is False
    assert res["status"] == "connection_failed"
    assert res["error"] is not None


def test_database_connection_pooling_kwargs():
    # Verify PostgreSQL pooling configuration compiles
    db = Database(
        "sqlite:///:memory:",
        pool_size=15,
        max_overflow=25,
        pool_timeout=45.0,
        pool_recycle=3600,
    )
    with db.session() as session:
        from sqlalchemy import text
        res = session.execute(text("SELECT 1")).scalar()
        assert res == 1
