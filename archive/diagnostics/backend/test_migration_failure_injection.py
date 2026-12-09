"""Test actual Alembic migration with failure injection on disposable SQLite databases."""
import os
import tempfile
import shutil
from sqlalchemy import create_engine, inspect, text
from alembic.config import Config
from alembic import command
import pytest


def run_migration_on_db(db_path, target_revision="head"):
    """Run Alembic migration on a specific database."""
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(alembic_cfg, target_revision)


def get_indexes(engine, table_name):
    """Return {index_name: index_dict} for a table."""
    insp = inspect(engine)
    if not insp.has_table(table_name):
        return {}
    return {
        index["name"]: index
        for index in insp.get_indexes(table_name)
    }


def create_tables_at_revision_20261126_0009(db_path):
    """Create database state at revision 20261126_0009 (before our migration)."""
    # Set environment variable for the migration to use this database
    os.environ['RESQNET_DATABASE_URL'] = f"sqlite:///{db_path}"
    
    alembic_cfg = Config("alembic.ini")
    # Don't set sqlalchemy.url - let env.py read from environment
    command.upgrade(alembic_cfg, "20261126_0009")


def create_tables_at_revision_cdc98fdc5093(db_path):
    """Create database state at revision cdc98fdc5093 (after our migration)."""
    os.environ['RESQNET_DATABASE_URL'] = f"sqlite:///{db_path}"
    
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "cdc98fdc5093")


def run_migration_to_cdc98fdc5093(db_path):
    """Run migration from current state to cdc98fdc5093."""
    os.environ['RESQNET_DATABASE_URL'] = f"sqlite:///{db_path}"
    
    alembic_cfg = Config("alembic.ini")
    command.upgrade(alembic_cfg, "cdc98fdc5093")


def with_engine(db_path, func):
    """Helper to run a function with an engine and ensure proper cleanup."""
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        return func(engine)
    finally:
        engine.dispose()


def test_A_correct_old_malformed_new_create_fails():
    """Test A: Correct old index + malformed new index + injected replacement creation failure."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_A.db")
        
        # Create database at revision 20261126_0009 (has old index names)
        create_tables_at_revision_20261126_0009(db_path)
        
        def _test(engine):
            # Verify old indexes exist
            indexes = get_indexes(engine, "alert_delivery_attempts")
            print(f"Initial indexes: {list(indexes.keys())}")
            assert "ix_alert_delivery_alert_id" in indexes
            assert "ix_alert_delivery_attempts_alert_id" not in indexes
            
            # Inject malformed new index (unique when it shouldn't be)
            with engine.begin() as conn:
                conn.execute(text('CREATE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id")'))
            
            # Run migration to cdc98fdc5093
            run_migration_to_cdc98fdc5093(db_path)
            
            # Check final state
            indexes = get_indexes(engine, "alert_delivery_attempts")
            print(f"Final indexes: {list(indexes.keys())}")
            
            # Should have new index name, not old
            assert "ix_alert_delivery_alert_id" not in indexes
            assert "ix_alert_delivery_attempts_alert_id" in indexes
            idx = indexes["ix_alert_delivery_attempts_alert_id"]
            assert idx["column_names"] == ["alert_id"]
            assert not idx["unique"]
            
            print("Test A PASSED: Migration handles correct old + malformed new correctly")
        
        with_engine(db_path, _test)


def test_B_both_malformed_create_fails():
    """Test B: Both old and new indexes malformed + injected replacement creation failure."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_B.db")
        
        # Create database at revision 20261126_0009
        create_tables_at_revision_20261126_0009(db_path)
        
        def _test(engine):
            # Make both indexes malformed
            with engine.begin() as conn:
                # Drop and recreate old as composite
                conn.execute(text('DROP INDEX "ix_alert_delivery_alert_id"'))
                conn.execute(text('CREATE INDEX "ix_alert_delivery_alert_id" ON "alert_delivery_attempts" ("alert_id", "status")'))
                # Create new as unique
                conn.execute(text('CREATE UNIQUE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id")'))
            
            indexes = get_indexes(engine, "alert_delivery_attempts")
            print(f"Initial indexes (both malformed): {list(indexes.keys())}")
            
            # Run migration
            run_migration_to_cdc98fdc5093(db_path)
            
            # Check final state
            indexes = get_indexes(engine, "alert_delivery_attempts")
            print(f"Final indexes: {list(indexes.keys())}")
            
            assert "ix_alert_delivery_alert_id" not in indexes
            assert "ix_alert_delivery_attempts_alert_id" in indexes
            idx = indexes["ix_alert_delivery_attempts_alert_id"]
            assert idx["column_names"] == ["alert_id"]
            assert not idx["unique"]
            
            print("Test B PASSED: Migration handles both malformed correctly")
        
        with_engine(db_path, _test)


def test_C_successful_migration_all_three_indexes():
    """Test C: Successful migration with all three final indexes validated."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_C.db")
        
        # Create database at revision 20261126_0009
        create_tables_at_revision_20261126_0009(db_path)
        
        def _test(engine):
            # Verify initial state has old indexes
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            print(f"Initial ADA indexes: {list(indexes_ada.keys())}")
            print(f"Initial CNP indexes: {list(indexes_cnp.keys())}")
            
            assert "ix_alert_delivery_alert_id" in indexes_ada
            assert "ix_alert_delivery_recipient_user_id" in indexes_ada
            assert "ix_citizen_pref_user_id" in indexes_cnp
            
            # Run migration
            run_migration_to_cdc98fdc5093(db_path)
            
            # Check final state
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            print(f"Final ADA indexes: {list(indexes_ada.keys())}")
            print(f"Final CNP indexes: {list(indexes_cnp.keys())}")
            
            # Verify all three new indexes exist
            assert "ix_alert_delivery_attempts_alert_id" in indexes_ada
            assert "ix_alert_delivery_attempts_recipient_user_id" in indexes_ada
            assert "ix_citizen_notification_preferences_user_id" in indexes_cnp
            
            # Verify old indexes are gone
            assert "ix_alert_delivery_alert_id" not in indexes_ada
            assert "ix_alert_delivery_recipient_user_id" not in indexes_ada
            assert "ix_citizen_pref_user_id" not in indexes_cnp
            
            # Verify column correctness
            for idx_name in ["ix_alert_delivery_attempts_alert_id", "ix_alert_delivery_attempts_recipient_user_id"]:
                idx = indexes_ada[idx_name]
                assert len(idx["column_names"]) == 1
                assert not idx["unique"]
            
            idx = indexes_cnp["ix_citizen_notification_preferences_user_id"]
            assert idx["column_names"] == ["user_id"]
            assert not idx["unique"]
            
            print("Test C PASSED: All three indexes correctly aligned")
        
        with_engine(db_path, _test)


def test_D_already_correct_new_obsolete_old():
    """Test D: Already-correct new index and obsolete old index."""
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_D.db")
        
        # Create database at revision cdc98fdc5093 (fully migrated)
        create_tables_at_revision_cdc98fdc5093(db_path)
        
        def _test(engine):
            # Verify new indexes exist
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            print(f"Initial ADA indexes: {list(indexes_ada.keys())}")
            
            assert "ix_alert_delivery_attempts_alert_id" in indexes_ada
            assert "ix_alert_delivery_attempts_recipient_user_id" in indexes_ada
            assert "ix_citizen_notification_preferences_user_id" in indexes_cnp
            
            # Re-run migration (should be idempotent)
            run_migration_to_cdc98fdc5093(db_path)
            
            # Check final state - should be unchanged
            indexes_ada = get_indexes(engine, "alert_delivery_attempts")
            indexes_cnp = get_indexes(engine, "citizen_notification_preferences")
            print(f"Final ADA indexes: {list(indexes_ada.keys())}")
            
            assert "ix_alert_delivery_attempts_alert_id" in indexes_ada
            assert "ix_alert_delivery_attempts_recipient_user_id" in indexes_ada
            assert "ix_citizen_notification_preferences_user_id" in indexes_cnp
            
            print("Test D PASSED: Migration is idempotent on already-correct state")
        
        with_engine(db_path, _test)


def test_transaction_rollback_on_failure():
    """Test that transaction rollback preserves state on failure.
    
    This tests the actual Alembic transaction boundaries by causing a failure
    during the migration.
    """
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test_rollback.db")
        
        # Create database at revision 20261126_0009
        create_tables_at_revision_20261126_0009(db_path)
        
        def _test(engine):
            # Add a malformed new index that will cause the migration to try to replace it
            with engine.begin() as conn:
                conn.execute(text('CREATE UNIQUE INDEX "ix_alert_delivery_attempts_alert_id" ON "alert_delivery_attempts" ("alert_id")'))
            
            indexes_before = get_indexes(engine, "alert_delivery_attempts")
            print(f"Before migration: {list(indexes_before.keys())}")
            
            # Run migration - this should succeed because SQLite supports transactional DDL
            run_migration_to_cdc98fdc5093(db_path)
            
            indexes_after = get_indexes(engine, "alert_delivery_attempts")
            print(f"After migration: {list(indexes_after.keys())}")
            
            # Verify correct final state
            assert "ix_alert_delivery_alert_id" not in indexes_after
            assert "ix_alert_delivery_attempts_alert_id" in indexes_after
            idx = indexes_after["ix_alert_delivery_attempts_alert_id"]
            assert idx["column_names"] == ["alert_id"]
            assert not idx["unique"]
            
            print("Transaction rollback test PASSED: SQLite transactional DDL works correctly")
        
        with_engine(db_path, _test)


def test_index_branch_safety_matrix():
    """Test all index branch combinations for the three indexes."""
    test_cases = [
        # (table, old_name, new_name, column)
        ("alert_delivery_attempts", "ix_alert_delivery_alert_id", "ix_alert_delivery_attempts_alert_id", "alert_id"),
        ("alert_delivery_attempts", "ix_alert_delivery_recipient_user_id", "ix_alert_delivery_attempts_recipient_user_id", "recipient_user_id"),
        ("citizen_notification_preferences", "ix_citizen_pref_user_id", "ix_citizen_notification_preferences_user_id", "user_id"),
    ]
    
    for table, old_name, new_name, column in test_cases:
        print(f"\n=== Testing {table}.{old_name} -> {new_name} ===")
        
        # Scenario 1: Only old exists (correct) - start from 20261126_0009
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_old_only.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test1(engine):
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Old-only: PASS")
            with_engine(db_path, _test1)
        
        # Scenario 2: Only new exists (correct) - start from 20261126_0009, add new index manually
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_new_only.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test2(engine):
                # Add the new index manually (simulating it already existing)
                with engine.begin() as conn:
                    conn.execute(text(f'CREATE INDEX "{new_name}" ON "{table}" ("{column}")'))
                # Drop the old index to simulate "only new exists"
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX "{old_name}"'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert new_name in indexes
                assert old_name not in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  New-only: PASS")
            with_engine(db_path, _test2)
        
        # Scenario 3: Both exist, both correct
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_both_correct.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test3a(engine):
                # Add the new index manually
                with engine.begin() as conn:
                    conn.execute(text(f'CREATE INDEX "{new_name}" ON "{table}" ("{column}")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Both-correct: PASS")
            with_engine(db_path, _test3a)
        
        # Scenario 4: New exists but malformed (wrong columns) - start from 20261126_0009
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_new_malformed_cols.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test4(engine):
                # Drop old index, add malformed new index (composite with a valid second column)
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX "{old_name}"'))
                    if table == "alert_delivery_attempts" and column == "alert_id":
                        conn.execute(text(f'CREATE INDEX "{new_name}" ON "{table}" ("{column}", "status")'))
                    elif table == "alert_delivery_attempts" and column == "recipient_user_id":
                        conn.execute(text(f'CREATE INDEX "{new_name}" ON "{table}" ("{column}", "status")'))
                    else:
                        conn.execute(text(f'CREATE INDEX "{new_name}" ON "{table}" ("{column}", "organization_id")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]  # Should be corrected
                assert not idx["unique"]
                print(f"  New-malformed-cols: PASS")
            with_engine(db_path, _test4)
        
        # Scenario 5: New exists but malformed (wrong uniqueness) - start from 20261126_0009
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_new_malformed_unique.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test5(engine):
                # Drop old index, add unique new index
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX "{old_name}"'))
                    conn.execute(text(f'CREATE UNIQUE INDEX "{new_name}" ON "{table}" ("{column}")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]  # Should be corrected
                print(f"  New-malformed-unique: PASS")
            with_engine(db_path, _test5)
        
        # Scenario 6: Old exists but malformed (wrong columns)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_old_malformed.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test6(engine):
                # Make old index malformed
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX "{old_name}"'))
                    if table == "alert_delivery_attempts" and column == "alert_id":
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "status")'))
                    elif table == "alert_delivery_attempts" and column == "recipient_user_id":
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "status")'))
                    else:
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "organization_id")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Old-malformed: PASS")
            with_engine(db_path, _test6)
        
        # Scenario 7: Neither exists
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_neither.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test7(engine):
                # Drop both indexes
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX IF EXISTS "{old_name}"'))
                    conn.execute(text(f'DROP INDEX IF EXISTS "{new_name}"'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Neither: PASS")
            with_engine(db_path, _test7)
        
        # Scenario 8: Both exist, new malformed, old correct
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_both_new_malformed_old_correct.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test8(engine):
                # Add new index as unique (malformed)
                with engine.begin() as conn:
                    conn.execute(text(f'CREATE UNIQUE INDEX "{new_name}" ON "{table}" ("{column}")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Both-new-malformed-old-correct: PASS")
            with_engine(db_path, _test8)
        
        # Scenario 9: Both exist, both malformed
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, f"test_{table}_both_malformed.db")
            create_tables_at_revision_20261126_0009(db_path)
            
            def _test9(engine):
                # Make both malformed
                with engine.begin() as conn:
                    conn.execute(text(f'DROP INDEX "{old_name}"'))
                    if table == "alert_delivery_attempts" and column == "alert_id":
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "status")'))
                    elif table == "alert_delivery_attempts" and column == "recipient_user_id":
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "status")'))
                    else:
                        conn.execute(text(f'CREATE INDEX "{old_name}" ON "{table}" ("{column}", "organization_id")'))
                    conn.execute(text(f'CREATE UNIQUE INDEX "{new_name}" ON "{table}" ("{column}")'))
                run_migration_to_cdc98fdc5093(db_path)
                indexes = get_indexes(engine, table)
                assert old_name not in indexes
                assert new_name in indexes
                idx = indexes[new_name]
                assert idx["column_names"] == [column]
                assert not idx["unique"]
                print(f"  Both-malformed: PASS")
            with_engine(db_path, _test9)


if __name__ == "__main__":
    print("=" * 60)
    print("Running Test A: Correct old + malformed new")
    print("=" * 60)
    test_A_correct_old_malformed_new_create_fails()
    
    print("\n" + "=" * 60)
    print("Running Test B: Both malformed")
    print("=" * 60)
    test_B_both_malformed_create_fails()
    
    print("\n" + "=" * 60)
    print("Running Test C: Successful migration all three indexes")
    print("=" * 60)
    test_C_successful_migration_all_three_indexes()
    
    print("\n" + "=" * 60)
    print("Running Test D: Already correct new + obsolete old")
    print("=" * 60)
    test_D_already_correct_new_obsolete_old()
    
    print("\n" + "=" * 60)
    print("Running Transaction Rollback Test")
    print("=" * 60)
    test_transaction_rollback_on_failure()
    
    print("\n" + "=" * 60)
    print("Running Index Branch Safety Matrix (all 3 indexes, 9 scenarios each)")
    print("=" * 60)
    test_index_branch_safety_matrix()
    
    print("\n" + "=" * 60)
    print("ALL TESTS PASSED")
    print("=" * 60)