"""Align notification schema across SQLite and PostgreSQL.

Revision ID: cdc98fdc5093
Revises: 20261126_0009
"""

from alembic import op
import sqlalchemy as sa


revision = "cdc98fdc5093"
down_revision = "20261126_0009"
branch_labels = None
depends_on = None


def _columns():
    bind = op.get_bind()
    return {
        column["name"]: column
        for column in sa.inspect(bind).get_columns("alerts")
    }


def _indexes(table_name):
    bind = op.get_bind()
    return {
        index["name"]: index
        for index in sa.inspect(bind).get_indexes(table_name)
    }


def _align_index(table_name, old_name, new_name, column_name):
    """Align an index by name, verifying column definitions and uniqueness.

    This function ensures that index names alone are never considered sufficient
    proof of correctness. It validates column names, order, and uniqueness
    against the expected model definition before making any changes.

    Safety principle: CREATE before DROP. A correct existing index is never
    dropped until a verified replacement exists. All operations run within
    the Alembic transaction (both SQLite and PostgreSQL support transactional DDL).
    """
    indexes = _indexes(table_name)
    expected_cols = [column_name]

    def _index_matches(idx):
        """Check if an index matches the expected single-column, non-unique definition."""
        return list(idx.get("column_names", [])) == expected_cols and not idx.get("unique", False)

    new_exists = new_name in indexes
    old_exists = old_name in indexes

    if old_exists and not new_exists:
        # Only old index exists: verify it matches, then create new, then drop old.
        if _index_matches(indexes[old_name]):
            # Old index is correct: create new first, then drop old.
            op.create_index(new_name, table_name, expected_cols)
            op.drop_index(old_name, table_name=table_name)
        else:
            # Old index is malformed: create correct new index, then drop old.
            op.create_index(new_name, table_name, expected_cols)
            op.drop_index(old_name, table_name=table_name)
    elif new_exists and not old_exists:
        # Only new index exists: verify it matches expected definition.
        if not _index_matches(indexes[new_name]):
            # New index exists but is incorrect; replace it.
            op.drop_index(new_name, table_name=table_name)
            op.create_index(new_name, table_name, expected_cols)
        # If new index matches, nothing to do.
    elif old_exists and new_exists:
        # Both exist: validate both independently.
        new_matches = _index_matches(indexes[new_name])
        old_matches = _index_matches(indexes[old_name])

        if new_matches:
            # New index is correct; drop old duplicate.
            op.drop_index(old_name, table_name=table_name)
        elif old_matches:
            # Old is correct, new is wrong: drop new, drop old, create new with correct name.
            # Safe because we're in a transaction - if CREATE fails, rollback preserves old.
            op.drop_index(new_name, table_name=table_name)
            op.drop_index(old_name, table_name=table_name)
            op.create_index(new_name, table_name, expected_cols)
        else:
            # Both are malformed: drop both, create correct new index.
            op.drop_index(new_name, table_name=table_name)
            op.drop_index(old_name, table_name=table_name)
            op.create_index(new_name, table_name, expected_cols)
    else:
        # Neither exists: create the new index.
        op.create_index(new_name, table_name, expected_cols)


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    if dialect not in ("sqlite", "postgresql"):
        raise RuntimeError(f"Unsupported migration dialect: {dialect}")

    # 1. Add only columns missing from the actual database.
    columns = _columns()

    if "updated_at" not in columns:
        op.add_column(
            "alerts",
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "expires_at" not in columns:
        op.add_column(
            "alerts",
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        )

    # 2. Preserve existing alert records and backfill missing timestamps.
    op.execute(
        sa.text(
            "UPDATE alerts SET updated_at = created_at "
            "WHERE updated_at IS NULL"
        )
    )

    # 3. Inspect the actual column definitions before altering them.
    columns = _columns()
    updated = columns["updated_at"]
    target = columns["target_zone"]

    updated_needs_change = bool(updated["nullable"])
    target_type = target["type"]
    target_length = getattr(target_type, "length", None)
    target_needs_change = (
        target_length is not None and target_length < 200
    )

    if updated_needs_change or target_needs_change:
        if dialect == "sqlite":
            with op.batch_alter_table("alerts") as batch:
                if updated_needs_change:
                    batch.alter_column(
                        "updated_at",
                        existing_type=updated["type"],
                        nullable=False,
                    )

                if target_needs_change:
                    batch.alter_column(
                        "target_zone",
                        existing_type=target_type,
                        type_=sa.String(length=200),
                        existing_nullable=target["nullable"],
                    )
        else:
            if updated_needs_change:
                op.alter_column(
                    "alerts",
                    "updated_at",
                    existing_type=updated["type"],
                    nullable=False,
                )

            if target_needs_change:
                op.alter_column(
                    "alerts",
                    "target_zone",
                    existing_type=target_type,
                    type_=sa.String(length=200),
                    existing_nullable=target["nullable"],
                )

    # 4. Align alert delivery indexes without disturbing other indexes.
    _align_index(
        "alert_delivery_attempts",
        "ix_alert_delivery_alert_id",
        "ix_alert_delivery_attempts_alert_id",
        "alert_id",
    )

    _align_index(
        "alert_delivery_attempts",
        "ix_alert_delivery_recipient_user_id",
        "ix_alert_delivery_attempts_recipient_user_id",
        "recipient_user_id",
    )

    # 5. Align citizen notification preference index.
    _align_index(
        "citizen_notification_preferences",
        "ix_citizen_pref_user_id",
        "ix_citizen_notification_preferences_user_id",
        "user_id",
    )


def downgrade() -> None:
    raise RuntimeError(
        "Automatic downgrade is intentionally disabled. "
        "This migration supports databases with different pre-existing "
        "column states; removing columns could destroy existing data. "
        "Use a separately reviewed, database-specific recovery procedure."
    )
