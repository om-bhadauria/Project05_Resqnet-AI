"""Phase 3B: Read-only Supabase connectivity and schema preflight.

Establishes a real connection to the configured Supabase PostgreSQL database
and performs a comprehensive read-only inspection:
  - Basic connectivity (SELECT 1)
  - Database identity (current_database, current_user, version)
  - SSL connection verification
  - Public-schema table inventory
  - Alembic revision check
  - Schema parity comparison against expected revision cdc98fdc5093

Never prints credentials. Never writes to any database or file.
Never calls any Alembic migration command.
Never makes any DDL or DML changes.

Usage (from repository root):
    python backend/scripts/supabase_preflight.py
    python backend/scripts/supabase_preflight.py --json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings


# -----------------------------------------------------------------------------
# Expected schema at Alembic head cdc98fdc5093
# 23 total tables (22 application + 1 alembic_version)
# -----------------------------------------------------------------------------
EXPECTED_TABLES: frozenset[str] = frozenset({
    "alembic_version",
    "alert_delivery_attempts",
    "alerts",
    "audit_events",
    "citizen_notification_preferences",
    "data_sources",
    "disaster_events",
    "event_source_records",
    "incident_evidence",
    "incidents",
    "organizations",
    "refresh_jobs",
    "rescue_task_assignments",
    "rescue_tasks",
    "rescue_teams",
    "satellite_acquisitions",
    "satellite_analysis_results",
    "satellite_aois",
    "satellite_flood_extents",
    "satellite_processing_jobs",
    "satellite_products",
    "scheduler_leases",
    "users",
})

ALEMBIC_HEAD = "cdc98fdc5093"

# Conservative inspection states - never claim migration safety from table names alone
INSPECTION_STATES = frozenset({
    "empty_target_requires_review",
    "partial_schema_requires_review",
    "schema_match_requires_revision_review",
    "already_at_head_requires_full_verification",
    "connection_failed",
})


def _mask_url(url: str) -> str:
    """Return a credential-free representation for safe display."""
    if "@" in url:
        driver_part = url.split("://")[0] if "://" in url else "db"
        rest = url.split("@", 1)[1]
        return f"{driver_part}://***:***@{rest}"
    return url


def _sanitize_error(raw: str) -> str:
    """Remove credential fragments from error messages before display."""
    # Strip anything that looks like a password in connection strings
    sanitized = re.sub(r":[^@/]+@", ":***@", raw)
    # Remove inline passwords from DSN strings (e.g. password=...)
    sanitized = re.sub(r"password=[^\s]+", "password=***", sanitized)
    return sanitized


def _verify_postgresql_url(db_url: str) -> tuple[bool, str]:
    """Verify the URL is a PostgreSQL URL before attempting connection.
    
    Returns:
        (is_postgresql, error_message_if_not)
    """
    try:
        url_obj = make_url(db_url)
        dialect = url_obj.get_backend_name()
        if dialect not in ("postgresql", "postgres"):
            return False, f"Configured URL uses dialect '{dialect}', expected 'postgresql' or 'postgres'."
        return True, ""
    except Exception as exc:
        return False, f"Invalid database URL: {exc}"


def run_preflight() -> dict[str, Any]:
    """Execute the full read-only preflight against the configured database.

    Returns a structured result dict. Credentials never appear in this dict.
    """
    # Load from project configuration (reads backend/.env if present)
    settings = Settings.from_environment(require_complete_satellite_credentials=False)
    db_url = settings.database_url

    # Pre-validate: must be PostgreSQL
    is_pg, pg_error = _verify_postgresql_url(db_url)

    result: dict[str, Any] = {
        "url_masked": _mask_url(db_url),
        "is_postgresql": is_pg,
        "connected": False,
        "ping_ok": False,
        "current_database": None,
        "current_user_masked": None,  # Only first chars revealed to avoid leaking project reference
        "server_version": None,
        "ssl_verified": None,
        "ssl_verification_note": "",
        "search_path": None,
        "existing_tables": [],
        "existing_table_count": 0,
        "alembic_revision": None,
        "expected_tables": sorted(EXPECTED_TABLES),
        "expected_alembic_head": ALEMBIC_HEAD,
        "missing_tables": [],
        "extra_tables": [],
        "schema_parity": "unknown",
        "inspection_state": "connection_failed",  # Conservative default
        "error": None,
        "error_category": None,
    }

    if not is_pg:
        result["error_category"] = "configuration_error"
        result["error"] = pg_error
        result["inspection_state"] = "connection_failed"
        return result

    engine = None
    try:
        # pool_pre_ping=True helps detect stale connections
        # connect_args timeout ensures we don't hang indefinitely
        engine = create_engine(
            db_url,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 10},
        )

        with engine.connect() as conn:
            result["connected"] = True

            # 1. Basic ping - read-only
            conn.execute(text("SELECT 1"))
            result["ping_ok"] = True

            # 2. Database identity - read-only
            result["current_database"] = conn.execute(
                text("SELECT current_database()")
            ).scalar()

            # Mask current_user: only reveal first 3 chars + '***' so it confirms
            # the right user is connected without leaking project reference
            raw_user = conn.execute(text("SELECT current_user")).scalar()
            if raw_user:
                result["current_user_masked"] = raw_user[:3] + "***"

            # 3. Server version - read-only
            result["server_version"] = conn.execute(text("SELECT version()")).scalar()

            # 4. SSL verification via pg_stat_ssl (read-only catalog table)
            # Note: This only confirms the *connection* is using SSL encryption.
            # It does NOT verify certificate validity, hostname matching, or CA trust.
            # Supabase Session Pooler enforces sslmode=require at the pooler layer.
            try:
                ssl_row = conn.execute(
                    text("SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()")
                ).fetchone()
                if ssl_row is not None:
                    result["ssl_verified"] = bool(ssl_row[0])
                    result["ssl_verification_note"] = (
                        "Connection encryption confirmed via pg_stat_ssl. "
                        "Certificate/hostname validation occurs at pooler layer (sslmode=require)."
                    )
                else:
                    result["ssl_verified"] = None
                    result["ssl_verification_note"] = (
                        "pg_stat_ssl returned no row for current pid; "
                        "SSL encryption enforced at pooler layer by sslmode=require."
                    )
            except Exception:
                result["ssl_verified"] = None
                result["ssl_verification_note"] = (
                    "pg_stat_ssl not accessible via Session Pooler; "
                    "SSL encryption enforced at pooler layer by sslmode=require in connection URI"
                )

            # 5. Search path - read-only
            result["search_path"] = conn.execute(
                text("SHOW search_path")
            ).scalar()

            # 6. Public schema table inventory (read-only catalog query)
            rows = conn.execute(
                text(
                    "SELECT tablename FROM pg_catalog.pg_tables "
                    "WHERE schemaname = 'public' ORDER BY tablename"
                )
            ).fetchall()
            existing = {row[0] for row in rows}
            result["existing_tables"] = sorted(existing)
            result["existing_table_count"] = len(existing)

            # 7. Alembic revision - read-only
            if "alembic_version" in existing:
                result["alembic_revision"] = conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                ).scalar()

            # 8. Schema parity analysis (table names ONLY)
            # WARNING: Table name matching alone does NOT verify:
            # - Column types, constraints, defaults, or indexes
            # - Foreign key definitions or cascade rules
            # - Trigger/function definitions
            # - Data integrity or content
            # - Alembic revision accuracy (could be manually set)
            # This inspection is NECESSARY but NOT SUFFICIENT for migration safety.
            missing = EXPECTED_TABLES - existing
            # Exclude alembic_version from "extra" check as it's always expected
            extra = existing - EXPECTED_TABLES
            result["missing_tables"] = sorted(missing)
            result["extra_tables"] = sorted(extra)

            # Conservative inspection states - never claim migration safety from table names alone
            if not existing:
                result["schema_parity"] = "empty_target"
                result["inspection_state"] = "empty_target_requires_review"
            elif missing:
                result["schema_parity"] = "partial_schema"
                result["inspection_state"] = "partial_schema_requires_review"
            elif result["alembic_revision"] == ALEMBIC_HEAD:
                result["schema_parity"] = "fully_migrated"
                result["inspection_state"] = "already_at_head_requires_full_verification"
            else:
                result["schema_parity"] = "schema_match_no_revision"
                result["inspection_state"] = "schema_match_requires_revision_review"

    except SQLAlchemyError as exc:
        result["error_category"] = "sqlalchemy_error"
        result["error"] = _sanitize_error(str(exc))
        result["inspection_state"] = "connection_failed"
    except OSError as exc:
        result["error_category"] = "network_error"
        result["error"] = _sanitize_error(str(exc))
        result["inspection_state"] = "connection_failed"
    except Exception as exc:
        result["error_category"] = "unexpected_error"
        result["error"] = _sanitize_error(str(exc))
        result["inspection_state"] = "connection_failed"
    finally:
        # Ensure engine is always disposed to release connection pool
        if engine is not None:
            try:
                engine.dispose()
            except Exception:
                pass

    return result


def _sanitize_error(raw: str) -> str:
    """Remove credential fragments from error messages before display."""
    # Strip anything that looks like a password in connection strings
    sanitized = re.sub(r":[^@/]+@", ":***@", raw)
    # Remove inline passwords from DSN strings (e.g. password=...)
    sanitized = re.sub(r"password=[^\s]+", "password=***", sanitized)
    return sanitized


def print_human_report(result: dict[str, Any]) -> None:
    print("=" * 60)
    print("RESQNET-AI — Phase 3B: Supabase Preflight Report")
    print("=" * 60)
    print(f"Target (redacted): {result['url_masked']}")
    print(f"Connected:         {result['connected']}")
    print(f"Ping OK:           {result['ping_ok']}")
    print(f"Current Database:  {result.get('current_database') or 'N/A'}")
    print(f"User (masked):     {result.get('current_user_masked') or 'N/A'}")
    print(f"Server Version:    {result.get('server_version') or 'N/A'}")
    ssl_v = result.get("ssl_verified")
    ssl_label = "Yes" if ssl_v else ("Unverified (see note)" if ssl_v is None else "No")
    print(f"SSL Active:        {ssl_label}")
    print(f"SSL Note:          {result.get('ssl_verification_note')}")
    print(f"Search Path:       {result.get('search_path')}")
    print(f"Existing Tables:   {result['existing_table_count']}")
    if result["existing_tables"]:
        for t in result["existing_tables"]:
            marker = " (expected)" if t in EXPECTED_TABLES else " (unexpected)"
            print(f"  - {t}{marker}")
    else:
        print("  (empty public schema)")
    print(f"Alembic Revision:  {result.get('alembic_revision') or 'None'}")
    print(f"Expected Revision: {result['expected_alembic_head']}")
    print(f"Missing Tables:    {result['missing_tables'] or 'None'}")
    print(f"Extra Tables:      {result['extra_tables'] or 'None'}")
    print(f"Schema Parity:     {result['schema_parity']}")
    print(f"Inspection State:  {result['inspection_state']}")
    print()
    print("IMPORTANT: Table-name inspection alone cannot certify migration safety.")
    print("Column types, constraints, indexes, FKs, triggers, data integrity,")
    print("and actual Alembic history must be independently verified.")
    if result.get("error"):
        print(f"Error Category:    {result.get('error_category')}")
        print(f"Error (sanitized): {result.get('error')}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="RESQNET-AI Phase 3B — Read-only Supabase preflight"
    )
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    args = parser.parse_args()

    result = run_preflight()

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print_human_report(result)

    # Exit code: 0 = connected, 1 = connection failed or not PostgreSQL
    return 0 if result["connected"] else 1


if __name__ == "__main__":
    sys.exit(main())