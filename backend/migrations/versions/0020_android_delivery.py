"""Vínculos privados de instalaciones Android e intentos de entrega."""

import sqlalchemy as sa
from alembic import op

revision = "0020_android_delivery"
down_revision = "0019_notification_schedule"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "notification_android_devices",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("installation_id", sa.String(128), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("auth_sessions.id"), nullable=False),
        sa.Column("registered_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_notification_android_devices_user_id", "notification_android_devices", ["user_id"])
    op.create_index("uq_notification_android_devices_active_fid", "notification_android_devices", ["installation_id"],
                    unique=True, postgresql_where=sa.text("revoked_at IS NULL"))
    op.create_table(
        "notification_android_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.func.gen_random_uuid()),
        sa.Column("device_id", sa.Uuid(), sa.ForeignKey("notification_android_devices.id"), nullable=False),
        sa.Column("risk_event_id", sa.Uuid(), sa.ForeignKey("risk_incident_events.id")),
        sa.Column("report_run_id", sa.Uuid(), sa.ForeignKey("notification_runs.id")),
        sa.Column("state", sa.String(12), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), server_default=sa.func.clock_timestamp(), nullable=False),
        sa.Column("attempted_at", sa.DateTime(timezone=True)),
        sa.Column("provider_message_id", sa.String(512)),
        sa.CheckConstraint("(risk_event_id IS NULL) <> (report_run_id IS NULL)", name="one_notice"),
        sa.CheckConstraint(
            "state IN ('pending','sending','accepted','rejected','uncertain','unregistered','disabled','expired')",
            name="state_valid"),
        sa.CheckConstraint("attempts BETWEEN 0 AND 5", name="attempts_valid"),
        sa.UniqueConstraint("device_id", "risk_event_id", name="uq_android_delivery_risk"),
        sa.UniqueConstraint("device_id", "report_run_id", name="uq_android_delivery_report"),
    )
    op.create_index("ix_android_delivery_state_due", "notification_android_deliveries", ["state", "next_attempt_at"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM notification_android_devices)")):
        raise RuntimeError("No degradar un esquema con dispositivos vinculados")
    op.drop_table("notification_android_deliveries")
    op.drop_table("notification_android_devices")
