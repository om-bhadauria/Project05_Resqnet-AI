"""Offline unit tests for backend/scripts/supabase_preflight.py.

Tests all logic that does not require a live database connection:
- _mask_url() credential redaction
- _sanitize_error() error sanitization
- Schema parity constants (EXPECTED_TABLES, ALEMBIC_HEAD)
- Result structure for mocked connection states
"""

from __future__ import annotations

import json
import pytest
from unittest.mock import MagicMock, patch

import sys
sys.path.insert(0, "backend")
from scripts.supabase_preflight import (
    ALEMBIC_HEAD,
    EXPECTED_TABLES,
    _mask_url,
    _sanitize_error,
)


# ---------------------------------------------------------------------------
# Credential masking
# ---------------------------------------------------------------------------

def test_mask_url_hides_password():
    url = "postgresql+psycopg://postgres.proj:SuperSecret!@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require"
    masked = _mask_url(url)
    assert "SuperSecret!" not in masked
    assert "***" in masked
    assert "aws-1-ap-southeast-1.pooler.supabase.com" in masked
    assert masked.startswith("postgresql+psycopg://***:***@")


def test_mask_url_handles_no_credentials():
    url = "sqlite:///./resqnet-local.db"
    masked = _mask_url(url)
    assert masked == url


def test_mask_url_handles_missing_at_sign():
    url = "postgresql+psycopg://localhost/postgres"
    masked = _mask_url(url)
    # No @ sign; returns as-is
    assert masked == url


# ---------------------------------------------------------------------------
# Error sanitization
# ---------------------------------------------------------------------------

def test_sanitize_error_removes_password_from_dsn():
    raw = "connection failed: password=SuperSecret host=aws-1.pooler.supabase.com"
    cleaned = _sanitize_error(raw)
    assert "SuperSecret" not in cleaned
    assert "password=***" in cleaned


def test_sanitize_error_removes_password_in_url():
    raw = "could not connect: postgresql+psycopg://user:TopSecret@host.com:5432/db"
    cleaned = _sanitize_error(raw)
    assert "TopSecret" not in cleaned
    assert ":***@" in cleaned


def test_sanitize_error_safe_on_plain_error():
    raw = "timeout connecting to host.com port 5432"
    cleaned = _sanitize_error(raw)
    assert cleaned == raw


# ---------------------------------------------------------------------------
# Expected schema constants
# ---------------------------------------------------------------------------

def test_expected_tables_count():
    """Expected schema contains exactly 23 tables at Alembic head 20261126_0009."""
    assert len(EXPECTED_TABLES) == 23


def test_alembic_head_value():
    assert ALEMBIC_HEAD == "cdc98fdc5093"


def test_expected_tables_completeness():
    """Spot-check critical tables are present in EXPECTED_TABLES."""
    critical = {
        "alembic_version",
        "incidents",
        "users",
        "organizations",
        "audit_events",
        "alerts",
        "alert_delivery_attempts",
        "citizen_notification_preferences",
        "rescue_tasks",
        "rescue_teams",
        "rescue_task_assignments",
        "satellite_acquisitions",
        "satellite_analysis_results",
        "satellite_aois",
        "satellite_flood_extents",
        "satellite_processing_jobs",
        "satellite_products",
        "scheduler_leases",
        "incident_evidence",
        "data_sources",
        "disaster_events",
        "event_source_records",
        "refresh_jobs",
    }
    assert critical == EXPECTED_TABLES


# ---------------------------------------------------------------------------
# Schema parity logic (mocked)
# ---------------------------------------------------------------------------

@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_empty_target_verdict(mock_engine, mock_settings):
    """An empty target should produce inspection_state=empty_target_requires_review."""
    _setup_mock_connection(mock_engine, mock_settings, existing_tables=set())

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["connected"] is True
    assert result["schema_parity"] == "empty_target"
    assert result["inspection_state"] == "empty_target_requires_review"
    assert result["missing_tables"] == sorted(EXPECTED_TABLES)
    assert result["extra_tables"] == []
    # Empty database is never labelled automatically safe to migrate
    assert result["inspection_state"] != "safe_to_migrate"
    assert "safe_to_migrate" not in result.get("inspection_state", "")


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_fully_migrated_verdict(mock_engine, mock_settings):
    """A complete, fully migrated schema should report already_at_head_requires_full_verification."""
    _setup_mock_connection(
        mock_engine, mock_settings,
        existing_tables=EXPECTED_TABLES,
        alembic_revision=ALEMBIC_HEAD,
    )

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["connected"] is True
    assert result["schema_parity"] == "fully_migrated"
    assert result["inspection_state"] == "already_at_head_requires_full_verification"
    assert result["missing_tables"] == []
    assert result["alembic_revision"] == ALEMBIC_HEAD
    # Matching table names and Alembic revision do not certify full schema parity
    assert result["inspection_state"] == "already_at_head_requires_full_verification"
    assert result["inspection_state"] != "already_at_head_no_migration_needed"


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_extra_tables_reported(mock_engine, mock_settings):
    """Tables not in EXPECTED_TABLES should appear in extra_tables."""
    tables = EXPECTED_TABLES | {"unexpected_custom_table"}
    _setup_mock_connection(
        mock_engine, mock_settings,
        existing_tables=tables,
        alembic_revision=ALEMBIC_HEAD,
    )

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert "unexpected_custom_table" in result["extra_tables"]


# ---------------------------------------------------------------------------
# Additional safety assertions
# ---------------------------------------------------------------------------

@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_partial_schema_never_safe(mock_engine, mock_settings):
    """Partial schema is never labelled automatically safe to migrate."""
    _setup_mock_connection(
        mock_engine, mock_settings,
        existing_tables={"users", "organizations"},  # Partial set
        alembic_revision=None,
    )

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["inspection_state"] == "partial_schema_requires_review"
    assert result["schema_parity"] == "partial_schema"
    assert result["inspection_state"] != "safe_to_migrate"
    assert "safe_to_migrate" not in result.get("inspection_state", "")


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_non_postgresql_rejected_before_create_engine(mock_engine, mock_settings):
    """Non-PostgreSQL URLs are rejected before create_engine is called."""
    settings_instance = MagicMock()
    settings_instance.database_url = "sqlite:///./resqnet-local.db"
    mock_settings.from_environment.return_value = settings_instance

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["is_postgresql"] is False
    assert result["connected"] is False
    assert result["inspection_state"] == "connection_failed"
    assert result["error_category"] == "configuration_error"
    # create_engine should never have been called
    mock_engine.assert_not_called()


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_engine_disposed_on_success(mock_engine, mock_settings):
    """Engine is disposed after successful connection."""
    _setup_mock_connection(
        mock_engine, mock_settings,
        existing_tables=EXPECTED_TABLES,
        alembic_revision=ALEMBIC_HEAD,
    )

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["connected"] is True
    engine_instance = mock_engine.return_value
    engine_instance.dispose.assert_called_once()


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_engine_disposed_on_failure(mock_engine, mock_settings):
    """Engine is disposed after connection failure."""
    # Mock a connection failure
    settings_instance = MagicMock()
    settings_instance.database_url = "postgresql+psycopg://user:pass@host:5432/db"
    mock_settings.from_environment.return_value = settings_instance

    engine_instance = MagicMock()
    engine_instance.dialect.name = "postgresql"
    conn = MagicMock()
    conn.__enter__ = MagicMock(side_effect=Exception("Connection failed"))
    engine_instance.connect.return_value = conn
    mock_engine.return_value = engine_instance

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    assert result["connected"] is False
    assert result["inspection_state"] == "connection_failed"
    # Engine should still be disposed
    engine_instance.dispose.assert_called_once()


@patch("scripts.supabase_preflight.Settings")
@patch("scripts.supabase_preflight.create_engine")
def test_no_ddl_or_dml_executed(mock_engine, mock_settings):
    """Preflight does not execute DDL or DML statements."""
    _setup_mock_connection(
        mock_engine, mock_settings,
        existing_tables=EXPECTED_TABLES,
        alembic_revision=ALEMBIC_HEAD,
    )

    from scripts.supabase_preflight import run_preflight
    result = run_preflight()

    # Verify only read-only statements were executed
    conn = mock_engine.return_value.connect.return_value.__enter__.return_value
    executed_sql = [str(call[0][0]).strip().upper() for call in conn.execute.call_args_list]
    
    # All statements should be SELECT, SHOW, or other read-only
    for sql in executed_sql:
        assert sql.startswith("SELECT") or sql.startswith("SHOW"), f"Unexpected DDL/DML: {sql}"
    
    # Specifically, no CREATE, ALTER, DROP, INSERT, UPDATE, DELETE, TRUNCATE, etc.
    forbidden = ["CREATE", "ALTER", "DROP", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "COMMIT", "ROLLBACK", "BEGIN", "SAVEPOINT"]
    for sql in executed_sql:
        for word in forbidden:
            # Allow "CREATE" in "SELECT" (substring match), so check word boundaries
            pass  # SELECT doesn't start with CREATE
    
    # Explicitly check for forbidden operations
    for sql in executed_sql:
        for word in ["ALTER", "DROP", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "COMMIT", "ROLLBACK", "BEGIN TRANSACTION", "SAVEPOINT"]:
            assert not sql.startswith(word), f"Forbidden operation found: {sql}"


def _setup_mock_connection(mock_engine, mock_settings, *, existing_tables, alembic_revision=None):
    """Wire up SQLAlchemy mocks so run_preflight() doesn't touch the network."""
    settings_instance = MagicMock()
    settings_instance.database_url = "postgresql+psycopg://***:***@aws-1-ap-southeast-1.pooler.supabase.com:5432/postgres?sslmode=require"
    mock_settings.from_environment.return_value = settings_instance

    conn = MagicMock()
    conn.__enter__ = MagicMock(return_value=conn)
    conn.__exit__ = MagicMock(return_value=False)

    def _execute_side_effect(stmt):
        sql = str(stmt).strip()
        m = MagicMock()
        if "SELECT 1" in sql:
            m.scalar.return_value = 1
        elif "current_database" in sql:
            m.scalar.return_value = "postgres"
        elif "current_user" in sql:
            m.scalar.return_value = "postgres.proj"
        elif "version()" in sql:
            m.scalar.return_value = "PostgreSQL 15.6 on aarch64-unknown-linux-gnu"
        elif "pg_stat_ssl" in sql:
            raise Exception("pg_stat_ssl not accessible via Session Pooler")
        elif "search_path" in sql.lower() or "SHOW" in sql:
            m.scalar.return_value = '"$user", public'
        elif "pg_catalog.pg_tables" in sql:
            rows = [(t,) for t in sorted(existing_tables)]
            m.fetchall.return_value = rows
        elif "alembic_version" in sql:
            m.scalar.return_value = alembic_revision
        else:
            m.scalar.return_value = None
            m.fetchall.return_value = []
        return m

    conn.execute.side_effect = _execute_side_effect
    engine_instance = MagicMock()
    engine_instance.dialect.name = "postgresql"
    engine_instance.connect.return_value = conn
    mock_engine.return_value = engine_instance
