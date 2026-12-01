"""Genuine SQLite failure-injection tests for notification index migration (cdc98fdc5093).

These tests execute the actual Alembic migration path against disposable SQLite databases,
injecting failures at the SQL execution layer to verify transaction rollback behavior.
"""

from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from unittest.mock import patch

import pytest
from alembic.config import Config
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import OperationalError


def create_database_at_revision(db_path: str, revision: str) -> None:
    """Create a database at a specific Alembic revision using the real migration path."""
    os.environ["RESQNET_DATABASE_URL"] = f"sqlite:///{db_path}"
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, revision)


def run_migration_to_head(db_path: str) -> None:
    """Run the migration from current state to head (cdc98fdc5093)."""
    os.environ["RESQNET_DATABASE_URL"] = f"sqlite:///{db_path}"
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "cdc98fdc5093")


def get_indexes(engine, table_name: str) -> dict:
    """Return {index_name: index_dict} for a table."""
    insp = inspect(engine)
    if not insp.has_table(table_name):
        return {}
    return {
        index["name"]: index
        for index in insp.get_indexes(table_name)
    }


@contextmanager
def temporary_sqlite_db():
    """Create a temporary SQLite database file that will be cleaned up."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        yield db_path


def setup_scenario_A_correct_old_malformed_new(db_path: str):
    """Test A setup: Correct old index + malformed new index."""
    # Start from revision 20261126_0009 (has old index names)
    create_database_at_revision(db_path, "20261126_0009")

    # Inject malformed new index (unique when it shouldn't be)
    engine = create_engine(f"sqlite:///{db_path}")
    with engine.begin() as conn:
        conn.execute(text('CREATE UNIQUE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id")'))
    engine.dispose()

    # Verify initial state
    engine = create_engine(f"sqlite:///{db_path}")
    indexes = get_indexes(engine, "alert_delivery_attempts")
    engine.dispose()

    return indexes


def setup_scenario_B_both_malformed(db_path: str):
    """Test B setup: Both old and new indexes malformed."""
    create_database_at_revision(db_path, "20261126_0009")

    engine = create_engine(f"sqlite:///{db_path}")
    with engine.begin() as conn:
        # Drop and recreate old as composite
        conn.execute(text('DROP INDEX "ix_alert_delivery_alert_id"'))
        conn.execute(text('CREATE INDEX "ix_alert_delivery_alert_id" ON "alert_delivery_attempts" ("alert_id", "status")'))
        # Create new as unique
        conn.execute(text('CREATE UNIQUE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id")'))
    engine.dispose()

    # Verify initial state
    engine = create_engine(f"sqlite:///{db_path}")
    indexes = get_indexes(engine, "alert_delivery_attempts")
    engine.dispose()

    return indexes


def inject_create_index_failure(target_table: str, target_index: str):
    """
    Create a patch that makes op.create_index fail for a specific table/index combination.
    This patches at the Alembic operations implementation level to inject a genuine SQL execution failure.
    """
    from alembic.ddl import impl

    original_create_index = impl.DefaultImpl.create_index

    def failing_create_index(self, idx, **kw):
        # SQLAlchemy Index has a .table attribute which is the Table object
        table_name = idx.table.name if idx.table is not None else None
        if table_name == target_table and idx.name == target_index:
            raise OperationalError(
                "Injected failure: CREATE INDEX failed",
                "CREATE INDEX",
                None
            )
        return original_create_index(self, idx, **kw)

    return patch.object(impl.DefaultImpl, "create_index", failing_create_index)


class TestGenuineFailureInjection:
    """Tests that execute actual Alembic migration with injected failures."""

    def test_A_correct_old_malformed_new_create_fails_rollback(self):
        """
        Test A: Correct old index + malformed new index + injected CREATE failure.

        Expected: Migration fails with injected exception, transaction rolls back,
        original correct old index is preserved.
        """
        with temporary_sqlite_db() as db_path:
            # Setup: correct old index, malformed new index (unique)
            initial_indexes = setup_scenario_A_correct_old_malformed_new(db_path)

            # Verify initial state has correct old index and malformed new index
            assert "ix_alert_delivery_alert_id" in initial_indexes
            assert "ix_alert_delivery_attempts_alert_id" in initial_indexes
            old_idx = initial_indexes["ix_alert_delivery_alert_id"]
            new_idx = initial_indexes["ix_alert_delivery_attempts_alert_id"]
            assert old_idx["column_names"] == ["alert_id"]
            assert not old_idx["unique"]
            assert new_idx["unique"]  # Malformed: unique

            # Inject failure during CREATE INDEX for the replacement index
            with inject_create_index_failure("alert_delivery_attempts", "ix_alert_delivery_attempts_alert_id"):
                # Run migration - should fail with injected exception
                with pytest.raises(OperationalError, match="Injected failure"):
                    run_migration_to_head(db_path)

            # After exception, verify database state matches initial state (rollback)
            engine = create_engine(f"sqlite:///{db_path}")
            indexes_after = get_indexes(engine, "alert_delivery_attempts")
            engine.dispose()

            # Original state should be preserved due to transaction rollback
            assert "ix_alert_delivery_alert_id" in indexes_after
            assert "ix_alert_delivery_attempts_alert_id" in indexes_after
            old_idx = indexes_after["ix_alert_delivery_alert_id"]
            new_idx = indexes_after["ix_alert_delivery_attempts_alert_id"]
            assert old_idx["column_names"] == ["alert_id"]
            assert not old_idx["unique"]
            assert new_idx["unique"]  # Still malformed, rollback preserved it

            print("Test A PASSED: Rollback preserved original correct old index")

    def test_B_both_malformed_create_fails_rollback(self):
        """
        Test B: Both old and new indexes malformed + injected CREATE failure.

        Expected: Migration fails, transaction rolls back, both malformed indexes preserved.
        """
        with temporary_sqlite_db() as db_path:
            # Setup: both indexes malformed
            initial_indexes = setup_scenario_B_both_malformed(db_path)

            # Verify initial state
            assert "ix_alert_delivery_alert_id" in initial_indexes
            assert "ix_alert_delivery_attempts_alert_id" in initial_indexes
            old_idx = initial_indexes["ix_alert_delivery_alert_id"]
            new_idx = initial_indexes["ix_alert_delivery_attempts_alert_id"]
            assert old_idx["column_names"] == ["alert_id", "status"]  # Malformed: composite
            assert new_idx["unique"]  # Malformed: unique

            # Inject failure during CREATE INDEX for the replacement index
            with inject_create_index_failure("alert_delivery_attempts", "ix_alert_delivery_attempts_alert_id"):
                # Run migration - should fail
                with pytest.raises(OperationalError, match="Injected failure"):
                    run_migration_to_head(db_path)

            # After exception, verify database state matches initial state (rollback)
            engine = create_engine(f"sqlite:///{db_path}")
            indexes_after = get_indexes(engine, "alert_delivery_attempts")
            engine.dispose()

            # Original malformed state should be preserved
            assert "ix_alert_delivery_alert_id" in indexes_after
            assert "ix_alert_delivery_attempts_alert_id" in indexes_after
            old_idx = indexes_after["ix_alert_delivery_alert_id"]
            new_idx = indexes_after["ix_alert_delivery_attempts_alert_id"]
            assert old_idx["column_names"] == ["alert_id", "status"]
            assert new_idx["unique"]

            print("Test B PASSED: Rollback preserved both malformed indexes")

    def test_C_successful_migration_all_three_indexes(self):
        """
        Test C: Successful migration with all three final indexes validated.

        Expected: Migration succeeds, all three new indexes correct, old names removed.
        """
        with temporary_sqlite_db() as db_path:
            # Start from revision 20261126_0009
            create_database_at_revision(db_path, "20261126_0009")

            # Verify initial state has old indexes
            engine = create_engine(f"sqlite:///{db_path}")
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            engine.dispose()

            assert "ix_alert_delivery_alert_id" in indexes_ada
            assert "ix_alert_delivery_recipient_user_id" in indexes_ada
            assert "ix_citizen_pref_user_id" in indexes_cnp

            # Run migration - should succeed
            run_migration_to_head(db_path)

            # Verify final state
            engine = create_engine(f"sqlite:///{db_path}")
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            engine.dispose()

            # New indexes exist
            assert "ix_alert_delivery_attempts_alert_id" in indexes_ada
            assert "ix_alert_delivery_attempts_recipient_user_id" in indexes_ada
            assert "ix_citizen_notification_preferences_user_id" in indexes_cnp

            # Old indexes removed
            assert "ix_alert_delivery_alert_id" not in indexes_ada
            assert "ix_alert_delivery_recipient_user_id" not in indexes_ada
            assert "ix_citizen_pref_user_id" not in indexes_cnp

            # Verify column correctness and uniqueness
            expected_columns = {
                "ix_alert_delivery_attempts_alert_id": "alert_id",
                "ix_alert_delivery_attempts_recipient_user_id": "recipient_user_id",
            }
            for idx_name, expected_col in expected_columns.items():
                idx = indexes_ada[idx_name]
                assert idx["column_names"] == [expected_col]
                assert not idx["unique"]

            idx = indexes_cnp["ix_citizen_notification_preferences_user_id"]
            assert idx["column_names"] == ["user_id"]
            assert not idx["unique"]

            print("Test C PASSED: All three indexes correctly aligned")


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])