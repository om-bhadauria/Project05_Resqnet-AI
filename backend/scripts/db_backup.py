"""Automated Database Backup and Verification Utility for RESQNET-AI.

Supports:
- Online SQLite backup via sqlite3.backup API (WAL-safe, non-blocking)
- PostgreSQL dump via pg_dump CLI or schema snapshot
- SHA-256 verification and metadata generation
- Retention cleanup policy (--keep N)
- Integrity verification mode (--verify <backup_file>)

Usage:
    python backend/scripts/db_backup.py --backup-dir ./backups --keep 7
    python backend/scripts/db_backup.py --verify ./backups/resqnet_backup_20261126_120000.db
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import create_engine, inspect, text


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    h = hashlib.sha256()
    with file_path.open("rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def backup_sqlite(
    db_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    """Perform a live, non-blocking WAL-safe backup of a SQLite database."""
    if not db_path.exists():
        raise FileNotFoundError(f"Source SQLite database not found: {db_path}")

    # Ensure target parent exists
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Use native sqlite3.backup API
    source_conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    target_conn = sqlite3.connect(output_path.as_posix())

    try:
        with target_conn:
            source_conn.backup(target_conn, pages=100)
    finally:
        target_conn.close()
        source_conn.close()

    # Verify integrity and count rows in tables
    verify_conn = sqlite3.connect(output_path.as_posix())
    try:
        integrity = verify_conn.execute("PRAGMA integrity_check;").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Integrity check failed on backup: {integrity}")

        cursor = verify_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        tables = [row[0] for row in cursor.fetchall()]

        table_counts: dict[str, int] = {}
        for tbl in tables:
            try:
                count = verify_conn.execute(f'SELECT COUNT(*) FROM "{tbl}";').fetchone()[0]
                table_counts[tbl] = count
            except Exception:
                table_counts[tbl] = -1

        # Alembic revision
        alembic_rev = None
        if "alembic_version" in tables:
            rev_row = verify_conn.execute(
                "SELECT version_num FROM alembic_version LIMIT 1;"
            ).fetchone()
            if rev_row:
                alembic_rev = rev_row[0]
    finally:
        verify_conn.close()

    sha256 = compute_sha256(output_path)
    file_size = output_path.stat().st_size

    return {
        "engine": "sqlite",
        "tables_count": len(tables),
        "tables": sorted(tables),
        "row_counts": table_counts,
        "alembic_revision": alembic_rev,
        "sha256": sha256,
        "size_bytes": file_size,
    }


def backup_postgres(
    db_url: str,
    output_path: Path,
) -> dict[str, Any]:
    """Execute pg_dump against a PostgreSQL database."""
    parsed = urlparse(db_url)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Check if pg_dump CLI is installed
    pg_dump_bin = shutil.which("pg_dump")
    if not pg_dump_bin:
        raise RuntimeError("pg_dump executable not found in PATH for PostgreSQL backup.")

    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password

    cmd = [
        pg_dump_bin,
        "-h", parsed.hostname or "localhost",
        "-p", str(parsed.port or 5432),
        "-U", parsed.username or "postgres",
        "-d", parsed.path.lstrip("/"),
        "-F", "c",  # Custom compressed format
        "-f", str(output_path),
    ]

    subprocess.run(cmd, env=env, check=True)

    sha256 = compute_sha256(output_path)
    file_size = output_path.stat().st_size

    # Inspect table counts via SQLAlchemy
    engine = create_engine(db_url)
    table_counts: dict[str, int] = {}
    alembic_rev = None
    try:
        with engine.connect() as conn:
            inspector = inspect(engine)
            tables = inspector.get_table_names()
            for tbl in tables:
                try:
                    c = conn.execute(text(f'SELECT COUNT(*) FROM "{tbl}";')).scalar()
                    table_counts[tbl] = int(c) if c is not None else 0
                except Exception:
                    table_counts[tbl] = -1
            if "alembic_version" in tables:
                alembic_rev = conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1;")
                ).scalar()
    finally:
        engine.dispose()

    return {
        "engine": "postgresql",
        "tables_count": len(tables),
        "tables": sorted(tables),
        "row_counts": table_counts,
        "alembic_revision": alembic_rev,
        "sha256": sha256,
        "size_bytes": file_size,
    }


def restore_sqlite(backup_path: Path, target_path: Path) -> dict[str, Any]:
    """Restore a SQLite backup file into a target database path with integrity validation."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")

    # Verify backup integrity first
    verification = verify_backup(backup_path)
    if not verification["checksum_matches_meta"]:
        raise ValueError(f"Backup checksum verification failed for {backup_path}")
    if verification["sqlite_integrity"] != "ok":
        raise ValueError(f"SQLite integrity check failed on backup {backup_path}")

    target_path.parent.mkdir(parents=True, exist_ok=True)

    # Use native sqlite3.backup API to stream restore safely
    src_conn = sqlite3.connect(f"file:{backup_path.as_posix()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(target_path.as_posix())
    try:
        with dst_conn:
            src_conn.backup(dst_conn, pages=100)
    finally:
        dst_conn.close()
        src_conn.close()

    # Re-verify restored database
    check_conn = sqlite3.connect(target_path.as_posix())
    try:
        integrity = check_conn.execute("PRAGMA integrity_check;").fetchone()
        if not integrity or integrity[0] != "ok":
            raise RuntimeError(f"Restored database integrity check failed: {integrity}")

        cursor = check_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        )
        tables = [row[0] for row in cursor.fetchall()]
        table_counts: dict[str, int] = {}
        for tbl in tables:
            try:
                table_counts[tbl] = check_conn.execute(f'SELECT COUNT(*) FROM "{tbl}";').fetchone()[0]
            except Exception:
                table_counts[tbl] = -1
    finally:
        check_conn.close()

    return {
        "status": "success",
        "action": "restore",
        "engine": "sqlite",
        "target_path": str(target_path),
        "tables_restored": len(tables),
        "table_counts": table_counts,
        "integrity": "ok",
    }


def restore_postgres(backup_path: Path, target_url: str) -> dict[str, Any]:
    """Restore a PostgreSQL backup file into a target PostgreSQL database."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")

    pg_restore_bin = shutil.which("pg_restore")
    if not pg_restore_bin:
        raise RuntimeError("pg_restore executable not found in PATH for PostgreSQL restore.")

    parsed = urlparse(target_url)
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password

    cmd = [
        pg_restore_bin,
        "-h", parsed.hostname or "localhost",
        "-p", str(parsed.port or 5432),
        "-U", parsed.username or "postgres",
        "-d", parsed.path.lstrip("/"),
        "--clean",
        "--if-exists",
        str(backup_path),
    ]

    subprocess.run(cmd, env=env, check=True)
    return {
        "status": "success",
        "action": "restore",
        "engine": "postgresql",
        "target_url_masked": target_url.replace(parsed.password, "***") if parsed.password else target_url,
    }


def prune_retention(backup_dir: Path, keep: int) -> list[str]:
    """Remove older backup archives beyond the keep threshold."""
    if keep <= 0:
        return []

    # Find all backup files (exclude .meta.json)
    backups = [
        p for p in backup_dir.iterdir()
        if p.is_file() and not p.name.endswith(".meta.json")
    ]
    backups.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    pruned: list[str] = []
    if len(backups) > keep:
        for old in backups[keep:]:
            meta = old.with_suffix(old.suffix + ".meta.json")
            if meta.exists():
                meta.unlink()
            old.unlink()
            pruned.append(old.name)

    return pruned


def verify_backup(backup_file: Path) -> dict[str, Any]:
    """Verify an existing backup archive against its metadata and integrity."""
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")

    meta_file = Path(str(backup_file) + ".meta.json")
    meta: dict[str, Any] = {}
    if meta_file.exists():
        meta = json.loads(meta_file.read_text(encoding="utf-8"))

    current_sha256 = compute_sha256(backup_file)
    current_size = backup_file.stat().st_size

    checksum_ok = True
    if meta and "sha256" in meta:
        checksum_ok = (meta["sha256"] == current_sha256)

    # SQLite integrity check if sqlite format
    is_sqlite = False
    integrity_status = "unverified"
    try:
        conn = sqlite3.connect(backup_file.as_posix())
        row = conn.execute("PRAGMA integrity_check;").fetchone()
        conn.close()
        if row and row[0] == "ok":
            is_sqlite = True
            integrity_status = "ok"
    except Exception:
        pass

    return {
        "backup_file": str(backup_file),
        "size_bytes": current_size,
        "sha256": current_sha256,
        "checksum_matches_meta": checksum_ok,
        "sqlite_integrity": integrity_status,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "meta": meta,
    }


def run_backup(
    db_url: str | None = None,
    backup_dir: str = "./backups",
    keep: int = 7,
) -> dict[str, Any]:
    """Execute end-to-end backup and metadata generation."""
    url = db_url or os.getenv("RESQNET_DATABASE_URL", "sqlite:///./backend/resqnet-local.db")
    b_dir = Path(backup_dir)
    b_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if url.startswith("sqlite"):
        raw_path = url.replace("sqlite:///", "").replace("sqlite://", "")
        source_path = Path(raw_path).resolve()
        backup_filename = f"resqnet_backup_{timestamp}.db"
        output_path = b_dir / backup_filename
        stats = backup_sqlite(source_path, output_path)
    elif url.startswith("postgresql"):
        backup_filename = f"resqnet_backup_{timestamp}.dump"
        output_path = b_dir / backup_filename
        stats = backup_postgres(url, output_path)
    else:
        raise ValueError(f"Unsupported database scheme: {url}")

    metadata = {
        "backup_file": backup_filename,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "database_url_scheme": urlparse(url).scheme,
        "keep_retention": keep,
        **stats,
    }

    meta_file = Path(str(output_path) + ".meta.json")
    meta_file.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    pruned = prune_retention(b_dir, keep)

    return {
        "status": "success",
        "output_path": str(output_path),
        "metadata_path": str(meta_file),
        "metadata": metadata,
        "pruned": pruned,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="RESQNET-AI Database Backup and Verification")
    parser.add_argument("--database-url", default=None, help="Database connection URL")
    parser.add_argument("--backup-dir", default="./backups", help="Directory for backup archives")
    parser.add_argument("--keep", type=int, default=7, help="Number of backups to retain")
    parser.add_argument("--verify", default=None, help="Path to backup file to verify")
    parser.add_argument("--restore", default=None, help="Path to backup file to restore")
    parser.add_argument("--target", default=None, help="Target path or database URL for restore")
    parser.add_argument("--json", action="store_true", help="Output results as JSON")

    args = parser.parse_args()

    try:
        if args.restore:
            if not args.target:
                raise ValueError("--target is required when performing --restore")
            b_path = Path(args.restore)
            if args.target.startswith("postgresql"):
                res = restore_postgres(b_path, args.target)
            else:
                t_path = Path(args.target.replace("sqlite:///", "").replace("sqlite://", "")).resolve()
                res = restore_sqlite(b_path, t_path)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(f"[RESTORE SUCCESS] Restored {res['action']} to {res.get('target_path', res.get('target_url_masked'))}")
                if "table_counts" in res:
                    print(f"  Tables restored: {res['tables_restored']}")
                    print(f"  Integrity: {res['integrity']}")
            return 0

        if args.verify:
            res = verify_backup(Path(args.verify))
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(f"[VERIFY] Backup: {res['backup_file']}")
                print(f"  SHA-256: {res['sha256']}")
                print(f"  Checksum match: {res['checksum_matches_meta']}")
                print(f"  SQLite integrity: {res['sqlite_integrity']}")
            return 0 if (res["checksum_matches_meta"] and res["sqlite_integrity"] in ("ok", "unverified")) else 1

        res = run_backup(db_url=args.database_url, backup_dir=args.backup_dir, keep=args.keep)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            print(f"[BACKUP SUCCESS] File: {res['output_path']}")
            print(f"  Size: {res['metadata']['size_bytes']} bytes")
            print(f"  SHA-256: {res['metadata']['sha256']}")
            print(f"  Tables: {res['metadata']['tables_count']}")
            print(f"  Alembic Rev: {res['metadata']['alembic_revision']}")
            if res["pruned"]:
                print(f"  Pruned old backups: {res['pruned']}")
        return 0
    except Exception as e:
        if args.json:
            print(json.dumps({"status": "error", "error": str(e)}))
        else:
            print(f"[BACKUP ERROR] {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
