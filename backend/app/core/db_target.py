"""Alembic SQLite target checks.

Alembic opens the configured database eagerly. With SQLite that means an
accidental relative URL silently creates a brand-new zero-byte database in
whatever directory the command happens to run from. Phase 3.3 produced exactly
that artifact (``backend/resqnet-local.db``) while the real database lived at
the repository root.

These checks are deliberately narrow:

* Only SQLite file targets are inspected.
* The documented workflow (run from the repository root with the implicit
  ``./resqnet-local.db`` default, or pass ``RESQNET_DATABASE_URL``) still works.
* Read-only commands never create a missing database file.
* Schema-writing commands may create a database only at an explicit URL, or at
  the repository-root default when the URL was not explicitly configured.

No file is created, moved, or deleted by this module.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.engine import make_url


DEFAULT_SQLITE_FILENAME = "resqnet-local.db"

# Commands that legitimately apply schema changes and may create a new SQLite
# file. Everything else must already have a database to inspect.
SCHEMA_WRITING_COMMANDS = frozenset({"upgrade", "downgrade", "stamp"})


class UnsafeDatabaseTargetError(RuntimeError):
    """Raised when an Alembic command would touch an unintended SQLite file."""


def alembic_command_name(config: object) -> str | None:
    """Return the CLI subcommand name, or ``None`` when it cannot be read.

    Alembic stores the selected command in ``config.cmd_opts.cmd`` as
    ``(callable, positional, kwargs)``. Programmatic callers (for example
    ``alembic.command.upgrade(config, "head")``) leave ``cmd_opts`` unset.
    """

    options = getattr(config, "cmd_opts", None)
    command = getattr(options, "cmd", None)
    if isinstance(command, tuple) and command:
        name = getattr(command[0], "__name__", None)
        if isinstance(name, str):
            return name
    return None


def guard_sqlite_target(
    database_url: str,
    *,
    command: str | None,
    explicit_url: bool,
    backend_root: Path,
    cwd: Path,
) -> Path | None:
    """Validate an Alembic SQLite target before a connection is opened.

    Returns the resolved target path for SQLite file databases and ``None`` for
    other dialects or in-memory databases. Raises
    :class:`UnsafeDatabaseTargetError` rather than creating a file that the
    operator did not intend to target.
    """

    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return None
    database = url.database
    if database in (None, "", ":memory:"):
        return None

    raw_path = Path(database)
    if raw_path.is_absolute():
        target = raw_path.resolve(strict=False)
    else:
        target = (cwd / raw_path).resolve(strict=False)
        if command in SCHEMA_WRITING_COMMANDS and not explicit_url:
            expected = (backend_root.parent / DEFAULT_SQLITE_FILENAME).resolve(
                strict=False
            )
            if target != expected:
                raise UnsafeDatabaseTargetError(
                    "Refusing the implicit SQLite default from "
                    f"{cwd}: it resolves to {target}, not {expected}. "
                    "Run Alembic from the repository root or set "
                    "RESQNET_DATABASE_URL to an absolute path."
                )

    if target.exists():
        return target

    # Unknown command names come from programmatic callers; treat them as
    # schema-writing so supported in-process upgrades keep working. CLI
    # read-only commands are always named, so the accidental-creation case is
    # still blocked.
    if command is not None and command not in SCHEMA_WRITING_COMMANDS:
        raise UnsafeDatabaseTargetError(
            f"alembic {command} would create a new SQLite database at {target}. "
            "Read-only commands must target an existing database; set "
            "RESQNET_DATABASE_URL to an existing file."
        )

    if not target.parent.is_dir():
        raise UnsafeDatabaseTargetError(
            f"SQLite parent directory does not exist: {target.parent}. "
            "Create it deliberately or choose an existing directory."
        )
    return target
