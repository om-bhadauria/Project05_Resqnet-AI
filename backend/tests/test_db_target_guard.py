"""Alembic SQLite target guard: no stray database creation."""

from __future__ import annotations

from pathlib import Path
import os
import subprocess
import sys

import pytest

from app.core.db_target import (
    UnsafeDatabaseTargetError,
    alembic_command_name,
    guard_sqlite_target,
)


def _backend_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo" / "backend"
    root.mkdir(parents=True)
    return root


def test_non_sqlite_targets_are_ignored(tmp_path: Path) -> None:
    assert (
        guard_sqlite_target(
            "postgresql+psycopg://user:pass@localhost:5432/resqnet",
            command="current",
            explicit_url=True,
            backend_root=_backend_root(tmp_path),
            cwd=tmp_path,
        )
        is None
    )


def test_in_memory_database_is_ignored(tmp_path: Path) -> None:
    assert (
        guard_sqlite_target(
            "sqlite:///:memory:",
            command="upgrade",
            explicit_url=True,
            backend_root=_backend_root(tmp_path),
            cwd=tmp_path,
        )
        is None
    )


def test_existing_absolute_target_is_allowed(tmp_path: Path) -> None:
    database = tmp_path / "existing.db"
    database.write_bytes(b"")

    resolved = guard_sqlite_target(
        "sqlite:///" + database.as_posix(),
        command="current",
        explicit_url=True,
        backend_root=_backend_root(tmp_path),
        cwd=tmp_path,
    )

    assert resolved == database.resolve()


def test_read_only_command_must_not_create_missing_database(tmp_path: Path) -> None:
    database = tmp_path / "missing.db"

    with pytest.raises(UnsafeDatabaseTargetError, match="would create"):
        guard_sqlite_target(
            "sqlite:///" + database.as_posix(),
            command="current",
            explicit_url=True,
            backend_root=_backend_root(tmp_path),
            cwd=tmp_path,
        )

    assert not database.exists()


def test_upgrade_may_create_an_explicit_database(tmp_path: Path) -> None:
    database = tmp_path / "new.db"

    resolved = guard_sqlite_target(
        "sqlite:///" + database.as_posix(),
        command="upgrade",
        explicit_url=True,
        backend_root=_backend_root(tmp_path),
        cwd=tmp_path,
    )

    assert resolved == database.resolve()
    # The guard itself never creates files.
    assert not database.exists()


def test_upgrade_refuses_a_missing_parent_directory(tmp_path: Path) -> None:
    with pytest.raises(UnsafeDatabaseTargetError, match="parent directory"):
        guard_sqlite_target(
            "sqlite:///" + (tmp_path / "absent" / "new.db").as_posix(),
            command="upgrade",
            explicit_url=True,
            backend_root=_backend_root(tmp_path),
            cwd=tmp_path,
        )


def test_implicit_default_is_allowed_from_the_repository_root(tmp_path: Path) -> None:
    backend = _backend_root(tmp_path)
    repo_root = backend.parent

    resolved = guard_sqlite_target(
        "sqlite:///./resqnet-local.db",
        command="upgrade",
        explicit_url=False,
        backend_root=backend,
        cwd=repo_root,
    )

    assert resolved == (repo_root / "resqnet-local.db").resolve()
    assert not resolved.exists()


def test_implicit_default_is_refused_from_the_backend_directory(tmp_path: Path) -> None:
    backend = _backend_root(tmp_path)

    with pytest.raises(UnsafeDatabaseTargetError, match="implicit SQLite default"):
        guard_sqlite_target(
            "sqlite:///./resqnet-local.db",
            command="upgrade",
            explicit_url=False,
            backend_root=backend,
            cwd=backend,
        )

    assert not (backend / "resqnet-local.db").exists()


def test_implicit_default_is_refused_from_any_other_directory(tmp_path: Path) -> None:
    backend = _backend_root(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    with pytest.raises(UnsafeDatabaseTargetError):
        guard_sqlite_target(
            "sqlite:///./resqnet-local.db",
            command="upgrade",
            explicit_url=False,
            backend_root=backend,
            cwd=elsewhere,
        )

    assert not (elsewhere / "resqnet-local.db").exists()


def test_explicit_relative_url_is_honoured(tmp_path: Path) -> None:
    backend = _backend_root(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()

    resolved = guard_sqlite_target(
        "sqlite:///./chosen.db",
        command="upgrade",
        explicit_url=True,
        backend_root=backend,
        cwd=elsewhere,
    )

    assert resolved == (elsewhere / "chosen.db").resolve()


def test_read_only_command_may_open_an_existing_relative_default(
    tmp_path: Path,
) -> None:
    backend = _backend_root(tmp_path)
    database = backend / "resqnet-local.db"
    database.write_bytes(b"")

    resolved = guard_sqlite_target(
        "sqlite:///./resqnet-local.db",
        command="current",
        explicit_url=False,
        backend_root=backend,
        cwd=backend,
    )

    assert resolved == database.resolve()


def test_unknown_command_is_treated_as_schema_writing(tmp_path: Path) -> None:
    """Programmatic callers leave cmd_opts unset but still intend to migrate."""

    database = tmp_path / "programmatic.db"
    assert (
        guard_sqlite_target(
            "sqlite:///" + database.as_posix(),
            command=None,
            explicit_url=True,
            backend_root=_backend_root(tmp_path),
            cwd=tmp_path,
        )
        == database.resolve()
    )


def test_alembic_command_name_reads_the_cli_subcommand() -> None:
    class Options:
        cmd = (lambda: None, (), {})

    class Config:
        cmd_opts = Options()

    assert alembic_command_name(Config()) == "<lambda>"
    assert alembic_command_name(object()) is None


def _run_alembic(cwd: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    backend = Path(__file__).resolve().parents[1]
    env = {
        key: value
        for key, value in os.environ.items()
        if key != "RESQNET_DATABASE_URL"
    }
    env["RESQNET_ENV"] = "test"
    env["RESQNET_TOKEN_SECRET"] = "target-guard-test-secret"
    env["RESQNET_DATABASE_URL"] = ""
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(backend / "alembic.ini"),
            *arguments,
        ],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_cli_current_does_not_create_a_database_in_an_unintended_directory(
    tmp_path: Path,
) -> None:
    result = _run_alembic(tmp_path, "current")

    assert result.returncode != 0
    assert "Alembic target check failed" in result.stderr
    assert not (tmp_path / "resqnet-local.db").exists()


def test_cli_current_does_not_create_an_explicit_missing_database(
    tmp_path: Path,
) -> None:
    database = tmp_path / "explicit-missing.db"
    backend = Path(__file__).resolve().parents[1]
    env = {
        key: value
        for key, value in os.environ.items()
        if key != "RESQNET_DATABASE_URL"
    }
    env.update(
        {
            "RESQNET_ENV": "test",
            "RESQNET_TOKEN_SECRET": "target-guard-test-secret",
            "RESQNET_DATABASE_URL": "sqlite:///" + database.as_posix(),
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(backend / "alembic.ini"),
            "current",
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert result.returncode != 0
    assert "Alembic target check failed" in result.stderr
    assert not database.exists()


def test_cli_upgrade_refuses_the_implicit_default_outside_the_repository(
    tmp_path: Path,
) -> None:
    fake_backend = tmp_path / "fake-backend"
    fake_backend.mkdir()

    result = _run_alembic(fake_backend, "upgrade", "head")

    assert result.returncode != 0
    assert "Alembic target check failed" in result.stderr
    assert not (fake_backend / "resqnet-local.db").exists()
