from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


SQLITE_BUSY_TIMEOUT_MS = 5_000


class TransactionCommitError(RuntimeError):
    """Raised when an explicit unit-of-work commit fails."""


def commit_or_raise(session: Session) -> None:
    """Commit the current unit of work or roll back and fail loudly.

    Call this only from a mutation use case, after all domain and audit
    changes have been staged, and before building the success response.
    """
    try:
        session.commit()
    except SQLAlchemyError as exc:
        session.rollback()
        raise TransactionCommitError("The transaction could not be committed.") from exc


class Database:
    def __init__(
        self,
        database_url: str,
        *,
        sqlite_busy_timeout_ms: int | None = None,
        pool_size: int = 10,
        max_overflow: int = 20,
        pool_timeout: float = 30.0,
        pool_recycle: int = 1800,
    ) -> None:
        is_sqlite = database_url.startswith("sqlite")
        if is_sqlite:
            connect_args = {"check_same_thread": False}
            self.engine: Engine = create_engine(database_url, connect_args=connect_args)
            if sqlite_busy_timeout_ms is not None:
                if sqlite_busy_timeout_ms < 0:
                    raise ValueError("sqlite_busy_timeout_ms cannot be negative.")
                timeout = sqlite_busy_timeout_ms
            else:
                timeout = SQLITE_BUSY_TIMEOUT_MS

            def _on_connect(dbapi_connection, connection_record) -> None:
                cursor = dbapi_connection.cursor()
                try:
                    cursor.execute("PRAGMA foreign_keys=ON")
                    cursor.execute(f"PRAGMA busy_timeout={int(timeout)}")
                finally:
                    cursor.close()

            event.listen(self.engine, "connect", _on_connect)
        else:
            self.engine = create_engine(
                database_url,
                pool_pre_ping=True,
                pool_size=pool_size,
                max_overflow=max_overflow,
                pool_timeout=pool_timeout,
                pool_recycle=pool_recycle,
            )
        self.session_factory = sessionmaker(
            bind=self.engine,
            autoflush=False,
            expire_on_commit=False,
        )

    @contextmanager
    def session(self) -> Iterator[Session]:
        """Request/read scope. Never commits on exit.

        Mutation handlers own the transaction and must call commit_or_raise().
        Any staged change left uncommitted is rolled back when the scope exits.
        """
        session = self.session_factory()
        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @contextmanager
    def transaction(self) -> Iterator[Session]:
        """Explicit write scope for startup seeding and test fixtures."""
        with self.session() as session:
            yield session
            commit_or_raise(session)
