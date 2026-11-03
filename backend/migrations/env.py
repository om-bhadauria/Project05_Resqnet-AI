from __future__ import with_statement

from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import LOCAL_SQLITE_URL, Settings
from app.core.db_target import (
    UnsafeDatabaseTargetError,
    alembic_command_name,
    guard_sqlite_target,
)
from app.core.models import Base


config = context.config
settings = Settings.from_environment()
config.set_main_option("sqlalchemy.url", settings.database_url)
target_metadata = Base.metadata

# Refuse to create a stray SQLite file before any connection is opened. The
# documented repo-root workflow and explicit RESQNET_DATABASE_URL keep working.
_backend_root = Path(
    config.get_main_option("prepend_sys_path")
    or Path(config.config_file_name or ".").resolve().parent
).resolve(strict=False)
try:
    guard_sqlite_target(
        settings.database_url,
        command=alembic_command_name(config),
        explicit_url=settings.database_url != LOCAL_SQLITE_URL,
        backend_root=_backend_root,
        cwd=Path.cwd(),
    )
except UnsafeDatabaseTargetError as exc:
    raise SystemExit(f"Alembic target check failed: {exc}") from None


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

