"""Tests for Milestone 8 Database Backup and Verification Utility."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
import pytest

from scripts.db_backup import (
    run_backup,
    verify_backup,
    restore_sqlite,
    prune_retention,
    compute_sha256,
)


def test_sqlite_backup_and_verification(tmp_path: Path):
    source_db = tmp_path / "source.db"
    backup_dir = tmp_path / "backups"

    # Create dummy source database with tables and rows
    conn = sqlite3.connect(source_db.as_posix())
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT);")
    conn.execute("INSERT INTO users (name) VALUES ('Admin'), ('Operator');")
    conn.execute("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY);")
    conn.execute("INSERT INTO alembic_version VALUES ('20261126_0009');")
    conn.commit()
    conn.close()

    res = run_backup(
        db_url="sqlite:///" + source_db.as_posix(),
        backup_dir=str(backup_dir),
        keep=3,
    )

    assert res["status"] == "success"
    backup_path = Path(res["output_path"])
    meta_path = Path(res["metadata_path"])

    assert backup_path.exists()
    assert meta_path.exists()

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    assert meta["engine"] == "sqlite"
    assert meta["tables_count"] == 2
    assert "users" in meta["tables"]
    assert meta["row_counts"]["users"] == 2
    assert meta["alembic_revision"] == "20261126_0009"
    assert meta["sha256"] == compute_sha256(backup_path)

    # Verify backup
    verify_res = verify_backup(backup_path)
    assert verify_res["checksum_matches_meta"] is True
    assert verify_res["sqlite_integrity"] == "ok"


def test_backup_retention_pruning(tmp_path: Path):
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)

    # Create 5 fake backup files with distinct timestamps
    for i in range(5):
        bf = backup_dir / f"resqnet_backup_2026010{i}.db"
        bf.write_text("dummy db content", encoding="utf-8")
        mf = backup_dir / f"resqnet_backup_2026010{i}.db.meta.json"
        mf.write_text("{}", encoding="utf-8")
        time.sleep(0.02)

    # Retain 3
    pruned = prune_retention(backup_dir, keep=3)
    assert len(pruned) == 2

    remaining = [p.name for p in backup_dir.iterdir() if not p.name.endswith(".meta.json")]
    assert len(remaining) == 3


def test_sqlite_restore_verification(tmp_path: Path):
    source_db = tmp_path / "original.db"
    backup_dir = tmp_path / "backups"
    restored_db = tmp_path / "restored.db"

    # Create dummy source database
    conn = sqlite3.connect(source_db.as_posix())
    conn.execute("CREATE TABLE incidents (id TEXT PRIMARY KEY, title TEXT);")
    conn.execute("INSERT INTO incidents VALUES ('inc-1', 'Flooding at Central Park');")
    conn.execute("INSERT INTO incidents VALUES ('inc-2', 'Road Blocked on 5th Ave');")
    conn.commit()
    conn.close()

    res = run_backup(
        db_url="sqlite:///" + source_db.as_posix(),
        backup_dir=str(backup_dir),
    )
    backup_path = Path(res["output_path"])

    # Restore into restored_db
    restore_res = restore_sqlite(backup_path, restored_db)
    assert restore_res["status"] == "success"
    assert restore_res["tables_restored"] == 1
    assert restore_res["table_counts"]["incidents"] == 2
    assert restore_res["integrity"] == "ok"

    # Query restored database directly to verify data fidelity
    r_conn = sqlite3.connect(restored_db.as_posix())
    rows = r_conn.execute("SELECT id, title FROM incidents ORDER BY id;").fetchall()
    r_conn.close()

    assert len(rows) == 2
    assert rows[0] == ("inc-1", "Flooding at Central Park")
    assert rows[1] == ("inc-2", "Road Blocked on 5th Ave")


def test_corrupted_backup_fails_verification_and_restore(tmp_path: Path):
    source_db = tmp_path / "src_corrupt.db"
    backup_dir = tmp_path / "backups"
    target_db = tmp_path / "should_not_exist.db"

    conn = sqlite3.connect(source_db.as_posix())
    conn.execute("CREATE TABLE test_data (id INT);")
    conn.execute("INSERT INTO test_data VALUES (1), (2);")
    conn.commit()
    conn.close()

    res = run_backup(
        db_url="sqlite:///" + source_db.as_posix(),
        backup_dir=str(backup_dir),
    )
    backup_path = Path(res["output_path"])

    # Tamper with backup file
    with backup_path.open("r+b") as f:
        f.seek(100)
        f.write(b"CORRUPTED_BYTES_HERE")

    # Verify must detect checksum mismatch
    v_res = verify_backup(backup_path)
    assert v_res["checksum_matches_meta"] is False

    # Restore must reject corrupted backup
    with pytest.raises(ValueError, match="checksum verification failed"):
        restore_sqlite(backup_path, target_db)

