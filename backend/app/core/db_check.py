"""Database readiness and health check CLI utility for RESQNET-AI.

Usage::

    # From backend/ directory:
    python -m app.core.db_check
    python -m app.core.db_check --json

Exit code 0 indicates healthy database connectivity and schema presence.
Non-zero indicates connection failure, missing tables, or unmigrated schema.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings


REQUIRED_TABLES = frozenset({
    "organizations",
    "users",
    "incidents",
    "incident_evidence",
    "rescue_teams",
    "rescue_tasks",
    "alerts",
    "alert_delivery_attempts",
    "disaster_events",
    "event_source_records",
    "scheduler_leases",
    "audit_events",
})


def check_database(database_url: str) -> dict[str, Any]:
    """Execute deep health and readiness verification against a database URL."""
    result: dict[str, Any] = {
        "status": "unhealthy",
        "dialect": "unknown",
        "url_masked": _mask_url(database_url),
        "connected": False,
        "spatial_backend": "unknown",
        "postgis_available": False,
        "postgis_version": None,
        "tables_found": [],
        "missing_required_tables": [],
        "alembic_revision": None,
        "error": None,
    }

    try:
        is_sqlite = database_url.startswith("sqlite")
        connect_args = {"check_same_thread": False} if is_sqlite else {"connect_timeout": 3}
        engine = create_engine(database_url, connect_args=connect_args)

        with engine.connect() as conn:
            # 1. Basic Ping
            conn.execute(text("SELECT 1"))
            result["connected"] = True
            result["dialect"] = engine.dialect.name

            # 2. Check PostGIS if PostgreSQL
            if engine.dialect.name == "postgresql":
                try:
                    with conn.begin_nested():
                        gis_row = conn.execute(
                            text("SELECT postgis_version();")
                        ).scalar()
                        if gis_row:
                            result["postgis_available"] = True
                            result["postgis_version"] = str(gis_row)
                            result["spatial_backend"] = "postgis"
                        else:
                            result["spatial_backend"] = "standard_postgresql"
                except Exception:
                    result["postgis_available"] = False
                    result["spatial_backend"] = "standard_postgresql"
            else:
                result["spatial_backend"] = "sqlite"

            # 3. Inspect Tables
            inspector = inspect(engine)
            existing_tables = set(inspector.get_table_names())
            result["tables_found"] = sorted(existing_tables)

            missing = REQUIRED_TABLES - existing_tables
            result["missing_required_tables"] = sorted(missing)

            # 4. Check Alembic Version
            if "alembic_version" in existing_tables:
                rev = conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                ).scalar()
                result["alembic_revision"] = rev

            if not missing:
                result["status"] = "healthy"
            else:
                result["status"] = "incomplete_schema"

    except Exception as exc:
        result["error"] = str(exc)
        result["status"] = "connection_failed"

    return result


def _mask_url(url: str) -> str:
    if "@" in url:
        prefix, rest = url.split("@", 1)
        driver_part = prefix.split("://")[0] if "://" in prefix else "db"
        return f"{driver_part}://***:***@{rest}"
    return url


def main() -> int:
    parser = argparse.ArgumentParser(description="RESQNET-AI Database Readiness Check")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON")
    parser.add_argument("--url", type=str, default=None, help="Explicit database URL override")
    args = parser.parse_args()

    db_url = args.url or os.getenv("RESQNET_DATABASE_URL")
    if not db_url:
        settings = Settings.from_environment(require_complete_satellite_credentials=False)
        db_url = settings.database_url

    res = check_database(db_url)

    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"=== RESQNET-AI Database Readiness Check ===")
        print(f"Target:    {res['url_masked']}")
        print(f"Dialect:   {res['dialect']}")
        print(f"Connected: {res['connected']}")
        print(f"Status:    {res['status']}")
        if res.get("postgis_available"):
            print(f"PostGIS:   Available ({res.get('postgis_version')})")
        else:
            print(f"PostGIS:   Not detected / not enabled")
        print(f"Revision:  {res.get('alembic_revision') or 'None'}")
        print(f"Tables:    {len(res['tables_found'])} present")
        if res["missing_required_tables"]:
            print(f"MISSING:   {', '.join(res['missing_required_tables'])}")
        if res.get("error"):
            print(f"ERROR:     {res['error']}")

    return 0 if res["status"] == "healthy" else 1


if __name__ == "__main__":
    sys.exit(main())
