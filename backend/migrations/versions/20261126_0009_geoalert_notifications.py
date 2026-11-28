"""Add GeoAlert notification models (alerts, delivery attempts, preferences).

Revision ID: 20261126_0009
Revises: e94585164f89
Create Date: 2026-11-26 15:40:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "20261126_0009"
down_revision = "e94585164f89"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Alerts table
    op.create_table(
        "alerts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approved_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("supporting_incident_id", sa.String(length=36), sa.ForeignKey("incidents.id"), nullable=True),
        sa.Column("title", sa.String(length=250), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(length=40), nullable=False, server_default="warning"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="draft"),
        sa.Column("target_area_type", sa.String(length=40), nullable=False, server_default="radius"),
        sa.Column("center_latitude", sa.Float(), nullable=True),
        sa.Column("center_longitude", sa.Float(), nullable=True),
        sa.Column("radius_km", sa.Float(), nullable=True),
        sa.Column("target_zone", sa.String(length=120), nullable=True),
        sa.Column("channels", sa.JSON(), nullable=False),
        sa.Column("is_simulation", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_alerts_organization_id", "alerts", ["organization_id"])
    op.create_index("ix_alerts_organization_status", "alerts", ["organization_id", "status"])
    op.create_index("ix_alerts_severity_created", "alerts", ["severity", "created_at"])

    # 2. Alert Delivery Attempts table
    op.create_table(
        "alert_delivery_attempts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("alert_id", sa.String(length=36), sa.ForeignKey("alerts.id"), nullable=False),
        sa.Column("recipient_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("recipient_contact", sa.String(length=120), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending"),
        sa.Column("provider", sa.String(length=40), nullable=False, server_default="mock"),
        sa.Column("provider_message_id", sa.String(length=200), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("error_detail", sa.String(length=500), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("dispatched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("alert_id", "recipient_user_id", "channel", name="uq_alert_delivery_recipient_channel"),
    )
    op.create_index("ix_alert_delivery_alert_id", "alert_delivery_attempts", ["alert_id"])
    op.create_index("ix_alert_delivery_recipient_user_id", "alert_delivery_attempts", ["recipient_user_id"])
    op.create_index("ix_alert_delivery_alert_status", "alert_delivery_attempts", ["alert_id", "status"])

    # 3. Citizen Notification Preferences table
    op.create_table(
        "citizen_notification_preferences",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("organization_id", sa.String(length=36), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("sms_consent", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("push_consent", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("phone_number", sa.String(length=30), nullable=True),
        sa.Column("fcm_token", sa.String(length=500), nullable=True),
        sa.Column("home_latitude", sa.Float(), nullable=True),
        sa.Column("home_longitude", sa.Float(), nullable=True),
        sa.Column("monitoring_radius_km", sa.Float(), nullable=False, server_default="10.0"),
        sa.Column("preferred_language", sa.String(length=10), nullable=False, server_default="en"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", name="uq_citizen_pref_user"),
    )
    op.create_index("ix_citizen_pref_user_id", "citizen_notification_preferences", ["user_id"])
    op.create_index("ix_citizen_pref_org", "citizen_notification_preferences", ["organization_id"])


def downgrade() -> None:
    op.drop_table("citizen_notification_preferences")
    op.drop_table("alert_delivery_attempts")
    op.drop_table("alerts")
